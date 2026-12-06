"""Dataset factory: seeded batch generation -> audit gate -> retries -> counterfactual twins -> frozen bundle.

CLI:  python -m engine.factory --seed 42 --n 5 --out artifacts/datasets/my_ds
"""
from __future__ import annotations
import argparse, json, os, time
from typing import Callable, Dict, List, Optional
from .audit import AuditGate
from .counterfactual import make_twin
from .base import MAX_RETRIES, RETRY_PRIME, derive_seed, make_rng, png_bytes, sha256_bytes
from .schemas import TaskSpec
from .generators.charts import ChartGenerator
from .generators.documents import DocumentGenerator
from .generators.spatial import SpatialGenerator

GENERATORS = {"chart": ChartGenerator, "document": DocumentGenerator, "spatial": SpatialGenerator}
DIFFICULTIES = ["easy", "medium", "hard"]
SCENE_SKIP = {"question", "evidence", "ground_truth", "answer_type", "tolerance", "options", "task_type", "mutation"}


def produce(gen, *, dataset_id: str, task_id: str, seed: int, difficulty: str, out_dir: str,
            unanswerable=False, mutate_from: Optional[dict] = None, cf=None):
    """Returns (accepted TaskSpec dict | None, [rejected spec dicts])."""
    rejects = []
    for attempt in range(MAX_RETRIES):
        s = seed + RETRY_PRIME * attempt
        rng = make_rng(s)
        sc = make_twin(gen, mutate_from, rng) if mutate_from else gen.build_scene(rng, difficulty, unanswerable)
        if sc is None:
            continue
        img, boxes = gen.render(sc)
        ev = sc["evidence"]
        audit = AuditGate.verify(img, boxes, [t["id"] for t in ev["target_entities"]])
        audit.attempts_needed = attempt + 1
        bmap = {b.id: b.bbox for b in boxes}
        for t in ev["target_entities"]:
            t["bbox"] = [round(v, 1) for v in bmap.get(t["id"], [0, 0, 0, 0])]
        data = png_bytes(img)
        tid = task_id if audit.passed else f"{task_id}_rej{attempt}"
        rel = f"{'accepted' if audit.passed else 'rejected'}/{tid}.png"
        os.makedirs(os.path.join(out_dir, os.path.dirname(rel)), exist_ok=True)
        with open(os.path.join(out_dir, rel), "wb") as fh:
            fh.write(data)
        spec = TaskSpec(task_id=tid, dataset_id=dataset_id, seed=s, domain=gen.domain, difficulty=difficulty,
                        task_type=sc["task_type"], is_counterfactual=cf is not None, counterfactual_pair_id=cf[0] if cf else None,
                        counterfactual_role=cf[1] if cf else None, mutation=sc.get("mutation"),
                        is_unanswerable=sc["ground_truth"] == "UNANSWERABLE",
                        scene_graph={k: v for k, v in sc.items() if k not in SCENE_SKIP}, question=sc["question"],
                        answer_type=sc["answer_type"], ground_truth=sc["ground_truth"], tolerance=sc["tolerance"],
                        options=sc.get("options"), ground_truth_evidence=ev, image_path=rel, image_sha256=sha256_bytes(data),
                        audit_record=audit).model_dump()
        if audit.passed:
            return spec, rejects
        rejects.append(spec)
    return None, rejects


def plan(n_per: int, include_cf=True, include_unans=True):
    g = 0
    for domain in GENERATORS:
        for diff in DIFFICULTIES:
            for i in range(n_per):
                unans = include_unans and g % 10 == 7
                cf = include_cf and not unans and g % 5 == 1
                yield domain, diff, i, unans, cf
                g += 1


