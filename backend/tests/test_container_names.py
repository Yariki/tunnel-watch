from datetime import timedelta
from types import SimpleNamespace
import threading

from app.db import Event, Log, Resource, now
from app.providers.docker import DockerProvider
from test_api import seed_server, seed_user, sign_in


async def test_log_names_filters_pagination_and_server_scope(db, client):
    allowed = await seed_server(db, "allowed")
    hidden = await seed_server(db, "hidden")
    await seed_user(db, "reader", "viewer", [allowed.id], True)
    stamp = now()
    for index, (cid, name) in enumerate(
        [("a", "api"), ("b", "api-worker"), ("c", "api_worker"), ("d", "apiXworker")]
    ):
        db.add(
            Resource(
                server_id=allowed.id,
                provider="docker",
                external_id=cid,
                name=name,
                kind="container",
                state="removed" if cid == "b" else "running",
                data={},
            )
        )
        db.add(
            Log(
                server_id=allowed.id,
                container_id=cid,
                at=stamp - timedelta(seconds=index),
                level="info",
                message="heartbeat",
                digest=cid,
            )
        )
    db.add(
        Resource(
            server_id=hidden.id,
            provider="docker",
            external_id="a",
            name="private-name",
            kind="container",
            state="running",
            data={},
        )
    )
    db.add(
        Resource(
            server_id=allowed.id,
            provider="rabbitmq",
            external_id="a",
            name="not-a-container",
            kind="queue",
            state="running",
            data={},
        )
    )
    db.add(
        Log(server_id=hidden.id, container_id="a", at=stamp, level="info", message="private", digest="hidden")
    )
    db.add(
        Log(
            server_id=allowed.id,
            container_id="unknown",
            at=stamp - timedelta(seconds=10),
            level="error",
            message="orphaned log",
            digest="unknown",
        )
    )
    await db.commit()
    await sign_in(client, "reader")

    items = (await client.get("/api/logs")).json()["items"]
    assert len(items) == 5
    assert items[0]["container_name"] == "api"
    assert items[-1]["container_name"] is None
    assert all(item["server_id"] == allowed.id for item in items)

    exact = (await client.get("/api/logs", params={"container_name": "API"})).json()
    assert [item["container_id"] for item in exact["items"]] == ["a"]
    prefix = (await client.get("/api/logs", params={"container_prefix": "API", "limit": 2})).json()
    assert [item["container_name"] for item in prefix["items"]] == ["api", "api-worker"]
    page_two = (
        await client.get(
            "/api/logs", params={"container_prefix": "API", "limit": 2, "before": prefix["next"]}
        )
    ).json()
    assert [item["container_name"] for item in page_two["items"]] == ["api_worker", "apiXworker"]
    literal = (await client.get("/api/logs", params={"container_prefix": "api_"})).json()
    assert [item["container_name"] for item in literal["items"]] == ["api_worker"]
    assert (await client.get("/api/logs", params={"container_name": "private-name"})).json()["items"] == []
    assert (await client.get("/api/logs", params={"container_prefix": "api", "level": "error"})).json()[
        "items"
    ] == []


async def test_activity_names_backfill_and_preserve_event_name(db, client):
    allowed = await seed_server(db, "allowed")
    hidden = await seed_server(db, "hidden")
    await seed_user(db, "reader", "viewer", [allowed.id], True)
    for server, name in [(allowed, "current-name"), (hidden, "private-name")]:
        db.add(
            Resource(
                server_id=server.id,
                provider="docker",
                external_id="same-id",
                name=name,
                kind="container",
                state="removed",
                data={},
            )
        )
        db.add(
            Event(
                server_id=server.id, kind="docker.event", data={"container_id": "same-id", "action": "stop"}
            )
        )
    db.add(
        Event(
            server_id=allowed.id,
            kind="docker.event",
            data={"container_id": "same-id", "container_name": "name-at-event-time", "action": "rename"},
        )
    )
    db.add(
        Event(
            server_id=allowed.id, kind="docker.event", data={"container_id": "unknown", "action": "destroy"}
        )
    )
    await db.commit()
    await sign_in(client, "reader")
    events = (await client.get("/api/events")).json()
    names = {event["data"]["action"]: event["data"]["container_name"] for event in events}
    assert names == {"stop": "current-name", "rename": "name-at-event-time", "destroy": None}


def test_docker_event_stream_keeps_container_name_without_other_actor_attributes():
    class Stream:
        def __iter__(self):
            return iter(
                [
                    {
                        "Type": "container",
                        "Action": "start",
                        "Actor": {"ID": "abc", "Attributes": {"name": "api-01", "secret": "omit"}},
                    },
                    {
                        "Type": "network",
                        "Action": "create",
                        "Actor": {"ID": "net", "Attributes": {"name": "bridge"}},
                    },
                ]
            )

        def close(self):
            pass

    provider = DockerProvider.__new__(DockerProvider)
    provider.client = SimpleNamespace(events=lambda **kwargs: Stream())
    provider.last_event = 0
    provider.stop = threading.Event()
    provider.streams = {}
    provider.stream_slots = threading.BoundedSemaphore(1)
    provider.stream_slots.acquire()
    events = []
    provider.emit = lambda kind, data: events.append(data)
    provider.follow("__events__")
    assert events[0]["container_name"] == "api-01"
    assert "secret" not in events[0]
    assert events[1]["container_name"] is None
    assert events[1]["container_id"] is None
