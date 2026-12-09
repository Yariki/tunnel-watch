import asyncssh
from sqlalchemy import select

from app.db import Audit, Resource, Server, User
from app.security import passwords, seal


async def seed_user(db, name="admin", role="admin", scope=None, sensitive=True):
    user = User(
        username=name,
        password_hash=passwords.hash("test-password-long"),
        role=role,
        server_ids=scope,
        sensitive=sensitive,
    )
    db.add(user)
    await db.commit()
    return user


async def sign_in(client, name="admin"):
    response = await client.post("/api/auth/login", json={"username": name, "password": "test-password-long"})
    assert response.status_code == 200
    client.headers["X-CSRF-Token"] = response.json()["csrf"]


async def seed_server(db, name="test"):
    server = Server(
        name=name,
        host="127.0.0.1",
        username="monitor",
        fingerprint="SHA256:" + "a" * 43,
        credentials=seal({"private_key": "not-returned", "passphrase": "private"}),
    )
    db.add(server)
    await db.commit()
    return server


async def test_authentication_csrf_origin_and_logout(db, client):
    await seed_user(db)
    assert (await client.get("/api/servers")).status_code == 401
    assert (
        await client.post("/api/auth/login", json={"username": "admin", "password": "wrong"})
    ).status_code == 401
    await sign_in(client)
    token = client.headers.pop("X-CSRF-Token")
    assert (await client.post("/api/auth/logout")).status_code == 403
    client.headers["X-CSRF-Token"] = token
    assert (
        await client.post("/api/auth/logout", headers={"Origin": "https://other.test"})
    ).status_code == 403
    assert (await client.post("/api/auth/logout")).status_code == 200
    assert (await client.get("/api/auth/me")).status_code == 401


async def test_scope_and_sensitive_log_permissions(db, client):
    first = await seed_server(db, "allowed")
    second = await seed_server(db, "hidden")
    await seed_user(db, "viewer", "viewer", [first.id], False)
    resource = Resource(
        server_id=second.id,
        provider="docker",
        external_id="abc",
        name="hidden",
        kind="container",
        state="running",
        data={},
    )
    db.add(resource)
    await db.commit()
    await sign_in(client, "viewer")
    response = await client.get("/api/servers")
    assert [s["name"] for s in response.json()] == ["allowed"]
    assert "credentials" not in response.text and "private" not in response.text
    assert (await client.get("/api/resources")).json() == []
    assert (await client.get(f"/api/resources/{resource.id}/metrics")).status_code == 404
    assert (await client.get("/api/logs")).status_code == 403
    assert (await client.get("/api/users")).status_code == 403
    assert (await client.post("/api/servers/fingerprint", json={"host": "127.0.0.1"})).status_code == 403


async def test_rabbit_resource_cannot_be_mutated(db, client):
    await seed_user(db)
    server = await seed_server(db)
    resource = Resource(
        server_id=server.id,
        provider="rabbitmq",
        external_id="queue-a",
        name="orders",
        kind="queue",
        state="running",
        data={"messages": 12},
    )
    db.add(resource)
    await db.commit()
    await sign_in(client)
    response = await client.post(
        f"/api/resources/{resource.id}/operations", json={"action": "stop", "confirmed": True}
    )
    assert response.status_code == 400
    assert (await client.post("/api/rabbitmq/publish", json={})).status_code == 404
    assert (await client.post("/api/rabbitmq/messages", json={})).status_code == 404


async def test_credentials_encrypted_and_audited_without_secrets(db, client):
    await seed_user(db)
    await sign_in(client)
    key = asyncssh.generate_private_key("ssh-ed25519")
    body = {
        "name": "alpha",
        "host": "127.0.0.1",
        "username": "monitor",
        "fingerprint": "SHA256:" + "a" * 43,
        "private_key": key.export_private_key().decode(),
        "passphrase": "",
        "rabbit": {"username": "observer", "password": "broker-secret"},
    }
    response = await client.post("/api/servers", json=body)
    assert response.status_code == 201, response.text
    assert "PRIVATE KEY" not in response.text and "broker-secret" not in response.text
    stored = await db.get(Server, response.json()["id"])
    assert stored.credentials.startswith("v1:") and "PRIVATE KEY" not in stored.credentials
    audit = list(await db.scalars(select(Audit)))
    assert all("broker-secret" not in str(row.detail) for row in audit)


async def test_admin_cannot_disable_self(db, client):
    user = await seed_user(db)
    await sign_in(client)
    response = await client.patch(f"/api/users/{user.id}", json={"active": False})
    assert response.status_code == 409


async def test_operation_requires_explicit_confirmation(db, client):
    await seed_user(db)
    await sign_in(client)
    response = await client.post("/api/resources/nonexistent/operations", json={"action": "restart"})
    assert response.status_code == 422


async def test_validation_errors_do_not_echo_credentials(db, client):
    await seed_user(db)
    await sign_in(client)
    response = await client.post("/api/servers", json={"private_key": "short-secret-key"})
    assert response.status_code == 422
    assert "short-secret-key" not in response.text
