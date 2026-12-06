import React, { useEffect, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { api } from "../api/client";
import { Card, CAT, CatPill, DomainPill, Flip, Overlay, PassFail, StatusBadge } from "../components/ui";

const VERDICT: Record<string, string> = {
  PERCEPTION_ERROR: "The model misread the image, but reasoned correctly when given the true values. The bottleneck is visual perception.",
  REASONING_ERROR: "The model extracted the visual evidence correctly, but failed to compute the answer. The bottleneck is reasoning.",
  COMPOUND_ERROR: "Both probes failed: the model misread the image and could not compute the answer from correct values.",
  FORMAT_ERROR: "No parseable answer could be extracted from the model response.",
  HALLUCINATION: "The required evidence is absent or redacted, but the model answered instead of abstaining.",
  UNDIAGNOSED: "Diagnostics were disabled for this run.",
};
const CALLOUT: Record<string, string> = { PERCEPTION_ERROR: "perc", REASONING_ERROR: "reas", COMPOUND_ERROR: "err", FORMAT_ERROR: "err", HALLUCINATION: "pink" };

const CHECKS: { key: string; name: string; rule: string; code: string; layer: "layer1_geometry" | "layer2_readability" | "layer3_visibility"; metric: (l: any) => string | null }[] = [
  { key: "overlap", name: "Label overlap", rule: "Layer 1 · no two text boxes intersect", code: "LABEL_OVERLAP", layer: "layer1_geometry", metric: l => l.max_label_iou == null ? null : `max IoU ${Number(l.max_label_iou).toFixed(3)}` },
  { key: "clip", name: "Edge clipping", rule: "Layer 1 · every label ≥ 4px inside canvas", code: "EDGE_CLIPPING", layer: "layer1_geometry", metric: l => l.min_edge_margin_px == null ? null : `min margin ${l.min_edge_margin_px}px` },
  { key: "size", name: "Legibility · glyph size", rule: "Layer 2 · text ≥ 7px when scaled to 768px", code: "TEXT_TOO_SMALL", layer: "layer2_readability", metric: l => l.min_scaled_text_px == null ? null : `min ${l.min_scaled_text_px}px` },
  { key: "contrast", name: "Legibility · contrast", rule: "Layer 2 · text contrast ≥ 3:1", code: "LOW_CONTRAST", layer: "layer2_readability", metric: l => l.min_contrast_ratio == null ? null : `min ${l.min_contrast_ratio}:1` },
  { key: "occl", name: "Target visibility", rule: "Layer 3 · answer targets ≥ 65% unoccluded", code: "TARGET_OCCLUDED", layer: "layer3_visibility", metric: l => l.min_target_visible_ratio == null ? null : `${Math.round(100 * l.min_target_visible_ratio)}% visible` },
];

function Img({ t, showGT, tag }: { t: any; showGT: boolean; tag?: React.ReactNode }) {
  const reduceMotion = useReducedMotion();
  const entities = t.spec.ground_truth_evidence.target_entities || [];
  const boxes = showGT ? entities.filter((e: any) => e.bbox && e.bbox[2] > 0).map((e: any) => ({ bbox: e.bbox, color: "#16A34A", label: e.label })) : [];
  return <motion.div
    key={`${t.id}-${showGT}`}
    className="vp-inspector-image-transition"
    initial={reduceMotion ? false : { opacity: 0.35, scale: 0.99 }}
    animate={{ opacity: 1, scale: 1 }}
    transition={{ duration: reduceMotion ? 0 : 0.24 }}
  >
    <Overlay src={t.image_url} alt={`Rendered task ${t.task_id}`} tag={tag} boxes={boxes} />
  </motion.div>;
}

function AuditChecks({ t }: { t: any }) {
  const reduceMotion = useReducedMotion();
  const audit = t.spec.audit_record || {};
  const violations = new Set((audit.violations || []).map((v: any) => v.code));
  return <Card className="vp-inspector-surface" title="Image quality checks" sub="Ran before model inference"
    right={<div className="row" style={{ gap: 6 }}><PassFail ok={audit.passed} pass="ACCEPTED" fail="REJECTED" />{audit.attempts_needed > 1 && <StatusBadge tone="warn">{audit.attempts_needed} attempts</StatusBadge>}</div>}>
    <div className="vp-inspector-checks">
      {CHECKS.map((check, index) => {
        const layer = audit[check.layer];
        const passed = layer ? !violations.has(check.code) : null;
        return <motion.div key={check.key} className="vp-check"
          initial={reduceMotion ? false : { opacity: 0, x: -8 }}
          whileInView={{ opacity: 1, x: 0 }}
          viewport={{ once: true }}
          transition={{ duration: reduceMotion ? 0 : 0.22, delay: reduceMotion ? 0 : index * 0.04 }}>
          <span className={"ic " + (passed === null ? "na" : passed ? "ok" : "err")}>{passed === null ? "–" : passed ? "✓" : "✗"}</span>
          <div className="vp-check-copy"><div className="nm">{check.name}</div><div className="ds">{check.rule}</div></div>
          <div className="mt">{layer ? check.metric(layer) ?? "not measured" : "not run"}</div>
        </motion.div>;
      })}
    </div>
    <div className="vp-meta vp-inspector-audit-meta">
      {audit.layer1_geometry && <span>{audit.layer1_geometry.n_text_boxes} text boxes</span>}
      {audit.layer3_visibility && <span>{audit.layer3_visibility.n_targets} target(s)</span>}
      {audit.layer2_readability?.scale != null && <span>scale ×{audit.layer2_readability.scale}</span>}
    </div>
  </Card>;
}

const prettyJson = (value: string) => {
  try { return JSON.stringify(JSON.parse(value), null, 2); } catch { return value; }
};

function Grading({ t, r }: { t: any; r: any }) {
  const correct = r ? !!r.is_correct : null;
  return <Card className="vp-inspector-surface vp-inspector-grading"
    title="Answer check" right={r ? <CatPill cat={r.failure_category} correct={!!r.is_correct} /> : <StatusBadge>no result</StatusBadge>}>
    <div className="vp-inspector-question"><span className="vp-label">Question</span><p>{t.question}</p></div>
    <div className="vp-answer-compare">
      <div><span className="vp-label">Expected answer</span><div className="vp-answer-value is-expected">{t.ground_truth}</div></div>
      <span className="vp-answer-arrow" aria-hidden="true">→</span>
      <div><span className="vp-label">Model answer</span><div className={`vp-answer-value${correct === null ? "" : correct ? " is-correct" : " is-incorrect"}`}>{r?.parsed_answer ?? "No answer"}</div></div>
    </div>
    <div className="vp-meta vp-inspector-answer-meta">
      <span>Type {t.spec.answer_type}</span>{t.spec.tolerance > 0 && <span>Tolerance ±{t.spec.tolerance}</span>}
      {t.is_unanswerable && <span>Evidence redacted</span>}
      <span>{r ? `${r.latency_ms} ms${r.cached ? " (cached)" : ""}` : "No latency"}</span>
      {r && <span>{r.tokens_used ?? 0} tokens</span>}
    </div>
    {r?.blocked_reason && <div className="vp-inspector-blocked"><b>No usable answer</b><span>{r.blocked_reason}</span></div>}
    {r && <details className="vp-inspector-raw">
      <summary>Raw model output{r.raw_api_json ? " and provider response" : ""}</summary>
      <pre className="vp-mono-box dark">{r.raw_response || "(empty)"}</pre>
      {r.raw_api_json && <pre className="vp-mono-box dark">{prettyJson(r.raw_api_json)}</pre>}
    </details>}
  </Card>;
}

function Probe({ t, r }: { t: any; r: any }) {
  const evidence = t.spec.ground_truth_evidence;
  const ran = r && !r.is_correct && r.stage1_correct !== null && r.stage1_correct !== undefined;
  const skipped = !r ? "No result for this model" : r.is_correct ? "Not needed — the answer was correct" : "Skipped for this failure type";
  const stage1 = ran ? !!r.stage1_correct : null;
  const stage2 = ran && r.stage2_correct !== null && r.stage2_correct !== undefined ? !!r.stage2_correct : null;
  const stageClass = (passed: boolean | null) => `vp-stage ${passed === null ? "na" : passed ? "ok" : "err"}`;
  return <Card className="vp-inspector-surface vp-inspector-probe" title="Find the bottleneck" sub="Two-stage diagnostic probe">
    <div className="vp-inspector-stage-grid">
      <section className={stageClass(stage1)}>
        <header className="vp-stage-hd"><b>01 · Perception</b><PassFail ok={stage1} na="n/a" /></header>
        <p className="small mute">Can it read the evidence in the image?</p>
        <div className="vp-probe-result"><span>Model read</span><b>{ran ? r.stage1_perception_response || "No readable response" : skipped}</b></div>
        <div className="vp-probe-result is-truth"><span>True values</span><b>{JSON.stringify(evidence.perception_values)}</b></div>
        <details className="vp-inspector-prompt"><summary>Show diagnostic prompt</summary><div className="vp-mono-box soft">{evidence.perception_prompt || "–"}</div></details>
      </section>
      <section className={stageClass(stage2)}>
        <header className="vp-stage-hd"><b>02 · Reasoning</b><PassFail ok={stage2} na="n/a" /></header>
        <p className="small mute">Given the true values, can it compute the answer?</p>
        <div className="vp-probe-result"><span>Model answer</span><b>{ran ? r.stage2_reasoning_response || "No answer" : skipped}</b></div>
        <div className="vp-probe-result is-truth"><span>Expected</span><b>{t.ground_truth}</b></div>
        <details className="vp-inspector-prompt"><summary>Show diagnostic prompt</summary><div className="vp-mono-box soft">{evidence.reasoning_prompt || "–"}</div></details>
      </section>
    </div>
  </Card>;
}

export default function InspectorPage({ ds }: { ds: string }) {
  const reduceMotion = useReducedMotion();
  const [runs, setRuns] = useState<any[]>([]);
  const [filters, setFilters] = useState<any>({ run_id: "", domain: "", difficulty: "", outcome: "failed", category: "" });
  const [tasks, setTasks] = useState<any[]>([]);
  const [tasksLoading, setTasksLoading] = useState(true);
  const [selectedId, setSelectedId] = useState("");
  const [task, setTask] = useState<any>(null);
  const [twin, setTwin] = useState<any>(null);
  const [taskLoading, setTaskLoading] = useState(false);
  const [error, setError] = useState("");
  const [mode, setMode] = useState("A");
  const [showEvidence, setShowEvidence] = useState(true);

  useEffect(() => {
    let active = true;
    api.evals(ds).then(results => {
      if (!active) return;
      const available = results.filter((run: any) => (run.n_done ?? 0) > 0 || run.status === "completed");
      setRuns(available);
      setFilters((previous: any) => ({ ...previous, run_id: available[0]?.id || "" }));
    }).catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [ds]);

  useEffect(() => {
    let active = true;
    setTasksLoading(true);
    api.inspector({ dataset_id: ds, ...filters }).then(results => {
      if (!active) return;
      setTasks(results);
      if (!results.some((item: any) => item.id === selectedId)) setSelectedId(results[0]?.id || "");
    }).catch(e => { if (active) setError(e.message); })
      .finally(() => { if (active) setTasksLoading(false); });
    return () => { active = false; };
  }, [ds, filters]);

  useEffect(() => {
    if (!selectedId) { setTask(null); setTwin(null); setTaskLoading(false); return; }
    let active = true;
    setTaskLoading(true);
    setError("");
    api.task(selectedId).then(async selected => {
      if (!active) return;
      setTask(selected);
      setMode("A");
      setTwin(null);
      if (selected.twin_id) {
        try {
          const paired = await api.task(selected.twin_id);
          if (active) setTwin(paired);
        } catch (e: any) {
          if (active) setError(e.message);
        }
      }
    }).catch(e => { if (active) setError(e.message); })
      .finally(() => { if (active) setTaskLoading(false); });
    return () => { active = false; };
  }, [selectedId]);

  const updateFilter = (key: string, value: string) => setFilters((previous: any) => ({ ...previous, [key]: value }));
  const resultFor = (item: any) => item?.results?.find((result: any) => result.run_id === filters.run_id);
  const [imageA, imageB] = task && twin ? (task.counterfactual_role === "A" ? [task, twin] : [twin, task]) : [task, null];
  const shown = mode === "B" && imageB ? imageB : mode === "A" && imageA ? imageA : task;
  const result = resultFor(shown);
  const isDiff = mode === "Side-by-Side Diff" && imageB;
  const activeFilters = Number(!!filters.domain) + Number(!!filters.difficulty) + Number(filters.outcome !== "all") + Number(!!filters.category);
  const filter = (key: string, label: string, options: [string, string][]) => (
    <label className="vp-inspector-filter" key={key}><span>{label}</span>
      <select value={filters[key]} onChange={e => updateFilter(key, e.target.value)}>{options.map(([value, name]) => <option key={value} value={value}>{name}</option>)}</select>
    </label>
  );
  const runOptions: [string, string][] = runs.length
    ? runs.map(run => [run.id, `${run.model_name}${run.status === "completed" ? "" : ` (${run.n_done}/${run.n_total})`}`] as [string, string])
    : [["", "No model runs"]];

  return <div className="vp-inspector">
    <header className="vp-inspector-heading">
      <div><span className="vp-inspector-eyebrow">MODEL DIAGNOSTICS</span>
        <h1>Understand why a model answered this way</h1>
        <p>Compare the visual evidence with the answer, then trace the failure.</p>
      </div>
      <span className="vp-inspector-result-count">{tasks.length} matching tasks</span>
    </header>

    <section className="vp-inspector-controls" aria-label="Select model run and filter tasks">
      {filter("run_id", "Model run", runOptions)}
      <details className="vp-inspector-filter-details">
        <summary>Refine tasks <span>{activeFilters ? `${activeFilters} active` : "No filters"}</span></summary>
        <div className="vp-inspector-filter-grid">
          {filter("domain", "Domain", [["", "All domains"], ["chart", "Charts"], ["document", "Documents"], ["spatial", "Spatial"]])}
          {filter("difficulty", "Difficulty", [["", "All difficulties"], ["easy", "Easy"], ["medium", "Medium"], ["hard", "Hard"]])}
          {filter("outcome", "Outcome", [["all", "All outcomes"], ["failed", "Failed only"], ["cf_flips", "Counterfactual flips"], ["counterfactual", "All CF twins"], ["unanswerable", "Unanswerable"]])}
          {filter("category", "Failure category", [["", "Any category"], ...Object.keys(CAT).filter(key => key !== "NONE").map(key => [key, CAT[key][0]] as [string, string])])}
          <button type="button" className="vp-inspector-clear" disabled={!activeFilters} onClick={() => setFilters((previous: any) => ({ ...previous, domain: "", difficulty: "", outcome: "all", category: "" }))}>Clear filters</button>
        </div>
      </details>
      {error && <div className="vp-inspector-error" role="alert">{error}</div>}
    </section>

    <div className="vp-inspector-layout">
      <aside className="vp-inspector-nav" aria-label="Tasks matching filters">
        <header className="vp-inspector-nav-heading"><h2>Tasks</h2><span>{tasks.length}</span></header>
        <div className="vp-inspector-task-list">
          {tasksLoading ? <div className="vp-inspector-list-loading">{[0, 1, 2, 3].map(i => <div key={i} />)}</div>
            : tasks.length === 0 ? <div className="vp-inspector-empty">No tasks match these filters.</div>
              : <AnimatePresence initial={false}>{tasks.map((item, index) => <motion.button
                type="button" layout key={item.id}
                className={`vp-inspector-task${item.id === selectedId ? " is-selected" : ""}`}
                aria-pressed={item.id === selectedId}
                initial={reduceMotion ? false : { opacity: 0, x: -8 }}
                animate={{ opacity: 1, x: 0 }}
                exit={reduceMotion ? undefined : { opacity: 0, x: -6 }}
                whileHover={reduceMotion ? undefined : { x: 2 }}
                transition={{ duration: reduceMotion ? 0 : 0.18, delay: reduceMotion ? 0 : Math.min(index * 0.025, 0.15) }}
                onClick={() => setSelectedId(item.id)}
              >
                <img src={item.image_url} alt="" loading="lazy" />
                <span className="vp-inspector-task-copy"><b className="mono">{item.task_id}</b>
                  <span><DomainPill d={item.domain} /><CatPill cat={item.failure_category} correct={item.is_correct} />{item.cf_flip && <Flip />}</span>
                </span>
              </motion.button>)}</AnimatePresence>}
        </div>
      </aside>

      <main className="vp-inspector-report">
        {taskLoading ? <div className="vp-inspector-report-loading"><div /><div /><div /></div>
          : error && !shown ? <div className="vp-inspector-empty" role="alert">{error}</div>
            : !shown ? <div className="vp-inspector-empty">Choose a task to inspect its evidence and model response.</div>
              : <AnimatePresence mode="wait" initial={false}>
                <motion.article key={`${selectedId}-${mode}`} className="vp-inspector-case"
                  initial={reduceMotion ? false : { opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={reduceMotion ? undefined : { opacity: 0, y: -5 }}
                  transition={{ duration: reduceMotion ? 0 : 0.2 }}>
                  <header className="vp-inspector-case-heading">
                    <div><span className="vp-inspector-eyebrow">SELECTED TASK</span>
                      <h2>{shown.task_id}</h2>
                      <div className="vp-inspector-tags"><DomainPill d={shown.domain} /><DomainPill d={shown.difficulty} /><DomainPill d={shown.task_type} />
                        {shown.is_counterfactual && <Flip />}{shown.is_unanswerable && <StatusBadge tone="pink">unanswerable</StatusBadge>}</div>
                    </div>
                    <div className="vp-inspector-meta"><span>Seed <b>{shown.spec.seed}</b></span><span>Image <code>{shown.spec.image_sha256.slice(0, 12)}…</code></span></div>
                  </header>

                  {result && !result.is_correct ? <div className={`vp-inspector-verdict is-${CALLOUT[result.failure_category] || "err"}`}>
                    <span className="vp-verdict-mark" aria-hidden="true">!</span>
                    <div><b>{CAT[result.failure_category]?.[0] || "Model failure"}</b><p>{VERDICT[result.failure_category] || "The model response did not match the expected answer."}</p></div>
                    <CatPill cat={result.failure_category} correct={false} />
                  </div> : result?.is_correct ? <div className="vp-inspector-verdict is-success">
                    <span className="vp-verdict-mark" aria-hidden="true">✓</span><div><b>Correct answer</b><p>The response matched the expected answer; diagnostic probes are not needed.</p></div>
                  </div> : <div className="vp-inspector-verdict is-neutral">
                    <span className="vp-verdict-mark" aria-hidden="true">i</span><div><b>No model result for this run</b><p>This task is available, but this model has not returned an answer.</p></div>
                  </div>}

                  <div className="vp-inspector-panels">
                    <Card className="vp-inspector-surface vp-inspector-image-panel" title="Visual evidence" sub="Green outlines mark answer evidence"
                      right={<div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
                        {twin && <div className="vp-inspector-mode-tabs" role="group" aria-label="Counterfactual view">{[["A", "Image A"], ["B", "Image B"], ["Side-by-Side Diff", "Compare"]].map(([value, label]) => <button type="button" key={value} aria-pressed={mode === value} className={mode === value ? "on" : ""} onClick={() => setMode(value)}>{label}</button>)}</div>}
                        <label className="toggle small" style={{ margin: 0 }}><input type="checkbox" checked={showEvidence} onChange={e => setShowEvidence(e.target.checked)} /> Evidence</label>
                      </div>}>
                      {isDiff ? <>
                        <div className="vp-inspector-diff-grid">{[imageA, imageB].map(image => <div key={image.id} className="vp-inspector-diff-item">
                          <span className="vp-inspector-diff-label">Image {image.counterfactual_role}</span><Img t={image} showGT={showEvidence} />
                          <div className="vp-image-caption"><span className="mute">Expected</span><b className="mono">{image.ground_truth}</b><span className="mute">· model</span><b className="mono">{resultFor(image)?.parsed_answer ?? "–"}</b><CatPill cat={resultFor(image)?.failure_category} correct={resultFor(image) ? !!resultFor(image).is_correct : null} /></div>
                        </div>)}</div>
                        <div className="vp-counterfactual-note"><b>Changed parameter:</b> {imageB.mutation}
                          {resultFor(imageA) && resultFor(imageB) && <StatusBadge tone={resultFor(imageA).is_correct && resultFor(imageB).is_correct ? "ok" : "err"} dot>
                            {resultFor(imageA).is_correct && resultFor(imageB).is_correct ? "Tracked the visual change" : resultFor(imageA).is_correct ? "Did not track the change in B" : "Failed on A"}</StatusBadge>}
                        </div>
                      </> : <>
                        <Img t={shown} showGT={showEvidence} tag={twin ? `Image ${shown.counterfactual_role}` : undefined} />
                        {twin && (shown.mutation || imageB?.mutation) && <div className="vp-image-caption"><StatusBadge tone="warn">Counterfactual change</StatusBadge><span className="mute">{shown.mutation || imageB?.mutation}</span></div>}
                      </>}
                    </Card>
                    <Grading t={shown} r={result} />
                    <AuditChecks t={shown} />
                    <Probe t={shown} r={result} />
                  </div>

                  <details className="vp-inspector-models">
                    <summary>Compare all models on this task <span>{shown.results.length}</span></summary>
                    <div className="vp-table-wrap"><table className="vp-table"><thead><tr><th>Model</th><th>Answer</th><th>Outcome</th><th>Stage 1</th><th>Stage 2</th><th className="n">Latency</th></tr></thead>
                      <tbody>{shown.results.map((item: any) => <tr key={item.id}><td><b>{item.model_name}</b></td><td className="mono">{item.parsed_answer ?? "–"}</td><td><CatPill cat={item.failure_category} correct={!!item.is_correct} /></td>
                        <td><PassFail ok={item.stage1_correct === null ? null : !!item.stage1_correct} /></td><td><PassFail ok={item.stage2_correct === null ? null : !!item.stage2_correct} /></td><td className="n">{item.latency_ms}ms</td></tr>)}
                        {shown.results.length === 0 && <tr><td colSpan={6} className="mute">No model has been run on this task.</td></tr>}</tbody></table></div>
                  </details>
                </motion.article>
              </AnimatePresence>}
      </main>
    </div>
  </div>;
}
