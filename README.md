# Tunnel Watch

Self-hosted infrastructure monitoring over verified SSH connections. Docker containers and RabbitMQ metadata share a dashboard, historical metrics, alert rules, and an audit trail. No monitoring software is installed on remote servers.

**RabbitMQ is metadata-only.** The provider uses HTTP GET requests to the Management API. It has no AMQP dependency, payload inspection, consumers, publishers, observation queues, or broker mutation operations.

## Start locally

Requirements: Docker Engine with Compose v2, and Python 3 for initial secret generation.

```bash
python3 scripts/setup.py
docker compose up --build -d
```

Open **http://localhost:8080**. Sign in as `admin` with the generated password in `secrets/admin_password`. The setup script preserves existing configuration and secrets. It never prints passwords. The application binds to localhost by default.

The first startup applies Alembic migrations and creates the administrator and default alert rules. Subsequent startups preserve users and configuration. Database storage lives in the `postgres_data` Compose volume.

```bash
docker compose ps
docker compose logs --tail=100 worker
docker compose stop
```

## Connect a server

Choose **Connect server** and provide a name, host/IP, SSH port, username, **private key**, and its optional passphrase. The corresponding public key must already be authorized on the remote server. Browser access to your terminal's SSH agent is not assumed.

Fetch the host fingerprint and verify it against a trusted source before confirming it. The application pins that fingerprint; a changed key blocks monitoring until an administrator replaces the connection configuration. Authentication failures also wait for a configuration change instead of repeatedly trying invalid credentials.

The SSH account needs:

- Access to the configured Docker Unix socket, normally `/var/run/docker.sock`; rootless sockets can be configured explicitly.
- SSH Unix socket forwarding for Docker, and TCP forwarding for RabbitMQ.
- Reachability from the SSH server to the configured RabbitMQ Management endpoint.

Tunnel Watch does not expose the remote Docker API on a network port. The synchronous Docker SDK connects to a private local Unix socket forwarded by AsyncSSH. Socket access may confer broad control of the remote host; use a dedicated account and restrict its SSH access appropriately. Application roles restrict actions through this application, not the underlying Docker credential.

Connection cards distinguish connected, degraded, pending, paused, unreachable, authentication failure, and host-key mismatch. Stale measurements are marked separately. Unreachable SSH does not prove that a machine is powered off.

Use **Connection** to replace credentials or accept a verified replacement host key. **Pause** closes monitoring sessions. **Mute 1h** places a server in alert maintenance without stopping collection.

## Docker

