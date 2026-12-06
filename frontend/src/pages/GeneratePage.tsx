import React, { useEffect, useState } from "react";
import { api, links } from "../api/client";
import { Card, DomainPill, Flip, Overlay, StatusBadge } from "../components/ui";

const VCOL: Record<string, string> = { LABEL_OVERLAP: "#DC2626", EDGE_CLIPPING: "#DC2626", TEXT_TOO_SMALL: "#EA580C", LOW_CONTRAST: "#D97706", TARGET_OCCLUDED: "#9333EA" };

function Funnel({ f }: { f: any }) {
  if (!f) return null;
  const rows = [["Layer 1 · Geometry & clipping", f.entered_l1, f.rejected_l1], ["Layer 2 · Resolution & contrast", f.entered_l2, f.rejected_l2], ["Layer 3 · Z-order occlusion", f.entered_l3, f.rejected_l3]];
  return <div className="col" style={{ gap: 12 }}>
    {rows.map(([l, n, r]: any) => <div key={l}>
      <div className="row small" style={{ justifyContent: "space-between", marginBottom: 5 }}><b>{l}</b>
        <span className="row" style={{ gap: 6 }}><span className="mono mute">{n} in</span><StatusBadge tone={r ? "err" : "neutral"}>{r} rejected</StatusBadge></span></div>
      <div style={{ display: "flex", height: 14, borderRadius: 999, overflow: "hidden", background: "var(--neutral-bg)" }}>
        <div style={{ display: "flex", width: `${(100 * n) / Math.max(1, f.candidates)}%` }}>
          <div style={{ flex: n - r, background: "var(--brand)" }} /><div style={{ flex: r, background: "var(--err)" }} /></div></div>
    </div>)}
    <div className="vp-callout ok" style={{ alignItems: "center" }}><StatusBadge tone="ok" dot>accepted</StatusBadge>
      <span className="mono small"><b>{f.accepted}</b> of {f.candidates} rendered candidates passed all three layers</span></div>
  </div>;
}

