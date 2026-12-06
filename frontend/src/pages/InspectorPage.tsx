import React, { useEffect, useState } from "react";
import { api } from "../api/client";
import { Card, CAT, CatPill, DomainPill, Flip, Overlay, PassFail, StatusBadge } from "../components/ui";

const VERDICT: Record<string, string> = {
  PERCEPTION_ERROR: "The model mis-read the image (Stage 1 failed) but reasons correctly when given the true values (Stage 2 passed): the bottleneck is visual perception.",
  REASONING_ERROR: "The model extracted the visual evidence correctly (Stage 1 passed) but failed to compute the answer from correct values: the bottleneck is reasoning / composition.",
  COMPOUND_ERROR: "Both probes failed: the model mis-read the image AND cannot compute the answer from correct values.",
  FORMAT_ERROR: "No parseable answer could be extracted (no <answer> tag or recoverable final answer).",
  HALLUCINATION: "The required evidence is absent/redacted by construction, yet the model produced a confident answer instead of abstaining.",
  UNDIAGNOSED: "Diagnostics were disabled for this run.",
};
const CALLOUT: Record<string, string> = { PERCEPTION_ERROR: "perc", REASONING_ERROR: "reas", COMPOUND_ERROR: "err", FORMAT_ERROR: "err", HALLUCINATION: "pink" };

/** Display-only rule text; the pass/fail verdict comes from the audit record's violations (see engine/audit.py). */
const CHECKS: { key: string; name: string; rule: string; code: string; layer: "layer1_geometry" | "layer2_readability" | "layer3_visibility"; metric: (l: any) => string | null }[] = [
  { key: "overlap", name: "Label overlap", rule: "Layer 1 · no two text boxes intersect", code: "LABEL_OVERLAP", layer: "layer1_geometry", metric: l => l.max_label_iou == null ? null : `max IoU ${Number(l.max_label_iou).toFixed(3)}` },
  { key: "clip", name: "Edge clipping", rule: "Layer 1 · every label ≥ 4px inside canvas", code: "EDGE_CLIPPING", layer: "layer1_geometry", metric: l => l.min_edge_margin_px == null ? null : `min margin ${l.min_edge_margin_px}px` },
  { key: "size", name: "Legibility · glyph size", rule: "Layer 2 · text ≥ 7px when scaled to 768px", code: "TEXT_TOO_SMALL", layer: "layer2_readability", metric: l => l.min_scaled_text_px == null ? null : `min ${l.min_scaled_text_px}px` },
  { key: "contrast", name: "Legibility · contrast", rule: "Layer 2 · text contrast ≥ 3:1", code: "LOW_CONTRAST", layer: "layer2_readability", metric: l => l.min_contrast_ratio == null ? null : `min ${l.min_contrast_ratio}:1` },
  { key: "occl", name: "Target visibility", rule: "Layer 3 · answer targets ≥ 65% unoccluded", code: "TARGET_OCCLUDED", layer: "layer3_visibility", metric: l => l.min_target_visible_ratio == null ? null : `${Math.round(100 * l.min_target_visible_ratio)}% visible` },
];

function Img({ t, showGT, tag }: { t: any; showGT: boolean; tag?: React.ReactNode }) {
  const ents = t.spec.ground_truth_evidence.target_entities || [];
  return <Overlay src={t.image_url} tag={tag} boxes={showGT ? ents.filter((e: any) => e.bbox && e.bbox[2] > 0).map((e: any) => ({ bbox: e.bbox, color: "#16A34A", label: e.label })) : []} />;
}

/** (c) Pre-inference audit gate checks for one task. */
function AuditChecks({ t }: { t: any }) {
  const a = t.spec.audit_record || {};
  const codes = new Set((a.violations || []).map((v: any) => v.code));
  return <Card title="Pre-inference audit gate" sub="before any model saw the image"
    right={<div className="row" style={{ gap: 6 }}><PassFail ok={a.passed} pass="ACCEPTED" fail="REJECTED" />{a.attempts_needed > 1 && <StatusBadge tone="warn">{a.attempts_needed} render attempts</StatusBadge>}</div>}>
    {CHECKS.map(c => {
      const layer = a[c.layer];
      const ok = layer ? !codes.has(c.code) : null;
      const m = layer ? c.metric(layer) : null;
      return <div key={c.key} className="vp-check">
        <span className={"ic " + (ok === null ? "na" : ok ? "ok" : "err")}>{ok === null ? "–" : ok ? "✓" : "✗"}</span>
        <div style={{ minWidth: 0 }}><div className="nm">{c.name}</div><div className="ds">{c.rule}</div></div>
        <div className="mt">{m ?? "not run"}</div>
      </div>;
    })}
    <div className="vp-meta" style={{ marginTop: 10 }}>
      {a.layer1_geometry && <span>{a.layer1_geometry.n_text_boxes} text boxes</span>}
      {a.layer3_visibility && <span>{a.layer3_visibility.n_targets} target(s)</span>}
      {a.layer2_readability?.scale != null && <span>scale ×{a.layer2_readability.scale}</span>}
    </div>
  </Card>;
}

