import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginIn(Strict):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=1024)


class ProbeIn(Strict):
    host: str = Field(min_length=1, max_length=253, pattern=r"^[a-zA-Z0-9.:_-]+$")
    port: int = Field(default=22, ge=1, le=65535)


class RabbitConfig(Strict):
    host: str = Field(default="127.0.0.1", pattern=r"^[a-zA-Z0-9.:_-]+$")
    port: int = Field(default=15672, ge=1, le=65535)
    tls: bool = False
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=1024)


class ServerIn(ProbeIn):
    name: str = Field(min_length=1, max_length=120)
    username: str = Field(min_length=1, max_length=100)
    fingerprint: str = Field(pattern=r"^SHA256:[A-Za-z0-9+/]{43}=?$")
    private_key: str = Field(min_length=30, max_length=32768)
    passphrase: str = Field(default="", max_length=1024)
    tags: list[str] = Field(default_factory=list, max_length=20)
    docker_enabled: bool = True
    docker_socket: str = Field(default="/var/run/docker.sock", pattern=r"^/[a-zA-Z0-9_./-]+$", max_length=300)
    rabbit: RabbitConfig | None = None


class ServerPatch(Strict):
    enabled: bool | None = None
    name: str | None = Field(default=None, min_length=1, max_length=120)
    tags: list[str] | None = Field(default=None, max_length=20)
    maintenance_until: datetime | None = None


class UserIn(LoginIn):
    password: str = Field(min_length=12, max_length=1024)
    role: Literal["viewer", "operator", "admin"] = "viewer"
    server_ids: list[str] | None = None
    sensitive: bool = False


class UserPatch(Strict):
    role: Literal["viewer", "operator", "admin"] | None = None
    active: bool | None = None
    server_ids: list[str] | None = None
    sensitive: bool | None = None
    password: str | None = Field(default=None, min_length=12, max_length=1024)


class OperationIn(Strict):
    action: Literal["start", "stop", "restart"]
    confirmed: Literal[True]


METRICS = {
    "server_unreachable",
    "data_stale",
    "cpu_percent",
    "memory_percent",
    "restart_count",
    "restarts_5m",
    "network_rx_bytes_per_second",
    "network_tx_bytes_per_second",
    "block_read_bytes_per_second",
    "block_write_bytes_per_second",
    "unhealthy",
    "messages",
    "messages_ready",
    "messages_unacknowledged",
    "consumers",
    "memory_alarm",
    "disk_alarm",
    "error_logs",
}


class RuleIn(Strict):
    name: str = Field(min_length=1, max_length=120)
    metric: str
    operator: Literal["gt", "gte", "lt", "lte", "eq"] = "gt"
    threshold: float = Field(allow_inf_nan=False)
    duration: int = Field(default=60, ge=0, le=86400)
    cooldown: int = Field(default=900, ge=30, le=604800)
    severity: Literal["info", "warning", "critical"] = "warning"
    enabled: bool = True
    server_ids: list[str] = Field(default_factory=list)
    container_ids: list[str] = Field(default_factory=list)

    @field_validator("metric")
    @classmethod
    def metric_known(cls, value):
        if value not in METRICS:
            raise ValueError("Unsupported metric")
        return value


class ChannelIn(Strict):
    name: str = Field(min_length=1, max_length=120)
    kind: Literal["webhook", "ntfy", "email"]
    config: dict
    enabled: bool = True

    @field_validator("config")
    @classmethod
    def validate_config(cls, value, info):
        kind = info.data.get("kind")
        if kind in {"webhook", "ntfy"}:
            if not re.match(r"^https?://[^\s]+$", value.get("url", "")):
                raise ValueError("An http(s) URL is required")
        elif kind == "email":
            if not all(value.get(key) for key in ("hostname", "sender", "recipients")):
                raise ValueError("hostname, sender and recipients are required")
            if not isinstance(value["recipients"], list):
                raise ValueError("recipients must be a list")
        return value
