"""Domain A - dense financial charts (matplotlib, Agg, 1024x768).

Edge cases handled: negative bar labels drawn below the bar (va='top'); dual-axis spines/ticks/labels colour-coded
to their series; extremum questions keep >= 8% axis-range gap to the runner-up; counterfactual promotion beats
the old maximum by >= 12% of the axis range.
"""
from __future__ import annotations
import numpy as np
from PIL import Image
from ..base import BaseGenerator, Box, W, H, pick, r1, clone

PALETTE = ["#2563EB", "#EA580C", "#16A34A", "#9333EA", "#DB2777", "#0891B2"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug"]
REGIONS = ["North", "South", "East", "West", "Central", "Metro"]
PRODUCTS = ["Alpha", "Bravo", "Cobalt", "Delta", "Ember", "Falcon"]
SERIES = ["Revenue", "Costs", "Online", "Retail", "Exports", "Services"]
METRICS = [("Revenue", "$K"), ("Units Shipped", "K units"), ("Net Margin", "$K"), ("Bookings", "$K")]


def _fmt(v):
    return f"{v:.1f}"


class ChartGenerator(BaseGenerator):
    domain = "chart"

    # ------------------------------------------------------------------ scene (pure python, GT first)
    def build_scene(self, rng, difficulty, unanswerable=False):
        metric, unit = pick(rng, METRICS)
        dims = [("Month", MONTHS), ("Region", REGIONS), ("Product", PRODUCTS)]
        dim, pool = pick(rng, dims)
        sc = dict(domain="chart", difficulty=difficulty, metric=metric, unit=unit, dim=dim,
                  rotate=0, annot_fs=10, tick_fs=11, missing=None)
        if difficulty == "hard" and not unanswerable and rng.random() < 0.5:
            return self._dual(sc, rng)
        if difficulty == "easy":
            sc.update(kind="bar", nser=1, ncat=int(rng.integers(4, 7)), lo=20, hi=95)
        elif difficulty == "medium":
            sc.update(kind="grouped", nser=int(rng.integers(2, 4)), ncat=int(rng.integers(4, 6)), lo=15, hi=95, annot_fs=9)
        else:
            sc.update(kind="grouped", nser=int(rng.integers(3, 5)), ncat=int(rng.integers(5, 7)), lo=-45, hi=95,
                      rotate=30, annot_fs=7.5, tick_fs=10)
        start = int(rng.integers(0, len(pool) - sc["ncat"] + 1))
        cats = pool[start:start + sc["ncat"]]
        names = list(rng.permutation(SERIES)[: sc["nser"]]) if sc["nser"] > 1 else [metric]
        series = []
        for i, n in enumerate(names):
            vals = [r1(rng.uniform(sc["lo"], sc["hi"])) for _ in cats]
            series.append(dict(name=str(n), color=PALETTE[i], values=vals, axis="left"))
        if sc["lo"] < 0 and not any(v < 0 for s in series for v in s["values"]):
            series[0]["values"][int(rng.integers(len(cats)))] = r1(rng.uniform(-40, -8))
        sc.update(categories=list(cats), series=series,
                  title=f"{metric} by {dim} ({unit})" if sc["nser"] == 1 else f"{metric} by {dim} and Channel ({unit})")

        if unanswerable:
            mi = int(rng.integers(1, len(cats) - 1))           # interior category silently absent from the chart
            sc["missing"] = cats[mi]
            s = pick(rng, series)
            lab = cats[mi] if sc["nser"] == 1 else f"{s['name']} in {cats[mi]}"
            return self.finalize(sc, task_type="read_missing", answer_type="numeric", gt="UNANSWERABLE", tolerance=0.01,
                                 question=f"What is the exact value of {lab} shown in the chart?",
                                 perception_prompt=f"Read the exact value of {lab}. Respond in JSON: {{\"{lab}\": number}}.",
                                 perception_values={lab: "UNANSWERABLE"})
        if difficulty == "easy":
            return self._extremum(sc) if rng.random() < 0.5 else self._read(sc, rng)
        return self._diff(sc, rng, op="diff" if (difficulty == "hard" or rng.random() < 0.5) else "sum")

    def _label(self, sc, si, ci):
        c = sc["categories"][ci]
        return c if sc["nser"] == 1 else f"{sc['series'][si]['name']} ({c})"

    def _ylim(self, sc):
        vals = [v for s in sc["series"] for v in s["values"]]
        hi = max(vals) * (1.25 if sc["rotate"] else 1.15)
        lo = min(0.0, min(vals) * 1.35)
        return lo, hi

    def _extremum(self, sc):
        v = sc["series"][0]["values"]
        order = np.argsort(v)[::-1]
        top, sec = int(order[0]), int(order[1])
        while v[top] - v[sec] < 0.08 * (self._ylim(sc)[1] - self._ylim(sc)[0]):   # tie-breaking guarantee
            v[top] = r1(v[top] + 1.0)
        cats = sc["categories"]
        pv = {c: v[i] for i, c in enumerate(cats)}
        return self.finalize(sc, task_type="extremum", answer_type="choice", gt=cats[top], options=list(cats),
                             question=f"Which {sc['dim'].lower()} has the highest {sc['metric']} value?",
                             targets=[dict(id=f"bar:0:{i}", label=c, value=v[i]) for i, c in enumerate(cats)],
                             perception_prompt="Read the value label of every bar. Respond in JSON mapping each "
                                               f"{sc['dim'].lower()} to its number, e.g. {{\"{cats[0]}\": 12.3}}.",
                             perception_values=pv,
                             reasoning_prompt=f"Given these values: {pv}. Which {sc['dim'].lower()} has the highest value? Answer with the name only.")

    def _read(self, sc, rng):
        ci = int(rng.integers(len(sc["categories"])))
        lab, val = sc["categories"][ci], sc["series"][0]["values"][ci]
        sc["q_targets"] = [[0, ci]]
        return self.finalize(sc, task_type="read", answer_type="numeric", gt=_fmt(val), tolerance=0.01,
                             question=f"What is the exact {sc['metric']} value for {lab}?",
                             targets=[dict(id=f"bar:0:{ci}", label=lab, value=val)],
                             perception_prompt=f"Read the exact value label for {lab}. Respond in JSON: {{\"{lab}\": number}}.",
                             perception_values={lab: val},
                             reasoning_prompt=f"Given {lab} = {_fmt(val)}, what is the {sc['metric']} value for {lab}?")

    def _diff(self, sc, rng, op):
        n = len(sc["categories"]) * sc["nser"]
        a, b = rng.choice(n, 2, replace=False)
        pa, pb = (int(a) % sc["nser"], int(a) // sc["nser"]), (int(b) % sc["nser"], int(b) // sc["nser"])
        va, vb = sc["series"][pa[0]]["values"][pa[1]], sc["series"][pb[0]]["values"][pb[1]]
        if op == "diff" and va < vb:
            pa, pb, va, vb = pb, pa, vb, va
        sc["q_targets"] = [list(pa), list(pb)]
        sc["op"] = op
        return self._diff_finalize(sc)

    def _diff_finalize(self, sc):
        (sa, ca), (sb, cb) = sc["q_targets"]
        la, lb = self._label(sc, sa, ca), self._label(sc, sb, cb)
        va, vb = sc["series"][sa]["values"][ca], sc["series"][sb]["values"][cb]
        if sc["op"] == "diff":
            gt, q = r1(va - vb), f"By how much does {la} exceed {lb}? Give the exact difference."
            rq = f"Given {la} = {_fmt(va)} and {lb} = {_fmt(vb)}, by how much does {la} exceed {lb}?"
        else:
            gt, q = r1(va + vb), f"What is the combined total of {la} and {lb}?"
            rq = f"Given {la} = {_fmt(va)} and {lb} = {_fmt(vb)}, what is their combined total?"
        return self.finalize(sc, task_type=sc["op"], answer_type="numeric", gt=_fmt(gt), tolerance=0.01, question=q,
                             targets=[dict(id=f"bar:{sa}:{ca}", label=la, value=va), dict(id=f"bar:{sb}:{cb}", label=lb, value=vb)],
                             perception_prompt=f"Read the exact value labels for '{la}' and '{lb}'. Respond in JSON: {{\"{la}\": number, \"{lb}\": number}}.",
                             perception_values={la: va, lb: vb}, reasoning_prompt=rq)

    def _dual(self, sc, rng):
        n = int(rng.integers(6, 9))
        cats = MONTHS[:n]
        left = [r1(rng.uniform(150, 900)) for _ in cats]
        right = [r1(rng.uniform(2, 30)) for _ in cats]
        sc.update(kind="dual", nser=2, ncat=n, categories=cats, annot_fs=8, tick_fs=10, dim="Month",
                  title="Orders (left axis, units) vs Return Rate (right axis, %)",
                  series=[dict(name="Orders", color=PALETTE[0], values=left, axis="left"),
                          dict(name="Return Rate %", color=PALETTE[1], values=right, axis="right")])
        i, j = (int(x) for x in rng.choice(n, 2, replace=False))
        if right[i] < right[j]:
            i, j = j, i
        sc["q_targets"], sc["op"] = [[1, i], [1, j]], "diff"
        sc = self._diff_finalize(sc)
        sc["task_type"] = "dual_axis_diff"
        for t in sc["evidence"]["target_entities"]:
            t["id"] = t["id"].replace("bar:", "pt:")
        return sc

    def _label_dual(self, sc, si, ci):
        return f"{sc['series'][si]['name']} ({sc['categories'][ci]})"

    # ------------------------------------------------------------------ counterfactual (single parameter)
    def mutate(self, scene, rng):
        sc = clone(scene)
        tt = sc["task_type"]
        if tt == "extremum":
            v = sc["series"][0]["values"]
            order = list(np.argsort(v)[::-1])
            top, prom = int(order[0]), int(order[1])
            old = v[top]
            v[prom] = r1(old + 1)
            while v[prom] - old < 0.12 * (self._ylim(sc)[1] - self._ylim(sc)[0]):   # beat old max by >= 12% range
                v[prom] = r1(v[prom] + 1.0)
            sc["mutation"] = f"{sc['categories'][prom]} raised from {scene['series'][0]['values'][prom]} to {v[prom]}"
            return self._extremum(sc)
        (sa, ca) = sc["q_targets"][0]
        old = sc["series"][sa]["values"][ca]
        if sc["kind"] == "dual":
            vals = sc["series"][sa]["values"]; lo, hi = min(vals), max(vals)
        else:
            lo, hi = self._ylim(sc)
        delta = r1((hi - lo) * rng.uniform(0.15, 0.25))
        if tt == "read":
            new = r1(old - delta if old - delta > 5 else old + delta)
        else:
            new = r1(old + delta)
        sc["series"][sa]["values"][ca] = new
        sc["mutation"] = f"{self._label(sc, sa, ca) if sc['kind'] != 'dual' else self._label_dual(sc, sa, ca)} changed {old} -> {new}"
        if tt == "read":
            sc2 = self._read_fixed(sc, ca)
        else:
            sc2 = self._diff_finalize(sc)
            if tt == "dual_axis_diff":
                sc2["task_type"] = tt
                for t in sc2["evidence"]["target_entities"]:
                    t["id"] = t["id"].replace("bar:", "pt:")
        sc2["mutation"] = sc["mutation"]
        return sc2

    def _read_fixed(self, sc, ci):
        lab, val = sc["categories"][ci], sc["series"][0]["values"][ci]
        return self.finalize(sc, task_type="read", answer_type="numeric", gt=_fmt(val), tolerance=0.01,
                             question=f"What is the exact {sc['metric']} value for {lab}?",
                             targets=[dict(id=f"bar:0:{ci}", label=lab, value=val)],
                             perception_prompt=f"Read the exact value label for {lab}. Respond in JSON: {{\"{lab}\": number}}.",
                             perception_values={lab: val},
                             reasoning_prompt=f"Given {lab} = {_fmt(val)}, what is the {sc['metric']} value for {lab}?")

    # ------------------------------------------------------------------ render
    def render(self, sc):
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        fig = Figure(figsize=(W / 100, H / 100), dpi=100, facecolor="white")
        canvas = FigureCanvasAgg(fig)
        dual = sc["kind"] == "dual"
        fig.subplots_adjust(left=0.09, right=0.90 if dual else 0.97, top=0.85,
                            bottom=0.16 if sc["rotate"] else 0.12)
        ax = fig.add_subplot(111)
        title = fig.suptitle(sc["title"], y=0.975, fontsize=15, fontweight="bold", color="#0F172A")
        shown = [i for i, c in enumerate(sc["categories"]) if c != sc.get("missing")]
        x = np.arange(len(shown))
        texts, objs, ann = [title], [], []
        ax.grid(axis="y", color="#CBD5E1", linewidth=0.6, alpha=0.6, zorder=0)
        ax.set_axisbelow(True)
        handles = []
        if dual:
            ax2 = ax.twinx()
            for si, (a, off, va, mk, ls) in enumerate([(ax, 7, "bottom", "o", "-"), (ax2, -9, "top", "s", "--")]):
                s = sc["series"][si]
                ys = [s["values"][i] for i in shown]
                h, = a.plot(x, ys, color=s["color"], marker=mk, linestyle=ls, linewidth=2, markersize=7, zorder=3, label=s["name"])
                handles.append(h)
                for xi, ci in enumerate(shown):
                    ann.append(a.annotate(_fmt(s["values"][ci]), (xi, s["values"][ci]), xytext=(0, off), textcoords="offset points",
                                          ha="center", va=va, fontsize=sc["annot_fs"], color=s["color"], fontweight="bold"))
                    objs.append((f"pt:{si}:{ci}", a, xi, s["values"][ci]))
                a.set_ylabel(s["name"], color=s["color"], fontsize=11)
                a.tick_params(axis="y", colors=s["color"], labelsize=sc["tick_fs"])
                vals = s["values"]
                a.set_ylim(min(vals) - (max(vals) - min(vals)) * 0.35, max(vals) + (max(vals) - min(vals)) * 0.3)
            ax.spines["left"].set_color(sc["series"][0]["color"]); ax2.spines["left"].set_color(sc["series"][0]["color"])
            ax2.spines["right"].set_color(sc["series"][1]["color"]); ax.spines["right"].set_color(sc["series"][1]["color"])
            for sp in ("left", "right"):
                ax.spines[sp].set_linewidth(2); ax2.spines[sp].set_linewidth(2)
            axes = [ax, ax2]
        else:
            ns = sc["nser"]
            bw = 0.8 / ns
            lo, hi = self._ylim(sc)
            ax.set_ylim(lo, hi)
            if lo < 0:
                ax.axhline(0, color="#334155", linewidth=1)
            for si, s in enumerate(sc["series"]):
                xs = x - 0.4 + bw * (si + 0.5)
                ys = [s["values"][i] for i in shown]
                bars = ax.bar(xs, ys, bw * 0.9, color=s["color"], label=s["name"], zorder=2)
                handles.append(bars)
                for xb, ci, patch in zip(xs, shown, bars):
                    v = s["values"][ci]
                    neg = v < 0
                    ann.append(ax.annotate(_fmt(v), (xb, v), xytext=(0, -3 if neg else 3), textcoords="offset points",
                                           ha="center", va="top" if neg else "bottom", fontsize=sc["annot_fs"],
                                           rotation=90 if sc["rotate"] else 0, color="#0F172A"))
                    objs.append((f"bar:{si}:{ci}", patch, None, None))
            ax.set_ylabel(f"{sc['metric']} ({sc['unit']})", fontsize=11)
            ax.tick_params(axis="y", labelsize=sc["tick_fs"])
            axes = [ax]
        ax.set_xticks(x)
        ax.set_xticklabels([sc["categories"][i] for i in shown], rotation=sc["rotate"], ha="right" if sc["rotate"] else "center",
                           fontsize=sc["tick_fs"])
        ax.set_xlabel(sc["dim"], fontsize=11)
        if sc["nser"] > 1:
            leg = fig.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, 0.935), ncol=sc["nser"], fontsize=10, frameon=False)
        else:
            leg = None
        canvas.draw()
        rend = canvas.get_renderer()

        def bb(artist):
            e = artist.get_window_extent(rend)
            return [float(e.x0), float(H - e.y1), float(e.x1), float(H - e.y0)]

        boxes = []

        def add_text(t, tid):
            if t.get_visible() and t.get_text():
                boxes.append(Box(tid, "text", bb(t), z=5, font_px=t.get_fontsize() * 100 / 72, label=t.get_text()))

        add_text(title, "title")
        for a_i, a in enumerate(axes):
            add_text(a.yaxis.label, f"ylabel{a_i}")
            lo_, hi_ = a.get_ylim()
            for k, tk in enumerate(a.yaxis.get_major_ticks()):
                if lo_ - 1e-9 <= tk.get_loc() <= hi_ + 1e-9:
                    lab = tk.label1 if tk.label1.get_visible() else tk.label2
                    add_text(lab, f"ytick{a_i}:{k}")
        add_text(ax.xaxis.label, "xlabel")
        for k, tk in enumerate(ax.get_xticklabels()):
            add_text(tk, f"xtick:{k}")
        if leg:
            for k, t in enumerate(leg.get_texts()):
                add_text(t, f"legend:{k}")
        for k, t in enumerate(ann):
            add_text(t, f"value:{k}")
        for oid, art, xi, yv in objs:
            if xi is None:
                boxes.append(Box(oid, "object", bb(art), z=2))
            else:
                px, py = art.transData.transform((xi, yv))
                boxes.append(Box(oid, "object", [px - 5, H - py - 5, px + 5, H - py + 5], z=3))
        img = Image.fromarray(np.asarray(canvas.buffer_rgba())).convert("RGB")
        return img, boxes
