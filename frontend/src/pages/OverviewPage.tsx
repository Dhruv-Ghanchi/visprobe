import React from "react";
import { EmptyState, KpiCard, SectionHeader, StatusBadge } from "../components/ui";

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

  return (
    <>
      <SectionHeader
        title="Visual Capability Benchmark Overview"
        description="Deterministic synthetic stress-testing across charts, documents/UI layouts, and spatial grids—isolating perception failures from reasoning errors."
        actions={
          <>
            {onRefresh && (
              <button type="button" className="vp-btn" onClick={onRefresh}>
                Refresh Metrics
              </button>
            )}
            {onNavigate && (
              <button
                type="button"
                className="vp-btn vp-btn--primary"
                onClick={() => onNavigate("factory")}
              >
                Generate & Audit Batch
              </button>
            )}
          </>
        }
      />

      <div className="vp-grid-4">
        <KpiCard
          label="Verified Task Pool"
          value={summary.totalTasks}
          meta="Deterministic seed + spec hash"
          badge={{ text: "SEEDED", tone: "neutral" }}
        />
        <KpiCard
          label="Pre-Inference Audit Pass"
          value={fmtPct(summary.auditPassRate)}
          meta="Overlap, clipping & legibility gate"
          badge={{
            text: (summary.auditPassRate ?? 0) >= 0.7 ? "AUDITED" : "CHECK GATE",
            tone: (summary.auditPassRate ?? 0) >= 0.7 ? "pass" : "warn",
          }}
        />
        <KpiCard
          label="Model Accuracy"
          value={fmtPct(summary.overallAccuracy)}
          meta={summary.accuracyNote || "Scored against programmatic truth"}
          badge={{ text: "VERIFIED", tone: "pass" }}
        />
        <KpiCard
          label="Counterfactual Flip Rate"
          value={fmtPct(summary.counterfactualFlipRate)}
          meta="Single-variable twin sensitivity"
          badge={{ text: "DIAGNOSTIC", tone: "warn" }}
        />
      </div>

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
    </>
  );
}