import assert from "node:assert/strict";
import { test } from "node:test";
import { groupProjects, projectSummary } from "../src/compose.ts";

function container(id, server = "first", project = "shop", overrides = {}) {
  return {
    id,
    server_id: server,
    provider: "docker",
    kind: "container",
    state: "running",
    stale: false,
    data: {
      compose: project ? { project, service: "web" } : undefined,
      cpu_percent: 5,
      memory_bytes: 100,
    },
    ...overrides,
  };
}

test("projects use server and explicit labels, preserve replicas, and exclude removed containers", () => {
  const groups = groupProjects([
    container("custom-name"),
    container("replica"),
    container("other-host", "second"),
    container("shop-web-1", "first", null),
    container("removed", "first", "shop", { state: "removed" }),
    container("broker", "first", "shop", { provider: "rabbitmq" }),
  ]);
  assert.equal(groups.length, 2);
  assert.notEqual(groups[0].id, groups[1].id);
  assert.deepEqual(
    groups[0].containers.map((r) => r.id),
    ["custom-name", "replica"],
  );
  assert.equal(projectSummary(groups[0]).services, 1);
  assert.equal(projectSummary(groups[0]).cpu, 10);
  assert.equal(projectSummary(groups[0]).memory, 200);
});

test("project state reflects partial, unhealthy, restarting, failed and stopped members", () => {
  const summary = (...containers) => projectSummary({ containers });
  const running = container("running");
  const stopped = container("stopped", "first", "shop", { state: "exited" });
  assert.equal(summary(running).state, "running");
  assert.equal(summary(running, stopped).state, "partial");
  assert.equal(summary(stopped).state, "stopped");
  assert.equal(
    summary({ ...running, data: { health: "unhealthy" } }).state,
    "unhealthy",
  );
  assert.equal(summary({ ...running, state: "restarting" }).state, "degraded");
  assert.equal(
    summary({ ...stopped, data: { exit_code: 1 } }).state,
    "degraded",
  );
});

test("missing and stale samples do not produce misleading project totals", () => {
  const summary = projectSummary({
    containers: [container("stale", "first", "shop", { stale: true })],
  });
  assert.equal(summary.stale, true);
  assert.equal(summary.cpu, undefined);
  assert.equal(summary.memory, undefined);
  assert.equal(
    projectSummary({
      containers: [container("no-stats", "first", "shop", { data: {} })],
    }).cpu,
    undefined,
  );
});
