#!/usr/bin/env python3
"""Preview of the zoom's scale: the cell view and the metric zoom of one cell, drawn by the page's own code.

The scenes are made by mal-ui/frontend/tools/scale_scene.ts: the drawing functions of the app (gif.ts drawDensity and
drawDetail, the metric window of scale.ts, the scale bar of scaleBar) run on a canvas that writes SVG, so the picture
cannot drift from the app. This script only runs node, then rasterises the SVG with rsvg-convert (or ImageMagick).

Writes, into --out (default mal-ui/tools/out):
  scale_cell.png    the whole cell (1 km x 1 km) with the scale bar of its true length
  scale_metric.png  a 12 m window on a swarm: 40 males spread inside the swarm radius, its capture zone, a pool
                    drawn at its real area, a flight, and the scale bar
The males' spread is an illustration (the engine keeps the site); the symbols of the mosquitoes and the people are
drawn larger than to scale. The bar is the true scale.

Usage: python3 mal-ui/tools/scale_preview.py [--out DIR]
Needs: node 22+ (for the .ts sources, as the tests), and rsvg-convert or magick.
"""
import argparse
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]          # mal-ui/
SCENE = ROOT / "frontend" / "tools" / "scale_scene.ts"
NAMES = ["scale_cell", "scale_metric"]


def rasterise(svg: pathlib.Path, png: pathlib.Path) -> None:
    rsvg = shutil.which("rsvg-convert")
    if rsvg is not None:
        cmd = [rsvg, "-o", str(png), str(svg)]
    else:
        magick = shutil.which("magick")
        if magick is None:
            sys.exit("need rsvg-convert or magick to rasterise the scenes")
        cmd = [magick, str(svg), str(png)]
    subprocess.run(cmd, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default=str(ROOT / "tools" / "out"), help="where the PNG files go")
    args = parser.parse_args()
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="scale_scene_") as tmp:
        tmpdir = pathlib.Path(tmp)
        subprocess.run(["node", str(SCENE), str(tmpdir)], check=True)
        for name in NAMES:
            rasterise(tmpdir / f"{name}.svg", out / f"{name}.png")
            print(out / f"{name}.png")


if __name__ == "__main__":
    main()
