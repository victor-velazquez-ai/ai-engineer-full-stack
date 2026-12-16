"use client";

import { FormEvent, useState } from "react";
import type { Credentials } from "@/lib/types";

export function LoginForm({ onLogin, onProviderLogin, busy, error }: {
  onLogin: (credentials: Credentials) => Promise<void>;
  onProviderLogin: () => Promise<void>;
  busy: boolean;
  error: string;
}) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    await onLogin({ username, password });
  }

  return (
    <main className="login-shell">
      <section className="login-card" aria-labelledby="login-title">
        <div className="brand-mark" aria-hidden="true">CI</div>
        <p className="eyebrow">CASO FICTICIO · ACCESO DOCENTE</p>
        <h1 id="login-title">Criba Intake</h1>
        <p className="lede">Revisa postulaciones, evidencia y resúmenes sin salir del flujo.</p>
        <form onSubmit={submit}>
          <label>Usuario<input name="username" autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required /></label>
          <label>Contraseña<input name="password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></label>
          {error && <p className="error-banner" role="alert">{error}</p>}
          <button className="primary wide" type="submit" disabled={busy}>{busy ? "Conectando…" : "Entrar al panel"}</button>
        </form>
        <button className="secondary wide" type="button" onClick={onProviderLogin} disabled={busy}>Entrar con proveedor falso</button>
        <p className="fine-print"><strong>SIMULACIÓN:</strong> código + PKCE en un proveedor local.</p>
        <p className="fine-print">Credenciales didácticas. Se conservan sólo en memoria del navegador.</p>
      </section>
    </main>
  );
}
