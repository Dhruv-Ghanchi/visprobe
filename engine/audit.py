"""3-Layer Pre-Inference Audit Gate.

L1 geometry  : every text box >= 4px inside canvas, zero pairwise overlap between text labels.
L2 readability: glyph height after downscale to the VLM input size (768px max edge) >= 7px,
               WCAG contrast measured on the actual rendered pixels >= 3.0:1.
L3 visibility: every target entity referenced by the ground truth keeps >= 65% visible area
               after subtracting opaque boxes stacked above it (z-order).
All layers always run (so the evidence is complete); `failed_layer` = first failing layer (for the funnel).
"""
from __future__ import annotations
from typing import Iterable, List, Optional
import numpy as np
from .schemas import AuditResult, Violation

EDGE_MARGIN = 4
TARGET_EDGE = 768
MIN_TEXT_PX = 7.0
MIN_CONTRAST = 3.0
MIN_VISIBLE = 0.65


def _b(x):
    return x if isinstance(x, dict) else x.to_dict()


def _lum(rgb: np.ndarray) -> np.ndarray:
    c = rgb.astype(np.float64) / 255.0
    c = np.where(c <= 0.03928, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * c[..., 0] + 0.7152 * c[..., 1] + 0.0722 * c[..., 2]


def contrast_in_box(L: np.ndarray, bbox) -> Optional[float]:
    h, w = L.shape[:2]
    x1, y1, x2, y2 = [int(round(v)) for v in bbox]
    x1, y1, x2, y2 = max(x1, 0), max(y1, 0), min(x2, w), min(y2, h)
    if x2 - x1 < 2 or y2 - y1 < 2:
        return None
    inner = L[y1:y2, x1:x2]
    ox1, oy1, ox2, oy2 = max(x1 - 3, 0), max(y1 - 3, 0), min(x2 + 3, w), min(y2 + 3, h)
    ring = np.concatenate([L[oy1:y1, ox1:ox2].ravel(), L[y2:oy2, ox1:ox2].ravel(),
                           L[y1:y2, ox1:x1].ravel(), L[y1:y2, x2:ox2].ravel(),
                           inner[0, :], inner[-1, :], inner[:, 0], inner[:, -1]])
    bg = float(np.median(ring))
    fg = float(inner.ravel()[np.argmax(np.abs(inner.ravel() - bg))])
    hi, lo = max(fg, bg), min(fg, bg)
    return (hi + 0.05) / (lo + 0.05)


def _inter(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if (w > 0.5 and h > 0.5) else 0.0


def _area(a):
    return max(a[2] - a[0], 0) * max(a[3] - a[1], 0)


class AuditGate:
    @staticmethod
    def verify(image, boxes: Iterable, target_ids: List[str], canvas=(1024, 768)) -> AuditResult:
        W, H = canvas
        boxes = [_b(b) for b in boxes]
        texts = [b for b in boxes if b["kind"] == "text"]
        viol: List[Violation] = []

        # ---------- Layer 1: geometry & clipping
        min_margin, clipped = 1e9, []
        for t in texts:
            x1, y1, x2, y2 = t["bbox"]
            m = min(x1, y1, W - x2, H - y2)
            min_margin = min(min_margin, m)
            if m < EDGE_MARGIN:
                clipped.append(t["bbox"])
        max_iou, overlaps = 0.0, []
        for i in range(len(texts)):
            for j in range(i + 1, len(texts)):
                a, b = texts[i]["bbox"], texts[j]["bbox"]
                inter = _inter(a, b)
                if inter > 0:
                    iou = inter / (_area(a) + _area(b) - inter)
                    max_iou = max(max_iou, iou)
                    overlaps += [a, b]
        if clipped:
            viol.append(Violation(code="EDGE_CLIPPING", detail=f"{len(clipped)} label(s) within {EDGE_MARGIN}px of / beyond canvas edge", bboxes=clipped))
        if overlaps:
            viol.append(Violation(code="LABEL_OVERLAP", detail=f"max label IoU {max_iou:.3f}", bboxes=overlaps))
        l1 = dict(passed=not clipped and not overlaps, max_label_iou=round(max_iou, 4),
                  min_edge_margin_px=round(min_margin if texts else 0, 1), n_text_boxes=len(texts))

        # ---------- Layer 2: resolution-aware readability
        scale = TARGET_EDGE / max(W, H)
        L = _lum(np.asarray(image.convert("RGB")))
        min_px, small, min_cr, low = 1e9, [], 1e9, []
        for t in texts:
            if t.get("font_px"):
                px = t["font_px"] * scale
                min_px = min(min_px, px)
                if px < MIN_TEXT_PX:
                    small.append(t["bbox"])
            cr = contrast_in_box(L, t["bbox"])
            if cr is not None:
                min_cr = min(min_cr, cr)
                if cr < MIN_CONTRAST:
                    low.append(t["bbox"])
        if small:
            viol.append(Violation(code="TEXT_TOO_SMALL", detail=f"min glyph {min_px:.1f}px at {TARGET_EDGE}px", bboxes=small))
        if low:
            viol.append(Violation(code="LOW_CONTRAST", detail=f"min contrast {min_cr:.2f}:1", bboxes=low))
        l2 = dict(passed=not small and not low, min_scaled_text_px=round(min_px, 2) if min_px < 1e9 else None,
                  min_contrast_ratio=round(min_cr, 2) if min_cr < 1e9 else None, scale=round(scale, 4))

        # ---------- Layer 3: z-order occlusion
        by_id = {b["id"]: b for b in boxes}
        min_vis, occ = 1.0, []
        for tid in target_ids:
            t = by_id.get(tid)
            if t is None:
                continue
            x1, y1, x2, y2 = [int(round(v)) for v in t["bbox"]]
            if x2 <= x1 or y2 <= y1:
                continue
            mask = np.ones((y2 - y1, x2 - x1), bool)
            # part outside the canvas is invisible
            mask[:, : max(0, -x1)] = False; mask[: max(0, -y1), :] = False
            if x2 > W: mask[:, W - x1:] = False
            if y2 > H: mask[H - y1:, :] = False
            for o in boxes:
                if o["id"] == tid or not o.get("opaque", True) or o["kind"] == "text" or o.get("z", 0) <= t.get("z", 0):
                    continue
                ox1, oy1, ox2, oy2 = [int(round(v)) for v in o["bbox"]]
                ix1, iy1, ix2, iy2 = max(ox1, x1), max(oy1, y1), min(ox2, x2), min(oy2, y2)
                if ix2 > ix1 and iy2 > iy1:
                    mask[iy1 - y1:iy2 - y1, ix1 - x1:ix2 - x1] = False
            vis = float(mask.mean())
            min_vis = min(min_vis, vis)
            if vis < MIN_VISIBLE:
                occ.append(t["bbox"])
        if occ:
            viol.append(Violation(code="TARGET_OCCLUDED", detail=f"min target visibility {min_vis:.0%}", bboxes=occ))
        l3 = dict(passed=not occ, min_target_visible_ratio=round(min_vis, 3), n_targets=len(target_ids))

        failed = [i + 1 for i, l in enumerate((l1, l2, l3)) if not l["passed"]]
        res = AuditResult(passed=not failed, layer1_geometry=l1, layer2_readability=l2, layer3_visibility=l3,
                          rejection_reason=";".join(v.code for v in viol) or None, violations=viol,
                          failed_layer=failed[0] if failed else None)
        return res
