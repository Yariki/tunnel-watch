from datetime import datetime, timedelta, timezone

import pytest

from app.providers.docker_metrics import DockerMetricHistory, throughput


def stats(at, rx=100, tx=200, read=300, write=400):
    return {
        "read": (datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=at)).isoformat(),
        "networks": {"eth0": {"rx_bytes": rx, "tx_bytes": tx}},
        "blkio_stats": {
            "io_service_bytes_recursive": [
                {"major": 8, "minor": 0, "op": "Read", "value": read},
                {"major": 8, "minor": 0, "op": "Write", "value": write},
            ]
        },
    }


def test_rates_use_actual_sample_time_and_sum_interfaces_and_devices():
    before = stats(0)
    after = stats(20, rx=140, tx=260, read=380, write=500)
    before["networks"]["eth1"] = {"rx_bytes": 100, "tx_bytes": 100}
    after["networks"]["eth1"] = {"rx_bytes": 160, "tx_bytes": 140}
    before["blkio_stats"]["io_service_bytes_recursive"].append(
        {"major": 8, "minor": 1, "op": "read", "value": 100}
    )
    after["blkio_stats"]["io_service_bytes_recursive"].append(
        {"major": 8, "minor": 1, "op": "read", "value": 140}
    )
    assert throughput(after, before, 45) == {
        "network_rx_bytes_per_second": 5,
        "network_tx_bytes_per_second": 5,
        "block_read_bytes_per_second": 6,
        "block_write_bytes_per_second": 5,
    }
    assert set(throughput(stats(20), stats(0), 45).values()) == {0}


@pytest.mark.parametrize(
    "stamp",
    [None, "invalid", "2026-01-01", "2026-01-01T00:00:00Z", "2025-12-31T23:59:59Z", "2026-01-01T00:01:00Z"],
)
def test_invalid_duplicate_reversed_or_stale_sample_time_is_unknown(stamp):
    after = stats(15)
    after["read"] = stamp
    assert throughput(after, stats(0), 45) == {}


def test_missing_counters_do_not_report_zero_and_each_direction_is_independent():
    after = stats(15)
    del after["networks"]["eth0"]["rx_bytes"]
    after["blkio_stats"]["io_service_bytes_recursive"] = None
    assert throughput(after, stats(0), 45) == {"network_tx_bytes_per_second": 0}
    assert throughput({"read": after["read"]}, stats(0), 45) == {}
    assert throughput(stats(15), {"read": stats(0)["read"]}, 45) == {}


def test_per_interface_resets_cannot_hide_behind_increasing_totals():
    before = stats(0)
    after = stats(15, rx=90)
    before["networks"]["eth1"] = {"rx_bytes": 0, "tx_bytes": 0}
    after["networks"]["eth1"] = {"rx_bytes": 1000, "tx_bytes": 0}
    result = throughput(after, before, 45)
    assert "network_rx_bytes_per_second" not in result
    assert result["network_tx_bytes_per_second"] == 0
    del after["networks"]["eth1"]
    assert not any(key.startswith("network") for key in throughput(after, before, 45))


def test_device_changes_and_counter_resets_are_unknown():
    after = stats(15, read=0)
    assert "block_read_bytes_per_second" not in throughput(after, stats(0), 45)
    after["blkio_stats"]["io_service_bytes_recursive"][1]["minor"] = 1
    assert not any(key.startswith("block") for key in throughput(after, stats(0), 45))


def test_io_history_recovers_after_failure_restart_or_gap_without_spikes():
    history = DockerMetricHistory(45)
    assert history.sample_io("a", "first-start", stats(0), 0) == {}
    assert history.sample_io("a", "first-start", stats(15, rx=130), 15)["network_rx_bytes_per_second"] == 2
    assert history.sample_io("a", "first-start", None, 30) == {}
    assert history.sample_io("a", "first-start", stats(45, rx=1000), 45) == {}
    assert history.sample_io("a", "second-start", stats(60, rx=2000), 60) == {}
    assert history.sample_io("a", "second-start", stats(75, rx=2015), 75)["network_rx_bytes_per_second"] == 1
    # Docker's sample clock is recent, but local collection has a large gap.
    assert history.sample_io("a", "second-start", stats(90, rx=3000), 150) == {}
    assert (
        history.sample_io("a", "second-start", stats(105, rx=3015), 165)["network_rx_bytes_per_second"] == 1
    )


