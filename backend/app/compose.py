"""Read Compose source files on demand without executing remote commands."""

import asyncio
import posixpath
import stat

import asyncssh

from .transport import connect

MAX_FILES = 16
MAX_FILE_BYTES = 256 * 1024
MAX_TOTAL_BYTES = 1024 * 1024


def config_paths(metadata):
    paths = []
    for compose in metadata:
        for path in compose.get("config_files", []):
            if not posixpath.isabs(path):
                path = posixpath.join(compose.get("working_dir") or "", path)
            if not posixpath.isabs(path) or "\x00" in path:
                continue
            path = posixpath.normpath(path)
            if path not in paths:
                paths.append(path)
    return paths


async def read_config_files(server, paths):
    files = []
    total = 0
    async with asyncio.timeout(30):
        async with connect(server) as connection:
            async with connection.start_sftp_client() as sftp:
                for path in paths[:MAX_FILES]:
                    result = {"path": path, "content": None, "error": None}
                    files.append(result)
                    try:
                        if total >= MAX_TOTAL_BYTES:
                            result["error"] = "Configuration exceeds the total read size limit."
                            continue
                        attrs = await sftp.stat(path)
                        if attrs.permissions is None or not stat.S_ISREG(attrs.permissions):
                            result["error"] = "Not a regular file."
                            continue
                        remaining = min(MAX_FILE_BYTES, MAX_TOTAL_BYTES - total)
                        if attrs.size is not None and attrs.size > remaining:
                            result["error"] = "Configuration exceeds the read size limit."
                            continue
                        async with sftp.open(path, "rb") as source:
                            content = await source.read(remaining + 1)
                        total += len(content)
                        if len(content) > remaining:
                            result["error"] = "Configuration exceeds the read size limit."
                        else:
                            result["content"] = content.decode("utf-8-sig")
                    except asyncssh.SFTPNoSuchFile:
                        result["error"] = "File not found on the monitored server."
                    except asyncssh.SFTPPermissionDenied:
                        result["error"] = "The SSH account cannot read this file."
                    except (asyncssh.SFTPError, OSError, UnicodeError):
                        result["error"] = "Unable to read this file as UTF-8 text."
    return files
