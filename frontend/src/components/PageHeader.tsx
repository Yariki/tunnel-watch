import { Button } from "@blueprintjs/core";

type PageHeaderProps = {
  view: string;
  canManage: boolean;
  onConnect: () => void;
};

export function PageHeader({ view, canManage, onConnect }: PageHeaderProps) {
  return (
    <div className="page-title">
      <div>
        <span className="eyebrow">INFRASTRUCTURE INTELLIGENCE</span>
        <h1>
          {view === "Overview"
            ? "Your infrastructure, at a glance."
            : view === "RabbitMQ"
              ? "RabbitMQ observability"
              : view === "Docker"
                ? "Container fleet"
                : view === "Logs"
                  ? "Explore your logs"
                  : view === "Alerts"
                    ? "Signals that need attention"
                    : view === "Servers"
                      ? "Connected servers"
                      : "Workspace settings"}
        </h1>
        <p>
          {view === "Overview"
            ? "Every server. Every service. One clear picture."
            : view === "RabbitMQ"
              ? "Queue depth, delivery rates, and broker health. Metadata only."
              : view === "Servers"
                ? "Secure SSH connections and service discovery across your fleet."
                : view === "Docker"
                  ? "Monitor container health, resource usage, and lifecycle events."
                  : view === "Logs"
                    ? "Search history, follow live output, and find recurring errors."
                    : view === "Alerts"
                      ? "Investigate related failures and acknowledge active alerts."
                      : "Configure access, alerting, and data retention."}
        </p>
      </div>
      {canManage && ["Overview", "Servers"].includes(view) && (
        <Button
          intent="primary"
          icon="plus"
          text="Connect server"
          onClick={onConnect}
        />
      )}
    </div>
  );
}
