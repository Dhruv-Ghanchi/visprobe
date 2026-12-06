"""TC-AUD-01..06 (+ real-render acceptance)"""
from PIL import Image, ImageDraw, ImageFont
from engine.audit import AuditGate
from engine.base import Box, FONT_PATH, make_rng


def canvas():
    return Image.new("RGB", (1024, 768), "#FFFFFF")


def label(img, xy, text, px=28, fill="#000000", tid="t"):
    d = ImageDraw.Draw(img); f = ImageFont.truetype(FONT_PATH, px)
    d.text(xy, text, font=f, fill=fill)
    return Box(tid, "text", list(d.textbbox(xy, text, font=f)), font_px=px, label=text)


def test_aud01_label_overlap():
    img = canvas()
    a = Box("a", "text", [100, 100, 200, 200], font_px=20); b = Box("b", "text", [160, 100, 260, 200], font_px=20)  # IoU = 0.25
    ImageDraw.Draw(img).rectangle([100, 100, 260, 200], outline="#000", width=3)
    r = AuditGate.verify(img, [a, b], [])
    assert not r.passed and "LABEL_OVERLAP" in r.rejection_reason
    assert abs(r.layer1_geometry["max_label_iou"] - 0.25) < 1e-3


def test_aud02_edge_clipping():
    img = canvas(); b = label(img, (980, 300), "Clipped label")
    assert b.bbox[2] > 1024
    r = AuditGate.verify(img, [b], [])
    assert not r.passed and "EDGE_CLIPPING" in r.rejection_reason


def test_aud03_low_contrast():
    img = canvas(); b = label(img, (300, 300), "Light gray text", fill="#CCCCCC")
    r = AuditGate.verify(img, [b], [])
    assert not r.passed and "LOW_CONTRAST" in r.rejection_reason
    assert r.layer2_readability["min_contrast_ratio"] < 3.0


def test_aud04_text_too_small():
    img = canvas(); b = label(img, (300, 300), "tiny 4px text", px=4)
    r = AuditGate.verify(img, [b], [])
    assert not r.passed and "TEXT_TOO_SMALL" in r.rejection_reason
    assert r.layer2_readability["min_scaled_text_px"] == 3.0


def test_aud05_target_occluded():
    img = canvas(); d = ImageDraw.Draw(img)
    d.rectangle([200, 200, 300, 300], fill="#2563EB"); d.rectangle([200, 200, 250, 300], fill="#92400E")
    boxes = [Box("target", "object", [200, 200, 300, 300], z=1), Box("occ", "occluder", [200, 200, 250, 300], z=2)]
    r = AuditGate.verify(img, boxes, ["target"])
    assert not r.passed and "TARGET_OCCLUDED" in r.rejection_reason
    assert abs(r.layer3_visibility["min_target_visible_ratio"] - 0.5) < 0.02


def test_aud05_below_target_does_not_occlude():
    img = canvas()
    boxes = [Box("target", "object", [200, 200, 300, 300], z=2), Box("under", "occluder", [200, 200, 300, 300], z=1)]
    assert AuditGate.verify(img, boxes, ["target"]).passed


def test_aud06_clean_render_accepted():
    img = canvas(); d = ImageDraw.Draw(img)
    a = label(img, (100, 100), "Revenue", tid="a"); b = label(img, (500, 400), "Costs", tid="b")
    d.rectangle([600, 100, 700, 200], fill="#16A34A")
    r = AuditGate.verify(img, [a, b, Box("bar", "object", [600, 100, 700, 200], z=1)], ["bar"])
    assert r.passed and r.rejection_reason is None
    assert r.layer1_geometry["passed"] and r.layer2_readability["passed"] and r.layer3_visibility["passed"]


def test_aud06_real_generator_render_accepted(gens):
    sc = gens["chart"].build_scene(make_rng(0), "easy")
    img, boxes = gens["chart"].render(sc)
    r = AuditGate.verify(img, boxes, [t["id"] for t in sc["evidence"]["target_entities"]])
    assert r.passed, r.rejection_reason
