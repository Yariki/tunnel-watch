import React, { useState, useEffect } from "react";
import { Button, Callout, Dialog, HTMLSelect } from "@blueprintjs/core";
import { api, post } from "../api";
import type { Metric, Resource, User } from "../types";
import { Chart, Status } from "./common";
import { ComposeConfig } from "./ComposeConfig";

const dockerCharts = {
  usage: { label: "CPU and memory (%)", fields: ["cpu_percent", "memory_percent"] },
  network: {
    label: "Network throughput (bytes/s)",
    fields: ["network_rx_bytes_per_second", "network_tx_bytes_per_second"],
  },
  disk: {
    label: "Disk throughput (bytes/s)",
    fields: ["block_read_bytes_per_second", "block_write_bytes_per_second"],
  },
  restarts: { label: "Restarts in the last 5 minutes", fields: ["restarts_5m"] },
};

const dockerMetricLabels = {
  network_rx_bytes_per_second: "Receive",
  network_tx_bytes_per_second: "Send",
  block_read_bytes_per_second: "Read",
  block_write_bytes_per_second: "Write",
  restarts_5m: "Restarts / 5 min",
};

export function ResourceDetail({
  resource,
  theme,
  user,
  onClose,
  refresh,
  onError,
}: {
  resource: Resource;
  theme: string;
  user: User;
  onClose: () => void;
  refresh: () => void;
  onError: (e: unknown) => void;
}) {
  const [metrics, setMetrics] = useState<Metric[]>([]),
    [hours, setHours] = useState(6);
  const [chart, setChart] = useState<keyof typeof dockerCharts>("usage");
  const [operation, setOperation] = useState(""),
    [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{
    id: string;
    state: string;
    detail: string;
  } | null>(null);
  useEffect(() => {
    if (!result || !["pending", "running"].includes(result.state)) return;
    const timer = setInterval(async () => {
      try {
        const jobs =
          await api<{ id: string; state: string; detail: string }[]>(
            "/operations",
          );
        const job = jobs.find((job) => job.id === result.id);
        if (job) setResult(job);
      } catch (e) {
        onError(e);
      }
    }, 2000);
    return () => clearInterval(timer);
  }, [result?.id, result?.state]);
  useEffect(() => {
    api<Metric[]>(`/resources/${resource.id}/metrics?hours=${hours}`)
      .then(setMetrics)
      .catch(onError);
  }, [resource.id, resource.collected_at, hours]);
  const fields =
    resource.provider === "docker"
      ? dockerCharts[chart].fields
      : ["messages", "messages_ready", "messages_unacknowledged"];
  const canOperate =
    resource.provider === "docker" &&
    resource.kind === "container" &&
    user.role !== "viewer";
  return (
    <Dialog
      isOpen
      title={resource.name}
      onClose={onClose}
      className="detail-dialog"
    >
      <div className="dialog-content">
        <div className="row-between">
          <Status value={resource.state} />
          <HTMLSelect
            value={hours}
            onChange={(e) => setHours(Number(e.target.value))}
            options={[
              { label: "Last hour", value: 1 },
              { label: "Last 6 hours", value: 6 },
              { label: "Last 24 hours", value: 24 },
              { label: "Last 7 days", value: 168 },
            ]}
          />
        </div>
        {resource.provider === "docker" && (
          <label className="field">
            <span>Metric history</span>
            <HTMLSelect
              aria-label="Metric history"
              value={chart}
              onChange={(e) => setChart(e.target.value as keyof typeof dockerCharts)}
              options={Object.entries(dockerCharts).map(([value, { label }]) => ({ value, label }))}
            />
            {chart !== "usage" && (
              <small>
                {chart === "restarts"
                  ? "Requires five minutes of continuous observations. Restarts are counted when first observed."
                  : "Rates use two valid samples. Missing or reset counters and collection gaps are unavailable."}
                {hours > 24 && " Older history uses hourly averages."}
              </small>
            )}
          </label>
        )}
        <Chart
          rows={metrics}
          fields={fields}
          theme={theme}
          labels={resource.provider === "docker" ? dockerMetricLabels : undefined}
          emptyDescription={resource.provider === "docker" && chart !== "usage"
            ? "History appears once enough valid samples are available. Missing or unsupported counters remain unavailable."
            : undefined}
        />
        <p className="muted">
          Last collected {new Date(resource.collected_at).toLocaleString()}
        </p>
        <div className="metadata-grid">
          {Object.entries(resource.data)
            .filter(([key]) => key !== "compose")
            .map(([key, value]) => (
              <div key={key}>
                <span>{key.replaceAll("_", " ")}</span>
                <code>
                  {typeof value === "object"
                    ? JSON.stringify(value)
                    : String(value)}
                </code>
              </div>
            ))}
        </div>
        {resource.provider === "docker" && (
          <ComposeConfig resources={[resource]} user={user} />
        )}
        {canOperate && (
          <div className="operation-box">
            <h4>Container operations</h4>
            <div className="button-row">
              {["start", "stop", "restart"].map((action) => (
                <Button
                  key={action}
                  text={action}
                  icon={
                    action === "start"
                      ? "play"
                      : action === "stop"
                        ? "stop"
                        : "refresh"
                  }
                  onClick={() => setOperation(action)}
                />
              ))}
            </div>
            {operation && (
              <Callout intent="warning">
                <p>
                  {operation} <strong>{resource.name}</strong>? This changes the
                  remote container and is audited.
                </p>
                <Button
                  intent="warning"
                  loading={busy}
                  text={`Confirm ${operation}`}
                  onClick={async () => {
                    setBusy(true);
                    try {
                      const job = await post(
                        `/resources/${resource.id}/operations`,
                        {
                          action: operation,
                          confirmed: true,
                        },
                      );
                      setResult(job);
                      setOperation("");
                      refresh();
                    } catch (e) {
                      onError(e);
                    } finally {
                      setBusy(false);
                    }
                  }}
                />
                <Button
                  minimal
                  text="Cancel"
                  onClick={() => setOperation("")}
                />
              </Callout>
            )}
            {result && (
              <Callout
                intent={
                  result.state === "succeeded"
                    ? "success"
                    : result.state === "uncertain"
                      ? "warning"
                      : "primary"
                }
              >
                <strong>Operation {result.state}</strong>
                <p>
                  {result.detail ||
                    "The worker will execute this request and record its result."}
                </p>
              </Callout>
            )}
          </div>
        )}
      </div>
    </Dialog>
  );
}
