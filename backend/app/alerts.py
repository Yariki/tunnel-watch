import operator
from datetime import timedelta

from sqlalchemy import func, select

from .db import Alert, Channel, Delivery, Event, Log, Resource, Rule, Server, now
from .security import aware

COMPARE = {"gt": operator.gt, "gte": operator.ge, "lt": operator.lt, "lte": operator.le, "eq": operator.eq}


async def notify(db, alert, recovery=False):
    payload = {
        "alert_id": alert.id,
        "server_id": alert.server_id,
        "title": alert.title,
        "severity": alert.severity,
        "state": "resolved" if recovery else "firing",
        "evidence": alert.evidence,
    }
    for channel in await db.scalars(select(Channel).where(Channel.enabled.is_(True))):
        db.add(Delivery(channel_id=channel.id, payload=payload))
    db.add(
        Event(server_id=alert.server_id, kind="alert.resolved" if recovery else "alert.firing", data=payload)
    )
    alert.notified_at = now()


async def evaluate(db, stale_seconds=45):
    at = now()
    rules = list(await db.scalars(select(Rule).where(Rule.enabled.is_(True))))
    servers = list(await db.scalars(select(Server).where(Server.enabled.is_(True))))
    resources = list(await db.scalars(select(Resource)))
    existing = {(a.rule_id, a.target): a for a in await db.scalars(select(Alert))}
    for server in servers:
        if server.maintenance_until and aware(server.maintenance_until) > at:
            # Pending windows cannot mature during maintenance.
            for alert in existing.values():
                if alert.server_id == server.id and alert.state == "pending":
                    alert.since = at
            continue
        stale = not server.last_seen or (at - aware(server.last_seen)).total_seconds() > stale_seconds
        server_down = server.state in {"unreachable", "auth_failed", "host_key_changed"}
        owned = [r for r in resources if r.server_id == server.id]
        for rule in rules:
            if rule.server_ids and server.id not in rule.server_ids:
                continue
            if rule.metric in {"server_unreachable", "data_stale"}:
                samples = [
                    (
                        server.id,
                        server.name,
                        int(server_down if rule.metric == "server_unreachable" else stale),
                        None,
                    )
                ]
            elif rule.metric == "error_logs":
                if stale or server_down:
                    continue
                if rule.container_ids:
                    containers = [
                        resource
                        for resource in owned
                        if resource.provider == "docker"
                        and resource.kind == "container"
                        and resource.external_id in rule.container_ids
                    ]
                    samples = []
                    for container in containers:
                        count = await db.scalar(
                            select(func.count())
                            .select_from(Log)
                            .where(
                                Log.server_id == server.id,
                                Log.container_id == container.external_id,
                                Log.level == "error",
                                Log.at > at - timedelta(minutes=5),
                            )
                        )
                        samples.append(
                            (
                                f"{server.id}:{container.external_id}",
                                container.name,
                                count,
                                container.external_id,
                            )
                        )
                else:
                    count = await db.scalar(
                        select(func.count())
                        .select_from(Log)
                        .where(
                            Log.server_id == server.id,
                            Log.level == "error",
                            Log.at > at - timedelta(minutes=5),
                        )
                    )
                    samples = [(server.id, server.name, count, None)]
            else:
                samples = [
                    (r.id, r.name, r.data[rule.metric], None)
                    for r in owned
                    if rule.metric in r.data
                    and (at - aware(r.collected_at)).total_seconds() <= stale_seconds
                    and not server_down
                    and r.state != "removed"
                ]
                sampled_targets = {target for target, _, _, _ in samples}
                for resource in owned:
                    pending = existing.get((rule.id, resource.id))
                    if pending and pending.state == "pending" and resource.id not in sampled_targets:
                        # An unavailable counter-derived value breaks a sustained breach.
                        # Keep firing incidents open: missing data is not recovery.
                        pending.state = "resolved"
            for target, name, value, container_id in samples:
                key = (rule.id, target)
                alert = existing.get(key)
                breached = COMPARE[rule.operator](value, rule.threshold)
                if not breached:
                    if alert and alert.state in {"firing", "acknowledged"}:
                        alert.state, alert.updated_at = "resolved", at
                        await notify(db, alert, recovery=True)
                    elif alert and alert.state == "pending":
                        alert.state = "resolved"
                    continue
                if not alert:
                    alert = Alert(
                        rule_id=rule.id,
                        server_id=server.id,
                        target=target,
                        title=f"{rule.name}: {name}",
                        severity=rule.severity,
                        state="pending",
                        since=at,
                    )
                    db.add(alert)
                    await db.flush()
                    existing[key] = alert
                if alert.state == "resolved":
                    alert.state, alert.since, alert.acknowledged_by = "pending", at, None
                # A collection outage interrupts a sustained-breach window.
                if (
                    alert.state == "pending"
                    and (at - aware(alert.updated_at)).total_seconds() > stale_seconds
                ):
                    alert.since = at
                alert.updated_at = at
                alert.evidence = {
                    "metric": rule.metric,
                    "value": value,
                    "threshold": rule.threshold,
                    "operator": rule.operator,
                    "server_id": server.id,
                    "container_id": container_id,
                    "correlation": f"server:{server.id}",
                    "probable_cause": "SSH transport or authentication failure" if server_down else None,
                }
                if (at - aware(alert.since)).total_seconds() >= rule.duration:
                    if alert.state != "acknowledged":
                        alert.state = "firing"
                        if (
                            not alert.notified_at
                            or (at - aware(alert.notified_at)).total_seconds() >= rule.cooldown
                        ):
                            await notify(db, alert)
