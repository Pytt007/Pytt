#!/usr/bin/env python3
"""
Pytt Lesson Learner — "Watch Me Do This" -> "Your Turn" (lessons.py)
Inspired by Jarvis That Learns by Watching (Prompts 08–09).
  - Live Demonstration Recorder: monitors real Windows clicks, cursor positions,
    focused window titles, voice narration notes, and crisp keyframes while the
    user demonstrates any workflow on their PC.
  - Compiles the demonstration into a clean, reusable, parameterized JSON lesson
    saved in ./data/lessons/<slug>.json.
  - Supports verbal lesson teaching too ("Apprends la leçon ...").
  - Replays any saved lesson on demand with new inputs ("À ton tour : <leçon>
    pour <nouveau client>") via Pytt's Computer-Use Vision + Mouse agent (with
    full Escape / mouse-grab / safety blocks!).
"""

from __future__ import annotations

import datetime
import json
import os
import re
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

import computer_use
import hands
import netwatch
import paths as pytt_paths
import reliability

ROOT_DIR = pytt_paths.APP_DATA_DIR
LESSONS_DIR = pytt_paths.DATA_DIR / "lessons"
FRAMES_DIR = LESSONS_DIR / "_frames"
LESSONS_DIR.mkdir(parents=True, exist_ok=True)


def _slugify(title: str) -> str:
    norm = reliability.normalize_plain(title)
    slug = re.sub(r"[^a-z0-9]+", "-", norm).strip("-")[:48]
    return slug or f"lecon-{int(time.time())}"


