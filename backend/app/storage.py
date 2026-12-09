"""PostgreSQL metric rollups and daily partitions for bounded retention work."""

from datetime import timedelta

from sqlalchemy import func, select, text

from .db import Maintenance, Metric, now
from .security import aware


async def rollup_metrics(db):
    if db.bind.dialect.name != "postgresql":
        return
    cursor = await db.get(Maintenance, "rollup")
    if cursor is None:
        earliest = await db.scalar(select(func.min(Metric.at)))
        if not earliest:
            return
        cursor = Maintenance(key="rollup", at=aware(earliest).replace(minute=0, second=0, microsecond=0))
        db.add(cursor)
    end = now().replace(minute=0, second=0, microsecond=0)
    for _ in range(24):
        start = aware(cursor.at)
        if start >= end:
            break
        until = start + timedelta(hours=1)
        await db.execute(
            text("""
            INSERT INTO metric_rollups (resource_id, at, values)
            SELECT resource_id, :start, jsonb_object_agg(key, mean)
            FROM (
                SELECT resource_id, p.key, avg(p.value::double precision) AS mean
                FROM metrics CROSS JOIN LATERAL jsonb_each_text(values::jsonb) p
                WHERE at >= :start AND at < :until
                GROUP BY resource_id, p.key
            ) hourly GROUP BY resource_id
            ON CONFLICT (resource_id, at) DO UPDATE SET values = EXCLUDED.values
        """),
            {"start": start, "until": until},
        )
        cursor.at = until


async def partitions(db, retention):
    if db.bind.dialect.name != "postgresql":
        return
    today = now().replace(hour=0, minute=0, second=0, microsecond=0)
    for table, days in retention.items():
        # The default partition accepts late backfills. Create only future partitions,
        # which cannot overlap rows already routed into the default partition.
        for ahead in (1, 2, 3):
            start = today + timedelta(days=ahead)
            end = start + timedelta(days=1)
            name = f"{table}_p{start:%Y%m%d}"
            await db.execute(
                text(
                    f"CREATE TABLE IF NOT EXISTS {name} PARTITION OF {table} "
                    f"FOR VALUES FROM ('{start.isoformat()}') TO ('{end.isoformat()}')"
                )
            )
        children = await db.execute(
            text(
                "SELECT child.relname FROM pg_inherits "
                "JOIN pg_class parent ON parent.oid = inhparent "
                "JOIN pg_class child ON child.oid = inhrelid WHERE parent.relname = :table"
            ),
            {"table": table},
        )
        import re

        for (child,) in children:
            if re.fullmatch(rf"{table}_p\d{{8}}", child) and child[-8:] < (
                today - timedelta(days=days)
            ).strftime("%Y%m%d"):
                await db.execute(text(f"DROP TABLE {child}"))
