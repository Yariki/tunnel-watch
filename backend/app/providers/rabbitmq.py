import json

import httpx

from .base import Observation


class RabbitMQProvider:
    """Metadata only. Deliberately no AMQP client or mutating HTTP methods."""

    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def get(self, endpoint, params=None):
        async with self.client.stream("GET", f"/api/{endpoint}", params=params) as response:
            response.raise_for_status()
            chunks, size = [], 0
            async for chunk in response.aiter_bytes():
                size += len(chunk)
                if size > 16 * 1024 * 1024:
                    raise ValueError("RabbitMQ response exceeds 16 MiB; reduce the broker scope")
                chunks.append(chunk)
            return json.loads(b"".join(chunks))

    async def listing(self, endpoint):
        # Pagination is supported on these endpoints, not on vhosts/nodes/consumers.
        # Some broker versions fail requests with pagination=true on unsupported endpoints.
        if endpoint not in {"queues", "exchanges", "bindings", "connections"}:
            data = await self.get(endpoint)
            if not isinstance(data, list) or len(data) > 10000:
                raise ValueError("Invalid or oversized RabbitMQ inventory response")
            return data
        result = []
        for page in range(1, 101):
            data = await self.get(endpoint, {"page": page, "page_size": 100, "pagination": "true"})
            if isinstance(data, list):
                if len(data) > 10000:
                    raise ValueError("RabbitMQ inventory exceeds configured 10,000 item limit")
                return data
            result.extend(data.get("items", []))
            if page >= data.get("page_count", 1):
                return result
        raise ValueError("RabbitMQ inventory exceeds configured 10,000 item limit")

    async def collect(self):
        overview = await self.get("overview")
        observations = []
        # Sequential queries deliberately limit management API load.
        for endpoint, kind in [
            ("queues", "queue"),
            ("exchanges", "exchange"),
            ("vhosts", "vhost"),
            ("connections", "connection"),
            ("consumers", "consumer"),
            ("bindings", "binding"),
            ("nodes", "node"),
        ]:
            for item in await self.listing(endpoint):
                name = item.get("name") or item.get("consumer_tag") or item.get("destination", "binding")
                vhost = item.get("vhost", "")
                identity = [kind, vhost, name]
                if kind == "binding":
                    identity += [
                        item.get("source"),
                        item.get("destination_type"),
                        item.get("routing_key"),
                        item.get("properties_key"),
                    ]
                if kind == "consumer":
                    identity += [item.get("channel_details", {}).get("name")]
                data = {
                    key: item[key]
                    for key in (
                        "vhost",
                        "type",
                        "durable",
                        "auto_delete",
                        "messages",
                        "messages_ready",
                        "messages_unacknowledged",
                        "consumers",
                        "state",
                        "memory",
                        "mem_used",
                        "mem_limit",
                        "disk_free",
                        "disk_free_limit",
                        "mem_alarm",
                        "disk_free_alarm",
                        "running",
                        "source",
                        "destination",
                        "destination_type",
                        "routing_key",
                        "queue",
                        "ack_required",
                        "prefetch_count",
                        "peer_host",
                        "peer_port",
                        "user",
                    )
                    if key in item
                }
                stats = item.get("message_stats", {})
                if kind == "queue":
                    arguments = {**item.get("effective_policy_definition", {}), **item.get("arguments", {})}
                    data["dead_letter_exchange"] = arguments.get(
                        "x-dead-letter-exchange", arguments.get("dead-letter-exchange")
                    )
                    data["dead_letter_routing_key"] = arguments.get(
                        "x-dead-letter-routing-key", arguments.get("dead-letter-routing-key")
                    )
                for key in ("publish", "deliver_get", "ack", "redeliver"):
                    data[f"{key}_rate"] = stats.get(f"{key}_details", {}).get("rate", 0)
                metrics = {
                    key: item[key]
                    for key in ("messages", "messages_ready", "messages_unacknowledged", "consumers")
                    if isinstance(item.get(key), (int, float))
                }
                if kind == "node":
                    metrics.update(
                        memory_alarm=int(bool(item.get("mem_alarm"))),
                        disk_alarm=int(bool(item.get("disk_free_alarm"))),
                    )
                data.update(metrics)
                state = str(item.get("state", "running"))
                if item.get("running") is False:
                    state = "down"
                if item.get("mem_alarm") or item.get("disk_free_alarm"):
                    state = "alarm"
                observations.append(
                    Observation(json.dumps(identity, separators=(",", ":")), name, kind, state, data, metrics)
                )
        totals = overview.get("queue_totals", {})
        counts = overview.get("object_totals", {})
        observations.append(
            Observation(
                "overview",
                "Broker overview",
                "broker",
                "running",
                {
                    "version": overview.get("rabbitmq_version"),
                    "cluster_name": overview.get("cluster_name"),
                    **counts,
                    **totals,
                },
                {key: value for key, value in totals.items() if isinstance(value, (int, float))},
            )
        )
        return observations

    async def close(self):
        await self.client.aclose()