def list_lessons() -> list[dict[str, Any]]:
    LESSONS_DIR.mkdir(parents=True, exist_ok=True)
    items: list[dict[str, Any]] = []
    for p in sorted(LESSONS_DIR.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
        try:
            obj = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(obj, dict) and obj.get("id"):
                items.append({
                    "id": obj["id"],
                    "title": obj.get("title") or p.stem,
                    "summary": obj.get("summary") or "",
                    "inputs": obj.get("inputs") or [],
                    "steps_count": len(obj.get("steps") or []),
                    "created_at": obj.get("created_at") or "",
                    "steps": obj.get("steps") or [],
                })
        except Exception:
            continue
    return items


def load_lesson(query: str) -> dict[str, Any] | None:
    q = reliability.normalize_plain(query).strip()
    if not q:
        return None
    all_l = list_lessons()
    # Exact id or title match
    for l in all_l:
        if q == reliability.normalize_plain(l["id"]) or q == reliability.normalize_plain(l["title"]):
            p = LESSONS_DIR / f"{l['id']}.json"
            if p.exists():
                return json.loads(p.read_text(encoding="utf-8"))
    # Substring or token overlap match
    best = None
    best_sc = 0
    q_tokens = set(re.findall(r"[a-z0-9]{2,}", q))
    for l in all_l:
        lt = reliability.normalize_plain(l["title"] + " " + l["summary"])
        if q in lt or reliability.normalize_plain(l["title"]) in q:
            best = l
            break
        l_tokens = set(re.findall(r"[a-z0-9]{2,}", lt))
        sc = len(q_tokens & l_tokens)
        if sc > best_sc:
            best_sc = sc
            best = l
    if best:
        p = LESSONS_DIR / f"{best['id']}.json"
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
    return None


def save_lesson_json(lesson: dict[str, Any]) -> dict[str, Any]:
    LESSONS_DIR.mkdir(parents=True, exist_ok=True)
    lid = _slugify(str(lesson.get("id") or lesson.get("title") or "lecon"))
    lesson["id"] = lid
    lesson.setdefault("created_at", datetime.datetime.now().isoformat(timespec="seconds"))
    path = LESSONS_DIR / f"{lid}.json"
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(lesson, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return lesson


def delete_lesson(lesson_id: str) -> dict[str, Any]:
    lid = _slugify(lesson_id)
    p = LESSONS_DIR / f"{lid}.json"
    if not p.exists():
        return {"ok": False, "lessons": list_lessons(), "reply": f"Leçon « {lesson_id} » introuvable, monsieur."}
    try:
        p.unlink()
    except OSError as exc:
        return {"ok": False, "lessons": list_lessons(), "reply": f"Impossible de supprimer la leçon : {exc}"}
    return {"ok": True, "lessons": list_lessons(), "reply": f"Leçon « {lid} » supprimée, monsieur."}


def teach_verbal_lesson(title: str, instructions: str, inputs: list[str] | None = None) -> dict[str, Any]:
    """Save a lesson described directly by voice or text (no recording required)."""
    clean_title = " ".join((title or "").strip().split()) or "Tâche personnalisée"
    clean_inst = " ".join((instructions or "").strip().split())
    if not clean_inst:
        return {"ok": False, "reply": "Décrivez les étapes de la leçon à mémoriser, monsieur."}

    # Split natural French step chains ("puis", "ensuite", ";", ".")
    raw_parts = [s.strip(" .") for s in re.split(r"\b(?:puis|ensuite|apres ca|après ça|et ensuite)\b|;|\n", clean_inst, flags=re.IGNORECASE) if s.strip(" .")]
    steps = [
        {"index": i, "action": "instruction", "window": "", "target": part, "note": part}
        for i, part in enumerate(raw_parts or [clean_inst], 1)
    ]
    # Detect placeholder parameters like {client} or "un client"
    found_inputs = list(inputs or [])
    for m in re.findall(r"\{([a-zA-Z0-9_]+)\}", clean_inst):
        if m not in found_inputs:
            found_inputs.append(m)
    if not found_inputs and re.search(r"\bclient\b", reliability.normalize_plain(clean_title + " " + clean_inst)):
        found_inputs.append("client")

    lesson = save_lesson_json({
        "id": _slugify(clean_title),
        "title": clean_title,
        "summary": clean_inst[:260],
        "inputs": found_inputs,
        "steps": steps,
        "source": "verbal",
    })
    return {
        "ok": True,
        "lesson": lesson,
        "lessons": list_lessons(),
        "reply": f"Leçon « {lesson['title']} » enregistrée ({len(steps)} étape(s)), monsieur. Dites « À ton tour : {lesson['title']} » pour la rejouer.",
    }


class LessonRecorder:
    """
    Watches the user demonstrate a real workflow on Windows:
      - Polls left/right mouse clicks + cursor normalized coords (0..1000) + active window title
      - Captures compact JPEG keyframes on clicks (up to 10 frames)
      - Accepts live spoken annotations while demonstrating
      - Compiles everything into a parameterized JSON lesson when stopped
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop_ev = threading.Event()
        self._thread: threading.Thread | None = None
        self.recording: bool = False
        self.title: str = ""
        self.started_at: float = 0.0
        self.events: list[dict[str, Any]] = []
        self.notes: list[str] = []

    def status(self) -> dict[str, Any]:
        elapsed = round(time.time() - self.started_at, 1) if self.recording and self.started_at else 0.0
        return {
            "recording": self.recording,
            "title": self.title,
            "elapsed_s": elapsed,
            "events_count": len(self.events),
            "notes_count": len(self.notes),
        }

    def add_note(self, note: str) -> dict[str, Any]:
        clean = " ".join((note or "").strip().split())
        if not self.recording or not clean:
            return {"ok": False}
        self.notes.append(clean)
        self.events.append({
            "t": round(time.time() - self.started_at, 2),
            "kind": "voice_note",
            "window": hands.get_foreground_window_title(),
            "note": clean,
        })
        return {"ok": True, "notes_count": len(self.notes)}

    def start(self, title: str = "") -> dict[str, Any]:
        with self._lock:
            if self.recording:
                return {
                    "ok": False,
                    "status": self.status(),
                    "reply": f"J'observe déjà la démonstration « {self.title} », monsieur. Dites « C'est bon, j'ai fini » pour sauvegarder la leçon.",
                }
            clean_title = " ".join((title or "").strip().split()) or f"Démonstration {datetime.datetime.now().strftime('%H:%M')}"
            self.title = clean_title
            self.started_at = time.time()
            self.events = []
            self.notes = []
            self._stop_ev.clear()
            self.recording = True
            self._thread = threading.Thread(target=self._watch_loop, name="pytt-lesson-watch", daemon=True)
            self._thread.start()
        return {
            "ok": True,
            "status": self.status(),
            "reply": (
                f"Je vous regarde faire « {clean_title} », monsieur. "
                f"Effectuez vos actions normalement (vous pouvez commenter à voix haute), "
                f"puis dites « J'ai fini la démonstration » quand c'est terminé."
            ),
        }

    def _watch_loop(self) -> None:
        prev_left = False
        prev_right = False
        last_win = ""
        frames_saved = 0
        max_frames = 10
        FRAMES_DIR.mkdir(parents=True, exist_ok=True)
        session_tag = str(int(self.started_at))

        # Initial window context
        init_win = hands.get_foreground_window_title()
        if init_win:
            last_win = init_win
            self.events.append({"t": 0.0, "kind": "window", "window": init_win})

        while not self._stop_ev.is_set():
            now_rel = round(time.time() - self.started_at, 2)
            # Auto-cap at 4 minutes so a forgotten recording never runs forever
            if now_rel > 240.0:
                break

            cur_win = hands.get_foreground_window_title()
            if cur_win and cur_win != last_win:
                last_win = cur_win
                self.events.append({"t": now_rel, "kind": "window", "window": cur_win})

            l_down = hands.is_mouse_button_down("left")
            r_down = hands.is_mouse_button_down("right")

            if (l_down and not prev_left) or (r_down and not prev_right):
                btn = "right" if (r_down and not prev_right) else "left"
                cx, cy = hands.get_cursor_position()
                sw, sh = hands.get_screen_size()
                nx = max(0, min(1000, int(round(cx * 1000.0 / max(1, sw)))))
                ny = max(0, min(1000, int(round(cy * 1000.0 / max(1, sh)))))
                ev: dict[str, Any] = {
                    "t": now_rel,
                    "kind": "right_click" if btn == "right" else "click",
                    "x": nx,
                    "y": ny,
                    "px": [cx, cy],
                    "window": cur_win,
                }
                if frames_saved < max_frames:
                    try:
                        cap = hands.capture_screen_jpeg_b64(max_width=960)
                        if cap.get("ok"):
                            ev["jpeg_b64"] = cap["jpeg_b64"]
                            frames_saved += 1
                    except Exception:
                        pass
                self.events.append(ev)

            prev_left = l_down
            prev_right = r_down
            time.sleep(0.04)

    def _compile_lesson_with_llm(
        self,
        title: str,
        raw_events: list[dict[str, Any]],
        notes: list[str],
        config: dict[str, Any],
        offline_mode: bool,
    ) -> dict[str, Any]:
        # Build clean step trace without base64 blobs
        compact_events = [
            {k: v for k, v in ev.items() if k != "jpeg_b64"}
            for ev in raw_events[:30]
        ]

        # Deterministic baseline steps (always works 100% offline!)
        base_steps: list[dict[str, Any]] = []
        idx = 1
        for ev in compact_events:
            kind = ev.get("kind")
            win = str(ev.get("window") or "")
            if kind in ("click", "right_click"):
                base_steps.append({
                    "index": idx,
                    "action": kind,
                    "window": win,
                    "x": ev.get("x", 500),
                    "y": ev.get("y", 500),
                    "target": f"Zone ({ev.get('x')},{ev.get('y')}) dans {win or 'la fenêtre active'}",
                    "note": "",
                })
                idx += 1
            elif kind == "voice_note":
                base_steps.append({
                    "index": idx,
                    "action": "note",
                    "window": win,
                    "target": ev.get("note", ""),
                    "note": ev.get("note", ""),
                })
                idx += 1

        fallback_lesson = {
            "id": _slugify(title),
            "title": title,
            "summary": (
                " ; ".join(notes[:3])
                if notes
                else f"Démonstration enregistrée ({len(base_steps)} étape(s)) sur Windows."
            ),
            "inputs": ["cible"] if base_steps else [],
            "steps": base_steps,
            "source": "watch",
        }

        if offline_mode or not compact_events:
            return fallback_lesson

        groq_cfg = (config.get("brains") or {}).get("groq") or {}
        api_key = str(groq_cfg.get("api_key") or "").strip()
        if not api_key or api_key.startswith("PUT-YOUR-"):
            return fallback_lesson

        # Optionally label the captured keyframes + events into crisp reusable parameterized steps
        v_model = str(groq_cfg.get("vision_model") or "qwen/qwen3.8-27b")
        base_url = str(groq_cfg.get("base_url") or "https://api.groq.com/openai/v1").rstrip("/")

        content_parts: list[dict[str, Any]] = [{
            "type": "text",
            "text": (
                f"L'utilisateur vient de démontrer la tâche « {title} » sur Windows.\n"
                f"NOTES VOCALES : {json.dumps(notes, ensure_ascii=False)}\n"
                f"ÉVÉNEMENTS ENREGISTRÉS : {json.dumps(compact_events, ensure_ascii=False)}\n\n"
                "Transforme cette démonstration en UNE leçon JSON réutilisable et paramétrable (STRICTEMENT JSON valide, aucun texte autour) :\n"
                '{"title":"...","summary":"résumé court en 1 phrase","inputs":["param1"],'
                '"steps":[{"index":1,"action":"click|right_click|type|hotkey|open|note","window":"...","target":"nom lisible du bouton/champ","x":500,"y":300,"note":"instruction claire"}]}'
            ),
        }]
        # Attach up to 3 representative click keyframes so Vision identifies exact button labels!
        attached = 0
        for ev in raw_events:
            if ev.get("jpeg_b64") and attached < 3:
                content_parts.append({
                    "type": "image_url",
                    "image_url": {"url": f"data:image/jpeg;base64,{ev['jpeg_b64']}"},
                })
                attached += 1

        req = urllib.request.Request(
            f"{base_url}/chat/completions",
            data=json.dumps({
                "model": v_model,
                "messages": [{"role": "user", "content": content_parts}],
                "max_tokens": 600,
                "temperature": 0.1,
            }).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
                "User-Agent": "Pytt-Local/1.0",
            },
            method="POST",
        )
        try:
            with netwatch.urlopen(req, reason="lessons:compile_vision", timeout=25.0) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            raw = str(((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.IGNORECASE).strip()
            m = re.search(r"\{[\s\S]*\}", raw)
            if m:
                parsed = json.loads(m.group(0))
                if isinstance(parsed, dict) and isinstance(parsed.get("steps"), list) and parsed["steps"]:
                    return {
                        "id": _slugify(str(parsed.get("title") or title)),
                        "title": str(parsed.get("title") or title),
                        "summary": str(parsed.get("summary") or fallback_lesson["summary"]),
                        "inputs": [str(x) for x in (parsed.get("inputs") or [])[:5]],
                        "steps": parsed["steps"][:15],
                        "source": "watch+vision",
                    }
        except Exception:
            pass

        return fallback_lesson

    def stop_and_save(self, config: dict[str, Any], offline_mode: bool = False) -> dict[str, Any]:
        with self._lock:
            if not self.recording:
                return {
                    "ok": False,
                    "lessons": list_lessons(),
                    "reply": "Aucune démonstration n'est en cours d'enregistrement, monsieur.",
                }
            self._stop_ev.set()
            th = self._thread
            self.recording = False
        if th and th.is_alive():
            th.join(timeout=2.0)

        compiled = self._compile_lesson_with_llm(self.title, self.events, self.notes, config, offline_mode)
        saved = save_lesson_json(compiled)
        n_steps = len(saved.get("steps") or [])
        return {
            "ok": True,
            "lesson": saved,
            "lessons": list_lessons(),
            "reply": (
                f"Leçon « {saved['title']} » apprise et enregistrée ({n_steps} étape(s)), monsieur. "
                f"Dites « À ton tour : {saved['title']} » quand vous voudrez que je la rejoue."
            ),
        }


RECORDER = LessonRecorder()


def replay_lesson(
    lesson_query: str,
    new_input: str = "",
    config: dict[str, Any] | None = None,
    dry_run: bool = False,
    on_status: Any = None,
    on_narration: Any = None,
    offline_mode: bool = False,
) -> dict[str, Any]:
    """Replay a saved JSON lesson safely through Pytt's Vision + Mouse Computer-Use Agent."""
    lesson = load_lesson(lesson_query)
    if not lesson:
        avail = [l["title"] for l in list_lessons()[:5]]
        hint = f" Leçons disponibles : {', '.join(avail)}." if avail else " Aucune leçon enregistrée pour l'instant."
        return {"ok": False, "reply": f"Je n'ai pas trouvé de leçon correspondant à « {lesson_query} », monsieur.{hint}"}

    steps = lesson.get("steps") or []
    step_lines = []
    for st in steps[:8]:
        parts = [f"Étape {st.get('index', '?')} ({st.get('action', 'step')})"]
        if st.get("window"):
            parts.append(f"fenêtre « {st['window']} »")
        if st.get("target"):
            parts.append(f"cible « {st['target']} »")
        if "x" in st and "y" in st:
            parts.append(f"repère ≈({st['x']},{st['y']})")
        if st.get("note"):
            parts.append(str(st["note"]))
        step_lines.append(" — ".join(parts))

    param_line = f"\nNOUVEAU PARAMÈTRE À UTILISER : {new_input.strip()}" if new_input.strip() else ""
    goal = (
        f"Rejouer la leçon apprise « {lesson['title']} » : {lesson.get('summary', '')}"
        f"{param_line}\n"
        f"ÉTAPES APPRISES :\n" + "\n".join(step_lines)
    )
    res = computer_use.AGENT.run_task(
        goal,
        config or {},
        max_steps=max(4, min(8, len(steps) + 2)),
        dry_run=dry_run,
        on_status=on_status,
        on_narration=on_narration,
        offline_mode=offline_mode,
    )
    res["lesson"] = {"id": lesson["id"], "title": lesson["title"], "new_input": new_input}
    return res
