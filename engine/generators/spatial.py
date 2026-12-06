"""Domain C - spatial warehouse grids & chirality traps (Pillow).

Edge cases: every spatial question states the viewer reference frame; hard-mode pallets partially cover crates
(sampled up to ~40% so the Layer-3 gate visibly rejects the >35% ones); chirality uses strictly chiral pentominoes;
path reachability is decided by BFS on the final occupancy grid (after all obstacles are placed).
"""
from __future__ import annotations
from collections import deque
from PIL import Image, ImageDraw, ImageFont
from ..base import BaseGenerator, Box, W, H, FONT_PATH, FONT_BOLD, pick, clone

COL = {"blue": "#2563EB", "red": "#DC2626", "green": "#16A34A", "navy": "#1E3A8A", "teal": "#0E7490"}
PENTOS = {"F": [(1, 0), (2, 0), (0, 1), (1, 1), (1, 2)], "L": [(0, 0), (0, 1), (0, 2), (0, 3), (1, 3)],
          "N": [(0, 0), (0, 1), (1, 1), (1, 2), (1, 3)], "P": [(0, 0), (1, 0), (0, 1), (1, 1), (0, 2)],
          "Y": [(1, 0), (0, 1), (1, 1), (1, 2), (1, 3)]}
ROWS = "ABCDEFGH"
_fonts = {}


def font(px, bold=False):
    k = (px, bold)
    if k not in _fonts:
        _fonts[k] = ImageFont.truetype(FONT_BOLD if bold else FONT_PATH, px)
    return _fonts[k]


def norm(cells):
    mx, my = min(c[0] for c in cells), min(c[1] for c in cells)
    return sorted((x - mx, y - my) for x, y in cells)


def rot(cells, k):
    for _ in range(k % 4):
        cells = [(-y, x) for x, y in cells]
    return norm(cells)


def mirror(cells):
    return norm([(-x, y) for x, y in cells])


def is_chiral(cells):
    return all(rot(mirror(cells), k) != norm(cells) for k in range(4))


def bfs(cols, rows, blocked, s, d):
    seen, q = {s}, deque([s])
    while q:
        c = q.popleft()
        if c == d:
            return True
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            n = (c[0] + dx, c[1] + dy)
            if 0 <= n[0] < cols and 0 <= n[1] < rows and n not in blocked and n not in seen:
                seen.add(n); q.append(n)
    return False


def cname(c):
    return f"{ROWS[c[1]]}{c[0] + 1}"


VIEW = "From the viewer's perspective looking at the image"


