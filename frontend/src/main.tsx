import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";
import { api } from "./api/client";
import { OverviewPage, OverviewSummary } from "./pages/OverviewPage";
import GeneratePage from "./pages/GeneratePage";
import InspectorPage from "./pages/InspectorPage";
import HumanAuditPage from "./pages/HumanAuditPage";
import RunsPanel from "./pages/RunsPanel";
import { StatusBadge } from "./components/ui";
import { theme } from "./theme";

const TABS: [string, string][] = [
  ["overview", "Overview"],
  ["factory", "Task Factory"],
  ["inspector", "Inspector"],
  ["audit", "Human QA"],
];
const PROVIDERS: { id: string; name: string; env: string; url: string; note: string }[] = [
  { id: "gemini", name: "Google Gemini (AI Studio)", env: "GEMINI_API_KEY", url: "https://aistudio.google.com/apikey", note: "Free tier with per-minute and per-day limits." },
  { id: "openrouter", name: "OpenRouter", env: "OPENROUTER_API_KEY", url: "https://openrouter.ai/keys", note: "Free vision models (\":free\") are discovered automatically at startup." },
  { id: "nvidia", name: "NVIDIA API catalog", env: "NVIDIA_API_KEY", url: "https://build.nvidia.com", note: "Serves the Nemotron vision models; also the same-model fallback when OpenRouter's free quota runs out." },
  { id: "groq", name: "Groq", env: "GROQ_API_KEY", url: "https://console.groq.com/keys", note: "Fast free tier; vision models listed in GROQ_MODELS." },
];

const frac = (v: any) => (v === null || v === undefined ? null : v / 100);

/** /api/overview (percentages, best run first) -> the Overview page's summary (fractions). */
function toSummary(o: any): OverviewSummary {
  const ds = o?.dataset, k = o?.kpis || {}, top = o?.runs?.[0], s = top?.summary;
  const fb = s?.failure_breakdown || {};
  return {
    totalTasks: ds?.total_accepted ?? 0,
    auditPassRate: frac(k.audit_pass_rate),
    overallAccuracy: frac(s?.overall_acc),
    accuracyNote: s ? `Best: ${top.model_name} · ${s.n_tasks}/${s.n_total} tasks evaluated` : "No model evaluated on this dataset yet",
    counterfactualFlipRate: s && s.counterfactual_pairs ? s.counterfactual_flip_failures / s.counterfactual_pairs : null,
    perceptionErrors: fb.PERCEPTION_ERROR || 0,
    reasoningErrors: (fb.REASONING_ERROR || 0) + (fb.FORMAT_ERROR || 0),
    byDomain: s ? (["chart", "document", "spatial", "unanswerable"] as const).map(d => ({ domain: d, accuracy: frac(s.by_domain[d]), sampleCount: s.n_by_domain?.[d] ?? 0 })) : [],
    recentRuns: [],
  };
}

