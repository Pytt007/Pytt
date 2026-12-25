#!/usr/bin/env python3
"""
Pytt Vision-Guided Computer-Use Agent (computer_use.py)
Upgraded with:
  - Region Zoom Crop ("zoom" action): crops and upscales a sub-region with a
    fine 0..1000 local grid for pinpoint accuracy on tiny UI buttons/icons.
  - Smooth Drag ("drag" action) for sliders, puzzle tiles, and windows.
  - Live spoken action narration & live task telemetry (elapsed timer, current
    step, goal, active zoom region, recent steps) for the UI Task Card.
  - Built-in hard safety rails: Escape key, top-left emergency corner, manual
    mouse grab, POST /agent/stop, and strict stops on passwords/payments/CAPTCHA/
    UAC/delete buttons.
"""

from __future__ import annotations

import json
import re
import threading
import time
import unicodedata
import urllib.request
from typing import Any

import hands
import netwatch

MAX_VISUAL_STEPS = 8

RISKY_TARGET_TERMS = (
    "supprimer definitivement", "delete permanently", "effacer tout", "vider la corbeille",
    "payer", "pay now", "acheter", "buy now", "commander", "checkout", "carte bancaire",
    "mot de passe", "password", "captcha", "verify you are human", "je ne suis pas un robot",
    "envoyer le paiement", "confirmer le virement", "formater", "format drive",
)

PLANNER_SYSTEM_PROMPT = """Tu es l'opérateur visuel précis de Pytt sur un PC Windows.
On te fournit une capture d'écran (soit l'écran complet, soit un ZOOM sur une région) équipée d'une grille de coordonnées normalisées de 0 à 1000 :
- Axe X : 0 à gauche -> 1000 à droite (repères jaunes en haut : 100, 200, ..., 900).
- Axe Y : 0 en haut -> 1000 en bas (repères jaunes à gauche : 100, 200, ..., 900).

RÈGLES DE SÉCURITÉ ABSOLUES :
- Si l'écran affiche un CAPTCHA, une vérification anti-bot, une saisie de mot de passe, un paiement bancaire, une fenêtre Administrateur Windows (UAC) ou une confirmation de suppression irréversible, choisis OBLIGATOIREMENT l'action "need_user" et explique pourquoi.
- Ne clique JAMAIS sur un bouton irréversible de paiement, suppression définitive ou publication publique sans accord explicite.

PRÉCISION PAR ZOOM :
- Si la cible est petite, dense ou proche d'autres icônes, utilise d'abord {"action": "zoom", "x1": ..., "y1": ..., "x2": ..., "y2": ..., "reason": "..."} pour zoomer sur cette zone avant de cliquer.
- Lorsque la vue est DÉJÀ zoomée, tes coordonnées (x, y) de "click"/"drag" doivent être lues directement sur la grille 0..1000 de l'image zoomée (Pytt reconvertit automatiquement vers l'écran réel).

Réponds STRICTEMENT avec UN SEUL objet JSON valide (sans texte ni balise markdown autour) parmi :
{"action": "zoom", "x1": 650, "y1": 0, "x2": 1000, "y2": 240, "reason": "agrandir la zone cible"}
{"action": "click", "x": 500, "y": 300, "target_label": "nom du bouton", "narration": "courte phrase orale (5-9 mots)", "reason": "explication courte"}
{"action": "double_click", "x": 500, "y": 300, "target_label": "icône ou fichier", "narration": "courte phrase orale", "reason": "explication courte"}
{"action": "right_click", "x": 500, "y": 300, "target_label": "élément", "narration": "courte phrase orale", "reason": "explication courte"}
{"action": "drag", "x1": 300, "y1": 300, "x2": 600, "y2": 300, "target_label": "élément à glisser", "narration": "courte phrase orale", "reason": "explication courte"}
{"action": "type", "text": "texte exact à taper", "enter": true, "narration": "courte phrase orale", "reason": "explication courte"}
{"action": "hotkey", "keys": ["ctrl", "t"], "narration": "courte phrase orale", "reason": "explication courte"}
{"action": "scroll", "direction": "down", "steps": 5, "narration": "courte phrase orale", "reason": "explication courte"}
{"action": "wait", "seconds": 1.0, "reason": "attente chargement"}
{"action": "done", "reason": "résumé court en français de ce qui a été accompli"}
{"action": "need_user", "reason": "ce que l'utilisateur doit valider ou saisir lui-même"}

Vise toujours le CENTRE exact du bouton ou champ ciblé grâce aux lignes de la grille 0..1000."""