/** (b) Deterministic ground truth vs. parsed model answer. */
const prettyJson = (s: string) => { try { return JSON.stringify(JSON.parse(s), null, 2); } catch { return s; } };

function Grading({ t, r }: { t: any; r: any }) {
  const ok = r ? !!r.is_correct : null;
  return <Card title="Ground truth vs. model answer" right={r ? <CatPill cat={r.failure_category} correct={!!r.is_correct} /> : <StatusBadge>no result</StatusBadge>}>
    <div className="vp-label">Question</div>
    <div style={{ fontWeight: 600, marginBottom: 14 }}>{t.question}</div>
    <div className="vp-compare">
      <div><div className="vp-label">Deterministic ground truth</div><div className="vp-mono-box lg">{t.ground_truth}</div></div>
      <span className="vs">vs</span>
      <div><div className="vp-label">Model parsed answer</div><div className={"vp-mono-box lg" + (ok === null ? "" : ok ? " ok" : " err")}>{r?.parsed_answer ?? "–"}</div></div>
    </div>
    <div className="vp-meta" style={{ margin: "10px 0 12px" }}>
      <span>type {t.spec.answer_type}</span>{t.spec.tolerance > 0 && <span>tol ±{t.spec.tolerance}</span>}
      {t.is_unanswerable && <span>evidence redacted</span>}
      <span>{r ? `${r.latency_ms} ms${r.cached ? " (cached)" : ""}` : "–"}</span>
      {r && <span>{r.tokens_used ?? 0} tokens</span>}
    </div>
    {r?.blocked_reason && <div className="vp-callout err" style={{ marginBottom: 10 }}><b>No usable answer:</b><span>{r.blocked_reason}</span></div>}
    {r && <><div className="vp-label">Raw model output</div><pre className="vp-mono-box dark">{r.raw_response || "(empty)"}</pre></>}
    {r?.raw_api_json && <details style={{ marginTop: 10 }}>
      <summary className="vp-label" style={{ cursor: "pointer" }}>Raw provider API response (JSON)</summary>
      <pre className="vp-mono-box dark" style={{ maxHeight: 360, overflow: "auto", fontSize: 11 }}>{prettyJson(r.raw_api_json)}</pre>
    </details>}
  </Card>;
}

/** (d) 2-stage perception-vs-reasoning probe. */
function Probe({ t, r }: { t: any; r: any }) {
  const ev = t.spec.ground_truth_evidence;
  const ran = r && !r.is_correct && r.stage1_correct !== null && r.stage1_correct !== undefined;
  const why = !r ? "no result for this model" : r.is_correct ? "not triggered — answer was correct" : "skipped for this failure type";
  const s1 = ran ? !!r.stage1_correct : null, s2 = ran && r.stage2_correct !== null && r.stage2_correct !== undefined ? !!r.stage2_correct : null;
  const cls = (ok: boolean | null) => "vp-stage " + (ok === null ? "na" : ok ? "ok" : "err");
  return <Card title="2-stage perception vs. reasoning probe">
    <div className="vp-grid-2" style={{ gap: 12 }}>
      <div className={cls(s1)}>
        <div className="vp-stage-hd"><b>Stage 1 · Perception</b><PassFail ok={s1} na="n/a" /></div>
        <div className="small mute">With image: can the model read the evidence?</div>
        <div className="vp-mono-box soft">{ev.perception_prompt || "–"}</div>
        <div className="vp-label" style={{ margin: 0 }}>Model read</div>
        <div className="vp-mono-box">{ran ? r.stage1_perception_response : why}</div>
        <div className="vp-label" style={{ margin: 0 }}>True values</div>
        <div className="vp-mono-box ok">{JSON.stringify(ev.perception_values)}</div>
      </div>
      <div className={cls(s2)}>
        <div className="vp-stage-hd"><b>Stage 2 · Reasoning</b><PassFail ok={s2} na="n/a" /></div>
        <div className="small mute">Text only, given true values: can it compute the answer?</div>
        <div className="vp-mono-box soft">{ev.reasoning_prompt || "–"}</div>
        <div className="vp-label" style={{ margin: 0 }}>Model answer</div>
        <div className="vp-mono-box">{ran ? (r.stage2_reasoning_response || "–") : why}</div>
        <div className="vp-label" style={{ margin: 0 }}>Expected</div>
        <div className="vp-mono-box ok">{t.ground_truth}</div>
      </div>
    </div>
    {r && !r.is_correct && <div className={"vp-callout " + (CALLOUT[r.failure_category] || "")} style={{ marginTop: 12 }}>
      <CatPill cat={r.failure_category} correct={false} /><span>{VERDICT[r.failure_category] || "–"}</span></div>}
    {!!r?.is_correct && <div className="vp-callout ok" style={{ marginTop: 12 }}><StatusBadge tone="ok" dot>Pass</StatusBadge><span>Answered correctly — the diagnostic probe only runs on failures.</span></div>}
  </Card>;
}