function FirstRun({ onContinue }: { onContinue: () => void }) {
  const [res, setRes] = useState<Record<string, any>>({});
  const test = (p: string) => { setRes(r => ({ ...r, [p]: { pending: true } })); api.testProvider(p).then(x => setRes(r => ({ ...r, [p]: x }))).catch(e => setRes(r => ({ ...r, [p]: { ok: false, error: e.message } }))); };
  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div className={theme.card}>
        <h2 className={theme.h2}>Connect a vision-language model</h2>
        <p className={`${theme.muted} mt-1`}>
          No provider key is configured. Add at least one key below to <code className={theme.mono}>.env</code> and restart
          (<code className={theme.mono}>docker compose up --build</code> or <code className={theme.mono}>make run</code>). VisProbe only reports results from real model responses.
        </p>
        <pre className="mt-4 overflow-x-auto rounded-lg bg-slate-900 p-4 font-mono text-xs text-slate-100">
          {"# .env\nGEMINI_API_KEY=...\nOPENROUTER_API_KEY=...\nNVIDIA_API_KEY=...\nGROQ_API_KEY=..."}
        </pre>
      </div>
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {PROVIDERS.map(p => {
          const r = res[p.id];
          return (
            <div className={`${theme.card} flex flex-col justify-between gap-4`} key={p.id}>
              <div>
                <div className="flex items-center justify-between gap-2">
                  <h3 className={theme.h3}>{p.name}</h3>
                  <StatusBadge tone="neutral">{p.env}</StatusBadge>
                </div>
                <p className={`${theme.muted} mt-2`}>{p.note}</p>
              </div>
              <div className="space-y-3">
                <div className="flex flex-wrap gap-2">
                  <a className={theme.btnSecondary} href={p.url} target="_blank" rel="noreferrer">Get a key ↗</a>
                  <button type="button" className={theme.btnSecondary} onClick={() => test(p.id)}>Test connection</button>
                </div>
                {r && (
                  <div className={`rounded-lg border px-3 py-2 text-xs font-medium ${r.pending ? "border-slate-200 bg-slate-50 text-slate-600" : r.ok ? "border-emerald-200 bg-emerald-50 text-emerald-700" : "border-rose-200 bg-rose-50 text-rose-700"}`}>
                    {r.pending ? "Testing…" : r.ok ? `Connected · ${r.model} replied "${r.reply}"` : r.error}
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>
      <div className={`${theme.card} flex flex-col items-start justify-between gap-4 sm:flex-row sm:items-center`}>
        <p className={theme.muted}>You can still generate datasets, run the audit gate, and do human validation without a key.</p>
        <button type="button" className={theme.btnPrimary} onClick={onContinue}>Continue without a model</button>
      </div>
    </div>
  );
}

function App() {
  const [tab, setTab] = useState((location.hash.slice(1) || "overview").split("?")[0]);
  const [datasets, setDatasets] = useState<any[]>([]);
  const [ds, setDs] = useState<string>("");
  const [health, setHealth] = useState<any>(null);
  const [skipSetup, setSkipSetup] = useState(false);
  const [ov, setOv] = useState<any>(null);
  const refresh = () => Promise.all([api.datasets(), api.overview()]).then(([d, o]) => {
    setDatasets(d);
    if (!ds && d.length) setDs(o?.dataset?.id && d.some((x: any) => x.id === o.dataset.id) ? o.dataset.id : d[0].id);
  });
  const loadOverview = () => ds ? api.overview(ds).then(setOv).catch(() => setOv(null)) : undefined;
  useEffect(() => { refresh(); api.health().then(setHealth).catch(() => {}); }, []);
  useEffect(() => { loadOverview(); }, [ds]);
  useEffect(() => { if (location.hash.slice(1) !== tab) location.hash = tab; }, [tab]);
  useEffect(() => { const h = () => setTab((location.hash.slice(1) || "overview").split("?")[0]); addEventListener("hashchange", h); return () => removeEventListener("hashchange", h); }, []);
  const needsSetup = health && !health.any_provider && health.vlm_mode !== "replay" && !skipSetup && tab === "overview";
  const prov = health ? Object.entries(health.providers || {}).filter(([, v]) => v).map(([k]) => k) : [];
  return (
    <div className={theme.appBg}>
      <header className="sticky top-0 z-40 w-full border-b border-white/40 bg-white/30 backdrop-blur-2xl backdrop-saturate-150 shadow-xs">
        <div className="mx-auto flex max-w-7xl flex-col gap-3 px-4 py-3.5 sm:px-6 lg:flex-row lg:items-center lg:justify-between lg:px-8">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-sm font-bold text-white">V</div>
              <div>
                <div className="text-base font-bold tracking-tight text-slate-900">
                  Vis<span className="text-indigo-600">Probe</span>
                </div>
              </div>
              <span className="hidden rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-600 sm:inline-block">
                Visual Task Factory
              </span>
            </div>
            {health && (
              <span
                className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-600 lg:hidden"
                title="VLM mode and configured providers"
              >
                {health.vlm_mode.toUpperCase()} · {prov.length ? prov.join(" + ") : "no key"}
              </span>
            )}
          </div>

          <nav className="flex items-center gap-1 overflow-x-auto pb-1 lg:pb-0">
            {TABS.map(([k, l]) => (
              <button
                key={k}
                onClick={() => setTab(k)}
                className={`whitespace-nowrap rounded-lg px-3 py-1.5 text-sm font-medium transition-colors cursor-pointer ${
                  tab === k
                    ? "bg-indigo-50 text-indigo-700"
                    : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                }`}
              >
                {l}
              </button>
            ))}
          </nav>

          <div className="flex items-center gap-3">
            {health && (
              <span
                className="hidden rounded-full bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-600 lg:inline-block"
                title="VLM mode and configured providers"
              >
                {health.vlm_mode.toUpperCase()} · {prov.length ? prov.join(" + ") : "no provider key"}
              </span>
            )}
            <select
              value={ds}
              onChange={e => setDs(e.target.value)}
              className="w-full rounded-full border border-slate-300/70 bg-white/60 px-4 py-2 pr-8 text-sm text-slate-800 backdrop-blur-md focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 sm:w-60"
            >
              {datasets.map(d => (
                <option key={d.id} value={d.id}>
                  {d.name} · {d.total_accepted ?? 0} tasks{d.status !== "completed" ? ` (${d.status})` : ""}
                </option>
              ))}
            </select>
          </div>
        </div>
      </header>

      <main className={theme.container}>
        {needsSetup ? (
          <FirstRun onContinue={() => setSkipSetup(true)} />
        ) : !ds && tab !== "factory" ? (
          <div className={`${theme.card} py-12 text-center`}>
            <p className={theme.h2}>No dataset selected</p>
            <p className={`${theme.muted} mt-1`}>Generate a dataset in the Task Factory tab to get started.</p>
            <button type="button" onClick={() => setTab("factory")} className={`${theme.btnPrimary} mt-4`}>
              Go to Task Factory
            </button>
          </div>
        ) : tab === "overview" ? (
          <div className="space-y-6">
            <OverviewPage summary={toSummary(ov)} onNavigate={setTab} onRefresh={loadOverview}>
              <RunsPanel ds={ds} onChange={loadOverview} />
            </OverviewPage>
          </div>
        ) : tab === "factory" ? (
          <GeneratePage ds={ds} onCreated={(id: string) => { refresh(); setDs(id); }} refresh={refresh} />
        ) : tab === "inspector" ? (
          <InspectorPage ds={ds} />
        ) : (
          <HumanAuditPage ds={ds} />
        )}
      </main>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
