import React, { useEffect, useRef, useState } from "react";
import { api, links } from "../api/client";
import { EmptyState, StatusBadge, Tone } from "../components/ui";

const ACTIVE = ["queued", "running"];
const RESUMABLE = ["paused", "paused_quota", "incomplete", "failed"];
const TONE: Record<string, Tone> = { completed: "pass", running: "info", queued: "info", paused: "warn", paused_quota: "warn", incomplete: "warn", failed: "fail" };
const STATUS_LABEL: Record<string, string> = { paused_quota: "paused · daily quota" };
const PROVIDER_LABEL: Record<string, string> = { gemini: "Google Gemini (AI Studio)", openrouter: "OpenRouter", nvidia: "NVIDIA API catalog", groq: "Groq", custom: "Custom OpenAI-compatible" };

const f1 = (v: any) => (v === null || v === undefined ? "—" : `${Number(v).toFixed(1)}%`);
export const fmtEta = (s: number | null | undefined) => {
  if (s === null || s === undefined) return "—";
  if (s < 60) return `${s}s`;
  const m = Math.round(s / 60);
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)}h ${m % 60}m`;
};

/** One readable line for the run's stop reason; the full provider message stays available below it. */
function shortError(r: any): string {
  const e: string = r.error || "";
  if (r.status === "paused_quota") {
    const reset = e.match(/reset (\d{12,})/);
    const when = reset ? new Date(Number(reset[1])).toLocaleString() : null;
    return `Daily provider quota reached — press Resume after it resets${when ? ` (${when})` : ""}. Finished tasks are kept.`;
  }
  return e.length > 160 ? e.slice(0, 160) + "…" : e;
}

function Progress({ r }: { r: any }) {
  const done = r.n_done ?? 0, total = r.n_total ?? 0;
  const pct = total ? Math.round((100 * done) / total) : 0;
  return <div style={{ minWidth: 160 }}>
    <div style={{ height: 6, borderRadius: 3, background: "var(--line)", overflow: "hidden" }}>
      <div style={{ width: `${pct}%`, height: "100%", background: r.status === "completed" ? "var(--ok)" : "var(--brand)", transition: "width .4s" }} />
    </div>
    <div className="small mute" style={{ fontFamily: "var(--mono)", marginTop: 3 }}>{done}/{total} tasks · {pct}%</div>
  </div>;
}

/** Launch real-model evaluations, watch them live, resume paused ones, compare finished/partial runs. */
export default function RunsPanel({ ds, onChange }: { ds: string; onChange?: () => void }) {
  const [models, setModels] = useState<any[]>([]);
  const [runs, setRuns] = useState<any[]>([]);
  const [model, setModel] = useState("");
  const [diag, setDiag] = useState(true);
  const [limit, setLimit] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const wasActive = useRef(false);

  const loadModels = (refresh = false) => api.models(refresh).then((m: any[]) => {
    setModels(m);
    setModel(cur => cur && m.some(x => x.id === cur && x.available) ? cur : (m.find(x => x.available)?.id || ""));
  }).catch(e => setErr(String(e.message || e)));
  const loadRuns = () => api.evals(ds).then((r: any[]) => {
    setRuns(r);
    const active = r.some(x => ACTIVE.includes(x.status));
    if (wasActive.current && !active) onChange?.();   // a run just stopped -> refresh the overview numbers
    wasActive.current = active;
  });

  useEffect(() => { loadModels(); }, []);
  useEffect(() => { if (ds) loadRuns(); }, [ds]);
  const anyActive = runs.some(r => ACTIVE.includes(r.status));
  useEffect(() => {
    if (!anyActive) return;
    const t = setInterval(loadRuns, 2000);
    return () => clearInterval(t);
  }, [anyActive, ds]);

  const start = async () => {
    setErr(""); setBusy(true);
    try { await api.createEval({ dataset_id: ds, model, enable_diagnostics: diag, limit: limit || undefined }); await loadRuns(); }
    catch (e: any) { setErr(e.message || String(e)); }
    finally { setBusy(false); }
  };
  const resume = async (id: string) => {
    setErr("");
    try { await api.resumeEval(id); await loadRuns(); } catch (e: any) { setErr(e.message || String(e)); }
  };

  const groups = Object.entries(models.reduce((g: Record<string, any[]>, m) => ((g[m.provider] ||= []).push(m), g), {} as Record<string, any[]>));
  const anyAvailable = models.some(m => m.available);
  const ranked = [...runs].sort((a, b) => (ACTIVE.includes(b.status) ? 1 : 0) - (ACTIVE.includes(a.status) ? 1 : 0)
    || ((b.summary?.overall_acc ?? -1) - (a.summary?.overall_acc ?? -1)));

  return <>
    <div className="vp-card">
      <div className="vp-card-header">
        <h2 className="vp-card-title">Evaluate a model</h2>
        <button type="button" className="vp-btn" onClick={() => loadModels(true)} title="Re-query OpenRouter for free vision models">Refresh model list</button>
      </div>
      <p className="vp-kpi-meta" style={{ margin: "0 0 12px" }}>
        Every call goes to the real provider API. Responses are cached in SQLite, so re-running the same model on the same tasks costs nothing.
        Free tiers have daily quotas: a run that hits one pauses with status <b>paused · daily quota</b> and can be resumed later without repeating finished tasks.
      </p>
      <div className="vp-toolbar" style={{ alignItems: "flex-end", flexWrap: "wrap", gap: 12 }}>
        <div style={{ flex: "2 1 320px" }}>
          <label className="f" style={{ marginTop: 0 }}>Model</label>
          <select value={model} onChange={e => setModel(e.target.value)} disabled={!models.length}>
            {!models.length && <option value="">no models — add a provider key to .env</option>}
            {groups.map(([prov, ms]: [string, any[]]) => <optgroup key={prov} label={PROVIDER_LABEL[prov] || prov}>
              {ms.map(m => <option key={m.id} value={m.id} disabled={!m.available}>{m.label}{m.label !== m.id ? ` — ${m.id}` : ""}{m.available ? "" : " (key missing)"}</option>)}
            </optgroup>)}
          </select>
        </div>
        <div style={{ flex: "0 1 140px" }}>
          <label className="f" style={{ marginTop: 0 }} title="Evaluate only the first N tasks of the fixed task order">Task limit</label>
          <input type="number" min={1} placeholder="all" value={limit} onChange={e => setLimit(e.target.value)} />
        </div>
        <label style={{ display: "flex", gap: 6, alignItems: "center", paddingBottom: 8 }} title="Run the 2-stage perception / reasoning probe on every failure (2 extra calls per failure)">
          <input type="checkbox" checked={diag} onChange={e => setDiag(e.target.checked)} /> 2-stage diagnostics
        </label>
        <button type="button" className="vp-btn vp-btn--primary" disabled={!ds || !model || busy || !anyAvailable} onClick={start}>
          {busy ? "Starting…" : "Start evaluation"}
        </button>
      </div>
      {err && <div className="vp-callout err" style={{ marginTop: 12 }}>{err}</div>}
    </div>

    <div className="vp-card">
      <div className="vp-card-header">
        <h2 className="vp-card-title">Leaderboard &amp; runs</h2>
        <StatusBadge label={`${runs.length} RUN${runs.length === 1 ? "" : "S"}`} tone="neutral" />
      </div>
      {runs.length === 0 ? <EmptyState message="No evaluation runs on this dataset yet." /> :
        <div className="vp-table-wrap"><table className="vp-table">
          <thead><tr><th>Model</th><th>Status</th><th>Progress</th><th>Accuracy</th><th>Easy</th><th>Hard</th><th>CF pair acc</th><th>Abstention</th><th>Failures (P / R / C / F)</th><th>Avg latency</th><th></th></tr></thead>
          <tbody>{ranked.map(r => {
            const s = r.summary, fb = s?.failure_breakdown || {}, active = ACTIVE.includes(r.status);
            return <React.Fragment key={r.id}>
              <tr>
                <td><div style={{ fontWeight: 600 }}>{r.model_name}</div><div className="small mute" style={{ fontFamily: "var(--mono)" }}>{r.id}{r.enable_diagnostics ? "" : " · no diagnostics"}</div></td>
                <td><StatusBadge tone={TONE[r.status] || "neutral"} dot={active}>{STATUS_LABEL[r.status] || r.status}</StatusBadge></td>
                <td><Progress r={r} /></td>
                <td className="n"><b>{f1(s?.overall_acc)}</b></td>
                <td className="n">{f1(s?.by_difficulty?.easy)}</td>
                <td className="n">{f1(s?.by_difficulty?.hard)}</td>
                <td className="n">{s ? `${f1(s.counterfactual_pair_acc)} (${s.counterfactual_pairs})` : "—"}</td>
                <td className="n">{f1(s?.abstention_acc)}</td>
                <td className="n">{s ? `${fb.PERCEPTION_ERROR || 0} / ${fb.REASONING_ERROR || 0} / ${fb.COMPOUND_ERROR || 0} / ${fb.FORMAT_ERROR || 0}` : "—"}</td>
                <td className="n">{s?.avg_latency_ms ? `${s.avg_latency_ms} ms` : "—"}</td>
                <td style={{ whiteSpace: "nowrap" }}>
                  {RESUMABLE.includes(r.status) && <button type="button" className="vp-btn vp-btn--primary" onClick={() => resume(r.id)}>Resume</button>}{" "}
                  {(r.n_done ?? 0) > 0 && <><a className="vp-btn" href={links.exportRun(r.id, "csv")}>CSV</a> <a className="vp-btn" href={links.exportRun(r.id, "json")}>JSON</a></>}
                </td>
              </tr>
              {(active || r.error || (r.errors?.length ?? 0) > 0) && <tr><td colSpan={11} style={{ background: "var(--bg)" }}>
                <div className="vp-meta" style={{ flexWrap: "wrap" }}>
                  {active && <span>current task <code>{r.current_task || "—"}</code></span>}
                  {active && <span>ETA {fmtEta(r.eta_s)}</span>}
                  <span>errors this session: {r.n_errors ?? 0}</span>
                  {r.error && <span style={{ color: r.status === "failed" ? "var(--err)" : "var(--flip)" }}>{shortError(r)}</span>}
                </div>
                {r.error && r.error.length > 160 && <details style={{ marginTop: 6 }}>
                  <summary className="small mute" style={{ cursor: "pointer" }}>Full provider message</summary>
                  <pre className="vp-mono-box dark" style={{ whiteSpace: "pre-wrap", wordBreak: "break-all" }}>{r.error}</pre>
                </details>}
                {(r.errors?.length ?? 0) > 0 && <details style={{ marginTop: 6 }}>
                  <summary className="small mute" style={{ cursor: "pointer" }}>Last {Math.min(r.errors.length, 50)} errors</summary>
                  <pre className="vp-mono-box dark" style={{ maxHeight: 220, overflow: "auto" }}>{r.errors.map((e: any) => typeof e === "string" ? e : `${e.task || ""}  ${e.error || JSON.stringify(e)}`).join("\n")}</pre>
                </details>}
              </td></tr>}
            </React.Fragment>;
          })}</tbody>
        </table></div>}
      <p className="small mute" style={{ margin: "10px 0 0" }}>Accuracies cover only the tasks evaluated so far (see Progress). P / R / C / F = perception / reasoning / compound / format failures.</p>
    </div>
  </>;
}