def _norm(s: str) -> str:
    nfkd = unicodedata.normalize("NFKD", (s or "").lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def _is_placeholder(k: str | None) -> bool:
    s = (k or "").strip()
    return (not s) or s.startswith("PUT-YOUR-")


def _extract_json_object(raw: str) -> dict[str, Any] | None:
    txt = (raw or "").strip()
    txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.IGNORECASE).strip()
    try:
        obj = json.loads(txt)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    m = re.search(r"\{[\s\S]*\}", txt)
    if m:
        try:
            obj = json.loads(m.group(0))
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    return None


def _is_risky_action(plan: dict[str, Any]) -> str | None:
    blob = _norm(
        " ".join(
            str(plan.get(k) or "")
            for k in ("target_label", "text", "reason", "narration")
        )
    )
    for term in RISKY_TARGET_TERMS:
        if term in blob:
            return term
    return None


def _default_narration(action: str, target_lbl: str, reason: str) -> str:
    if action == "zoom":
        return f"Je zoome sur {target_lbl or reason or 'la zone cible'}."
    if action == "click":
        return f"Je clique sur {target_lbl or 'le bouton'}."
    if action == "double_click":
        return f"Je double-clique sur {target_lbl or 'l élément'}."
    if action == "right_click":
        return f"Clic droit sur {target_lbl or 'l élément'}."
    if action == "drag":
        return f"Je déplace {target_lbl or 'l élément'}."
    if action == "type":
        return "Je saisis le texte."
    if action == "hotkey":
        return f"J'envoie le raccourci {target_lbl or ''}.".strip()
    if action == "scroll":
        return "Je fais défiler la page."
    if action == "wait":
        return "J'attends le chargement."
    return reason or "Étape en cours."


