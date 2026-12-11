import asyncio
from types import SimpleNamespace

import asyncssh
import httpx
import pytest

from app.providers.docker import resource_metrics
from app.providers.docker import DockerProvider
from app.providers.docker_metrics import DockerMetricHistory
from app.providers.rabbitmq import RabbitMQProvider
from app.security import seal
from app.transport import connect


async def test_rabbitmq_metadata_requests_are_all_gets_and_paginated():
    requests = []

    def respond(request):
        requests.append(request)
        assert request.method == "GET"
        path = request.url.path
        if path == "/api/overview":
            body = {"object_totals": {"queues": 2}, "queue_totals": {"messages": 9}}
        elif path == "/api/queues":
            page = int(request.url.params["page"])
            body = {
                "page_count": 2,
                "items": [
                    {
                        "name": f"queue-{page}",
                        "vhost": "/",
                        "messages": page * 3,
                        "messages_ready": page * 2,
                        "messages_unacknowledged": page,
                        "consumers": 1,
                        "message_stats": {"publish_details": {"rate": 2.5}},
                    }
                ],
            }
        elif path == "/api/nodes":
            body = [{"name": "rabbit@one", "running": True, "mem_alarm": True, "disk_free_alarm": False}]
        else:
            body = []
        return httpx.Response(200, json=body)

    client = httpx.AsyncClient(base_url="http://broker", transport=httpx.MockTransport(respond))
    provider = RabbitMQProvider(client)
    result = await provider.collect()
    queues = [r for r in result if r.kind == "queue"]
    assert len(queues) == 2
    assert queues[1].metrics["messages_unacknowledged"] == 2
    assert queues[0].data["publish_rate"] == 2.5
    assert next(r for r in result if r.kind == "node").state == "alarm"
    assert {r.url.path for r in requests} == {
        "/api/overview",
        "/api/queues",
        "/api/exchanges",
        "/api/vhosts",
        "/api/nodes",
        "/api/bindings",
        "/api/consumers",
        "/api/connections",
    }
    await provider.close()


async def test_rabbitmq_permission_failure_is_not_empty_inventory():
    client = httpx.AsyncClient(
        base_url="http://broker",
        transport=httpx.MockTransport(lambda request: httpx.Response(403, json={"error": "not_authorised"})),
    )
    with pytest.raises(httpx.HTTPStatusError):
        await RabbitMQProvider(client).collect()
    await client.aclose()


def test_container_cpu_memory_and_io_accounting():
    previous = {"cpu_stats": {"cpu_usage": {"total_usage": 100}, "system_cpu_usage": 1000}}
    current = {
        "cpu_stats": {"cpu_usage": {"total_usage": 150}, "system_cpu_usage": 1200, "online_cpus": 4},
        "memory_stats": {"usage": 800, "limit": 1000, "stats": {"inactive_file": 200}},
        "networks": {"eth0": {"rx_bytes": 50, "tx_bytes": 20}},
    }
    result = resource_metrics(current, previous)
    assert result["cpu_percent"] == 100
    assert result["memory_percent"] == 60
    assert result["network_rx_bytes"] == 50


def test_stopped_container_does_not_report_old_health_failure():
    import threading

    provider = DockerProvider.__new__(DockerProvider)
    provider.stop = threading.Event()
    provider.previous = {}
    provider.metric_history = DockerMetricHistory(45)
    provider.ensure_stream = lambda key, retry_completed=False: False
    container = SimpleNamespace(
        id="stopped",
        name="stopped",
        attrs={
            "State": {"Running": False, "Status": "exited", "Health": {"Status": "unhealthy"}},
            "Config": {
                "Image": "fixture",
                "Labels": {
                    "com.docker.compose.project": "fixture-project",
                    "com.docker.compose.service": "worker",
                },
            },
        },
    )
    provider.client = SimpleNamespace(containers=SimpleNamespace(list=lambda **kwargs: [container]))
    result = provider.collect_sync()
    assert result[0].state == "exited"
    assert result[0].metrics["unhealthy"] == 0
    assert result[0].data["compose"]["project"] == "fixture-project"
    assert result[0].data["compose"]["service"] == "worker"


async def test_sdk_timeout_does_not_spawn_overlapping_collection_threads():
    import threading

    gate = threading.Event()
    calls = []
    provider = DockerProvider.__new__(DockerProvider)
    provider.collect_task = None

    def collect():
        calls.append(1)
        gate.wait(timeout=2)
        return []

    provider.collect_sync = collect
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(provider.collect(), timeout=0.05)
    second = asyncio.create_task(provider.collect())
    await asyncio.sleep(0.05)
    gate.set()
    assert await second == []
    assert len(calls) == 1


async def test_encrypted_private_key_pinned_ssh_and_unix_forwarding(tmp_path):
    host_key = asyncssh.generate_private_key("ssh-ed25519")
    client_key = asyncssh.generate_private_key("ssh-ed25519")
    remote_socket = str(tmp_path / "remote.sock")

    class SSHServer(asyncssh.SSHServer):
        def begin_auth(self, username):
            return True

        def public_key_auth_supported(self):
            return True

        def validate_public_key(self, username, key):
            return username == "monitor" and key == client_key.convert_to_public()

        def unix_connection_requested(self, path):
            return path == remote_socket

    async def echo(reader, writer):
        writer.write(await reader.read(50))
        await writer.drain()
        writer.close()

    echo_server = await asyncio.start_unix_server(echo, remote_socket)
    ssh = await asyncssh.create_server(SSHServer, "127.0.0.1", 0, server_host_keys=[host_key])
    server = SimpleNamespace(
        host="127.0.0.1",
        port=ssh.get_port(),
        username="monitor",
        fingerprint=host_key.get_fingerprint(),
        credentials=seal(
            {
                "private_key": client_key.export_private_key(passphrase="encrypted-key").decode(),
                "passphrase": "encrypted-key",
            }
        ),
    )
    try:
        async with connect(server) as connection:
            listener = await connection.forward_local_path(str(tmp_path / "local.sock"), remote_socket)
            reader, writer = await asyncio.open_unix_connection(str(tmp_path / "local.sock"))
            writer.write(b"verified tunnel")
            await writer.drain()
            assert await reader.read(50) == b"verified tunnel"
            writer.close()
            await writer.wait_closed()
            listener.close()
            await listener.wait_closed()
        server.fingerprint = asyncssh.generate_private_key("ssh-ed25519").get_fingerprint()
        with pytest.raises(asyncssh.HostKeyNotVerifiable):
            async with connect(server):
                pytest.fail("An untrusted host key must not be accepted")
    finally:
        ssh.close()
        await ssh.wait_closed()
        echo_server.close()
        await echo_server.wait_closed()