export default function InspectorPage({ ds }: { ds: string }) {
  const [runs, setRuns] = useState<any[]>([]);
  const [f, setF] = useState<any>({ run_id: "", domain: "", difficulty: "", outcome: "failed", category: "" });
  const [list, setList] = useState<any[]>([]);
  const [sel, setSel] = useState<string>("");
  const [t, setT] = useState<any>(null);
  const [twin, setTwin] = useState<any>(null);
  const [mode, setMode] = useState("A");
  const [showGT, setShowGT] = useState(true);
  useEffect(() => { api.evals(ds).then(r => { const c = r.filter((x: any) => (x.n_done ?? 0) > 0 || x.status === "completed"); setRuns(c); setF((p: any) => ({ ...p, run_id: c[0]?.id || "" })); }); }, [ds]);
  useEffect(() => { api.inspector({ dataset_id: ds, ...f }).then(l => { setList(l); if (!l.find((x: any) => x.id === sel)) setSel(l[0]?.id || ""); }); }, [ds, f]);
  useEffect(() => {
    if (!sel) { setT(null); return; }
    api.task(sel).then(x => { setT(x); setMode("A"); setTwin(null); if (x.twin_id) api.task(x.twin_id).then(setTwin); });
  }, [sel]);
  const set = (k: string, v: any) => setF({ ...f, [k]: v });
  const res = (task: any) => task?.results?.find((r: any) => r.run_id === f.run_id);
  const [A, B] = t && twin ? (t.counterfactual_role === "A" ? [t, twin] : [twin, t]) : [t, null];
  const shown = mode === "B" && B ? B : mode === "A" && A ? A : t;
  const r = res(shown);
  const diff = mode === "Side-by-Side Diff" && B;
  const sel_ = (k: string, opts: [string, string][]) => <select value={f[k]} onChange={e => set(k, e.target.value)}>{opts.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>;

  return <div className="vp-stack">
    <Card><div className="vp-toolbar">
      {sel_("run_id", runs.length ? runs.map(r => [r.id, `Model: ${r.model_name}${r.status === "completed" ? "" : ` (${r.n_done}/${r.n_total})`}`]) : [["", "no runs"]])}
      {sel_("domain", [["", "All domains"], ["chart", "Charts"], ["document", "Documents"], ["spatial", "Spatial"]])}
      {sel_("difficulty", [["", "All difficulties"], ["easy", "Easy"], ["medium", "Medium"], ["hard", "Hard"]])}
      {sel_("outcome", [["all", "All outcomes"], ["failed", "Failed only"], ["cf_flips", "Counterfactual flips"], ["counterfactual", "All CF twins"], ["unanswerable", "Unanswerable"]])}
      {sel_("category", [["", "Any failure category"], ...Object.keys(CAT).filter(k => k !== "NONE").map(k => [k, CAT[k][0]] as [string, string])])}
      <span className="sp" /><StatusBadge tone="info">{list.length} tasks</StatusBadge>
    </div></Card>

    <div className="vp-inspector-layout">
      <div className="list">{list.length === 0 && <div className="empty">No tasks match.</div>}
        {list.map(x => <div key={x.id} className={"tc" + (x.id === sel ? " on" : "")} onClick={() => setSel(x.id)}>
          <img src={x.image_url} alt="" /><div className="col" style={{ gap: 4 }}>
            <span className="mono small" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{x.task_id}</span>
            <div className="row" style={{ gap: 4, flexWrap: "wrap" }}><DomainPill d={x.domain} /><CatPill cat={x.failure_category} correct={x.is_correct} />{x.cf_flip && <StatusBadge tone="warn">flip</StatusBadge>}</div>
          </div></div>)}
      </div>

      {!t ? <Card><div className="empty">Select a task.</div></Card> : <div className="vp-stack">
        <Card>
          <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap" }}>
            <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
              <b className="mono" style={{ fontSize: 15 }}>{shown.task_id}</b>
              <DomainPill d={shown.domain} /><DomainPill d={shown.difficulty} /><DomainPill d={shown.task_type} />
              {shown.is_counterfactual && <Flip />}{shown.is_unanswerable && <StatusBadge tone="pink">unanswerable</StatusBadge>}
            </div>
            <div className="vp-meta"><span>seed {shown.spec.seed}</span><span>sha {shown.spec.image_sha256.slice(0, 12)}…</span></div>
          </div>
        </Card>

        <div className="vp-inspector-panels">
          {/* (a) rendered image + counterfactual A/B toggle */}
          <Card title="Rendered image" style={diff ? { gridColumn: "1 / -1" } : undefined}
            right={<div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
              {twin && <div className="seg">{[["A", "Image A"], ["B", "Image B"], ["Side-by-Side Diff", "Side-by-side"]].map(([m, l]) => <button key={m} className={mode === m ? "on" : ""} onClick={() => setMode(m)}>{l}</button>)}</div>}
              <label className="toggle small" style={{ margin: 0 }}><input type="checkbox" checked={showGT} onChange={e => setShowGT(e.target.checked)} /> GT boxes</label></div>}>
            {diff ? <>
              <div className="vp-grid-2">{[A, B].map(x => <div key={x.id}>
                <Img t={x} showGT={showGT} tag={`Image ${x.counterfactual_role}`} />
                <div className="vp-image-caption"><span className="mute">GT</span><b className="mono">{x.ground_truth}</b><span className="mute">· model</span><b className="mono">{res(x)?.parsed_answer ?? "–"}</b><CatPill cat={res(x)?.failure_category} correct={res(x) ? !!res(x).is_correct : null} /></div>
              </div>)}</div>
              <div className="vp-callout flip" style={{ marginTop: 12, alignItems: "center", flexWrap: "wrap" }}>
                <b style={{ color: "var(--flip)" }}>Single mutated parameter:</b><span>{B.mutation}</span><span className="sp" />
                {res(A) && res(B) && <StatusBadge tone={res(A).is_correct && res(B).is_correct ? "ok" : "err"} dot>
                  {res(A).is_correct && res(B).is_correct ? "model tracked the visual change" : res(A).is_correct ? "correct on A, did not flip on B (prior/shortcut)" : "failed on A"}</StatusBadge>}
              </div>
            </> : <>
              <Img t={shown} showGT={showGT} tag={twin ? `Image ${shown.counterfactual_role}` : undefined} />
              {twin && shown.mutation && <div className="vp-image-caption"><StatusBadge tone="warn">mutation</StatusBadge><span className="mute">{shown.mutation}</span></div>}
              {twin && !shown.mutation && B?.mutation && <div className="vp-image-caption"><StatusBadge tone="warn">twin B differs by</StatusBadge><span className="mute">{B.mutation}</span></div>}
            </>}
          </Card>
          {/* (b) deterministic ground truth vs. model answer */}
          <Grading t={shown} r={r} />
          {/* (c) pre-inference audit checks */}
          <AuditChecks t={shown} />
          {/* (d) 2-stage perception-vs-reasoning probe */}
          <Probe t={shown} r={r} />
        </div>

        <Card title="All models on this task">
          <div className="vp-table-wrap"><table className="vp-table"><thead><tr><th>Model</th><th>Answer</th><th>Outcome</th><th>Stage 1</th><th>Stage 2</th><th className="n">Latency</th></tr></thead>
            <tbody>{shown.results.map((x: any) => <tr key={x.id}><td><b>{x.model_name}</b></td><td className="mono">{x.parsed_answer ?? "–"}</td><td><CatPill cat={x.failure_category} correct={!!x.is_correct} /></td>
              <td><PassFail ok={x.stage1_correct === null ? null : !!x.stage1_correct} /></td><td><PassFail ok={x.stage2_correct === null ? null : !!x.stage2_correct} /></td><td className="n">{x.latency_ms}ms</td></tr>)}
              {shown.results.length === 0 && <tr><td colSpan={6} className="mute">No model has been run on this task.</td></tr>}</tbody></table></div>
        </Card>
      </div>}
    </div>
  </div>;
}
