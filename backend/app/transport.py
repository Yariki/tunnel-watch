from contextlib import asynccontextmanager
import asyncio

import asyncssh

from .security import unseal


class PinnedClient(asyncssh.SSHClient):
    def __init__(self, fingerprint):
        self.fingerprint = fingerprint

    def validate_host_public_key(self, host, addr, port, key):
        return key.get_fingerprint("sha256") == self.fingerprint


@asynccontextmanager
async def connect(server):
    secret = unseal(server.credentials)
    key = await asyncio.to_thread(
        asyncssh.import_private_key, secret["private_key"], passphrase=secret.get("passphrase") or None
    )
    async with asyncssh.connect(
        server.host,
        port=server.port,
        username=server.username,
        client_keys=[key],
        agent_path=None,
        known_hosts=(),
        client_factory=lambda: PinnedClient(server.fingerprint),
        password=None,
        preferred_auth="publickey",
        connect_timeout=10,
        login_timeout=15,
        keepalive_interval=15,
        keepalive_count_max=3,
    ) as connection:
        yield connection
