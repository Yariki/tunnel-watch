import os
import tempfile
from pathlib import Path

import pytest
import httpx
from cryptography.fernet import Fernet

directory = tempfile.TemporaryDirectory(prefix="tw-test-secrets-")
keyfile = Path(directory.name) / "key"
keyfile.write_bytes(Fernet.generate_key())
os.environ["TW_DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["TW_ENCRYPTION_KEY_FILE"] = str(keyfile)
os.environ["TW_PUBLIC_ORIGIN"] = "http://test"

from app.db import Base, engine, sessions  # noqa: E402
from app.api import app  # noqa: E402


@pytest.fixture(autouse=True)
async def database():
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    yield
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)


@pytest.fixture
async def db():
    async with sessions() as session:
        yield session


@pytest.fixture
async def client():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client
