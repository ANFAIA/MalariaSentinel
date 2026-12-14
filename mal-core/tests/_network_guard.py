"""Layer 3 guard: any attempt to reach a host that is not loopback fails the test.

Installed for the tests of ingest and download (see ``conftest.py``). Every
attempt is recorded in ``NetworkGuard.attempts`` so that a test can assert
that none happened. The guard covers Python-level sockets (which requests,
urllib, urllib3, the Earth Engine client and geopandas/fiona use for HTTP),
name resolution, and ``urllib.request.urlopen``. GDAL's own /vsicurl/ client
is disabled through its environment variables (see ``install``).
"""
from __future__ import annotations

import re
import socket
import urllib.request

_LOOPBACK = {"127.0.0.1", "::1", "localhost"}
_REMOTE = re.compile(r"^(/vsi(curl|s3|gs|az|adls|oss|swift)/|https?://)")


class NetworkAttempt(RuntimeError):
    """Raised instead of opening a connection."""


def _is_loopback(address) -> bool:
    if isinstance(address, str):  # AF_UNIX path
        return True
    host = address[0] if isinstance(address, tuple) else address
    return str(host) in _LOOPBACK


class NetworkGuard:
    def __init__(self) -> None:
        self.attempts: list[str] = []

    def _deny(self, what: str) -> None:
        self.attempts.append(what)
        raise NetworkAttempt(f"network access attempted: {what}")

    def install(self, monkeypatch) -> None:
        guard = self
        orig_connect = socket.socket.connect
        orig_connect_ex = socket.socket.connect_ex

        def connect(sock, address):
            if _is_loopback(address):
                return orig_connect(sock, address)
            guard._deny(f"connect {address!r}")

        def connect_ex(sock, address):
            if _is_loopback(address):
                return orig_connect_ex(sock, address)
            guard._deny(f"connect_ex {address!r}")

        def getaddrinfo(host, *args, **kwargs):
            if host is None or str(host) in _LOOPBACK:
                return socket.getaddrinfo_orig(host, *args, **kwargs)
            guard._deny(f"resolve {host!r}")

        def urlopen(url, *args, **kwargs):
            guard._deny(f"urlopen {url!r}")

        monkeypatch.setattr(socket.socket, "connect", connect)
        monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
        if not hasattr(socket, "getaddrinfo_orig"):
            socket.getaddrinfo_orig = socket.getaddrinfo
        monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
        monkeypatch.setattr(urllib.request, "urlopen", urlopen)
        # GDAL reads remote paths (/vsicurl/, /vsis3/, ...) with its own HTTP client, which Python
        # sockets do not see. Three layers: no remote extension is allowed, every HTTP request goes
        # to a closed loopback port (fails at once), and rasterio.open refuses remote paths itself.
        monkeypatch.setenv("CPL_VSIL_CURL_ALLOWED_EXTENSIONS", "")
        monkeypatch.setenv("GDAL_HTTP_PROXY", "http://127.0.0.1:9")
        monkeypatch.setenv("GDAL_HTTP_MAX_RETRY", "0")
        monkeypatch.setenv("GDAL_HTTP_TIMEOUT", "1")
        monkeypatch.setenv("PROJ_NETWORK", "OFF")
        try:
            import rasterio
        except ImportError:  # rasterio is a mal-core dependency; kept defensive for partial installs
            rasterio = None
        if rasterio is not None:
            orig_open = rasterio.open

            def open_(fp, *args, **kwargs):
                if isinstance(fp, str) and _REMOTE.match(fp):
                    guard._deny(f"GDAL remote read {fp!r}")
                return orig_open(fp, *args, **kwargs)

            monkeypatch.setattr(rasterio, "open", open_)
