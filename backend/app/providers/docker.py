import asyncio
import queue
import threading
from time import monotonic
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import docker

from .base import Observation
from .docker_metrics import DockerMetricHistory
from ..config import settings


def compose_metadata(attrs):
    """Use Compose identity labels, never infer membership from container names."""
    labels = attrs.get("Config", {}).get("Labels") or {}
    prefix = "com.docker.compose."
    project = labels.get(prefix + "project")
    if not project:
        return None
    return {
        "project": project,
        "service": labels.get(prefix + "service"),
        "container_number": labels.get(prefix + "container-number"),
        "oneoff": str(labels.get(prefix + "oneoff", "false")).lower() == "true",
        "version": labels.get(prefix + "version"),
        "working_dir": labels.get(prefix + "project.working_dir"),
        "config_files": [
            path.strip()
            for path in (labels.get(prefix + "project.config_files") or "").split(",")
            if path.strip()
        ],
        "config_hash": labels.get(prefix + "config-hash"),
    }


def resource_metrics(stats, previous):
    cpu = stats.get("cpu_stats", {})
    old = previous.get("cpu_stats", {}) if previous else stats.get("precpu_stats", {})
    delta = cpu.get("cpu_usage", {}).get("total_usage", 0) - old.get("cpu_usage", {}).get("total_usage", 0)
    system = cpu.get("system_cpu_usage", 0) - old.get("system_cpu_usage", 0)
    cpus = cpu.get("online_cpus") or len(cpu.get("cpu_usage", {}).get("percpu_usage", [])) or 1
    memory = stats.get("memory_stats", {})
    cache = memory.get("stats", {}).get(
        "inactive_file", memory.get("stats", {}).get("total_inactive_file", 0)
    )
    used = max(0, memory.get("usage", 0) - cache)
    limit = memory.get("limit", 0)
    networks = stats.get("networks", {}).values()
    block = stats.get("blkio_stats", {}).get("io_service_bytes_recursive") or []
    return {
        "cpu_percent": max(0, delta / system * cpus * 100) if system > 0 and delta >= 0 else 0,
        "memory_bytes": used,
        "memory_limit": limit,
        "memory_percent": used / limit * 100 if limit else 0,
        "network_rx_bytes": sum(n.get("rx_bytes", 0) for n in networks),
        "network_tx_bytes": sum(n.get("tx_bytes", 0) for n in networks),
        "block_read_bytes": sum(n.get("value", 0) for n in block if n.get("op", "").lower() == "read"),
        "block_write_bytes": sum(n.get("value", 0) for n in block if n.get("op", "").lower() == "write"),
    }


