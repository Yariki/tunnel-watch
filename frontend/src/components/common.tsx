import React, { useEffect, useRef } from "react";
import { Icon } from "@blueprintjs/core";
import * as echarts from "echarts/core";
import { LineChart } from "echarts/charts";
import {
  GridComponent,
  LegendComponent,
  TooltipComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import type { Metric } from "../types";
echarts.use([
  LineChart,
  GridComponent,
  LegendComponent,
  TooltipComponent,
  CanvasRenderer,
]);

export const time = (value: string | null) =>
  value
    ? new Date(value).toLocaleTimeString([], {
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
      })
    : "Not collected";
export const number = (value: number = 0) =>
  Intl.NumberFormat(undefined, {
    notation: value > 9999 ? "compact" : "standard",
    maximumFractionDigits: 1,
  }).format(value);
const good = new Set(["connected", "running", "healthy", "succeeded", "sent"]);
const bad = new Set([
  "unreachable",
  "auth_failed",
  "host_key_changed",
  "unhealthy",
  "critical",
  "alarm",
  "down",
  "failed",
]);
export function Status({ value }: { value: string }) {
  return (
    <span
      className={`status ${good.has(value) ? "good" : bad.has(value) ? "bad" : "neutral"}`}
    >
      <i />
      {value.replaceAll("_", " ")}
    </span>
  );
}
export function Empty({
  title,
  children,
}: {
  title: string;
  children?: React.ReactNode;
}) {
  return (
    <div className="empty">
      <Icon icon="layers" size={28} />
      <h3>{title}</h3>
      <p>{children}</p>
    </div>
  );
}
export function Field({
  label,
  children,
  hint,
}: {
  label: string;
  children: React.ReactNode;
  hint?: string;
}) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
      {hint && <small>{hint}</small>}
    </label>
  );
}
export function Panel({
  title,
  hint,
  children,
  className = "",
}: {
  title: string;
  hint?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <section className={`panel ${className}`}>
      <div className="panel-heading">
        <h3>{title}</h3>
        {hint && <span>{hint}</span>}
      </div>
      {children}
    </section>
  );
}

export function Chart({
  rows,
  fields,
  theme,
  labels,
  emptyDescription = "History appears after the first successful collection.",
}: {
  rows: Metric[];
  fields: string[];
  theme: string;
  labels?: Record<string, string>;
  emptyDescription?: string;
}) {
  const element = useRef<HTMLDivElement>(null);
  const hasValues = rows.some((row) =>
    fields.some((field) => typeof row.values[field] === "number"),
  );
  useEffect(() => {
    if (!element.current || !hasValues) return;
    const chart = echarts.init(element.current, undefined, {
      renderer: "canvas",
    });
    const color = theme === "dark" ? "#80919f" : "#64748b";
    chart.setOption({
      color: ["#57d6b1", "#6e9ff5", "#eeaf61"],
      animation: false,
      tooltip: { trigger: "axis" },
      legend: { bottom: 0, textStyle: { color }, icon: "circle" },
      grid: { left: 50, right: 20, top: 20, bottom: 55 },
      xAxis: {
        type: "time",
        axisLabel: { color, hideOverlap: true },
        splitNumber: 4,
        axisLine: {
          lineStyle: { color: theme === "dark" ? "#29343e" : "#e2e8f0" },
        },
      },
      yAxis: {
        type: "value",
        axisLabel: { color },
        splitLine: {
          lineStyle: { color: theme === "dark" ? "#1e2b35" : "#edf2f7" },
        },
      },
      series: fields.map((name) => ({
        name: labels?.[name] || name.replaceAll("_", " "),
        type: "line",
        showSymbol: rows.length <= 1 || rows.some((row) => typeof row.values[name] !== "number"),
        smooth: false,
        areaStyle: { opacity: 0.05 },
        data: rows.map((row) => [row.at, row.values[name] ?? null]),
      })),
    });
    const observer = new ResizeObserver(() => chart.resize());
    observer.observe(element.current);
    return () => {
      observer.disconnect();
      chart.dispose();
    };
  }, [rows, fields.join(","), theme, labels]);
  return hasValues ? (
    <div
      ref={element}
      className="chart"
      aria-label="Historical metrics chart"
    />
  ) : (
    <Empty title="Waiting for measurements">
      {emptyDescription}
    </Empty>
  );
}
