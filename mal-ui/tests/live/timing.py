# SPDX-License-Identifier: MIT
"""Phase timing of the live-scenario drivers (off unless ``MAL_UI_TIMING=1``).

``with timed("name"):`` accumulates the wall time and the count of a phase; ``report()`` prints the totals at exit,
per phase and per test (the test is read from ``PYTEST_CURRENT_TEST``). Changes no behaviour: it only measures.
"""
from __future__ import annotations

import atexit
import collections
import functools
import os
import sys
import time
from contextlib import contextmanager

ENABLED = os.environ.get("MAL_UI_TIMING") == "1"
_total: dict = collections.defaultdict(lambda: [0, 0.0])
_per_test: dict = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0.0]))


def _test() -> str:
    cur = os.environ.get("PYTEST_CURRENT_TEST", "-")
    return cur.split(" ")[0].rsplit("::", 1)[-1] if cur != "-" else "-"


@contextmanager
def timed(name: str):
    if not ENABLED:
        yield
        return
    start = time.perf_counter()
    try:
        yield
    finally:
        dt = time.perf_counter() - start
        _total[name][0] += 1
        _total[name][1] += dt
        slot = _per_test[_test()][name]
        slot[0] += 1
        slot[1] += dt


def traced(name: str):
    """Decorator: the whole call of the function is one phase ``name``."""
    def deco(fn):
        @functools.wraps(fn)
        def inner(*args, **kwargs):
            with timed(name):
                return fn(*args, **kwargs)
        return inner
    return deco


def report() -> None:
    if not ENABLED or not _total:
        return
    out = sys.__stderr__
    print("\n=== phase timing (MAL_UI_TIMING) totals ===", file=out)
    for name, (n, s) in sorted(_total.items(), key=lambda kv: -kv[1][1]):
        print(f"{s:10.2f} s  {n:7d} x  {name}", file=out)
    print("=== phase timing per test (top phases) ===", file=out)
    for test, phases in sorted(_per_test.items(), key=lambda kv: -sum(v[1] for v in kv[1].values())):
        top = sorted(phases.items(), key=lambda kv: -kv[1][1])[:4]
        body = ", ".join(f"{k}={v[1]:.1f}s/{v[0]}" for k, v in top)
        print(f"{sum(v[1] for v in phases.values()):8.1f} s  {test}: {body}", file=out)


atexit.register(report)
