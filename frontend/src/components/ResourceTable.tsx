import React, { useState, useEffect } from "react";
import { Button, HTMLSelect, Icon, InputGroup } from "@blueprintjs/core";
import type { Resource, Server } from "../types";
import { time, number, Empty, Status } from "./common";
import { composeOf } from "../compose";

export function ResourceTable({
  items,
  servers,
  onSelect,
  rabbit,
}: {
  items: Resource[];
  servers: Server[];
  onSelect: (r: Resource) => void;
  rabbit?: boolean;
}) {
  const [page, setPage] = useState(0),
    [search, setSearch] = useState(""),
    [sort, setSort] = useState("name");
  const rows = items
    .filter((r) =>
      [
        r.name,
        ...(!rabbit
          ? [composeOf(r)?.project, composeOf(r)?.service, r.data.image]
          : []),
      ].some((value) => value?.toLowerCase().includes(search.toLowerCase())),
    )
    .sort((a, b) =>
      sort === "name"
        ? a.name.localeCompare(b.name)
        : (b.data.messages || 0) - (a.data.messages || 0),
    );
  useEffect(() => setPage(0), [search, items.length]);
  return (
    <>
      <div className="table-toolbar">
        <InputGroup
          leftIcon="search"
          placeholder={
            rabbit
              ? "Find a queue or resource…"
              : "Find a container, project, or service…"
          }
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <HTMLSelect
          aria-label="Sort resources"
          value={sort}
          onChange={(e) => setSort(e.target.value)}
          options={
            rabbit
              ? [
                  { label: "Name", value: "name" },
                  { label: "Most messages", value: "messages" },
                ]
              : [{ label: "Name", value: "name" }]
          }
        />
        <span className="muted">{rows.length} resources</span>
      </div>
      {!rows.length ? (
        <Empty
          title={rabbit ? "No broker metadata yet" : "No containers discovered"}
        >
          Connect a server and enable this provider to begin collecting.
        </Empty>
      ) : (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>
                  {rabbit ? "RESOURCE / VIRTUAL HOST" : "CONTAINER / IMAGE"}
                </th>
                <th>SERVER</th>
                <th>STATUS</th>
                {rabbit ? (
                  <>
                    <th>READY</th>
                    <th>UNACKED</th>
                    <th>TOTAL</th>
                    <th>CONSUMERS</th>
                  </>
                ) : (
                  <>
                    <th>CPU</th>
                    <th>MEMORY</th>
                    <th>RESTARTS</th>
                  </>
                )}
                <th>COLLECTED</th>
              </tr>
            </thead>
            <tbody>
              {rows.slice(page * 40, page * 40 + 40).map((row) => (
                <tr key={row.id}>
                  <td>
                    <button
                      className="text-button resource-name"
                      onClick={() => onSelect(row)}
                    >
                      <Icon icon={rabbit ? "exchange" : "box"} />
                      {row.name}
                    </button>
                    <small>
                      {rabbit
                        ? `${row.kind} · ${row.data.vhost ?? "—"}`
                        : row.data.image}
                    </small>
                    {!rabbit && composeOf(row) && (
                      <small>
                        {composeOf(row)!.project} /{" "}
                        {composeOf(row)!.service || "Unknown service"}
                        {composeOf(row)!.oneoff ? " · one-off" : ""}
                      </small>
                    )}
                  </td>
                  <td>
                    {servers.find((s) => s.id === row.server_id)?.name || "—"}
                  </td>
                  <td>
                    <Status value={row.state} />
                  </td>
                  {rabbit ? (
                    <>
                      <td>
                        {row.data.messages_ready === undefined
                          ? "—"
                          : number(row.data.messages_ready)}
                      </td>
                      <td>
                        {row.data.messages_unacknowledged === undefined
                          ? "—"
                          : number(row.data.messages_unacknowledged)}
                      </td>
                      <td className="strong-number">
                        {row.data.messages === undefined
                          ? "—"
                          : number(row.data.messages)}
                      </td>
                      <td>{row.data.consumers ?? "—"}</td>
                    </>
                  ) : (
                    <>
                      <td>{row.data.cpu_percent?.toFixed(1) ?? "—"}%</td>
                      <td>
                        <div className="meter">
                          <i
                            style={{
                              width: `${Math.min(100, row.data.memory_percent || 0)}%`,
                            }}
                          />
                        </div>
                        {row.data.memory_percent?.toFixed(1) ?? "—"}%
                      </td>
                      <td>{row.data.restart_count ?? 0}</td>
                    </>
                  )}
                  <td className="mono muted">
                    {time(row.collected_at)}
                    {row.stale && <small className="warning-text">Stale</small>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="pagination">
        <span>
          Page {page + 1} of {Math.max(1, Math.ceil(rows.length / 40))}
        </span>
        <Button
          small
          icon="chevron-left"
          aria-label="Previous page"
          disabled={page === 0}
          onClick={() => setPage(page - 1)}
        />
        <Button
          small
          icon="chevron-right"
          aria-label="Next page"
          disabled={(page + 1) * 40 >= rows.length}
          onClick={() => setPage(page + 1)}
        />
      </div>
    </>
  );
}
