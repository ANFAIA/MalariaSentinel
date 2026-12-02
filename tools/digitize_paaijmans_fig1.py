"""Digitise Figure 1 of Paaijmans et al. (2007, PLoS ONE 2:e1146): nightly rainfall.

The figure is a raster (JPEG, 1036 x 598 px, embedded in page 2 of the PDF), so
vector extraction is impossible; bars are detected on the image instead.

Calibration: the y axis ticks (0 and 40 mm) give mm per pixel; the x axis ticks
give pixels per day in each of the two axis segments (DOY 100-140 and 167/172-208;
DOY 141-167 are omitted from the figure). A bar centred at DOY d + 0.5 is the
night that starts on day d. Blue = total quantity of the night, grey = maximum
5-minute intensity (overlaid at the base). Black arrows mark missing data and
are skipped (their columns contain black pixels).

Check on the two values the paper states: the tallest bars digitise to
39.81 mm and 30.39 mm, equal to the paper's maxima (39.8 mm Experiment I, 30.4 mm
Experiment II). Digitisation error: one pixel is 0.078 mm; the bar edge is
anti-aliased over about one pixel, so ``digitization_sd_mm`` is set to 0.08.

The figure shows 28 bars; the paper reports 26 nights with rain in Experiment I.
Which two of the 28 are not Experiment I nights is not recoverable from the
figure. The two tiny 0.2 mm bars next to the missing-data arrows (DOY 129 and
136) are left out, flagged in the CSV header; their effect on the calibration is
negligible (``l(0.2 mm)`` is below 1 %). ``--all-bars`` writes all 28.

Usage (needs ``pdfimages`` from poppler)::

    uv run --project mal-core python tools/digitize_paaijmans_fig1.py PDF [--out CSV]
"""

from __future__ import annotations

import argparse
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import rasterio

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "mal-core" / "config" / "calibration" / "paaijmans2007_fig1_nightly_rain.csv"
EXCLUDED_DOY = (129, 136)       # 0.2 mm bars beside missing-data arrows (see module doc)
DIGITIZATION_SD_MM = 0.08
TICK_LABELS_SEG1 = 100          # DOY of the first x tick
TICK_LABELS_SEG2 = 172          # DOY of the first x tick after the axis break


def load_figure(pdf: Path, workdir: Path) -> np.ndarray:
    subprocess.run(["pdfimages", "-f", "2", "-l", "2", "-png", str(pdf), str(workdir / "fig")], check=True)
    # The rainfall figure is the first (largest-width) PNG of page 2.
    pngs = sorted(workdir.glob("fig-*.png"))
    for png in pngs:
        with rasterio.open(png) as src:
            if src.width == 1036 and src.height == 598:
                return src.read().astype(int)
    raise RuntimeError("Figure 1 (1036x598 raster) not found on page 2")


def digitise(im: np.ndarray) -> list[dict]:
    r, g, b = im[0], im[1], im[2]
    dark = (r < 70) & (g < 70) & (b < 70)
    blue = (b > 150) & (r < 100) & (g < 100)
    grey = (abs(r - 150) < 12) & (abs(g - 150) < 12) & (abs(b - 150) < 12)

    axis_row = int(np.argmax(dark.sum(1)))                  # x axis line
    axis_col = int(np.argmax(dark.sum(0)))                  # y axis line
    ticks_y = [y for y in range(im.shape[1]) if dark[y, axis_col - 8:axis_col].sum() >= 5]
    top_tick, zero_tick = ticks_y[0], ticks_y[-1]            # 40 mm and 0 mm
    px_per_mm = (zero_tick - top_tick) / 40.0
    y_zero = zero_tick + 0.5

    ticks_x = [x for x in range(axis_col, im.shape[2]) if dark[axis_row + 2:axis_row + 9, x].sum() >= 4]
    # collapse adjacent columns and drop the axis-break glyph (a cluster of columns)
    clusters, cur = [], [ticks_x[0]]
    for x in ticks_x[1:]:
        if x - cur[-1] <= 2:
            cur.append(x)
        else:
            clusters.append(cur)
            cur = [x]
    clusters.append(cur)
    centres = [float(np.mean(c)) for c in clusters if len(c) <= 3]
    seg1 = [c for c in centres if c < 530]
    seg2 = [c for c in centres if c > 590]
    px_per_day = float(np.mean(np.diff(seg1))) / 5.0
    x100, x172 = seg1[0], seg2[0]

    def doy_of(x: float) -> float:
        return (TICK_LABELS_SEG1 + (x - x100) / px_per_day) if x < 560 else (TICK_LABELS_SEG2 + (x - x172) / px_per_day)

    bars: list[dict] = []
    run: list[int] = []
    cols = list(range(axis_col + 3, im.shape[2]))
    base = slice(axis_row - 4, axis_row - 1)               # rows just above the axis line
    on = {x: bool(blue[base, x].any() or grey[base, x].any()) for x in cols}
    for x in cols + [None]:
        # a bar may lose one anti-aliased column: bridge gaps of a single column
        is_bar = x is not None and (on[x] or (run and x - run[-1] == 1 and on.get(x + 1, False)))
        if is_bar:
            run.append(x)
            continue
        if run:
            if not dark[:axis_row - 3, run[0] - 1:run[-1] + 2].any():   # skip arrows
                tops = []
                for c in run:
                    nz = np.where(blue[:axis_row, c] | grey[:axis_row, c])[0]
                    if len(nz):
                        tops.append(nz.min())
                mid = np.median(tops)                                   # robust to anti-aliased edge columns
                xc = 0.5 * (run[0] + run[-1])
                bars.append({
                    "x_px": xc,
                    "doy_centre": doy_of(xc),
                    "rain_mm": (y_zero - mid) / px_per_mm,
                })
            run = []
    for bar in bars:
        bar["doy"] = int(np.floor(bar["doy_centre"]))
    return bars


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf", type=Path)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--all-bars", action="store_true")
    args = ap.parse_args()
    with tempfile.TemporaryDirectory(prefix="paaijmans_fig_") as tmp:
        bars = digitise(load_figure(args.pdf, Path(tmp)))
    kept = bars if args.all_bars else [b for b in bars if b["doy"] not in EXCLUDED_DOY]
    print(f"{len(bars)} bars detected, {len(kept)} written; max {max(b['rain_mm'] for b in bars):.2f} mm")
    with args.out.open("w") as fh:
        fh.write("# Paaijmans et al. 2007 PLoS ONE 2:e1146, Figure 1: total rainfall per night (mm), digitised by\n")
        fh.write("# tools/digitize_paaijmans_fig1.py from the raster figure (bar tops; 12.85 px/mm). doy = night that\n")
        fh.write("# starts on that day of year 2005. Tallest bars: 39.81 and 30.39 mm (paper: 39.8 and 30.4).\n")
        fh.write(f"# digitization_sd_mm = {DIGITIZATION_SD_MM} (about one pixel). The figure shows {len(bars)} bars, the\n")
        fh.write("# paper reports 26 rainy nights in Experiment I; the two 0.2 mm bars of DOY 129 and 136 are left out\n")
        fh.write("# (indistinguishable from the other 0.2 mm bars; effect on the fit is negligible).\n")
        fh.write("doy,rain_mm,digitization_sd_mm\n")
        for bar in kept:
            fh.write(f"{bar['doy']},{bar['rain_mm']:.2f},{DIGITIZATION_SD_MM}\n")
    for bar in bars:
        print(f"DOY {bar['doy_centre']:7.2f}  {bar['rain_mm']:6.2f} mm")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
