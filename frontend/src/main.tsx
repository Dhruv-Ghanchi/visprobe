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

const TABS: [string, string][] = [["overview", "Overview & Leaderboard"], ["factory", "Task Factory & Audit Lab"], ["inspector", "Failure & Counterfactual Inspector"], ["audit", "Human Validation QA"]];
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
  return <div className="vp-stack" style={{ maxWidth: 860, margin: "24px auto" }}>
    <div className="vp-card">
      <h2 style={{ margin: "0 0 6px" }}>Connect a vision-language model</h2>
      <p style={{ margin: 0 }}>No provider key is configured. Add at least one of the keys below to <code>.env</code> and restart
        (<code>docker compose up --build</code>, or <code>make run</code> locally). VisProbe only reports results from real model responses.</p>
      <pre className="vp-mono-box dark" style={{ marginTop: 12 }}>{"# .env\nGEMINI_API_KEY=...\nOPENROUTER_API_KEY=...\nNVIDIA_API_KEY=...\nGROQ_API_KEY=..."}</pre>
    </div>
    <div className="vp-grid-2">
      {PROVIDERS.map(p => { const r = res[p.id]; return <div className="vp-card" key={p.id}>
        <div className="vp-card-header"><h3 className="vp-card-title">{p.name}</h3><StatusBadge tone="neutral">{p.env}</StatusBadge></div>
        <p className="small mute" style={{ marginTop: 0 }}>{p.note}</p>
        <div style={{ display: "flex", gap: 8 }}>
          <a className="vp-btn" href={p.url} target="_blank" rel="noreferrer">Get a key ↗</a>
          <button type="button" className="vp-btn" onClick={() => test(p.id)}>Test connection</button>
        </div>
        {r && <div className={"vp-callout " + (r.pending ? "" : r.ok ? "ok" : "err")} style={{ marginTop: 10 }}>
          {r.pending ? "Testing…" : r.ok ? `Connected · ${r.model} replied "${r.reply}"` : r.error}</div>}
      </div>; })}
    </div>
    <div className="vp-card">
      <p style={{ margin: 0 }}>You can still generate and audit datasets and do human validation without a key.</p>
      <button type="button" className="vp-btn vp-btn--primary" style={{ marginTop: 10 }} onClick={onContinue}>Continue without a model</button>
    </div>
  </div>;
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
  return <>
    <header className="hdr">
      <div className="logo">Vis<span>Probe</span></div>
      <span className="tag">Innodata Visual Task Factory</span>
      <nav className="tabs">{TABS.map(([k, l]) => <button key={k} className={"tab" + (tab === k ? " on" : "")} onClick={() => setTab(k)}>{l}</button>)}</nav>
      <div className="sp" />
      {health && <span className="tag prov" title="VLM mode and configured providers">{health.vlm_mode.toUpperCase()} · {prov.length ? prov.join(" + ") : "no provider key"}</span>}
      <select value={ds} onChange={e => setDs(e.target.value)} style={{ width: 210, flexShrink: 0 }}>
        {datasets.map(d => <option key={d.id} value={d.id}>{d.name} · {d.total_accepted ?? 0} tasks{d.status !== "completed" ? ` (${d.status})` : ""}</option>)}
      </select>
    </header>
    <main className="wrap">
      {needsSetup ? <FirstRun onContinue={() => setSkipSetup(true)} /> :
        !ds && tab !== "factory" ? <div className="empty">No dataset yet — generate one in the Task Factory tab.</div> :
        tab === "overview" ? <div className="vp-stack">
          <OverviewPage summary={toSummary(ov)} onNavigate={setTab} onRefresh={loadOverview}>
            <RunsPanel ds={ds} onChange={loadOverview} />
          </OverviewPage>
        </div> :
        tab === "factory" ? <GeneratePage ds={ds} onCreated={(id: string) => { refresh(); setDs(id); }} refresh={refresh} /> :
        tab === "inspector" ? <InspectorPage ds={ds} /> : <HumanAuditPage ds={ds} />}
    </main>
  </>;
}
createRoot(document.getElementById("root")!).render(<App />);
