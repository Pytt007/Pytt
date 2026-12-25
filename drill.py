#!/usr/bin/env python3
"""
Pytt Wi-Fi-Off Drill (drill.py)
Python 3 standard library only.
Proves that a full conversational turn (/chat -> /tts -> /hear) opens ZERO
outbound network connections outside localhost / 127.0.0.1.
Also proves the watcher works by failing and naming api.anthropic.com in --cloud mode,
and prints THE HONEST LIST derived directly from scanning the codebase.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import wave
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent
VIEWER_DIR = ROOT_DIR / "viewer"
CONFIG_PATH = ROOT_DIR / "config.json"
SERVER_URL = "http://127.0.0.1:4700"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "[::1]"}


def _http_json(method: str, path: str, body: dict[str, Any] | None = None, timeout: float = 120.0) -> tuple[int, dict[str, Any], dict[str, str]]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    req = urllib.request.Request(f"{SERVER_URL}{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
            return resp.status, json.loads(raw.decode("utf-8", errors="replace")), hdrs
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            parsed = json.loads(raw.decode("utf-8", errors="replace"))
        except Exception:
            parsed = {"raw": raw.decode("utf-8", errors="replace")}
        return e.code, parsed, {k.lower(): v for k, v in e.headers.items()}


def _http_raw(method: str, path: str, body: bytes | None = None, content_type: str | None = None, timeout: float = 120.0) -> tuple[int, bytes, dict[str, str]]:
    headers = {}
    if content_type:
        headers["Content-Type"] = content_type
    req = urllib.request.Request(f"{SERVER_URL}{path}", data=body, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read(), {k.lower(): v for k, v in resp.headers.items()}


def synthesize_offline_test_wav(sentence: str) -> bytes:
    """
    Generate a real spoken WAV strictly offline using the local OS synthesizer
    (Windows SAPI via PowerShell) when VoiceStudio is not running, so /hear can
    still be exercised end-to-end with zero network access.
    """
    if sys.platform == "win32":
        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
                tmp_path = tf.name
            safe_text = sentence.replace("'", "''")
            ps_script = (
                "Add-Type -AssemblyName System.Speech; "
                "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                "$v = $s.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -like 'fr*' } | Select-Object -First 1; "
                "if ($v) { $s.SelectVoice($v.VoiceInfo.Name) }; "
                f"$s.SetOutputToWaveFile('{tmp_path}'); "
                f"$s.Speak('{safe_text}'); "
                "$s.Dispose();"
            )
            res = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_script],
                capture_output=True,
                timeout=15,
            )
            if res.returncode == 0 and tmp_path and os.path.exists(tmp_path):
                data = Path(tmp_path).read_bytes()
                if len(data) > 1000:
                    return data
        except Exception:
            pass
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

    # Fallback: 1-second 16kHz mono PCM WAV
    n_frames = 16000
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(struct.pack("<" + "h" * n_frames, *([0] * n_frames)))
    return buf.getvalue()


def build_honest_list() -> list[str]:
    """
    Scan the actual codebase (config.json, *.py, viewer/*) for every feature or
    URL that still needs the internet — read from code, never from memory.
    """
    findings: list[str] = []

    # 1. Inspect config.json brains for non-local base URLs
    if CONFIG_PATH.exists():
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        for name, b in (cfg.get("brains") or {}).items():
            url = str(b.get("base_url", ""))
            host = (urllib.parse.urlparse(url).hostname or "").lower()
            if host and host not in LOCAL_HOSTS:
                key = str(b.get("api_key", ""))
                configured = bool(key) and key != "PUT-YOUR-KEY-HERE" and not key.startswith("PUT-YOUR-")
                state = "KEY CONFIGURED" if configured else "unplugged (placeholder key)"
                findings.append(
                    f"Cloud brain '{name}' ({b.get('model')}) -> {host} [{state}, defined in config.json]"
                )
        fish = (cfg.get("voice") or {}).get("fish_audio") or {}
        if fish:
            fk = str(fish.get("api_key", ""))
            f_conf = bool(fk) and not fk.startswith("PUT-YOUR-")
            findings.append(
                f"Cloud voice 'fish_audio' -> api.fish.audio [{'KEY CONFIGURED' if f_conf else 'unplugged (placeholder key)'}, defined in config.json]"
            )
        for sname, scfg in (cfg.get("integrations") or {}).items():
            if not isinstance(scfg, dict):
                continue
            vals = [str(v or "") for v in scfg.values()]
            s_conf = bool(vals) and all(v and not v.startswith("PUT-YOUR-") for v in vals)
            findings.append(
                f"External integration '{sname}' [{'CONFIGURED' if s_conf else 'unplugged (placeholder key)'}, defined in config.json]"
            )

    # 2. Scan Python source files for non-local outbound URLs or web search tools
    url_re = re.compile(r"https?://([a-zA-Z0-9._-]+)")
    py_external: dict[str, set[str]] = {}
    for py_file in sorted(ROOT_DIR.glob("*.py")):
        if py_file.name in ("drill.py", "preflight.py"):
            continue
        content = py_file.read_text(encoding="utf-8", errors="replace")
        for m in url_re.finditer(content):
            host = m.group(1).lower()
            if host not in LOCAL_HOSTS:
                py_external.setdefault(host, set()).add(py_file.name)

    for host, files in sorted(py_external.items()):
        findings.append(f"Referenced external host '{host}' in {', '.join(sorted(files))}")

    # 3. Check hear.py for one-time HuggingFace model download fallback
    hear_path = ROOT_DIR / "hear.py"
    if hear_path.exists():
        hear_src = hear_path.read_text(encoding="utf-8", errors="replace")
        if "local_files_only=False" in hear_src:
            findings.append(
                "One-time Whisper model download via HuggingFace Hub if weights are not yet cached in models/hf/ (hear.py: local_files_only=False fallback)"
            )

    # 4. Check viewer runtime files for any external URLs
    viewer_external: list[str] = []
    for ext in ("*.html", "*.js", "*.mjs", "*.css"):
        for f in VIEWER_DIR.rglob(ext):
            if "vendor" in f.parts:
                continue
            txt = f.read_text(encoding="utf-8", errors="replace")
            for m in url_re.finditer(txt):
                host = m.group(1).lower()
                if host not in LOCAL_HOSTS:
                    viewer_external.append(f"{f.relative_to(ROOT_DIR)} -> {host}")
    for item in viewer_external:
        findings.append(f"Viewer external URL: {item}")

    # 5. Explicitly verify whether any live web research tool exists in server.py
    srv_src = (ROOT_DIR / "server.py").read_text(encoding="utf-8", errors="replace") if (ROOT_DIR / "server.py").exists() else ""
    if "web_search" in srv_src or "duckduckgo" in srv_src or "tavily" in srv_src:
        findings.append("Live web search handler detected in server.py")
    else:
        findings.append("Live web research: NOT implemented in server.py (returns offline refusal via [NEEDS_CLOUD])")

    return findings


def run_drill(cloud_mode: bool = False, quiet: bool = False) -> tuple[bool, list[str], dict[str, Any]]:
    """
    Execute the Wi-Fi-Off Drill against the live running server.
    Returns (passed, external_hosts, details).
    """
    def log(msg: str) -> None:
        if not quiet:
            print(msg)

    # Check current brain, voice & online mode so local drill always tests 100% offline local mode and restores afterwards
    prev_voice_mode = "local"
    prev_brain_key = "local"
    prev_online_tools = False
    if not cloud_mode:
        try:
            _, st_info, _ = _http_json("GET", "/status")
            prev_voice_mode = str(st_info.get("voice_mode", "local"))
            prev_brain_key = str(st_info.get("brain_key", "local"))
            prev_online_tools = bool(st_info.get("online_tools", False))
            if prev_voice_mode != "local" or prev_brain_key != "local" or prev_online_tools:
                _http_json("POST", "/chat", {"question": "mode local"})
        except Exception:
            pass

    # Start a fresh turn in the watcher
    _http_json("POST", "/drill/reset", {})

    if cloud_mode:
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        claude_key = str((cfg.get("brains") or {}).get("claude", {}).get("api_key", ""))
        has_real_key = bool(claude_key) and claude_key != "PUT-YOUR-KEY-HERE" and not claude_key.startswith("PUT-YOUR-")
        if has_real_key:
            log("[drill:cloud] Switching to Claude via 'go cloud' and sending a real question...")
            _http_json("POST", "/chat", {"question": "go cloud"})
            _http_json("POST", "/chat", {"question": "Dis bonjour en une courte phrase."})
            # Switch back to local immediately afterwards
            _http_json("POST", "/chat", {"question": "switch to your local brain"})
        else:
            log("[drill:cloud] No real Anthropic key configured; probing api.anthropic.com through server netwatch (zero key transmitted)...")
            _http_json("POST", "/drill/cloud-probe", {})
    else:
        # 1. Send one real question through /chat
        question = "Bonjour Pytt, réponds en une phrase courte pour le test hors-ligne."
        st_chat, chat_res, _ = _http_json("POST", "/chat", {"question": question})
        if st_chat != 200 or not chat_res.get("answer"):
            raise RuntimeError(f"/chat failed during drill: status={st_chat}, body={chat_res}")
        answer = str(chat_res["answer"])
        log(f"[drill] /chat ({chat_res.get('seconds', '?')} s): {answer}")

        # 2. Speak the answer through /tts
        st_tts, tts_raw, tts_hdrs = _http_raw(
            "POST",
            "/tts",
            json.dumps({"text": answer}).encode("utf-8"),
            content_type="application/json",
        )
        voice_used = tts_hdrs.get("x-pytt-voice", "browser")
        if st_tts == 200 and "audio/wav" in tts_hdrs.get("content-type", ""):
            wav_bytes = tts_raw
            log(f"[drill] /tts returned WAV ({len(wav_bytes)} bytes, voice={voice_used})")
        else:
            wav_bytes = synthesize_offline_test_wav("Bonjour monsieur, le test local est complet.")
            log(f"[drill] /tts fallback ({voice_used}); synthesized local offline WAV ({len(wav_bytes)} bytes) for /hear")

        # 3. Feed that WAV back through /hear
        try:
            st_hear, hear_raw, _ = _http_raw("POST", "/hear?mode=large", wav_bytes, content_type="audio/wav")
            hear_res = json.loads(hear_raw.decode("utf-8", errors="replace"))
            log(f"[drill] /hear ({hear_res.get('seconds', '?')} s): {hear_res.get('text', '')!r}")
        except urllib.error.HTTPError as e:
            log(f"[drill] /hear unavailable (HTTP {e.code}), continuing connection audit.")

    # 4. Fetch /drill/connections and audit every non-local host
    _, conn_data, _ = _http_json("GET", "/drill/connections")
    server_conns = conn_data.get("server", [])
    browser_conns = conn_data.get("browser", [])

    external_hosts = sorted({
        str(e.get("host", "")).lower()
        for e in (server_conns + browser_conns)
        if e.get("host") and str(e.get("host", "")).lower() not in LOCAL_HOSTS
    })

    passed = len(external_hosts) == 0

    log("")
    log("=== WI-FI-OFF DRILL RESULT ===")
    log(f"Server connections logged : {len(server_conns)}")
    log(f"Browser resources logged  : {len(browser_conns)}")
    log(f"External (non-local) hosts: {external_hosts}")
    if passed:
        log("VERDICT: PASS (0 external hosts — nothing left this machine)")
    else:
        log(f"VERDICT: FAIL (external hosts contacted: {', '.join(external_hosts)})")

    log("")
    log("=== THE HONEST LIST (read from code) ===")
    for item in build_honest_list():
        log(f"  - {item}")

    # Restore previous brain, Fish Audio voice & online tools if active before the local offline drill
    if not cloud_mode:
        if prev_brain_key and prev_brain_key != "local":
            try:
                _http_json("POST", "/chat", {"question": f"passe sur {prev_brain_key}"})
            except Exception:
                pass
        if prev_voice_mode == "fish":
            try:
                _http_json("POST", "/chat", {"question": "utilise fish audio"})
            except Exception:
                pass
        if prev_online_tools:
            try:
                _http_json("POST", "/online/toggle", {"enabled": True})
            except Exception:
                pass

    return passed, external_hosts, conn_data


def main() -> int:
    parser = argparse.ArgumentParser(description="Pytt Wi-Fi-Off Drill")
    parser.add_argument(
        "--cloud",
        action="store_true",
        help="Run in cloud watcher-proof mode (expected to FAIL and name api.anthropic.com).",
    )
    args = parser.parse_args()
    passed, _hosts, _details = run_drill(cloud_mode=args.cloud, quiet=False)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
