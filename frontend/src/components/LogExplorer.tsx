import React, { useState, useEffect, useCallback } from "react";
import { Button, HTMLSelect, InputGroup, Switch, Tag } from "@blueprintjs/core";
import { api, post } from "../api";
import type { Server, User, Log } from "../types";
import { time, Empty, Panel } from "./common";

export function LogExplorer({
  servers,
  serverId,
  serverIds,
  hours,
  user,
  tick,
  onError,
}: {
  servers: Server[];
  serverId: string;
  serverIds: string[];
  hours: number;
  user: User;
  tick: number;
  onError: (e: unknown) => void;
}) {
  const [rows, setRows] = useState<Log[]>([]),
    [q, setQ] = useState(""),
    [level, setLevel] = useState("");
  const [container, setContainer] = useState("");
  const [containerMatch, setContainerMatch] = useState("prefix");
  const [live, setLive] = useState(true),
    [cursor, setCursor] = useState<string | null>(null),
    [next, setNext] = useState<string | null>(null);
  const [analysis, setAnalysis] = useState<any>(null),
    [summary, setSummary] = useState(""),
    [busy, setBusy] = useState(false),
    [scroll, setScroll] = useState(0);
  const [saved, setSaved] = useState<string[]>(() =>
    JSON.parse(localStorage.getItem("tw-log-filters") || "[]"),
  );
  const allowed = user.role === "admin" || user.sensitive;
  const load = useCallback(async () => {
    if (!allowed) return;
    if (!serverIds.length) {
      setRows([]);
      setNext(null);
      return;
    }
    try {
      const params = new URLSearchParams({
        q,
        level,
        limit: "500",
        hours: String(hours),
      });
      serverIds.forEach((id) => params.append("server_ids", id));
      if (serverId) params.set("server_id", serverId);
      if (container.trim())
        params.set(
          containerMatch === "exact" ? "container_name" : "container_prefix",
          container.trim(),
        );
      if (cursor) params.set("before", cursor);
      const result = await api(`/logs?${params}`);
      setRows(result.items);
      setNext(result.next);
    } catch (e) {
      onError(e);
    }
  }, [
    q,
    level,
    container,
    containerMatch,
    serverId,
    serverIds.join(","),
    hours,
    cursor,
    allowed,
  ]);
  useEffect(() => {
    const timer = setTimeout(load, 300);
    return () => clearTimeout(timer);
  }, [load]);
  useEffect(() => {
    if (live && !cursor) void load();
  }, [tick]);
  useEffect(() => {
    setCursor(null);
    setAnalysis(null);
    setSummary("");
  }, [
    serverId,
    serverIds.join(","),
    hours,
    q,
    level,
    container,
    containerMatch,
  ]);
  if (!allowed)
    return (
      <Empty title="Log access is restricted">
        Ask an administrator for sensitive log access.
      </Empty>
    );
  const start = Math.max(0, Math.floor(scroll / 56) - 3),
    visible = rows.slice(start, start + 22);
  return (
    <>
      <div className="log-controls">
        <InputGroup
          leftIcon="search"
          placeholder="Search stored logs…"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
        <HTMLSelect
          aria-label="Log severity"
          value={level}
          onChange={(e) => setLevel(e.target.value)}
          options={[
            { label: "All levels", value: "" },
            "error",
            "warning",
            "info",
          ]}
        />
        <InputGroup
          leftIcon="box"
          aria-label="Container name filter"
          placeholder="Container name or prefix…"
          value={container}
          onChange={(e) => setContainer(e.target.value)}
          rightElement={
            container ? (
              <Button
                minimal
                icon="cross"
                aria-label="Clear container filter"
                onClick={() => setContainer("")}
              />
            ) : undefined
          }
        />
        <HTMLSelect
          aria-label="Container name match"
          value={containerMatch}
          onChange={(e) => setContainerMatch(e.target.value)}
          options={[
            { label: "Name starts with", value: "prefix" },
            { label: "Exact name", value: "exact" },
          ]}
        />
        <Button
          icon="bookmark"
          text="Save filter"
          disabled={!q}
          onClick={() => {
            const values = [...new Set([...saved, q])].slice(-10);
            setSaved(values);
            localStorage.setItem("tw-log-filters", JSON.stringify(values));
          }}
        />
        <Switch
          checked={live}
          onChange={(e) => {
            setLive(e.currentTarget.checked);
            setCursor(null);
          }}
          label="Live tail"
        />
      </div>
      {saved.length > 0 && (
        <div className="saved-filters">
          {saved.map((s) => (
            <Tag
              key={s}
              interactive
              onClick={() => setQ(s)}
              onRemove={() => {
                const values = saved.filter((v) => v !== s);
                setSaved(values);
                localStorage.setItem("tw-log-filters", JSON.stringify(values));
              }}
            >
              {s}
            </Tag>
          ))}
        </div>
      )}
      <Panel
        title="Container output"
        hint={
          <span className={live ? "live-label" : ""}>
            {live ? "● LIVE" : "PAUSED"} · {rows.length} lines
          </span>
        }
      >
        <div
          className="log-window"
          onScroll={(e) => setScroll(e.currentTarget.scrollTop)}
        >
          {!rows.length ? (
            <Empty title="No matching logs">
              Logs arrive from containers with accessible Docker logging
              drivers.
            </Empty>
          ) : (
            <div style={{ height: rows.length * 56, position: "relative" }}>
              {visible.map((row, index) => (
                <div
                  className="log-line"
                  key={row.id}
                  style={{
                    position: "absolute",
                    top: (start + index) * 56,
                    height: 56,
                  }}
                >
                  <time>{time(row.at)}</time>
                  <span className={`log-level ${row.level}`}>{row.level}</span>
                  <span
                    className="log-source"
                    title={`${row.container_name || "Unknown container"} · ${servers.find((s) => s.id === row.server_id)?.name || row.server_id} · ${row.container_id}`}
                  >
                    <strong>{row.container_name || "Unknown container"}</strong>
                    <small>
                      {servers.find((s) => s.id === row.server_id)?.name} ·{" "}
                      {row.container_id.slice(0, 12)}
                    </small>
                  </span>
                  <code title={row.message}>{row.message}</code>
                </div>
              ))}
            </div>
          )}
        </div>
        <div className="pagination">
          <span>Newest first · payloads redacted before storage</span>
          <Button
            small
            text="Latest"
            onClick={() => {
              setCursor(null);
              setScroll(0);
            }}
          />
          <Button
            small
            text="Older logs"
            disabled={!next}
            onClick={() => {
              setLive(false);
              setCursor(next);
              setScroll(0);
            }}
          />
        </div>
      </Panel>
      <div className="analysis-tools">
        <Button
          icon="diagnosis"
          text="Analyze error patterns"
          disabled={!serverId}
          onClick={async () => {
            try {
              setAnalysis(await api(`/logs/analysis?server_id=${serverId}`));
            } catch (e) {
              onError(e);
            }
          }}
        />
        <Button
          icon="predictive-analysis"
          text="Summarize with local AI"
          disabled={!serverId || user.role === "viewer"}
          loading={busy}
          onClick={async () => {
            setBusy(true);
            try {
              const data = await post(`/servers/${serverId}/summary`);
              setSummary(data.summary);
            } catch (e) {
              onError(e);
            } finally {
              setBusy(false);
            }
          }}
        />
        {!serverId && (
          <span className="muted">Select a server to analyze its logs.</span>
        )}
      </div>
      {analysis && (
        <Panel
          title="Recurring errors · last hour"
          hint={`${analysis.errors} error lines`}
        >
          {analysis.groups.length ? (
            analysis.groups.map((g: any) => (
              <div className="analysis-row" key={g.signature}>
                <Tag intent="danger">{g.count}</Tag>
                <code>{g.signature}</code>
              </div>
            ))
          ) : (
            <Empty title="No error patterns found" />
          )}
        </Panel>
      )}
      {summary && (
        <Panel
          title="Local AI summary"
          hint="Advisory · verify against source logs"
        >
          <pre className="summary">{summary}</pre>
        </Panel>
      )}
    </>
  );
}
