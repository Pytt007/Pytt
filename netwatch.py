#!/usr/bin/env python3
"""
Outbound HTTP Watcher (netwatch.py)
Python 3 standard library only.
Wraps outbound HTTP/HTTPS connections opened by Jarvis server code so every
connection is logged with its host and reason for the Wi-Fi-Off Drill.
"""

from __future__ import annotations

import http.client
import threading
import time
import urllib.parse
import urllib.request
from typing import Any

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "[::1]"}

_lock = threading.Lock()
_turn_id = 1
_server_events: list[dict[str, Any]] = []
_browser_events: list[dict[str, Any]] = []
_tls = threading.local()
_hooked = False
_orig_http_connect = http.client.HTTPConnection.connect
_orig_https_connect = http.client.HTTPSConnection.connect


def is_local_host(host: str) -> bool:
    h = (host or "").strip().lower()
    if ":" in h and not h.startswith("["):
        h = h.split(":", 1)[0]
    return h in LOCAL_HOSTS


def record_server_connection(host: str, port: int | None, reason: str, url: str = "") -> None:
    clean_host = (host or "").strip().lower()
    entry = {
        "host": clean_host,
        "port": port,
        "reason": reason or "socket_connect",
        "url": url,
        "local": is_local_host(clean_host),
        "ts": round(time.time(), 3),
    }
    with _lock:
        _server_events.append(entry)


def install_socket_hook() -> None:
    """Hook http.client HTTP/HTTPS connections so no outbound call slips past."""
    global _hooked
    if _hooked:
        return

    def wrapped_http_connect(self: http.client.HTTPConnection) -> None:
        if not getattr(_tls, "suppress_lowlevel", False):
            record_server_connection(self.host, self.port, getattr(_tls, "reason", "http_connect"))
        return _orig_http_connect(self)

    def wrapped_https_connect(self: http.client.HTTPSConnection) -> None:
        if not getattr(_tls, "suppress_lowlevel", False):
            record_server_connection(self.host, self.port, getattr(_tls, "reason", "https_connect"))
        return _orig_https_connect(self)

    http.client.HTTPConnection.connect = wrapped_http_connect  # type: ignore[method-assign]
    http.client.HTTPSConnection.connect = wrapped_https_connect  # type: ignore[method-assign]
    _hooked = True


def urlopen(req: urllib.request.Request | str, reason: str = "http_request", timeout: float = 60.0):
    """Logged wrapper around urllib.request.urlopen."""
    url_str = req.full_url if isinstance(req, urllib.request.Request) else str(req)
    parsed = urllib.parse.urlparse(url_str)
    host = parsed.hostname or ""
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    record_server_connection(host, port, reason, url=url_str)
    prev_suppress = getattr(_tls, "suppress_lowlevel", False)
    prev_reason = getattr(_tls, "reason", None)
    _tls.suppress_lowlevel = True
    _tls.reason = reason
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    finally:
        _tls.suppress_lowlevel = prev_suppress
        _tls.reason = prev_reason


def reset_turn() -> int:
    """Start a fresh drill turn, clearing server and browser event logs."""
    global _turn_id
    with _lock:
        _turn_id += 1
        _server_events.clear()
        _browser_events.clear()
        return _turn_id


def record_browser_resources(entries: list[dict[str, Any]]) -> None:
    """Store browser performance resource timing entries reported by viewer."""
    cleaned: list[dict[str, Any]] = []
    for item in entries:
        raw_url = str(item.get("name", ""))
        if not raw_url:
            continue
        parsed = urllib.parse.urlparse(raw_url)
        if parsed.scheme not in ("http", "https", "ws", "wss"):
            continue
        host = (parsed.hostname or "").lower()
        cleaned.append({
            "host": host,
            "url": raw_url,
            "initiatorType": str(item.get("initiatorType", "")),
            "local": is_local_host(host),
            "duration_ms": round(float(item.get("duration", 0.0)), 2),
        })
    with _lock:
        _browser_events.clear()
        _browser_events.extend(cleaned)


def get_connections_snapshot() -> dict[str, Any]:
    """Return all server and browser connections recorded for the current turn."""
    with _lock:
        srv = list(_server_events)
        brw = list(_browser_events)
        tid = _turn_id

    external = sorted({
        e["host"]
        for e in (srv + brw)
        if e.get("host") and not is_local_host(e["host"])
    })
    return {
        "turn_id": tid,
        "server": srv,
        "browser": brw,
        "external_hosts": external,
    }
