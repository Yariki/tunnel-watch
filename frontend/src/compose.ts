import type { ComposeMetadata, ComposeProject, Resource } from "./types";

export function composeOf(resource: Resource): ComposeMetadata | undefined {
  return resource.data.compose?.project ? resource.data.compose : undefined;
}

export function groupProjects(resources: Resource[]): ComposeProject[] {
  const groups = new Map<string, ComposeProject>();
  for (const resource of resources) {
    const compose = composeOf(resource);
    if (
      resource.provider !== "docker" ||
      resource.kind !== "container" ||
      resource.state === "removed" ||
      !compose
    )
      continue;
    const id = JSON.stringify([resource.server_id, compose.project]);
    if (!groups.has(id))
      groups.set(id, {
        id,
        name: compose.project,
        serverId: resource.server_id,
        containers: [],
      });
    groups.get(id)!.containers.push(resource);
  }
  return [...groups.values()].sort(
    (a, b) =>
      a.name.localeCompare(b.name) || a.serverId.localeCompare(b.serverId),
  );
}

export function projectSummary(project: ComposeProject) {
  const containers = project.containers;
  const running = containers.filter((r) => r.state === "running").length;
  const unhealthy = containers.some(
    (r) => r.state === "running" && r.data.health === "unhealthy",
  );
  const failed = containers.some(
    (r) =>
      r.state === "dead" ||
      r.state === "restarting" ||
      (r.state === "exited" && Number(r.data.exit_code) > 0),
  );
  const state = unhealthy
    ? "unhealthy"
    : failed
      ? "degraded"
      : running === containers.length
        ? "running"
        : running
          ? "partial"
          : "stopped";
  // Missing/stale samples must not look like zero resource use.
  const sum = (field: string) =>
    containers.every((r) => !r.stale && typeof r.data[field] === "number")
      ? containers.reduce((total, r) => total + r.data[field], 0)
      : undefined;
  return {
    running,
    state,
    stale: containers.some((r) => r.stale),
    services: new Set(
      containers.map((r) => composeOf(r)?.service).filter(Boolean),
    ).size,
    cpu: sum("cpu_percent"),
    memory: sum("memory_bytes"),
  };
}
