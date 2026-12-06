import React, { useEffect, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { api, links } from "../api/client";
import { DomainPill, Flip, Overlay, StatusBadge } from "../components/ui";

const VCOL: Record<string, string> = { LABEL_OVERLAP: "#DC2626", EDGE_CLIPPING: "#DC2626", TEXT_TOO_SMALL: "#EA580C", LOW_CONTRAST: "#D97706", TARGET_OCCLUDED: "#9333EA" };

function Funnel({ f, reduceMotion }: { f: any; reduceMotion: boolean }) {
  if (!f) return null;
  const rows = [["Layer 1 · Geometry & clipping", f.entered_l1, f.rejected_l1], ["Layer 2 · Resolution & contrast", f.entered_l2, f.rejected_l2], ["Layer 3 · Z-order occlusion", f.entered_l3, f.rejected_l3]];
  return <>
    <ol className="vp-audit-pipeline">
      {rows.map(([label, entered, rejected]: any, index) => <li className="vp-audit-stage" key={label}>
        <span className={`vp-audit-node${rejected ? " has-rejection" : ""}`}>{index + 1}</span>
        <div className="vp-audit-stage-content">
          <div className="vp-audit-stage-heading">
            <b>{label}</b>
            <span><span className="mono">{entered}</span> checked <span className="vp-audit-separator">·</span> <span className={rejected ? "vp-text-error" : ""}>{rejected} rejected</span></span>
          </div>
          <div className="vp-audit-track" role="img" aria-label={`${entered - rejected} passed, ${rejected} rejected`}>
            <motion.div
              className="vp-audit-range"
              initial={reduceMotion ? false : { width: 0 }}
              animate={{ width: `${(100 * entered) / Math.max(1, f.candidates)}%` }}
              transition={{ duration: reduceMotion ? 0 : 0.8, delay: reduceMotion ? 0 : 0.12 + index * 0.12 }}
            >
              <span style={{ flex: entered - rejected }} />
              <span className="is-rejected" style={{ flex: rejected }} />
            </motion.div>
          </div>
        </div>
      </li>)}
    </ol>
    <div className="vp-audit-result"><StatusBadge tone="ok" dot>All gates passed</StatusBadge>
      <span><b>{f.accepted} of {f.candidates}</b> candidates are ready for review.</span></div>
  </>;
}

export default function GeneratePage({ ds, onCreated, refresh }: any) {
  const reduceMotion = useReducedMotion();
  const [form, setForm] = useState({ name: "my_benchmark", seed: 42, n_per: 5, include_cf: true, include_unans: true });
  const [d, setD] = useState<any>(null);
  const [view, setView] = useState<"accepted" | "rejected">("rejected");
  const [tasks, setTasks] = useState<any[]>([]);
  const [tasksLoading, setTasksLoading] = useState(false);
  const [err, setErr] = useState("");
  const set = (k: string, v: any) => setForm({ ...form, [k]: v });
  useEffect(() => {
    if (!ds) {
      setD(null);
      setTasks([]);
      return;
    }
    let active = true;
    setErr("");
    api.dataset(ds).then(x => { if (active) setD(x); }).catch(e => { if (active) setErr(e.message); });
    return () => { active = false; };
  }, [ds]);
  useEffect(() => {
    if (d?.status !== "completed") {
      setTasks([]);
      setTasksLoading(false);
      return;
    }
    let active = true;
    setTasksLoading(true);
    api.tasks(d.id, view)
      .then(x => { if (active) setTasks(x); })
      .catch(e => { if (active) setErr(e.message); })
      .finally(() => { if (active) setTasksLoading(false); });
    return () => { active = false; };
  }, [d?.id, d?.status, view]);
  useEffect(() => {
    if (d?.status !== "running") return;
    const t = setTimeout(() => api.dataset(d.id).then(x => { setD(x); if (x.status !== "running") refresh(); }), 800);
    return () => clearTimeout(t);
  }, [d]);
  const gen = () => { setErr(""); api.createDataset(form).then(x => { setD(x); onCreated(x.id); }).catch(e => setErr(e.message)); };
  const m = d?.manifest || {};
  const statusTone = d?.status === "completed" ? "ok" : d?.status === "failed" ? "err" : "info";
  const progress = Math.max(0, Math.min(100, Number(d?.progress_pct) || 0));
  const acceptedCount = Number(d?.total_accepted || 0);
  const rejectedCount = Number(d?.total_rejected || 0);
  const candidateCount = Number(m.audit_funnel?.candidates ?? acceptedCount + rejectedCount);
  const passRate = candidateCount ? Math.round((acceptedCount / candidateCount) * 100) : 0;
  const currentStep = d?.status === "completed" ? 2 : d?.status === "running" || d?.status === "failed" ? 1 : 0;
  const steps = [
    { title: "Configure", detail: "Choose your task mix", target: "factory-config" },
    { title: "Audit", detail: "Validate every sample", target: "factory-audit" },
    { title: "Review", detail: "Inspect accepted & rejected", target: "factory-review" },
  ];
  const scrollToStep = (target: string) => {
    document.getElementById(target)?.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
  };

  return <div className="vp-factory">
    <motion.div
      className="vp-factory-heading"
      initial={reduceMotion ? false : { opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.3 }}
    >
      <div>
        <span className="vp-factory-eyebrow">TASK FACTORY</span>
        <h1>Create, audit, review.</h1>
        <p>Build a reproducible visual benchmark and see exactly why samples pass or fail.</p>
      </div>
      {d && <div className="vp-factory-current-dataset">
        <span className={`vp-status-dot ${d.status === "completed" ? "is-done" : d.status === "failed" ? "is-error" : "is-running"}`} />
        <span><b>{d.name}</b><small>{d.status === "completed" ? `${acceptedCount} accepted · ${rejectedCount} rejected` : d.status === "failed" ? "Generation failed" : `Generation ${progress}% complete`}</small></span>
      </div>}
    </motion.div>

      <ol className="vp-workflow" aria-label="Dataset workflow">
        {steps.map((step, index) => {
          const complete = index < currentStep;
          const active = index === currentStep;
          return <li key={step.target} className={`vp-workflow-step${complete ? " is-complete" : ""}${active ? " is-active" : ""}`}>
            <button type="button" onClick={() => scrollToStep(step.target)} aria-current={active ? "step" : undefined}>
              <span className="vp-workflow-number">{complete ? "✓" : `0${index + 1}`}</span>
              <span className="vp-workflow-copy"><b>{step.title}</b><small>{step.detail}</small></span>
            </button>
          </li>;
        })}
      </ol>

      <div className="vp-factory-results-layout">
        <motion.div
          id="factory-config"
          className="vp-factory-config"
          initial={reduceMotion ? false : { opacity: 0, y: 12 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true, amount: 0.15 }}
          transition={{ duration: reduceMotion ? 0 : 0.35 }}
        >
          <section className="vp-config-surface">
            <header className="vp-section-heading">
              <span className="vp-section-index">01</span>
              <div><h2>Configure dataset</h2><p>Choose what to generate</p></div>
            </header>
              <label className="f" htmlFor="factory-name" style={{ marginTop: 0 }}>Dataset name</label>
            <input id="factory-name" type="text" value={form.name} onChange={e => set("name", e.target.value)} />
            <label className="f" htmlFor="factory-seed">Master random seed</label>
            <div className="row" style={{ gap: 8 }}>
              <input id="factory-seed" type="number" value={form.seed} onChange={e => set("seed", +e.target.value)} />
              <button type="button" className="btn vp-random-seed" title="Choose a random seed" aria-label="Choose a random seed" onClick={() => set("seed", Math.floor(Math.random() * 1e6))}>🎲</button>
            </div>
            <label className="f" htmlFor="factory-samples">Samples per domain × difficulty</label>
            <div className="row vp-sample-count-control">
              <input id="factory-samples" type="range" min={1} max={50} value={form.n_per} onChange={e => set("n_per", +e.target.value)} />
              <StatusBadge tone="info">{form.n_per * 9} tasks</StatusBadge>
            </div>
            <div className="vp-config-options">
              <label className="toggle"><input type="checkbox" checked={form.include_cf} onChange={e => set("include_cf", e.target.checked)} /> Include counterfactual pairs <span>20%</span></label>
              <label className="toggle"><input type="checkbox" checked={form.include_unans} onChange={e => set("include_unans", e.target.checked)} /> Include unanswerable slice <span>10%</span></label>
            </div>
            <button type="button" className="btn pri lg vp-generate-button" onClick={gen} disabled={d?.status === "running"} aria-busy={d?.status === "running"}>
              {d?.status === "running" && <span className="vp-spinner" aria-hidden="true" />}
              {d?.status === "running" ? "Generating dataset…" : "Generate & audit dataset"}
              {d?.status !== "running" && <span aria-hidden="true">→</span>}
            </button>
            {d?.status === "running" && <div className="vp-generation-progress" role="group" aria-label="Dataset generation status">
              <div className="row small" style={{ justifyContent: "space-between", marginBottom: 7 }}>
                <span><b>Building your dataset</b><span className="vp-progress-detail"> · {d.name}</span></span>
                <span className="mono" aria-label={`${progress}% complete`}>{progress}%</span>
              </div>
              <div className="vp-progress-track" role="progressbar" aria-label="Dataset generation progress" aria-valuemin={0} aria-valuemax={100} aria-valuenow={progress}>
                <div className="vp-progress-fill" style={{ width: `${progress}%` }} />
              </div>
              <span className="vp-progress-detail">Generating and checking samples. This page updates automatically.</span>
            </div>}
            {d?.status === "failed" && <div className="vp-callout err" style={{ marginTop: 10 }}>{d.error}</div>}
            {err && <div className="vp-callout err" role="alert" style={{ marginTop: 10 }}>{err}</div>}
            <details className="vp-determinism-note">
              <summary>How reproducibility works</summary>
              <p>Using the same seed and configuration produces the same scene graphs, questions, ground truth, and image hashes. Ground truth is computed from the scene specification before rendering.</p>
            </details>
          </section>
        </motion.div>

        <div className="vp-factory-results">
          {d?.status === "completed" && <div className="vp-factory-metrics" aria-label="Dataset audit summary">
            {[
              { label: "Candidates", value: candidateCount, note: "sent to audit", tone: "blue" },
              { label: "Accepted", value: acceptedCount, note: "passed all gates", tone: "green" },
              { label: "Rejected", value: rejectedCount, note: "flagged for violations", tone: "red" },
              { label: "Pass rate", value: `${passRate}%`, note: "accepted / candidates", tone: "violet" },
            ].map(metric => <motion.div
              key={metric.label}
              className={`vp-factory-metric is-${metric.tone}`}
              initial={reduceMotion ? false : { opacity: 0, y: 10 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: reduceMotion ? 0 : 0.3 }}
            >
              <span>{metric.label}</span><b>{metric.value}</b><small>{metric.note}</small>
            </motion.div>)}
          </div>}

          <motion.div
            id="factory-audit"
            className="vp-factory-panel"
            initial={reduceMotion ? false : { opacity: 0, y: 12 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true, amount: 0.1 }}
            transition={{ duration: reduceMotion ? 0 : 0.35, delay: reduceMotion ? 0 : 0.05 }}
          >
            <section className="vp-audit-surface">
              <header className="vp-section-heading">
                <span className="vp-section-index">02</span>
                <div><h2>Audit gates</h2><p>Why samples pass or fail</p></div>
                {d && <div className="vp-section-actions"><StatusBadge tone={statusTone} dot>{d.status}</StatusBadge>{d.status === "completed" && <a className="btn sm" href={links.exportDataset(d.id)}>Export ZIP</a>}</div>}
              </header>
              {!d ? <div className="vp-panel-pending"><b>Audit results will appear here</b><span>Generate a dataset to see candidate counts and the three validation gates.</span></div>
                : d.status === "completed" ? <Funnel f={m.audit_funnel} reduceMotion={!!reduceMotion} />
                  : d.status === "failed" ? <div className="vp-panel-pending is-error"><b>Audit could not be completed</b><span>Review the error message in the configuration panel.</span></div>
                    : <div className="vp-funnel-loading"><span className="vp-spinner" aria-hidden="true" />Waiting for generation to finish. The audit funnel will update automatically.</div>}
            </section>
          </motion.div>

          <details className="vp-composition-disclosure">
            <summary><span><b>Dataset composition</b><small>Accepted and rejected tasks by domain and difficulty</small></span><span className="vp-disclosure-chevron" aria-hidden="true">⌄</span></summary>
            {d?.status === "completed" ? <>
              <div className="vp-table-wrap"><table className="vp-table"><thead><tr><th>Domain</th><th>Difficulty</th><th className="n">Accepted</th><th className="n">Rejected</th><th className="n">CF</th><th className="n">Unans.</th></tr></thead>
                <tbody>{(d.breakdown || []).map((b: any) => <tr key={b.domain + b.difficulty}><td><b>{b.domain}</b></td><td><DomainPill d={b.difficulty} /></td><td className="n">{b.accepted}</td>
                  <td className="n" style={{ color: b.rejected ? "var(--err)" : undefined }}>{b.rejected}</td><td className="n">{b.counterfactual}</td><td className="n">{b.unanswerable}</td></tr>)}</tbody></table></div>
              <details className="vp-determinism-note vp-audit-meta">
                <summary>Dataset metadata</summary>
                <div className="vp-meta"><span>Seed {d.seed}</span><span>{m.generation_seconds ?? "–"}s generation</span>
                  <span>Rejections: {Object.entries(m.rejection_reasons || {}).map(([k, v]) => `${k}×${v}`).join(", ") || "none"}</span></div>
              </details>
            </> : <div className="vp-panel-pending"><b>Composition appears after the audit</b><span>Accepted and rejected counts will be grouped by visual domain and difficulty.</span></div>}
          </details>
        </div>
      </div>

      <motion.section
        id="factory-review"
        className="vp-factory-review"
        initial={reduceMotion ? false : { opacity: 0, y: 18 }}
        whileInView={{ opacity: 1, y: 0 }}
        viewport={{ once: true, amount: 0.06 }}
        transition={{ duration: reduceMotion ? 0 : 0.4 }}
      >
        <header className="vp-review-heading">
          <div className="vp-section-heading">
            <span className="vp-section-index">03</span>
            <div><h2>Review samples</h2><p>{view === "rejected" ? "Inspect exact violations on rejected visuals" : "Browse samples that passed all audit gates"}</p></div>
          </div>
          <div className="seg vp-sample-tabs" role="group" aria-label="Choose samples to display">
            <button type="button" className={view === "rejected" ? "on" : ""} aria-pressed={view === "rejected"} onClick={() => setView("rejected")}>Rejected <span>{rejectedCount}</span></button>
            <button type="button" className={view === "accepted" ? "on" : ""} aria-pressed={view === "accepted"} onClick={() => setView("accepted")}>Accepted <span>{acceptedCount}</span></button>
          </div>
        </header>
        <div className="vp-review-content">
          <AnimatePresence mode="wait" initial={false}>
            <motion.div
              key={view}
              className="vp-gallery-content"
              initial={reduceMotion ? false : { opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              exit={reduceMotion ? undefined : { opacity: 0, y: -6 }}
              transition={{ duration: reduceMotion ? 0 : 0.22 }}
            >
              {tasksLoading ? <div className="vp-gallery-loading" aria-label="Loading samples">
                {[0, 1, 2, 3].map(i => <div key={i} className="vp-gallery-skeleton" />)}
              </div> : tasks.length === 0 ? <div className="vp-gallery-empty">
                <span className="vp-gallery-empty-icon" aria-hidden="true">{d?.status === "completed" ? "✓" : "↗"}</span>
                <b>{d?.status === "completed" ? `No ${view} samples` : "Your sample gallery is waiting"}</b>
                <span>{d?.status === "completed" ? "There are no samples in this group for the selected dataset." : "Create a dataset to see visual samples and their audit results here."}</span>
              </div> :
                <>
                  <div className="vp-gallery-caption"><b>{tasks.length} {view} samples</b><span>Showing up to 60 visuals</span></div>
                  <div className="gal vp-factory-gallery">{tasks.slice(0, 60).map((t, i) => <motion.div
                    key={t.id}
                    className="vp-gal-item"
                    initial={reduceMotion ? false : { opacity: 0, y: 14, scale: 0.985 }}
                    whileInView={{ opacity: 1, y: 0, scale: 1 }}
                    viewport={{ once: true, amount: 0.12 }}
                    transition={{ duration: reduceMotion ? 0 : 0.3, delay: reduceMotion ? 0 : Math.min(i % 4 * 0.06, 0.18) }}
                  >
                    <Overlay src={t.image_url} alt={`Generated visual sample ${t.task_id}`} boxes={t.violations.flatMap((v: any) => v.bboxes.map((b: number[], i: number) => ({ bbox: b, color: VCOL[v.code] || "#DC2626", label: i === 0 ? v.code : undefined })))} />
                    <div className="row vp-sample-card-title" style={{ flexWrap: "wrap", gap: 4 }}><span className="mono small" style={{ fontWeight: 600 }}>{t.task_id}</span><DomainPill d={t.difficulty} />{t.is_counterfactual && <Flip />}{t.is_unanswerable && <StatusBadge tone="pink">unanswerable</StatusBadge>}</div>
                    {t.rejection_reason
                      ? <div className="row" style={{ flexWrap: "wrap", gap: 4 }}>{t.violations.map((v: any) => <StatusBadge key={v.code} tone="err" title={v.detail}>{v.code}</StatusBadge>)}<span className="small mute" style={{ width: "100%" }}>{t.violations.map((v: any) => v.detail).join(" · ")}</span></div>
                      : <div className="small mute">{t.question}</div>}
                  </motion.div>)}</div>
                </>}
            </motion.div>
          </AnimatePresence>
        </div>
      </motion.section>
  </div>;
}
