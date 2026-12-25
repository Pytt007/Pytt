#!/usr/bin/env python3
"""
Pytt Hearing Bay (hear.py)
Local speech-to-text using mlx_whisper on Apple Silicon and faster_whisper on Windows/Linux.
Soft-imported by server.py so Pytt boots fine without it.
Loads both models ONCE at boot, keeps them in memory, and warms each with 1 second of silence.
Decodes PCM WAV buffers directly to 16 kHz float32 numpy arrays so it never depends on PyAV/ffmpeg.
"""

from __future__ import annotations

import io
import json
import os
import platform
import re
import struct
import sys
import tempfile
import threading
import time
import unicodedata
import urllib.request
import uuid
import wave
from pathlib import Path
from typing import Any

import netwatch

HALLUCINATION_SUBSTRINGS = (
    "sous-titrage",
    "sous titrage",
    "radio-canada",
    "radio canada",
    "amara.org",
    "merci d'avoir regarde",
    "merci davoir regarde",
    "sous-titres realises",
    "sous titres realises",
)


def clean_whisper_hallucination(text: str) -> str:
    raw = (text or "").strip()
    if not raw:
        return ""
    nfkd = unicodedata.normalize("NFKD", raw.lower())
    norm = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    norm_clean = re.sub(r"[^a-z0-9\s'-]", " ", norm)
    norm_clean = re.sub(r"\s+", " ", norm_clean).strip()
    if len(norm_clean) < 2:
        return ""
    for bad in HALLUCINATION_SUBSTRINGS:
        if bad in norm_clean:
            return ""
    return raw

import paths as pytt_paths

ROOT_DIR = pytt_paths.APP_DATA_DIR
MODELS_HF_DIR = pytt_paths.MODELS_DIR / "hf"

# Keep HuggingFace / faster-whisper downloads inside the portable models/hf directory
if not os.environ.get("HF_HOME"):
    MODELS_HF_DIR.mkdir(parents=True, exist_ok=True)
    os.environ["HF_HOME"] = str(MODELS_HF_DIR)
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

IS_APPLE_SILICON = sys.platform == "darwin" and platform.machine().lower() == "arm64"

MLX_REPO_MAP = {
    "large-v3-turbo": "mlx-community/whisper-large-v3-turbo",
    "large-v3": "mlx-community/whisper-large-v3-mlx",
    "medium": "mlx-community/whisper-medium-mlx",
    "small": "mlx-community/whisper-small-mlx",
    "base": "mlx-community/whisper-base-mlx",
    "tiny": "mlx-community/whisper-tiny-mlx",
}

FASTER_SIZE_MAP = {
    "mlx-community/whisper-large-v3-turbo": "large-v3-turbo",
    "mlx-community/whisper-large-v3-mlx": "large-v3",
    "mlx-community/whisper-medium-mlx": "medium",
    "mlx-community/whisper-small-mlx": "small",
    "mlx-community/whisper-base-mlx": "base",
    "mlx-community/whisper-tiny-mlx": "tiny",
}


def _make_silence_wav_bytes(duration_sec: float = 1.0, sample_rate: int = 16000) -> bytes:
    """Create a 16 kHz mono 16-bit silent WAV clip in memory for model warmup."""
    n_frames = int(duration_sec * sample_rate)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(struct.pack("<" + "h" * n_frames, *([0] * n_frames)))
    return buf.getvalue()


def decode_wav_to_float32_16k(wav_bytes: bytes) -> Any:
    """
    Decode standard PCM WAV bytes directly to a 1D 16 kHz float32 numpy array.
    Avoids ffmpeg and PyAV version incompatibilities completely.
    """
    import numpy as np

    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        framerate = wf.getframerate()
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)

    if n_frames == 0 or not raw:
        return np.zeros(0, dtype=np.float32)

    if sampwidth == 2:
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    elif sampwidth == 1:
        samples = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif sampwidth == 4:
        samples = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
    else:
        raise ValueError(f"Unsupported WAV sample width: {sampwidth} bytes")

    if n_channels > 1:
        samples = samples.reshape(-1, n_channels).mean(axis=1)

    if framerate != 16000 and len(samples) > 1:
        target_len = max(1, int(round(len(samples) * 16000.0 / framerate)))
        x_old = np.linspace(0.0, 1.0, len(samples), dtype=np.float64)
        x_new = np.linspace(0.0, 1.0, target_len, dtype=np.float64)
        samples = np.interp(x_new, x_old, samples).astype(np.float32)

    return np.ascontiguousarray(samples, dtype=np.float32)


