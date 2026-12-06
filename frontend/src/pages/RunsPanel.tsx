import React, { useEffect, useRef, useState } from "react";
import { api, links } from "../api/client";
import { EmptyState, StatusBadge, Tone } from "../components/ui";
import { theme } from "../theme";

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
  return (
    <div className="min-w-[150px]">
      <div className="h-2 w-full overflow-hidden rounded-full bg-slate-200">
        <div
          className={`h-full transition-all duration-300 ${r.status === "completed" ? "bg-emerald-500" : "bg-indigo-600"}`}
          style={{ width: `${pct}%` }}
        />
      </div>
      <div className="mt-1 font-mono text-xs text-slate-500">{done}/{total} tasks · {pct}%</div>
    </div>
  );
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
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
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

  return (
    <div className="space-y-6">
      {/* Sleek Quick Launch Bar */}
      <div className={theme.card}>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className={theme.h2}>Evaluate a Model</h2>
            <p className={theme.muted}>Cached in SQLite—re-running the same tasks costs zero quota.</p>
          </div>
          <button type="button" className={theme.btnSecondary} onClick={() => loadModels(true)} title="Re-query OpenRouter for free vision models">
            Refresh models
          </button>
        </div>

        <div className="flex flex-col gap-3 lg:flex-row lg:items-end">
          <div className="flex-1">
            <label className={theme.label}>Model</label>
            <select value={model} onChange={e => setModel(e.target.value)} disabled={!models.length || !anyAvailable} className={theme.input}>
              {(!models.length || !anyAvailable) && <option value="">No API keys configured — add a key to .env to run models</option>}
              {groups.map(([prov, ms]: [string, any[]]) => (
                <optgroup key={prov} label={PROVIDER_LABEL[prov] || prov}>
                  {ms.map(m => (
                    <option key={m.id} value={m.id} disabled={!m.available}>
                      {m.label}{m.label !== m.id ? ` — ${m.id}` : ""}{m.available ? "" : " (key missing)"}
                    </option>
                  ))}
                </optgroup>
              ))}
            </select>
          </div>
          <div className="w-full lg:w-32">
            <label className={theme.label} title="Evaluate only the first N tasks">Task limit</label>
            <input type="number" min={1} placeholder="all" value={limit} onChange={e => setLimit(e.target.value)} className={theme.input} />
          </div>
          <label className="flex items-center gap-2 py-2 text-sm text-slate-700 cursor-pointer select-none" title="Run 2-stage perception/reasoning probe on failures">
            <input type="checkbox" checked={diag} onChange={e => setDiag(e.target.checked)} className="h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500" />
            2-stage probe
          </label>
          <button type="button" className={theme.btnPrimary} disabled={!ds || !model || busy || !anyAvailable} onClick={start}>
            {busy ? "Starting…" : "Start evaluation"}
          </button>
        </div>
        {err && <div className="mt-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-medium text-rose-700">{err}</div>}
      </div>

      {/* Ranked Podium + Expandable Cards */}
      <div className={theme.card}>
        <div className="mb-4 flex items-center justify-between gap-2">
          <h2 className={theme.h2}>Leaderboard &amp; Runs</h2>
          <StatusBadge label={`${runs.length} RUN${runs.length === 1 ? "" : "S"}`} tone="neutral" />
        </div>

        {runs.length === 0 ? (
          <EmptyState message="No evaluation runs on this dataset yet." />
        ) : (
          <div className="space-y-3">
            {ranked.map((r, idx) => {
              const s = r.summary, active = ACTIVE.includes(r.status);
              const isOpen = !!expanded[r.id];
              const isTop = idx === 0 && s?.overall_acc != null;
              return (
                <div
                  key={r.id}
                  className={`rounded-xl border p-4 transition-colors ${
                    isTop ? "border-indigo-200 bg-indigo-50/40" : "border-slate-200 bg-white hover:bg-slate-50/60"
                  }`}
                >
                  <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
                    <div className="flex items-start gap-3 min-w-0">
                      <span className={`inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-xs font-bold ${
                        isTop ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-600"
                      }`}>
                        #{idx + 1}
                      </span>
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-semibold text-slate-900 truncate">{r.model_name}</span>
                          <StatusBadge tone={TONE[r.status] || "neutral"} dot={active}>
                            {STATUS_LABEL[r.status] || r.status}
                          </StatusBadge>
                        </div>
                        <div className="mt-0.5 font-mono text-xs text-slate-500">
                          {r.id}{r.enable_diagnostics ? "" : " · no diagnostics"}
                        </div>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-6">
                      <Progress r={r} />
                      <div className="min-w-[70px]">
                        <div className="text-xs uppercase tracking-wide text-slate-500">Accuracy</div>
                        <div className="text-lg font-bold text-slate-900">{f1(s?.overall_acc)}</div>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-2 shrink-0">
                      {RESUMABLE.includes(r.status) && (
                        <button type="button" className={theme.btnPrimary} onClick={() => resume(r.id)}>Resume</button>
                      )}
                      {(r.n_done ?? 0) > 0 && (
                        <>
                          <a className={theme.btnSecondary} href={links.exportRun(r.id, "csv")}>CSV</a>
                          <a className={theme.btnSecondary} href={links.exportRun(r.id, "json")}>JSON</a>
                        </>
                      )}
                      <button
                        type="button"
                        className={theme.btnSecondary}
                        onClick={() => setExpanded(e => ({ ...e, [r.id]: !isOpen }))}
                      >
                        {isOpen ? "Hide ▴" : "Details ▾"}
                      </button>
                    </div>
                  </div>

                  {isOpen && (
                    <div className="mt-4 grid grid-cols-2 gap-3 border-t border-slate-200/80 pt-3 text-xs sm:grid-cols-5">
                      <div><span className="text-slate-500">Easy</span><div className="font-semibold text-slate-900">{f1(s?.by_difficulty?.easy)}</div></div>
                      <div><span className="text-slate-500">Hard</span><div className="font-semibold text-slate-900">{f1(s?.by_difficulty?.hard)}</div></div>
                      <div><span className="text-slate-500">CF Pair Acc</span><div className="font-semibold text-slate-900">{s ? `${f1(s.counterfactual_pair_acc)} (${s.counterfactual_pairs})` : "—"}</div></div>
                      <div><span className="text-slate-500">Abstention</span><div className="font-semibold text-slate-900">{f1(s?.abstention_acc)}</div></div>
                      <div><span className="text-slate-500">Avg Latency</span><div className="font-semibold text-slate-900">{s?.avg_latency_ms ? `${s.avg_latency_ms} ms` : "—"}</div></div>
                    </div>
                  )}

                  {(active || r.error || (r.errors?.length ?? 0) > 0) && (
                    <div className="mt-3 rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600">
                      <div className="flex flex-wrap items-center gap-3">
                        {active && <span>Current task: <code className={theme.mono}>{r.current_task || "—"}</code></span>}
                        {active && <span>ETA: {fmtEta(r.eta_s)}</span>}
                        <span>Errors this session: {r.n_errors ?? 0}</span>
                        {r.error && <span className={r.status === "failed" ? "text-rose-600 font-medium" : "text-amber-700 font-medium"}>{shortError(r)}</span>}
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
