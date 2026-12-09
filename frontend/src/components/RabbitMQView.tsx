import { Icon } from "@blueprintjs/core";
import type { Resource, Server } from "../types";
import { number, Panel } from "./common";
import { ResourceTable } from "./ResourceTable";

type RabbitMQViewProps = {
  queues: Resource[];
  filtered: Resource[];
  servers: Server[];
  rabbitKind: string;
  onKindChange: (kind: string) => void;
  onSelect: (resource: Resource) => void;
};

export function RabbitMQView({
  queues,
  filtered,
  servers,
  rabbitKind,
  onKindChange,
  onSelect,
}: RabbitMQViewProps) {
  return (
    <>
      <div className="metadata-banner">
        <Icon icon="lock" />
        <span>
          <strong>Read-only monitoring</strong> · Message payloads are never
          accessed. Queue flow is unchanged.
        </span>
      </div>
      <div className="mini-stats">
        <div>
          <span>QUEUES</span>
          <strong>{queues.length}</strong>
        </div>
        <div>
          <span>READY</span>
          <strong>
            {number(
              queues.reduce((n, q) => n + (q.data.messages_ready || 0), 0),
            )}
          </strong>
        </div>
        <div>
          <span>UNACKNOWLEDGED</span>
          <strong>
            {number(
              queues.reduce(
                (n, q) => n + (q.data.messages_unacknowledged || 0),
                0,
              ),
            )}
          </strong>
        </div>
        <div>
          <span>TOTAL MESSAGES</span>
          <strong>
            {number(queues.reduce((n, q) => n + (q.data.messages || 0), 0))}
          </strong>
        </div>
      </div>
      <div className="tabs">
        {[
          "queue",
          "exchange",
          "binding",
          "vhost",
          "consumer",
          "connection",
          "node",
          "broker",
        ].map((k) => (
          <button
            key={k}
            className={rabbitKind === k ? "active" : ""}
            onClick={() => onKindChange(k)}
          >
            {k === "vhost"
              ? "Virtual hosts"
              : k === "broker"
                ? "Overview"
                : `${k[0].toUpperCase() + k.slice(1)}s`}
          </button>
        ))}
      </div>
      <Panel title="Broker metadata" hint="Management HTTP API">
        <ResourceTable
          rabbit
          items={filtered.filter(
            (r) => r.provider === "rabbitmq" && r.kind === rabbitKind,
          )}
          servers={servers}
          onSelect={onSelect}
        />
      </Panel>
    </>
  );
}
