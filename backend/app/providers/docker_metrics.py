"""Session-local counter history for Docker's derived metrics."""

from collections import deque
from datetime import datetime


def counter(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def io_counters(stats):
    """Keep dimensions so a reset or disappearing device cannot hide in a sum."""
    result = {}
    networks = stats.get("networks")
    if isinstance(networks, dict) and networks:
        for field, metric in (
            ("rx_bytes", "network_rx_bytes_per_second"),
            ("tx_bytes", "network_tx_bytes_per_second"),
        ):
            values = {name: data.get(field) for name, data in networks.items()}
            if all(counter(value) for value in values.values()):
                result[metric] = values
    entries = stats.get("blkio_stats", {}).get("io_service_bytes_recursive")
    if isinstance(entries, list) and entries:
        for operation, metric in (
            ("read", "block_read_bytes_per_second"),
            ("write", "block_write_bytes_per_second"),
        ):
            values = {}
            for entry in entries:
                if str(entry.get("op", "")).lower() != operation:
                    continue
                device = (entry.get("major"), entry.get("minor"))
                if not all(counter(part) for part in device) or not counter(entry.get("value")):
                    values = {}
                    break
                if device in values:
                    values = {}
                    break
                values[device] = entry["value"]
            if values:
                result[metric] = values
    return result


def throughput(current, previous, max_gap):
    """Use Docker sample timestamps, not the configured polling interval."""
    try:
        current_at = datetime.fromisoformat(current["read"])
        previous_at = datetime.fromisoformat(previous["read"])
        if current_at.tzinfo is None or previous_at.tzinfo is None:
            return {}
        elapsed = (current_at - previous_at).total_seconds()
    except (KeyError, TypeError, ValueError):
        return {}
    if not 0 < elapsed <= max_gap:
        return {}
    old = io_counters(previous)
    result = {}
    for metric, values in io_counters(current).items():
        before = old.get(metric, {})
        if values.keys() == before.keys() and all(values[key] >= before[key] for key in values):
            result[metric] = sum(values[key] - before[key] for key in values) / elapsed
    return result


class DockerMetricHistory:
    def __init__(self, max_gap):
        self.max_gap = max_gap
        self.io = {}
        self.restarts = {}

    def sample_io(self, identifier, generation, stats, at):
        previous = self.io.pop(identifier, None)
        if stats is None:
            return {}
        self.io[identifier] = (at, generation, stats)
        if previous is None:
            return {}
        old_at, old_generation, old_stats = previous
        if old_generation != generation or not 0 < at - old_at <= self.max_gap:
            return {}
        return throughput(stats, old_stats, self.max_gap)

    def sample_restarts(self, identifier, count, at):
        if not counter(count):
            self.restarts.pop(identifier, None)
            return {}
        history = self.restarts.setdefault(identifier, deque())
        if history and (not 0 < at - history[-1][0] <= self.max_gap or count < history[-1][1]):
            history.clear()
        history.append((at, count))
        cutoff = at - 300
        # Retain one baseline at/before the window and every observation after it.
        while len(history) > 1 and history[1][0] <= cutoff:
            history.popleft()
        if history[0][0] > cutoff:
            return {}
        # Increments are attributed to the poll which first observes them.
        return {"restarts_5m": count - history[0][1]}

    def retain(self, identifiers):
        for samples in (self.io, self.restarts):
            for identifier in samples.keys() - identifiers:
                del samples[identifier]
