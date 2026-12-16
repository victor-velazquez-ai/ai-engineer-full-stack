"use client";

import { ChangeEvent, useMemo, useRef, useState } from "react";
import { ApiFailure, authorization, listApplications, login as createSession, request } from "@/lib/api";
import type { Application, Credentials, Phase, Profile } from "@/lib/types";
import { LoginForm } from "./login-form";

const FIELD_LABELS: Record<keyof Profile, string> = {
  full_name: "Nombre completo",
  email: "Correo",
  phone: "Teléfono",
  location: "Ubicación",
  current_title: "Puesto actual",
  years_experience: "Experiencia",
  skills: "Habilidades",
};

function displayValue(value: Profile[keyof Profile]): string {
  return Array.isArray(value) ? value.join(" · ") : String(value);
}

function phaseLabel(phase: Phase): string {
  return {
    idle: "En espera",
    uploading: "Subiendo CV",
    extracting: "Extrayendo campos",
    ready: "Lista para revisar",
    streaming: "Resumen en vivo",
    stopped: "Resumen detenido",
    complete: "Resumen completo",
    error: "Necesita atención",
  }[phase];
}

export function RecruiterPanel({ apiUrl }: { apiUrl: string }) {
  const [credentials, setCredentials] = useState<string | null>(null);
  const [applications, setApplications] = useState<Application[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [loading, setLoading] = useState(false);
  const [phase, setPhase] = useState<Phase>("idle");
  const [error, setError] = useState("");
  const [requestId, setRequestId] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [evidenceField, setEvidenceField] = useState<keyof Profile | null>(null);
  const [summary, setSummary] = useState("");
  const [editField, setEditField] = useState<keyof Profile | null>(null);
  const [editValue, setEditValue] = useState("");
  const [savingCorrection, setSavingCorrection] = useState(false);
  const [lastAction, setLastAction] = useState<"load" | "upload" | "stream">("load");
  const abortRef = useRef<AbortController | null>(null);
  const stoppedRef = useRef(false);

  const selected = useMemo(
    () => applications.find((application) => application.id === selectedId) ?? applications[0],
    [applications, selectedId],
  );

  function showFailure(cause: unknown, action: "load" | "upload" | "stream") {
    const failure = cause instanceof ApiFailure ? cause : null;
    setError(failure?.message ?? "La conexión se interrumpió. Puedes volver a intentarlo.");
    setRequestId(failure?.requestId ?? "no disponible");
    setLastAction(action);
    setPhase("error");
  }

  async function load(current: string) {
    setLoading(true);
    setError("");
    try {
      const items = await listApplications(apiUrl, current);
      setApplications(items);
      setSelectedId((existing) => existing || items[0]?.id || "");
      setPhase("ready");
    } catch (cause) {
      showFailure(cause, "load");
      throw cause;
    } finally {
      setLoading(false);
    }
  }

  async function login(nextCredentials: Credentials) {
    try {
      const token = await createSession(apiUrl, nextCredentials);
      await load(token);
      setCredentials(token);
    } catch {
      setCredentials(null);
    }
  }

  async function providerLogin() {
    setLoading(true);
    setError("");
    try {
      const start = await fetch(`${apiUrl}/auth/provider/start`, { method: "POST" }).then((response) => response.json());
      const authorizationResult = await fetch(`${apiUrl}/simulacion/idp/authorize`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...start, username: "sofia" }),
      }).then((response) => response.json());
      const callback = await fetch(`${apiUrl}/auth/callback?code=${encodeURIComponent(authorizationResult.code)}&state=${encodeURIComponent(authorizationResult.state)}`);
      if (!callback.ok) throw new ApiFailure("El proveedor falso rechazó el acceso.", callback.status, callback.headers.get("x-request-id") ?? "sin request ID");
      const token = ((await callback.json()) as { access_token: string }).access_token;
      await load(token);
      setCredentials(token);
    } catch (cause) {
      showFailure(cause, "load");
      setCredentials(null);
    } finally {
      setLoading(false);
    }
  }

  async function upload() {
    if (!credentials || !file || !selected) return;
    setError("");
    setLastAction("upload");
    try {
      setPhase("uploading");
      const form = new FormData();
      form.append("vacante_id", selected.vacancy.id);
      form.append("file", file);
      const uploaded = await request<{ id: string }>(apiUrl, "/cvs", credentials, {
        method: "POST",
        body: form,
      });
      setPhase("extracting");
      await request(apiUrl, `/cvs/${uploaded.id}/extracciones`, credentials, { method: "POST" });
      await load(credentials);
      setFile(null);
    } catch (cause) {
      showFailure(cause, "upload");
    }
  }

  async function streamSummary() {
    if (!credentials || !selected) return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    stoppedRef.current = false;
    setSummary("");
    setError("");
    setLastAction("stream");
    setPhase("streaming");
    try {
      const response = await fetch(`${apiUrl}/cvs/${selected.cv.id}/resumen/stream`, {
        headers: { Authorization: authorization(credentials) },
        signal: controller.signal,
      });
      const streamRequestId = response.headers.get("x-request-id") ?? "sin request ID";
      if (!response.ok || !response.body) {
        const body = (await response.json().catch(() => null)) as null | { message?: string };
        throw new ApiFailure(body?.message ?? "No se pudo iniciar el resumen.", response.status, streamRequestId);
      }
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let completed = false;
      while (true) {
        const { value, done } = await reader.read();
        buffer += decoder.decode(value, { stream: !done }).replaceAll("\r\n", "\n");
        const blocks = buffer.split("\n\n");
        buffer = blocks.pop() ?? "";
        for (const block of blocks) {
          const event = block.split("\n").find((line) => line.startsWith("event:"))?.slice(6).trim();
          const rawData = block.split("\n").find((line) => line.startsWith("data:"))?.slice(5).trim();
          const data = rawData ? (JSON.parse(rawData) as { text?: string; message?: string }) : {};
          if (event === "delta" && data.text) setSummary((current) => current + data.text);
          if (event === "error") throw new ApiFailure(data.message ?? "El stream terminó con un error.", 502, streamRequestId);
          if (event === "done") completed = true;
        }
        if (done) break;
      }
      if (!completed) throw new ApiFailure("El stream se cerró antes de completarse.", 502, streamRequestId);
      setPhase("complete");
    } catch (cause) {
      if (controller.signal.aborted && stoppedRef.current) {
        setPhase("stopped");
      } else {
        showFailure(cause, "stream");
      }
    }
  }

  function stopStream() {
    stoppedRef.current = true;
    abortRef.current?.abort();
  }

  async function retry() {
    if (!credentials) return;
    if (lastAction === "upload") return upload();
    if (lastAction === "stream") return streamSummary();
    try { await load(credentials); } catch { /* el mensaje ya quedó visible */ }
  }

  function beginCorrection(field: keyof Profile) {
    if (!selected) return;
    setEditField(field);
    setEditValue(displayValue(selected.extraction.profile[field]));
  }

  async function saveCorrection() {
    if (!credentials || !selected || !editField) return;
    const value: string | number | string[] = editField === "years_experience"
      ? Number(editValue)
      : editField === "skills"
        ? editValue.split(",").map((item) => item.trim()).filter(Boolean)
        : editValue.trim();
    setSavingCorrection(true);
    setError("");
    try {
      await request<Profile>(
        apiUrl,
        `/panel/extracciones/${selected.extraction.id}/campos/${editField}`,
        credentials,
        {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ value }),
        },
      );
      setEditField(null);
      await load(credentials);
    } catch (cause) {
      showFailure(cause, "load");
    } finally {
      setSavingCorrection(false);
    }
  }

  if (!credentials) {
    return <LoginForm onLogin={login} onProviderLogin={providerLogin} busy={loading} error={error} />;
  }

  return (
    <main className="app-shell">
      <header className="topbar">
        <div className="brand"><span className="brand-mark small">CI</span><div><strong>Criba Intake</strong><small>Panel de postulaciones</small></div></div>
        <div className="topbar-meta"><span className="fiction-label">CASO FICTICIO</span><span className={`status status-${phase}`}>{phaseLabel(phase)}</span></div>
      </header>

      <div className="panel-grid">
        <aside className="sidebar" aria-label="Postulaciones">
          <div className="section-heading"><div><p className="eyebrow">MERIDIAN LOGISTICS</p><h1>Postulaciones</h1></div><span className="count">{applications.length}</span></div>
          {loading ? <div className="skeleton-list" aria-label="Cargando postulaciones"><i /><i /></div> : (
            <ul className="application-list">
              {applications.map((application) => (
                <li key={application.id}>
                  <button className={selected?.id === application.id ? "selected" : ""} onClick={() => { setSelectedId(application.id); setEvidenceField(null); setSummary(""); setPhase("ready"); }}>
                    <span className="avatar">{application.candidate.full_name.split(" ").map((part) => part[0]).join("")}</span>
                    <span><strong>{application.candidate.full_name}</strong><small>{application.vacancy.title}</small></span>
                    <span className="chevron">›</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          <section className="upload-card" aria-labelledby="upload-title">
            <p className="eyebrow">NUEVA POSTULACIÓN</p><h2 id="upload-title">Cargar CV sintético</h2>
            <label className="file-picker"><span>{file?.name ?? "Seleccionar PDF"}</span><input type="file" accept="application/pdf" onChange={(event: ChangeEvent<HTMLInputElement>) => setFile(event.target.files?.[0] ?? null)} /></label>
            <button className="secondary wide" onClick={upload} disabled={!file || phase === "uploading" || phase === "extracting"}>{phase === "uploading" ? "Subiendo…" : phase === "extracting" ? "Extrayendo…" : "Procesar CV"}</button>
          </section>
        </aside>

        <section className="workspace" aria-live="polite">
          {error ? (
            <div className="error-state" role="alert"><span className="error-icon">!</span><div><p className="eyebrow">NO SE COMPLETÓ LA ACCIÓN</p><h2>{error}</h2><p>Request ID: <code>{requestId}</code></p><button className="primary" onClick={retry}>Reintentar</button></div></div>
          ) : selected ? (
            <>
              <header className="candidate-header"><div><p className="eyebrow">{selected.vacancy.title}</p><h2>{selected.candidate.full_name}</h2><p>{selected.cv.filename} · <span>CV sintético</span></p></div><div className="reviewed"><span>✓</span><div><small>Extracción revisada</small><strong>{selected.feedback?.reviewer_username ?? "Pendiente"}</strong></div></div></header>
              <div className="content-grid">
                <section className="profile-card" aria-labelledby="profile-title">
                  <div className="card-heading"><div><p className="eyebrow">PERFIL EXTRAÍDO</p><h3 id="profile-title">Campos con evidencia</h3></div><span className="fake-chip">FAKE · SIN RED</span></div>
                  <dl className="fields">
                    {(Object.keys(FIELD_LABELS) as (keyof Profile)[]).map((field) => (
                      <div className="field" key={field}><dt>{FIELD_LABELS[field]}</dt><dd>{displayValue(selected.extraction.profile[field])}</dd><div className="field-actions"><button onClick={() => setEvidenceField(evidenceField === field ? null : field)} aria-expanded={evidenceField === field}>Ver evidencia</button><button onClick={() => beginCorrection(field)}>Corregir campo</button></div>{evidenceField === field && <div className="evidence"><span>CV SINTÉTICO</span><blockquote>“{selected.extraction.evidence[field]?.fragment ?? "Sin fragmento"}”</blockquote><small>{selected.extraction.evidence[field]?.filename}</small></div>}{editField === field && <div className="correction"><label>Nuevo valor de {FIELD_LABELS[field]}<input value={editValue} onChange={(event) => setEditValue(event.target.value)} /></label><div><button className="secondary" onClick={() => setEditField(null)}>Cancelar</button><button className="primary" onClick={saveCorrection} disabled={savingCorrection}>{savingCorrection ? "Guardando…" : "Guardar corrección"}</button></div></div>}</div>
                    ))}
                  </dl>
                </section>
                <section className="summary-card" aria-labelledby="summary-title">
                  <div className="card-heading"><div><p className="eyebrow">RESUMEN SSE</p><h3 id="summary-title">Lectura en vivo</h3></div><span className={`dot dot-${phase}`} /></div>
                  <div className="summary-copy">{summary ? <p>{summary}<span className={phase === "streaming" ? "cursor" : ""} /></p> : <div className="empty-summary"><span>≋</span><p>Genera un resumen para verlo llegar fragmento por fragmento.</p></div>}</div>
                  <div className="summary-actions">{phase === "streaming" ? <button className="danger" onClick={stopStream}>Detener resumen</button> : <button className="primary" onClick={streamSummary}>{phase === "stopped" || phase === "error" ? "Reintentar resumen" : "Generar resumen"}</button>}<span>{phaseLabel(phase)}</span></div>
                </section>
              </div>
            </>
          ) : <p>No hay postulaciones para esta empresa.</p>}
        </section>
      </div>
    </main>
  );
}
