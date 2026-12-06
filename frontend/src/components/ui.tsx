import React from "react";

/** Failure category -> [label, fg, bg]. Kept as a tuple for backwards compatibility (OverviewPage reads [0]/[2]). */
export const CAT: Record<string, [string, string, string]> = {
  NONE: ["Pass", "var(--ok)", "var(--ok-bg)"],
  PERCEPTION_ERROR: ["Perception", "var(--perc)", "var(--perc-bg)"],
  REASONING_ERROR: ["Reasoning", "var(--reas)", "var(--reas-bg)"],
  COMPOUND_ERROR: ["Compound", "var(--err)", "var(--err-bg)"],
  FORMAT_ERROR: ["Format", "#B91C1C", "#FEE2E2"],
  HALLUCINATION: ["Hallucination", "var(--pink)", "var(--pink-bg)"],
  UNDIAGNOSED: ["Undiagnosed", "var(--mute)", "var(--neutral-bg)"],
};
export const CAT_HEX: Record<string, string> = { PERCEPTION_ERROR: "#EA580C", REASONING_ERROR: "#9333EA", COMPOUND_ERROR: "#DC2626", FORMAT_ERROR: "#991B1B", HALLUCINATION: "#DB2777", UNDIAGNOSED: "#94A3B8" };

/** Semantic tones for StatusBadge ("pass"/"fail" are aliases of "ok"/"err"). */
export type Tone = "ok" | "pass" | "err" | "fail" | "warn" | "perc" | "reas" | "pink" | "info" | "neutral";
const TONE: Record<Tone, [string, string, string]> = {
  ok: ["var(--ok)", "var(--ok-bg)", "var(--ok-line)"],
  pass: ["var(--ok)", "var(--ok-bg)", "var(--ok-line)"],
  err: ["var(--err)", "var(--err-bg)", "var(--err-line)"],
  fail: ["var(--err)", "var(--err-bg)", "var(--err-line)"],
  warn: ["var(--flip)", "var(--flip-bg)", "var(--flip-line)"],
  perc: ["var(--perc)", "var(--perc-bg)", "var(--perc-line)"],
  reas: ["var(--reas)", "var(--reas-bg)", "var(--reas-line)"],
  pink: ["var(--pink)", "var(--pink-bg)", "var(--pink-line)"],
  info: ["var(--brand)", "var(--brand-50)", "var(--brand-100)"],
  neutral: ["#334155", "var(--neutral-bg)", "var(--line)"],
};
/** Failure category -> badge tone. */
export const CAT_TONE: Record<string, Tone> = {
  NONE: "ok", PERCEPTION_ERROR: "perc", REASONING_ERROR: "reas", COMPOUND_ERROR: "err",
  FORMAT_ERROR: "err", HALLUCINATION: "pink", UNDIAGNOSED: "neutral",
};

/** Status badge. Content via `children` or `label`. */
export function StatusBadge({ tone = "neutral", children, label, title, dot, size }: { tone?: Tone; children?: React.ReactNode; label?: React.ReactNode; title?: string; dot?: boolean; size?: "lg" }) {
  const [c, bg, line] = TONE[tone] || TONE.neutral;
  return <span className={"vp-badge" + (size ? " " + size : "")} title={title} style={{ color: c, background: bg, borderColor: line }}>{dot && <i className="dot" />}{children ?? label}</span>;
}

export function SectionHeader({ title, description, actions }: { title: React.ReactNode; description?: React.ReactNode; actions?: React.ReactNode }) {
  return <div className="vp-section-header">
    <div style={{ minWidth: 0 }}><h1 className="vp-section-title">{title}</h1>{description && <p className="vp-section-desc">{description}</p>}</div>
    {actions && <div className="vp-section-actions">{actions}</div>}
  </div>;
}
export function KpiCard({ label, value, meta, badge }: { label: React.ReactNode; value: React.ReactNode; meta?: React.ReactNode; badge?: { text: React.ReactNode; tone?: Tone } }) {
  return <div className="vp-card vp-kpi">
    <div className="vp-kpi-top"><span className="vp-kpi-label">{label}</span>{badge && <StatusBadge tone={badge.tone}>{badge.text}</StatusBadge>}</div>
    <div className="vp-kpi-value">{value}</div>
    {meta && <div className="vp-kpi-meta">{meta}</div>}
  </div>;
}
export const EmptyState = ({ message, children }: { message?: React.ReactNode; children?: React.ReactNode }) => <div className="vp-empty">{message}{children}</div>;
/** PASS / FAIL / n/a badge. `ok === null|undefined` renders n/a. */
export const PassFail = ({ ok, pass = "PASS", fail = "FAIL", na = "n/a" }: { ok: boolean | null | undefined; pass?: string; fail?: string; na?: string }) =>
  ok === null || ok === undefined ? <StatusBadge tone="neutral">{na}</StatusBadge> : <StatusBadge tone={ok ? "ok" : "err"} dot>{ok ? pass : fail}</StatusBadge>;

/** Legacy free-colour pill (kept for existing callers). */
export function Pill({ c, bg, children, title }: { c: string; bg: string; children: any; title?: string }) {
  return <span className="pill" title={title} style={{ color: c, background: bg, borderColor: c + "33" }}>{children}</span>;
}
export function CatPill({ cat, correct }: { cat?: string | null; correct?: boolean | null }) {
  if (correct === null || correct === undefined) return <StatusBadge tone="neutral">not run</StatusBadge>;
  const k = correct ? "NONE" : cat || "UNDIAGNOSED";
  return <StatusBadge tone={CAT_TONE[k] || "neutral"} dot>{(CAT[k] || CAT.UNDIAGNOSED)[0]}</StatusBadge>;
}
export const DomainPill = ({ d }: { d: string }) => <StatusBadge tone="neutral">{d}</StatusBadge>;
export const Flip = () => <StatusBadge tone="warn">CF twin</StatusBadge>;

export const Card = ({ title, sub, children, right, style, className }: { title?: React.ReactNode; sub?: React.ReactNode; children?: React.ReactNode; right?: React.ReactNode; style?: React.CSSProperties; className?: string }) => (
  <section className={"vp-card" + (className ? " " + className : "")} style={style}>
    {(title || right) && <div className="vp-card-hd"><h3>{title}{sub && <span className="vp-card-sub">{sub}</span>}</h3>{right}</div>}
    {children}
  </section>
);
export const pct = (v: any) => (v === null || v === undefined ? "–" : `${v}%`);

/** Image with SVG overlay in the image's own 1024x768 pixel space. */
export function Overlay({ src, boxes = [], alt = "", tag }: { src: string; boxes?: { bbox: number[]; color: string; label?: string; dash?: boolean }[]; alt?: string; tag?: React.ReactNode }) {
  return (
    <div className="vp-image-frame">
      <img src={src} alt={alt} loading="lazy" />
      <svg viewBox="0 0 1024 768" preserveAspectRatio="none">
        {boxes.map((b, i) => {
          const [x1, y1, x2, y2] = b.bbox;
          return <g key={i}>
            <rect x={x1 - 2} y={y1 - 2} width={x2 - x1 + 4} height={y2 - y1 + 4} fill={b.color + "22"} stroke={b.color} strokeWidth={2.5} strokeDasharray={b.dash ? "6 4" : undefined} />
            {b.label && <text x={x1} y={Math.max(12, y1 - 6)} fontSize={13} fontWeight={700} fill={b.color} stroke="#fff" strokeWidth={3} paintOrder="stroke">{b.label}</text>}
          </g>;
        })}
      </svg>
      {tag && <span className="vp-frame-tag">{tag}</span>}
    </div>
  );
}