export default function GeneratePage({ ds, onCreated, refresh }: any) {
  const [form, setForm] = useState({ name: "my_benchmark", seed: 42, n_per: 5, include_cf: true, include_unans: true });
  const [d, setD] = useState<any>(null);
  const [view, setView] = useState<"accepted" | "rejected">("rejected");
  const [tasks, setTasks] = useState<any[]>([]);
  const [err, setErr] = useState("");
  const set = (k: string, v: any) => setForm({ ...form, [k]: v });
  useEffect(() => { api.dataset(ds).then(setD); }, [ds]);
  useEffect(() => { if (d?.status === "completed") api.tasks(d.id, view).then(setTasks); }, [d?.id, d?.status, view]);
  useEffect(() => {
    if (d?.status !== "running") return;
    const t = setTimeout(() => api.dataset(d.id).then(x => { setD(x); if (x.status !== "running") refresh(); }), 800);
    return () => clearTimeout(t);
  }, [d]);
  const gen = () => { setErr(""); api.createDataset(form).then(x => { setD(x); onCreated(x.id); }).catch(e => setErr(e.message)); };
  const m = d?.manifest || {};
  const statusTone = d?.status === "completed" ? "ok" : d?.status === "failed" ? "err" : "info";

  return <div className="vp-layout-sidebar">
    <Card title="Generator controls">
      <label className="f" style={{ marginTop: 0 }}>Dataset name</label><input type="text" value={form.name} onChange={e => set("name", e.target.value)} />
      <label className="f">Master random seed</label>
      <div className="row" style={{ gap: 8 }}><input type="number" value={form.seed} onChange={e => set("seed", +e.target.value)} /><button className="btn" title="Randomize" onClick={() => set("seed", Math.floor(Math.random() * 1e6))}>🎲</button></div>
      <label className="f">Samples per domain × difficulty</label>
      <div className="row" style={{ gap: 10 }}><input type="range" min={1} max={50} value={form.n_per} onChange={e => set("n_per", +e.target.value)} style={{ flex: 1 }} />
        <StatusBadge tone="info">{form.n_per} → {form.n_per * 9} tasks</StatusBadge></div>
      <div style={{ borderTop: "1px solid var(--line-soft)", marginTop: 14, paddingTop: 4 }}>
        <label className="toggle"><input type="checkbox" checked={form.include_cf} onChange={e => set("include_cf", e.target.checked)} /> Include counterfactual pairs (20%)</label>
        <label className="toggle"><input type="checkbox" checked={form.include_unans} onChange={e => set("include_unans", e.target.checked)} /> Include unanswerable slice (10%)</label>
      </div>
      <button className="btn pri lg" style={{ width: "100%", justifyContent: "center", marginTop: 8 }} onClick={gen} disabled={d?.status === "running"}>Generate & Audit Dataset</button>
      {d?.status === "running" && <div style={{ marginTop: 12 }}><div className="row small" style={{ justifyContent: "space-between", marginBottom: 4 }}><span className="mono">{d.name}</span><span className="mono">{d.progress_pct}%</span></div><div className="bar"><div style={{ width: `${d.progress_pct}%` }} /></div></div>}
      {d?.status === "failed" && <div className="vp-callout err" style={{ marginTop: 10 }}>{d.error}</div>}
      {err && <div className="vp-callout err" style={{ marginTop: 10 }}>{err}</div>}
      <div className="vp-callout" style={{ marginTop: 14 }}><span className="small mute">Same seed + config ⇒ byte-identical scene graphs, questions, ground truth and PNG hashes. Ground truth is computed from the scene spec <b>before</b> any rendering.</span></div>
    </Card>

    <div className="vp-stack">
      {d && <div className="vp-grid-2">
        <Card title="Audit gate funnel" sub={d.name}
          right={<div className="row" style={{ gap: 6 }}><StatusBadge tone={statusTone} dot>{d.status}</StatusBadge>{d.status === "completed" && <a className="btn sm" href={links.exportDataset(d.id)}>Export ZIP</a>}</div>}>
          {d.status === "completed" ? <Funnel f={m.audit_funnel} /> : <div className="empty">generating…</div>}
        </Card>
        <Card title="Dataset composition">
          <div className="vp-table-wrap"><table className="vp-table"><thead><tr><th>Domain</th><th>Difficulty</th><th className="n">Accepted</th><th className="n">Rejected</th><th className="n">CF</th><th className="n">Unans.</th></tr></thead>
            <tbody>{(d.breakdown || []).map((b: any) => <tr key={b.domain + b.difficulty}><td><b>{b.domain}</b></td><td><DomainPill d={b.difficulty} /></td><td className="n">{b.accepted}</td>
              <td className="n" style={{ color: b.rejected ? "var(--err)" : undefined }}>{b.rejected}</td><td className="n">{b.counterfactual}</td><td className="n">{b.unanswerable}</td></tr>)}</tbody></table></div>
          <div className="vp-meta" style={{ marginTop: 10 }}><span>seed {d.seed}</span><span>{m.generation_seconds ?? "–"}s</span>
            <span>rejections: {Object.entries(m.rejection_reasons || {}).map(([k, v]) => `${k}×${v}`).join(", ") || "none"}</span></div>
        </Card>
      </div>}
      <Card title={view === "rejected" ? "Auto-rejected samples" : "Accepted samples"} sub={view === "rejected" ? "red = exact violation" : `${tasks.length} tasks`}
        right={<div className="seg"><button className={view === "rejected" ? "on" : ""} onClick={() => setView("rejected")}>View Auto-Rejected Samples</button><button className={view === "accepted" ? "on" : ""} onClick={() => setView("accepted")}>Accepted</button></div>}>
        {tasks.length === 0 ? <div className="empty">{view === "rejected" ? "No rejected candidates in this dataset." : "No tasks."}</div> :
          <div className="gal">{tasks.slice(0, 60).map(t => <div key={t.id} className="vp-gal-item">
            <Overlay src={t.image_url} boxes={t.violations.flatMap((v: any) => v.bboxes.map((b: number[], i: number) => ({ bbox: b, color: VCOL[v.code] || "#DC2626", label: i === 0 ? v.code : undefined })))} />
            <div className="row" style={{ flexWrap: "wrap", gap: 4 }}><span className="mono small" style={{ fontWeight: 600 }}>{t.task_id}</span><DomainPill d={t.difficulty} />{t.is_counterfactual && <Flip />}{t.is_unanswerable && <StatusBadge tone="pink">unanswerable</StatusBadge>}</div>
            {t.rejection_reason
              ? <div className="row" style={{ flexWrap: "wrap", gap: 4 }}>{t.violations.map((v: any) => <StatusBadge key={v.code} tone="err" title={v.detail}>{v.code}</StatusBadge>)}<span className="small mute" style={{ width: "100%" }}>{t.violations.map((v: any) => v.detail).join(" · ")}</span></div>
              : <div className="small mute">{t.question}</div>}
          </div>)}</div>}
      </Card>
    </div>
  </div>;
}
