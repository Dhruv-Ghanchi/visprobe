"""Domain B - synthetic invoices rendered HTML->PNG with Playwright/Chromium.

Determinism: fixed 1024x768 viewport, device_scale_factor=1, bundled local DejaVu font (no web fonts / network).
Money is computed with decimal.Decimal + ROUND_HALF_UP (no float drift). Unanswerable tasks draw an explicit
hatched [REDACTED] box over the queried field.
"""
from __future__ import annotations
import os, shutil, tempfile, threading
from decimal import Decimal, ROUND_HALF_UP
from html import escape
from io import BytesIO
from PIL import Image
from ..base import BaseGenerator, Box, W, H, FONT_PATH, FONT_BOLD, pick, clone

CATALOG = [("Steel Bolts M8", "Hardware"), ("Hex Nuts M8", "Hardware"), ("Hinge Set 75mm", "Hardware"),
           ("Anchor Plugs", "Hardware"), ("Cable Ties 200mm", "Electrical"), ("LED Panel 40W", "Electrical"),
           ("Copper Wire 2.5mm", "Electrical"), ("MCB Switch 16A", "Electrical"), ("Bubble Wrap Roll", "Packaging"),
           ("Carton Box L", "Packaging"), ("Packing Tape", "Packaging"), ("Stretch Film", "Packaging"),
           ("Safety Gloves", "Safety"), ("Hard Hat", "Safety"), ("Hi-Vis Vest", "Safety"), ("Ear Plugs (box)", "Safety"),
           ("A4 Paper Ream", "Office"), ("Toner Cartridge", "Office"), ("Label Printer Roll", "Office"), ("Whiteboard Marker", "Office")]
VENDORS = ["Northwind Industrial Supply", "Kestrel Trade Co.", "Bluegate Logistics Ltd", "Orion Parts & Tools"]
CUSTOMERS = ["Acme Fabrication", "Harbor Retail Group", "Summit Facilities", "Lumen Labs"]
CUR = ["$", "€", "£"]
Q = Decimal("0.01")


def money(d: Decimal, cur):
    return f"{cur}{d:,.2f}"


def _d(x) -> Decimal:
    return Decimal(str(x)).quantize(Q, rounding=ROUND_HALF_UP)


_TL = threading.local()


def _browser():
    """One Chromium per thread, shared by every DocumentGenerator in that thread (Playwright sync API is per-thread)."""
    if getattr(_TL, "refs", 0) == 0:
        from playwright.sync_api import sync_playwright
        _TL.pw = sync_playwright().start()
        _TL.browser = _TL.pw.chromium.launch(args=["--font-render-hinting=none", "--disable-gpu"])
    _TL.refs = getattr(_TL, "refs", 0) + 1
    return _TL.browser


def _release():
    _TL.refs -= 1
    if _TL.refs == 0:
        _TL.browser.close(); _TL.pw.stop()


