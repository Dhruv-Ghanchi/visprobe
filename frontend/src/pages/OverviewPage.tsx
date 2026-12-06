import React, { useState } from "react";
import { motion, useMotionValue, useSpring } from "motion/react";
import { EmptyState, KpiCard, StatusBadge } from "../components/ui";
import { theme } from "../theme";

const PIPELINE_STEPS = [
  {
    step: "01",
    title: "Generate",
    color: "bg-indigo-600",
    tilt: -3,
    offset: "lg:-translate-y-2",
    lines: [
      "Deterministic Task Factory",
      "Builds charts, invoices & spatial grids from a seed.",
      "Every image has an exact, verified answer.",
    ],
  },
  {
    step: "02",
    title: "Audit",
    color: "bg-emerald-600",
    tilt: 2.5,
    offset: "lg:translate-y-4",
    lines: [
      "3-Layer Quality Gate",
      "Checks overlapping text, edge clipping & contrast.",
      "Bad images are rejected before any AI sees them.",
    ],
  },
  {
    step: "03",
    title: "Evaluate",
    color: "bg-amber-600",
    tilt: -2,
    offset: "lg:-translate-y-3",
    lines: [
      "Real Vision-Language Models",
      "Tests Gemini, Qwen & Nemotron with counterfactual twins.",
      "Caches every raw API response for reproducibility.",
    ],
  },
  {
    step: "04",
    title: "Diagnose",
    color: "bg-rose-600",
    tilt: 3,
    offset: "lg:translate-y-3",
    lines: [
      "2-Stage Failure Probe",
      "Stage 1 checks if the model read the image (Perception).",
      "Stage 2 checks if it solved the logic (Reasoning).",
    ],
  },
];

export interface OverviewSummary {
  totalTasks: number;
  auditPassRate: number | null;
  overallAccuracy: number | null;
  counterfactualFlipRate: number | null;
  accuracyNote?: string;
  perceptionErrors: number;
  reasoningErrors: number;
  byDomain: Array<{
    domain: string;
    accuracy: number | null;
    sampleCount: number;
  }>;
  recentRuns: Array<{
    runId: string;
    model: string;
    dataset: string;
    accuracy: number;
    perceptionPct: number;
    reasoningPct: number;
    status: string;
  }>;
}

