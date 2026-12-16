"""What a download run did, and the exit code it ends with (docs/concepts/download).

A run reports every output it was asked for as one of:

* ``downloaded``    written in this run;
* ``present``      already on disk, valid and registered in the manifest: nothing was downloaded (a resumed run);
* ``omitted``       not downloaded, with the cause (missing credentials, the source returned no data);
* ``failed``        the download or the write raised, with the cause;
* ``not_requested`` a time series without ``--years``: it cannot be asked for, and is not an omission.

Exit codes of ``malariasim download``:

* ``0`` (EXIT_COMPLETE): everything requested is downloaded or present and valid;
* ``3`` (EXIT_OMITTED): nothing failed, but at least one requested output was omitted;
* ``4`` (EXIT_FAILED): at least one requested output failed (it wins over an omission).

The last line the command prints is ``MALARIASIM_DOWNLOAD_SUMMARY <json>``, the summary of :func:`summarise`.
"""
from __future__ import annotations

import json
from typing import Any

EXIT_COMPLETE = 0
EXIT_OMITTED = 3
EXIT_FAILED = 4
SUMMARY_MARKER = "MALARIASIM_DOWNLOAD_SUMMARY"

# the vocabulary of a run: the runner's own words and the older ones of the artefact report (lc_class_100m)
_STATUS = {
    "downloaded": "downloaded",
    "ok": "downloaded",
    "present": "present",
    "up to date": "present",
    "omitted": "omitted",
    "skipped": "omitted",
    "failed": "failed",
    "error": "failed",
    "not_requested": "not_requested",
}


def _flatten(results: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """``(key, info)`` per requested output: ``dataset.output`` for an output, the name for a flat entry."""
    items: list[tuple[str, dict[str, Any]]] = []
    for name, entry in results.items():
        outputs = entry.get("outputs")
        if outputs is None:
            items.append((name, entry))
        else:
            items.extend((f"{name}.{out}", info) for out, info in outputs.items())
    return items


def summarise(results: dict[str, Any]) -> dict[str, Any]:
    """The summary of a run: its status, its exit code, the count per status and every item with its cause."""
    items: dict[str, dict[str, Any]] = {}
    counts = {"downloaded": 0, "present": 0, "omitted": 0, "failed": 0, "not_requested": 0}
    for key, info in _flatten(results):
        status = _STATUS.get(str(info.get("status", "")), "failed")
        counts[status] += 1
        item: dict[str, Any] = {"status": status}
        if info.get("reason"):
            item["reason"] = str(info["reason"])
        items[key] = item
    if counts["failed"]:
        status, code = "failed", EXIT_FAILED
    elif counts["omitted"]:
        status, code = "omitted", EXIT_OMITTED
    else:
        status, code = "complete", EXIT_COMPLETE
    return {"status": status, "exit_code": code, "counts": counts, "items": items}


def summary_line(summary: dict[str, Any]) -> str:
    """The final line of the command: the marker and the summary as one line of JSON (sorted keys)."""
    return f"{SUMMARY_MARKER} {json.dumps(summary, sort_keys=True, ensure_ascii=False)}"


__all__ = [
    "EXIT_COMPLETE",
    "EXIT_FAILED",
    "EXIT_OMITTED",
    "SUMMARY_MARKER",
    "summarise",
    "summary_line",
]
