export type MetricDefinition = {
  value: string;
  label: string;
  unit: string;
  description: string;
  source: string;
  guidance: string;
};

// Keep this catalog aligned with METRICS in backend/app/schemas.py.
export const RULE_METRICS: readonly MetricDefinition[] = [
  {
    value: "server_unreachable",
    label: "Server unreachable",
    unit: "0 or 1",
    description: "1 when the server connection is unreachable, authentication fails, or the SSH host key changes; 0 otherwise.",
    source: "Tunnel Watch connection state, per server.",
    guidance: "Use eq 1 to detect a connection failure. This does not prove that the host is powered off.",
  },
  {
    value: "data_stale",
    label: "Stale data",
    unit: "0 or 1",
    description: "1 when the server has never reported a successful collection or its last report is older than three configured polling intervals; 0 otherwise.",
    source: "Tunnel Watch server last-seen timestamp.",
    guidance: "Use eq 1 to detect missing updates. With the default 15-second polling interval, data becomes stale after 45 seconds. This is server-level freshness, not a check of every resource.",
  },
  {
    value: "cpu_percent",
    label: "Container CPU usage",
    unit: "% (100% = one CPU core)",
    description: "CPU time used by a running container between samples, expressed as a percentage of one CPU core.",
    source: "Docker container CPU statistics.",
    guidance: "Values can exceed 100% when multiple cores are used. Choose a threshold based on the workload and CPU allocation; this is not a percentage of the container's CPU quota.",
  },
  {
    value: "memory_percent",
    label: "Container memory usage",
    unit: "% of reported memory limit",
    description: "Container memory usage minus inactive file cache, divided by Docker's reported memory limit.",
    source: "Docker container memory statistics.",
    guidance: "Sustained high values indicate memory pressure. Without an explicit container limit, the reported limit may reflect host memory. A missing or zero limit currently produces 0%.",
  },
  {
    value: "restart_count",
    label: "Container restart count",
    unit: "restarts (cumulative)",
    description: "The restart count reported by Docker for the container.",
    source: "Docker container inspection: RestartCount.",
    guidance: "This is a cumulative counter, not restarts during the alert duration. An old restart can keep a rule breached; recreating the container starts a new counter.",
  },
  {
    value: "unhealthy",
    label: "Container unhealthy",
    unit: "0 or 1",
    description: "1 when a running container's Docker health check reports unhealthy; 0 otherwise.",
    source: "Docker container running state and health-check status.",
    guidance: "Use eq 1 to detect failed health checks. Stopped containers and containers without a health check report 0, so this is not an availability check.",
  },
  {
    value: "messages",
    label: "Total messages",
    unit: "messages",
    description: "Total messages held by RabbitMQ: messages ready for delivery plus messages delivered but not yet acknowledged.",
    source: "RabbitMQ Management API, per reporting resource, including queues and broker totals.",
    guidance: "Use a sustained upper threshold to detect backlog. Queue and aggregate resources are evaluated separately, so a rule can produce alerts at both levels.",
  },
  {
    value: "messages_ready",
    label: "Ready messages",
    unit: "messages",
    description: "Messages waiting in RabbitMQ to be delivered to consumers.",
    source: "RabbitMQ Management API, per reporting resource, including queues and broker totals.",
    guidance: "A sustained backlog can indicate missing consumers or publishing faster than consumers can accept messages. Choose a threshold based on normal queue depth.",
  },
  {
    value: "messages_unacknowledged",
    label: "Unacknowledged messages",
    unit: "messages",
    description: "Messages delivered to RabbitMQ consumers that are still awaiting acknowledgement.",
    source: "RabbitMQ Management API, per reporting resource, including queues and broker totals.",
    guidance: "Sustained high counts can indicate slow or stalled processing. Interpret them alongside consumer count and prefetch settings; unacknowledged messages are not necessarily failures.",
  },
  {
    value: "consumers",
    label: "Consumer count",
    unit: "consumers",
    description: "Number of consumers registered with the RabbitMQ resource reporting this value.",
    source: "RabbitMQ Management API consumer counts, including queue counts and broker totals when available.",
    guidance: "Use lt 1 to detect resources with no registered consumers. Polling consumers using basic.get are not registered consumers, and a registered consumer is not proof of processing progress.",
  },
  {
    value: "memory_alarm",
    label: "RabbitMQ memory alarm",
    unit: "0 or 1",
    description: "1 when a RabbitMQ node reports its memory alarm active; 0 otherwise.",
    source: "RabbitMQ Management API node mem_alarm flag.",
    guidance: "Use eq 1 to detect the broker's memory alarm. It indicates that the configured memory watermark has been crossed and publishing can be blocked.",
  },
  {
    value: "disk_alarm",
    label: "RabbitMQ disk alarm",
    unit: "0 or 1",
    description: "1 when a RabbitMQ node reports its free-disk-space alarm active; 0 otherwise.",
    source: "RabbitMQ Management API node disk_free_alarm flag.",
    guidance: "Use eq 1 to detect free disk space below the broker's configured limit. Publishing can be blocked while the alarm is active.",
  },
  {
    value: "error_logs",
    label: "Error logs",
    unit: "error records in the last 5 minutes",
    description: "Number of stored Docker log records classified as error within a rolling five-minute window.",
    source: "Tunnel Watch retained logs, counted separately per server or per selected container.",
    guidance: "Without a container selection, errors are combined per server. With selected containers, each container is evaluated separately. Sustained duration does not change the five-minute window; missing logs can undercount errors.",
  },
];
