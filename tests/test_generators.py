"""TC-GEN-01..03 + domain edge cases (section 2 of the spec)."""
import io, json
from decimal import Decimal
import pytest
from PIL import Image
from engine.base import derive_seed, make_rng
from engine.factory import produce, generate_dataset
from engine.generators.spatial import bfs, is_chiral, PENTOS, VIEW
from engine.generators.documents import DocumentGenerator

DOMAINS, DIFFS = ["chart", "document", "spatial"], ["easy", "medium", "hard"]


@pytest.mark.parametrize("domain", DOMAINS)
@pytest.mark.parametrize("diff", DIFFS)
def test_gen01_all_domains_difficulties(gens, outdir, domain, diff):
    for i in range(3):
        spec, _ = produce(gens[domain], dataset_id="g1", task_id=f"{domain}_{diff}_{i}", seed=derive_seed(1, domain, diff, i), difficulty=diff, out_dir=outdir)
        assert spec is not None and spec["audit_record"]["passed"] and spec["audit_record"]["attempts_needed"] <= 5
        with open(f"{outdir}/{spec['image_path']}", "rb") as fh:
            data = fh.read()
        assert len(data) > 1000
        im = Image.open(io.BytesIO(data)); im.verify()
        assert Image.open(io.BytesIO(data)).size == (1024, 768)


def _pair(gens, outdir, domain, i):
    diff = DIFFS[i % 3]
    a, _ = produce(gens[domain], dataset_id="cf", task_id=f"{domain}_{i}_a", seed=derive_seed(2, domain, i), difficulty=diff, out_dir=outdir, cf=(f"cf{i}", "A"))
    sc = dict(a["scene_graph"], question=a["question"], evidence=a["ground_truth_evidence"], ground_truth=a["ground_truth"],
              answer_type=a["answer_type"], tolerance=a["tolerance"], options=a["options"], task_type=a["task_type"])
    b, _ = produce(gens[domain], dataset_id="cf", task_id=f"{domain}_{i}_b", seed=derive_seed(2, domain, i, "cf"), difficulty=diff,
                   out_dir=outdir, mutate_from=sc, cf=(f"cf{i}", "B"))
    return a, b


@pytest.mark.parametrize("domain", DOMAINS)
def test_gen02_counterfactual_pair_integrity(gens, outdir, domain):
    n = 0
    for i in range(8):
        a, b = _pair(gens, outdir, domain, i)
        if b is None:
            continue
        n += 1
        assert a["counterfactual_pair_id"] == b["counterfactual_pair_id"]
        assert a["image_sha256"] != b["image_sha256"]
        assert a["ground_truth"] != b["ground_truth"]
        assert b["mutation"] and a["question"] == b["question"]
        if n == 5:
            break
    assert n == 5


@pytest.mark.parametrize("domain", DOMAINS)
def test_gen03_unanswerable_evidence_absent(gens, domain):
    g = gens[domain]
    for i in range(5):
        sc = g.build_scene(make_rng(100 + i), DIFFS[i % 3], unanswerable=True)
        assert sc["ground_truth"] == "UNANSWERABLE"
        img, boxes = g.render(sc)
        ids = {b.id: b for b in boxes}
        labels = [b.label for b in boxes if b.kind == "text"]
        if domain == "chart":
            assert sc["missing"] not in labels                                   # category tick absent
            mi = sc["categories"].index(sc["missing"])
            assert not any(b.id.endswith(f":{mi}") and b.id.startswith("bar:") for b in boxes)  # no bar drawn
        elif domain == "document":
            assert "field:po" not in ids and "redaction" in ids and "[REDACTED]" in labels
            assert sc["po"] not in labels
        else:
            red = sc["redact"]
            hidden = [k for k, c in enumerate(sc["crates"]) if red[0] <= c["cell"][0] < red[1] and c["color"] == "blue"]
            assert hidden and all(f"crate:{k}" not in ids for k in hidden)  # blue crates exist in scene but never drawn
            assert "redaction" in ids


# ---------------------------------------------------------------- chart edge cases
def test_chart_negative_labels_below_bar(gens):
    g = gens["chart"]
    for s in range(30):
        sc = g.build_scene(make_rng(s), "hard")
        if sc["kind"] == "grouped":
            break
    img, boxes = g.render(sc)
    vals = [v for ser in sc["series"] for v in ser["values"]]
    assert any(v < 0 for v in vals)
    bars = {b.id: b.bbox for b in boxes if b.id.startswith("bar:")}
    vt = [b for b in boxes if b.id.startswith("value:")]
    k = 0
    for si, ser in enumerate(sc["series"]):
        for ci, v in enumerate(ser["values"]):
            bb, tb = bars[f"bar:{si}:{ci}"], vt[k].bbox; k += 1
            if v < 0:
                assert tb[1] >= bb[3] - 1, "negative label must sit below the bar end"


