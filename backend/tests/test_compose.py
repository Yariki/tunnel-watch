import stat
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

import asyncssh
import pytest
from sqlalchemy import select

from app import compose
from app.db import Audit, Resource
from app.providers.docker import compose_metadata
from test_api import seed_server, seed_user, sign_in


def metadata(project="shop", files=None, directory="/srv/shop"):
    return {
        "project": project,
        "service": "web",
        "working_dir": directory,
        "config_files": files if files is not None else ["compose.yaml"],
    }


def container(server, name="web", data=None, state="running", provider="docker"):
    return Resource(
        server_id=server.id,
        provider=provider,
        external_id=name,
        name=name,
        kind="container",
        state=state,
        data={"compose": data or metadata()},
    )


def test_compose_labels_are_explicit_and_allowlisted():
    assert compose_metadata({"Name": "/shop-web-1"}) is None
    assert compose_metadata({"Config": {"Labels": None}}) is None
    labels = {
        "com.docker.compose." + key: value
        for key, value in {
            "project": "shop",
            "service": "web",
            "container-number": "2",
            "oneoff": "True",
            "version": "2.39.0",
            "project.working_dir": "/srv/shop",
            "project.config_files": "/srv/shop/compose.yaml, /srv/shop/override.yaml,",
            "config-hash": "hash",
            "secret": "do-not-collect",
        }.items()
    }
    result = compose_metadata({"Config": {"Labels": labels}})
    assert result == {
        **metadata(files=["/srv/shop/compose.yaml", "/srv/shop/override.yaml"]),
        "container_number": "2",
        "oneoff": True,
        "version": "2.39.0",
        "config_hash": "hash",
    }
    assert "do-not-collect" not in str(result)


def test_paths_resolve_relative_overrides_preserve_order_and_deduplicate():
    assert compose.config_paths(
        [
            metadata(files=["compose.yaml", "./override.yaml", "/srv/shop/compose.yaml"]),
            metadata(files=["relative.yaml", "/absolute.yaml", "bad\0path"], directory=None),
        ]
    ) == ["/srv/shop/compose.yaml", "/srv/shop/override.yaml", "/absolute.yaml"]


async def test_container_and_project_config_are_scoped_and_audited(db, client, monkeypatch):
    await seed_user(db)
    first, second = await seed_server(db, "first"), await seed_server(db, "second")
    web = container(first)
    db.add_all(
        [
            web,
            container(first, "worker", metadata(files=["compose.yaml", "worker.yaml"])),
            container(first, "other", metadata(project="other", files=["other.yaml"])),
            container(first, "removed", metadata(files=["removed.yaml"]), state="removed"),
            container(second, "hidden", metadata(files=["hidden.yaml"])),
        ]
    )
    await db.commit()
    reader = AsyncMock(
        return_value=[{"path": "/srv/shop/compose.yaml", "content": "services: {}", "error": None}]
    )
    monkeypatch.setattr("app.api.read_config_files", reader)
    await sign_in(client)
    response = await client.get(f"/api/resources/{web.id}/compose-config")
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert reader.call_args.args[1] == ["/srv/shop/compose.yaml"]
    response = await client.get(f"/api/resources/{web.id}/compose-config?project=true")
    assert response.status_code == 200
    assert reader.call_args.args[0].id == first.id
    assert reader.call_args.args[1] == ["/srv/shop/compose.yaml", "/srv/shop/worker.yaml"]
    audits = list(await db.scalars(select(Audit).where(Audit.action == "compose.config.read")))
    assert len(audits) == 2
    assert all("services" not in str(row.detail) for row in audits)


@pytest.mark.parametrize("sensitive", [False, True])
async def test_configuration_requires_scope_and_sensitive_permission(db, client, monkeypatch, sensitive):
    first, second = await seed_server(db, "first"), await seed_server(db, "second")
    await seed_user(db, "viewer", "viewer", [first.id], sensitive)
    allowed, hidden = container(first), container(second)
    db.add_all([allowed, hidden])
    await db.commit()
    reader = AsyncMock(return_value=[])
    monkeypatch.setattr("app.api.read_config_files", reader)
    await sign_in(client, "viewer")
    assert (await client.get(f"/api/resources/{hidden.id}/compose-config?project=true")).status_code == 404
    assert (await client.get(f"/api/resources/{allowed.id}/compose-config")).status_code == (
        200 if sensitive else 403
    )
    assert reader.await_count == int(sensitive)


