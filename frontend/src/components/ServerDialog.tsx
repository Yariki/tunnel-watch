import React, { useId, useState } from "react";
import { Button, Callout, Checkbox, Dialog, Switch } from "@blueprintjs/core";
import { post, put } from "../api";
import type { Server } from "../types";
import { Field } from "./common";

export function ServerDialog({
  server,
  existingTags,
  onClose,
  onSave,
}: {
  server?: Server;
  existingTags: string[];
  onClose: () => void;
  onSave: () => void;
}) {
  const [form, setForm] = useState({
    name: server?.name || "",
    host: server?.host || "",
    port: server?.port || 22,
    username: server?.username || "",
    private_key: "",
    passphrase: "",
    fingerprint: server?.fingerprint || "",
    tags: server?.tags.join(", ") || "",
    docker_enabled: server?.docker_enabled ?? true,
    docker_socket: server?.docker_socket || "/var/run/docker.sock",
  });
  const [rabbitEnabled, setRabbitEnabled] = useState(!!server?.rabbit);
  const [rabbit, setRabbit] = useState({
    host: String(server?.rabbit?.host || "127.0.0.1"),
    port: Number(server?.rabbit?.port || 15672),
    username: String(server?.rabbit?.username || ""),
    password: "",
    tls: Boolean(server?.rabbit?.tls),
  });
  const [verified, setVerified] = useState(false),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const change = (key: string, value: unknown) => {
    setForm((prev) => ({ ...prev, [key]: value }));
    if (["host", "port", "fingerprint"].includes(key)) setVerified(false);
  };
  const tagSuggestionsId = useId();
  const tagParts = form.tags.split(",");
  const currentTag = tagParts.pop() || "";
  const selectedTags = new Set(tagParts.map((tag) => tag.trim()));
  // A datalist replaces the entire value, so retain previously entered tags
  // and the whitespace before the tag being completed.
  const tagPrefix = form.tags.slice(
    0,
    form.tags.length - currentTag.trimStart().length,
  );
  const tagSuggestions = [...new Set(existingTags)]
    .filter(
      (tag) =>
        tag &&
        !selectedTags.has(tag) &&
        tag.toLowerCase().startsWith(currentTag.trim().toLowerCase()),
    )
    .sort((a, b) => a.localeCompare(b));
  return (
    <Dialog
      isOpen
      title={server ? "Update connection & credentials" : "Connect a server"}
      onClose={onClose}
      className="server-dialog"
    >
      <form
        className="dialog-content"
        onSubmit={async (e) => {
          e.preventDefault();
          if (!verified) return;
          setBusy(true);
          setError("");
          try {
            const payload = {
              ...form,
              tags: form.tags
                .split(",")
                .map((s) => s.trim())
                .filter(Boolean),
              rabbit: rabbitEnabled ? rabbit : null,
            };
            if (server) await put(`/servers/${server.id}/connection`, payload);
            else await post("/servers", payload);
            onSave();
          } catch (e) {
            setError(String(e));
          } finally {
            setBusy(false);
          }
        }}
      >
        <p className="muted">
          Connect using an SSH private key. No monitoring agent is installed on
          the server.
        </p>
        {error && <Callout intent="danger">{error}</Callout>}
        <div className="form-grid">
          <Field label="Server name">
            <input
              required
              value={form.name}
              onChange={(e) => change("name", e.target.value)}
              placeholder="production-eu-01"
            />
          </Field>
          <Field
            label="Tags"
            hint="Choose an existing tag or enter a new one. Separate tags with commas."
          >
            <input
              value={form.tags}
              onChange={(e) => change("tags", e.target.value)}
              placeholder="production, europe"
              list={tagSuggestionsId}
              autoComplete="off"
            />
            <datalist id={tagSuggestionsId}>
              {tagSuggestions.map((tag) => (
                <option key={tag} value={`${tagPrefix}${tag}`} />
              ))}
            </datalist>
          </Field>
          <Field label="Host / IP address">
            <input
              required
              value={form.host}
              onChange={(e) => change("host", e.target.value)}
              placeholder="10.0.0.10"
            />
          </Field>
          <Field label="SSH port">
            <input
              type="number"
              min="1"
              max="65535"
              required
              value={form.port}
              onChange={(e) => change("port", Number(e.target.value))}
            />
          </Field>
          <Field label="SSH username">
            <input
              required
              value={form.username}
              onChange={(e) => change("username", e.target.value)}
              placeholder="monitor"
            />
          </Field>
          <Field label="Key passphrase">
            <input
              type="password"
              autoComplete="new-password"
              value={form.passphrase}
              onChange={(e) => change("passphrase", e.target.value)}
            />
          </Field>
        </div>
        <Field label="Private key">
          <textarea
            rows={4}
            required
            value={form.private_key}
            onChange={(e) => change("private_key", e.target.value)}
            placeholder="-----BEGIN OPENSSH PRIVATE KEY-----"
          />
        </Field>
        <Field label="Or load a key file">
          <input
            type="file"
            onChange={async (e) => {
              const file = e.target.files?.[0];
              if (file && file.size <= 32768)
                change("private_key", await file.text());
              else setError("Key file must be at most 32 KiB");
            }}
          />
        </Field>
        <div className="fingerprint-box">
          <div className="row-between">
            <strong>Verify the server identity</strong>
            <Button
              small
              text="Fetch fingerprint"
              disabled={!form.host}
              onClick={async () => {
                try {
                  const result = await post("/servers/fingerprint", {
                    host: form.host,
                    port: form.port,
                  });
                  change("fingerprint", result.fingerprint);
                } catch (e) {
                  setError(String(e));
                }
              }}
            />
          </div>
          <Field label="SHA256 host fingerprint">
            <input
              required
              value={form.fingerprint}
              onChange={(e) => change("fingerprint", e.target.value)}
            />
          </Field>
          <Checkbox
            checked={verified}
            onChange={(e) => setVerified(e.currentTarget.checked)}
            label="I verified this fingerprint through a trusted channel"
          />
        </div>
        <Switch
          checked={form.docker_enabled}
          onChange={(e) => change("docker_enabled", e.currentTarget.checked)}
          label="Monitor Docker"
        />
        {form.docker_enabled && (
          <Field label="Remote Docker socket">
            <input
              required
              value={form.docker_socket}
              onChange={(e) => change("docker_socket", e.target.value)}
            />
          </Field>
        )}
        <Switch
          checked={rabbitEnabled}
          onChange={(e) => setRabbitEnabled(e.currentTarget.checked)}
          label="Monitor RabbitMQ metadata"
        />
        {rabbitEnabled && (
          <div className="rabbit-form">
            <Callout icon="lock" intent="primary">
              Read-only metadata. No messages are consumed, inspected, or
              published.
            </Callout>
            <div className="form-grid">
              <Field label="Broker host (from SSH server)">
                <input
                  required
                  value={rabbit.host}
                  onChange={(e) =>
                    setRabbit({ ...rabbit, host: e.target.value })
                  }
                />
              </Field>
              <Field label="Management HTTP port">
                <input
                  type="number"
                  required
                  value={rabbit.port}
                  onChange={(e) =>
                    setRabbit({ ...rabbit, port: Number(e.target.value) })
                  }
                />
              </Field>
              <Field label="RabbitMQ username">
                <input
                  required
                  value={rabbit.username}
                  onChange={(e) =>
                    setRabbit({ ...rabbit, username: e.target.value })
                  }
                />
              </Field>
              <Field label="RabbitMQ password">
                <input
                  type="password"
                  required
                  value={rabbit.password}
                  onChange={(e) =>
                    setRabbit({ ...rabbit, password: e.target.value })
                  }
                />
              </Field>
            </div>
            <Checkbox
              label="Use HTTPS for broker management (trusted certificate required)"
              checked={rabbit.tls}
              onChange={(e) =>
                setRabbit({ ...rabbit, tls: e.currentTarget.checked })
              }
            />
          </div>
        )}
        <div className="dialog-actions">
          <Button text="Cancel" onClick={onClose} />
          <Button
            type="submit"
            intent="primary"
            loading={busy}
            disabled={!verified}
            text={server ? "Save connection" : "Connect server"}
          />
        </div>
      </form>
    </Dialog>
  );
}
