#!/usr/bin/env python3
"""
Pytt Local Action Black-Box Logger (action_log.py)
Pure Python standard library — writes a rolling, secret-redacted audit trail
to ./data/action_log.jsonl (capped to last 200 turns).
Enables instant self-diagnosis ("Pourquoi tu as fait ça ?", "Dernières actions")
and UI transparency inside Paramètres -> PC.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import threading
from pathlib import Path
from typing import Any

import paths as pytt_paths

ROOT_DIR = pytt_paths.APP_DATA_DIR
DATA_DIR = pytt_paths.DATA_DIR
LOG_PATH = DATA_DIR / "action_log.jsonl"
MAX_ENTRIES = 200

_LOCK = threading.Lock()

# Scrub anything resembling API keys, tokens, or secrets before persisting
_SECRET_PATTERNS = [
    re.compile(r"\bgsk_[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"\bBearer\s+[A-Za-z0-9._-]{12,}\b", re.IGNORECASE),
    re.compile(r"\b(?:api[_-]?key|token|password|mot de passe)\s*[:=]\s*\S+", re.IGNORECASE),
]


def redact_secrets(text: str) -> str:
    s = str(text or "")
    for pat in _SECRET_PATTERNS:
        s = pat.sub("[REDACTED]", s)
    return s


def _sanitize_obj(obj: Any) -> Any:
    if isinstance(obj, str):
        return redact_secrets(obj)[:400]
    if isinstance(obj, dict):
        return {str(k): _sanitize_obj(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize_obj(v) for v in obj[:12]]
    return obj


def record_turn(
    *,
    raw_question: str,
    repaired_question: str = "",
    phonetic_corrections: list[dict[str, str]] | None = None,
    tone_modifier: str | None = None,
    route: str = "llm",
    brain: str = "",
    tools: list[dict[str, Any]] | None = None,
    judge_verdict: str = "pass",
    judge_reason: str = "",
    seconds: float = 0.0,
    answer: str = "",
    ok: bool = True,
) -> dict[str, Any]:
    """Append one sanitized diagnostic entry to data/action_log.jsonl (rolling cap 200)."""
    entry: dict[str, Any] = {
        "ts": datetime.datetime.now().isoformat(timespec="seconds"),
        "raw_question": redact_secrets(raw_question)[:240],
        "repaired_question": redact_secrets(repaired_question or raw_question)[:240],
        "phonetic_corrections": _sanitize_obj(phonetic_corrections or []),
        "tone_modifier": str(tone_modifier or ""),
        "route": str(route or "llm"),
        "brain": str(brain or ""),
        "tools": _sanitize_obj(tools or []),
        "judge": {
            "verdict": str(judge_verdict or "pass"),
            "reason": redact_secrets(judge_reason)[:220],
        },
        "seconds": round(float(seconds or 0.0), 3),
        "ok": bool(ok),
        "answer_preview": redact_secrets(answer)[:180],
    }

    with _LOCK:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        existing: list[str] = []
        if LOG_PATH.exists():
            try:
                existing = [ln for ln in LOG_PATH.read_text(encoding="utf-8").splitlines() if ln.strip()]
            except OSError:
                existing = []
        existing.append(json.dumps(entry, ensure_ascii=False))
        if len(existing) > MAX_ENTRIES:
            existing = existing[-MAX_ENTRIES:]
        tmp = LOG_PATH.with_suffix(".jsonl.tmp")
        tmp.write_text("\n".join(existing) + "\n", encoding="utf-8")
        os.replace(tmp, LOG_PATH)

    return entry


def read_recent(limit: int = 15, exclude_diagnostic: bool = False) -> list[dict[str, Any]]:
    if not LOG_PATH.exists():
        return []
    out: list[dict[str, Any]] = []
    try:
        lines = LOG_PATH.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    for ln in reversed(lines):
        if not ln.strip():
            continue
        try:
            obj = json.loads(ln)
            if not isinstance(obj, dict):
                continue
            if exclude_diagnostic and str(obj.get("route", "")).startswith("action_log"):
                continue
            out.append(obj)
            if len(out) >= limit:
                break
        except Exception:
            continue
    return out


def explain_last_action() -> dict[str, Any]:
    """Produce a clear, human-readable French explanation of Pytt's most recent non-diagnostic turn."""
    recent = read_recent(limit=1, exclude_diagnostic=True)
    if not recent:
        return {
            "ok": True,
            "entry": None,
            "reply": "Aucune action précédente n'est encore enregistrée dans la boîte noire, monsieur.",
        }

    e = recent[0]
    parts: list[str] = [
        f"Sur votre dernière demande (« {e.get('raw_question', '')} »)",
    ]
    corrs = e.get("phonetic_corrections") or []
    if corrs:
        c_txt = ", ".join(f"{c.get('heard')} → {c.get('matched')}" for c in corrs if isinstance(c, dict))
        parts.append(f"j'ai corrigé phonétiquement {c_txt}")

    route = str(e.get("route") or "llm")
    tools = e.get("tools") or []
    if tools:
        t_desc = ", ".join(
            f"{t.get('name')} ({'OK' if t.get('ok') else 'échec'})"
            for t in tools
            if isinstance(t, dict)
        )
        parts.append(f"le cerveau {e.get('brain') or 'actif'} a appelé : {t_desc}")
    else:
        parts.append(f"j'ai pris la route « {route} » ({e.get('seconds', 0):.2f} s)")

    j = e.get("judge") or {}
    if j.get("verdict") == "blocked":
        parts.append(f"et Le Juge a bloqué une affirmation non vérifiée ({j.get('reason', '')})")

    reply = ", ".join(parts) + ", monsieur."
    return {
        "ok": True,
        "entry": e,
        "recent": read_recent(limit=10),
        "reply": reply,
    }