def generate_dataset(dataset_id: str, out_dir: str, seed: int = 42, n_per: int = 5, include_cf=True, include_unans=True,
                     domains: Optional[List[str]] = None, progress: Optional[Callable[[float], None]] = None) -> Dict:
    os.makedirs(out_dir, exist_ok=True)
    t0 = time.time()
    jobs = [j for j in plan(n_per, include_cf, include_unans) if not domains or j[0] in domains]
    accepted, rejected = [], []
    gens = {}
    try:
        for k, (domain, diff, i, unans, cf) in enumerate(jobs):
            gen = gens.setdefault(domain, GENERATORS[domain]())
            base = f"{domain}_{diff[:3]}_{i:04d}"
            pair = (f"cf_{base}", "A") if cf else None
            a, rej = produce(gen, dataset_id=dataset_id, task_id=base + ("_a" if cf else ""), seed=derive_seed(seed, domain, diff, i),
                             difficulty=diff, out_dir=out_dir, unanswerable=unans, cf=pair)
            rejected += rej
            if a:
                if cf:
                    sc_a = dict(a["scene_graph"], question=a["question"], evidence=a["ground_truth_evidence"], ground_truth=a["ground_truth"],
                                answer_type=a["answer_type"], tolerance=a["tolerance"], options=a["options"], task_type=a["task_type"])
                    b, rej = produce(gen, dataset_id=dataset_id, task_id=base + "_b", seed=derive_seed(seed, domain, diff, i, "cf"),
                                     difficulty=diff, out_dir=out_dir, mutate_from=sc_a, cf=(pair[0], "B"))
                    rejected += rej
                    if b and b["ground_truth"] != a["ground_truth"] and b["image_sha256"] != a["image_sha256"]:
                        accepted += [a, b]
                    else:
                        a.update(is_counterfactual=False, counterfactual_pair_id=None, counterfactual_role=None)
                        accepted.append(a)
                else:
                    accepted.append(a)
            if progress:
                progress((k + 1) / len(jobs))
    finally:
        for g in gens.values():
            g.close()
    cands = len(accepted) + len(rejected)
    fl = [r["audit_record"]["failed_layer"] for r in rejected]
    funnel = {"candidates": cands, "rejected_l1": fl.count(1), "rejected_l2": fl.count(2), "rejected_l3": fl.count(3)}
    funnel.update(entered_l1=cands, entered_l2=cands - funnel["rejected_l1"],
                  entered_l3=cands - funnel["rejected_l1"] - funnel["rejected_l2"], accepted=len(accepted))
    reasons: Dict[str, int] = {}
    for r in rejected:
        for c in (r["audit_record"]["rejection_reason"] or "").split(";"):
            reasons[c] = reasons.get(c, 0) + 1
    manifest = dict(dataset_id=dataset_id, seed=seed, n_per=n_per, include_cf=include_cf, include_unans=include_unans,
                    total_accepted=len(accepted), total_rejected=len(rejected), audit_funnel=funnel, rejection_reasons=reasons,
                    generation_seconds=round(time.time() - t0, 2),
                    image_sha256={t["task_id"]: t["image_sha256"] for t in accepted})
    with open(os.path.join(out_dir, "manifest.json"), "w") as fh:
        json.dump(manifest, fh, indent=2)
    for name, rows in (("tasks.jsonl", accepted), ("rejected.jsonl", rejected)):
        with open(os.path.join(out_dir, name), "w") as fh:
            fh.writelines(json.dumps(r) + "\n" for r in rows)
    return dict(manifest=manifest, accepted=accepted, rejected=rejected)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="VisProbe task factory")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--n", type=int, default=5, help="samples per (domain, difficulty)")
    ap.add_argument("--out", default="artifacts/datasets/cli_dataset")
    ap.add_argument("--no-cf", action="store_true"); ap.add_argument("--no-unans", action="store_true")
    a = ap.parse_args()
    r = generate_dataset(os.path.basename(a.out.rstrip("/")), a.out, a.seed, a.n, not a.no_cf, not a.no_unans,
                         progress=lambda p: print(f"\r{p:5.0%}", end="", flush=True))
    print("\n" + json.dumps({k: v for k, v in r["manifest"].items() if k != "image_sha256"}, indent=2))
