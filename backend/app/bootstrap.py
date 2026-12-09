import asyncio

from sqlalchemy import select

from .config import settings
from .db import Rule, User, engine, sessions
from .security import cipher, passwords


async def bootstrap():
    cipher()  # Fail early if the vault key is missing or malformed.
    async with sessions() as db:
        if not await db.scalar(select(User.id).limit(1)):
            config = settings()
            password = config.secret(config.bootstrap_password_file)
            if len(password) < 12:
                raise ValueError("Bootstrap password must contain at least 12 characters")
            db.add(
                User(
                    username=config.bootstrap_username,
                    password_hash=passwords.hash(password),
                    role="admin",
                    sensitive=True,
                )
            )
            for name, metric, threshold, duration, severity in [
                ("SSH connection unavailable", "server_unreachable", 0, 60, "critical"),
                ("Monitoring data stale", "data_stale", 0, 90, "warning"),
                ("Container health check failing", "unhealthy", 0, 30, "critical"),
                ("Container memory pressure", "memory_percent", 90, 120, "warning"),
                ("RabbitMQ memory alarm", "memory_alarm", 0, 30, "critical"),
                ("RabbitMQ disk alarm", "disk_alarm", 0, 30, "critical"),
            ]:
                db.add(
                    Rule(name=name, metric=metric, threshold=threshold, duration=duration, severity=severity)
                )
            await db.commit()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(bootstrap())
