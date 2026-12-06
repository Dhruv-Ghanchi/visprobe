import React, { useEffect, useState } from "react";
import { api, links } from "../api/client";
import { Card, DomainPill, StatusBadge } from "../components/ui";
import { theme } from "../theme";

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

  return (
    <div className="space-y-6">
      {/* Top Summary Bar */}
      <div className={`${theme.card} flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between bg-emerald-50/30 border-emerald-200/70`}>
        <div>
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">Human-Verified Dataset Precision</div>
          <div className="mt-1 text-2xl font-bold text-slate-900">
            {sum?.reviewed ? (
              <>
                {sum.precision}%
                <span className="ml-2 font-mono text-sm font-medium text-slate-500">{sum.valid}/{sum.reviewed} valid</span>
              </>
            ) : (
              "No reviews yet"
            )}
          </div>
        </div>

        <div className="flex flex-col gap-4 sm:flex-row sm:items-center">
          <div className="min-w-[200px]">
            <div className="mb-1 flex justify-between text-xs text-slate-500">
              <span>Your seeded queue</span>
              <span className="font-mono font-medium text-slate-700">{done}/{q.items.length}</span>
            </div>
            <div className="h-2 w-full overflow-hidden rounded-full bg-slate-200">
              <div className="h-full rounded-full bg-emerald-500 transition-all duration-300" style={{ width: `${prog}%` }} />
            </div>
          </div>

          <div className="flex flex-wrap gap-2">
            <a className={theme.btnSecondary} href={links.certificate(ds, "md")}>Export MD</a>
            <a className={theme.btnSecondary} href={links.certificate(ds, "json")}>JSON</a>
          </div>
        </div>
      </div>

      {/* Main 2-Column Layout */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[1fr_300px] items-start">
        <Card
          title={it ? "Blind Review" : "Queue"}
          sub={it ? `${i + 1} of ${q.items.length}` : undefined}
          right={
            <div className="flex items-center gap-2">
              <button type="button" className={theme.btnSecondary} disabled={i === 0} onClick={() => setI(i - 1)}>← Prev</button>
              <button type="button" className={theme.btnSecondary} disabled={i >= q.items.length - 1} onClick={() => setI(i + 1)}>Next →</button>
            </div>
          }
        >
          {!it ? (
            <div className="py-12 text-center text-sm text-slate-500">No accepted tasks to review.</div>
          ) : (
            <div className="grid grid-cols-1 gap-6 md:grid-cols-2 items-start">
              <div className="overflow-hidden rounded-xl border border-slate-200 bg-slate-100">
                <img src={it.image_url} alt="" className="block w-full h-auto" />
              </div>

              <div className="space-y-4">
                <div className="flex flex-wrap items-center gap-2">
                  <span className={theme.mono}>{it.task_id}</span>
                  <DomainPill d={it.domain} />
                  <DomainPill d={it.difficulty} />
                  {it.verdict && (
                    <StatusBadge tone={it.verdict === "VALID" ? "ok" : "err"} dot>
                      {it.verdict}
                    </StatusBadge>
                  )}
                </div>

                <div>
                  <div className={theme.label}>Question</div>
                  <div className="text-base font-semibold text-slate-900">{it.question}</div>
                </div>

                <div>
                  <div className={theme.label}>Claimed Ground Truth</div>
                  <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 font-mono text-lg font-bold text-slate-900 text-center">
                    {it.ground_truth}
                  </div>
                </div>

                <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3 text-xs leading-relaxed text-slate-600">
                  Is the image legible, the question unambiguous, and the claimed ground truth verifiably correct from the image alone?
                </div>

                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  <button
                    type="button"
                    className="inline-flex items-center justify-center gap-2 rounded-lg bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white shadow-xs hover:bg-emerald-700 transition-colors cursor-pointer"
                    onClick={() => vote("VALID")}
                  >
                    ✓ Valid &amp; Unambiguous
                  </button>
                  <button
                    type="button"
                    className="inline-flex items-center justify-center gap-2 rounded-lg bg-rose-600 px-4 py-2.5 text-sm font-semibold text-white shadow-xs hover:bg-rose-700 transition-colors cursor-pointer"
                    onClick={() => vote("FLAWED")}
                  >
                    ✗ Flawed
                  </button>
                </div>

                <div className="flex flex-col gap-2 sm:flex-row">
                  <select
                    value={reason}
                    onChange={e => setReason(e.target.value)}
                    className={`${theme.input} sm:w-44 shrink-0`}
                    title="Reason (used when marking Flawed)"
                  >
                    {q.reasons.map((r: string) => <option key={r}>{r}</option>)}
                  </select>
                  <input
                    type="text"
                    placeholder="Optional note…"
                    value={notes}
                    onChange={e => setNotes(e.target.value)}
                    className={theme.input}
                  />
                </div>
              </div>
            </div>
          )}
        </Card>

        {/* Right Sidebar: Reviewer + Queue (appears at top on mobile) */}
        <div className="order-first space-y-6 lg:order-last">
          <Card title="Reviewer">
            <input
              type="text"
              value={reviewer}
              onChange={e => setReviewer(e.target.value || "reviewer")}
              className={theme.input}
            />
            <p className="mt-2 text-xs text-slate-500">
              Queue = 30 auto-accepted tasks sampled with fixed seed 7.
            </p>
          </Card>

          <Card
            title="Queue"
            right={
              <div className="flex items-center gap-1.5">
                <StatusBadge tone="ok">{q.items.filter((x: any) => x.verdict === "VALID").length}</StatusBadge>
                <StatusBadge tone="err">{q.items.filter((x: any) => x.verdict === "FLAWED").length}</StatusBadge>
              </div>
            }
          >
            <div className="grid grid-cols-6 gap-1.5">
              {q.items.map((x: any, k: number) => (
                <button
                  key={x.id}
                  type="button"
                  onClick={() => setI(k)}
                  className={`flex h-8 items-center justify-center rounded-md border text-xs font-medium transition-colors cursor-pointer ${
                    k === i
                      ? "border-indigo-600 bg-indigo-50 text-indigo-700 ring-2 ring-indigo-500/20"
                      : x.verdict === "VALID"
                      ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                      : x.verdict === "FLAWED"
                      ? "border-rose-200 bg-rose-50 text-rose-700"
                      : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
                  }`}
                >
                  {k + 1}
                </button>
              ))}
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}