def test_chart_extremum_gap_and_cf_promotion(gens):
    g = gens["chart"]
    checked = 0
    for s in range(60):
        sc = g.build_scene(make_rng(s), "easy")
        if sc["task_type"] != "extremum":
            continue
        lo, hi = g._ylim(sc); v = sorted(sc["series"][0]["values"], reverse=True)
        assert v[0] - v[1] >= 0.08 * (hi - lo) - 1e-9
        m = g.mutate(sc, make_rng(s + 1))
        lo2, hi2 = g._ylim(m); nv = m["series"][0]["values"]
        assert m["ground_truth"] != sc["ground_truth"]
        assert max(nv) - v[0] >= 0.12 * (hi2 - lo2) - 1e-9
        checked += 1
    assert checked >= 5


def test_chart_dual_axis_colour_coded(gens):
    g = gens["chart"]
    for s in range(40):
        sc = g.build_scene(make_rng(s), "hard")
        if sc["kind"] == "dual":
            break
    assert sc["kind"] == "dual"
    assert sc["series"][0]["color"] != sc["series"][1]["color"] and "right axis" in sc["title"]


# ---------------------------------------------------------------- document edge cases
def test_document_decimal_totals_no_float_drift(gens):
    g: DocumentGenerator = gens["document"]
    for s in range(20):
        sc = g.build_scene(make_rng(s), "hard")
        lines, sub, tax, total = g.compute(sc)
        assert all(isinstance(x, Decimal) and x.as_tuple().exponent == -2 for x in lines + [sub, tax, total])
        assert total == sub + tax
        html = g.html(sc)
        assert "0000000" not in html and "9999999" not in html


def test_document_viewport_and_offline_fonts(gens):
    g = gens["document"]
    img, _ = g.render(g.build_scene(make_rng(1), "easy"))
    assert img.size == (1024, 768)
    html = g.html(g.build_scene(make_rng(1), "easy"))
    assert "http" not in html and "DejaVuSans.ttf" in html


# ---------------------------------------------------------------- spatial edge cases
def test_spatial_reference_frame_in_every_question(gens):
    for d in DIFFS:
        for s in range(10):
            assert VIEW in gens["spatial"].build_scene(make_rng(s), d)["question"]


def test_spatial_chirality_uses_chiral_shapes(gens):
    assert all(is_chiral(c) for c in PENTOS.values())
    for s in range(40):
        sc = gens["spatial"].build_scene(make_rng(s), "hard")
        if sc["task_type"] == "chirality":
            assert sum(not x["mirrored"] for x in sc["shapes"]) == 1


def test_spatial_path_bfs_and_counterfactual(gens):
    g, n = gens["spatial"], 0
    for s in range(80):
        sc = g.build_scene(make_rng(s), "hard")
        if sc["task_type"] != "path":
            continue
        blocked = {tuple(x) for x in sc["shelves"]}
        assert (sc["ground_truth"] == "yes") == bfs(sc["cols"], sc["rows"], blocked, tuple(sc["robot"]), tuple(sc["dock"]))
        m = g.mutate(sc, make_rng(s))
        assert m["ground_truth"] != sc["ground_truth"]
        n += 1
    assert n >= 3


def test_spatial_occlusion_never_total(gens):
    g = gens["spatial"]
    for s in range(60):
        sc = g.build_scene(make_rng(s), "hard")
        for p in sc["pallets"]:
            assert p["frac"] < 0.5          # partial only; >35% is rejected by Layer 3


# ---------------------------------------------------------------- dataset-level (NFR performance + funnel)
def test_dataset_100_tasks_under_45s(tmp_path):
    r = generate_dataset("perf", str(tmp_path), seed=9, n_per=11)
    m = r["manifest"]
    assert m["total_accepted"] >= 100 and m["generation_seconds"] < 45
    f = m["audit_funnel"]
    assert f["candidates"] == m["total_accepted"] + m["total_rejected"]
    assert json.loads((tmp_path / "manifest.json").read_text())["dataset_id"] == "perf"
    assert sum(1 for _ in open(tmp_path / "tasks.jsonl")) == m["total_accepted"]