const fmtPct = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${(v * 100).toFixed(1)}%`);

const FALLBACK_SUMMARY: OverviewSummary = {
  totalTasks: 0,
  auditPassRate: 0,
  overallAccuracy: 0,
  counterfactualFlipRate: 0,
  perceptionErrors: 0,
  reasoningErrors: 0,
  byDomain: [],
  recentRuns: [],
};

export function OverviewPage({
  summary = FALLBACK_SUMMARY,
  onNavigate,
  onRefresh,
  children,
}: {
  summary?: OverviewSummary;
  onNavigate?: (route: string) => void;
  onRefresh?: () => void;
  children?: React.ReactNode;
}) {
  const totalDiagErrors = Math.max(summary.perceptionErrors + summary.reasoningErrors, 1);
  const perceptionShare = Math.round((summary.perceptionErrors / totalDiagErrors) * 100);
  const reasoningShare = 100 - perceptionShare;

  const [hoveredStep, setHoveredStep] = useState<string | null>(null);
  const [mobileIdx, setMobileIdx] = useState(0);

  // Step 1: Mouse-parallax motion values for the 4-card showcase
  const mouseX = useMotionValue(0);
  const mouseY = useMotionValue(0);
  const springX = useSpring(mouseX, { stiffness: 150, damping: 20 });
  const springY = useSpring(mouseY, { stiffness: 150, damping: 20 });

  const handleMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const offsetX = ((e.clientX - rect.left) / rect.width - 0.5) * 24;
    const offsetY = ((e.clientY - rect.top) / rect.height - 0.5) * 16;
    mouseX.set(-offsetX);
    mouseY.set(-offsetY);
  };

  const handleMouseLeave = () => {
    mouseX.set(0);
    mouseY.set(0);
  };

  return (
    <div className="space-y-6">
      {/* Full-Screen Hero + Interactive Polaroid Pipeline */}
      <motion.section
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        transition={{ duration: 0.4 }}
        onMouseMove={handleMouseMove}
        onMouseLeave={handleMouseLeave}
        className="relative -mx-4 -mt-6 flex min-h-[75vh] flex-col justify-center overflow-hidden border-b border-slate-200 bg-gradient-to-b from-slate-100 to-slate-50 px-4 py-12 sm:-mx-6 sm:px-6 lg:-mx-8 lg:px-12"
      >
        <div className="mx-auto w-full max-w-7xl">
          <div className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
            <div className="max-w-2xl">
              <div className="inline-flex items-center gap-2 rounded-full bg-white px-3 py-1 text-xs font-semibold text-indigo-700 shadow-xs ring-1 ring-slate-200">
                <span className="h-1.5 w-1.5 rounded-full bg-indigo-600 animate-pulse" />
                Visual Task Factory & Diagnostic Harness
              </div>
              <h1 className="mt-4 text-3xl font-bold tracking-tight text-slate-900 sm:text-5xl">
                Test Vision AI models—and see <span className="text-indigo-600">why</span> they fail.
              </h1>
              <p className={`${theme.muted} mt-3 text-base`}>
                Every task is generated from code with exact mathematical ground truth, verified for readability, and diagnosed in two stages.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2 shrink-0">
              {onRefresh && (
                <button type="button" className={theme.btnSecondary} onClick={onRefresh}>
                  Refresh
                </button>
              )}
              {onNavigate && (
                <button type="button" className={theme.btnPrimary} onClick={() => onNavigate("factory")}>
                  Generate Tasks →
                </button>
              )}
            </div>
          </div>

          {/* Mobile: Stacked Polaroid Deck with Left/Right controls */}
          <div className="relative mt-8 flex items-center justify-center sm:hidden">
            <button
              type="button"
              onClick={() => setMobileIdx(i => (i - 1 + PIPELINE_STEPS.length) % PIPELINE_STEPS.length)}
              className="z-30 mr-2 flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-slate-300 bg-white/90 text-slate-700 shadow-xs hover:bg-white cursor-pointer"
              aria-label="Previous card"
            >
              ←
            </button>
            <div className="relative h-[270px] w-full max-w-[270px]">
              {PIPELINE_STEPS.map((s, idx) => {
                const offset = (idx - mobileIdx + PIPELINE_STEPS.length) % PIPELINE_STEPS.length;
                const isFront = offset === 0;
                return (
                  <motion.div
                    key={s.step}
                    animate={{
                      scale: isFront ? 1 : 0.94 - offset * 0.03,
                      rotate: isFront ? 0 : s.tilt * 1.5,
                      y: offset * 6,
                      zIndex: PIPELINE_STEPS.length - offset,
                      opacity: isFront ? 1 : 0.85,
                    }}
                    transition={{ type: "spring", stiffness: 260, damping: 22 }}
                    className="absolute inset-0 flex flex-col justify-between rounded-2xl border border-slate-200 bg-white p-4 shadow-lg"
                  >
                    <div className="flex h-28 items-center justify-center overflow-hidden rounded-lg bg-slate-50 p-3">
                      {s.step === "01" && (
                        <div className="flex items-end gap-2 h-16">
                          {[40, 75, 55, 90].map((h, i) => (
                            <motion.div
                              key={i}
                              animate={isFront ? { height: [`${h * 0.6}%`, `${h}%`, `${h * 0.6}%`] } : { height: `${h * 0.75}%` }}
                              transition={isFront ? { duration: 1.4, repeat: Infinity, delay: i * 0.15 } : { duration: 0.25 }}
                              className="w-4 rounded-t bg-indigo-500"
                            />
                          ))}
                        </div>
                      )}
                      {s.step === "02" && (
                        <div className="relative h-16 w-28 rounded border border-slate-200 bg-white p-2">
                          <div className="h-2 w-14 rounded bg-slate-200" />
                          <div className="mt-2 h-2 w-20 rounded bg-slate-200" />
                          <motion.div
                            animate={isFront ? { top: ["10%", "85%", "10%"] } : { top: "45%" }}
                            transition={isFront ? { duration: 1.6, repeat: Infinity, ease: "easeInOut" } : { duration: 0.25 }}
                            className="absolute left-0 right-0 h-0.5 bg-emerald-500 shadow-[0_0_8px_#10b981]"
                          />
                        </div>
                      )}
                      {s.step === "03" && (
                        <div className="flex flex-wrap justify-center gap-1.5">
                          {["Gemini", "Qwen", "Nemotron"].map((m, i) => (
                            <motion.span
                              key={m}
                              animate={isFront ? { opacity: [0.45, 1, 0.45] } : { opacity: 1 }}
                              transition={isFront ? { duration: 1.4, repeat: Infinity, delay: i * 0.3 } : { duration: 0.25 }}
                              className="rounded-full bg-amber-100 px-2.5 py-1 text-xs font-semibold text-amber-800"
                            >
                              {m}
                            </motion.span>
                          ))}
                        </div>
                      )}
                      {s.step === "04" && (
                        <div className="w-full space-y-2 text-xs font-medium">
                          <div className="flex items-center justify-between rounded bg-emerald-50 px-2.5 py-1 text-emerald-700">
                            <span>1. Read Image</span><span>✓</span>
                          </div>
                          <div className="flex items-center justify-between rounded bg-rose-50 px-2.5 py-1 text-rose-700">
                            <span>2. Math Logic</span><span>✗</span>
                          </div>
                        </div>
                      )}
                    </div>
                    <div className="mt-3 space-y-1">
                      <div className="flex items-center gap-2">
                        <span className={`inline-flex h-6 w-6 items-center justify-center rounded-md text-xs font-bold text-white ${s.color}`}>
                          {s.step}
                        </span>
                        <span className="text-sm font-bold text-slate-900">{s.title}</span>
                      </div>
                      <p className="text-xs font-semibold text-slate-800">{s.lines[0]}</p>
                      <p className="text-[11px] leading-snug text-slate-600">{s.lines[1]}</p>
                    </div>
                  </motion.div>
                );
              })}
            </div>
            <button
              type="button"
              onClick={() => setMobileIdx(i => (i + 1) % PIPELINE_STEPS.length)}
              className="z-30 ml-2 flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-slate-300 bg-white/90 text-slate-700 shadow-xs hover:bg-white cursor-pointer"
              aria-label="Next card"
            >
              →
            </button>
          </div>

          {/* Desktop: 4-Step Tilted Polaroid Cards with Center-Stack Fan-Out + Mouse Parallax */}
          <motion.div
            style={{ x: springX, y: springY }}
            className="mt-10 hidden sm:grid sm:grid-cols-2 lg:grid-cols-4 gap-6"
          >
            {PIPELINE_STEPS.map((s, idx) => {
              const isHovered = hoveredStep === s.step;
              return (
              <motion.div
                key={s.step}
                initial={{ opacity: 0, scale: 0.85, x: (1.5 - idx) * 120, rotate: 0 }}
                animate={{ opacity: 1, scale: 1, x: 0, rotate: s.tilt }}
                transition={{ type: "spring", stiffness: 120, damping: 16, delay: idx * 0.07 }}
                whileHover={{ rotate: 0, scale: 1.22, zIndex: 30 }}
                onHoverStart={() => setHoveredStep(s.step)}
                onHoverEnd={() => setHoveredStep(null)}
                className={`group relative flex min-h-[250px] cursor-pointer flex-col justify-between rounded-2xl border border-slate-200 bg-white p-4 shadow-md transition-shadow hover:shadow-2xl ${s.offset}`}
              >
                {/* Mini animation area: static at rest, animates ONLY while hovered */}
                <div className="flex h-28 items-center justify-center overflow-hidden rounded-lg bg-slate-50 p-3">
                  {s.step === "01" && (
                    <div className="flex items-end gap-2 h-16">
                      {[40, 75, 55, 90].map((h, i) => (
                        <motion.div
                          key={i}
                          animate={isHovered ? { height: [`${h * 0.6}%`, `${h}%`, `${h * 0.6}%`] } : { height: `${h * 0.75}%` }}
                          transition={isHovered ? { duration: 1.4, repeat: Infinity, delay: i * 0.15 } : { duration: 0.25 }}
                          className="w-4 rounded-t bg-indigo-500"
                        />
                      ))}
                    </div>
                  )}
                  {s.step === "02" && (
                    <div className="relative h-16 w-28 rounded border border-slate-200 bg-white p-2">
                      <div className="h-2 w-14 rounded bg-slate-200" />
                      <div className="mt-2 h-2 w-20 rounded bg-slate-200" />
                      <motion.div
                        animate={isHovered ? { top: ["10%", "85%", "10%"] } : { top: "45%" }}
                        transition={isHovered ? { duration: 1.6, repeat: Infinity, ease: "easeInOut" } : { duration: 0.25 }}
                        className="absolute left-0 right-0 h-0.5 bg-emerald-500 shadow-[0_0_8px_#10b981]"
                      />
                    </div>
                  )}
                  {s.step === "03" && (
                    <div className="flex flex-wrap justify-center gap-1.5">
                      {["Gemini", "Qwen", "Nemotron"].map((m, i) => (
                        <motion.span
                          key={m}
                          animate={isHovered ? { opacity: [0.45, 1, 0.45], scale: [0.96, 1.04, 0.96] } : { opacity: 1, scale: 1 }}
                          transition={isHovered ? { duration: 1.4, repeat: Infinity, delay: i * 0.3 } : { duration: 0.25 }}
                          className="rounded-full bg-amber-100 px-2.5 py-1 text-xs font-semibold text-amber-800"
                        >
                          {m}
                        </motion.span>
                      ))}
                    </div>
                  )}
                  {s.step === "04" && (
                    <div className="w-full space-y-2 text-xs font-medium">
                      <motion.div
                        animate={isHovered ? { x: [0, 4, 0] } : { x: 0 }}
                        transition={isHovered ? { duration: 1.2, repeat: Infinity } : { duration: 0.2 }}
                        className="flex items-center justify-between rounded bg-emerald-50 px-2.5 py-1 text-emerald-700"
                      >
                        <span>1. Read Image</span>
                        <span>✓</span>
                      </motion.div>
                      <motion.div
                        animate={isHovered ? { x: [0, 4, 0] } : { x: 0 }}
                        transition={isHovered ? { duration: 1.2, repeat: Infinity, delay: 0.25 } : { duration: 0.2 }}
                        className="flex items-center justify-between rounded bg-rose-50 px-2.5 py-1 text-rose-700"
                      >
                        <span>2. Math Logic</span>
                        <span>✗</span>
                      </motion.div>
                    </div>
                  )}
                </div>

                {/* Polaroid Caption Footer with 3-line staggered animation */}
                <div className="mt-3 space-y-1.5">
                  <div className="flex items-center gap-2">
                    <span className={`inline-flex h-6 w-6 items-center justify-center rounded-md text-xs font-bold text-white ${s.color}`}>
                      {s.step}
                    </span>
                    <span className="text-sm font-bold text-slate-900">{s.title}</span>
                  </div>
                  <div className="space-y-1 pt-1">
                    {s.lines.map((line, lineIdx) => (
                      <motion.p
                        key={lineIdx}
                        animate={
                          isHovered
                            ? { opacity: 1, y: 0 }
                            : { opacity: lineIdx === 0 ? 0.95 : 0.65, y: 0 }
                        }
                        transition={{ duration: 0.25, delay: isHovered ? lineIdx * 0.08 : 0 }}
                        className={
                          lineIdx === 0
                            ? "text-xs font-semibold text-slate-800"
                            : "text-[11px] leading-snug text-slate-600"
                        }
                      >
                        {line}
                      </motion.p>
                    ))}
                  </div>
                </div>
              </motion.div>
              );
            })}
          </motion.div>
        </div>
      </motion.section>

      {/* Staggered KPI Cards */}
      <motion.div
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.35, delay: 0.15 }}
        className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4"
      >
        <KpiCard
          label="Tasks Ready"
          value={summary.totalTasks}
          meta="Verified images ready to test"
          badge={{ text: "SEEDED", tone: "neutral" }}
        />
        <KpiCard
          label="Image Quality"
          value={fmtPct(summary.auditPassRate)}
          meta="Passed readability checks"
          badge={{
            text: (summary.auditPassRate ?? 0) >= 0.7 ? "AUDITED" : "CHECK GATE",
            tone: (summary.auditPassRate ?? 0) >= 0.7 ? "pass" : "warn",
          }}
        />
        <KpiCard
          label="Best Model Score"
          value={fmtPct(summary.overallAccuracy)}
          meta={summary.accuracyNote || "Highest overall accuracy"}
          badge={{ text: "VERIFIED", tone: "pass" }}
        />
        <KpiCard
          label="Consistency"
          value={fmtPct(summary.counterfactualFlipRate)}
          meta="Passed counterfactual twin checks"
          badge={{ text: "DIAGNOSTIC", tone: "warn" }}
        />
      </motion.div>

      <div className="vp-grid-2">
        <div className="vp-card">
          <div className="vp-card-header">
            <h2 className="vp-card-title">Perception vs. Reasoning Failure Split</h2>
            <StatusBadge label="2-STAGE PROBE" tone="neutral" />
          </div>
          <p className="vp-kpi-meta" style={{ margin: 0 }}>
            Separates visual misreads (wrong number/element extracted in Stage 1) from logic/math
            errors (valid evidence extracted, wrong final answer in Stage 2).
          </p>
          <div className="vp-grid-2" style={{ gap: 12 }}>
            <div className="vp-mono-box">
              <div>PERCEPTION ERRORS</div>
              <div style={{ fontSize: 20, fontWeight: 700, color: "#fda4af", marginTop: 4 }}>
                {summary.perceptionErrors} ({perceptionShare}%)
              </div>
            </div>
            <div className="vp-mono-box">
              <div>REASONING / FORMAT ERRORS</div>
              <div style={{ fontSize: 20, fontWeight: 700, color: "#fde047", marginTop: 4 }}>
                {summary.reasoningErrors} ({reasoningShare}%)
              </div>
            </div>
          </div>
        </div>

        <div className="vp-card">
          <div className="vp-card-header">
            <h2 className="vp-card-title">Accuracy by Visual Domain</h2>
            {onNavigate && (
              <button
                type="button"
                className="vp-btn"
                onClick={() => onNavigate("inspector")}
              >
                Open Sample Inspector
              </button>
            )}
          </div>
          {summary.byDomain.length === 0 ? (
            <EmptyState message="No results yet. Evaluate a model below to fill this table." />
          ) : (
            <div className="vp-table-wrap">
              <table className="vp-table">
                <thead>
                  <tr>
                    <th>Domain</th>
                    <th>Samples</th>
                    <th>Accuracy</th>
                  </tr>
                </thead>
                <tbody>
                  {summary.byDomain.map((row) => (
                    <tr key={row.domain}>
                      <td>{row.domain}</td>
                      <td>{row.sampleCount}</td>
                      <td>{fmtPct(row.accuracy)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {children}
    </div>
  );
}