import hashlib
import hmac

import httpx
from sqlalchemy import select

from app.db import Channel, Delivery
from app.notifications import deliver_batch, send
from app.security import seal


async def test_webhook_signature_and_idempotency(monkeypatch):
    requests = []
    original = httpx.AsyncClient

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(
        "app.notifications.httpx.AsyncClient",
        lambda **kwargs: original(**kwargs, transport=httpx.MockTransport(respond)),
    )
    channel = Channel(
        kind="webhook", name="test", config=seal({"url": "https://receiver.test", "secret": "signing"})
    )
    delivery = Delivery(id="stable-id", payload={"title": "Test", "severity": "warning"})
    await send(channel, delivery)
    request = requests[0]
    assert request.headers["Idempotency-Key"] == "stable-id"
    assert (
        request.headers["X-Tunnel-Watch-Signature"]
        == hmac.new(b"signing", request.content, hashlib.sha256).hexdigest()
    )


async def test_failed_notification_is_durable_and_does_not_leak_secret(db, monkeypatch):
    channel = Channel(
        name="test", kind="ntfy", config=seal({"url": "https://test", "token": "never-log-this"})
    )
    db.add(channel)
    await db.flush()
    db.add(Delivery(channel_id=channel.id, payload={"title": "Test"}))
    await db.commit()

    async def failure(channel, delivery):
        raise ValueError("never-log-this")

    monkeypatch.setattr("app.notifications.send", failure)
    await deliver_batch()
    db.expire_all()
    job = await db.scalar(select(Delivery))
    assert job.state == "pending"
    assert job.attempts == 1
    assert job.detail == "ValueError"
