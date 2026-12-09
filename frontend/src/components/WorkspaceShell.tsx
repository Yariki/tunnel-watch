import type { ReactNode } from "react";
import { Button, Icon } from "@blueprintjs/core";
import type { User } from "../types";
import { Sidebar } from "./Sidebar";

type WorkspaceShellProps = {
  user: User;
  view: string;
  theme: string;
  live: boolean;
  alertCount: number;
  serverCount: number;
  onNavigate: (view: string) => void;
  onLogout: () => void;
  onToggleTheme: () => void;
  onRefresh: () => void;
  children: ReactNode;
  overlays: ReactNode;
};

export function WorkspaceShell({
  user,
  view,
  theme,
  live,
  alertCount,
  serverCount,
  onNavigate,
  onLogout,
  onToggleTheme,
  onRefresh,
  children,
  overlays,
}: WorkspaceShellProps) {
  return (
    <div className="app-shell">
      <Sidebar
        user={user}
        view={view}
        alertCount={alertCount}
        serverCount={serverCount}
        onNavigate={onNavigate}
        onLogout={onLogout}
      />
      <div className="main-shell">
        <header className="topbar">
          <div className="breadcrumb">
            Workspace <Icon icon="chevron-right" size={12} />{" "}
            <strong>{view}</strong>
          </div>
          <div className="topbar-actions">
            <span className={`connection-pill ${live ? "online" : ""}`}>
              <i />
              {live ? "Live updates" : "Reconnecting"}
            </span>
            <span className="divider" />
            <Button
              minimal
              icon={theme === "dark" ? "flash" : "moon"}
              aria-label="Toggle theme"
              onClick={onToggleTheme}
            />
            <Button
              minimal
              icon="refresh"
              aria-label="Refresh dashboard"
              onClick={onRefresh}
            />
          </div>
        </header>
        <main className="main-content">
          {children}
          <footer>
            <span>
              <i className="dot green" />
              TUNNEL WATCH <b>v0.1</b>
            </span>
            <span>Self-hosted · Agentless observability</span>
          </footer>
        </main>
      </div>
      {overlays}
    </div>
  );
}