async def test_configuration_unavailable_and_paused_states(db, client, monkeypatch):
    await seed_user(db)
    server = await seed_server(db)
    resource = container(server, data=metadata(files=[]))
    db.add(resource)
    await db.commit()
    reader = AsyncMock(side_effect=asyncssh.SFTPFailure("private server detail"))
    monkeypatch.setattr("app.api.read_config_files", reader)
    await sign_in(client)
    response = await client.get(f"/api/resources/{resource.id}/compose-config")
    assert response.status_code == 200 and response.json()["files"] == []
    reader.assert_not_awaited()
    resource.data = {"compose": metadata()}
    await db.commit()
    response = await client.get(f"/api/resources/{resource.id}/compose-config")
    assert response.status_code == 502 and "private server detail" not in response.text
    server.enabled = False
    await db.commit()
    assert (await client.get(f"/api/resources/{resource.id}/compose-config")).status_code == 409


async def test_sftp_reads_real_files_and_reports_missing_files(tmp_path, monkeypatch):
    (tmp_path / "compose.yaml").write_text("services:\n  web:\n    image: nginx\n")
    (tmp_path / "oversized.yaml").write_bytes(b"x" * (compose.MAX_FILE_BYTES + 1))
    (tmp_path / "binary.yaml").write_bytes(b"\xff")
    (tmp_path / "folder").mkdir()

    class SSHServer(asyncssh.SSHServer):
        def begin_auth(self, username):
            return False

    ssh = await asyncssh.create_server(
        SSHServer,
        "127.0.0.1",
        0,
        server_host_keys=[asyncssh.generate_private_key("ssh-ed25519")],
        sftp_factory=lambda channel: asyncssh.SFTPServer(channel, chroot=str(tmp_path)),
    )

    @asynccontextmanager
    async def connect_fixture(server):
        async with asyncssh.connect("127.0.0.1", port=ssh.get_port(), known_hosts=None) as connection:
            yield connection

    monkeypatch.setattr(compose, "connect", connect_fixture)
    try:
        files = await compose.read_config_files(
            None, ["/compose.yaml", "/missing.yaml", "/oversized.yaml", "/binary.yaml", "/folder"]
        )
        assert files[0]["content"] == "services:\n  web:\n    image: nginx\n"
        assert "not found" in files[1]["error"]
        assert "size limit" in files[2]["error"]
        assert "UTF-8" in files[3]["error"]
        assert "regular file" in files[4]["error"]
    finally:
        ssh.close()
        await ssh.wait_closed()


async def test_sftp_enforces_read_budget_and_permission_errors(monkeypatch):
    opened = []

    class SFTP:
        async def stat(self, path):
            if path == "/denied":
                raise asyncssh.SFTPPermissionDenied("secret detail")
            return SimpleNamespace(permissions=stat.S_IFREG | 0o600, size=None)

        @asynccontextmanager
        async def open(self, path, mode):
            opened.append(path)
            # File grew since stat; still bounded by read(n).
            yield SimpleNamespace(read=AsyncMock(side_effect=lambda n: b"x" * n))

    @asynccontextmanager
    async def sftp():
        yield SFTP()

    @asynccontextmanager
    async def connection(server):
        yield SimpleNamespace(start_sftp_client=sftp)

    monkeypatch.setattr(compose, "connect", connection)
    monkeypatch.setattr(compose, "MAX_TOTAL_BYTES", 10)
    files = await compose.read_config_files(None, ["/denied", "/growing", "/next"])
    assert "cannot read" in files[0]["error"]
    assert "size limit" in files[1]["error"]
    assert "total read size" in files[2]["error"]
    assert opened == ["/growing"]
    assert all(file["content"] is None for file in files)
