#!/usr/bin/env python3
"""
Pytt Voice Bay (voice.py)
Python 3 standard library only. Soft-imported by server.py so Pytt boots fine without it.
Connects to local VoiceStudio on http://127.0.0.1:3900, pins the configured engine,
caches rendered WAVs on disk, keeps the model warm every 10 idle minutes,
and fails over cleanly within 1 second so Pytt can fall back to the browser voice.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import netwatch
import paths as pytt_paths

ROOT_DIR = pytt_paths.APP_DATA_DIR
CACHE_DIR = pytt_paths.TTS_CACHE_DIR
PIPER_EXE = pytt_paths.MODELS_DIR / "piper" / "bin" / "piper" / "piper.exe"
PIPER_MODEL = pytt_paths.MODELS_DIR / "piper" / "voices" / "fr_FR-tom-medium.onnx"
PIPER_VOICE_NAME = "piper-tom"
MAX_TTS_CHARS = 600
KEEPALIVE_IDLE_SECONDS = 600  # 10 minutes
HEALTH_TIMEOUT_SECONDS = 0.8  # Strictly < 1 second as required


def _clean_text_for_speech(text: str) -> str:
    """
    Strip XML tool calls, reasoning blocks, fenced code blocks, raw Windows paths,
    markdown formatting, URLs, and citations so TTS reads clean natural French ONLY.
    """
    s = str(text or "")
    # 1. Strip leaked XML tool calls / reasoning tags completely
    for tag in ("tool_call", "function", "parameter", "think", "thought", "reasoning", "invoke", "arg_key", "arg_value"):
        s = re.sub(rf"<\s*{tag}(?:\b[^>]*)?>[\s\S]*?<\s*/\s*{tag}\s*>", " ", s, flags=re.IGNORECASE)
        s = re.sub(rf"<\s*{tag}(?:\b[^>]*)?>[\s\S]*$", " ", s, flags=re.IGNORECASE)
        s = re.sub(rf"<\s*/\s*{tag}\s*>", " ", s, flags=re.IGNORECASE)
    # 2. Strip any fenced code blocks (never recite code aloud!)
    had_code_block = "```" in s
    s = re.sub(r"```[\s\S]*?```", " ", s)
    s = re.sub(r"```[\s\S]*$", " ", s)
    # 3. Strip any remaining XML/HTML tags & raw JSON tool payloads
    s = re.sub(r"</?[a-zA-Z][a-zA-Z0-9_=-]*(?:\s+[^>]*)?>", " ", s)
    s = re.sub(r'\{[^{}]*"(?:name|function|arguments|parameter|target)"[^{}]*\}', " ", s, flags=re.IGNORECASE)
    # 4. Shorten raw Windows paths (e.g. C:\Users\Demo\Documents\Rapport.docx -> Rapport)
    def _short_path(m: re.Match[str]) -> str:
        raw_p = m.group(0).rstrip(".,;:")
        parts = [p for p in re.split(r"[\\/]+", raw_p) if p]
        if not parts:
            return ""
        leaf = re.sub(r"\.[a-zA-Z0-9]{1,5}$", "", parts[-1])
        return leaf or parts[-1]
    s = re.sub(r"\b[A-Za-z]:\\[^\s\"'<>|]+", _short_path, s)
    # 5. Strip inline backtick code snippets that look like commands/code syntax
    s = re.sub(r"`([^`]+)`", lambda m: " " if re.search(r"[=<>{}\[\]\\/|;$]", m.group(1)) else m.group(1), s)
    # 6. Strip bracketed control tags, citations, URLs & markdown chars
    s = re.sub(r"\[(?:LAUNCH|CLOSE|MEDIA|SEARCH_PC|WEB_SEARCH|VISION|COUNT|OFFLINE)[^\]]*\]", " ", s, flags=re.IGNORECASE)
    s = re.sub(r"\[\d+\]", "", s)
    s = re.sub(r"https?://\S+", "", s)
    s = re.sub(r"[*_`#>|{}~\\]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    if not s and had_code_block:
        return "Voici le code affiché à l'écran."
    return s


class VoiceBay:
    def __init__(self, config: dict[str, Any] | None = None) -> None:
        cfg = config or {}
        self.url = str(cfg.get("url", "http://127.0.0.1:3900")).rstrip("/")
        self.engine = str(cfg.get("engine", "voxcpm2"))
        self.model_id = str(cfg.get("model_id", "voxcpm2"))
        self.profile_name = str(cfg.get("profile", "Pytt"))
        self.language = str(cfg.get("language", "fr"))
        self._apply_fish_config(cfg.get("fish_audio") or {})

        self._lock = threading.Lock()
        self._piper_lock = threading.Lock()
        self._engine_selected = False
        self._profile_id: str | None = None
        self._last_use_ts = time.time()
        self._last_health_ts = 0.0
        self._last_health_ok = False
        self._last_health_info: dict[str, Any] = {}
        self._stop_event = threading.Event()

        CACHE_DIR.mkdir(parents=True, exist_ok=True)

        # Try initial handshake non-fatally at boot
        if self.check_health(force=True):
            self._ensure_engine_and_profile()

        self._warmer_thread = threading.Thread(
            target=self._keepalive_loop,
            name="pytt-voice-keepalive",
            daemon=True,
        )
        self._warmer_thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def check_health(self, force: bool = False) -> bool:
        """Check VoiceStudio GET /health strictly within 1 second."""
        now = time.time()
        if not force and (now - self._last_health_ts) < 3.0:
            return self._last_health_ok

        req = urllib.request.Request(f"{self.url}/health", method="GET")
        ok = False
        info: dict[str, Any] = {}
        try:
            with netwatch.urlopen(req, reason="voice:health", timeout=HEALTH_TIMEOUT_SECONDS) as resp:
                if 200 <= resp.status < 300:
                    ok = True
                    raw = resp.read().decode("utf-8", errors="replace").strip()
                    if raw:
                        try:
                            info = json.loads(raw)
                        except json.JSONDecodeError:
                            info = {"raw": raw}
        except Exception:
            ok = False

        with self._lock:
            was_ok = self._last_health_ok
            self._last_health_ok = ok
            self._last_health_ts = time.time()
            self._last_health_info = info
            if not ok:
                # Reset pinned state so when engine restarts, we re-pin once per engine run
                self._engine_selected = False
                self._profile_id = None
            elif not was_ok and ok:
                self._engine_selected = False

        return ok

    def _apply_fish_config(self, fish_cfg: dict[str, Any]) -> None:
        self.fish_url = str(fish_cfg.get("url", "https://api.fish.audio/v1/tts"))
        self.fish_model = str(fish_cfg.get("model", "s3-pro"))
        self.fish_format = str(fish_cfg.get("format", "mp3"))
        self.fish_api_key = str(fish_cfg.get("api_key", ""))
        self.fish_ref_id = str(fish_cfg.get("reference_id", ""))

    def reload_config(self, cfg: dict[str, Any] | None) -> None:
        """Hot-reload voice settings when config.json changes on disk."""
        c = cfg or {}
        with self._lock:
            self.url = str(c.get("url", self.url)).rstrip("/")
            self.engine = str(c.get("engine", self.engine))
            self.model_id = str(c.get("model_id", self.model_id))
            self.profile_name = str(c.get("profile", self.profile_name))
            self.language = str(c.get("language", self.language))
            self._apply_fish_config(c.get("fish_audio") or {})

    def fish_configured(self) -> bool:
        k = self.fish_api_key.strip()
        return bool(k) and not k.startswith("PUT-YOUR-")

    def _fish_reference_id(self) -> str:
        r = self.fish_ref_id.strip()
        return "" if (not r or r.startswith("PUT-YOUR-")) else r

    def synthesize_fish_audio(self, text: str, use_cache: bool = True) -> tuple[bytes | None, str, str, dict[str, Any]]:
        """
        Fish Audio cloud TTS (https://api.fish.audio/v1/tts, header `model: s3-pro`).
        STRICT OFFLINE LAW: never opens any network connection unless a real API key
        is present in config.json AND Fish Audio mode is explicitly active.
        Disk-caches rendered audio in .cache/tts/ on D: so repeated lines cost 0 credit.
        """
        clean = " ".join((text or "").strip().split())
        if not clean or not self.fish_configured():
            return None, "application/json", "browser", {"fallback": True, "reason": "fish_audio_not_configured"}
        if len(clean) > MAX_TTS_CHARS:
            clean = clean[:MAX_TTS_CHARS].rsplit(" ", 1)[0]

        t0 = time.perf_counter()
        ref_id = self._fish_reference_id()
        fmt = self.fish_format if self.fish_format in ("mp3", "wav", "opus") else "mp3"
        ctype_map = {"mp3": "audio/mpeg", "wav": "audio/wav", "opus": "audio/ogg"}
        ctype = ctype_map[fmt]

        digest = hashlib.sha256(f"fish|{self.fish_model}|{ref_id}|{fmt}|{clean}".encode("utf-8")).hexdigest()
        cache_file = CACHE_DIR / f"fish-{digest}.{fmt}"
        if use_cache and cache_file.exists():
            data = cache_file.read_bytes()
            if len(data) > 256:
                return data, ctype, f"fish:{self.fish_model}", {"cached": True, "seconds": round(time.perf_counter() - t0, 3)}

        body_dict: dict[str, Any] = {
            "text": clean,
            "format": fmt,
            "latency": "balanced",
        }
        if ref_id:
            body_dict["reference_id"] = ref_id

        req = urllib.request.Request(
            self.fish_url,
            data=json.dumps(body_dict).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.fish_api_key.strip()}",
                "Content-Type": "application/json",
                "model": self.fish_model,
                "User-Agent": "Pytt-Local/1.0",
            },
            method="POST",
        )
        try:
            with netwatch.urlopen(req, reason="voice:fish_audio", timeout=25.0) as resp:
                audio_bytes = resp.read()
        except urllib.error.HTTPError as exc:
            err_map = {
                401: "fish_invalid_api_key (HTTP 401)",
                402: "fish_no_credits (HTTP 402)",
                403: "fish_forbidden (HTTP 403)",
                404: "fish_invalid_reference_id (HTTP 404)",
            }
            reason = err_map.get(exc.code, f"fish_http_{exc.code}")
            return None, "application/json", "browser", {
                "fallback": True,
                "reason": reason,
                "http_status": exc.code,
                "seconds": round(time.perf_counter() - t0, 3),
            }
        except Exception as exc:
            return None, "application/json", "browser", {
                "fallback": True,
                "reason": f"fish_audio_failed: {exc}",
                "seconds": round(time.perf_counter() - t0, 3),
            }

        if not audio_bytes or len(audio_bytes) < 256:
            return None, "application/json", "browser", {"fallback": True, "reason": "fish_audio_empty"}

        if use_cache:
            try:
                tmp = cache_file.with_suffix(f".{fmt}.tmp")
                tmp.write_bytes(audio_bytes)
                tmp.replace(cache_file)
            except Exception:
                pass

        return audio_bytes, ctype, f"fish:{self.fish_model}", {
            "cached": False,
            "seconds": round(time.perf_counter() - t0, 3),
        }

    def piper_available(self) -> bool:
        return PIPER_EXE.exists() and PIPER_MODEL.exists()

    def synthesize_piper(self, text: str, use_cache: bool = True) -> tuple[bytes | None, str, dict[str, Any]]:
        """
        100% offline local neural French TTS via Piper (models stored on D:).
        Zero network traffic, disk-cached in .cache/tts/, zero console flash on Windows.
        """
        clean = _clean_text_for_speech(text)
        if not clean or not self.piper_available():
            return None, "browser", {"fallback": True, "reason": "piper_unavailable"}
        if len(clean) > MAX_TTS_CHARS:
            clean = clean[:MAX_TTS_CHARS].rsplit(" ", 1)[0]

        t0 = time.perf_counter()
        digest = hashlib.sha256(f"piper|{PIPER_VOICE_NAME}|{clean}".encode("utf-8")).hexdigest()
        cache_file = CACHE_DIR / f"piper-{digest}.wav"
        if use_cache and cache_file.exists():
            data = cache_file.read_bytes()
            if len(data) > 44:
                self._last_use_ts = time.time()
                return data, f"local:{PIPER_VOICE_NAME}", {
                    "cached": True,
                    "seconds": round(time.perf_counter() - t0, 3),
                }

        tmp_wav: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".wav", dir=str(CACHE_DIR), delete=False) as tf:
                tmp_wav = Path(tf.name)
            creationflags = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW
            with self._piper_lock:
                proc = subprocess.run(
                    [str(PIPER_EXE), "--model", str(PIPER_MODEL), "--output_file", str(tmp_wav)],
                    input=clean.encode("utf-8"),
                    capture_output=True,
                    timeout=30,
                    creationflags=creationflags,
                )
            if proc.returncode != 0 or not tmp_wav.exists():
                return None, "browser", {
                    "fallback": True,
                    "reason": f"piper_rc_{proc.returncode}",
                    "seconds": round(time.perf_counter() - t0, 3),
                }
            wav_bytes = tmp_wav.read_bytes()
            if len(wav_bytes) <= 44:
                return None, "browser", {"fallback": True, "reason": "piper_empty_wav"}
            if use_cache:
                try:
                    tmp_wav.replace(cache_file)
                    tmp_wav = None
                except Exception:
                    pass
            self._last_use_ts = time.time()
            return wav_bytes, f"local:{PIPER_VOICE_NAME}", {
                "cached": False,
                "seconds": round(time.perf_counter() - t0, 3),
            }
        except Exception as exc:
            return None, "browser", {
                "fallback": True,
                "reason": f"piper_failed: {exc}",
                "seconds": round(time.perf_counter() - t0, 3),
            }
        finally:
            if tmp_wav and tmp_wav.exists():
                try:
                    tmp_wav.unlink()
                except OSError:
                    pass

    def status(self) -> dict[str, Any]:
        healthy = self.check_health(force=True)
        piper_ok = self.piper_available()
        return {
            "available": healthy or piper_ok,
            "voicestudio_available": healthy,
            "piper_available": piper_ok,
            "piper_voice": PIPER_VOICE_NAME if piper_ok else None,
            "url": self.url,
            "engine": self.engine if healthy else (PIPER_VOICE_NAME if piper_ok else self.engine),
            "model_id": self.model_id if healthy else ("fr_FR-tom-medium" if piper_ok else self.model_id),
            "profile": self.profile_name,
            "profile_id": self._profile_id,
            "language": self.language,
            "engine_selected": self._engine_selected,
            "fish_audio_configured": self.fish_configured(),
            "health": self._last_health_info,
        }

    def _ensure_engine_and_profile(self) -> bool:
        """Pin the configured engine once per engine run and resolve profile ID by name."""
        with self._lock:
            need_select = not self._engine_selected
            need_profile = not self._profile_id

        if need_select:
            payload = json.dumps({
                "family": "tts",
                "backend_id": self.engine,
                "model_id": self.model_id,
            }).encode("utf-8")
            req = urllib.request.Request(
                f"{self.url}/engines/select",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with netwatch.urlopen(req, reason="voice:select_engine", timeout=5.0) as resp:
                    if 200 <= resp.status < 300:
                        with self._lock:
                            self._engine_selected = True
            except Exception:
                return False

        if need_profile:
            req = urllib.request.Request(f"{self.url}/profiles", method="GET")
            try:
                with netwatch.urlopen(req, reason="voice:list_profiles", timeout=3.0) as resp:
                    data = json.loads(resp.read().decode("utf-8", errors="replace"))
                profiles = data if isinstance(data, list) else data.get("profiles", data.get("data", []))
                found_id = None
                target = self.profile_name.strip().lower()
                for item in profiles:
                    if not isinstance(item, dict):
                        continue
                    name = str(item.get("name", item.get("profile_name", ""))).strip().lower()
                    if name == target:
                        found_id = str(item.get("id", item.get("profile_id", "")))
                        break
                if not found_id and profiles and isinstance(profiles[0], dict):
                    # Fallback to first available profile if exact name isn't created yet
                    found_id = str(profiles[0].get("id", profiles[0].get("profile_id", "")))
                if found_id:
                    with self._lock:
                        self._profile_id = found_id
            except Exception:
                return False

        return bool(self._engine_selected and self._profile_id)

    def _cache_path(self, text: str) -> Path:
        key_src = f"{self.profile_name}|{self.engine}|{self.model_id}|{self.language}|{text}"
        digest = hashlib.sha256(key_src.encode("utf-8")).hexdigest()
        return CACHE_DIR / f"{digest}.wav"

    def synthesize(self, text: str, use_cache: bool = True) -> tuple[bytes | None, str, dict[str, Any]]:
        """
        Synthesize speech via VoiceStudio.
        Returns (wav_bytes_or_None, voice_header, meta).
        When VoiceStudio is unavailable, returns (None, "browser", meta) cleanly.
        """
        clean = " ".join((text or "").strip().split())
        if not clean:
            return None, "browser", {"error": "empty_text"}
        if len(clean) > MAX_TTS_CHARS:
            clean = clean[:MAX_TTS_CHARS].rsplit(" ", 1)[0]

        t0 = time.perf_counter()

        # Try VoiceStudio first when live; otherwise seamlessly use local neural Piper TTS on D:
        if not self.check_health(force=False):
            if self.piper_available():
                return self.synthesize_piper(clean, use_cache=use_cache)
            return None, "browser", {
                "fallback": True,
                "reason": "voicestudio_unavailable",
                "seconds": round(time.perf_counter() - t0, 3),
            }

        cache_file = self._cache_path(clean)
        if use_cache and cache_file.exists():
            wav_bytes = cache_file.read_bytes()
            if len(wav_bytes) > 44:
                self._last_use_ts = time.time()
                return wav_bytes, f"local:{self.profile_name}", {
                    "cached": True,
                    "seconds": round(time.perf_counter() - t0, 3),
                }

        if not self._ensure_engine_and_profile():
            return None, "browser", {
                "fallback": True,
                "reason": "engine_or_profile_not_ready",
                "seconds": round(time.perf_counter() - t0, 3),
            }

        payload = json.dumps({
            "model": self.model_id,
            "input": clean,
            "voice": self._profile_id,
            "response_format": "wav",
            "language": self.language,
        }).encode("utf-8")

        req = urllib.request.Request(
            f"{self.url}/v1/audio/speech",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with netwatch.urlopen(req, reason="voice:tts", timeout=45.0) as resp:
                wav_bytes = resp.read()
        except Exception as exc:
            with self._lock:
                self._last_health_ok = False
                self._engine_selected = False
            return None, "browser", {
                "fallback": True,
                "reason": f"tts_request_failed: {exc}",
                "seconds": round(time.perf_counter() - t0, 3),
            }

        if not wav_bytes or len(wav_bytes) < 44:
            return None, "browser", {
                "fallback": True,
                "reason": "empty_wav",
                "seconds": round(time.perf_counter() - t0, 3),
            }

        if use_cache:
            try:
                tmp = cache_file.with_suffix(".wav.tmp")
                tmp.write_bytes(wav_bytes)
                tmp.replace(cache_file)
            except Exception:
                pass

        self._last_use_ts = time.time()
        return wav_bytes, f"local:{self.profile_name}", {
            "cached": False,
            "seconds": round(time.perf_counter() - t0, 3),
        }

    def _keepalive_loop(self) -> None:
        """Every 10 idle minutes, render 'Standing by.' and discard to keep engine warm."""
        while not self._stop_event.wait(timeout=30.0):
            if (time.time() - self._last_use_ts) >= KEEPALIVE_IDLE_SECONDS:
                if self.check_health(force=True) and self._ensure_engine_and_profile():
                    self.synthesize("Standing by.", use_cache=False)
                else:
                    self._last_use_ts = time.time()
