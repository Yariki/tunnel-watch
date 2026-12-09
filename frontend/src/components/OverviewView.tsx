import { Button, HTMLSelect, Icon } from "@blueprintjs/core";
import type { IconName } from "@blueprintjs/core";
import type { Alert, Event, Metric, Resource, Server } from "../types";
import { Chart, Empty, Panel, Status, number, time } from "./common";

type OverviewViewProps = {
  servers: Server[];
  filteredServers: Server[];
  docker: Resource[];
  queues: Resource[];
  activeAlerts: Alert[];
  events: Event[];
  ids: ReadonlySet<string>;
  focus: Resource | undefined;
  metrics: Metric[];
  theme: string;
  canManage: boolean;
  onConnect: () => void;
  onNavigate: (view: string) => void;
  onFocusChange: (resourceId: string) => void;
};

export function OverviewView({
  servers,
  filteredServers,
  docker,
  queues,
  activeAlerts,
  events,
  ids,
  focus,
  metrics,
  theme,
  canManage,
  onConnect,
  onNavigate,
  onFocusChange,
}: OverviewViewProps) {
  return (
    <>
      <div className="stat-grid">
        {[
          {
            label: "CONNECTED SERVERS",
            value: filteredServers.filter(
              (s) => s.state === "connected" && !s.stale,
            ).length,
            total: filteredServers.length,
            icon: "database",
            detail: `${filteredServers.filter((s) => s.stale).length} awaiting fresh data`,
            color: "green",
          },
          {
            label: "CONTAINERS",
            value: docker.length,
            icon: "box",
            detail: `${docker.filter((r) => r.state === "running").length} running · ${docker.filter((r) => r.state === "running" && r.data.health === "unhealthy").length} unhealthy`,
            color: "blue",
          },
          {
            label: "QUEUED MESSAGES",
            value: queues.reduce((n, q) => n + (q.data.messages || 0), 0),
            icon: "exchange",
            detail: `Across ${queues.length} queues`,
            color: "purple",
          },
          {
            label: "ACTIVE ALERTS",
            value: activeAlerts.length,
            icon: "notifications",
            detail: `${activeAlerts.filter((a) => a.severity === "critical").length} critical · ${activeAlerts.filter((a) => a.state === "acknowledged").length} acknowledged`,
            color: "orange",
          },
        ].map((s) => (
          <div className={`stat-card ${s.color}`} key={s.label}>
            <div>
              <span>{s.label}</span>
              <Icon icon={s.icon as IconName} />
            </div>
            <strong>
              {number(s.value)}
              {s.total !== undefined && <small> / {s.total}</small>}
            </strong>
            <p>{s.detail}</p>
          </div>
        ))}
      </div>
      {!servers.length && (
        <div className="onboarding">
          <div className="onboarding-icon">
            <Icon icon="data-connection" size={30} />
          </div>
          <div>
            <span className="eyebrow">READY WHEN YOU ARE</span>
            <h2>Your first connection starts here.</h2>
            <p>
              Add a Linux server to discover containers and monitor your
              infrastructure through SSH.
            </p>
          </div>
          {canManage && (
            <Button
              text="Connect your first server"
              rightIcon="arrow-right"
              onClick={onConnect}
            />
          )}
        </div>
      )}
      <div className="overview-grid">
        <Panel
          title="Resource activity"
          hint={
            focus ? (
              <HTMLSelect
                aria-label="Chart resource"
                value={focus.id}
                onChange={(e) => onFocusChange(e.target.value)}
                options={[...docker, ...queues].map((r) => ({
                  label: r.name,
                  value: r.id,
                }))}
              />
            ) : (
              <span>Waiting for a connection</span>
            )
          }
        >
          <Chart
            rows={metrics}
            fields={
              focus?.provider === "rabbitmq"
                ? ["messages_ready", "messages_unacknowledged"]
                : ["cpu_percent", "memory_percent"]
            }
            theme={theme}
          />
        </Panel>
        <Panel title="Fleet health" hint={`${filteredServers.length} servers`}>
          <div className="fleet-summary">
            <span className="health-orbit">
              <strong>
                {filteredServers.length
                  ? Math.round(
                      (filteredServers.filter(
                        (s) => s.state === "connected" && !s.stale,
                      ).length /
                        filteredServers.length) *
                        100,
                    )
                  : "—"}
                <small>{filteredServers.length ? "%" : " "}</small>
              </strong>
            </span>
            <div>
              <h3>
                {!filteredServers.length
                  ? "No servers connected"
                  : filteredServers.every(
                        (s) => s.state === "connected" && !s.stale,
                      )
                    ? "All systems connected"
                    : "Review your connections"}
              </h3>
              <p>Based on SSH and provider collection status</p>
            </div>
          </div>
          <div className="health-legend">
            <span>
              <i className="dot green" />
              Healthy
              <strong>
                {
                  filteredServers.filter(
                    (s) => s.state === "connected" && !s.stale,
                  ).length
                }
              </strong>
            </span>
            <span>
              <i className="dot orange" />
              Needs attention
              <strong>
                {
                  filteredServers.filter(
                    (s) => s.state !== "connected" || s.stale,
                  ).length
                }
              </strong>
            </span>
          </div>
        </Panel>
      </div>
      <div className="overview-grid">
        <Panel
          title="Server connections"
          hint={
            <button
              className="text-button"
              onClick={() => onNavigate("Servers")}
            >
              View all <Icon icon="arrow-right" size={12} />
            </button>
          }
        >
          {filteredServers.length ? (
            filteredServers.slice(0, 6).map((s) => (
              <div className="server-list-row" key={s.id}>
                <div className="server-icon">
                  <Icon icon="database" />
                </div>
                <div>
                  <strong>{s.name}</strong>
                  <small>
                    {s.host} · {s.tags.join(", ") || "No tags"}
                  </small>
                </div>
                <Status
                  value={s.stale && s.state === "connected" ? "stale" : s.state}
                />
              </div>
            ))
          ) : (
            <Empty title="A home for every server">
              Your connections will appear here.
            </Empty>
          )}
        </Panel>
        <Panel
          title="Recent activity"
          hint={<span className="live-label">● LIVE</span>}
        >
          {events
            .filter(
              (e) =>
                ids.has(e.server_id) &&
                !["logs.updated", "inventory.updated"].includes(e.kind),
            )
            .slice(0, 8)
            .map((e) => (
              <div className="activity" key={e.id}>
                <i />
                <div>
                  <strong
                    title={
                      e.data.container_name || e.data.container_id || undefined
                    }
                  >
                    {e.data.container_name || e.data.container_id?.slice(0, 12)}
                    {(e.data.container_name || e.data.container_id) && " · "}
                    {e.kind.replaceAll(".", " · ")}
                  </strong>
                  <small>
                    {servers.find((s) => s.id === e.server_id)?.name} ·{" "}
                    {e.data.action ||
                      e.data.detail ||
                      e.data.title ||
                      e.data.state}
                  </small>
                </div>
                <time>{time(e.at)}</time>
              </div>
            ))}
          {!events.some(
            (e) =>
              ids.has(e.server_id) &&
              !["logs.updated", "inventory.updated"].includes(e.kind),
          ) && (
            <Empty title="Listening for events">
              Connection changes, lifecycle events, and alerts appear here.
            </Empty>
          )}
        </Panel>
      </div>
    </>
  );
}
