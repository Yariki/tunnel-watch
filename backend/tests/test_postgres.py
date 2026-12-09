"""Opt-in checks against a migrated, disposable PostgreSQL database."""

import os
from datetime import timedelta

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db import Maintenance, Metric, MetricRollup, Resource, Server, now, uid
from app.storage import partitions, rollup_metrics


@pytest.mark.skipif(not os.getenv("TEST_POSTGRES_URL"), reason="Requires migrated disposable PostgreSQL")
async def test_partition_routing_rollup_and_row_locking():
    engine = create_async_engine(os.environ["TEST_POSTGRES_URL"])
    factory = async_sessionmaker(engine, expire_on_commit=False)
    sid, rid = uid(), uid()
    try:
        async with factory() as db:
            server = Server(
                id=sid,
                name="storage-test",
                host="localhost",
                username="test",
                fingerprint="test",
                credentials="test",
            )
            db.add(server)
            await db.flush()
            db.add(
                Resource(
                    id=rid,
                    server_id=sid,
                    provider="docker",
                    external_id=rid,
                    name="fixture",
                    kind="container",
                    state="running",
                    data={},
                )
            )
            await db.flush()
            stamp = (now() - timedelta(hours=2)).replace(minute=0, second=0, microsecond=0)
            db.add_all(
                [
                    Metric(resource_id=rid, at=stamp, values={"cpu_percent": 20}),
                    Metric(resource_id=rid, at=stamp + timedelta(minutes=5), values={"cpu_percent": 40}),
                ]
            )
            await db.execute(delete(Maintenance).where(Maintenance.key == "rollup"))
            await db.commit()
            await rollup_metrics(db)
            await partitions(db, {"logs": 7, "metrics": 14})
            await db.commit()
            rollup = await db.scalar(select(MetricRollup).where(MetricRollup.resource_id == rid))
            assert rollup.values["cpu_percent"] == 30
            partitions_count = await db.scalar(
                text("SELECT count(*) FROM pg_inherits WHERE inhparent='metrics'::regclass")
            )
            assert partitions_count >= 4
        async with factory() as first, factory() as second:
            assert await first.scalar(select(Server).where(Server.id == sid).with_for_update())
            assert (
                await second.scalar(select(Server).where(Server.id == sid).with_for_update(skip_locked=True))
                is None
            )
            await first.rollback()
            assert await second.scalar(
                select(Server).where(Server.id == sid).with_for_update(skip_locked=True)
            )
    finally:
        async with factory() as db:
            await db.execute(delete(MetricRollup).where(MetricRollup.resource_id == rid))
            await db.execute(delete(Metric).where(Metric.resource_id == rid))
            await db.execute(delete(Resource).where(Resource.id == rid))
            await db.execute(delete(Server).where(Server.id == sid))
            await db.commit()
        await engine.dispose()