class DockerProvider:
    def __init__(self, socket_path, stream_slots, cursors=None):
        self.client = docker.DockerClient(base_url=f"unix://{socket_path}", version="auto", timeout=10)
        self.stream_slots = stream_slots
        self.cursors = cursors or {}
        self.previous = {}
        self.metric_history = DockerMetricHistory(settings().poll_seconds * 3)
        self.messages = queue.Queue(maxsize=2000)
        self.stop = threading.Event()
        self.streams = {}
        self.futures = {}
        self.completed_streams = set()
        self.pool = ThreadPoolExecutor(max_workers=32, thread_name_prefix="docker-stream")
        self.dropped = 0
        self.last_event = int(datetime.now().timestamp())
        self.collect_task = None

    def emit(self, kind, data, durable=False):
        if durable:
            while not self.stop.is_set():
                try:
                    self.messages.put((kind, data), timeout=0.5)
                    return
                except queue.Full:
                    continue
            return
        try:
            self.messages.put_nowait((kind, data))
        except queue.Full:
            self.dropped += 1

    def follow(self, container_id):
        stream = None
        try:
            if container_id == "__events__":
                stream = self.client.events(decode=True, since=self.last_event)
            else:
                # Start from the complete log history Docker still retains. On reconnect,
                # replay the last stored second too: Docker's `since` cursor is second
                # precision, so the overlap protects lines sharing the boundary second.
                # The worker deduplicates the overlap before storing it.
                options = {"timestamps": True, "stream": True, "follow": True, "tail": "all"}
                if container_id in self.cursors:
                    options["since"] = max(0, self.cursors[container_id] - 1)
                stream = self.client.api.logs(container_id, **options)
            self.streams[container_id] = stream
            for chunk in stream:
                if self.stop.is_set():
                    break
                if container_id == "__events__":
                    self.last_event = chunk.get("time", self.last_event)
                    is_container = chunk.get("Type", "container") == "container"
                    actor = chunk.get("Actor", {})
                    self.emit(
                        "docker.event",
                        {
                            "container_id": actor.get("ID", chunk.get("id", "")) if is_container else None,
                            "container_name": actor.get("Attributes", {}).get("name")
                            if is_container
                            else None,
                            "action": chunk.get("Action", chunk.get("status", "")),
                            "time": chunk.get("time"),
                            "type": chunk.get("Type", "container"),
                        },
                    )
                else:
                    for line in chunk.decode("utf-8", "replace").splitlines():
                        self.emit(
                            "log",
                            {"container_id": container_id, "line": line[: settings().max_log_bytes + 100]},
                            durable=True,
                        )
            else:
                if container_id != "__events__":
                    self.completed_streams.add(container_id)
        except Exception as exc:
            self.completed_streams.discard(container_id)
            self.emit("collection.gap", {"container_id": container_id, "reason": type(exc).__name__})
        finally:
            if stream is not None:
                stream.close()
            self.streams.pop(container_id, None)
            self.stream_slots.release()

    def ensure_stream(self, key, retry_completed=False):
        future = self.futures.get(key)
        if future and not future.done():
            return True
        if key in self.completed_streams and not retry_completed:
            return True
        if retry_completed:
            self.completed_streams.discard(key)
        if len([f for f in self.futures.values() if not f.done()]) >= 32:
            return False
        if self.stream_slots.acquire(blocking=False):
            self.futures[key] = self.pool.submit(self.follow, key)
            return True
        return False

    def collect_sync(self):
        observations = []
        self.ensure_stream("__events__")
        containers = self.client.containers.list(all=True)
        identifiers = {container.id for container in containers}
        self.metric_history.retain(identifiers)
        for identifier in self.previous.keys() - identifiers:
            del self.previous[identifier]
        for container in containers:
            if self.stop.is_set():
                break
            attrs = container.attrs
            state = attrs.get("State", {})
            health = state.get("Health", {}).get("Status", "none")
            metrics = {
                "restart_count": attrs.get("RestartCount", 0),
                "unhealthy": int(bool(state.get("Running")) and health == "unhealthy"),
            }
            metrics.update(self.metric_history.sample_restarts(
                container.id, attrs.get("RestartCount"), monotonic()
            ))
            data = {
                "image": attrs.get("Config", {}).get("Image"),
                "health": health,
                "ports": attrs.get("NetworkSettings", {}).get("Ports", {}),
                "networks": list(attrs.get("NetworkSettings", {}).get("Networks", {})),
                "started_at": state.get("StartedAt"),
                "exit_code": state.get("ExitCode"),
                "rabbitmq_candidate": "rabbitmq" in attrs.get("Config", {}).get("Image", "").lower(),
            }
            compose = compose_metadata(attrs)
            if compose:
                data["compose"] = compose
            stats = None
            if state.get("Running"):
                try:
                    stats = container.stats(stream=False, one_shot=True)
                    metrics.update(resource_metrics(stats, self.previous.get(container.id)))
                    self.previous[container.id] = stats
                except docker.errors.DockerException:
                    data["metrics_unavailable"] = True
            if stats is None:
                self.previous.pop(container.id, None)
            metrics.update(self.metric_history.sample_io(
                container.id, (state.get("StartedAt"), attrs.get("RestartCount")), stats, monotonic()
            ))
            # Docker returns retained history even for stopped containers. Such a stream
            # ends after backfill and is kept complete until the container runs again.
            data["logs_streaming"] = self.ensure_stream(container.id, retry_completed=bool(state.get("Running")))
            data.update(metrics)
            observations.append(
                Observation(
                    container.id, container.name, "container", state.get("Status", "unknown"), data, metrics
                )
            )
        return observations

    async def collect(self):
        # Cancelling an asyncio wrapper cannot stop a blocking SDK thread. Reuse the
        # outstanding task after a timeout instead of launching overlapping polls.
        if self.collect_task is None or self.collect_task.done():
            self.collect_task = asyncio.create_task(asyncio.to_thread(self.collect_sync))
        return await asyncio.shield(self.collect_task)

    async def operate(self, container_id, action):
        def execute():
            container = self.client.containers.get(container_id)
            getattr(container, action)(**({"timeout": 10} if action in {"stop", "restart"} else {}))

        await asyncio.to_thread(execute)

    def drain(self, limit=500):
        items = []
        for _ in range(limit):
            try:
                items.append(self.messages.get_nowait())
            except queue.Empty:
                break
        if self.dropped:
            items.append(("collection.gap", {"reason": "backpressure", "dropped_lines": self.dropped}))
            self.dropped = 0
        return items

    async def close(self):
        self.stop.set()
        for stream in list(self.streams.values()):
            await asyncio.to_thread(stream.close)
        await asyncio.to_thread(self.client.close)
        if self.collect_task:
            # With stop set, the synchronous loop exits after the current bounded request.
            await asyncio.gather(self.collect_task, return_exceptions=True)
        self.pool.shutdown(wait=False, cancel_futures=True)
