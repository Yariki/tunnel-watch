import { Button, Icon, Tag } from "@blueprintjs/core";
import { post } from "../api";
import type { Alert, Server, User } from "../types";
import { Empty, Panel, Status } from "./common";

type AlertsViewProps = {
  alerts: Alert[];
  activeAlerts: Alert[];
  filteredServers: Server[];
  ids: ReadonlySet<string>;
  user: User;
  onRefresh: () => Promise<void>;
  onError: (error: unknown) => void;
};

export function AlertsView({
  alerts,
  activeAlerts,
  filteredServers,
  ids,
  user,
  onRefresh,
  onError,
}: AlertsViewProps) {
  return (
    <>
      <Panel title="Active incidents" hint={`${activeAlerts.length} alerts`}>
        {!activeAlerts.length && (
          <Empty title="No active alerts">
            Rules continue evaluating as fresh measurements arrive.
          </Empty>
        )}
        {filteredServers
          .filter((s) => activeAlerts.some((a) => a.server_id === s.id))
          .map((s) => (
            <div className="incident-group" key={s.id}>
              <h3>
                <Icon icon="database" />
                {s.name}
                <span className="muted">Related by server</span>
              </h3>
              {activeAlerts
                .filter((a) => a.server_id === s.id)
                .map((a) => (
                  <div className="alert-row" key={a.id}>
                    <span className={`severity-bar ${a.severity}`} />
                    <div>
                      <strong>{a.title}</strong>
                      <p>
                        {a.evidence.metric}: {a.evidence.value} · threshold{" "}
                        {a.evidence.threshold}
                        {a.evidence.probable_cause &&
                          ` · Possible cause: ${a.evidence.probable_cause}`}
                      </p>
                      <small>Since {new Date(a.since).toLocaleString()}</small>
                    </div>
                    <Tag
                      intent={a.severity === "critical" ? "danger" : "warning"}
                      minimal
                    >
                      {a.severity}
                    </Tag>
                    {a.state === "acknowledged" ? (
                      <Tag minimal>acknowledged</Tag>
                    ) : (
                      user.role !== "viewer" && (
                        <Button
                          small
                          text="Acknowledge"
                          onClick={async () => {
                            try {
                              await post(`/alerts/${a.id}/acknowledge`);
                              await onRefresh();
                            } catch (e) {
                              onError(e);
                            }
                          }}
                        />
                      )
                    )}
                  </div>
                ))}
            </div>
          ))}
      </Panel>
      <Panel title="Recently resolved">
        {alerts
          .filter((a) => ids.has(a.server_id) && a.state === "resolved")
          .slice(0, 20)
          .map((a) => (
            <div className="settings-item" key={a.id}>
              <Icon icon="tick-circle" intent="success" />
              <strong>{a.title}</strong>
              <Status value="resolved" />
            </div>
          ))}
      </Panel>
    </>
  );
}