class ComputerUseAgent:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._abort_event = threading.Event()
        self.running: bool = False
        self.current_goal: str = ""
        self.started_at: float = 0.0
        self.finished_at: float = 0.0
        self.current_step: int = 0
        self.max_steps: int = 0
        self.status_state: str = "idle"
        self.last_narration: str = ""
        self.active_zoom: dict[str, int] | None = None
        self.last_steps: list[dict[str, Any]] = []

    def stop(self) -> dict[str, Any]:
        self._abort_event.set()
        return {"ok": True, "running": self.running, "reply": "Arrêt d'urgence de l'agent souris déclenché, monsieur."}

    def status(self) -> dict[str, Any]:
        now = time.time()
        elapsed = round((now - self.started_at), 1) if self.running and self.started_at else (
            round(max(0.0, self.finished_at - self.started_at), 1) if self.started_at and self.finished_at else 0.0
        )
        return {
            "running": self.running,
            "state": self.status_state,
            "goal": self.current_goal,
            "step": self.current_step,
            "max_steps": self.max_steps,
            "elapsed_s": elapsed,
            "narration": self.last_narration,
            "zoom_region": self.active_zoom,
            "last_steps": self.last_steps[-8:],
        }

    def _check_emergency_abort(self, expected_pos: tuple[int, int] | None = None) -> str | None:
        if self._abort_event.is_set():
            return "Arrêt demandé par l'utilisateur"
        if hands.is_escape_pressed():
            self._abort_event.set()
            return "Touche Échap pressée"
        cx, cy = hands.get_cursor_position()
        if cx <= 8 and cy <= 8:
            self._abort_event.set()
            return "Curseur placé dans le coin d'urgence (haut-gauche)"
        if expected_pos is not None:
            if abs(cx - expected_pos[0]) > 95 or abs(cy - expected_pos[1]) > 95:
                self._abort_event.set()
                return "Reprise manuelle de la souris détectée"
        return None

    def _plan_next_step(
        self,
        config: dict[str, Any],
        goal: str,
        jpeg_b64: str,
        step_history: list[str],
        step_num: int,
        max_steps: int,
        zoom_info: dict[str, int] | None = None,
    ) -> tuple[dict[str, Any] | None, str | None]:
        """Ask Vision model (Groq qwen/qwen3.8-27b, OpenAI fallback) for the single next structured GUI action."""
        brains = config.get("brains") or {}
        hist_txt = "\n".join(step_history) if step_history else "(aucune étape effectuée pour le moment)"
        view_desc = (
            f"VUE ACTUELLE : ZOOM PRÉCIS sur la région ({zoom_info['x1']}..{zoom_info['x2']}, {zoom_info['y1']}..{zoom_info['y2']}). "
            f"Donne les coordonnées sur la grille 0..1000 de CETTE image zoomée."
            if zoom_info
            else "VUE ACTUELLE : ÉCRAN COMPLET (0..1000). Tu peux utiliser 'zoom' si la cible est petite."
        )
        user_text = (
            f"OBJECTIF UTILISATEUR : {goal}\n"
            f"ÉTAPE ACTUELLE : {step_num}/{max_steps}\n"
            f"{view_desc}\n"
            f"HISTORIQUE DES ÉTAPES :\n{hist_txt}\n\n"
            f"Analyse la capture quadrillée et donne uniquement le JSON de la prochaine action exacte."
        )

        # 1. Groq Vision (primary — ~0.5 s)
        groq_cfg = brains.get("groq") or {}
        if not _is_placeholder(groq_cfg.get("api_key")):
            v_model = str(groq_cfg.get("vision_model") or "qwen/qwen3.8-27b")
            base_url = str(groq_cfg.get("base_url") or "https://api.groq.com/openai/v1").rstrip("/")
            body = {
                "model": v_model,
                "messages": [
                    {"role": "system", "content": PLANNER_SYSTEM_PROMPT},
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": user_text},
                            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{jpeg_b64}"}},
                        ],
                    },
                ],
                "max_tokens": 380,
                "temperature": 0.1,
            }
            req = urllib.request.Request(
                f"{base_url}/chat/completions",
                data=json.dumps(body).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {groq_cfg['api_key']}",
                    "User-Agent": "Pytt-Local/1.0",
                },
                method="POST",
            )
            try:
                with netwatch.urlopen(req, reason=f"computer_use:vision:{v_model}", timeout=25.0) as resp:
                    data = json.loads(resp.read().decode("utf-8", errors="replace"))
                raw = str(((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
                parsed = _extract_json_object(raw)
                if parsed:
                    return parsed, None
            except Exception as exc:
                groq_err = str(exc)
        else:
            groq_err = "Groq non configuré"

        # 2. OpenAI Vision fallback
        oai_cfg = brains.get("openai") or {}
        if not _is_placeholder(oai_cfg.get("api_key")):
            v_model = str(oai_cfg.get("model") or "gpt-4o-mini")
            base_url = str(oai_cfg.get("base_url") or "https://api.openai.com/v1").rstrip("/")
            body = {
                "model": v_model,
                "messages": [
                    {"role": "system", "content": PLANNER_SYSTEM_PROMPT},
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": user_text},
                            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{jpeg_b64}"}},
                        ],
                    },
                ],
                "max_tokens": 380,
                "temperature": 0.1,
            }
            req = urllib.request.Request(
                f"{base_url}/chat/completions",
                data=json.dumps(body).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {oai_cfg['api_key']}",
                    "User-Agent": "Pytt-Local/1.0",
                },
                method="POST",
            )
            try:
                with netwatch.urlopen(req, reason=f"computer_use:openai:{v_model}", timeout=25.0) as resp:
                    data = json.loads(resp.read().decode("utf-8", errors="replace"))
                raw = str(((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
                parsed = _extract_json_object(raw)
                if parsed:
                    return parsed, None
            except Exception as exc:
                return None, f"Vision indisponible ({groq_err} / {exc})"

        return None, f"Vision indisponible ({groq_err})"

    def run_task(
        self,
        goal: str,
        config: dict[str, Any],
        max_steps: int = 6,
        dry_run: bool = False,
        on_status: Any = None,
        on_narration: Any = None,
        offline_mode: bool = False,
    ) -> dict[str, Any]:
        """Run the bounded Observe -> (Optional Zoom) -> Plan -> Safety -> Act loop."""
        clean_goal = (goal or "").strip()
        if not clean_goal:
            return {"ok": False, "reply": "Précisez la tâche graphique à effectuer, monsieur."}
        if offline_mode:
            return {
                "ok": False,
                "offline": True,
                "reply": "L'agent Souris + Vision nécessite un cerveau Vision en ligne (Groq/OpenAI), monsieur ; passez hors du mode local pour l'utiliser.",
            }

        if not self._lock.acquire(blocking=False):
            return {"ok": False, "busy": True, "reply": "L'agent souris est déjà en cours d'exécution, monsieur (Échap pour arrêter)."}

        self._abort_event.clear()
        self.running = True
        self.current_goal = clean_goal
        self.started_at = time.time()
        self.finished_at = 0.0
        self.current_step = 0
        self.status_state = "running"
        self.last_narration = "Observation de l'écran…"
        self.active_zoom = None

        steps_log: list[dict[str, Any]] = []
        history_lines: list[str] = []
        expected_cursor: tuple[int, int] | None = None
        capped_steps = max(1, min(MAX_VISUAL_STEPS, int(max_steps)))
        self.max_steps = capped_steps
        final_status = "completed"
        final_reply = ""
        pending_zoom: dict[str, int] | None = None

        def _map_to_screen(nx: float, ny: float, cap_obj: dict[str, Any]) -> tuple[int, int]:
            crop = cap_obj.get("crop_px")
            if crop:
                cx1, cy1, cx2, cy2 = int(crop["x1"]), int(crop["y1"]), int(crop["x2"]), int(crop["y2"])
                px = int(round(cx1 + (nx / 1000.0) * max(1, cx2 - cx1)))
                py = int(round(cy1 + (ny / 1000.0) * max(1, cy2 - cy1)))
                return px, py
            return (
                int(round(nx * int(cap_obj["screen_w"]) / 1000.0)),
                int(round(ny * int(cap_obj["screen_h"]) / 1000.0)),
            )

        try:
            for step_idx in range(1, capped_steps + 1):
                self.current_step = step_idx
                abort_reason = self._check_emergency_abort(expected_cursor)
                if abort_reason:
                    final_status = "aborted"
                    final_reply = f"Agent souris arrêté par sécurité ({abort_reason}), monsieur."
                    break

                self.active_zoom = pending_zoom
                if on_status:
                    z_tag = " [ZOOM]" if pending_zoom else ""
                    on_status(f"Agent Souris ({step_idx}/{capped_steps}){z_tag} : observation de l'écran…")

                if pending_zoom:
                    cap = hands.capture_region_gridded_jpeg_b64(
                        pending_zoom["x1"], pending_zoom["y1"],
                        pending_zoom["x2"], pending_zoom["y2"],
                        max_width=1280,
                    )
                else:
                    cap = hands.capture_gridded_jpeg_b64(max_width=1280)

                if not cap.get("ok"):
                    final_status = "error"
                    final_reply = f"Impossible de capturer l'écran : {cap.get('error')}."
                    break

                plan, err = self._plan_next_step(
                    config, clean_goal, cap["jpeg_b64"], history_lines, step_idx, capped_steps, zoom_info=pending_zoom
                )
                if err or not plan:
                    final_status = "error"
                    final_reply = f"L'agent Vision n'a pas pu planifier l'étape {step_idx} ({err or 'réponse invalide'}), monsieur."
                    break

                action = str(plan.get("action") or "").strip().lower()
                reason = str(plan.get("reason") or "").strip()
                target_lbl = str(plan.get("target_label") or "").strip()
                narration = str(plan.get("narration") or "").strip() or _default_narration(action, target_lbl, reason)

                # Hard safety check on risky / irreversible UI buttons
                risky_hit = _is_risky_action(plan)
                if risky_hit and action not in ("done", "need_user", "wait", "zoom"):
                    final_status = "need_user"
                    final_reply = (
                        f"Par sécurité, j'ai mis en pause l'agent souris avant une action sensible "
                        f"(« {target_lbl or risky_hit} »), monsieur. Validez-la vous-même si vous le souhaitez."
                    )
                    self.last_narration = final_reply
                    steps_log.append({"step": step_idx, "action": "blocked_safety", "narration": final_reply, "plan": plan})
                    self.last_steps = list(steps_log)
                    break

                if action == "done":
                    final_status = "done"
                    final_reply = reason or "Tâche graphique terminée, monsieur."
                    self.last_narration = final_reply
                    steps_log.append({"step": step_idx, "action": "done", "narration": final_reply, "reason": final_reply})
                    self.last_steps = list(steps_log)
                    break

                if action == "need_user":
                    final_status = "need_user"
                    final_reply = f"Votre intervention est requise, monsieur : {reason or 'étape sensible détectée'}."
                    self.last_narration = final_reply
                    steps_log.append({"step": step_idx, "action": "need_user", "narration": final_reply, "reason": reason})
                    self.last_steps = list(steps_log)
                    break

                abort_reason = self._check_emergency_abort(expected_cursor)
                if abort_reason:
                    final_status = "aborted"
                    final_reply = f"Agent souris arrêté par sécurité ({abort_reason}), monsieur."
                    break

                self.last_narration = narration
                if on_status:
                    on_status(f"Agent ({step_idx}/{capped_steps}) : {narration}")
                if on_narration and narration:
                    on_narration(narration, step_idx, capped_steps)

                # Execute planned GUI action (or simulate in dry_run mode)
                if action == "zoom":
                    zx1 = max(0, min(950, int(round(float(plan.get("x1", 250))))))
                    zy1 = max(0, min(950, int(round(float(plan.get("y1", 250))))))
                    zx2 = max(zx1 + 50, min(1000, int(round(float(plan.get("x2", zx1 + 350))))))
                    zy2 = max(zy1 + 50, min(1000, int(round(float(plan.get("y2", zy1 + 350))))))
                    pending_zoom = {"x1": zx1, "y1": zy1, "x2": zx2, "y2": zy2}
                    history_lines.append(f"Étape {step_idx}: zoom sur région ({zx1},{zy1})..({zx2},{zy2}) — {reason}")
                    steps_log.append({"step": step_idx, "action": "zoom", "region": pending_zoom, "narration": narration, "reason": reason})
                    self.last_steps = list(steps_log)
                    if dry_run:
                        final_status = "dry_run_ok"
                        final_reply = f"Simulation réussie : zoom de précision planifié sur ({zx1},{zy1})..({zx2},{zy2}), monsieur."
                        break
                    continue

                if action in ("click", "double_click", "right_click"):
                    nx = max(0, min(1000, int(round(float(plan.get("x", 500))))))
                    ny = max(0, min(1000, int(round(float(plan.get("y", 500))))))
                    px, py = _map_to_screen(nx, ny, cap)
                    used_zoom = bool(pending_zoom)
                    pending_zoom = None  # Reset to full screen after executing click
                    if not dry_run:
                        btn = "right" if action == "right_click" else "left"
                        cnt = 2 if action == "double_click" else 1
                        exec_res = hands.click_mouse(
                            px, py, button=btn, clicks=cnt, smooth=True,
                            abort_check=lambda: self._abort_event.is_set(),
                        )
                        if exec_res.get("aborted"):
                            final_status = "aborted"
                            final_reply = "Agent souris arrêté par sécurité pendant le déplacement, monsieur."
                            steps_log.append({"step": step_idx, "action": action, "px": [px, py], "aborted": True, "narration": narration})
                            self.last_steps = list(steps_log)
                            break
                        expected_cursor = (px, py)
                    history_lines.append(
                        f"Étape {step_idx}: {action}{' (zoom)' if used_zoom else ''} sur « {target_lbl or 'cible'} » ({px},{py}px) — {reason}"
                    )
                    steps_log.append({
                        "step": step_idx, "action": action, "norm": [nx, ny], "px": [px, py],
                        "zoomed": used_zoom, "target": target_lbl, "narration": narration, "reason": reason,
                    })

                elif action == "drag":
                    nx1 = max(0, min(1000, int(round(float(plan.get("x1", 300))))))
                    ny1 = max(0, min(1000, int(round(float(plan.get("y1", 300))))))
                    nx2 = max(0, min(1000, int(round(float(plan.get("x2", 600))))))
                    ny2 = max(0, min(1000, int(round(float(plan.get("y2", 300))))))
                    px1, py1 = _map_to_screen(nx1, ny1, cap)
                    px2, py2 = _map_to_screen(nx2, ny2, cap)
                    pending_zoom = None
                    if not dry_run:
                        exec_res = hands.drag_mouse(
                            px1, py1, px2, py2,
                            abort_check=lambda: self._abort_event.is_set(),
                        )
                        if exec_res.get("aborted"):
                            final_status = "aborted"
                            final_reply = "Agent souris arrêté par sécurité pendant le glisser-déposer, monsieur."
                            steps_log.append({"step": step_idx, "action": "drag", "aborted": True, "narration": narration})
                            self.last_steps = list(steps_log)
                            break
                        expected_cursor = (px2, py2)
                    history_lines.append(f"Étape {step_idx}: glisser « {target_lbl or 'élément'} » ({px1},{py1}) -> ({px2},{py2}) — {reason}")
                    steps_log.append({"step": step_idx, "action": "drag", "from_px": [px1, py1], "to_px": [px2, py2], "target": target_lbl, "narration": narration, "reason": reason})

                elif action == "type":
                    txt = str(plan.get("text") or "")
                    press_enter = bool(plan.get("enter"))
                    pending_zoom = None
                    if not dry_run and txt:
                        hands.type_text(txt)
                        if press_enter:
                            time.sleep(0.12)
                            hands.press_hotkey(["enter"])
                    history_lines.append(f"Étape {step_idx}: saisi « {txt[:50]} » (Entrée={press_enter}) — {reason}")
                    steps_log.append({"step": step_idx, "action": "type", "chars": len(txt), "enter": press_enter, "narration": narration, "reason": reason})

                elif action == "hotkey":
                    keys = [str(k) for k in (plan.get("keys") or []) if str(k).strip()]
                    pending_zoom = None
                    if not dry_run and keys:
                        hands.press_hotkey(keys)
                    history_lines.append(f"Étape {step_idx}: raccourci {'+'.join(keys)} — {reason}")
                    steps_log.append({"step": step_idx, "action": "hotkey", "keys": keys, "narration": narration, "reason": reason})

                elif action == "scroll":
                    direction = "up" if str(plan.get("direction", "down")).lower() == "up" else "down"
                    sc_steps = max(1, min(12, int(plan.get("steps") or 5)))
                    pending_zoom = None
                    if not dry_run:
                        hands.scroll_screen(direction, sc_steps)
                    history_lines.append(f"Étape {step_idx}: défilement {direction} ({sc_steps}) — {reason}")
                    steps_log.append({"step": step_idx, "action": "scroll", "direction": direction, "steps": sc_steps, "narration": narration})

                elif action == "wait":
                    secs = max(0.3, min(3.0, float(plan.get("seconds") or 1.0)))
                    if not dry_run:
                        time.sleep(secs)
                    history_lines.append(f"Étape {step_idx}: pause {secs:.1f}s — {reason}")
                    steps_log.append({"step": step_idx, "action": "wait", "seconds": secs, "narration": narration})
                else:
                    final_status = "done"
                    final_reply = reason or "Action terminée, monsieur."
                    break

                self.last_steps = list(steps_log)

                if dry_run:
                    final_status = "dry_run_ok"
                    final_reply = f"Simulation réussie : étape 1 planifiée ({action} « {target_lbl or reason} »), monsieur."
                    break

                time.sleep(0.55)

            if not final_reply:
                last_r = steps_log[-1].get("reason", "") if steps_log else ""
                final_reply = (
                    f"J'ai exécuté {len(steps_log)} étape(s) à l'écran ({last_r}), monsieur. "
                    f"Dites-moi si je dois continuer."
                )
        finally:
            self.last_steps = steps_log
            self.status_state = final_status
            self.finished_at = time.time()
            self.active_zoom = None
            self.running = False
            self._lock.release()

        return {
            "ok": final_status in ("done", "completed", "dry_run_ok"),
            "status": final_status,
            "elapsed_s": round(max(0.0, self.finished_at - self.started_at), 1),
            "steps": steps_log,
            "reply": final_reply,
        }


AGENT = ComputerUseAgent()