- Container inventory, health, restart counts, CPU, memory, network and block I/O counters.
- Container details include selectable network receive/send and disk read/write throughput history in bytes/second, plus restarts observed in the last five minutes. These five metrics are also available in alert rules. Throughput divides counter changes by actual Docker sample time and needs two valid samples. Missing counters, interface/device changes, counter resets, container restarts, and collection gaps longer than three polling intervals leave affected rates unavailable instead of reporting zero. Disk throughput measures block-device I/O, not capacity or application reads/writes served from memory.
- The five-minute restart metric counts increases in Docker's `RestartCount`, attributed to the poll that first observes them, so event timing is approximate and manual stop/start operations may not be reflected. It needs a complete five-minute observation window; worker restarts, reconnects, missing/reset counters, and gaps longer than three polling intervals restart that window. History is kept per container within the monitoring session and discarded when a container disappears. Rule duration controls how long a threshold must remain breached; it does not change the five-minute window. Historical views above 24 hours use hourly means, including for the rolling restart count.
- **Compose projects** groups containers by server and the Compose project label, with service/container counts, status, CPU and memory totals, and expandable container lists. **All containers** keeps the flat inventory available; containers without Compose labels appear under **Standalone containers**. Project search matches project, service, container, image, and server names.
- Project info and container info show Compose metadata, including source-file paths and working directories. Container info also identifies the service, replica, and configuration hash. Membership uses [Docker Compose identity labels](https://docs.docker.com/reference/compose-file/container-spec/), so custom container names and replicas are supported.
- **Load Compose files** reads the referenced source files on demand through the monitored server's pinned SSH connection using SFTP. The SSH account needs SFTP enabled and read access to those paths. Files may be unavailable when Compose ran on another machine or a deployment tool removed them. These are current source files, not a reconstruction of the deployed configuration: overrides are displayed separately, variables are not expanded, and `.env` or referenced secrets are not loaded automatically. Source files can contain secrets, so viewing them requires administrator or sensitive-data access and is audited without storing file contents. Reads are bounded to 16 files, 256 KiB per file, 1 MiB per request, and 30 seconds; unsupported, missing, or unreadable files show an explanation. Existing inventory gains Compose metadata on its next successful collection after updating the worker.
- Lifecycle events, continuous log streams, searchable retained logs, saved text filters, and recurring-error grouping.
- Logs display the container name, server, and short Docker ID. Filter container names with **Name starts with** or **Exact name**; both matches are case-insensitive and combine with text, severity, server, and time filters. Recent activity also identifies the container. Older records use retained Docker inventory when available; an unknown name still leaves the Docker ID visible.
- Audited start, stop and restart requests with explicit confirmation and execution-time permission checks.
- Timestamps and fingerprints allow overlapping log backfills after reconnects, including stopped containers. The worker drains retained Docker logs with backpressure so a large catch-up does not silently overflow its queue. Docker can only return logs still retained by its configured logging driver; deleted containers and rotated-away data cannot be recovered.

Logs are redacted before storage for common credential patterns. Pattern redaction is not a guarantee that arbitrary application output contains no sensitive information; log access has a separate permission. Logs are plain text in the UI, never executable HTML. Records are capped at 16 KiB. Multiline stack traces are retained as individual timestamped lines; recurring-error analysis groups matching error signatures rather than reconstructing complete stack traces.

Default limits: 8 monitored servers and 24 long-lived Docker streams **per worker**, with a shared stream budget for logs and lifecycle events. Containers beyond available stream capacity still receive inventory and metrics; `logs_streaming` reports whether a stream was allocated. The bounded per-server ingestion queue reports drops rather than growing without limit. Configure capacity before enrolling a large fleet.

Docker logging-driver support and source retention determine which history can be recovered. The application cannot reconstruct logs rotated away while disconnected. SDK operations that lose their connection are marked **uncertain** and are not retried automatically.

## RabbitMQ

Enable RabbitMQ in the server form and configure the management host and port **as seen from the SSH server**, normally `127.0.0.1:15672`. The Management plugin must already be enabled. A container's Docker-network DNS name is not necessarily resolvable from the SSH server; use a host-reachable address or a loopback-published port.

Use a dedicated RabbitMQ user with the `monitoring` management tag and access to the intended vhosts. Configure/write/read permission regexes can deny message access (for example `^$`); verify visibility against your broker version and permissions. Monitoring tags may expose broad cluster metadata, so review access scope.

The provider retrieves overview, nodes, vhosts, queues, exchanges, bindings, consumers, and connections. Queue views show names, ready/unacknowledged/total messages, consumers, and rates. Resource details show broker alarms and dead-letter routing metadata when available. **It never requests queue messages or changes broker topology.**

HTTPS management endpoints retain certificate verification and use the broker hostname for TLS SNI through the tunnel. For private certificate authorities, mount their trust chain and configure the Python/OpenSSL trust environment; do not disable verification.

## Alerts and access

Administrators configure thresholds, comparison operators, duration, severity, cooldown, server scope, and enabled state. Operators can acknowledge alerts. Recovery creates a resolution event and notification. Missing samples never count as healthy threshold samples. Maintenance pauses alert evaluation for the selected server.

In **Settings → Rules**, selecting a metric shows its description, unit, data source, and interpretation guidance. The same guidance appears when editing a rule. CPU percentages use one core as 100%, restart counts are cumulative, and error-log counts always use a rolling five-minute window regardless of the rule's sustained duration.

Related alerts are grouped by server. SSH outages provide an evidence-based possible transport cause; this is deterministic correlation, not a learned causal model. An acknowledgement suppresses further firing notifications until recovery. Rule changes restart evaluation windows.

Notification channels support SMTP with TLS, ntfy JSON publishing, and webhooks. Secrets are encrypted. Webhooks optionally include an HMAC-SHA256 signature and a stable `Idempotency-Key`. Delivery is at least once with bounded retries; receivers should deduplicate using that key. A timeout can occur after a receiver accepted a notification. Test sends are explicit UI actions.

| Role | Capabilities |
|---|---|
| Viewer | View authorized servers, service metadata, metrics, and alerts |
| Operator | Viewer access plus Docker lifecycle operations and alert acknowledgement |
| Administrator | Manage servers, credentials, rules, channels, users, and audit history |

Each non-administrator may be limited to explicit server IDs. Access to sensitive logs and Compose source files is separately granted. Permissions are enforced on HTTP requests, WebSockets, and worker operation execution. Changes to a user revoke existing sessions. Sessions use HttpOnly, SameSite cookies, CSRF tokens, and origin validation; local passwords use Argon2id. Audit records are append-only through the application API, but the database administrator can modify them.

## Configuration and retention

Copy defaults from `.env.example`. Restart services after changes.

| Environment variable | Default | Meaning |
|---|---|---|
| `TW_PUBLIC_ORIGIN` | `http://localhost:8080` | Exact browser origin, also checked for WebSockets |
| `TW_BIND_ADDRESS` / `TW_PORT` | `127.0.0.1` / `8080` | Published web listener |
| `TW_SECURE_COOKIES` | `false` | Set `true` when using HTTPS |
| `TW_POLL_SECONDS` | `15` | Inventory and metrics interval after a completed poll |
| `TW_MAX_SERVERS` | `8` | Server ownership limit per worker |
| `TW_MAX_LOG_STREAMS` | `24` | Global Docker stream limit per worker |
| `TW_LOG_RETENTION_DAYS` | `7` | Historical log retention |
| `TW_METRIC_RETENTION_DAYS` | `14` | Raw metric retention |
| `TW_ROLLUP_RETENTION_DAYS` | `90` | Hourly mean metric retention |
| `TW_EVENT_RETENTION_DAYS` | `90` | Events, resolved alerts, completed deliveries |
| `TW_AUDIT_RETENTION_DAYS` | `365` | Audit and completed operation retention |

PostgreSQL stores log and raw metric history in daily range partitions, with a default partition for initial data and late arrivals. Workers create future partitions, drop expired partitions, and remove remaining expired rows. Logs have a trigram search index. Completed hours are rolled up to per-resource means before raw-history expiry. Charts above 24 hours use available rollups plus recent raw data.

The UI shows worker heartbeats and configured retention under **Settings → System**. PostgreSQL backups and filesystem capacity monitoring remain deployment responsibilities. Retention bounds time, not an exact disk quota; high log rates and indexes can consume substantial storage. The planned 25-server/500-container capacity target has not been certified by a production load test.

For more workers:

```bash
docker compose up -d --scale worker=3
```

Each server has one expiring ownership lease. PostgreSQL row locks prevent duplicate claims, and writes are fenced by ownership and expiry. A worker crash leaves in-flight management operations uncertain. Collection resumes after lease expiration, normally within about one minute.

## HTTPS and deployment

For access beyond localhost, put the web service behind a trusted HTTPS reverse proxy. Set `TW_PUBLIC_ORIGIN` to the exact HTTPS URL and `TW_SECURE_COOKIES=true`. Forward WebSocket upgrades to `/api/ws`. Database and backend ports are not published by Compose.

An optional Caddy overlay is included:

```bash
# In .env, set TW_DOMAIN, TW_PUBLIC_ORIGIN=https://your-hostname,
# and TW_SECURE_COOKIES=true before starting this overlay.
docker compose -f compose.yaml -f compose.https.yaml up --build -d
```

Configure DNS and inbound ports 80/443 for automatic public certificates. No deployment to a public hostname occurs during local setup.

## Optional local AI

For Ollama, set `TW_LLM_URL` to a URL reachable **from the API container**, `TW_LLM_MODEL` to an installed model, and `TW_LLM_MODE=ollama`. For LM Studio, set `TW_LLM_MODE=openai` and a server base URL without `/v1`.

Choose a server in Logs, then **Summarize with local AI**. Only a bounded set of already-redacted error records is sent. Logs are treated as untrusted input, the model has no tools, and output is advisory. Monitoring works without AI. Actual model quality and latency depend on the locally configured model and hardware; neither service is installed automatically.

## Backup and restore

Back up both PostgreSQL and `secrets/encryption_key`. A database backup alone cannot decrypt credentials. Protect `.env`, secrets, and backups outside the repository. The bootstrap password file is only used when no users exist.

```bash
mkdir -p backups
docker compose exec -T postgres pg_dump -U tunnelwatch -d tunnelwatch -Fc > backups/tunnel-watch.dump
```

To restore into an empty deployment database, stop `api` and `worker`, preserve the matching encryption key, and use `pg_restore` against that database. For an existing database, use `--clean --if-exists` only after intentionally choosing to replace its contents. Run migrations before restarting workers. Do not run setup with a replacement encryption key over an existing database.

Database credentials can be rotated through the deployment configuration. SSH and broker credentials are replaced through each server's Connection dialog. Vault master-key rotation currently requires an offline re-encryption migration; simply changing the key file will make existing credentials unreadable.

## Development and tests

```bash
uv sync --project backend --python 3.12
cd backend
uv run pytest -q
uv run ruff check --config pyproject.toml . ../scripts
cd ../frontend
npm ci
npm test
npm run build
```

The backend suite uses isolated SQLite databases plus real in-process SSH forwarding. PostgreSQL-specific tests run when `TEST_POSTGRES_URL` points to a disposable, migrated database. They cover partitioning, hourly aggregation, and row locking.

Frontend grouping tests use Node 22.6+ with TypeScript stripping. The Compose browser test uses mocked API responses, including duplicate project names on different servers and unavailable source files; it never connects to monitored servers. Run it against a frontend dev or preview server:

```bash
TW_UI_URL=http://127.0.0.1:5173 backend/.venv/bin/python scripts/compose_browser_smoke.py
```

```bash
cd backend
TW_DATABASE_URL="$TEST_POSTGRES_URL" uv run alembic upgrade head
TEST_POSTGRES_URL="$TEST_POSTGRES_URL" uv run pytest -q
```

The optional browser smoke test targets the running local Compose application:

```bash
backend/.venv/bin/python -m playwright install chromium
backend/.venv/bin/python scripts/browser_smoke.py
```

`scripts/integration_smoke.py` is an explicit local-only harness. It opens an ephemeral SSH server on the Docker bridge, forwards the local Docker socket and an isolated RabbitMQ fixture, verifies queue counts without consumption, restarts only a newly created disposable emitter, checks SSH reconnection, and removes its temporary resources. It must be run only on a development host whose Docker inventory/logs may be inspected. See its module docstring for fixture prerequisites. Screenshots and local results go to ignored `artifacts/`.

The initial validation completed 23 backend tests, a production frontend build, browser checks in both themes and a mobile viewport, a database backup/restore drill, and the live Docker/RabbitMQ integration harness. A synthetic PostgreSQL benchmark with 25 server records and 500 resources stored its first collection in 0.477 seconds, updated it in 0.451 seconds, queried inventory in 0.008 seconds, and evaluated alerts in 0.143 seconds on the development host. Run `scripts/storage_benchmark.py` with an explicit disposable `TW_DATABASE_URL` to reproduce this test. These numbers measure persistence and evaluation only; they do not certify remote-network throughput, continuous log capacity, or production performance.

## Project structure

```text
backend/app/          API, domain models, security, workers, alerting, storage
backend/app/providers/   Docker and read-only RabbitMQ providers
backend/migrations/  Versioned Alembic migrations
backend/tests/       Permissions, SSH, providers, alerts, storage, worker tests
frontend/src/        React, Blueprint UI, ECharts, theme and responsive styles
scripts/             Setup and explicit local validation harnesses
```

Providers are trusted Python modules implementing the shared observation contract and registered at startup. No arbitrary plugin code is uploaded or executed through the UI. PostgreSQL, Redis, Elasticsearch, Neo4j, and Linux-host monitoring are future providers; they are not advertised as currently implemented.

