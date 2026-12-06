// Typed-ish API client (same origin; FastAPI serves the built UI).
export type Json = any;
async function req(method: string, path: string, body?: Json): Promise<Json> {
  const r = await fetch(path, { method, headers: body ? { "Content-Type": "application/json" } : {}, body: body ? JSON.stringify(body) : undefined });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || r.statusText);
  return data;
}
const qs = (o: Record<string, any>) => Object.entries(o).filter(([, v]) => v !== undefined && v !== null && v !== "").map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");
export const api = {
  health: () => req("GET", "/api/health"),
  models: (refresh = false) => req("GET", `/api/models${refresh ? "?refresh=true" : ""}`),
  providers: () => req("GET", "/api/providers"),
  testProvider: (provider: string, model?: string) => req("GET", `/api/providers/test?${qs({ provider, model })}`),
  datasets: () => req("GET", "/api/datasets"),
  dataset: (id: string) => req("GET", `/api/datasets/${id}`),
  createDataset: (b: Json) => req("POST", "/api/datasets", b),
  tasks: (id: string, status = "accepted") => req("GET", `/api/datasets/${id}/tasks?status=${status}`),
  task: (uid: string) => req("GET", `/api/tasks/${encodeURIComponent(uid)}`),
  overview: (id?: string) => req("GET", `/api/overview?${qs({ dataset_id: id })}`),
  evals: (id?: string) => req("GET", `/api/evaluations?${qs({ dataset_id: id })}`),
  eval: (id: string) => req("GET", `/api/evaluations/${id}`),
  createEval: (b: Json) => req("POST", "/api/evaluations", b),
  resumeEval: (id: string) => req("POST", `/api/evaluations/${id}/resume`),
  inspector: (p: Json) => req("GET", `/api/inspector?${qs(p)}`),
  auditQueue: (p: Json) => req("GET", `/api/audits/queue?${qs(p)}`),
  postAudit: (b: Json) => req("POST", "/api/audits", b),
  auditSummary: (id: string) => req("GET", `/api/audits/summary?dataset_id=${id}`),
};
export const links = {
  exportDataset: (id: string) => `/api/datasets/${id}/export`,
  exportRun: (id: string, fmt: string) => `/api/evaluations/${id}/export?fmt=${fmt}`,
  certificate: (id: string, fmt: string) => `/api/audits/certificate?dataset_id=${id}&fmt=${fmt}`,
};
