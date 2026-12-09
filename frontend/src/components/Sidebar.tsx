import React from "react";
import { Icon } from "@blueprintjs/core";
import type { IconName } from "@blueprintjs/core";
import type { User } from "../types";

const navigation: { name: string; icon: IconName; section?: string }[] = [
  { name: "Overview", icon: "dashboard", section: "WORKSPACE" },
  { name: "Servers", icon: "database" },
  { name: "Docker", icon: "box" },
  { name: "RabbitMQ", icon: "exchange" },
  { name: "Logs", icon: "console", section: "OBSERVABILITY" },
  { name: "Alerts", icon: "notifications" },
  { name: "Settings", icon: "cog", section: "MANAGEMENT" },
];

type SidebarProps = {
  user: User;
  view: string;
  alertCount: number;
  serverCount: number;
  onNavigate: (view: string) => void;
  onLogout: () => void;
};

export function Sidebar({
  user,
  view,
  alertCount,
  serverCount,
  onNavigate,
  onLogout,
}: SidebarProps) {
  const canManage = user.role === "admin";
  return (
    <aside className="sidebar">
      <div className="brand">
        <div className="brand-icon">
          <Icon icon="data-connection" size={22} />
        </div>
        <strong>
          tunnel<span>watch</span>
        </strong>
      </div>
      <div className="workspace-badge">
        <span className="workspace-avatar">TW</span>
        <div>
          Infrastructure<small>Self-hosted workspace</small>
        </div>
        <Icon icon="chevron-down" size={12} />
      </div>
      <nav>
        {navigation
          .filter((n) => n.name !== "Settings" || canManage)
          .map((n) => (
            <React.Fragment key={n.name}>
              {n.section && <span className="nav-label">{n.section}</span>}
              <button
                onClick={() => onNavigate(n.name)}
                className={view === n.name ? "active" : ""}
              >
                <Icon icon={n.icon} size={17} />
                <span>{n.name}</span>
                {n.name === "Alerts" && alertCount > 0 && <b>{alertCount}</b>}
                {n.name === "Servers" && <em>{serverCount}</em>}
              </button>
            </React.Fragment>
          ))}
      </nav>
      <div className="sidebar-bottom">
        <div className="transport-note">
          <Icon icon="lock" />
          <div>
            Private by design<small>Connected over verified SSH</small>
          </div>
        </div>
        <button className="profile" onClick={onLogout} title="Sign out">
          <span className="avatar">
            {user.username.slice(0, 2).toUpperCase()}
          </span>
          <div>
            {user.username}
            <small>{user.role}</small>
          </div>
          <Icon icon="log-out" />
        </button>
      </div>
    </aside>
  );
}
