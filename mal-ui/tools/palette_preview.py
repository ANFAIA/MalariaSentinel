#!/usr/bin/env python3
"""Preview of the simulation's palette: a hand-made scene (no simulation) drawn with the app's colours and shapes.

The colours and the sizes are NOT copied here: they are read from frontend/src/palette.ts and gif.ts through node (the
same modules the page imports), so the preview cannot drift from the app. The shapes follow gif.ts (drawDetail, drawPool,
drawMosquito, drawCluster) and the density map follows its drawDensity; keep them in step when the drawing changes.

Writes, into --out (default mal-ui/tools/out):
  preview_normal.png, preview_protanopia.png, preview_deuteranopia.png, preview_tritanopia.png, preview_grayscale.png
The deficiencies are Machado, Oliveira and Fernandes (2009), severity 1.0, applied in linear RGB.

Usage: python3 mal-ui/tools/palette_preview.py [--out DIR]
Needs: Pillow, numpy, and node 22+ (for --experimental-strip-types).
"""
import argparse
import json
import math
import pathlib
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = pathlib.Path(__file__).resolve().parents[1]          # mal-ui/
SRC = ROOT / "frontend" / "src"
SS = 2                                                       # supersampling factor (drawn big, then reduced)

# Machado et al. (2009), severity 1.0, applied to linear RGB.
MACHADO = {
    "protanopia": [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]],
    "deuteranopia": [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.011820, 0.042940, 0.968881]],
    "tritanopia": [[1.255528, -0.076749, -0.178779], [-0.078411, 0.930809, 0.147602], [0.004733, 0.691367, 0.303900]],
}

FONT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
]


# the adults per km2 of the cells of the density map (one cell of 1 km2): 0 is an empty cell
DENSITY_VALUES = [0, 1, 4, 40, 400, 4000, 40000, 400000, 1000000, 0, 9, 90, 900, 9000, 90000, 900000, 0, 3, 30, 300,
                  3000, 30000, 300000, 4]


def read_app(values=DENSITY_VALUES):
    """The palette, the pattern constants and the density colours of `values`, as the app computes them (node)."""
    js = f"""
const p = await import({json.dumps(str(SRC / 'palette.ts'))});
const g = await import({json.dumps(str(SRC / 'gif.ts'))});
const cells = {json.dumps(values)};
console.log(JSON.stringify({{
  OKABE: p.OKABE_ITO, CATEGORY: p.CATEGORY, SCENE: p.SCENE, SERIES: p.SERIES_SCENE, PATTERN: p.PATTERN,
  RAMP: p.RAMP_STOPS,
  ramp: Array.from({{length: 7}}, (_, i) => g.densityRamp()[i]),
  density: cells.map((a) => g.densityColor(a, 1)),
}}));
"""
    out = subprocess.run(["node", "--experimental-strip-types", "--input-type=module", "-e", js],
                         check=True, capture_output=True, text=True).stdout
    return json.loads(out.strip().splitlines()[-1])


def rgb(hex_or_css, alpha=255):
    """A hex colour (or the rgba() string that gif.ts builds) as an RGBA tuple."""
    if hex_or_css.startswith("rgba"):
        nums = [float(x) for x in hex_or_css[hex_or_css.index("(") + 1:-1].split(",")]
        return (int(nums[0]), int(nums[1]), int(nums[2]), int(round(nums[3] * 255)))
    h = hex_or_css.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)


def _t(colour):
    """The RGBA tuple of a colour given as a hex or an rgba() string, or None."""
    if colour is None or isinstance(colour, tuple):
        return colour
    return rgb(colour)


def font(size):
    for path in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(path, size * SS)
        except OSError:
            continue
    return ImageFont.load_default()


