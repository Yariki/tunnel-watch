import { useState } from "react";
import { Button, Dialog, Icon, InputGroup } from "@blueprintjs/core";
import type { ComposeProject, Resource, Server, User } from "../types";
import { composeOf, groupProjects, projectSummary } from "../compose";
import { Empty, Panel, Status } from "./common";
import { ResourceTable } from "./ResourceTable";
import { ComposeConfig } from "./ComposeConfig";

const memory = (bytes: number | undefined) =>
  bytes === undefined ? "—" : `${(bytes / 1024 / 1024).toFixed(1)} MiB`;

export function DockerView({
  items,
  servers,
  user,
  onSelect,
}: {
  items: Resource[];
  servers: Server[];
  user: User;
  onSelect: (resource: Resource) => void;
}) {
  const [mode, setMode] = useState("projects");
  const [search, setSearch] = useState("");
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const projects = groupProjects(items);
  const standalone = items.filter((r) => !composeOf(r));
  const query = search.trim().toLowerCase();
  const matches = (project: ComposeProject) =>
    [
      project.name,
      servers.find((s) => s.id === project.serverId)?.name,
      ...project.containers.flatMap((r) => [
        r.name,
        composeOf(r)?.service,
        r.data.image,
      ]),
    ].some((value) => value?.toLowerCase().includes(query));
  const visible = projects.filter(matches);
  const selected = projects.find((p) => p.id === selectedId);
  const serverName = (id: string) =>
    servers.find((s) => s.id === id)?.name || "Unknown server";
  return (
    <>
      <Panel
        title="Docker inventory"
        hint={`${projects.length} projects · ${items.length} containers`}
      >
        <div className="table-toolbar">
          <div
            className="button-row"
            role="group"
            aria-label="Docker inventory view"
          >
            <Button
              icon="folder-close"
              active={mode === "projects"}
              onClick={() => setMode("projects")}
            >
              Compose projects
            </Button>
            <Button
              icon="box"
              active={mode === "containers"}
              onClick={() => setMode("containers")}
            >
              All containers
            </Button>
          </div>
        </div>
        {mode === "containers" ? (
          <ResourceTable items={items} servers={servers} onSelect={onSelect} />
        ) : (
          <>
            <div className="table-toolbar">
              <InputGroup
                leftIcon="search"
                aria-label="Find a Compose project"
                placeholder="Find a project, service, container, or server…"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
              <span className="muted">{visible.length} projects</span>
            </div>
            {!visible.length && (
              <Empty
                title={
                  query
                    ? "No matching Compose projects"
                    : "No Compose projects discovered"
                }
              >
                Projects appear when containers have Docker Compose labels.
              </Empty>
            )}
            {visible.map((project) => {
              const summary = projectSummary(project);
              const open = expanded.has(project.id);
              return (
                <section className="compose-project" key={project.id}>
                  <div className="compose-project-heading">
                    <Button
                      minimal
                      icon={open ? "chevron-down" : "chevron-right"}
                      aria-label={`${open ? "Collapse" : "Expand"} ${project.name} on ${serverName(project.serverId)}`}
                      aria-expanded={open}
                      onClick={() =>
                        setExpanded((previous) => {
                          const next = new Set(previous);
                          if (next.has(project.id)) next.delete(project.id);
                          else next.add(project.id);
                          return next;
                        })
                      }
                    />
                    <div className="compose-project-name">
                      <button
                        className="text-button resource-name"
                        onClick={() => setSelectedId(project.id)}
                      >
                        <Icon icon="folder-close" />
                        {project.name}
                      </button>
                      <small>
                        {serverName(project.serverId)} · {summary.services}{" "}
                        services · {project.containers.length} containers
                      </small>
                    </div>
                    <Status value={summary.state} />
                    <span className="muted">
                      {summary.running}/{project.containers.length} running
                    </span>
                    <span className="mono">
                      CPU {summary.cpu?.toFixed(1) ?? "—"}%
                    </span>
                    <span className="mono">{memory(summary.memory)}</span>
                    {summary.stale && (
                      <span className="warning-text">Stale</span>
                    )}
                    <Button
                      small
                      minimal
                      icon="info-sign"
                      text="Project info"
                      onClick={() => setSelectedId(project.id)}
                    />
                  </div>
                  {open && (
                    <ResourceTable
                      items={project.containers}
                      servers={servers}
                      onSelect={onSelect}
                    />
                  )}
                </section>
              );
            })}
            {standalone.length > 0 && (
              <section className="standalone-containers">
                <h4>
                  Standalone containers{" "}
                  <span className="muted">({standalone.length})</span>
                </h4>
                <ResourceTable
                  items={standalone}
                  servers={servers}
                  onSelect={onSelect}
                />
              </section>
            )}
          </>
        )}
      </Panel>
      {selected && (
        <Dialog
          isOpen
          title={`Compose project: ${selected.name}`}
          onClose={() => setSelectedId(null)}
          className="detail-dialog"
        >
          <div className="dialog-content">
            <div className="row-between">
              <strong>{serverName(selected.serverId)}</strong>
              <Status value={projectSummary(selected).state} />
            </div>
            <p className="muted">
              {projectSummary(selected).services} services ·{" "}
              {selected.containers.length} containers ·{" "}
              {projectSummary(selected).running} running
              {projectSummary(selected).stale ? " · Stale inventory" : ""}
            </p>
            <ComposeConfig
              key={selected.id}
              resources={selected.containers}
              user={user}
              project
            />
            <h4>Project containers</h4>
            <ResourceTable
              items={selected.containers}
              servers={servers}
              onSelect={(resource) => {
                setSelectedId(null);
                onSelect(resource);
              }}
            />
          </div>
        </Dialog>
      )}
    </>
  );
}
