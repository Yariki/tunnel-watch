import hashlib
import hmac
import json
from datetime import timedelta
from email.message import EmailMessage

import aiosmtplib
import httpx
from sqlalchemy import and_, or_, select

from .db import Channel, Delivery, now, sessions
from .security import unseal


async def send(channel, delivery):
    config = unseal(channel.config)
    payload = delivery.payload
    if channel.kind == "email":
        message = EmailMessage()
        message["From"] = config["sender"]
        message["To"] = ", ".join(config["recipients"])
        message["Subject"] = payload["title"]
        message["Message-ID"] = f"<{delivery.id}@tunnel-watch.local>"
        message.set_content(json.dumps(payload, indent=2))
        await aiosmtplib.send(
            message,
            hostname=config["hostname"],
            port=int(config.get("port", 587)),
            username=config.get("username"),
            password=config.get("password"),
            start_tls=not config.get("use_tls", False),
            use_tls=config.get("use_tls", False),
            timeout=15,
        )
        return
    body = json.dumps(payload).encode()
    headers = {"Content-Type": "application/json", "Idempotency-Key": delivery.id}
    if channel.kind == "ntfy":
        body = json.dumps(
            {
                "topic": config.get("topic", "tunnel-watch"),
                "title": payload["title"],
                "message": json.dumps(payload),
                "priority": 4 if payload.get("severity") == "critical" else 3,
            }
        ).encode()
        if config.get("token"):
            headers["Authorization"] = f"Bearer {config['token']}"
    elif config.get("secret"):
        headers["X-Tunnel-Watch-Signature"] = hmac.new(
            config["secret"].encode(), body, hashlib.sha256
        ).hexdigest()
    async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
        response = await client.post(config["url"], content=body, headers=headers)
        response.raise_for_status()


async def deliver_batch():
    # Claim one job at a time, so queued jobs cannot expire behind slow network sends.
    for _ in range(10):
        async with sessions() as db:
            job = await db.scalar(
                select(Delivery)
                .where(
                    Delivery.next_at <= now(),
                    or_(
                        Delivery.state == "pending",
                        and_(Delivery.state == "sending", Delivery.next_at <= now()),
                    ),
                )
                .order_by(Delivery.next_at)
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            if not job:
                return
            channel = await db.get(Channel, job.channel_id)
            if not channel or not channel.enabled:
                job.state = "cancelled"
                await db.commit()
                continue
            job.state, job.attempts = "sending", job.attempts + 1
            job.next_at = now() + timedelta(minutes=2)
            await db.commit()
            try:
                await send(channel, job)
                job.state, job.detail = "sent", "Delivered"
            except Exception as exc:
                job.state = "failed" if job.attempts >= 5 else "pending"
                job.detail = type(
                    exc
                ).__name__  # Exceptions may contain URLs/tokens: never persist their text.
                job.next_at = now() + timedelta(seconds=min(3600, 15 * 2**job.attempts))
            await db.commit()
