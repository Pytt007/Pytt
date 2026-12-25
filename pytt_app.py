#!/usr/bin/env python3
"""
Pytt Desktop Application Entrypoint (pytt_app.py)
Used by the compiled Windows executable (Pytt.exe) created via PyInstaller:
  1. Ensures Ollama is running if installed locally
  2. Starts Pytt's local HTTP server (127.0.0.1:4700) in-process if not already up
  3. Opens Pytt in a clean standalone app window (Chrome/Edge --app) or default browser
  4. Keeps serving cleanly in the background until closed
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

import paths as pytt_paths

SERVER_URL = "http://127.0.0.1:4700"


def _is_http_up(url: str, timeout: float = 1.2) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return 200 <= r.status < 500
    except Exception:
        return False


def _find_chromium_app_browser() -> str | None:
    candidates = [
        os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
    ]
    for c in candidates:
        if os.path.isfile(c):
            return c
    return None


def _start_ollama_if_installed() -> None:
    if _is_http_up("http://127.0.0.1:11434/api/tags", timeout=0.8):
        return
    candidates = [
        Path(os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe")),
        Path(r"D:\Applications\Ollama\ollama.exe"),
    ]
    for exe in candidates:
        if exe.is_file():
            env = dict(os.environ)
            env.setdefault("OLLAMA_MODELS", str(pytt_paths.MODELS_DIR / "ollama"))
            try:
                subprocess.Popen(
                    [str(exe), "serve"],
                    env=env,
                    creationflags=0x08000000 if sys.platform == "win32" else 0,
                )
            except Exception:
                pass
            return


def _open_pytt_window() -> None:
    browser = _find_chromium_app_browser()
    if browser:
        profile = pytt_paths.CACHE_DIR / "pytt-app-profile"
        profile.mkdir(parents=True, exist_ok=True)
        try:
            subprocess.Popen([
                browser,
                f"--app={SERVER_URL}",
                f"--user-data-dir={profile}",
                "--window-size=1380,880",
            ])
            return
        except Exception:
            pass
    webbrowser.open(SERVER_URL)


def _ensure_stdio() -> None:
    """In PyInstaller console=False Windows builds, sys.stdout/stderr are None."""
    if sys.stdout is None or sys.stderr is None:
        try:
            pytt_paths.ensure_user_dirs()
            log_fh = open(pytt_paths.CACHE_DIR / "pytt-app.log", "a", encoding="utf-8", errors="replace")
            if sys.stdout is None:
                sys.stdout = log_fh
            if sys.stderr is None:
                sys.stderr = log_fh
        except Exception:
            devnull = open(os.devnull, "w", encoding="utf-8")
            if sys.stdout is None:
                sys.stdout = devnull
            if sys.stderr is None:
                sys.stderr = devnull


def main() -> int:
    server_only = "--server-only" in sys.argv[1:]
    pytt_paths.ensure_user_dirs()
    _ensure_stdio()
    os.environ.setdefault("HF_HOME", str(pytt_paths.MODELS_DIR / "hf"))
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    os.environ.setdefault("OLLAMA_MODELS", str(pytt_paths.MODELS_DIR / "ollama"))

    # If Pytt server is already running (e.g. second click on Desktop icon), just open/focus UI!
    if _is_http_up(f"{SERVER_URL}/health", timeout=1.2):
        if not server_only:
            _open_pytt_window()
        return 0

    _start_ollama_if_installed()

    # Open window automatically as soon as local server responds on 127.0.0.1:4700
    if not server_only:
        def _wait_and_open() -> None:
            for _ in range(90):
                if _is_http_up(f"{SERVER_URL}/health", timeout=1.0):
                    _open_pytt_window()
                    return
                time.sleep(0.5)

        threading.Thread(target=_wait_and_open, daemon=True).start()

    import server as pytt_server
    return int(pytt_server.main() or 0)


if __name__ == "__main__":
    raise SystemExit(main())
