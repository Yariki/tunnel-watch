"""Synthetic persistence benchmark against a migrated disposable PostgreSQL database.

Set TW_DATABASE_URL explicitly. This measures storage and alert evaluation, not real
remote-server capacity or sustained log ingestion. All benchmark rows are removed.
"""

import asyncio
import json
import os
from datetime import timedelta
from pathlib import Path
import sys
from time import perf_counter

if not os.environ.get("TW_DATABASE_URL"):
    raise SystemExit("Set TW_DATABASE_URL to a migrated disposable PostgreSQL database")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import delete, select  # noqa: E402
from app.alerts import evaluate  # noqa: E402
from app.db import Alert, Event, Metric, Resource, Rule, Server, engine, now, sessions, uid  # noqa: E402
from app.providers.base import Observation  # noqa: E402
from app.worker import Worker  # noqa: E402


async def main():
    worker = Worker()
    ids = [uid() for _ in range(25)]
    rule_id = uid()
    report = {}
    try:
        async with sessions() as db:
            db.add_all(
                [
                    Server(
                        id=identifier,
                        name=f"benchmark-{index}",
                        host="fixture.invalid",
                        username="fixture",
                        fingerprint="fixture",
                        credentials="fixture",
                        state="connected",
                        last_seen=now(),
                        lease_owner=worker.id,
                        lease_until=now() + timedelta(minutes=5),
                    )
                    for index, identifier in enumerate(ids)
                ]
            )
            db.add(Rule(id=rule_id, name="Benchmark CPU", metric="cpu_percent", threshold=90, duration=0))
            await db.commit()
        semaphore = asyncio.Semaphore(8)

        async def collect(server_id):
            async with semaphore:
                await worker.persist(
                    server_id,
                    "docker",
                    [
                        Observation(
                            f"container-{index}",
                            f"container-{index}",
                            "container",
                            "running",
                            {"cpu_percent": index * 5, "memory_percent": 35},
                            {"cpu_percent": index * 5, "memory_percent": 35},
                        )
                        for index in range(20)
                    ],
                )

        started = perf_counter()
        await asyncio.gather(*(collect(server_id) for server_id in ids))
        report["initial_collection_seconds"] = round(perf_counter() - started, 3)
        started = perf_counter()
        await asyncio.gather(*(collect(server_id) for server_id in ids))
        report["second_collection_seconds"] = round(perf_counter() - started, 3)
        async with sessions() as db:
            started = perf_counter()
            rows = list(await db.scalars(select(Resource).where(Resource.server_id.in_(ids))))
            report["inventory_query_seconds"] = round(perf_counter() - started, 3)
            assert len(rows) == 500
            started = perf_counter()
            await evaluate(db)
            await db.commit()
            report["alert_evaluation_seconds"] = round(perf_counter() - started, 3)
            alerts = list(await db.scalars(select(Alert).where(Alert.rule_id == rule_id)))
            assert len(alerts) == 25 and all(alert.state == "firing" for alert in alerts)
        report.update(
            servers=25,
            resources=500,
            metric_samples=1000,
            matching_alerts=25,
            scope="Synthetic persistence and evaluation only; not a production capacity certification",
        )
        output = Path(__file__).resolve().parents[1] / "artifacts"
        output.mkdir(exist_ok=True)
        (output / "storage-benchmark.json").write_text(json.dumps(report, indent=2))
        print(json.dumps(report, indent=2))
    finally:
        async with sessions() as db:
            resource_ids = select(Resource.id).where(Resource.server_id.in_(ids))
            await db.execute(delete(Metric).where(Metric.resource_id.in_(resource_ids)))
            for model in (Alert, Event, Resource):
                await db.execute(delete(model).where(model.server_id.in_(ids)))
            await db.execute(delete(Rule).where(Rule.id == rule_id))
            await db.execute(delete(Server).where(Server.id.in_(ids)))
            await db.commit()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
