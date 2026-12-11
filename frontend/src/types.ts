export type User = {
  id: string;
  username: string;
  role: "admin" | "operator" | "viewer";
  sensitive: boolean;
  active: boolean;
  server_ids: string[] | null;
};
export type Server = {
  id: string;
  name: string;
  host: string;
  port: number;
  username: string;
  state: string;
  detail: string;
  tags: string[];
  enabled: boolean;
  stale: boolean;
  last_seen: string | null;
  fingerprint: string;
  docker_enabled: boolean;
  docker_socket: string;
  rabbit: Record<string, unknown> | null;
  maintenance_until: string | null;
};
export type Resource = {
  id: string;
  server_id: string;
  provider: string;
  external_id: string;
  name: string;
  kind: string;
  state: string;
  data: Record<string, any>;
  collected_at: string;
  stale: boolean;
};
export type ComposeMetadata = {
  project: string;
  service: string | null;
  container_number: string | null;
  oneoff: boolean;
  version: string | null;
  working_dir: string | null;
  config_files: string[];
  config_hash: string | null;
};
export type ComposeProject = {
  id: string;
  name: string;
  serverId: string;
  containers: Resource[];
};
export type Alert = {
  id: string;
  server_id: string;
  title: string;
  severity: string;
  state: string;
  since: string;
  evidence: Record<string, any>;
};
export type Event = {
  id: number;
  server_id: string;
  kind: string;
  data: Record<string, any>;
  at: string;
};
export type Log = {
  id: string;
  server_id: string;
  container_id: string;
  container_name: string | null;
  at: string;
  level: string;
  message: string;
};
export type Rule = {
  id?: string;
  name: string;
  metric: string;
  operator: string;
  threshold: number;
  duration: number;
  cooldown: number;
  severity: string;
  enabled: boolean;
  server_ids: string[];
  container_ids: string[];
};
export type Metric = { at: string; values: Record<string, number> };