def _detect_backend() -> str:
    if IS_APPLE_SILICON:
        try:
            import mlx_whisper  # noqa: F401
            return "mlx_whisper"
        except Exception:
            pass
    try:
        import faster_whisper  # noqa: F401
        return "faster_whisper"
    except Exception:
        pass
    return "none"


def map_model_name(name: str, backend: str) -> str:
    clean = (name or "small").strip()
    if backend == "mlx_whisper":
        return MLX_REPO_MAP.get(clean, clean)
    return FASTER_SIZE_MAP.get(clean, clean)


class HearingBay:
    def __init__(self, config: dict[str, Any] | None = None) -> None:
        cfg = config or {}
        self.backend = _detect_backend()
        self.raw_model = str(cfg.get("model", "small"))
        self.raw_wake_model = str(cfg.get("wake_model", "base"))
        self.language = cfg.get("language") or None
        self.device_pref = str(cfg.get("device", "cpu"))
        self.compute_type = str(cfg.get("compute_type", "int8"))

        self.model_name = map_model_name(self.raw_model, self.backend)
        self.wake_model_name = map_model_name(self.raw_wake_model, self.backend)

        self._lock = threading.Lock()
        self._large_model: Any = None
        self._wake_model: Any = None
        self.ready = False
        self.loading = False
        self.error: str | None = None
        self.warmup_seconds: dict[str, float] = {}

        if self.backend != "none":
            self._load_and_warm_sync()
        else:
            self.error = "No local Whisper package installed (install faster-whisper or mlx-whisper)."

    def _create_faster_whisper(self, size: str) -> Any:
        from faster_whisper import WhisperModel

        def _instantiate(dev: str, comp: str) -> Any:
            # Prefer local cached weights so offline boots never hit huggingface.co
            try:
                return WhisperModel(size, device=dev, compute_type=comp, local_files_only=True)
            except Exception:
                return WhisperModel(size, device=dev, compute_type=comp, local_files_only=False)

        device = self.device_pref
        compute = self.compute_type
        if device == "auto":
            try:
                import ctranslate2
                if ctranslate2.get_cuda_device_count() > 0:
                    try:
                        return _instantiate("cuda", "float16")
                    except Exception:
                        pass
            except Exception:
                pass
            device = "cpu"
            compute = "int8"

        return _instantiate(device, compute)

    def _load_and_warm_sync(self) -> None:
        self.loading = True
        silence_wav = _make_silence_wav_bytes(1.0)
        tmp_path: str | None = None
        try:
            if self.backend == "faster_whisper":
                silence_np = decode_wav_to_float32_16k(silence_wav)

                t0 = time.perf_counter()
                self._wake_model = self._create_faster_whisper(self.wake_model_name)
                list(self._wake_model.transcribe(silence_np, beam_size=1)[0])
                self.warmup_seconds["wake"] = round(time.perf_counter() - t0, 2)

                if self.model_name == self.wake_model_name:
                    self._large_model = self._wake_model
                    self.warmup_seconds["large"] = 0.0
                else:
                    t1 = time.perf_counter()
                    self._large_model = self._create_faster_whisper(self.model_name)
                    list(self._large_model.transcribe(silence_np, beam_size=1)[0])
                    self.warmup_seconds["large"] = round(time.perf_counter() - t1, 2)

            elif self.backend == "mlx_whisper":
                import mlx_whisper

                with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
                    tf.write(silence_wav)
                    tmp_path = tf.name

                t0 = time.perf_counter()
                mlx_whisper.transcribe(tmp_path, path_or_hf_repo=self.wake_model_name)
                self.warmup_seconds["wake"] = round(time.perf_counter() - t0, 2)
                self._wake_model = self.wake_model_name

                if self.model_name != self.wake_model_name:
                    t1 = time.perf_counter()
                    mlx_whisper.transcribe(tmp_path, path_or_hf_repo=self.model_name)
                    self.warmup_seconds["large"] = round(time.perf_counter() - t1, 2)
                else:
                    self.warmup_seconds["large"] = 0.0
                self._large_model = self.model_name

            self.ready = True
            self.error = None
        except Exception as exc:
            self.ready = False
            self.error = str(exc)
        finally:
            self.loading = False
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

    def status(self) -> dict[str, Any]:
        return {
            "available": self.ready,
            "loading": self.loading,
            "backend": self.backend,
            "model": self.model_name,
            "wake_model": self.wake_model_name,
            "language": self.language,
            "device": self.device_pref,
            "warmup_seconds": self.warmup_seconds,
            "error": self.error,
        }

    def transcribe_wav(self, wav_bytes: bytes, mode: str = "large") -> dict[str, Any]:
        """Transcribe a WAV audio buffer and return {'text': ..., 'seconds': ..., 'mode': ...}."""
        if not self.ready:
            raise RuntimeError(self.error or "Hearing bay is not ready.")
        if not wav_bytes or len(wav_bytes) < 44:
            return {"text": "", "seconds": 0.0, "mode": mode}

        use_wake = (mode == "wake")
        t0 = time.perf_counter()

        with self._lock:
            if self.backend == "faster_whisper":
                model = self._wake_model if use_wake else self._large_model
                audio_np = decode_wav_to_float32_16k(wav_bytes)
                if len(audio_np) == 0:
                    return {"text": "", "seconds": 0.0, "mode": mode}
                kwargs: dict[str, Any] = {
                    "beam_size": 2,
                    "vad_filter": True,
                    "condition_on_previous_text": False,
                    "no_speech_threshold": 0.65,
                    "compression_ratio_threshold": 2.2,
                    "initial_prompt": "Pytt. Ouvre Edge, Chrome, ChatGPT, Claude, YouTube, Gmail, paramètres.",
                }
                if self.language:
                    kwargs["language"] = self.language
                segments, _info = model.transcribe(audio_np, **kwargs)
                text = " ".join(seg.text.strip() for seg in segments).strip()

            elif self.backend == "mlx_whisper":
                import mlx_whisper

                repo = self.wake_model_name if use_wake else self.model_name
                with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
                    tf.write(wav_bytes)
                    tmp_path = tf.name
                try:
                    kwargs = {"path_or_hf_repo": repo}
                    if self.language:
                        kwargs["language"] = self.language
                    res = mlx_whisper.transcribe(tmp_path, **kwargs)
                    text = str(res.get("text", "")).strip()
                finally:
                    try:
                        os.unlink(tmp_path)
                    except OSError:
                        pass
            else:
                raise RuntimeError("No Whisper backend loaded.")

        elapsed = round(time.perf_counter() - t0, 3)
        return {
            "text": clean_whisper_hallucination(text),
            "seconds": elapsed,
            "mode": "wake" if use_wake else "large",
            "model": self.wake_model_name if use_wake else self.model_name,
            "single_pass": False,
        }

    def transcribe_groq(
        self,
        wav_bytes: bytes,
        api_key: str,
        model: str = "whisper-large-v3-turbo",
        timeout: float = 15.0,
    ) -> dict[str, Any]:
        """Ultra-fast cloud Whisper transcription (~0.3-0.6 s) via Groq free tier."""
        if not wav_bytes or len(wav_bytes) < 44:
            return {"text": "", "seconds": 0.0, "mode": "groq", "model": model, "single_pass": True}

        t0 = time.perf_counter()
        boundary = "----PyttAudio" + uuid.uuid4().hex
        parts: list[bytes] = []

        def _add_field(name: str, val: str) -> None:
            parts.append(
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{val}\r\n".encode("utf-8")
            )

        _add_field("model", model)
        if self.language:
            _add_field("language", str(self.language))
        _add_field(
            "prompt",
            "Pytt. Ouvre le navigateur Edge, Chrome, Firefox, ChatGPT, Claude, WhatsApp, YouTube, Gmail, Google Calendar, Slack, Discord, paramètres, thème, orbite, vue globale, décris mon écran.",
        )
        _add_field("response_format", "json")
        _add_field("temperature", "0")
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"audio.wav\"\r\nContent-Type: audio/wav\r\n\r\n".encode("utf-8")
            + wav_bytes
            + b"\r\n"
        )
        parts.append(f"--{boundary}--\r\n".encode("utf-8"))
        body = b"".join(parts)

        req = urllib.request.Request(
            "https://api.groq.com/openai/v1/audio/transcriptions",
            data=body,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "User-Agent": "Pytt-Local/1.0",
            },
            method="POST",
        )
        with netwatch.urlopen(req, reason=f"hear:groq:{model}", timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))

        text = clean_whisper_hallucination(str(data.get("text") or ""))
        elapsed = round(time.perf_counter() - t0, 3)
        return {
            "text": text,
            "seconds": elapsed,
            "mode": "groq",
            "model": model,
            "single_pass": True,
        }