class Canvas:
    """Draws in app pixels; everything is multiplied by SS so the output is anti-aliased."""

    def __init__(self, w, h, bg):
        self.img = Image.new("RGBA", (w * SS, h * SS), rgb(bg))

    def _paint(self, colours, fn):
        """Runs fn(draw) on the image. ImageDraw writes alpha values without mixing them, so a translucent colour is
        drawn on a transparent layer and composited over the picture, as a browser's canvas does."""
        if all(c is None or c[3] == 255 for c in colours):
            fn(ImageDraw.Draw(self.img, "RGBA"))
            return
        layer = Image.new("RGBA", self.img.size, (0, 0, 0, 0))
        fn(ImageDraw.Draw(layer, "RGBA"))
        self.img.alpha_composite(layer)

    def rect(self, x, y, w, h, fill, outline=None):
        box = [x * SS, y * SS, (x + w) * SS - 1, (y + h) * SS - 1]
        self._paint([_t(fill), _t(outline)], lambda d: d.rectangle(box, fill=fill, outline=outline))

    def circle(self, x, y, r, fill=None, outline=None, width=1, dash=None):
        box = [(x - r) * SS, (y - r) * SS, (x + r) * SS, (y + r) * SS]
        if dash is None:
            self._paint([_t(fill), _t(outline)], lambda d: d.ellipse(box, fill=fill, outline=outline,
                                                                    width=int(round(width * SS))))
            return
        # a dashed contour, by arcs of dash[0] on, dash[1] off (px along the circle)
        circumference = 2 * math.pi * r
        step = (dash[0] + dash[1]) / circumference * 360
        on = dash[0] / circumference * 360

        def arcs(d):
            a = 0.0
            while a < 360:
                d.arc(box, start=a - 90, end=a + on - 90, fill=outline, width=int(round(width * SS)))
                a += step
        self._paint([_t(outline)], arcs)

    def line(self, pts, fill, width=1):
        flat = [c * SS for p in pts for c in p]
        self._paint([_t(fill)], lambda d: d.line(flat, fill=fill, width=max(1, int(round(width * SS)))))

    def frame(self, x, y, w, h, colour, width):
        """A rectangle's contour of `width` px, inside its box (gif.ts strokeRect)."""
        box = [x * SS, y * SS, (x + w) * SS - 1, (y + h) * SS - 1]
        self._paint([_t(colour)], lambda d: d.rectangle(box, outline=colour, width=max(1, int(round(width * SS)))))

    def dashed_segment(self, p0, p1, colour, width, dash):
        """A straight line as dashes (gif.ts setLineDash)."""
        (x0, y0), (x1, y1) = p0, p1
        length = math.hypot(x1 - x0, y1 - y0)
        t = 0.0
        while t < length:
            a = min(length, t + dash[0])
            self.line([(x0 + (x1 - x0) * t / length, y0 + (y1 - y0) * t / length),
                       (x0 + (x1 - x0) * a / length, y0 + (y1 - y0) * a / length)], colour, width)
            t += dash[0] + dash[1]

    def dashed_poly(self, pts, colour, width, dash):
        """The contour of a polygon as dashes (gif.ts: setLineDash on the swarm site's diamond)."""
        for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):
            length = math.hypot(x1 - x0, y1 - y0)
            t = 0.0
            while t < length:
                a = min(length, t + dash[0])
                self.line([(x0 + (x1 - x0) * t / length, y0 + (y1 - y0) * t / length),
                           (x0 + (x1 - x0) * a / length, y0 + (y1 - y0) * a / length)], colour, width)
                t += dash[0] + dash[1]

    def poly(self, pts, fill=None, outline=None, width=1):
        xy = [(x * SS, y * SS) for x, y in pts]
        self._paint([_t(fill), _t(outline)], lambda d: d.polygon(xy, fill=fill, outline=outline,
                                                              width=max(1, int(round(width * SS))) if outline else 0))

    def hatch_circle(self, x, y, r, colour, step, width=1):
        """Diagonal stripes clipped to the circle: an urban pool (the same geometry as gif.ts hatchCircle)."""
        layer = Image.new("RGBA", self.img.size, (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        c = -2 * r
        while c <= 2 * r:
            ld.line([((x + c - 2 * r) * SS, (y - 2 * r) * SS), ((x + c + 2 * r) * SS, (y + 2 * r) * SS)],
                    fill=colour, width=max(1, int(round(width * SS))))
            c += step
        mask = Image.new("L", self.img.size, 0)
        ImageDraw.Draw(mask).ellipse([(x - r) * SS, (y - r) * SS, (x + r) * SS, (y + r) * SS], fill=255)
        layer.putalpha(Image.fromarray(np.minimum(np.array(layer.getchannel("A")), np.array(mask))))
        self.img.alpha_composite(layer)

    def text(self, x, y, s, fill, size=12, bold=False, anchor="la", stroke=None):
        f = font(size)
        kw = {}
        if stroke is not None:
            kw = {"stroke_width": int(round(stroke[1] * SS)), "stroke_fill": stroke[0]}
        self._paint([fill], lambda d: d.text((x * SS, y * SS), s, fill=fill, font=f, anchor=anchor, **kw))

    def image(self):
        return self.img.resize((self.img.width // SS, self.img.height // SS), Image.LANCZOS).convert("RGB")


PERSON_HALF = {"cell": 7}          # gif.ts PERSON_HALF: the square's half side at the cell level (px)


def draw_person(cv, app, x, y, half, state, colour, letter, size=10):
    """A person as gif.ts drawPerson: the square in the state's colour, the contour of the state, and the letter."""
    O, S = app["OKABE"], app["SCENE"]
    cv.rect(x - half, y - half, 2 * half, 2 * half, rgb(colour))
    mark = {"exposed": "thick", "infectious": "outer-white", "recovered": "inner-white"}.get(state, "plain")
    if mark == "thick":
        cv.frame(x - half + 1.1, y - half + 1.1, 2 * half - 2.2, 2 * half - 2.2, rgb(O["black"]), 2.2)
    elif mark == "outer-white":
        cv.frame(x - half - 1.2, y - half - 1.2, 2 * half + 2.4, 2 * half + 2.4, rgb(S["white"]), 1.4)
        cv.frame(x - half, y - half, 2 * half, 2 * half, rgb(O["black"]), 1)
    elif mark == "inner-white":
        cv.frame(x - half, y - half, 2 * half, 2 * half, rgb(O["black"]), 1)
        cv.frame(x - half + 2, y - half + 2, 2 * half - 4, 2 * half - 4, rgb(S["white"]), 2.2)
    else:
        cv.frame(x - half, y - half, 2 * half, 2 * half, rgb(O["black"]), 1)
    cv.text(x, y, letter, rgb(O["black"]), size=size, bold=True, anchor="mm")


def scene_zoom(cv, app, x0, y0, size):
    """One cell in full (the zoom view): basemap, pools, flights, people, mosquitoes, with their symbols and counts."""
    C, S, P, O = app["CATEGORY"], app["SCENE"], app["PATTERN"], app["OKABE"]
    cv.rect(x0, y0, size, size, S["empty"])
    cv.rect(x0, y0, size, size, rgb(S["bg"], 178))   # the dimmed map under the individuals (gif.ts: alpha 0.7)
    cv.rect(x0, y0, size, size, rgb(S["frame"]))
    cv.text(x0 + 6, y0 + 4, "row 3, col 4", rgb(S["text"]), size=12)

    def at(fx, fy):
        return x0 + fx * size, y0 + fy * size

    # pools: (x, y, radius, habitat, wet, immatures); the radii respect the floor of gif.ts poolRadius (4.5 px)
    pool_r = {"open_wet": 8, "open_dry": 7, "urban_wet": 8, "urban_dry": 7.5, "open_wet_small": 7}   # floor 7 px
    pools = [
        (*at(0.14, 0.50), pool_r["open_wet"], "open", True, "egg"),
        (*at(0.32, 0.50), pool_r["open_dry"], "open", False, None),
        (*at(0.52, 0.48), pool_r["urban_wet"], "urban", True, "larva"),
        (*at(0.74, 0.50), pool_r["urban_dry"], "urban", False, None),
        (*at(0.30, 0.66), pool_r["urban_dry"], "urban", False, "pupa"),
        (*at(0.86, 0.66), pool_r["open_wet_small"], "open", True, "pupa"),
    ]
    # the flights: dashed, faint in the base view (gif.ts alpha 0.6), from the mosquitoes to their pool
    flights = [((0.64, 0.84), (0.52, 0.48)), ((0.40, 0.84), (0.32, 0.50)), ((0.10, 0.82), (0.14, 0.50))]
    for (fx, fy), (tx, ty) in flights:
        cv.dashed_segment(at(fx, fy), at(tx, ty), rgb(C["flight"], 217), 1.8, P["flightDash"])

    # the swarm site: a solid diamond with a black edge
    sx, sy = at(0.62, 0.20)
    r = max(4, 4.2 * 1.3 * 1.6)
    cv.poly([(sx, sy - r), (sx + r, sy), (sx, sy + r), (sx - r, sy)], fill=rgb(C["swarm"]), outline=rgb(O["black"]), width=2)
    cv.text(sx + r + 4, sy - 6, "swarm 3 males", rgb(C["swarm"]), size=11)

    # bites: neutral crosses (gif.ts: the bite colour, strong here so that the legend can be checked)
    for bx, by in [at(0.44, 0.22), at(0.92, 0.22)]:
        k = 4
        cv.line([(bx - k, by - k), (bx + k, by + k)], rgb(C["bite"]), 2)
        cv.line([(bx + k, by - k), (bx - k, by + k)], rgb(C["bite"]), 2)

    # pools, as gif.ts drawPool: always a circle; wet filled with a white edge, dry hollow with long dashes; urban hatched;
    # immatures a white dot with a black edge (at least 3 px)
    for x, y, r, habitat, wet, imm in pools:
        if wet:
            cv.circle(x, y, r, fill=rgb(C["wetPool"]), outline=rgb(S["white"]), width=1.2)
            if habitat == "urban":   # thick, solid stripes (gif.ts hatchWetStep / hatchWetWidth)
                cv.hatch_circle(x, y, r, rgb(O["black"]), P["hatchWetStep"], P["hatchWetWidth"])
        else:
            cv.circle(x, y, r, outline=rgb(C["dryPool"]), width=1.6, dash=P["dryDash"])
            if habitat == "urban":   # fine stripes on the hollow (gif.ts hatchDryStep / hatchDryWidth)
                cv.hatch_circle(x, y, r, rgb(C["dryPool"]), P["hatchDryStep"], P["hatchDryWidth"])
        if imm:   # on the upper-right edge, not in the centre
            cv.circle(x + r * 0.72, y - r * 0.72, max(3, r * 0.28), fill=rgb(S["white"]), outline=rgb(O["black"]), width=1)

    # people: squares of at least 14 px (PERSON_HALF) with the contour of their state and the letter (10 px)
    half = PERSON_HALF["cell"]
    for state, letter, colour, pos in [
        ("susceptible", "S", C["personS"], [(0.10, 0.12), (0.18, 0.12), (0.26, 0.12)]),
        ("exposed", "E", C["personE"], [(0.34, 0.12), (0.42, 0.12), (0.50, 0.12)]),
        ("infectious", "I", C["personI"], [(0.58, 0.12), (0.66, 0.12), (0.74, 0.12)]),
        ("recovered", "R", C["personR"], [(0.82, 0.12), (0.90, 0.12), (0.82, 0.24)]),
    ]:
        for fx, fy in pos:
            x, y = at(fx, fy)
            draw_person(cv, app, x, y, half, state, colour, letter)

    # mosquitoes: females are discs (the group is a mark inside: host seeking plain with a thick edge, blood-fed a dot,
    # gravid a double ring and a light halo); males are triangles (black, white edge); an infectious one has a thick white
    # band with a black line inside; an inseminated one a dotted ring with a centre dot. A crowd is a cluster with its count.
    mr = 4.2 * 1.3
    mos = [
        ("F", "host", (0.10, 0.84), {}), ("F", "host", (0.18, 0.92), {"infectious": True}),
        ("F", "host", (0.24, 0.80), {"inseminated": True}),
        ("F", "blood", (0.40, 0.84), {}), ("F", "blood", (0.46, 0.92), {"infectious": True}),
        ("F", "blood", (0.52, 0.82), {}),
        ("F", "gravid", (0.64, 0.84), {}), ("F", "gravid", (0.70, 0.92), {"inseminated": True}),
        ("F", "gravid", (0.76, 0.82), {}),
        ("M", None, (0.86, 0.84), {}), ("M", None, (0.90, 0.92), {}), ("M", None, (0.82, 0.93), {}),
    ]
    state_colour = {"host": C["femaleHostSeeking"], "blood": C["femaleBloodFed"], "gravid": C["femaleGravid"]}
    for sex, state, (fx, fy), flags in mos:
        x, y = at(fx, fy)
        if sex == "F":
            cv.circle(x, y, mr, fill=rgb(state_colour[state]), outline=rgb(O["black"]), width=2.2 if state == "host" else 1)
            if state == "blood":
                cv.circle(x, y, mr * 0.35, fill=rgb(O["black"]))
            elif state == "gravid":
                cv.circle(x, y, mr * 0.62, outline=rgb(O["black"]), width=1)
                cv.circle(x, y, mr * 0.3, outline=rgb(S["white"]), width=0.9)
                cv.circle(x, y, mr + 2.6, outline=rgb(S["white"]), width=1.4)
            if flags.get("infectious"):
                cv.circle(x, y, mr + 3.4, outline=rgb(C["infectious"]), width=4)
                cv.circle(x, y, mr + 1.5, outline=rgb(O["black"]), width=0.9)
            if flags.get("inseminated"):
                cv.circle(x, y, mr + 4.5, outline=rgb(S["white"]), width=1.2, dash=P["inseminatedDash"])
                cv.circle(x, y, max(1, mr * 0.22), fill=rgb(S["white"]))
        else:
            cv.poly([(x, y - mr * 1.2), (x + mr, y + mr * 0.8), (x - mr, y + mr * 0.8)],
                    fill=rgb(C["male"]), outline=rgb(S["white"]), width=1.2)
    # a crowd: the cluster of 12 females, a count written on it
    cx, cy = at(0.93, 0.36)
    n = 12
    r = min(11, 5.5 + 2 * math.log10(n + 1))
    cv.circle(cx, cy, r, fill=rgb(S["cluster"], 153), outline=rgb(O["black"]), width=0.6)
    cv.text(cx, cy, f"x{n}", rgb(S["white"]), size=9, bold=True, anchor="mm", stroke=(rgb(O["black"]), 2))
    # the individual in focus: a dashed white ring just outside its symbol
    fx, fy = at(0.64, 0.84)
    cv.circle(fx, fy, mr + 7, outline=rgb(S["white"]), width=1.4, dash=P["haloDash"])


def legend(cv, app, x0, y0, width):
    """The symbols of the zoom view, by shape and state, every symbol at least 18 px (as the page's legend)."""
    C, S, P, O = app["CATEGORY"], app["SCENE"], app["PATTERN"], app["OKABE"]
    rows = 7
    cv.rect(x0, y0, width, 26 + rows * 30, rgb(S["bg"]))
    items = [
        ("disc-host", C["femaleHostSeeking"], "female, host seeking (plain)"),
        ("disc-dot", C["femaleBloodFed"], "female, blood-fed (dot)"),
        ("disc-rings", C["femaleGravid"], "female, gravid (double ring)"),
        ("tri", C["male"], "male (white edge)"),
        ("thick-ring", C["infectious"], "infectious (thick band)"),
        ("dot-ring", S["white"], "inseminated (dotted ring)"),
        ("wet", C["wetPool"], "wet pool (filled)"),
        ("dry", C["dryPool"], "dry pool (hollow, dashed)"),
        ("urban", C["wetPool"], "urban: thick stripes (wet)"),
        ("dot", S["white"], "immatures in pool (dot)"),
        ("count", S["white"], "xN (count of a group)"),
        ("swarm", C["swarm"], "swarm site (diamond)"),
        ("sq-S", C["personS"], "person S (plain)"),
        ("sq-E", C["personE"], "person E (thick edge)"),
        ("sq-I", C["personI"], "person I (white outer edge)"),
        ("sq-R", C["personR"], "person R (white inner edge)"),
        ("cross", C["bite"], "bite (cross)"),
        ("line", C["flight"], "flight (dashed line)"),
        ("focus", S["white"], "focus (dashed white ring)"),
    ]
    cols = 3
    colw = width / cols
    for i, (kind, colour, label) in enumerate(items):
        cx = x0 + 12 + (i % cols) * colw
        cy = y0 + 22 + (i // cols) * 30
        mx = cx + 10   # the centre of an 18 px symbol
        if kind == "disc-host":
            cv.circle(mx, cy, 9, fill=rgb(colour), outline=rgb(O["black"]), width=2.2)
        elif kind == "disc-dot":
            cv.circle(mx, cy, 9, fill=rgb(colour), outline=rgb(O["black"]), width=1)
            cv.circle(mx, cy, 3, fill=rgb(O["black"]))
        elif kind == "disc-rings":
            cv.circle(mx, cy, 9, fill=rgb(colour), outline=rgb(S["white"]), width=1)
            cv.circle(mx, cy, 6.4, fill=rgb(colour), outline=rgb(O["black"]), width=1)
            cv.circle(mx, cy, 3.4, outline=rgb(S["white"]), width=0.9)
        elif kind == "tri":
            cv.poly([(mx, cy - 9), (mx + 9, cy + 8), (mx - 9, cy + 8)], fill=rgb(colour), outline=rgb(S["white"]), width=1.2)
        elif kind == "thick-ring":
            cv.circle(mx, cy, 8, outline=rgb(colour), width=4)
            cv.circle(mx, cy, 6.5, outline=rgb(O["black"]), width=1)
        elif kind == "dot-ring":
            cv.circle(mx, cy, 8, outline=rgb(colour), width=1.6, dash=P["inseminatedDash"])
            cv.circle(mx, cy, 2.2, fill=rgb(colour))
        elif kind == "wet":
            cv.circle(mx, cy, 8, fill=rgb(colour), outline=rgb(S["white"]), width=1.2)
        elif kind == "dry":
            cv.circle(mx, cy, 8, outline=rgb(colour), width=2, dash=P["dryDash"])
        elif kind == "urban":
            cv.circle(mx, cy, 8, fill=rgb(colour), outline=rgb(S["white"]), width=1.2)
            cv.hatch_circle(mx, cy, 8, rgb(O["black"]), P["hatchWetStep"], P["hatchWetWidth"])
        elif kind == "dot":
            cv.circle(mx, cy, 5, fill=rgb(colour), outline=rgb(O["black"]), width=1)
        elif kind == "count":
            cv.text(cx, cy, "x37", rgb(colour), size=10, bold=True, anchor="lm")
            cx = cx + 22
        elif kind == "swarm":
            cv.poly([(mx, cy - 9), (mx + 9, cy), (mx, cy + 9), (mx - 9, cy)], fill=rgb(colour), outline=rgb(O["black"]), width=1)
        elif kind.startswith("sq-"):
            letter = kind[-1]
            state = {"S": "susceptible", "E": "exposed", "I": "infectious", "R": "recovered"}[letter]
            draw_person(cv, app, mx, cy, 9, state, colour, letter, size=11)
        elif kind == "cross":
            cv.line([(mx - 6, cy - 6), (mx + 6, cy + 6)], rgb(colour), 2)
            cv.line([(mx + 6, cy - 6), (mx - 6, cy + 6)], rgb(colour), 2)
        elif kind == "line":
            cv.dashed_segment((mx - 9, cy), (mx + 9, cy), rgb(colour), 1.8, P["flightDash"])
        elif kind == "focus":
            cv.circle(mx, cy, 9, outline=rgb(colour), width=1.4, dash=P["haloDash"])
        tx = cx + 26
        cv.text(tx, cy, label, rgb(S["text"]), size=11, anchor="lm")


def density_map(cv, app, x0, y0, cell):
    """The cells of the map with the density (adults per km2) on the fixed log scale, and its scale."""
    S = app["SCENE"]
    rows, cols = 4, 6
    colours = app["density"]          # densityColor of each DENSITY_VALUES entry, computed by the app
    for r in range(rows):
        for c in range(cols):
            k = r * cols + c
            x, y = x0 + c * cell, y0 + r * cell
            cv.rect(x, y, cell, cell, rgb(S["empty"]), outline=rgb(S["cellLine"]))
            if colours[k] is not None:       # null: a cell without adults shows the basemap
                cv.rect(x + 1, y + 1, cell - 2, cell - 2, rgb(colours[k]))
    # the scale: the ramp of the app and its decade ticks (1 .. 1M adults per km2)
    bar_x, bar_y, bar_w = x0, y0 + rows * cell + 42, cols * cell
    ramp = app["ramp"]
    seg = bar_w / len(ramp)
    for i, colour in enumerate(ramp):
        cv.rect(bar_x + i * seg, bar_y, seg + 1, 16, rgb(colour))
    labels = ["1", "10", "100", "1k", "10k", "100k", "1M"]
    for d, text in enumerate(labels):
        t = d / 6
        cv.text(bar_x + t * bar_w, bar_y + 22, text, rgb(S["text"]), size=11, anchor="ma")
    cv.text(bar_x, bar_y - 18, "adults per km²  (log scale, fixed: 1 to 1 000 000)", rgb(S["text"]), size=12)


def build(app):
    W, H = 1280, 960
    cv = Canvas(W, H, "#f2f4f7")
    cv.text(24, 18, "Palette preview: a hand-made scene (no simulation). Colours and shapes as the app draws them.",
            rgb("#111827"), size=16)
    cv.text(24, 44, "Left: one cell, the zoom view, with its legend. Right: the cells' density map and its scale.",
            rgb("#475467"), size=13)
    cv.rect(20, 70, 620, 620, rgb(app["SCENE"]["bg"]))
    scene_zoom(cv, app, 40, 90, 580)
    legend(cv, app, 20, 700, 620)
    cv.rect(660, 70, 600, 820, rgb(app["SCENE"]["bg"]))
    density_map(cv, app, 700, 130, 84)
    return cv.image()


def simulate(img, matrix):
    """A colour-vision deficiency on an sRGB image (linear RGB, Machado matrix, back to sRGB)."""
    a = np.asarray(img).astype(np.float64) / 255.0
    lin = np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
    out = lin @ np.array(matrix).T
    out = np.clip(out, 0.0, 1.0)
    enc = np.where(out <= 0.0031308, out * 12.92, 1.055 * np.power(out, 1 / 2.4) - 0.055)
    return Image.fromarray(np.round(enc * 255).astype(np.uint8))


def grayscale(img):
    a = np.asarray(img).astype(np.float64) / 255.0
    lin = np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
    y = lin @ np.array([0.2126, 0.7152, 0.0722])
    enc = np.where(y <= 0.0031308, y * 12.92, 1.055 * np.power(y, 1 / 2.4) - 0.055)
    g = np.round(np.clip(enc, 0, 1) * 255).astype(np.uint8)
    return Image.fromarray(np.stack([g, g, g], axis=-1))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", default=str(ROOT / "tools" / "out"))
    args = parser.parse_args()
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    app = read_app()
    normal = build(app)
    normal.save(out / "preview_normal.png")
    simulate(normal, MACHADO["protanopia"]).save(out / "preview_protanopia.png")
    simulate(normal, MACHADO["deuteranopia"]).save(out / "preview_deuteranopia.png")
    simulate(normal, MACHADO["tritanopia"]).save(out / "preview_tritanopia.png")
    grayscale(normal).save(out / "preview_grayscale.png")
    for name in ["normal", "protanopia", "deuteranopia", "tritanopia", "grayscale"]:
        print(out / f"preview_{name}.png")


if __name__ == "__main__":
    main()
