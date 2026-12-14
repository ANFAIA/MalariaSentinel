"""Mechanical guard for the frozen layers (EGM + ATDD) of lc_class_fractions_100m.

* The sha256 of every frozen layer-1 to layer-3 file must match ``manifest.json``.
  A change to one of them is an amendment: see plan section 9 (change log) and the
  amendment procedure in docs/plans/in-process/lc_class_fractions_100m.md section 8.
* The network guard used by the offline tests must really block a connection.
"""
from __future__ import annotations

import hashlib
import json
import socket
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parents[1]
MANIFEST = Path(__file__).with_name("manifest.json")


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_frozen_layers_are_unchanged():
    """Every frozen file's sha256 equals the manifest. Layer 4 must not touch these files."""
    manifest = json.loads(MANIFEST.read_text())
    mismatches = []
    for rel, expected in sorted(manifest["files"].items()):
        path = TESTS / rel
        if not path.exists():
            mismatches.append(f"missing: {rel}")
        elif _digest(path) != expected:
            mismatches.append(f"changed: {rel}")
    assert not mismatches, (
        "frozen layer files changed (amendment required, see plan section 8): " + "; ".join(mismatches)
    )


@pytest.mark.offline
def test_network_guard_blocks_a_real_connection(offline_guard, monkeypatch):
    """The offline guard refuses a non-loopback connection and records it."""
    assert offline_guard.attempts == []  # nothing attempted yet: the recorder starts empty
    with pytest.raises(Exception, match="network access attempted"):
        socket.create_connection(("example.org", 443), timeout=1)
    assert offline_guard.attempts and "example.org" in offline_guard.attempts[0]


@pytest.mark.offline
@pytest.mark.parametrize("path", ["/vsicurl/https://example.org/x.tif", "https://example.org/x.tif"])
def test_gdal_remote_read_is_refused(offline_guard, path):
    """A real rasterio.open on a remote path fails under the guard, and the attempt is recorded."""
    import rasterio

    with pytest.raises(Exception, match="network access attempted"):
        rasterio.open(path)
    assert any("GDAL remote read" in a for a in offline_guard.attempts)
