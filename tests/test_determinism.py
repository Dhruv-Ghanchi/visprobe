"""TC-DET-01..03"""
import pytest
from engine.base import derive_seed
from engine.factory import produce

DOMAINS = ["chart", "document", "spatial"]


def _batch(gens, outdir, seed, domain, n=10):
    out = []
    for i in range(n):
        diff = ["easy", "medium", "hard"][i % 3]
        spec, _ = produce(gens[domain], dataset_id="det", task_id=f"{domain}_{seed}_{i}", seed=derive_seed(seed, domain, diff, i),
                          difficulty=diff, out_dir=outdir, unanswerable=(i == 9))
        assert spec is not None
        out.append(spec)
    return out


@pytest.mark.parametrize("domain", DOMAINS)
def test_det01_identical_seed_reproducibility(gens, outdir, domain):
    a, b = _batch(gens, outdir, 12345, domain), _batch(gens, outdir, 12345, domain)
    for x, y in zip(a, b):
        for k in ("question", "ground_truth", "scene_graph", "image_sha256"):
            assert x[k] == y[k], k


@pytest.mark.parametrize("domain", DOMAINS)
def test_det02_seed_divergence(gens, outdir, domain):
    a, b = _batch(gens, outdir, 12345, domain, 4), _batch(gens, outdir, 12346, domain, 4)
    assert [x["scene_graph"] for x in a] != [y["scene_graph"] for y in b]
    assert all(x["image_sha256"] != y["image_sha256"] for x, y in zip(a, b))


@pytest.mark.parametrize("domain", DOMAINS)
def test_det03_ground_truth_before_rendering(gens, domain, monkeypatch):
    """build_scene must produce question + ground truth with every renderer disabled."""
    import PIL.Image, matplotlib.figure, playwright.sync_api
    def boom(*a, **k):
        raise AssertionError("renderer invoked during ground-truth computation")
    monkeypatch.setattr(PIL.Image, "new", boom)
    monkeypatch.setattr(matplotlib.figure.Figure, "__init__", boom)
    monkeypatch.setattr(playwright.sync_api, "sync_playwright", boom)
    from engine.base import make_rng
    for d in ("easy", "medium", "hard"):
        for s in range(4):
            sc = gens[domain].build_scene(make_rng(s), d, unanswerable=s == 3)
            assert sc["ground_truth"] not in (None, "") and sc["question"]
            assert "evidence" in sc


def test_det03_render_receives_finished_ground_truth(gens, monkeypatch):
    """Order check: by the time render() is called the scene already carries its ground truth."""
    from engine.factory import produce as prod
    seen = []
    g = gens["chart"]
    orig = g.render
    monkeypatch.setattr(g, "render", lambda sc: (seen.append(sc.get("ground_truth")), orig(sc))[1])
    prod(g, dataset_id="x", task_id="order", seed=7, difficulty="easy", out_dir="/tmp/vp_order")
    assert seen and all(seen)


def test_det04_dataset_bundle_reproducible(tmp_path):
    """Whole-factory check: same seed -> same accepted/rejected tasks, same CF twins and unanswerable picks,
    same audit decisions and byte-identical PNGs (manifest.json image_sha256)."""
    from engine.factory import generate_dataset
    runs = [generate_dataset("det_bundle", str(tmp_path / f"r{k}"), seed=2026, n_per=1) for k in (0, 1)]

    def view(r):
        return dict(
            hashes=r["manifest"]["image_sha256"],
            accepted=[(t["task_id"], t["ground_truth"], t["is_unanswerable"], t["counterfactual_pair_id"], t["counterfactual_role"])
                      for t in r["accepted"]],
            rejected=[(t["task_id"], t["audit_record"]["rejection_reason"], t["audit_record"].get("failed_layer")) for t in r["rejected"]])
    a, b = view(runs[0]), view(runs[1])
    assert a == b
    assert any(x[2] for x in a["accepted"]), "plan should include an unanswerable task"
    assert any(x[3] for x in a["accepted"]), "plan should include a counterfactual pair"


def test_det05_task_order_is_sha256_and_pairs_adjacent():
    import hashlib
    from backend.runner import order_key
    assert order_key("ds:chart_eas_0000") == hashlib.sha256(b"ds:chart_eas_0000").hexdigest()
    ka, kb = order_key("ds:x_a", "cf_x", "A"), order_key("ds:x_b", "cf_x", "B")
    assert ka[:64] == kb[:64] and ka < kb          # twins share a key; A sorts before B