def test_restart_window_warms_up_counts_increments_and_expires_at_boundary():
    history = DockerMetricHistory(45)
    for at in range(0, 300, 15):
        assert history.sample_restarts("a", 8 if at < 30 else 11, at) == {}
    assert history.sample_restarts("a", 11, 300) == {"restarts_5m": 3}
    assert history.sample_restarts("a", 12, 315) == {"restarts_5m": 4}
    assert history.sample_restarts("a", 12, 330) == {"restarts_5m": 1}
    for at in range(345, 615, 15):
        assert history.sample_restarts("a", 12, at) == {"restarts_5m": 1}
    assert history.sample_restarts("a", 12, 615) == {"restarts_5m": 0}


@pytest.mark.parametrize("reason", ["reset", "gap", "missing", "invalid_time"])
def test_restart_window_restarts_after_invalid_observations(reason):
    history = DockerMetricHistory(45)
    for at in range(0, 301, 15):
        history.sample_restarts("a", 10, at)
    at, count = 315, 10
    if reason == "reset":
        count = 0
    elif reason == "gap":
        at = 360
    elif reason == "missing":
        assert history.sample_restarts("a", None, 310) == {}
    else:
        at = 300
    assert history.sample_restarts("a", count, at) == {}
    for offset in range(15, 300, 15):
        assert history.sample_restarts("a", count, at + offset) == {}
    assert history.sample_restarts("a", count, at + 300) == {"restarts_5m": 0}


def test_history_is_isolated_by_container_and_pruned():
    history = DockerMetricHistory(45)
    for at in range(0, 301, 15):
        history.sample_restarts("a", at // 15, at)
        history.sample_restarts("b", 0, at)
    assert history.sample_restarts("b", 0, 315) == {"restarts_5m": 0}
    assert history.sample_restarts("new-container", 100, 315) == {}
    history.sample_io("a", "start", stats(0), 0)
    history.retain({"b"})
    assert set(history.restarts) == {"b"}
    assert history.io == {}
    assert len(history.restarts["b"]) <= 22


def test_provider_publishes_derived_metrics_and_clears_failed_or_stopped_stats(monkeypatch):
    import threading
    from types import SimpleNamespace

    import docker

    from app.providers.docker import DockerProvider

    at = 0
    fail = False

    def read_stats(**kwargs):
        if fail:
            raise docker.errors.DockerException("unavailable")
        return stats(at, rx=100 + at * 2)

    container = SimpleNamespace(
        id="a",
        name="fixture",
        stats=read_stats,
        attrs={"RestartCount": 0, "State": {"Running": True, "StartedAt": "start", "Status": "running"}},
    )
    provider = DockerProvider.__new__(DockerProvider)
    provider.stop = threading.Event()
    provider.previous = {}
    provider.metric_history = DockerMetricHistory(45)
    provider.ensure_stream = lambda *args, **kwargs: False
    containers = [container]
    provider.client = SimpleNamespace(containers=SimpleNamespace(list=lambda **kwargs: containers))
    monkeypatch.setattr("app.providers.docker.monotonic", lambda: at)
    for at in range(0, 301, 15):
        container.attrs["RestartCount"] = 0 if at < 30 else 3
        observation = provider.collect_sync()[0]
    assert observation.metrics["restarts_5m"] == 3
    assert observation.metrics["network_rx_bytes_per_second"] == 2
    assert all(observation.data[key] == value for key, value in observation.metrics.items())
    at, fail = 315, True
    observation = provider.collect_sync()[0]
    assert observation.data["metrics_unavailable"]
    assert "network_rx_bytes_per_second" not in observation.data
    assert observation.metrics["restarts_5m"] == 3
    at, fail = 330, False
    assert "network_rx_bytes_per_second" not in provider.collect_sync()[0].metrics
    at = 345
    assert provider.collect_sync()[0].metrics["network_rx_bytes_per_second"] == 2
    at = 360
    container.attrs["State"]["Running"] = False
    assert "network_rx_bytes_per_second" not in provider.collect_sync()[0].metrics
    assert provider.previous == {}
    containers.clear()
    assert provider.collect_sync() == []
    assert provider.metric_history.restarts == {}