class DocumentGenerator(BaseGenerator):
    domain = "document"

    def __init__(self):
        self._ctx = self._page = None
        self._dir = None

    # ------------------------------------------------------------------ scene
    def build_scene(self, rng, difficulty, unanswerable=False):
        n = {"easy": int(rng.integers(3, 5)), "medium": int(rng.integers(5, 9)), "hard": int(rng.integers(10, 15))}[difficulty]
        idx = rng.permutation(len(CATALOG))[:n]
        items = [dict(name=CATALOG[i][0], cat=CATALOG[i][1], qty=int(rng.integers(1, 60)),
                      price=str(_d(rng.uniform(0.5, 180)))) for i in idx]
        font = {"easy": 15, "medium": 13, "hard": int(pick(rng, [9, 10, 11, 11, 12, 12]))}[difficulty]
        sc = dict(domain="document", difficulty=difficulty, items=items, font=font, cur=pick(rng, CUR),
                  vendor=pick(rng, VENDORS), customer=pick(rng, CUSTOMERS), tax_rate=str(pick(rng, ["5.0", "7.5", "8.25", "10.0", "12.0"])),
                  invoice_no=f"INV-{int(rng.integers(10000, 99999))}", date=f"2026-{int(rng.integers(1, 13)):02d}-{int(rng.integers(1, 28)):02d}",
                  po=f"PO-{int(rng.integers(100000, 999999))}", account=f"AC-{int(rng.integers(1000, 9999))}",
                  watermark=difficulty == "hard" or (difficulty == "medium" and rng.random() < 0.5),
                  badge=pick(rng, ["PAID", "OVERDUE", "DUE"]), merged_header=difficulty == "hard",
                  faint_footer=difficulty == "hard" and rng.random() < 0.1, redact=None)
        if unanswerable:
            sc["redact"] = "po"
            sc["task_type"] = "read_redacted"
        elif difficulty == "easy":
            sc["task_type"] = pick(rng, ["total", "read_qty"])
        elif difficulty == "medium":
            sc["task_type"] = pick(rng, ["line_sum", "qty_sum"])
        else:
            cats = [c for c in {i["cat"] for i in items} if sum(i["cat"] == c for i in items) >= 2]
            sc["task_type"] = "category_sum" if cats else "line_sum"
            sc["q_cat"] = sorted(cats)[int(rng.integers(len(cats)))] if cats else None
        k = 2 if sc["task_type"] in ("line_sum", "qty_sum") else 1
        sc["q_items"] = [int(i) for i in rng.choice(n, k, replace=False)]
        return self._question(sc)

    @staticmethod
    def compute(sc):
        lines = [_d(Decimal(i["price"]) * i["qty"]) for i in sc["items"]]
        sub = sum(lines, Decimal("0.00"))
        tax = _d(sub * Decimal(sc["tax_rate"]) / 100)
        return lines, sub, tax, sub + tax

    def _question(self, sc):
        lines, sub, tax, total = self.compute(sc)
        it, tt, cur = sc["items"], sc["task_type"], sc["cur"]
        f = lambda d: f"{d:.2f}"
        if tt == "read_redacted":
            return self.finalize(sc, task_type=tt, answer_type="exact_string", gt="UNANSWERABLE",
                                 question="What is the PO Number printed on this invoice?",
                                 perception_prompt="Read the PO Number field exactly. Respond in JSON: {\"PO Number\": string}.",
                                 perception_values={"PO Number": "UNANSWERABLE"})
        if tt == "total":
            tg = [dict(id="subtotal", label="Subtotal", value=float(sub)), dict(id="tax", label="Tax", value=float(tax))]
            return self.finalize(sc, task_type=tt, answer_type="numeric", gt=f(total), tolerance=0.01,
                                 question="What is the Total amount due on this invoice (Subtotal plus Tax)?", targets=tg,
                                 perception_prompt="Read the Subtotal and Tax amounts. Respond in JSON: {\"Subtotal\": number, \"Tax\": number}.",
                                 perception_values={"Subtotal": float(sub), "Tax": float(tax)},
                                 reasoning_prompt=f"Given Subtotal = {f(sub)} and Tax = {f(tax)}, what is the Total amount due?")
        if tt == "read_qty":
            i = sc["q_items"][0]; nm = it[i]["name"]
            return self.finalize(sc, task_type=tt, answer_type="numeric", gt=str(it[i]["qty"]), tolerance=0.0,
                                 question=f"What quantity of '{nm}' was ordered?",
                                 targets=[dict(id=f"qty:{i}", label=nm, value=it[i]["qty"])],
                                 perception_prompt=f"Read the Qty cell of the row '{nm}'. Respond in JSON: {{\"{nm}\": number}}.",
                                 perception_values={nm: it[i]["qty"]},
                                 reasoning_prompt=f"Given the Qty for '{nm}' is {it[i]['qty']}, what quantity was ordered?")
        if tt in ("line_sum", "qty_sum"):
            a, b = sc["q_items"]; na, nb = it[a]["name"], it[b]["name"]
            if tt == "line_sum":
                va, vb, gt, key = lines[a], lines[b], f(lines[a] + lines[b]), "line"
            else:
                va, vb, gt, key = it[a]["qty"], it[b]["qty"], str(it[a]["qty"] + it[b]["qty"]), "qty"
            num = (lambda v: float(v)) if tt == "line_sum" else int
            return self.finalize(sc, task_type=tt, answer_type="numeric", gt=gt, tolerance=0.01 if tt == "line_sum" else 0.0,
                                 question=f"What is the combined {'Line Total' if key == 'line' else 'Qty'} of '{na}' and '{nb}'?",
                                 targets=[dict(id=f"{key}:{a}", label=na, value=num(va)), dict(id=f"{key}:{b}", label=nb, value=num(vb))],
                                 perception_prompt=f"Read the {'Line Total' if key == 'line' else 'Qty'} cells of rows '{na}' and '{nb}'. Respond in JSON: {{\"{na}\": number, \"{nb}\": number}}.",
                                 perception_values={na: num(va), nb: num(vb)},
                                 reasoning_prompt=f"Given '{na}' = {va} and '{nb}' = {vb}, what is their sum?")
        # category_sum
        c = sc["q_cat"]
        rows = [i for i, x in enumerate(it) if x["cat"] == c]
        pv = {it[i]["name"]: float(lines[i]) for i in rows}
        return self.finalize(sc, task_type="category_sum", answer_type="numeric", gt=f(sum((lines[i] for i in rows), Decimal("0.00"))), tolerance=0.01,
                             question=f"What is the sum of the Line Total amounts for all items in the '{c}' category?",
                             targets=[dict(id=f"line:{i}", label=it[i]["name"], value=float(lines[i])) for i in rows],
                             perception_prompt=f"List the Line Total of every row whose Category is '{c}'. Respond in JSON mapping item name to number.",
                             perception_values=pv,
                             reasoning_prompt=f"Given these line totals for category '{c}': {pv}, what is their sum?")

    def mutate(self, scene, rng):
        sc = clone(scene)
        tt = sc["task_type"]
        if tt == "category_sum":
            i = [k for k, x in enumerate(sc["items"]) if x["cat"] == sc["q_cat"]][0]
        elif tt == "total":
            i = int(rng.integers(len(sc["items"])))
        else:
            i = sc["q_items"][0]
        old = sc["items"][i]["qty"]
        new = old + int(rng.integers(3, 15)) if old < 40 else old - int(rng.integers(3, 15))
        sc["items"][i]["qty"] = new
        out = self._question(sc)
        out["mutation"] = f"Qty of '{sc['items'][i]['name']}' changed {old} -> {new}"
        return out

    # ------------------------------------------------------------------ html
    def html(self, sc):
        lines, sub, tax, total = self.compute(sc)
        f, cur = sc["font"], sc["cur"]
        e = lambda i, t, kind="text", extra="": f'<span data-entity-id="{i}" data-kind="{kind}" {extra}>{escape(str(t))}</span>'
        rows = []
        for i, it in enumerate(sc["items"]):
            rows.append(f"<tr><td>{e(f'item:{i}', it['name'])}</td><td>{e(f'cat:{i}', it['cat'])}</td>"
                        f"<td class=r>{e(f'qty:{i}', it['qty'])}</td><td class=r>{e(f'price:{i}', money(Decimal(it['price']), cur))}</td>"
                        f"<td class=r>{e(f'line:{i}', money(lines[i], cur))}</td></tr>")
        po = (f'<div class="redact" data-entity-id="redaction" data-kind="occluder" data-z="5"><span data-entity-id="redact_txt" data-kind="text">[REDACTED]</span></div>'
              if sc["redact"] == "po" else e("field:po", sc["po"]))
        head = ('<tr><th rowspan=2>{}</th><th rowspan=2>{}</th><th rowspan=2>{}</th><th colspan=2 class=c>{}</th></tr><tr><th class=r>{}</th><th class=r>{}</th></tr>'
                if sc["merged_header"] else '<tr><th>{}</th><th>{}</th><th class=r>{}</th><th class=r>{}</th><th class=r>{}</th></tr>')
        labels = ["Item", "Category", "Qty", "Pricing", "Unit Price", "Line Total"] if sc["merged_header"] else ["Item", "Category", "Qty", "Unit Price", "Line Total"]
        head = head.format(*[e(f"h:{k}", l) for k, l in enumerate(labels)])
        badge_c = {"PAID": "#166534", "OVERDUE": "#991B1B", "DUE": "#1E3A8A"}[sc["badge"]]
        wm = '<div class="wm" data-entity-id="watermark" data-kind="decor" data-opaque="0">DRAFT</div>' if sc["watermark"] else ""
        pad = 8 if f <= 11 else 10
        return f"""<!doctype html><html><head><meta charset="utf-8"><style>
@font-face{{font-family:VP;src:url('DejaVuSans.ttf')}}@font-face{{font-family:VP;font-weight:bold;src:url('DejaVuSans-Bold.ttf')}}
*{{box-sizing:border-box;margin:0}}html,body{{width:{W}px;height:{H}px;overflow:hidden;background:#fff}}
body{{font-family:VP;font-size:{f}px;color:#111827;padding:26px 34px;position:relative}}
.top{{display:flex;justify-content:space-between;align-items:flex-start}}.vendor{{font-size:{f+8}px;font-weight:bold}}
.small{{font-size:{max(f - 1, 10)}px;color:#374151;margin-top:4px}}.inv{{font-size:{f+12}px;font-weight:bold;color:#1E293B;text-align:right}}
.badge{{display:inline-block;background:{badge_c};color:#fff;padding:2px 8px;border-radius:3px;font-size:{f}px;font-weight:bold;margin-top:4px}}
.fields{{display:grid;grid-template-columns:repeat(3,auto);gap:4px 26px;margin:14px 0 12px;justify-content:start}}.k{{color:#374151}}
table{{width:100%;border-collapse:collapse}}th{{background:#1E293B;color:#fff;text-align:left;padding:{pad // 2}px {pad}px;font-weight:bold}}
td{{padding:{pad // 2}px {pad}px;border-bottom:1px solid #E5E7EB}}tr:nth-child(even) td{{background:#F8FAFC}}.r{{text-align:right}}.c{{text-align:center}}
.tot{{margin-left:auto;width:330px;margin-top:10px}}.tot div{{display:flex;justify-content:space-between;padding:2px 0}}.grand{{font-weight:bold;border-top:2px solid #111827}}
.redact{{display:inline-block;background:repeating-linear-gradient(45deg,#000 0 6px,#1f2937 6px 12px);color:#fff;padding:1px 10px;font-weight:bold}}
.wm{{position:absolute;left:300px;top:300px;font-size:150px;font-weight:bold;color:rgba(220,38,38,.07);transform:rotate(-25deg);pointer-events:none}}
.foot{{position:absolute;bottom:18px;left:34px;font-size:{max(f - 1, 10)}px;color:{'#A3A9B5' if sc['faint_footer'] else '#4B5563'}}}
</style></head><body>{wm}
<div class=top><div><div class=vendor>{e('vendor', sc['vendor'])}</div><div class=small>{e('addr', '42 Dockside Road, Unit 7')}</div></div>
<div style="text-align:right"><div class=inv>{e('inv_title', 'INVOICE')}</div><div class=badge>{e('badge', sc['badge'])}</div></div></div>
<div class=fields><div><span class=k>{e('k:inv', 'Invoice #:')}</span> {e('field:inv', sc['invoice_no'])}</div>
<div><span class=k>{e('k:date', 'Date:')}</span> {e('field:date', sc['date'])}</div><div><span class=k>{e('k:cust', 'Bill To:')}</span> {e('field:cust', sc['customer'])}</div>
<div><span class=k>{e('k:po', 'PO Number:')}</span> {po}</div><div><span class=k>{e('k:acct', 'Account:')}</span> {e('field:acct', sc['account'])}</div>
<div><span class=k>{e('k:tax', 'Tax Rate:')}</span> {e('field:tax', sc['tax_rate'] + '%')}</div></div>
<table><thead>{head}</thead><tbody>{''.join(rows)}</tbody></table>
<div class=tot><div><span>{e('l:sub', 'Subtotal')}</span>{e('subtotal', money(sub, cur))}</div>
<div><span>{e('l:tax', 'Tax (' + sc['tax_rate'] + '%)')}</span>{e('tax', money(tax, cur))}</div>
<div class=grand><span>{e('l:total', 'Total Due')}</span>{e('total', money(total, cur))}</div></div>
<div class=foot>{e('footer', 'Payment terms: Net 30. Thank you for your business.')}</div></body></html>"""

    # ------------------------------------------------------------------ render
    def _ensure(self):
        if self._page is None:
            self._dir = tempfile.mkdtemp(prefix="vp_doc_")
            shutil.copy(FONT_PATH, self._dir); shutil.copy(FONT_BOLD, self._dir)
            self._ctx = _browser().new_context(viewport={"width": W, "height": H}, device_scale_factor=1)
            self._page = self._ctx.new_page()
        return self._page

    def render(self, sc):
        page = self._ensure()
        path = os.path.join(self._dir, "doc.html")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(self.html(sc))
        page.goto("file://" + path)
        page.evaluate("document.fonts.ready.then(()=>true)")
        raw = page.evaluate("""() => Array.from(document.querySelectorAll('[data-entity-id]')).map(e => {
            const r = e.getBoundingClientRect(); const cs = getComputedStyle(e);
            return {id: e.dataset.entityId, kind: e.dataset.kind || 'text', bbox: [r.left, r.top, r.right, r.bottom],
                    font_px: e.dataset.kind === 'text' ? parseFloat(cs.fontSize) : null, label: e.textContent.trim().slice(0, 60),
                    z: parseInt(e.dataset.z || '0'), opaque: e.dataset.opaque !== '0'}; })""")
        png = page.screenshot(type="png", full_page=False)
        img = Image.open(BytesIO(png)).convert("RGB")
        boxes = [Box(**b) for b in raw]
        return img, boxes

    def close(self):
        if self._page is None:
            return
        try:
            self._ctx.close()
            _release()
        finally:
            self._ctx = self._page = None
            shutil.rmtree(self._dir, ignore_errors=True)
