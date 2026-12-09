from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from app.db import Log, Operation, Resource, now
from app.providers.base import Observation
from app.worker import LeaseLost, Worker
from test_api import seed_server, seed_user


async def test_log_reconnect_deduplicates_and_fences_stale_worker(db):
    worker = Worker()
    server = await seed_server(db)
    server.lease_owner, server.lease_until = worker.id, now() + timedelta(seconds=60)
    await db.commit()
    provider = SimpleNamespace(
        cursors={},
        drain=lambda: [
            (
                "log",
                {"container_id": "container", "line": "2026-12-09T10:00:00.000000001Z ERROR token=hidden"},
            ),
            (
                "log",
                {"container_id": "container", "line": "2026-12-09T10:00:00.000000001Z ERROR token=hidden"},
            ),
        ],
    )
    await worker.ingest(server.id, provider)
    await worker.ingest(server.id, provider)
    assert await db.scalar(select(func.count()).select_from(Log)) == 1
    row = await db.scalar(select(Log))
    assert "hidden" not in row.message
    server.lease_owner = "new-owner"
    await db.commit()
    with pytest.raises(LeaseLost):
        await worker.ingest(server.id, provider)


async def test_removed_resources_are_marked_and_unauthorized_operation_cancelled(db):
    worker = Worker()
    server = await seed_server(db)
    server.lease_owner, server.lease_until = worker.id, now() + timedelta(seconds=60)
    user = await seed_user(db, "revoked", role="viewer")
    await db.commit()
    await worker.persist(server.id, "docker", [Observation("container", "demo", "container", "running", {})])
    await worker.persist(server.id, "docker", [])
    assert (await db.scalar(select(Resource))).state == "removed"
    operation = Operation(server_id=server.id, actor_id=user.id, container_id="container", action="stop")
    db.add(operation)
    await db.commit()

    class NoOperations:
        async def operate(self, container_id, action):
            pytest.fail("Revoked permissions must be checked at execution time")

    await worker.operations(server.id, NoOperations())
    await db.refresh(operation)
    assert operation.state == "cancelled"
