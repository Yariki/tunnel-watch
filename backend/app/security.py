import hashlib
import json
import secrets
from datetime import UTC, datetime
from functools import lru_cache

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from cryptography.fernet import Fernet
from fastapi import Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .db import Session, User, get_db

passwords = PasswordHasher()
DUMMY_HASH = passwords.hash(secrets.token_urlsafe(32))


@lru_cache
def cipher():
    return Fernet(settings().secret(settings().encryption_key_file).encode())


def seal(value: dict) -> str:
    return "v1:" + cipher().encrypt(json.dumps(value).encode()).decode()


def unseal(value: str) -> dict:
    if not value.startswith("v1:"):
        raise ValueError("Unsupported credential version")
    return json.loads(cipher().decrypt(value[3:].encode()))


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def verify_password(encoded, password):
    try:
        return passwords.verify(encoded or DUMMY_HASH, password)
    except VerificationError:
        return False


def aware(value):
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def permitted(user: User, server_id: str):
    return user.role == "admin" or user.server_ids is None or server_id in user.server_ids


async def current_user(request: Request, db: AsyncSession = Depends(get_db)) -> User:
    token = request.cookies.get("tw_session", "")
    session = await db.get(Session, digest(token))
    if not session or aware(session.expires) <= datetime.now(UTC):
        raise HTTPException(401, "Sign in required")
    user = await db.get(User, session.user_id)
    if not user or not user.active:
        raise HTTPException(401, "Account disabled")
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        if not secrets.compare_digest(request.headers.get("x-csrf-token", ""), session.csrf):
            raise HTTPException(403, "Invalid CSRF token")
    request.state.session = session
    return user


def require(*roles):
    async def dependency(user: User = Depends(current_user)):
        if user.role not in roles:
            raise HTTPException(403, "Insufficient permissions")
        return user

    return dependency


def scope(query, column, user):
    if user.role != "admin" and user.server_ids is not None:
        query = query.where(column.in_(user.server_ids))
    return query
