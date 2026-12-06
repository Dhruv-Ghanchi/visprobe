// Dependency-free SVG charts (line, grouped bar, stacked horizontal bar). Colors: one hue per series/category.
import React, { useState } from "react";

export const SERIES = ["#2563EB", "#0891B2", "#9333EA", "#EA580C", "#16A34A", "#DB2777"];
const W = 520, H = 240, P = { l: 40, r: 12, t: 12, b: 30 };

function Axis({ ticks = [0, 25, 50, 75, 100] }) {
  const y = (v: number) => P.t + (1 - v / 100) * (H - P.t - P.b);
  return <g>{ticks.map(t => <g key={t}><line x1={P.l} x2={W - P.r} y1={y(t)} y2={y(t)} stroke="#E2E8F0" /><text x={P.l - 6} y={y(t) + 4} fontSize={11} textAnchor="end" fill="#64748B">{t}%</text></g>)}</g>;
}
export function Legend({ items }: { items: [string, string][] }) {
  return <div className="legend">{items.map(([l, c]) => <span key={l}><i style={{ background: c }} />{l}</span>)}</div>;
}

export function LineChart({ xs, series }: { xs: string[]; series: { name: string; values: (number | null)[] }[] }) {
  const [hov, setHov] = useState<string | null>(null);
  const x = (i: number) => P.l + 30 + (i * (W - P.l - P.r - 60)) / Math.max(1, xs.length - 1);
  const y = (v: number) => P.t + (1 - v / 100) * (H - P.t - P.b);
  return <div>
    <svg viewBox={`0 0 ${W} ${H}`} width="100%"><Axis />
      {xs.map((l, i) => <text key={l} x={x(i)} y={H - 8} fontSize={12} textAnchor="middle" fill="#334155" fontWeight={600}>{l}</text>)}
      {series.map((s, k) => {
        const pts = s.values.map((v, i) => (v === null ? null : [x(i), y(v)])).filter(Boolean) as number[][];
        const op = hov && hov !== s.name ? 0.2 : 1;
        return <g key={s.name} opacity={op} onMouseEnter={() => setHov(s.name)} onMouseLeave={() => setHov(null)}>
          <polyline points={pts.map(p => p.join(",")).join(" ")} fill="none" stroke={SERIES[k]} strokeWidth={2.5} />
          {pts.map((p, i) => <g key={i}><circle cx={p[0]} cy={p[1]} r={4.5} fill="#fff" stroke={SERIES[k]} strokeWidth={2} />
            {(hov === s.name || series.length === 1) && <text x={p[0]} y={p[1] - 9} fontSize={11} textAnchor="middle" fill={SERIES[k]} fontWeight={700}>{s.values[i]}%</text>}</g>)}
        </g>;
      })}
    </svg>
    <Legend items={series.map((s, k) => [s.name, SERIES[k]])} />
  </div>;
}

export function GroupedBar({ groups, series }: { groups: string[]; series: { name: string; values: (number | null)[] }[] }) {
  const [tip, setTip] = useState<string>("");
  const gw = (W - P.l - P.r) / groups.length, bw = Math.min(26, (gw - 16) / Math.max(1, series.length));
  const y = (v: number) => P.t + (1 - v / 100) * (H - P.t - P.b);
  return <div>
    <svg viewBox={`0 0 ${W} ${H}`} width="100%"><Axis />
      {groups.map((g, gi) => {
        const x0 = P.l + gi * gw + (gw - bw * series.length) / 2;
        return <g key={g}>
          {series.map((s, si) => { const v = s.values[gi] ?? 0; return <rect key={si} x={x0 + si * bw + 1} y={y(v)} width={bw - 2} height={y(0) - y(v)} rx={2} fill={SERIES[si]}
            onMouseEnter={() => setTip(`${s.name} · ${g}: ${s.values[gi] ?? "–"}%`)} onMouseLeave={() => setTip("")} />; })}
          <text x={P.l + gi * gw + gw / 2} y={H - 8} fontSize={11.5} textAnchor="middle" fill="#334155" fontWeight={600}>{g}</text>
        </g>;
      })}
    </svg>
    <div className="row" style={{ justifyContent: "space-between" }}><Legend items={series.map((s, k) => [s.name, SERIES[k]])} /><span className="small mono mute">{tip}</span></div>
  </div>;
}

export function StackedHBar({ rows, cats, colors, labels }: { rows: { name: string; counts: Record<string, number> }[]; cats: string[]; colors: Record<string, string>; labels: Record<string, string> }) {
  const max = Math.max(1, ...rows.map(r => cats.reduce((a, c) => a + (r.counts[c] || 0), 0)));
  return <div className="col" style={{ gap: 10 }}>
    {rows.map(r => {
      const tot = cats.reduce((a, c) => a + (r.counts[c] || 0), 0);
      return <div key={r.name}>
        <div className="row small" style={{ justifyContent: "space-between" }}><b>{r.name}</b><span className="mono mute">{tot} failed</span></div>
        <div style={{ display: "flex", height: 22, borderRadius: 4, overflow: "hidden", background: "#F1F5F9", width: `${(100 * tot) / max}%`, minWidth: 4, gap: 1 }}>
          {cats.filter(c => r.counts[c]).map(c => <div key={c} title={`${labels[c]}: ${r.counts[c]}`} style={{ flex: r.counts[c], background: colors[c], color: "#fff", fontSize: 11, fontWeight: 700, display: "flex", alignItems: "center", justifyContent: "center" }}>{r.counts[c] >= 2 ? r.counts[c] : ""}</div>)}
        </div>
      </div>;
    })}
    <Legend items={cats.map(c => [labels[c], colors[c]])} />
  </div>;
}
