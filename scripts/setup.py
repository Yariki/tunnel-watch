"""Generate local deployment secrets without printing them or replacing existing files."""

import base64
import os
from pathlib import Path
import secrets

root = Path(__file__).resolve().parents[1]
directory = root / "secrets"
directory.mkdir(mode=0o700, exist_ok=True)


def write_new(path, value, mode=0o600):
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    except FileExistsError:
        print(f"Preserved {path.relative_to(root)}")
        return
    with os.fdopen(fd, "w") as handle:
        handle.write(value + "\n")
    print(f"Created {path.relative_to(root)}")


# Compose bind-mounted secrets must be readable by the unprivileged application UID.
# The parent directory is 0700, protecting these files from other host users.
write_new(directory / "encryption_key", base64.urlsafe_b64encode(os.urandom(32)).decode(), 0o644)
write_new(directory / "admin_password", secrets.token_urlsafe(24), 0o644)
template = (
    (root / ".env.example").read_text().replace("replace-with-a-random-value", secrets.token_urlsafe(32))
)
write_new(root / ".env", template)
print("Start: docker compose up --build -d")
print("Sign in as admin using the password in secrets/admin_password.")
