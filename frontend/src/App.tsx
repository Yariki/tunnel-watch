import { useState, useEffect, useCallback } from "react";
import { Button, Callout, Spinner } from "@blueprintjs/core";
import { api, post, setCsrf } from "./api";
import type { Alert, Event, Metric, Resource, Server, User } from "./types";
import { Panel } from "./components/common";
import { Login } from "./components/Login";
import { ServerDialog } from "./components/ServerDialog";
import { ResourceDetail } from "./components/ResourceDetail";
import { ResourceTable } from "./components/ResourceTable";
import { LogExplorer } from "./components/LogExplorer";
import { Settings } from "./components/Settings";
import { WorkspaceShell } from "./components/WorkspaceShell";
import { PageHeader } from "./components/PageHeader";
import { GlobalFilters } from "./components/GlobalFilters";
import { OverviewView } from "./components/OverviewView";
import { ServersView } from "./components/ServersView";
import { RabbitMQView } from "./components/RabbitMQView";
import { AlertsView } from "./components/AlertsView";

export function App() {
  const [user, setUser] = useState<User | null>(null),
    [loading, setLoading] = useState(true),
    [view, setView] = useState("Overview");
  const [theme, setTheme] = useState(
    localStorage.getItem("tw-theme") || "dark",
  );
  const [servers, setServers] = useState<Server[]>([]),
    [resources, setResources] = useState<Resource[]>([]),
    [alerts, setAlerts] = useState<Alert[]>([]),
    [events, setEvents] = useState<Event[]>([]);
  const [error, setError] = useState(""),
    [serverId, setServerId] = useState(""),
    [tag, setTag] = useState(""),
    [live, setLive] = useState(false),
    [tick, setTick] = useState(0);
  const [dialog, setDialog] = useState<Server | "new" | null>(null),
    [selected, setSelected] = useState<Resource | null>(null),
    [rabbitKind, setRabbitKind] = useState("queue");
  const [metrics, setMetrics] = useState<Metric[]>([]),
    [focusId, setFocusId] = useState(""),
    [hours, setHours] = useState(6);
  const onError = useCallback(
    (e: unknown) => setError(e instanceof Error ? e.message : String(e)),
    [],
  );
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.body.classList.toggle("bp6-dark", theme === "dark");
    localStorage.setItem("tw-theme", theme);
  }, [theme]);
  useEffect(() => {
    api("/auth/me")
      .then((data) => {
        setCsrf(data.csrf);
        setUser(data.user);
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);
  const refresh = useCallback(async () => {
    try {
      const [s, r, a, e] = await Promise.all([
        api<Server[]>("/servers"),
        api<Resource[]>("/resources"),
        api<Alert[]>("/alerts"),
        api<Event[]>("/events"),
      ]);
      setServers(s);
      setResources(r);
      setAlerts(a);
      setEvents(e);
      setTick((t) => t + 1);
    } catch (e) {
      onError(e);
    }
  }, [onError]);
  useEffect(() => {
    if (!user) return;
    void refresh();
    let ws: WebSocket;
    let disposed = false;
    let retry: ReturnType<typeof setTimeout>;
    let cursor = 0;
    let lastRefresh = 0;
    const connect = () => {
      if (disposed) return;
      ws = new WebSocket(
        `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/ws?cursor=${cursor}`,
      );
      ws.onopen = () => setLive(true);
      ws.onmessage = (e) => {
        const data = JSON.parse(e.data);
        cursor = data.cursor;
        if (
          data.type === "resync" ||
          (data.items?.length && Date.now() - lastRefresh > 2000)
        ) {
          lastRefresh = Date.now();
          void refresh();
        }
      };
      ws.onclose = (e) => {
        setLive(false);
        if (e.code === 1008) {
          setUser(null);
          return;
        }
        if (!disposed) retry = setTimeout(connect, 3000);
      };
      ws.onerror = () => ws.close();
    };
    connect();
    const fallback = setInterval(refresh, 15000);
    return () => {
      disposed = true;
      clearTimeout(retry);
      clearInterval(fallback);
      ws?.close();
    };
  }, [user, refresh]);
  const filteredServers = servers.filter(
    (s) => (!serverId || s.id === serverId) && (!tag || s.tags.includes(tag)),
  );
  const ids = new Set(filteredServers.map((s) => s.id)),
    filtered = resources.filter(
      (r) => ids.has(r.server_id) && r.state !== "removed",
    );
  const docker = filtered.filter((r) => r.provider === "docker"),
    queues = filtered.filter(
      (r) => r.provider === "rabbitmq" && r.kind === "queue",
    );
  const activeAlerts = alerts.filter(
    (a) => ids.has(a.server_id) && ["firing", "acknowledged"].includes(a.state),
  );
  const focus =
    filtered.find((r) => r.id === focusId) ||
    docker.find((r) => r.state === "running") ||
    queues[0] ||
    docker[0];
  useEffect(() => {
    if (focus)
      api<Metric[]>(`/resources/${focus.id}/metrics?hours=${hours}`)
        .then(setMetrics)
        .catch(onError);
    else setMetrics([]);
  }, [focus?.id, focus?.collected_at, hours]);
  if (loading)
    return (
      <div className="loading">
        <Spinner />
        <span>Opening workspace…</span>
      </div>
    );
  if (!user) return <Login onLogin={setUser} />;
  const canManage = user.role === "admin";
  const logout = async () => {
    try {
      await post("/auth/logout");
      setUser(null);
      setCsrf("");
    } catch (e) {
      onError(e);
    }
  };
  return (
    <WorkspaceShell
      user={user}
      view={view}
      theme={theme}
      live={live}
      alertCount={activeAlerts.length}
      serverCount={servers.length}
      onNavigate={setView}
      onLogout={logout}
      onToggleTheme={() => setTheme(theme === "dark" ? "light" : "dark")}
      onRefresh={refresh}
      overlays={
        <>
          {dialog && (
            <ServerDialog
              server={dialog === "new" ? undefined : dialog}
              existingTags={servers.flatMap((server) => server.tags)}
              onClose={() => setDialog(null)}
              onSave={() => {
                setDialog(null);
                void refresh();
              }}
            />
          )}
          {selected && (
            <ResourceDetail
              resource={resources.find((r) => r.id === selected.id) || selected}
              theme={theme}
              user={user}
              onClose={() => setSelected(null)}
              refresh={refresh}
              onError={onError}
            />
          )}
        </>
      }
    >
      <PageHeader
        view={view}
        canManage={canManage}
        onConnect={() => setDialog("new")}
      />
      {error && (
        <Callout intent="danger" className="error-banner">
          <div className="row-between">
            <span>{error}</span>
            <Button
              minimal
              icon="cross"
              aria-label="Dismiss error"
              onClick={() => setError("")}
            />
          </div>
        </Callout>
      )}
      {view !== "Settings" && (
        <GlobalFilters
          view={view}
          servers={servers}
          serverId={serverId}
          tag={tag}
          hours={hours}
          onServerChange={setServerId}
          onTagChange={setTag}
          onHoursChange={setHours}
        />
      )}
      {view === "Overview" && (
        <OverviewView
          servers={servers}
          filteredServers={filteredServers}
          docker={docker}
          queues={queues}
          activeAlerts={activeAlerts}
          events={events}
          ids={ids}
          focus={focus}
          metrics={metrics}
          theme={theme}
          canManage={canManage}
          onConnect={() => setDialog("new")}
          onNavigate={setView}
          onFocusChange={setFocusId}
        />
      )}
      {view === "Servers" && (
        <ServersView
          filteredServers={filteredServers}
          canManage={canManage}
          onEdit={setDialog}
          onRefresh={refresh}
          onError={onError}
        />
      )}
      {view === "Docker" && (
        <Panel title="Container inventory" hint="Docker Engine over SSH">
          <ResourceTable
            items={docker}
            servers={servers}
            onSelect={setSelected}
          />
        </Panel>
      )}
      {view === "RabbitMQ" && (
        <RabbitMQView
          queues={queues}
          filtered={filtered}
          servers={servers}
          rabbitKind={rabbitKind}
          onKindChange={setRabbitKind}
          onSelect={setSelected}
        />
      )}
      {view === "Logs" && (
        <LogExplorer
          servers={servers}
          serverId={serverId}
          serverIds={[...ids]}
          hours={hours}
          user={user}
          tick={tick}
          onError={onError}
        />
      )}
      {view === "Alerts" && (
        <AlertsView
          alerts={alerts}
          activeAlerts={activeAlerts}
          filteredServers={filteredServers}
          ids={ids}
          user={user}
          onRefresh={refresh}
          onError={onError}
        />
      )}
      {view === "Settings" && canManage && (
        <Settings servers={servers} resources={resources} onError={onError} />
      )}
    </WorkspaceShell>
  );
}
