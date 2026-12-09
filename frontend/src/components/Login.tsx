import React, { useState } from "react";
import { Button, Callout, Icon } from "@blueprintjs/core";
import { post, setCsrf } from "../api";
import type { User } from "../types";
import { Field } from "./common";

export function Login({ onLogin }: { onLogin: (user: User) => void }) {
  const [username, setUsername] = useState("admin"),
    [password, setPassword] = useState("");
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  return (
    <main className="login">
      <div className="login-art">
        <div className="radar">
          <span />
          <span />
          <span />
          <Icon icon="data-connection" size={52} />
        </div>
        <span className="eyebrow">YOUR INFRASTRUCTURE. IN SIGHT.</span>
        <h1>
          A clear view,
          <br />
          through every tunnel.
        </h1>
        <p>One workspace for your servers, containers, and message brokers.</p>
        <div className="login-features">
          <span>SSH encrypted</span>
          <span>Agentless</span>
          <span>Self-hosted</span>
        </div>
      </div>
      <form
        className="login-form"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setError("");
          try {
            const result = await post("/auth/login", { username, password });
            setCsrf(result.csrf);
            onLogin(result.user);
          } catch (e) {
            setError(String(e));
          } finally {
            setBusy(false);
          }
        }}
      >
        <div className="brand">
          <div className="brand-icon">
            <Icon icon="data-connection" size={22} />
          </div>
          <strong>
            tunnel<span>watch</span>
          </strong>
        </div>
        <h2>Welcome back</h2>
        <p>Sign in to your infrastructure workspace.</p>
        {error && <Callout intent="danger">{error}</Callout>}
        <Field label="Username">
          <input
            autoComplete="username"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            required
          />
        </Field>
        <Field label="Password">
          <input
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
        </Field>
        <Button
          type="submit"
          intent="primary"
          fill
          large
          loading={busy}
          text="Sign in"
          rightIcon="arrow-right"
        />
        <small>Your administrator manages access to this workspace.</small>
      </form>
    </main>
  );
}
