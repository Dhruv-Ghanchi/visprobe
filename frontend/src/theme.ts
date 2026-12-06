/**
 * Centralized Light Slate design tokens using Tailwind CSS utility classes.
 * Import `theme` anywhere to keep colors, spacing, and states consistent.
 */
export const theme = {
  // Layout & Surfaces
  appBg: "min-h-screen bg-slate-50 text-slate-900 antialiased",
  container: "mx-auto w-full max-w-7xl px-4 py-6 sm:px-6 lg:px-8",
  card: "rounded-xl border border-slate-200 bg-white p-4 sm:p-6 shadow-xs",
  cardMuted: "rounded-xl border border-slate-200 bg-slate-50/70 p-4",

  // Typography
  h1: "text-xl sm:text-2xl font-bold tracking-tight text-slate-900",
  h2: "text-base sm:text-lg font-semibold text-slate-900",
  h3: "text-sm font-semibold text-slate-800",
  muted: "text-sm text-slate-500",
  mono: "font-mono text-xs sm:text-sm bg-slate-100 text-slate-800 rounded-md px-2 py-1",

  // Buttons
  btnPrimary:
    "inline-flex items-center justify-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white shadow-xs hover:bg-indigo-700 focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:ring-offset-1 disabled:opacity-50 disabled:cursor-not-allowed transition-colors cursor-pointer",
  btnSecondary:
    "inline-flex items-center justify-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 shadow-xs hover:bg-slate-50 focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:ring-offset-1 disabled:opacity-50 disabled:cursor-not-allowed transition-colors cursor-pointer",
  btnDanger:
    "inline-flex items-center justify-center gap-2 rounded-lg bg-rose-600 px-4 py-2 text-sm font-medium text-white shadow-xs hover:bg-rose-700 disabled:opacity-50 transition-colors cursor-pointer",

  // Inputs & Selects
  input:
    "w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20",
  label: "block text-xs font-medium uppercase tracking-wide text-slate-500 mb-1",

  // Badges
  badgeNeutral: "inline-flex items-center rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700",
  badgePrimary: "inline-flex items-center rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-medium text-indigo-700 ring-1 ring-inset ring-indigo-600/20",
  badgeSuccess: "inline-flex items-center rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-medium text-emerald-700 ring-1 ring-inset ring-emerald-600/20",
  badgeWarning: "inline-flex items-center rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-medium text-amber-700 ring-1 ring-inset ring-amber-600/20",
  badgeDanger: "inline-flex items-center rounded-full bg-rose-50 px-2.5 py-0.5 text-xs font-medium text-rose-700 ring-1 ring-inset ring-rose-600/20",

  // Tables
  tableWrap: "w-full overflow-x-auto rounded-xl border border-slate-200 bg-white",
  table: "w-full border-collapse text-left text-sm",
  th: "border-b border-slate-200 bg-slate-50 px-4 py-3 text-xs font-semibold uppercase tracking-wider text-slate-500 whitespace-nowrap",
  td: "border-b border-slate-100 px-4 py-3 text-slate-700 align-middle",
  trHover: "hover:bg-slate-50/80 transition-colors",
} as const;
