import { Button, Tag } from "@blueprintjs/core";
import { patch } from "../api";
import type { Server } from "../types";
import { Empty, Panel, Status, time } from "./common";

type ServersViewProps = {
  filteredServers: Server[];
  canManage: boolean;
  onEdit: (server: Server) => void;
  onRefresh: () => Promise<void>;
  onError: (error: unknown) => void;
};

export function ServersView({
  filteredServers,
  canManage,
  onEdit,
  onRefresh,
  onError,
}: ServersViewProps) {
  return (
    <div className="server-cards">
      {!filteredServers.length && (
        <Empty title="No servers connected">
          Add an SSH connection to start monitoring.
        </Empty>
      )}
      {filteredServers.map((s) => (
        <Panel
          key={s.id}
          title={s.name}
          hint={
            <Status
              value={s.stale && s.state === "connected" ? "stale" : s.state}
            />
          }
        >
          <div className="server-card-body">
            <code>
              {s.username}@{s.host}:{s.port}
            </code>
            <p>{s.detail}</p>
            <div className="button-row">
              {s.tags.map((t) => (
                <Tag minimal key={t}>
                  {t}
                </Tag>
              ))}
            </div>
            <dl>
              <dt>Last successful collection</dt>
              <dd>{time(s.last_seen)}</dd>
              <dt>Providers</dt>
              <dd>
                {[s.docker_enabled ? "Docker" : "", s.rabbit ? "RabbitMQ" : ""]
                  .filter(Boolean)
                  .join(" · ") || "SSH only"}
              </dd>
            </dl>
            {s.maintenance_until && (
              <p>
                Maintenance until{" "}
                {new Date(s.maintenance_until).toLocaleString()}
              </p>
            )}
            {canManage && (
              <div className="button-row">
                <Button
                  small
                  icon="edit"
                  text="Connection"
                  onClick={() => onEdit(s)}
                />
                <Button
                  small
                  icon={s.enabled ? "pause" : "play"}
                  text={s.enabled ? "Pause" : "Resume"}
                  onClick={async () => {
                    try {
                      await patch(`/servers/${s.id}`, {
                        enabled: !s.enabled,
                      });
                      await onRefresh();
                    } catch (e) {
                      onError(e);
                    }
                  }}
                />
                <Button
                  small
                  icon="time"
                  text="Mute 1h"
                  onClick={async () => {
                    try {
                      await patch(`/servers/${s.id}`, {
                        maintenance_until: new Date(
                          Date.now() + 3600000,
                        ).toISOString(),
                      });
                      await onRefresh();
                    } catch (e) {
                      onError(e);
                    }
                  }}
                />
              </div>
            )}
          </div>
        </Panel>
      ))}
    </div>
  );
}
