import { HTMLSelect, Icon } from "@blueprintjs/core";
import type { Server } from "../types";

type GlobalFiltersProps = {
  view: string;
  servers: Server[];
  serverId: string;
  tag: string;
  hours: number;
  onServerChange: (serverId: string) => void;
  onTagChange: (tag: string) => void;
  onHoursChange: (hours: number) => void;
};

export function GlobalFilters({
  view,
  servers,
  serverId,
  tag,
  hours,
  onServerChange,
  onTagChange,
  onHoursChange,
}: GlobalFiltersProps) {
  return (
    <div className="global-filters">
      <Icon icon="filter" size={14} />
      <HTMLSelect
        aria-label="Filter server"
        value={serverId}
        onChange={(e) => onServerChange(e.target.value)}
        options={[
          { label: "All servers", value: "" },
          ...servers.map((s) => ({ label: s.name, value: s.id })),
        ]}
      />
      <HTMLSelect
        aria-label="Filter tag"
        value={tag}
        onChange={(e) => onTagChange(e.target.value)}
        options={[
          { label: "All environments", value: "" },
          ...[...new Set(servers.flatMap((s) => s.tags))].map((t) => ({
            label: t,
            value: t,
          })),
        ]}
      />
      <div className="filter-spacer" />
      {["Overview", "Logs"].includes(view) && (
        <>
          <Icon icon="time" size={14} />
          <HTMLSelect
            aria-label="Time range"
            value={hours}
            onChange={(e) => onHoursChange(Number(e.target.value))}
            options={[
              { label: "Last hour", value: 1 },
              { label: "Last 6 hours", value: 6 },
              { label: "Last 24 hours", value: 24 },
              { label: "Last 7 days", value: 168 },
            ]}
          />
        </>
      )}
    </div>
  );
}