class SpatialGenerator(BaseGenerator):
    domain = "spatial"

    def build_scene(self, rng, difficulty, unanswerable=False):
        cols, rows, cell = (10, 7, 78) if difficulty == "hard" else (8, 6, 88)
        sc = dict(domain="spatial", difficulty=difficulty, cols=cols, rows=rows, cell=cell, zone=int(rng.integers(1, 9)),
                  crates=[], pallets=[], shelves=[], forklift=None, robot=None, dock=None, redact=None, shapes=None)
        if unanswerable:
            tt = "count_redacted"
        elif difficulty == "easy":
            tt = "count"
        elif difficulty == "medium":
            tt = pick(rng, ["left_of", "left_of", "count"])
        else:
            tt = pick(rng, ["count_occluded", "path", "chirality"])
        sc["task_type"] = tt
        free = [(c, r) for c in range(cols) for r in range(rows)]
        order = [free[i] for i in rng.permutation(len(free))]
        if tt == "chirality":
            return self._chirality(sc, rng)
        if tt == "path":
            return self._path(sc, rng, order)
        if tt == "left_of":
            fc = int(rng.integers(2, cols - 2))
            sc["forklift"] = [fc, int(rng.integers(rows))]
            order = [c for c in order if c[0] != fc]
        colors = ["blue", "red", "green"] + (["navy", "teal"] if tt == "count_occluded" else [])
        n = int(rng.integers(6, 13)) if difficulty == "easy" else int(rng.integers(9, 17))
        for k, c in enumerate(order[:n]):
            colr = "blue" if k < 3 else pick(rng, colors)
            jx, jy = (float(v) for v in rng.uniform(-0.08, 0.08, 2))
            sc["crates"].append(dict(cell=list(c), color=colr, jx=round(jx, 3), jy=round(jy, 3)))
        if tt == "count_occluded":
            blues = [i for i, c in enumerate(sc["crates"]) if c["color"] == "blue"]
            for i in rng.permutation(blues)[: int(rng.integers(2, 5))]:
                frac = float(rng.uniform(0.10, 0.42))   # >0.35 is caught by the Layer-3 gate
                sc["pallets"].append(dict(crate=int(i), frac=round(frac, 3), side=pick(rng, ["l", "r", "t", "b"])))
        if tt == "count_redacted":
            c0 = int(rng.integers(0, cols - 3))
            sc["redact"] = [c0, c0 + int(rng.integers(2, 4))]
            if not any(sc["redact"][0] <= c["cell"][0] < sc["redact"][1] and c["color"] == "blue" for c in sc["crates"]):
                cand = [c for c in order[n:] if sc["redact"][0] <= c[0] < sc["redact"][1]]
                sc["crates"].append(dict(cell=list(cand[0]), color="blue", jx=0.0, jy=0.0))
        return self._question(sc)

    # ---------------------------------------------------------------- questions (GT computed here)
    def _question(self, sc):
        tt, cr = sc["task_type"], sc["crates"]
        blues = [i for i, c in enumerate(cr) if c["color"] == "blue"]
        cells = sorted(cname(cr[i]["cell"]) for i in blues)
        if tt == "count_redacted":
            return self.finalize(sc, task_type=tt, answer_type="numeric", gt="UNANSWERABLE",
                                 question=f"{VIEW}, how many blue crates are on the entire floor map, including the area covered by the redacted zone?",
                                 perception_prompt="List the grid cell (e.g. B3) of every blue crate. Respond in JSON: {\"blue_crates\": [..]}.",
                                 perception_values={"blue_crates": "UNANSWERABLE"})
        if tt in ("count", "count_occluded"):
            q = (f"{VIEW}, how many blue crates are on the floor map?" if tt == "count" else
                 f"{VIEW}, how many bright-blue crates (not navy, not teal) are on the floor map? Count crates that are partially covered by brown pallets.")
            return self.finalize(sc, task_type=tt, answer_type="numeric", gt=str(len(blues)), tolerance=0.0, question=q,
                                 targets=[dict(id=f"crate:{i}", label=cname(cr[i]["cell"]), value="blue") for i in blues],
                                 perception_prompt="List the grid cell (row letter + column number, e.g. B3) of every bright-blue crate. Respond in JSON: {\"blue_crates\": [\"B3\", ...]}.",
                                 perception_values={"blue_crates": cells},
                                 reasoning_prompt=f"Blue crates are located at these cells: {cells}. How many blue crates are there?")
        if tt == "left_of":
            fc = sc["forklift"][0]
            colsb = sorted(cr[i]["cell"][0] + 1 for i in blues)
            gt = sum(1 for c in colsb if c < fc + 1)
            return self.finalize(sc, task_type=tt, answer_type="numeric", gt=str(gt), tolerance=0.0,
                                 question=f"{VIEW}, how many blue crates are to the left of the yellow forklift (in columns with a smaller number)?",
                                 targets=[dict(id="forklift", label="yellow forklift", value=fc + 1)] +
                                         [dict(id=f"crate:{i}", label=cname(cr[i]["cell"]), value="blue") for i in blues],
                                 perception_prompt="Report the column number of the yellow forklift and the column number of every blue crate. Respond in JSON: {\"forklift_column\": n, \"blue_crate_columns\": [..]}.",
                                 perception_values={"forklift_column": fc + 1, "blue_crate_columns": colsb},
                                 reasoning_prompt=f"The forklift is in column {fc + 1}. Blue crates are in columns {colsb}. How many blue crates are in a column with a smaller number than the forklift?")
        if tt == "path":
            blocked = {tuple(s) for s in sc["shelves"]}
            ok = bfs(sc["cols"], sc["rows"], blocked, tuple(sc["robot"]), tuple(sc["dock"]))
            sh = sorted(cname(s) for s in sc["shelves"])
            return self.finalize(sc, task_type=tt, answer_type="boolean", gt="yes" if ok else "no", options=["yes", "no"],
                                 question=f"{VIEW}: the robot S moves one cell at a time up, down, left or right through empty floor cells; grey shelf cells block it. Can robot S reach dock D? Answer yes or no.",
                                 targets=[dict(id="robot", label="S", value=cname(sc["robot"])), dict(id="dock", label="D", value=cname(sc["dock"]))],
                                 perception_prompt="List the cell of robot S, dock D and every grey shelf cell. Respond in JSON: {\"S\": \"A1\", \"D\": \"F8\", \"shelves\": [..]}.",
                                 perception_values={"S": cname(sc["robot"]), "D": cname(sc["dock"]), "shelves": sh},
                                 reasoning_prompt=f"A grid has rows A-{ROWS[sc['rows'] - 1]} and columns 1-{sc['cols']}. Shelves block cells {sh}. Robot at {cname(sc['robot'])}, dock at {cname(sc['dock'])}. Moving only up/down/left/right through free cells, can the robot reach the dock? Answer yes or no.")
        # chirality
        lab = {str(i + 1): ("rotated" if s["mirrored"] is False else "mirrored") for i, s in enumerate(sc["shapes"])}
        gt = [k for k, v in lab.items() if v == "rotated"][0]
        return self.finalize(sc, task_type="chirality", answer_type="choice", gt=gt, options=list(lab),
                             question=f"{VIEW}: exactly one of the numbered shapes 1-4 is the reference shape R turned within the page (rotated, NOT flipped/mirrored). Which number is it?",
                             targets=[dict(id=f"shape:{i + 1}", label=str(i + 1), value=v) for i, v in enumerate(lab.values())] + [dict(id="shape:R", label="R", value="reference")],
                             perception_prompt="For each numbered shape 1-4 state whether it is a rotation of R or a mirror image of R. Respond in JSON: {\"1\": \"rotated\"|\"mirrored\", ...}.",
                             perception_values=lab,
                             reasoning_prompt=f"Shape classifications relative to R: {lab}. Which numbered shape is the pure rotation of R? Answer with the number only.")

    def _path(self, sc, rng, order):
        cols, rows = sc["cols"], sc["rows"]
        want = bool(rng.random() < 0.5)
        for _ in range(200):
            s = (int(rng.integers(0, 2)), int(rng.integers(rows)))
            d = (int(rng.integers(cols - 2, cols)), int(rng.integers(rows)))
            cells = [(c, r) for c in range(cols) for r in range(rows) if (c, r) not in (s, d)]
            perm = rng.permutation(len(cells))
            k = int(len(cells) * rng.uniform(0.22, 0.34))
            blocked = {cells[i] for i in perm[:k]}
            if bfs(cols, rows, blocked, s, d) == want and any(          # keep only scenes with a 1-cell counterfactual
                    bfs(cols, rows, blocked ^ {c}, s, d) != want for c in cells):
                break
        sc.update(robot=list(s), dock=list(d), shelves=sorted([list(b) for b in blocked]))
        return self._question(sc)

    def _chirality(self, sc, rng):
        name = pick(rng, sorted(PENTOS))
        base = norm(PENTOS[name])
        assert is_chiral(base)
        true_i = int(rng.integers(4))
        shapes = []
        for i in range(4):
            k = int(rng.integers(1, 4))
            shapes.append(dict(cells=rot(base, k) if i == true_i else rot(mirror(base), k), mirrored=i != true_i, k=k))
        sc.update(pento=name, ref=[list(c) for c in rot(base, int(rng.integers(4)))],
                  shapes=[dict(cells=[list(c) for c in s["cells"]], mirrored=s["mirrored"], k=s["k"]) for s in shapes])
        return self._question(sc)

    # ---------------------------------------------------------------- counterfactual
    def mutate(self, scene, rng):
        sc = clone(scene)
        tt = sc["task_type"]
        if tt in ("count", "count_occluded"):
            covered = {p["crate"] for p in sc["pallets"]}
            blues = [i for i, c in enumerate(sc["crates"]) if c["color"] == "blue" and i not in covered]
            i = blues[int(rng.integers(len(blues)))]
            new = "red" if tt == "count" else "navy"
            sc["crates"][i]["color"] = new
            msg = f"crate at {cname(sc['crates'][i]['cell'])} recoloured blue -> {new}"
        elif tt == "left_of":
            fc, used = sc["forklift"][0], {c["cell"][0] for c in sc["crates"]}
            base_gt = int(scene["ground_truth"])
            opts = [c for c in range(1, sc["cols"] - 1) if c != fc and c not in used]
            opts = [c for c in opts if sum(1 for x in sc["crates"] if x["color"] == "blue" and x["cell"][0] < c) != base_gt]
            if opts:
                nc = opts[int(rng.integers(len(opts)))]
                sc["forklift"][0] = nc
                msg = f"forklift moved from column {fc + 1} to column {nc + 1}"
            else:   # fallback single-parameter change: recolour one crate left of the forklift
                left = [c for c in sc["crates"] if c["cell"][0] < fc and c["color"] in ("blue", "red")]
                if not left:
                    return None
                c = left[int(rng.integers(len(left)))]
                old_c = c["color"]; c["color"] = "red" if old_c == "blue" else "blue"
                msg = f"crate at {cname(c['cell'])} recoloured {old_c} -> {c['color']}"
        elif tt == "path":
            blocked = {tuple(s) for s in sc["shelves"]}
            cand = [(c, r) for c in range(sc["cols"]) for r in range(sc["rows"]) if [c, r] not in (sc["robot"], sc["dock"])]
            msg = None
            for i in rng.permutation(len(cand)):
                c = cand[int(i)]
                nb = blocked ^ {c}
                if bfs(sc["cols"], sc["rows"], nb, tuple(sc["robot"]), tuple(sc["dock"])) != (scene["ground_truth"] == "yes"):
                    sc["shelves"] = sorted([list(b) for b in nb])
                    msg = f"shelf {'added at' if c not in blocked else 'removed from'} {cname(c)}"
                    break
            if msg is None:   # fallback single parameter: relocate robot S to a start cell with the opposite outcome
                want = scene["ground_truth"] != "yes"
                starts = [c for c in cand if c not in blocked and bfs(sc["cols"], sc["rows"], blocked, c, tuple(sc["dock"])) == want]
                if not starts:
                    return None
                c = starts[int(rng.integers(len(starts)))]
                msg = f"robot S moved from {cname(sc['robot'])} to {cname(c)}"
                sc["robot"] = list(c)
        elif tt == "chirality":
            t = [i for i, s in enumerate(sc["shapes"]) if not s["mirrored"]][0]
            j = (t + 1 + int(rng.integers(3))) % 4
            sc["shapes"][t], sc["shapes"][j] = sc["shapes"][j], sc["shapes"][t]
            msg = f"candidate shapes {t + 1} and {j + 1} swapped positions"
        else:
            return None
        out = self._question(sc)
        out["mutation"] = msg
        return out

    # ---------------------------------------------------------------- render
    def render(self, sc):
        img = Image.new("RGB", (W, H), "#FFFFFF")
        d = ImageDraw.Draw(img)
        boxes = []

        def text(tid, xy, s, px, fill="#0F172A", bold=False, anchor="la", z=6):
            f = font(px, bold)
            d.text(xy, s, font=f, fill=fill, anchor=anchor)
            boxes.append(Box(tid, "text", [float(v) for v in d.textbbox(xy, s, font=f, anchor=anchor)], z=z, font_px=px, label=s))

        if sc["task_type"] == "chirality":
            text("title", (40, 28), "Shape Inspection Board - find the rotated copy of R", 22, bold=True)
            u = 26
            panels = [("R", 70, 200)] + [(str(i + 1), 330 + i * 165, 200) for i in range(4)]
            for lab, px, py in panels:
                cells = sc["ref"] if lab == "R" else sc["shapes"][int(lab) - 1]["cells"]
                d.rectangle([px - 20, py - 20, px + 130, py + 150], outline="#94A3B8", width=2, fill="#F8FAFC" if lab != "R" else "#EFF6FF")
                mw = max(c[0] for c in cells) + 1; mh = max(c[1] for c in cells) + 1
                ox, oy = px + 55 - mw * u / 2, py + 65 - mh * u / 2
                for cx, cy in cells:
                    d.rectangle([ox + cx * u, oy + cy * u, ox + (cx + 1) * u - 2, oy + (cy + 1) * u - 2], fill="#1E40AF" if lab == "R" else "#334155")
                boxes.append(Box(f"shape:{lab}", "object", [ox, oy, ox + mw * u, oy + mh * u], z=1))
                text(f"lab:{lab}", (px + 55, py + 175), "Reference R" if lab == "R" else f"Shape {lab}", 18, bold=True, anchor="mt")
            text("note", (40, 470), "Shapes may be turned by 90, 180 or 270 degrees. Mirrored (flipped) copies do not count.", 16, fill="#334155")
            return img, boxes

        cols, rows, cell = sc["cols"], sc["rows"], sc["cell"]
        x0 = (W - cols * cell) // 2 + 14
        y0 = 92
        text("title", (40, 24), f"Warehouse Floor Map - Zone {sc['zone']}", 22, bold=True)
        d.rectangle([x0, y0, x0 + cols * cell, y0 + rows * cell], fill="#F8FAFC")
        for c in range(cols + 1):
            d.line([x0 + c * cell, y0, x0 + c * cell, y0 + rows * cell], fill="#CBD5E1", width=1)
        for r in range(rows + 1):
            d.line([x0, y0 + r * cell, x0 + cols * cell, y0 + r * cell], fill="#CBD5E1", width=1)
        for c in range(cols):
            text(f"col:{c}", (x0 + c * cell + cell // 2, y0 - 8), str(c + 1), 15, fill="#334155", anchor="mb")
        for r in range(rows):
            text(f"row:{r}", (x0 - 12, y0 + r * cell + cell // 2), ROWS[r], 15, fill="#334155", anchor="rm")
        cbox = lambda c: (x0 + c[0] * cell, y0 + c[1] * cell)
        for i, s in enumerate(sc["shelves"]):
            x, y = cbox(s)
            d.rectangle([x + 2, y + 2, x + cell - 2, y + cell - 2], fill="#64748B")
            for k in range(1, 4):
                d.line([x + 4, y + k * cell // 4, x + cell - 4, y + k * cell // 4], fill="#475569", width=2)
            boxes.append(Box(f"shelf:{i}", "object", [x + 2, y + 2, x + cell - 2, y + cell - 2], z=1))
        red = sc["redact"]
        for i, c in enumerate(sc["crates"]):
            if red and red[0] <= c["cell"][0] < red[1]:
                continue  # evidence genuinely absent: hidden under the redaction zone (never drawn)
            x, y = cbox(c["cell"])
            s = int(cell * 0.62)
            cx = x + (cell - s) / 2 + c["jx"] * cell; cy = y + (cell - s) / 2 + c["jy"] * cell
            bb = [cx, cy, cx + s, cy + s]
            d.rectangle(bb, fill=COL[c["color"]], outline="#0F172A", width=2)
            d.line([cx + 4, cy + 4, cx + s - 4, cy + s - 4], fill="#FFFFFF", width=2)
            d.line([cx + s - 4, cy + 4, cx + 4, cy + s - 4], fill="#FFFFFF", width=2)
            boxes.append(Box(f"crate:{i}", "object", bb, z=1))
        for k, p in enumerate(sc["pallets"]):
            c = sc["crates"][p["crate"]]
            b = next(bx for bx in boxes if bx.id == f"crate:{p['crate']}").bbox
            s = b[2] - b[0]; cov = s * p["frac"]
            px1, py1, px2, py2 = {"l": (b[0] - 10, b[1] - 6, b[0] + cov, b[3] + 6), "r": (b[2] - cov, b[1] - 6, b[2] + 10, b[3] + 6),
                                  "t": (b[0] - 6, b[1] - 10, b[2] + 6, b[1] + cov), "b": (b[0] - 6, b[3] - cov, b[2] + 6, b[3] + 10)}[p["side"]]
            d.rectangle([px1, py1, px2, py2], fill="#92400E", outline="#451A03", width=2)
            boxes.append(Box(f"pallet:{k}", "occluder", [px1, py1, px2, py2], z=3))
        if sc["forklift"]:
            x, y = cbox(sc["forklift"])
            d.rectangle([x + 14, y + 22, x + cell - 24, y + cell - 14], fill="#FACC15", outline="#0F172A", width=2)
            d.rectangle([x + cell - 24, y + 14, x + cell - 18, y + cell - 14], fill="#0F172A")
            d.line([x + cell - 18, y + cell - 22, x + cell - 6, y + cell - 22], fill="#0F172A", width=3)
            d.line([x + cell - 18, y + cell - 32, x + cell - 6, y + cell - 32], fill="#0F172A", width=3)
            boxes.append(Box("forklift", "object", [x + 14, y + 14, x + cell - 6, y + cell - 14], z=1))
        for key, lab, colr in (("robot", "S", "#15803D"), ("dock", "D", "#7C3AED")):
            if sc[key]:
                x, y = cbox(sc[key])
                d.ellipse([x + 12, y + 12, x + cell - 12, y + cell - 12], fill=colr) if key == "robot" else d.rectangle([x + 12, y + 12, x + cell - 12, y + cell - 12], fill=colr)
                boxes.append(Box(key, "object", [x + 12, y + 12, x + cell - 12, y + cell - 12], z=1))
                text(f"txt:{key}", (x + cell // 2, y + cell // 2), lab, 22, fill="#FFFFFF", bold=True, anchor="mm")
        if red:
            rx1, rx2 = x0 + red[0] * cell, x0 + red[1] * cell
            ry1, ry2 = y0, y0 + rows * cell
            rw, rh = int(rx2 - rx1), int(ry2 - ry1)
            reg = Image.new("RGB", (rw, rh), "#111827")
            rd = ImageDraw.Draw(reg)
            for k in range(-rh, rw, 14):
                rd.line([k, rh, k + rh, 0], fill="#374151", width=4)
            img.paste(reg, (int(rx1), int(ry1)))
            boxes.append(Box("redaction", "occluder", [rx1, ry1, rx2, ry2], z=5))
            d.rectangle([(rx1 + rx2) / 2 - 70, (ry1 + ry2) / 2 - 18, (rx1 + rx2) / 2 + 70, (ry1 + ry2) / 2 + 18], fill="#000000")
            text("redact_txt", ((rx1 + rx2) / 2, (ry1 + ry2) / 2), "[REDACTED]", 17, fill="#FFFFFF", bold=True, anchor="mm", z=7)
        # legend
        items = [("Blue crate", COL["blue"])]
        if any(c["color"] == "navy" for c in sc["crates"]): items.append(("Navy crate", COL["navy"]))
        if sc["pallets"]: items.append(("Pallet", "#92400E"))
        if sc["forklift"]: items.append(("Forklift", "#FACC15"))
        if sc["shelves"]: items.append(("Shelf (blocked)", "#64748B"))
        ly, lx = y0 + rows * cell + 34, x0
        for k, (lab, colr) in enumerate(items):
            d.rectangle([lx, ly, lx + 18, ly + 18], fill=colr, outline="#0F172A")
            text(f"legend:{k}", (lx + 26, ly + 9), lab, 15, anchor="lm")
            lx += 26 + int(d.textlength(lab, font=font(15))) + 34
        return img, boxes
