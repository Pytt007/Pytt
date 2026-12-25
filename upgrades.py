#!/usr/bin/env python3
"""
Pytt Self-Upgrading Proposal & Approval Queue (upgrades.py)
Python 3 standard library only.
Implements the proactive approval workflow showcased in DHAIBuilds' JARVIS demo
(e.g., "That red orb still needs your approval before it can be installed").
Nothing is installed or changed silently: upgrades sit in pending state until
explicitly approved by voice or UI click.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import unicodedata
from pathlib import Path
from typing import Any

import paths as pytt_paths

ROOT_DIR = pytt_paths.APP_DATA_DIR
DATA_DIR = pytt_paths.DATA_DIR
UPGRADES_FILE = DATA_DIR / "upgrades.json"

THEME_CATALOG: dict[str, dict[str, Any]] = {
    "cyan-arc": {
        "id": "cyan-arc",
        "title": "Orbe Arc Bleu (Standard)",
        "description": "Thème holographique bleu cyan inspiré du réacteur Arc classique.",
        "accent": "#56c2ff",
        "accent2": "#6ef7c8",
        "orb_core": "#bff0ff",
        "orb_glow": "#22b8ff",
    },
    "red-orb": {
        "id": "red-orb",
        "title": "Orbe Rouge (Protocole Ultron / Mark)",
        "description": "Cœur énergétique cramoisi haute visibilité avec anneaux dorés.",
        "accent": "#ff5268",
        "accent2": "#ffb85c",
        "orb_core": "#ffd0d6",
        "orb_glow": "#ff2947",
    },
    "gold-mark": {
        "id": "gold-mark",
        "title": "HUD Or & Titane",
        "description": "Interface ambre et or chaud avec halos solaires.",
        "accent": "#ffbe55",
        "accent2": "#ffe680",
        "orb_core": "#fff5d6",
        "orb_glow": "#ff991f",
    },
    "emerald-core": {
        "id": "emerald-core",
        "title": "Matrice Émeraude",
        "description": "Télémétrie vert émeraude façon console tactique de nuit.",
        "accent": "#34f5a8",
        "accent2": "#56e3ff",
        "orb_core": "#d8fff0",
        "orb_glow": "#0fd988",
    },
}

DEFAULT_STATE: dict[str, Any] = {
    "active_theme": "cyan-arc",
    "hud_mode": "hybrid",  # "galaxy" | "hud" | "hybrid"
    "proposals": [
        {
            "id": "install-red-orb",
            "kind": "theme",
            "target": "red-orb",
            "title": "Orbe Rouge (Protocole Mark)",
            "description": "Remplace le cœur bleu par l'orbe énergétique cramoisi avec anneaux dorés.",
            "status": "pending",
            "created_at": datetime.date.today().isoformat(),
        }
    ],
    "history": [],
}


def _norm(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", (text or "").lower())
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).strip()


def load_state() -> dict[str, Any]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not UPGRADES_FILE.exists():
        save_state(DEFAULT_STATE)
        return json.loads(json.dumps(DEFAULT_STATE))
    try:
        data = json.loads(UPGRADES_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data.setdefault("active_theme", "cyan-arc")
            data.setdefault("hud_mode", "hybrid")
            data.setdefault("proposals", [])
            data.setdefault("history", [])
            return data
    except Exception:
        pass
    return json.loads(json.dumps(DEFAULT_STATE))


def save_state(state: dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = UPGRADES_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, UPGRADES_FILE)


def public_state() -> dict[str, Any]:
    st = load_state()
    theme_id = st.get("active_theme", "cyan-arc")
    theme = THEME_CATALOG.get(theme_id, THEME_CATALOG["cyan-arc"])
    pending = [p for p in st.get("proposals", []) if p.get("status") == "pending"]
    return {
        "active_theme": theme_id,
        "theme": theme,
        "hud_mode": st.get("hud_mode", "hybrid"),
        "pending": pending,
        "installed_macros": st.get("macros", []),
        "all_themes": list(THEME_CATALOG.values()),
        "history_count": len(st.get("history", [])),
    }


def propose_upgrade(raw_request: str) -> dict[str, Any]:
    """
    Create a pending self-upgrade proposal (never auto-installed without approval).
    Supports BOTH visual HUD themes AND real executable voice macros, e.g.:
      "commande bonjour matin qui ouvre chrome et montre mes habitudes"
    """
    text = " ".join((raw_request or "").strip().split())
    norm = _norm(text)
    st = load_state()

    kind = "macro"
    target = ""
    trigger = ""
    actions: list[str] = []
    title = text[:60] if text else "Amélioration personnalisée"
    desc = text

    m_macro = re.search(
        r"(?:commande|macro|routine)\s+[«\"']?([^«\"']+?)[»\"']?\s+qui\s+(.+)$",
        text,
        flags=re.IGNORECASE,
    )
    if m_macro:
        kind = "macro"
        trigger = m_macro.group(1).strip()
        raw_steps = m_macro.group(2).strip()
        actions = [s.strip() for s in re.split(r"\s+(?:et|puis|then|and)\s+", raw_steps, flags=re.IGNORECASE) if s.strip()]
        title = f"Routine vocale « {trigger} »"
        desc = f"Exécute automatiquement : {' → '.join(actions)}"
    elif any(k in norm for k in ("rouge", "red orb", "red-orb", "cramoisi")):
        kind = "theme"
        target = "red-orb"
        title = THEME_CATALOG["red-orb"]["title"]
        desc = THEME_CATALOG["red-orb"]["description"]
    elif any(k in norm for k in ("or ", "gold", "dore", "ambre", "titane")):
        kind = "theme"
        target = "gold-mark"
        title = THEME_CATALOG["gold-mark"]["title"]
        desc = THEME_CATALOG["gold-mark"]["description"]
    elif any(k in norm for k in ("vert", "emeraude", "emerald", "matrix")):
        kind = "theme"
        target = "emerald-core"
        title = THEME_CATALOG["emerald-core"]["title"]
        desc = THEME_CATALOG["emerald-core"]["description"]
    elif any(k in norm for k in ("bleu", "cyan", "standard", "arc")):
        kind = "theme"
        target = "cyan-arc"
        title = THEME_CATALOG["cyan-arc"]["title"]
        desc = THEME_CATALOG["cyan-arc"]["description"]

    slug = re.sub(r"[^a-z0-9]+", "-", _norm(title)).strip("-") or "upgrade"
    pid = f"{slug}-{int(datetime.datetime.now().timestamp())}"

    proposal: dict[str, Any] = {
        "id": pid,
        "kind": kind,
        "target": target,
        "title": title,
        "description": desc,
        "status": "pending",
        "created_at": datetime.date.today().isoformat(),
    }
    if kind == "macro" and trigger and actions:
        proposal["trigger"] = trigger
        proposal["actions"] = actions

    st["proposals"].append(proposal)
    save_state(st)
    return {
        "ok": True,
        "proposal": proposal,
        "upgrades_state": public_state(),
        "reply": (
            f"J'ai préparé l'amélioration « {title} », monsieur. "
            f"Elle attend votre approbation avant d'être installée."
        ),
    }


def propose_pc_command(command: str, label: str | None = None) -> dict[str, Any]:
    """Queue an arbitrary Windows/PowerShell command for explicit user approval before running."""
    cmd = (command or "").strip()
    if not cmd:
        return {"ok": False, "upgrades_state": public_state(), "reply": "Aucune commande à préparer, monsieur."}
    st = load_state()
    pid = f"pc-cmd-{int(datetime.datetime.now().timestamp())}"
    title = label or f"Commande PC : {cmd[:46]}"
    proposal = {
        "id": pid,
        "kind": "pc_command",
        "command": cmd,
        "title": title,
        "description": f"PowerShell : {cmd}",
        "status": "pending",
        "created_at": datetime.date.today().isoformat(),
    }
    st["proposals"].append(proposal)
    save_state(st)
    return {
        "ok": True,
        "proposal": proposal,
        "upgrades_state": public_state(),
        "reply": f"Commande PC mise en attente de votre approbation, monsieur : « {cmd[:60]} ». Cliquez Approuver ou dites « Approuve ».",
    }


def match_approved_macro(norm_cmd: str) -> dict[str, Any] | None:
    """Return an approved executable voice macro matching the spoken command."""
    st = load_state()
    for macro in st.get("macros") or []:
        trig = _norm(macro.get("trigger", ""))
        if trig and (norm_cmd == trig or norm_cmd.startswith(trig + " ")):
            return macro
    return None


def decide_upgrade(proposal_id: str | None, approve: bool) -> dict[str, Any]:
    """Approve or reject a pending upgrade proposal, returning an explicit receipt."""
    st = load_state()
    pending = [p for p in st.get("proposals", []) if p.get("status") == "pending"]
    if not pending:
        return {
            "ok": False,
            "upgrades_state": public_state(),
            "reply": "Aucune amélioration n'attend votre approbation actuellement, monsieur.",
        }

    chosen = None
    if proposal_id:
        for p in pending:
            if p["id"] == proposal_id or _norm(proposal_id) in _norm(p["title"]):
                chosen = p
                break
    if chosen is None:
        chosen = pending[0]

    now_iso = datetime.datetime.now().isoformat(timespec="seconds")
    if approve:
        chosen["status"] = "installed"
        chosen["decided_at"] = now_iso
        extra_reply = None
        if chosen.get("kind") == "theme" and chosen.get("target") in THEME_CATALOG:
            st["active_theme"] = chosen["target"]
        elif chosen.get("kind") == "macro" and chosen.get("trigger") and chosen.get("actions"):
            st.setdefault("macros", []).append({
                "id": chosen["id"],
                "trigger": chosen["trigger"],
                "actions": chosen["actions"],
            })
        elif chosen.get("kind") == "pc_command" and chosen.get("command"):
            import desktop_tools
            exec_res = desktop_tools.run_powershell_approved(chosen["command"])
            extra_reply = exec_res.get("reply")
        st["history"].append(dict(chosen))
        save_state(st)
        return {
            "ok": True,
            "action": "approved",
            "proposal": chosen,
            "upgrades_state": public_state(),
            "reply": extra_reply or f"Approbation reçue, monsieur : « {chosen['title']} » est désormais installé et actif.",
        }
    else:
        chosen["status"] = "rejected"
        chosen["decided_at"] = now_iso
        st["history"].append(dict(chosen))
        save_state(st)
        return {
            "ok": True,
            "action": "rejected",
            "proposal": chosen,
            "upgrades_state": public_state(),
            "reply": f"Entendu, monsieur : l'amélioration « {chosen['title']} » a été écartée.",
        }


def set_theme_direct(theme_id: str) -> dict[str, Any]:
    if theme_id not in THEME_CATALOG:
        return {"ok": False, "error": "unknown_theme"}
    st = load_state()
    st["active_theme"] = theme_id
    save_state(st)
    return {
        "ok": True,
        "upgrades_state": public_state(),
        "reply": f"Thème visuel réglé sur « {THEME_CATALOG[theme_id]['title']} », monsieur.",
    }


def set_hud_mode(mode: str) -> dict[str, Any]:
    if mode not in ("galaxy", "hud", "hybrid"):
        return {"ok": False, "error": "invalid_mode"}
    st = load_state()
    st["hud_mode"] = mode
    save_state(st)
    return {"ok": True, "upgrades_state": public_state()}
