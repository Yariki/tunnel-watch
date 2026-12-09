import hashlib
import json
import re
from datetime import datetime

from .config import settings
from .db import now

SECRET = re.compile(
    r'(?i)((?:password|passwd|token|secret|api[_-]?key|authorization)\s*[=:]\s*["\']?)([^\s,"\'}]+)'
)
BEARER = re.compile(r"(?i)\bBearer\s+[a-zA-Z0-9._~+/=-]+")
URI_PASSWORD = re.compile(r"(\w+://[^\s/:]+:)[^\s@]+(@)")


def redact(message):
    message = URI_PASSWORD.sub(r"\1[REDACTED]\2", message)
    message = BEARER.sub("Bearer [REDACTED]", message)
    return SECRET.sub(r"\1[REDACTED]", message)


def parse_log(line):
    stamp, _, message = line.partition(" ")
    try:
        at = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        at, message = now(), line
    level = "info"
    try:
        parsed = json.loads(message)
        if isinstance(parsed, dict):
            level = str(parsed.get("level", parsed.get("severity", "info"))).lower()
    except (ValueError, TypeError):
        pass
    if re.search(r"\b(error|exception|fatal|panic|traceback)\b", message, re.IGNORECASE):
        level = "error"
    elif re.search(r"\b(warn|warning)\b", message, re.IGNORECASE):
        level = "warning"
    safe = redact(message)
    encoded = safe.encode()
    if len(encoded) > settings().max_log_bytes:
        safe = encoded[: settings().max_log_bytes].decode("utf-8", "ignore") + " …[truncated]"
    return at, level[:20], safe, hashlib.sha256(line.encode()).hexdigest()


def signature(message):
    return re.sub(r"\b(?:[0-9a-f]{8,}|\d+)\b", "?", message.lower())[:200]
