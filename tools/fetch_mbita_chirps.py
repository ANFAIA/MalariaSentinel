"""Daily CHIRPS rainfall at Mbita Point for the persistence calibration (E24).

Writes two CSVs in ``mal-core/config/calibration/`` (the names ``E24.json`` reads):

* ``mbita_chirps3_1999-03_2000-02.csv``: 1999-03-01 to 2000-02-29 (366 days);
* ``mbita_chirps3_warmup_1999-01_1999-02.csv``: the 60 days before 1999-03-01
  (1998-12-31 to 1999-02-28; January and February alone are only 59 days).

Sources (``--source``):

* ``v3`` (default, the product the plan adopts): CHIRPS v3.0 final ``rnl`` from
  CHC, with the URL template of the loader ``mal_commonlib.data.loaders.chirps``.
  The loader downloads a whole global file (about 13 MB) per day, about 5.5 GB
  for this series, so one pixel of each file is read through GDAL ``/vsicurl/``
  range requests instead. Header ``source: chirps_v3_rnl``.
* ``v2``: CHIRPS v2.0 daily from the public Digital Earth Africa COG mirror
  (``deafrica-input-datasets`` on S3), the plan's fallback while v3.0 cannot be
  read. Header ``source: chirps_v2``.

The value is that of the 0.05 deg pixel containing the point. Requests are kept
to a few in parallel: CHC refuses connections from clients that send many.

Usage::

    uv run --project mal-core python tools/fetch_mbita_chirps.py [--source v2]
"""

from __future__ import annotations

import argparse
import datetime as dt
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import rasterio
from mal_commonlib.data.loaders.chirps import _daily_url_for

ROOT = Path(__file__).resolve().parents[1]
CALIB = ROOT / "mal-core" / "config" / "calibration"
OUT_MAIN = CALIB / "mbita_chirps3_1999-03_2000-02.csv"
OUT_WARMUP = CALIB / "mbita_chirps3_warmup_1999-01_1999-02.csv"
LAT, LON = -0.43, 34.21
START_MAIN = dt.date(1999, 3, 1)
END_MAIN = dt.date(2000, 2, 29)
WARMUP_DAYS = 60
V2_URL = ("https://deafrica-input-datasets.s3.af-south-1.amazonaws.com/rainfall_chirps_daily/"
          "{y}/{m:02d}/chirps-v2.0_{y}.{m:02d}.{d:02d}.tif")
WORKERS = {"v3": 2, "v2": 4}
SOURCES = {"v3": ("chirps_v3_rnl", "CHIRPS v3.0 final rnl daily (CHC)"),
           "v2": ("chirps_v2", "CHIRPS v2.0 daily (Digital Earth Africa mirror)")}
GDAL_ENV = {
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",     # without it GDAL lists the whole year folder and stalls
    "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif",
    "GDAL_HTTP_TIMEOUT": "30",
    "GDAL_HTTP_CONNECTTIMEOUT": "15",
}


def read_pixel(day: dt.date, source: str = "v3") -> float:
    """CHIRPS value (mm/day) of the pixel containing (LAT, LON) on ``day``."""
    if source == "v3":
        url = "/vsicurl/" + _daily_url_for(day.year, day.month, day.day, "v3.0", "rnl")
    else:
        url = "/vsicurl/" + V2_URL.format(y=day.year, m=day.month, d=day.day)
    last: Exception | None = None
    for _ in range(5):
        try:
            with rasterio.Env(**GDAL_ENV), rasterio.open(url) as src:
                row, col = src.index(LON, LAT)
                val = float(src.read(1, window=((row, row + 1), (col, col + 1)))[0, 0])
            if val < 0:                               # -9999 marks missing / ocean
                raise ValueError(f"nodata at {day}")
            return val
        except Exception as exc:  # noqa: BLE001 - retry transient network errors
            last = exc
    raise RuntimeError(f"could not read CHIRPS for {day}: {last}")


def write_csv(path: Path, days: list[dt.date], values: list[float], what: str, source: str) -> None:
    with path.open("w") as fh:
        fh.write(f"# source: {SOURCES[source][0]}\n")
        fh.write(f"# product: {SOURCES[source][1]}, 0.05 deg, mm/day\n")
        fh.write(f"# site: Mbita Point, lat {LAT}, lon {LON} (single pixel containing the point)\n")
        fh.write(f"# content: {what}\n")
        fh.write("date,rain_mm\n")
        for d, v in zip(days, values):
            fh.write(f"{d.isoformat()},{v:.3f}\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=sorted(SOURCES), default="v3")
    source = ap.parse_args().source
    first = START_MAIN - dt.timedelta(days=WARMUP_DAYS)
    days = [first + dt.timedelta(days=i) for i in range((END_MAIN - first).days + 1)]
    with ThreadPoolExecutor(max_workers=WORKERS[source]) as ex:
        vals = []
        for i, v in enumerate(ex.map(lambda d: read_pixel(d, source), days), 1):
            vals.append(v)
            if i % 50 == 0:
                print(f"  {i}/{len(days)} days", flush=True)
    write_csv(OUT_WARMUP, days[:WARMUP_DAYS], vals[:WARMUP_DAYS],
              f"warm-up, the {WARMUP_DAYS} days before 1999-03-01 ({days[0]} to {days[WARMUP_DAYS - 1]})", source)
    write_csv(OUT_MAIN, days[WARMUP_DAYS:], vals[WARMUP_DAYS:], "1999-03-01 to 2000-02-29", source)
    print(f"wrote {OUT_WARMUP.name} ({WARMUP_DAYS} days) and {OUT_MAIN.name} ({len(days) - WARMUP_DAYS} days)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
