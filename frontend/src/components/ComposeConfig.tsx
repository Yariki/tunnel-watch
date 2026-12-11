import { useEffect, useRef, useState } from "react";
import { Button, Callout } from "@blueprintjs/core";
import { api } from "../api";
import type { Resource, User } from "../types";
import { composeOf } from "../compose";

type ConfigResult = {
  files: { path: string; content: string | null; error: string | null }[];
  notice: string | null;
};

export function ComposeConfig({
  resources,
  user,
  project = false,
}: {
  resources: Resource[];
  user: User;
  project?: boolean;
}) {
  const [result, setResult] = useState<ConfigResult | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const request = useRef(0);
  const metadata = resources
    .map(composeOf)
    .filter((value) => value !== undefined);
  const identity = JSON.stringify([
    project,
    resources.map((r) => [r.id, composeOf(r)]),
  ]);
  useEffect(() => {
    request.current += 1;
    setResult(null);
    setError("");
    setBusy(false);
    return () => {
      request.current += 1;
    };
  }, [identity]);
  if (!metadata.length) return null;
  const values = (field: "working_dir" | "version") =>
    [...new Set(metadata.map((m) => m[field]).filter(Boolean))].join(", ") ||
    "Not recorded";
  const files = [...new Set(metadata.flatMap((m) => m.config_files))];
  const canRead = user.role === "admin" || user.sensitive;
  return (
    <section className="compose-config">
      <h4>Docker Compose configuration</h4>
      <div className="metadata-grid">
        <div>
          <span>Project</span>
          <code>{metadata[0].project}</code>
        </div>
        {!project && (
          <>
            <div>
              <span>Service</span>
              <code>{metadata[0].service || "Not recorded"}</code>
            </div>
            <div>
              <span>Replica / one-off</span>
              <code>
                {metadata[0].container_number || "—"} /{" "}
                {metadata[0].oneoff ? "Yes" : "No"}
              </code>
            </div>
            <div>
              <span>Configuration hash</span>
              <code>{metadata[0].config_hash || "Not recorded"}</code>
            </div>
          </>
        )}
        <div>
          <span>Working directory</span>
          <code>{values("working_dir")}</code>
        </div>
        <div>
          <span>Compose version</span>
          <code>{values("version")}</code>
        </div>
        <div>
          <span>Configuration files</span>
          <code>{files.join("\n") || "Not recorded"}</code>
        </div>
      </div>
      <p className="muted">
        Source files currently on the server; they may have changed since
        deployment. Files are shown separately, without merging overrides or
        resolving environment variables.
        {!project && metadata[0].service && (
          <>
            {" "}
            This container belongs to service{" "}
            <strong>{metadata[0].service}</strong>.
          </>
        )}
      </p>
      {canRead ? (
        <Button
          icon="document"
          loading={busy}
          disabled={!files.length || resources[0].state === "removed"}
          text={result ? "Reload Compose files" : "Load Compose files"}
          onClick={async () => {
            const current = ++request.current;
            setBusy(true);
            setError("");
            setResult(null);
            try {
              const response = await api<ConfigResult>(
                `/resources/${resources[0].id}/compose-config?project=${project}`,
              );
              if (request.current === current) setResult(response);
            } catch (e) {
              if (request.current === current)
                setError(e instanceof Error ? e.message : String(e));
            } finally {
              if (request.current === current) setBusy(false);
            }
          }}
        />
      ) : (
        <Callout>
          Sensitive data access is required to read Compose files.
        </Callout>
      )}
      {error && <Callout intent="warning">{error}</Callout>}
      {result?.notice && <Callout>{result.notice}</Callout>}
      {result?.files.map((file) => (
        <div className="compose-file" key={file.path}>
          <h5>{file.path}</h5>
          {file.error ? (
            <Callout intent="warning">{file.error}</Callout>
          ) : (
            <pre tabIndex={0} aria-label={`Compose file ${file.path}`}>
              <code>{file.content || "# Empty file"}</code>
            </pre>
          )}
        </div>
      ))}
    </section>
  );
}
