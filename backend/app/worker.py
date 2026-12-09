import asyncio
import logging
import random
import signal
import tempfile
import threading
from contextlib import AsyncExitStack
from datetime import timedelta

import asyncssh
import httpx
from sqlalchemy import delete, func, or_, select, text, update

from .alerts import evaluate
from .config import settings
from .db import (
    Audit,
    Event,
    Heartbeat,
    Log,
    LoginAttempt,
    Metric,
    Operation,
    Resource,
    Server,
    Session,
    User,
    engine,
    now,
    sessions,
    uid,
)
from .logs import parse_log
from .notifications import deliver_batch
from .providers import PROVIDERS
from .security import aware, permitted, unseal
from .transport import connect
from .storage import partitions, rollup_metrics
from .db import Alert, Delivery, MetricRollup

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("tunnelwatch.worker")
logging.getLogger("asyncssh").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)


class LeaseLost(Exception):
    pass


class Worker:
    def __init__(self):
        self.id = uid()
        self.tasks = {}
        self.stop = asyncio.Event()
        self.slots = threading.BoundedSemaphore(settings().max_log_streams)

    async def owned(self, db, server_id):
        server = await db.scalar(
            select(Server)
            .where(
                Server.id == server_id,
                Server.lease_owner == self.id,
                Server.lease_until > now(),
                Server.enabled.is_(True),
            )
            .with_for_update()
        )
        if not server:
            raise LeaseLost()
        return server

    async def state(self, server_id, state, detail):
        async with sessions() as db:
            server = await self.owned(db, server_id)
            if server.state != state or server.detail != detail:
                db.add(
                    Event(server_id=server_id, kind="server.state", data={"state": state, "detail": detail})
                )
            server.state, server.detail = state, detail
            if state in {"connected", "degraded"}:
                server.last_seen = now()
            await db.commit()

    async def persist(self, server_id, provider, observations):
        async with sessions() as db:
            await self.owned(db, server_id)
            existing = {
                r.external_id: r
                for r in await db.scalars(
                    select(Resource).where(Resource.server_id == server_id, Resource.provider == provider)
                )
            }
            seen = set()
            for item in observations:
                seen.add(item.external_id)
                resource = existing.get(item.external_id)
                if not resource:
                    resource = Resource(server_id=server_id, provider=provider, external_id=item.external_id)
                    db.add(resource)
                resource.name, resource.kind, resource.state = item.name, item.kind, item.state
                resource.data, resource.collected_at = item.data, now()
                await db.flush()
                if item.metrics:
                    db.add(Metric(resource_id=resource.id, values=item.metrics))
            for key, resource in existing.items():
                if key not in seen:
                    resource.state = "removed"
            db.add(Event(server_id=server_id, kind="inventory.updated", data={"provider": provider}))
            await db.commit()

    async def ingest(self, server_id, provider):
        batch = provider.drain()
        if not batch:
            return
        async with sessions() as db:
            await self.owned(db, server_id)
            parsed = []
            for kind, value in batch:
                if kind == "log":
                    at, level, message, digest = parse_log(value["line"])
                    parsed.append(
                        {
                            "server_id": server_id,
                            "container_id": value["container_id"],
                            "at": at,
                            "level": level,
                            "message": message,
                            "digest": digest,
                        }
                    )
                else:
                    db.add(Event(server_id=server_id, kind=kind, data=value))
            if parsed:
                # A unique source fingerprint makes overlapping reconnect backfills idempotent.
                present = set(
                    (
                        await db.execute(
                            select(Log.container_id, Log.digest).where(
                                Log.server_id == server_id, Log.digest.in_([p["digest"] for p in parsed])
                            )
                        )
                    ).all()
                )
                for value in parsed:
                    key = (value["container_id"], value["digest"])
                    if key not in present:
                        db.add(Log(**value))
                        present.add(key)
                db.add(Event(server_id=server_id, kind="logs.updated", data={"count": len(parsed)}))
            await db.commit()
            # Advance the reconnect cursor only after the corresponding batch is
            # durable. A failed commit must replay from the older database position.
            for value in parsed:
                container_id = value["container_id"]
                provider.cursors[container_id] = max(
                    provider.cursors.get(container_id, 0), int(value["at"].timestamp())
                )

    async def operations(self, server_id, provider):
        async with sessions() as db:
            await self.owned(db, server_id)
            operation = await db.scalar(
                select(Operation)
                .where(Operation.server_id == server_id, Operation.state == "pending")
                .order_by(Operation.at)
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            if not operation:
                return
            actor = await db.get(User, operation.actor_id)
            if (
                not actor
                or not actor.active
                or actor.role not in {"admin", "operator"}
                or not permitted(actor, server_id)
                or aware(operation.at) < now() - timedelta(minutes=5)
            ):
                operation.state, operation.detail = "cancelled", "Permission revoked or request expired"
                await db.commit()
                return
            operation.state = "running"
            await db.commit()
            try:
                await provider.operate(operation.container_id, operation.action)
                operation.state, operation.detail = "succeeded", "Docker acknowledged the operation"
            except Exception as exc:
                operation.state, operation.detail = "uncertain", type(exc).__name__
            db.add(
                Audit(
                    actor=actor.username,
                    action=f"docker.{operation.action}.{operation.state}",
                    target=operation.container_id,
                    detail={"operation_id": operation.id},
                )
            )
            db.add(
                Event(
                    server_id=server_id,
                    kind="operation.updated",
                    data={"id": operation.id, "state": operation.state},
                )
            )
            await db.commit()

    async def monitor(self, server):
        failures = 0
        while not self.stop.is_set():
            try:
                await self.state(server.id, "connecting", "Establishing verified SSH transport")
                async with AsyncExitStack() as stack:
                    connection = await stack.enter_async_context(connect(server))
                    providers = {}
                    if server.docker_enabled:
                        directory = stack.enter_context(tempfile.TemporaryDirectory(prefix="tw-"))
                        listener = await connection.forward_local_path(
                            f"{directory}/docker.sock", server.docker_socket
                        )
                        stack.callback(listener.close)
                        async with sessions() as db:
                            rows = (
                                await db.execute(
                                    select(Log.container_id, func.max(Log.at))
                                    .where(Log.server_id == server.id)
                                    .group_by(Log.container_id)
                                )
                            ).all()
                            cursors = {cid: int(aware(stamp).timestamp()) for cid, stamp in rows}
                        # SDK initialization performs blocking API negotiation.
                        try:
                            docker = await asyncio.to_thread(
                                PROVIDERS["docker"], f"{directory}/docker.sock", self.slots, cursors
                            )
                            providers["docker"] = docker
                            stack.push_async_callback(docker.close)
                        except Exception as exc:
                            await self.state(
                                server.id, "degraded", f"Docker initialization: {type(exc).__name__}"
                            )
                    if server.rabbit:
                        config = server.rabbit
                        listener = await connection.forward_local_port(
                            "127.0.0.1", 0, config["host"], config["port"]
                        )
                        stack.callback(listener.close)
                        # TLS SNI stays the broker hostname while connecting to the local tunnel.
                        scheme = "https" if config.get("tls") else "http"
                        client = httpx.AsyncClient(
                            base_url=f"{scheme}://127.0.0.1:{listener.get_port()}",
                            auth=(config["username"], unseal(server.credentials)["rabbit_password"]),
                            timeout=15,
                            headers={"Host": config["host"]},
                        )
                        if config.get("tls"):
                            # HTTPX request extension controls TLS server name; certificate validation remains enabled.
                            async def set_sni(request):
                                request.extensions["sni_hostname"] = config["host"].encode()

                            client.event_hooks["request"] = [set_sni]
                        rabbit = PROVIDERS["rabbitmq"](client)
                        providers["rabbitmq"] = rabbit
                        stack.push_async_callback(rabbit.close)
                    failures = 0
                    collecting = None

                    async def collect_all():
                        errors = []
                        for name, provider in providers.items():
                            try:
                                items = await asyncio.wait_for(provider.collect(), timeout=120)
                                await self.persist(server.id, name, items)
                            except LeaseLost:
                                raise
                            except Exception as exc:
                                errors.append(f"{name}: {type(exc).__name__}")
                        if server.docker_enabled and "docker" not in providers:
                            errors.append("Docker unavailable; reconnecting required")
                        await self.state(
                            server.id,
                            "degraded" if errors else "connected",
                            "; ".join(errors) or "Collection healthy",
                        )

                    next_poll = 0
                    try:
                        while not connection.is_closed() and not self.stop.is_set():
                            loop_time = asyncio.get_running_loop().time()
                            if collecting and collecting.done():
                                await collecting
                                collecting = None
                                next_poll = loop_time + settings().poll_seconds
                                if server.docker_enabled and "docker" not in providers:
                                    raise ConnectionError("Retry Docker initialization")
                            if collecting is None and loop_time >= next_poll:
                                collecting = asyncio.create_task(collect_all())
                            if "docker" in providers:
                                await self.ingest(server.id, providers["docker"])
                                await self.operations(server.id, providers["docker"])
                            await asyncio.sleep(1)
                    finally:
                        if collecting:
                            collecting.cancel()
                            await asyncio.gather(collecting, return_exceptions=True)
                raise ConnectionError("SSH disconnected")
            except LeaseLost:
                return
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                failures += 1
                if isinstance(exc, asyncssh.HostKeyNotVerifiable):
                    state, detail = (
                        "host_key_changed",
                        "Host key verification failed; review the pinned fingerprint",
                    )
                elif isinstance(exc, (asyncssh.PermissionDenied, asyncssh.KeyImportError)):
                    state, detail = "auth_failed", "SSH key authentication failed"
                else:
                    state, detail = "unreachable", f"SSH transport unavailable ({type(exc).__name__})"
                try:
                    await self.state(server.id, state, detail)
                except LeaseLost:
                    return
                if state in {"host_key_changed", "auth_failed"}:
                    # A configuration revision cancels this task and starts a new connection.
                    await self.stop.wait()
                    return
                await asyncio.sleep(min(60, 2 ** min(failures, 6)) + random.random())

    async def coordinate(self):
        async with sessions() as db:
            active = list(
                await db.scalars(select(Server).where(Server.lease_owner == self.id).with_for_update())
            )
            for server in active:
                task_info = self.tasks.get(server.id)
                if task_info and (
                    not server.enabled or server.revision != task_info[0] or task_info[1].done()
                ):
                    task_info[1].cancel()
                    await asyncio.gather(task_info[1], return_exceptions=True)
                    self.tasks.pop(server.id, None)
                if server.id in self.tasks:
                    server.lease_until = now() + timedelta(seconds=60)
                else:
                    server.lease_owner, server.lease_until = None, None
            # Tasks whose leases were taken over must stop before doing any further work.
            owned_ids = {s.id for s in active}
            for server_id in set(self.tasks) - owned_ids:
                self.tasks[server_id][1].cancel()
                await asyncio.gather(self.tasks[server_id][1], return_exceptions=True)
                del self.tasks[server_id]
            await db.commit()
            capacity = settings().max_servers - len(self.tasks)
            if capacity > 0:
                available = list(
                    await db.scalars(
                        select(Server)
                        .where(
                            Server.enabled.is_(True),
                            or_(Server.lease_until.is_(None), Server.lease_until < now()),
                        )
                        .with_for_update(skip_locked=True)
                        .limit(capacity)
                    )
                )
                for server in available:
                    server.lease_owner, server.lease_until = self.id, now() + timedelta(seconds=60)
                    # Interrupted operations have uncertain outcomes and must not be retried automatically.
                    await db.execute(
                        update(Operation)
                        .where(Operation.server_id == server.id, Operation.state == "running")
                        .values(state="uncertain", detail="Worker interrupted; inspect container state")
                    )
                await db.commit()
                for server in available:
                    self.tasks[server.id] = (server.revision, asyncio.create_task(self.monitor(server)))
            heartbeat = await db.get(Heartbeat, self.id)
            if not heartbeat:
                heartbeat = Heartbeat(id=self.id)
                db.add(heartbeat)
            heartbeat.at, heartbeat.data = now(), {"servers": len(self.tasks)}
            await db.commit()

    async def housekeeping(self):
        last_retention = 0
        while not self.stop.is_set():
            try:
                async with sessions() as db:
                    leader = True
                    if db.bind.dialect.name == "postgresql":
                        leader = await db.scalar(text("SELECT pg_try_advisory_xact_lock(7834162)"))
                    if leader:
                        await evaluate(db, settings().poll_seconds * 3)
                        await rollup_metrics(db)
                        if asyncio.get_running_loop().time() - last_retention > 3600:
                            config = settings()
                            await partitions(
                                db,
                                {"logs": config.log_retention_days, "metrics": config.metric_retention_days},
                            )
                            for model, column, days in [
                                (Log, Log.at, config.log_retention_days),
                                (Metric, Metric.at, config.metric_retention_days),
                                (Event, Event.at, config.event_retention_days),
                                (Audit, Audit.at, config.audit_retention_days),
                            ]:
                                await db.execute(delete(model).where(column < now() - timedelta(days=days)))
                            await db.execute(
                                delete(MetricRollup).where(
                                    MetricRollup.at < now() - timedelta(days=config.rollup_retention_days)
                                )
                            )
                            await db.execute(
                                delete(Alert).where(
                                    Alert.state == "resolved",
                                    Alert.updated_at < now() - timedelta(days=config.event_retention_days),
                                )
                            )
                            await db.execute(
                                delete(Delivery).where(
                                    Delivery.next_at < now() - timedelta(days=config.event_retention_days),
                                    Delivery.state.in_(["sent", "failed", "cancelled"]),
                                )
                            )
                            await db.execute(
                                delete(Operation).where(
                                    Operation.at < now() - timedelta(days=config.audit_retention_days),
                                    Operation.state != "running",
                                )
                            )
                            await db.execute(delete(Session).where(Session.expires < now()))
                            await db.execute(
                                delete(LoginAttempt).where(LoginAttempt.at < now() - timedelta(minutes=5))
                            )
                            await db.execute(
                                delete(Heartbeat).where(Heartbeat.at < now() - timedelta(days=1))
                            )
                            last_retention = asyncio.get_running_loop().time()
                        await db.commit()
                await deliver_batch()
            except Exception as exc:
                logger.error("Housekeeping failed: %s", type(exc).__name__)
            await asyncio.sleep(5)

    async def run(self):
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, self.stop.set)
        jobs = asyncio.create_task(self.housekeeping())
        logger.info("Worker %s started", self.id)
        try:
            while not self.stop.is_set():
                try:
                    await self.coordinate()
                except Exception as exc:
                    logger.error("Coordination failed: %s", type(exc).__name__)
                try:
                    await asyncio.wait_for(self.stop.wait(), timeout=5)
                except TimeoutError:
                    pass
        finally:
            jobs.cancel()
            for _, task in self.tasks.values():
                task.cancel()
            await asyncio.gather(jobs, *(task for _, task in self.tasks.values()), return_exceptions=True)
            async with sessions() as db:
                await db.execute(
                    update(Server)
                    .where(Server.lease_owner == self.id)
                    .values(lease_owner=None, lease_until=None)
                )
                await db.commit()
            await engine.dispose()


if __name__ == "__main__":
    asyncio.run(Worker().run())
