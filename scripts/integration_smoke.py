"""Local integration harness: verified SSH -> actual Docker / RabbitMQ metadata.

Requires Compose running and an isolated RabbitMQ fixture at 127.0.0.1:15673.
Docker lifecycle testing is restricted to a newly created disposable emitter container.
RabbitMQ fixture topology is created and removed by this harness, never by the application.
"""

import asyncio
import json
import os
from pathlib import Path
import secrets
import subprocess

import asyncssh
import httpx

ROOT = Path(__file__).resolve().parents[1]


async def main():
    host_key = asyncssh.generate_private_key("ssh-ed25519")
    client_key = asyncssh.generate_private_key("ssh-ed25519")
    passphrase = secrets.token_urlsafe(12)
    key = client_key.export_private_key(passphrase=passphrase).decode()
    gateway = subprocess.check_output(
        ["docker", "network", "inspect", "bridge", "--format", "{{(index .IPAM.Config 0).Gateway}}"],
        text=True,
    ).strip()
    vhost = "tw-smoke-" + secrets.token_hex(4)
    user = "tw-observer-" + secrets.token_hex(4)
    broker_password = secrets.token_urlsafe(20)
    emitter_name = "tw-smoke-emitter-" + secrets.token_hex(4)
    subprocess.run(
        [
            "docker",
            "run",
            "-d",
            "--name",
            emitter_name,
            "node:22-alpine",
            "node",
            "-e",
            'setInterval(()=>console.log("fixture heartbeat"),1000)',
        ],
        check=True,
        capture_output=True,
    )
    connections = set()

    class SSHServer(asyncssh.SSHServer):
        def connection_made(self, connection):
            self.connection = connection
            connections.add(connection)

        def connection_lost(self, exc):
            connections.discard(self.connection)

        def begin_auth(self, username):
            return True

        def public_key_auth_supported(self):
            return True

        def validate_public_key(self, username, key):
            return username == "monitor" and key == client_key.convert_to_public()

        def unix_connection_requested(self, path):
            return path == "/var/run/docker.sock"

        def connection_requested(self, host, port, origin, origin_port):
            return host == "127.0.0.1" and port == 15673

    ssh = await asyncssh.create_server(SSHServer, gateway, 0, server_host_keys=[host_key])
    server_id = None
    async with (
        httpx.AsyncClient(
            base_url="http://127.0.0.1:15673", auth=("fixture", "local-fixture-only"), timeout=20
        ) as broker,
        httpx.AsyncClient(base_url="http://localhost:8080", timeout=30) as app,
    ):
        try:
            for _ in range(30):
                try:
                    response = await broker.get("/api/overview")
                    if response.status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(2)
            response = await broker.put(f"/api/vhosts/{vhost}", json={})
            response.raise_for_status()
            for queue in ("orders", "orders.dlq"):
                (
                    await broker.put(
                        f"/api/queues/{vhost}/{queue}",
                        json={"durable": True, "auto_delete": False, "arguments": {}},
                    )
                ).raise_for_status()
            for _ in range(3):
                (
                    await broker.post(
                        f"/api/exchanges/{vhost}/amq.default/publish",
                        json={
                            "properties": {},
                            "routing_key": "orders",
                            "payload": "fixture-only",
                            "payload_encoding": "string",
                        },
                    )
                ).raise_for_status()
            (
                await broker.put(
                    f"/api/users/{user}", json={"password": broker_password, "tags": "monitoring"}
                )
            ).raise_for_status()
            # Empty configure/write/read regexes disallow consuming or changing queue flow.
            (
                await broker.put(
                    f"/api/permissions/{vhost}/{user}", json={"configure": "^$", "write": "^$", "read": "^$"}
                )
            ).raise_for_status()
            response = await app.post(
                "/api/auth/login",
                json={"username": "admin", "password": (ROOT / "secrets/admin_password").read_text().strip()},
            )
            response.raise_for_status()
            app.headers["X-CSRF-Token"] = response.json()["csrf"]
            response = await app.post(
                "/api/servers",
                json={
                    "name": "Local integration fixture",
                    "host": gateway,
                    "port": ssh.get_port(),
                    "username": "monitor",
                    "private_key": key,
                    "passphrase": passphrase,
                    "fingerprint": host_key.get_fingerprint(),
                    "tags": ["test"],
                    "rabbit": {
                        "host": "127.0.0.1",
                        "port": 15673,
                        "username": user,
                        "password": broker_password,
                    },
                },
            )
            response.raise_for_status()
            server_id = response.json()["id"]
            print("Registered ephemeral SSH fixture; waiting for real provider observations", flush=True)
            for _ in range(45):
                await asyncio.sleep(2)
                response = await app.get("/api/resources", params={"server_id": server_id})
                response.raise_for_status()
                resources = response.json()
                containers = [r for r in resources if r["provider"] == "docker"]
                queues = [r for r in resources if r["kind"] == "queue" and r["data"].get("vhost") == vhost]
                if containers and len(queues) == 2:
                    break
            else:
                status = (await app.get("/api/servers")).json()
                raise AssertionError([(s["name"], s["state"], s["detail"]) for s in status])
            order = next(r for r in queues if r["name"] == "orders")
            assert order["data"]["messages"] == 3, order["data"]
            assert order["data"]["messages_ready"] == 3
            assert order["data"]["messages_unacknowledged"] == 0
            assert order["data"]["consumers"] == 0
            print(
                f"Collected {len(containers)} actual Docker containers and 2 fixture queues; all 3 messages remain ready",
                flush=True,
            )
            emitter = next(r for r in containers if r["name"] == emitter_name)
            response = await app.post(
                f"/api/resources/{emitter['id']}/operations", json={"action": "restart", "confirmed": True}
            )
            response.raise_for_status()
            operation_id = response.json()["id"]
            for _ in range(20):
                await asyncio.sleep(1)
                operations = (await app.get("/api/operations")).json()
                operation = next(o for o in operations if o["id"] == operation_id)
                if operation["state"] not in {"pending", "running"}:
                    break
            assert operation["state"] == "succeeded", operation
            print("Audited Docker restart verified on disposable emitter only", flush=True)
            previous_seen = next(s for s in (await app.get("/api/servers")).json() if s["id"] == server_id)[
                "last_seen"
            ]
            for connection in list(connections):
                connection.close()
            for _ in range(30):
                await asyncio.sleep(1)
                current = next(s for s in (await app.get("/api/servers")).json() if s["id"] == server_id)
                if current["state"] == "connected" and current["last_seen"] != previous_seen:
                    break
            else:
                raise AssertionError("Monitoring did not reconnect after SSH transport loss")
            print("Automatic SSH reconnection and fresh collection verified", flush=True)
            for _ in range(15):
                log_response = await app.get("/api/logs", params={"server_id": server_id})
                if log_response.json()["items"]:
                    print("Docker live log ingestion verified", flush=True)
                    break
                await asyncio.sleep(2)
            else:
                raise AssertionError("No Docker logs ingested")
            (ROOT / "artifacts").mkdir(exist_ok=True)
            (ROOT / "artifacts/integration-result.json").write_text(
                json.dumps(
                    {
                        "containers": len(containers),
                        "queue_messages_ready": order["data"]["messages_ready"],
                        "read_only": True,
                    },
                    indent=2,
                )
            )
            if os.environ.get("TW_SMOKE_BROWSER") == "1":
                from browser_smoke import main as browser_smoke

                await browser_smoke()
        finally:
            if server_id:
                await app.patch(f"/api/servers/{server_id}", json={"enabled": False})
                for _ in range(30):
                    await asyncio.sleep(1)
                    response = await app.delete(f"/api/servers/{server_id}")
                    if response.status_code in (200, 404):
                        break
            await broker.delete(f"/api/vhosts/{vhost}")
            await broker.delete(f"/api/users/{user}")
            ssh.close()
            await ssh.wait_closed()
            subprocess.run(["docker", "rm", "-f", emitter_name], check=True, capture_output=True)
    print("Integration smoke passed; ephemeral resources removed", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
