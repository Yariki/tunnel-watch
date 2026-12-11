import React, { useState, useEffect } from "react";
import {
  Button,
  Checkbox,
  HTMLSelect,
  Icon,
  Switch,
  Tag,
} from "@blueprintjs/core";
import { api, post, put, patch } from "../api";
import type { Resource, Server, Rule } from "../types";
import { Field, Panel, Empty, Status, time } from "./common";
import { RULE_METRICS } from "../metrics";

export function Settings({
  servers,
  resources,
  onError,
}: {
  servers: Server[];
  resources: Resource[];
  onError: (e: unknown) => void;
}) {
  const [tab, setTab] = useState("Rules"),
    [data, setData] = useState<any[]>([]),
    [system, setSystem] = useState<any>(null),
    [deliveries, setDeliveries] = useState<any[]>([]);
  const [rule, setRule] = useState<Rule>({
    name: "",
    metric: "messages",
    operator: "gt",
    threshold: 1000,
    duration: 60,
    cooldown: 900,
    severity: "warning",
    enabled: true,
    server_ids: [],
    container_ids: [],
  });
  const [channel, setChannel] = useState({
    name: "",
    kind: "webhook",
    config: '{"url":"https://example.com/alerts"}',
  });
  const [account, setAccount] = useState({
    username: "",
    password: "",
    role: "viewer",
    sensitive: false,
    server_ids: null as string[] | null,
  });
  const [busy, setBusy] = useState(false);
  const selectedMetric = RULE_METRICS.find((metric) => metric.value === rule.metric);
  const load = async () => {
    try {
      if (tab === "System") setSystem(await api("/system"));
      else
        setData(
          await api(
            `/${{ Rules: "rules", Notifications: "channels", Users: "users", Audit: "audit", Operations: "operations" }[tab]}`,
          ),
        );
      if (tab === "Notifications") setDeliveries(await api("/deliveries"));
    } catch (e) {
      onError(e);
    }
  };
  useEffect(() => {
    setData([]);
    void load();
  }, [tab]);
  const submit = async (action: () => Promise<unknown>) => {
    setBusy(true);
    try {
      await action();
      await load();
    } catch (e) {
      onError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <div className="tabs">
        {[
          "Rules",
          "Notifications",
          "Users",
          "Audit",
          "Operations",
          "System",
        ].map((t) => (
          <button
            key={t}
            className={t === tab ? "active" : ""}
            onClick={() => setTab(t)}
          >
            {t}
          </button>
        ))}
      </div>
      {tab === "Rules" && (
        <div className="settings-grid">
          <Panel title="Alert rules" hint={`${data.length} rules`}>
            {data.map((r) => (
              <div className="settings-item" key={r.id}>
                <div>
                  <strong>{r.name}</strong>
                  <small>
                    {r.metric} {r.operator} {r.threshold} · for {r.duration}s ·
                    cooldown {r.cooldown}s
                    {r.metric === "error_logs" && r.container_ids?.length
                      ? ` · ${r.container_ids.length} containers`
                      : ""}
                  </small>
                </div>
                <Tag intent={r.severity === "critical" ? "danger" : "warning"}>
                  {r.severity}
                </Tag>
                <Switch
                  aria-label={`Enable ${r.name}`}
                  checked={r.enabled}
                  onChange={() => {
                    const { id, ...body } = r;
                    void submit(() =>
                      put(`/rules/${id}`, { ...body, enabled: !r.enabled }),
                    );
                  }}
                />
                <Button
                  minimal
                  icon="edit"
                  aria-label={`Edit ${r.name}`}
                  onClick={() => setRule(r)}
                />
              </div>
            ))}
          </Panel>
          <Panel title={rule.id ? "Edit rule" : "Create a rule"}>
            <form
              className="settings-form"
              onSubmit={(e) => {
                e.preventDefault();
                void submit(async () => {
                  const { id, ...body } = rule;
                  if (id) await put(`/rules/${id}`, body);
                  else await post("/rules", body);
                  setRule({ ...rule, id: undefined, name: "" });
                });
              }}
            >
              <Field label="Rule name">
                <input
                  required
                  value={rule.name}
                  onChange={(e) => setRule({ ...rule, name: e.target.value })}
                />
              </Field>
              <Field label="Metric">
                <HTMLSelect
                  aria-describedby="rule-metric-description"
                  value={rule.metric}
                  onChange={(e) => setRule({
                    ...rule,
                    metric: e.target.value,
                    container_ids: e.target.value === "error_logs" ? rule.container_ids : [],
                  })}
                  options={RULE_METRICS.map(({ value, label }) => ({ value, label }))}
                />
              </Field>
              <div
                id="rule-metric-description"
                className="metric-description"
                aria-live="polite"
                aria-atomic="true"
              >
                {selectedMetric ? (
                  <>
                    <strong>{selectedMetric.label}</strong>
                    <p>{selectedMetric.description}</p>
                    <dl>
                      <dt>Unit</dt><dd>{selectedMetric.unit}</dd>
                      <dt>Source</dt><dd>{selectedMetric.source}</dd>
                    </dl>
                    <p>{selectedMetric.guidance}</p>
                  </>
                ) : <p>No description is available for this metric.</p>}
              </div>
              <div className="form-grid">
                <Field label="Condition">
                  <HTMLSelect
                    value={rule.operator}
                    onChange={(e) =>
                      setRule({ ...rule, operator: e.target.value })
                    }
                    options={["gt", "gte", "lt", "lte", "eq"]}
                  />
                </Field>
                <Field label="Threshold">
                  <input
                    type="number"
                    value={rule.threshold}
                    onChange={(e) =>
                      setRule({ ...rule, threshold: Number(e.target.value) })
                    }
                  />
                </Field>
                <Field label="Sustained for (seconds)">
                  <input
                    type="number"
                    min="0"
                    value={rule.duration}
                    onChange={(e) =>
                      setRule({ ...rule, duration: Number(e.target.value) })
                    }
                  />
                </Field>
                <Field label="Cooldown (seconds)">
                  <input
                    type="number"
                    min="30"
                    value={rule.cooldown}
                    onChange={(e) =>
                      setRule({ ...rule, cooldown: Number(e.target.value) })
                    }
                  />
                </Field>
              </div>
              <Field label="Severity">
                <HTMLSelect
                  value={rule.severity}
                  onChange={(e) =>
                    setRule({ ...rule, severity: e.target.value })
                  }
                  options={["info", "warning", "critical"]}
                />
              </Field>
              <Field
                label="Server scope"
                hint="Choose one server or apply the rule to the whole fleet."
              >
                <HTMLSelect
                  value={rule.server_ids[0] || ""}
                  onChange={(e) =>
                    setRule({
                      ...rule,
                      server_ids: e.target.value ? [e.target.value] : [],
                      container_ids: e.target.value
                        ? rule.container_ids.filter((id) =>
                            resources.some(
                              (resource) =>
                                resource.external_id === id &&
                                resource.server_id === e.target.value,
                            ),
                          )
                        : rule.container_ids,
                    })
                  }
                  options={[
                    { label: "All servers", value: "" },
                    ...servers.map((s) => ({ label: s.name, value: s.id })),
                  ]}
                />
              </Field>
              {rule.metric === "error_logs" && (
                <Field
                  label="Container scope"
                  hint="Leave empty to combine errors from all containers in the selected server scope."
                >
                  <div className="rule-container-scope">
                    {resources
                      .filter((resource) =>
                        resource.provider === "docker" &&
                        resource.kind === "container" &&
                        (resource.state !== "removed" || rule.container_ids.includes(resource.external_id)) &&
                        (!rule.server_ids.length || rule.server_ids.includes(resource.server_id)),
                      )
                      .sort((a, b) => a.name.localeCompare(b.name))
                      .map((resource) => (
                        <Checkbox
                          key={`${resource.server_id}:${resource.external_id}`}
                          checked={rule.container_ids.includes(resource.external_id)}
                          label={`${resource.name}${resource.state === "removed" ? " (removed)" : ""} · ${servers.find((server) => server.id === resource.server_id)?.name || "Unknown server"} · ${resource.external_id.slice(0, 12)}`}
                          onChange={(event) => setRule({
                            ...rule,
                            container_ids: event.currentTarget.checked
                              ? [...new Set([...rule.container_ids, resource.external_id])]
                              : rule.container_ids.filter((id) => id !== resource.external_id),
                          })}
                        />
                      ))}
                    {!resources.some((resource) =>
                      resource.provider === "docker" &&
                      resource.kind === "container" &&
                      (resource.state !== "removed" || rule.container_ids.includes(resource.external_id)) &&
                      (!rule.server_ids.length || rule.server_ids.includes(resource.server_id)),
                    ) && <small>No containers discovered in this server scope.</small>}
                  </div>
                </Field>
              )}
              <Button
                type="submit"
                intent="primary"
                loading={busy}
                text="Save rule"
              />
            </form>
          </Panel>
        </div>
      )}
      {tab === "Notifications" && (
        <div className="settings-grid">
          <div>
            <Panel title="Notification channels">
              {!data.length && (
                <Empty title="No channels configured">
                  Connect email, ntfy, or a webhook.
                </Empty>
              )}
              {data.map((c) => (
                <div className="settings-item" key={c.id}>
                  <div>
                    <strong>{c.name}</strong>
                    <small>{c.kind}</small>
                  </div>
                  <Button
                    text="Send test"
                    small
                    onClick={() =>
                      void submit(() => post(`/channels/${c.id}/test`))
                    }
                  />
                </div>
              ))}
            </Panel>
            <Panel
              title="Delivery history"
              hint={
                <Button
                  minimal
                  small
                  icon="refresh"
                  aria-label="Refresh deliveries"
                  onClick={load}
                />
              }
            >
              {deliveries.map((d) => (
                <div className="settings-item" key={d.id}>
                  <div>
                    <strong>{d.payload.title}</strong>
                    <small>
                      {d.attempts} attempts · {d.detail}
                    </small>
                  </div>
                  <Status value={d.state} />
                </div>
              ))}
            </Panel>
          </div>
          <Panel title="Add notification channel">
            <form
              className="settings-form"
              onSubmit={(e) => {
                e.preventDefault();
                void submit(() =>
                  post("/channels", {
                    ...channel,
                    config: JSON.parse(channel.config),
                    enabled: true,
                  }),
                );
              }}
            >
              <Field label="Channel name">
                <input
                  required
                  value={channel.name}
                  onChange={(e) =>
                    setChannel({ ...channel, name: e.target.value })
                  }
                />
              </Field>
              <Field label="Delivery method">
                <HTMLSelect
                  value={channel.kind}
                  onChange={(e) => {
                    const kind = e.target.value;
                    setChannel({
                      ...channel,
                      kind,
                      config:
                        kind === "email"
                          ? '{"hostname":"smtp.example.com","port":587,"sender":"monitor@example.com","recipients":["ops@example.com"],"username":"","password":""}'
                          : kind === "ntfy"
                            ? '{"url":"https://ntfy.sh","topic":"your-private-topic","token":""}'
                            : '{"url":"https://example.com/alerts","secret":""}',
                    });
                  }}
                  options={["webhook", "ntfy", "email"]}
                />
              </Field>
              <Field
                label="Connection settings (JSON)"
                hint="Stored encrypted. Credentials cannot be read back."
              >
                <textarea
                  rows={10}
                  value={channel.config}
                  onChange={(e) =>
                    setChannel({ ...channel, config: e.target.value })
                  }
                />
              </Field>
              <Button
                type="submit"
                intent="primary"
                loading={busy}
                text="Add channel"
              />
            </form>
          </Panel>
        </div>
      )}
      {tab === "Users" && (
        <div className="settings-grid">
          <Panel title="Workspace members">
            {data.map((u) => (
              <div className="settings-item" key={u.id}>
                <div>
                  <strong>{u.username}</strong>
                  <small>
                    {u.role} ·{" "}
                    {u.server_ids === null
                      ? "All servers"
                      : `${u.server_ids.length} servers`}{" "}
                    · {u.role === "admin" || u.sensitive ? "Logs and Compose files" : "Metadata only"}
                  </small>
                </div>
                <Switch
                  aria-label={`Enable ${u.username}`}
                  checked={u.active}
                  onChange={() =>
                    void submit(() =>
                      patch(`/users/${u.id}`, { active: !u.active }),
                    )
                  }
                />
              </div>
            ))}
          </Panel>
          <Panel title="Invite a local user">
            <form
              className="settings-form"
              onSubmit={(e) => {
                e.preventDefault();
                void submit(async () => {
                  await post("/users", account);
                  setAccount({ ...account, username: "", password: "" });
                });
              }}
            >
              <Field label="Username">
                <input
                  required
                  value={account.username}
                  onChange={(e) =>
                    setAccount({ ...account, username: e.target.value })
                  }
                />
              </Field>
              <Field label="Password (at least 12 characters)">
                <input
                  required
                  type="password"
                  minLength={12}
                  value={account.password}
                  onChange={(e) =>
                    setAccount({ ...account, password: e.target.value })
                  }
                />
              </Field>
              <Field label="Role">
                <HTMLSelect
                  value={account.role}
                  onChange={(e) =>
                    setAccount({ ...account, role: e.target.value })
                  }
                  options={["viewer", "operator", "admin"]}
                />
              </Field>
              <Checkbox
                label="Allow access to sensitive logs and Compose files"
                checked={account.sensitive}
                onChange={(e) =>
                  setAccount({ ...account, sensitive: e.currentTarget.checked })
                }
              />
              <Checkbox
                label="Access all servers"
                checked={account.server_ids === null}
                onChange={(e) =>
                  setAccount({
                    ...account,
                    server_ids: e.currentTarget.checked ? null : [],
                  })
                }
              />
              {account.server_ids !== null &&
                servers.map((s) => (
                  <Checkbox
                    key={s.id}
                    label={s.name}
                    checked={account.server_ids!.includes(s.id)}
                    onChange={(e) =>
                      setAccount({
                        ...account,
                        server_ids: e.currentTarget.checked
                          ? [...account.server_ids!, s.id]
                          : account.server_ids!.filter((id) => id !== s.id),
                      })
                    }
                  />
                ))}
              <Button
                type="submit"
                intent="primary"
                loading={busy}
                text="Create user"
              />
            </form>
          </Panel>
        </div>
      )}
      {(tab === "Audit" || tab === "Operations") && (
        <Panel
          title={
            tab === "Audit" ? "Audit trail" : "Container operation history"
          }
        >
          {!data.length && <Empty title="No records yet" />}
          {data.map((row) => (
            <div className="settings-item" key={row.id}>
              <span className="mono muted">
                {new Date(row.at).toLocaleString()}
              </span>
              <strong>{row.action}</strong>
              <span>{row.actor || row.container_id?.slice(0, 12)}</span>
              {row.state && <Status value={row.state} />}
              <small>
                {typeof row.detail === "string"
                  ? row.detail
                  : JSON.stringify(row.detail)}
              </small>
            </div>
          ))}
        </Panel>
      )}
      {tab === "System" && system && (
        <div className="settings-grid">
          <Panel title="Monitoring workers">
            {system.workers.length ? (
              system.workers.map((w: any) => (
                <div className="settings-item" key={w.id}>
                  <Icon icon="cog" />
                  <div>
                    <strong>{w.id.slice(0, 8)}</strong>
                    <small>
                      {w.data.servers} servers · heartbeat {time(w.at)}
                    </small>
                  </div>
                  <Status
                    value={
                      Date.now() - Date.parse(w.at) < 30000
                        ? "connected"
                        : "unreachable"
                    }
                  />
                </div>
              ))
            ) : (
              <Empty title="No worker heartbeat" />
            )}
          </Panel>
          <Panel title="Retention & collection">
            <div className="settings-form">
              {Object.entries(system.retention).map(([k, v]) => (
                <div className="row-between" key={k}>
                  <span>{k}</span>
                  <strong>{String(v)} days</strong>
                </div>
              ))}
              <hr />
              <p>Collection interval: {system.poll_seconds}s</p>
              <p>Local AI: {system.ai_enabled ? "Configured" : "Disabled"}</p>
              <small className="muted">
                Retention is configured through deployment environment
                variables.
              </small>
            </div>
          </Panel>
        </div>
      )}
    </>
  );
}
