import React, { useEffect, useState } from "react";
import { api, links } from "../api/client";
import { Card, DomainPill, StatusBadge } from "../components/ui";

export default function HumanAuditPage({ ds }: { ds: string }) {
  const [reviewer, setReviewer] = useState(() => { try { return localStorage.getItem("vp_reviewer") || "reviewer"; } catch { return "reviewer"; } });
  const [q, setQ] = useState<any>({ items: [], reasons: [] });
  const [i, setI] = useState(0);
  const [sum, setSum] = useState<any>(null);
  const [reason, setReason] = useState("Ambiguous");
  const [notes, setNotes] = useState("");
  const load = () => { api.auditQueue({ dataset_id: ds, n: 30, seed: 7, reviewer }).then(setQ); api.auditSummary(ds).then(setSum); };
  useEffect(() => { load(); setI(0); try { localStorage.setItem("vp_reviewer", reviewer); } catch {} }, [ds, reviewer]);
  const it = q.items[i];
  const vote = (verdict: string) => api.postAudit({ task_id: it.id, verdict, reviewer_name: reviewer, reason: verdict === "FLAWED" ? reason : null, notes })
    .then(s => { setSum(s); const items = [...q.items]; items[i] = { ...it, verdict }; setQ({ ...q, items }); setNotes(""); if (i < items.length - 1) setI(i + 1); });
  const done = q.items.filter((x: any) => x.verdict).length;
  const prog = q.items.length ? Math.round((100 * done) / q.items.length) : 0;

  return <div className="vp-stack">
    <Card className="tint-ok">
      <div className="row" style={{ flexWrap: "wrap", gap: 20 }}>
        <div className="vp-stat"><div className="l">Human-verified dataset precision</div>
          <div className="v">{sum?.reviewed ? <>{sum.precision}%<span className="mono" style={{ fontSize: 15, fontWeight: 600, color: "var(--mute)", marginLeft: 10 }}>{sum.valid}/{sum.reviewed} valid</span></> : "No reviews yet"}</div></div>
        <span className="sp" />
        <div style={{ minWidth: 220 }}><div className="row small" style={{ justifyContent: "space-between", marginBottom: 4 }}><span className="mute">Your seeded queue</span><span className="mono">{done}/{q.items.length}</span></div>
          <div className="bar"><div style={{ width: `${prog}%`, background: "var(--ok)" }} /></div></div>
        <div className="row" style={{ gap: 6 }}><a className="btn" href={links.certificate(ds, "md")}>Export Audit Certificate (MD)</a><a className="btn" href={links.certificate(ds, "json")}>JSON</a></div>
      </div>
    </Card>

    <div className="vp-layout-aside">
      <Card title={it ? "Blind review" : "Queue"} sub={it ? `${i + 1} / ${q.items.length}` : undefined}
        right={<div className="row" style={{ gap: 6 }}><button className="btn sm" disabled={i === 0} onClick={() => setI(i - 1)}>← Prev</button><button className="btn sm" disabled={i >= q.items.length - 1} onClick={() => setI(i + 1)}>Next →</button></div>}>
        {!it ? <div className="empty">No accepted tasks.</div> : <div className="vp-grid-2" style={{ alignItems: "start" }}>
          <div className="vp-image-frame"><img src={it.image_url} alt="" /></div>
          <div className="col" style={{ gap: 14 }}>
            <div className="row" style={{ gap: 4, flexWrap: "wrap" }}><span className="mono small" style={{ fontWeight: 600 }}>{it.task_id}</span><DomainPill d={it.domain} /><DomainPill d={it.difficulty} />
              {it.verdict && <StatusBadge tone={it.verdict === "VALID" ? "ok" : "err"} dot>your verdict: {it.verdict}</StatusBadge>}</div>
            <div><div className="vp-label">Question</div><div style={{ fontWeight: 600, fontSize: 15 }}>{it.question}</div></div>
            <div><div className="vp-label">Claimed ground truth</div><div className="vp-mono-box lg">{it.ground_truth}</div></div>
            <div className="vp-callout"><span className="small mute">Is the image legible, the question unambiguous, and the claimed ground truth verifiably correct from the image alone? (For UNANSWERABLE items: is the needed evidence truly absent?) Audit-gate metadata is hidden to avoid bias.</span></div>
            <div className="row" style={{ gap: 8 }}>
              <button className="btn ok lg" style={{ flex: 1, justifyContent: "center" }} onClick={() => vote("VALID")}>✓ Valid & Unambiguous</button>
              <button className="btn bad lg" style={{ flex: 1, justifyContent: "center" }} onClick={() => vote("FLAWED")}>✗ Flawed</button>
            </div>
            <div className="row" style={{ gap: 8 }}>
              <select value={reason} onChange={e => setReason(e.target.value)} style={{ width: 190, flexShrink: 0 }} title="Reason (used when marking Flawed)">{q.reasons.map((r: string) => <option key={r}>{r}</option>)}</select>
              <input type="text" placeholder="optional note" value={notes} onChange={e => setNotes(e.target.value)} style={{ flex: 1, minWidth: 0 }} />
            </div>
          </div>
        </div>}
      </Card>

      <div className="vp-stack">
        <Card title="Reviewer"><input type="text" value={reviewer} onChange={e => setReviewer(e.target.value || "reviewer")} />
          <div className="small mute" style={{ marginTop: 8 }}>Queue = 30 auto-accepted tasks sampled with fixed seed 7 (reproducible across reviewers).</div></Card>
        <Card title="Queue" right={<span className="row" style={{ gap: 4 }}><StatusBadge tone="ok">{q.items.filter((x: any) => x.verdict === "VALID").length}</StatusBadge><StatusBadge tone="err">{q.items.filter((x: any) => x.verdict === "FLAWED").length}</StatusBadge></span>}>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(6,1fr)", gap: 5 }}>{q.items.map((x: any, k: number) =>
            <button key={x.id} className="btn sm" onClick={() => setI(k)} style={{ justifyContent: "center", background: x.verdict === "VALID" ? "var(--ok-bg)" : x.verdict === "FLAWED" ? "var(--err-bg)" : "#fff",
              color: x.verdict === "VALID" ? "var(--ok)" : x.verdict === "FLAWED" ? "var(--err)" : undefined, borderColor: k === i ? "var(--brand)" : undefined, boxShadow: k === i ? "0 0 0 2px var(--brand-100)" : undefined }}>{k + 1}</button>)}</div>
        </Card>
        {sum?.reviewed > 0 && <Card title="Flaw reasons">{Object.keys(sum.flaw_reasons).length === 0 ? <div className="small mute">none reported</div> :
          <table className="vp-table"><tbody>{Object.entries(sum.flaw_reasons).map(([k, v]: any) => <tr key={k}><td>{k}</td><td className="n"><b>{v}</b></td></tr>)}</tbody></table>}</Card>}
      </div>
    </div>
  </div>;
}
