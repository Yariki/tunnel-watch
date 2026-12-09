from datetime import timedelta

from sqlalchemy import select

from app.alerts import evaluate
from app.db import Alert, Channel, Delivery, Resource, Rule, now
from app.security import seal
from test_api import seed_server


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
