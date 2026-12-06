import React from "react";
import { theme } from "../theme";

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

const TONE_CLASS: Record<Tone, string> = {
  ok: theme.badgeSuccess,
  pass: theme.badgeSuccess,
  err: theme.badgeDanger,
  fail: theme.badgeDanger,
  warn: theme.badgeWarning,
  perc: "inline-flex items-center rounded-full bg-orange-50 px-2.5 py-0.5 text-xs font-medium text-orange-700 ring-1 ring-inset ring-orange-600/20",
  reas: "inline-flex items-center rounded-full bg-purple-50 px-2.5 py-0.5 text-xs font-medium text-purple-700 ring-1 ring-inset ring-purple-600/20",
  pink: "inline-flex items-center rounded-full bg-pink-50 px-2.5 py-0.5 text-xs font-medium text-pink-700 ring-1 ring-inset ring-pink-600/20",
  info: theme.badgePrimary,
  neutral: theme.badgeNeutral,
};

/** Status badge. Content via `children` or `label`. */
export function StatusBadge({ tone = "neutral", children, label, title, dot, size }: { tone?: Tone; children?: React.ReactNode; label?: React.ReactNode; title?: string; dot?: boolean; size?: "lg" }) {
  const cls = TONE_CLASS[tone] || TONE_CLASS.neutral;
  return (
    <span className={`${cls} ${size === "lg" ? "px-3 py-1 text-sm" : ""} gap-1.5 whitespace-nowrap`} title={title}>
      {dot && <span className="h-1.5 w-1.5 rounded-full bg-current" />}
      {children ?? label}
    </span>
  );
}

export function SectionHeader({ title, description, actions }: { title: React.ReactNode; description?: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
      <div className="min-w-0">
        <h1 className={theme.h1}>{title}</h1>
        {description && <p className={`${theme.muted} mt-1`}>{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2 shrink-0">{actions}</div>}
    </div>
  );
}

export function KpiCard({ label, value, meta, badge }: { label: React.ReactNode; value: React.ReactNode; meta?: React.ReactNode; badge?: { text: React.ReactNode; tone?: Tone } }) {
  return (
    <div className={`${theme.card} flex flex-col justify-between gap-2`}>
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">{label}</span>
        {badge && <StatusBadge tone={badge.tone}>{badge.text}</StatusBadge>}
      </div>
      <div className="text-2xl sm:text-3xl font-bold tracking-tight text-slate-900">{value}</div>
      {meta && <div className="text-xs text-slate-500">{meta}</div>}
    </div>
  );
}

export const EmptyState = ({ message, children }: { message?: React.ReactNode; children?: React.ReactNode }) => (
  <div className={`${theme.card} py-10 text-center text-sm text-slate-500`}>
    {message}
    {children}
  </div>
);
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
  <section className={`${theme.card} ${className || ""}`} style={style}>
    {(title || right) && (
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
        <h3 className={theme.h2}>
          {title}
          {sub && <span className="ml-2 text-xs font-normal text-slate-500">{sub}</span>}
        </h3>
        {right && <div className="flex items-center gap-2">{right}</div>}
      </div>
    )}
    {children}
  </section>
);
export const pct = (v: any) => (v === null || v === undefined ? "–" : `${v}%`);

/** Image with SVG overlay in the image's own 1024x768 pixel space. */
export function Overlay({ src, boxes = [], alt = "", tag }: { src: string; boxes?: { bbox: number[]; color: string; label?: string; dash?: boolean }[]; alt?: string; tag?: React.ReactNode }) {
  return (
    <div className="relative overflow-hidden rounded-lg border border-slate-200 bg-slate-100">
      <img src={src} alt={alt} loading="lazy" className="block w-full h-auto" />
      <svg viewBox="0 0 1024 768" preserveAspectRatio="none" className="pointer-events-none absolute inset-0 h-full w-full">
        {boxes.map((b, i) => {
          const [x1, y1, x2, y2] = b.bbox;
          return <g key={i}>
            <rect x={x1 - 2} y={y1 - 2} width={x2 - x1 + 4} height={y2 - y1 + 4} fill={b.color + "22"} stroke={b.color} strokeWidth={2.5} strokeDasharray={b.dash ? "6 4" : undefined} />
            {b.label && <text x={x1} y={Math.max(12, y1 - 6)} fontSize={13} fontWeight={700} fill={b.color} stroke="#fff" strokeWidth={3} paintOrder="stroke">{b.label}</text>}
          </g>;
        })}
      </svg>
      {tag && <span className="absolute top-2 right-2 rounded-md bg-slate-900/75 px-2 py-0.5 text-xs font-medium text-white backdrop-blur-xs">{tag}</span>}
    </div>
  );
}
