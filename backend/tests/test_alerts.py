from datetime import timedelta

import pytest
from sqlalchemy import select

from app.alerts import evaluate
from app.db import Alert, Channel, Delivery, Resource, Rule, now
from app.security import seal
from test_api import seed_server


@pytest.mark.parametrize("metric", [
    "network_rx_bytes_per_second", "network_tx_bytes_per_second",
    "block_read_bytes_per_second", "block_write_bytes_per_second", "restarts_5m",
])
async def test_derived_metric_rules_persist_alert_and_preserve_missing_data(db, client, metric):
    from app.providers.base import Observation
    from app.worker import Worker
    from test_api import seed_user, sign_in

    worker = Worker()
    server = await seed_server(db)
    server.state, server.last_seen = "connected", now()
    server.lease_owner, server.lease_until = worker.id, now() + timedelta(seconds=60)
    await db.commit()
    await seed_user(db)
    await sign_in(client)
    response = await client.post("/api/rules", json={
        "name": "Derived metric", "metric": metric, "operator": "gte", "threshold": 3, "duration": 0,
    })
    assert response.status_code == 201, response.text

    async def persist(values):
        await worker.persist(server_id, "docker", [
            Observation("container", "demo", "container", "running", values, values)
        ])
        db.expire_all()

    server_id = server.id
    await persist({metric: 4})
    resource = await db.scalar(select(Resource).where(Resource.server_id == server_id))
    response = await client.get(f"/api/resources/{resource.id}/metrics")
    assert response.json()[-1]["values"][metric] == 4
    await evaluate(db)
    await db.commit()
    alert = await db.scalar(select(Alert))
    assert alert.state == "firing"
    assert alert.evidence["value"] == 4
    await persist({"restart_count": 4})
    await evaluate(db)
    await db.commit()
    alert = await db.scalar(select(Alert))
    assert alert.state == "firing"  # Unknown is not a healthy zero.
    await persist({metric: 0})
    await evaluate(db)
    await db.commit()
    alert = await db.scalar(select(Alert))
    assert alert.state == "resolved"


async def test_missing_derived_metric_breaks_a_pending_sustained_breach(db):
    server = await seed_server(db)
    server.state, server.last_seen = "connected", now()
    metric = "network_rx_bytes_per_second"
    resource = Resource(server_id=server.id, provider="docker", external_id="c", name="demo",
                        kind="container", state="running", data={metric: 100})
    db.add_all([resource, Rule(name="Throughput", metric=metric, threshold=10, duration=60)])
    await db.commit()
    await evaluate(db)
    await db.commit()
    alert = await db.scalar(select(Alert))
    alert.since = now() - timedelta(seconds=59)
    resource.data = {}
    await db.commit()
    await evaluate(db)
    await db.commit()
    assert alert.state == "resolved"
    resource.data = {metric: 100}
    await db.commit()
    await evaluate(db)
    await db.commit()
    assert alert.state == "pending"
    assert (now() - alert.since).total_seconds() < 5


async def test_alert_window_dedup_acknowledgement_and_recovery(db):
    server = await seed_server(db)
    server.state, server.last_seen = "connected", now()
    resource = Resource(
        server_id=server.id,
        provider="rabbitmq",
        external_id="orders",
        name="orders",
        kind="queue",
        state="running",
        data={"messages": 150},
    )
    rule = Rule(name="Queue backlog", metric="messages", threshold=100, duration=60, cooldown=900)
    db.add_all([resource, rule, Channel(name="test", kind="webhook", config=seal({"url": "http://test"}))])
    await db.commit()
    await evaluate(db)
    await db.commit()
    alert = await db.scalar(select(Alert))
    assert alert.state == "pending"
    assert not list(await db.scalars(select(Delivery)))
    alert.since = now() - timedelta(seconds=61)
    await db.commit()
    await evaluate(db)
    await db.commit()
    assert alert.state == "firing"
    assert len(list(await db.scalars(select(Delivery)))) == 1
    await evaluate(db)
    await db.commit()
    assert len(list(await db.scalars(select(Delivery)))) == 1
    alert.state = "acknowledged"
    alert.notified_at = now() - timedelta(hours=1)
    await db.commit()
    await evaluate(db)
    await db.commit()
    assert alert.state == "acknowledged"
    assert len(list(await db.scalars(select(Delivery)))) == 1
    resource.data = {"messages": 10}
    await db.commit()
    await evaluate(db)
    await db.commit()
    assert alert.state == "resolved"
    assert len(list(await db.scalars(select(Delivery)))) == 2


async def test_stale_resources_never_trigger_fresh_threshold_alerts(db):
    server = await seed_server(db)
    server.state, server.last_seen = "connected", now()
    db.add(
        Resource(
            server_id=server.id,
            provider="docker",
            external_id="c",
            name="container",
            kind="container",
            state="running",
            data={"memory_percent": 99},
            collected_at=now() - timedelta(hours=1),
        )
    )
    db.add(Rule(name="Memory", metric="memory_percent", threshold=90, duration=0))
    await db.commit()
    await evaluate(db)
    assert not list(await db.scalars(select(Alert)))


async def test_maintenance_suppresses_alerts(db):
    server = await seed_server(db)
    server.state = "unreachable"
    server.maintenance_until = now() + timedelta(hours=1)
    db.add(Rule(name="SSH down", metric="server_unreachable", threshold=0, duration=0))
    await db.commit()
    await evaluate(db)
    assert not list(await db.scalars(select(Alert)))
