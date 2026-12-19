"""What a download run did, and the exit code it ends with (docs/concepts/download).

A run reports every output it was asked for as one of:

* ``downloaded``    written in this run;
* ``present``      already on disk, valid and registered in the manifest: nothing was downloaded (a resumed run);
* ``failed``        not obtained, with the cause: a missing credential (the download cannot be completed without
  it), the source returned no data, the download or the write raised. Any other status a loader reports (the 100 m
  artefact's ``skipped`` included) is a failure too, with the reason it carries.

There is no ``not_requested``: a request that includes a time series without ``--years`` is refused before the run
starts (``runner.YearsRequired``), so no output of a run can be left out for want of a year.

Exit codes of ``malariasim download``:

* ``0`` (EXIT_COMPLETE): everything requested is downloaded or present and valid;
* ``2`` (EXIT_USAGE): the request was refused before anything was downloaded, because it includes a time series and
  names no ``--years`` (a Click usage error: no summary line is printed);
* ``4`` (EXIT_FAILED): at least one requested output failed, for whatever cause (a missing credential included).

Exit code ``3`` is not used: the command never returns it. It was the exit of an "omitted" outcome, which is
retired: an output that cannot be obtained is a failure of the download, so a caller that reads the exit code
sees one answer for one situation.

The last line the command prints is ``MALARIASIM_DOWNLOAD_SUMMARY <json>``, the summary of :func:`summarise`.
"""
from __future__ import annotations

import json
from typing import Any

EXIT_COMPLETE = 0
EXIT_USAGE = 2
EXIT_FAILED = 4
SUMMARY_MARKER = "MALARIASIM_DOWNLOAD_SUMMARY"

# the vocabulary of a run: the runner's own words and the older ones of the artefact report (lc_class_100m).
# Any other status is a failure: an output that is not known to have been obtained was not obtained.
# ("skipped" is the artefact's report of a missing credential: it falls into that rule.)
_STATUS = {
    "downloaded": "downloaded",
    "ok": "downloaded",
    "present": "present",
    "up to date": "present",
    "failed": "failed",
    "error": "failed",
}
_COUNTED = ("downloaded", "present", "failed")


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
    """The summary of a run: its status, its exit code, the count per status and every item with its cause.

    The run is ``complete`` (exit 0) only when no item failed; a dataset-level entry that is not an output
    (an unknown dataset, an artefact error) counts as one failed item, so it cannot pass silently.
    """
    items: dict[str, dict[str, Any]] = {}
    counts = {name: 0 for name in _COUNTED}
    for key, info in _flatten(results):
        status = _STATUS.get(str(info.get("status", "")), "failed")
        counts[status] += 1
        item: dict[str, Any] = {"status": status}
        if info.get("reason"):
            item["reason"] = str(info["reason"])
        items[key] = item
    if counts["failed"]:
        status, code = "failed", EXIT_FAILED
    else:
        status, code = "complete", EXIT_COMPLETE
    return {"status": status, "exit_code": code, "counts": counts, "items": items}


def summary_line(summary: dict[str, Any]) -> str:
    """The final line of the command: the marker and the summary as one line of JSON (sorted keys)."""
    return f"{SUMMARY_MARKER} {json.dumps(summary, sort_keys=True, ensure_ascii=False)}"


__all__ = [
    "EXIT_COMPLETE",
    "EXIT_USAGE",
    "EXIT_FAILED",
    "SUMMARY_MARKER",
    "summarise",
    "summary_line",
]
