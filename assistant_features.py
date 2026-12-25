#!/usr/bin/env python3
"""
Pytt Assistant Intelligence, Memory, Persistence, Proactive Reminders,
Profiles, Privacy & Accessibility Store (assistant_features.py)
Python 3 standard library only — 100% local JSON storage under ./data/.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import time
import unicodedata
import uuid
from pathlib import Path
from typing import Any

import paths as pytt_paths

ROOT_DIR = pytt_paths.APP_DATA_DIR
DATA_DIR = pytt_paths.DATA_DIR
PREFS_FILE = DATA_DIR / "preferences.json"
MEMORY_FILE = DATA_DIR / "memory.json"
CONVS_FILE = DATA_DIR / "conversations.json"
REMINDERS_FILE = DATA_DIR / "reminders.json"
USER_PROFILE_FILE = DATA_DIR / "user_profile.md"

DATA_DIR.mkdir(parents=True, exist_ok=True)


def _norm(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", (text or "").lower())
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).strip()


def _atomic_write(path: Path, data: Any) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


# =============================================================================
# 1. PERSONALITY, PROFILES, PRIVACY & ACCESSIBILITY PREFERENCES
# =============================================================================
TONE_INSTRUCTIONS: dict[str, str] = {
    "majordome": "majordome britannique poli, vif et spirituel (appelle parfois l'utilisateur « monsieur »)",
    "amical": "compagnon chaleureux, naturel, bienveillant et détendu (tutoie naturellement)",
    "pro": "assistant exécutif ultra-professionnel, structuré, factuel et direct",
    "coach": "coach motivant, clair et orienté action concrète",
    "humour": "assistant malicieux avec une touche d'humour léger sans nuire à la précision",
}

DETAIL_INSTRUCTIONS: dict[str, str] = {
    "court": "Réponds en 1 phrase très courte et directe.",
    "equilibre": "Réponds de façon claire et concise (1 à 3 phrases courtes, agréables à l'oral).",
    "detaille": "Donne une explication structurée, complète et nuancée (3 à 6 phrases claires).",
}

PROFILE_INSTRUCTIONS: dict[str, str] = {
    "travail": "Mode TRAVAIL : privilégie l'efficacité, la précision opérationnelle et les prochaines actions concrètes.",
    "detente": "Mode DÉTENTE : ton posé, agréable et créatif, sans jargon inutile.",
    "etude": "Mode ÉTUDE : pédagogue et structuré ; explique le pourquoi avec un exemple simple si utile.",
    "conduite": "Mode CONDUITE : réponse ULTRA-COURTE (1 phrase max, zéro liste longue) pensée pour être écoutée sans regarder l'écran.",
}

DEFAULT_PREFS: dict[str, Any] = {
    "assistant_name": "Pytt",
    "user_name": "",
    "setup_completed": False,
    "tone": "majordome",
    "detail_level": "equilibre",
    "profile": "travail",
    "proactive_enabled": True,
    "background_wake": True,
    "privacy": {
        "save_history": True,
        "save_memory": True,
    },
    "accessibility": {
        "text_scale": "normal",  # "normal" | "large" | "xlarge"
        "subtitles": False,
        "high_contrast": False,
        "speech_rate": 1.0,
    },
}


def load_prefs() -> dict[str, Any]:
    merged = json.loads(json.dumps(DEFAULT_PREFS))
    had_explicit_setup = False
    if PREFS_FILE.exists():
        try:
            raw = json.loads(PREFS_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                had_explicit_setup = "setup_completed" in raw
                for k, v in raw.items():
                    if k in ("privacy", "accessibility") and isinstance(v, dict):
                        merged[k].update(v)
                    else:
                        merged[k] = v
        except Exception:
            pass
    else:
        if USER_PROFILE_FILE.exists():
            merged["setup_completed"] = True
        _atomic_write(PREFS_FILE, merged)
        return merged
    if not had_explicit_setup and USER_PROFILE_FILE.exists():
        merged["setup_completed"] = True
    return merged


def update_prefs(patch: dict[str, Any]) -> dict[str, Any]:
    cur = load_prefs()
    if "assistant_name" in patch and str(patch["assistant_name"]).strip():
        cur["assistant_name"] = str(patch["assistant_name"]).strip()[:24]
    if "user_name" in patch:
        cur["user_name"] = str(patch["user_name"] or "").strip()[:40]
    if "setup_completed" in patch:
        cur["setup_completed"] = bool(patch["setup_completed"])
    if patch.get("tone") in TONE_INSTRUCTIONS:
        cur["tone"] = patch["tone"]
    if patch.get("detail_level") in DETAIL_INSTRUCTIONS:
        cur["detail_level"] = patch["detail_level"]
    if patch.get("profile") in PROFILE_INSTRUCTIONS:
        cur["profile"] = patch["profile"]
    if "proactive_enabled" in patch:
        cur["proactive_enabled"] = bool(patch["proactive_enabled"])
    if "background_wake" in patch:
        cur["background_wake"] = bool(patch["background_wake"])

    if isinstance(patch.get("privacy"), dict):
        for k in ("save_history", "save_memory"):
            if k in patch["privacy"]:
                cur["privacy"][k] = bool(patch["privacy"][k])

    if isinstance(patch.get("accessibility"), dict):
        acc = patch["accessibility"]
        if acc.get("text_scale") in ("normal", "large", "xlarge"):
            cur["accessibility"]["text_scale"] = acc["text_scale"]
        if "subtitles" in acc:
            cur["accessibility"]["subtitles"] = bool(acc["subtitles"])
        if "high_contrast" in acc:
            cur["accessibility"]["high_contrast"] = bool(acc["high_contrast"])
        if "speech_rate" in acc:
            try:
                cur["accessibility"]["speech_rate"] = max(0.75, min(1.35, round(float(acc["speech_rate"]), 2)))
            except Exception:
                pass

    _atomic_write(PREFS_FILE, cur)
    return cur


# =============================================================================
# 2. PERSONALIZED USER MEMORY (Preferences, Facts, Editable/Deletable)
# =============================================================================
def load_memories() -> list[dict[str, Any]]:
    if not MEMORY_FILE.exists():
        _atomic_write(MEMORY_FILE, [])
        return []
    try:
        data = json.loads(MEMORY_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def add_memory(text: str, category: str = "preference") -> dict[str, Any]:
    prefs = load_prefs()
    if not prefs["privacy"].get("save_memory", True):
        return {
            "ok": False,
            "blocked_by_privacy": True,
            "memories": load_memories(),
            "reply": "L'enregistrement de la mémoire personnalisée est désactivé dans vos réglages de confidentialité, monsieur.",
        }
    clean = " ".join((text or "").strip().split())
    if not clean:
        return {"ok": False, "memories": load_memories(), "reply": "Le souvenir est vide, monsieur."}
    mems = load_memories()
    norm_new = _norm(clean)
    for m in mems:
        if _norm(m.get("text", "")) == norm_new:
            return {"ok": True, "item": m, "memories": mems, "reply": f"Je retenais déjà cela : « {clean} », monsieur."}
    item = {
        "id": "mem-" + uuid.uuid4().hex[:8],
        "category": category,
        "text": clean,
        "created_at": datetime.datetime.now().isoformat(timespec="seconds"),
    }
    mems.append(item)
    _atomic_write(MEMORY_FILE, mems)
    return {"ok": True, "item": item, "memories": mems, "reply": f"C'est bien retenu dans ma mémoire personnelle : « {clean} », monsieur."}


def update_memory(mem_id: str, new_text: str) -> dict[str, Any]:
    clean = " ".join((new_text or "").strip().split())
    if not clean:
        return {"ok": False, "memories": load_memories(), "reply": "Texte vide."}
    mems = load_memories()
    for m in mems:
        if m.get("id") == mem_id:
            m["text"] = clean
            m["updated_at"] = datetime.datetime.now().isoformat(timespec="seconds")
            _atomic_write(MEMORY_FILE, mems)
            return {"ok": True, "item": m, "memories": mems, "reply": "Mémoire mise à jour, monsieur."}
    return {"ok": False, "memories": mems, "reply": "Souvenir introuvable."}


def delete_memory(mem_id: str) -> dict[str, Any]:
    mems = load_memories()
    kept = [m for m in mems if m.get("id") != mem_id]
    if len(kept) == len(mems):
        return {"ok": False, "memories": mems, "reply": "Souvenir introuvable."}
    _atomic_write(MEMORY_FILE, kept)
    return {"ok": True, "memories": kept, "reply": "Souvenir effacé de ma mémoire, monsieur."}


def forget_matching_memory(query: str) -> dict[str, Any]:
    q = _norm(query)
    if len(q) < 2:
        return {"ok": False, "memories": load_memories(), "reply": "Précisez ce que je dois oublier, monsieur."}
    mems = load_memories()
    removed = [m for m in mems if q in _norm(m.get("text", ""))]
    if not removed:
        return {"ok": False, "memories": mems, "reply": f"Aucun souvenir personnel ne correspond à « {query} », monsieur."}
    kept = [m for m in mems if m not in removed]
    _atomic_write(MEMORY_FILE, kept)
    return {
        "ok": True,
        "removed": len(removed),
        "memories": kept,
        "reply": f"J'ai oublié {len(removed)} souvenir(s) lié(s) à « {query} », monsieur.",
    }


def clear_all_memories() -> dict[str, Any]:
    _atomic_write(MEMORY_FILE, [])
    return {"ok": True, "memories": [], "reply": "Toute ma mémoire personnalisée a été effacée, monsieur."}


# =============================================================================
# 2B. PERSONAL USER DOSSIER FILE (data/user_profile.md) — SMART SECTION RETRIEVER
# =============================================================================
_PROFILE_STOPWORDS = {
    "le", "la", "les", "un", "une", "des", "du", "de", "d", "l", "et", "ou", "a", "au", "aux",
    "en", "dans", "sur", "pour", "par", "avec", "sans", "ce", "cet", "cette", "ces", "mon", "ma",
    "mes", "ton", "ta", "tes", "son", "sa", "ses", "je", "tu", "il", "elle", "on", "nous", "vous",
    "ils", "elles", "me", "te", "se", "qui", "que", "quoi", "dont", "est", "sont", "suis", "es",
    "etre", "avoir", "ai", "as", "a", "fait", "faire", "peux", "peut", "dis", "moi", "sur", "tout",
    "tous", "toute", "toutes", "plus", "tres", "bien", "pas", "ne", "y", "si", "comme", "quand",
    "comment", "pourquoi", "quel", "quelle", "quels", "quelles", "estce", "pytt", "utilisateur",
}

_PROFILE_TOPIC_BOOSTS: list[tuple[tuple[str, ...], tuple[str, ...]]] = [
    (
        ("compagne", "compagnon", "femme", "mari", "copine", "epouse", "conjoint", "conjointe",
         "bebe", "enfant", "grossesse", "enceinte", "famille", "couple", "maternite", "assurance"),
        ("relation actuelle", "vie personnelle", "famille"),
    ),
    (
        ("travail", "boulot", "job", "metier", "poste", "agence", "patron", "dirigeant", "boss",
         "client", "clients", "entreprise", "carriere", "professionnel"),
        ("profil general", "environnement professionnel", "clients"),
    ),
    (
        ("voiture", "auto", "automobile", "batterie", "catalyseur", "carburant",
         "manette", "bluetooth", "quotidien"),
        ("vie personnelle et sujets du quotidien", "materiel"),
    ),
    (
        ("pc", "ordinateur", "laptop", "portable", "gpu", "materiel", "windows", "pilotes"),
        ("materiel et environnement informatique",),
    ),
    (
        ("budget", "cout", "couts", "prix", "fcfa", "gratuit", "abonnement", "tarif", "tarifs",
         "paiement", "mobile money", "stripe", "paypal"),
        ("budget et arbitrages", "paiements et services", "preferences et contraintes"),
    ),
    (
        ("projet", "projets", "saas", "application", "applications", "appli", "produit", "produits",
         "travaille", "developpe", "cree"),
        ("projets personnels", "autres projets"),
    ),
    (
        ("outil", "outils", "logiciel", "logiciels", "techno", "technologies", "stack", "figma",
         "photoshop", "wordpress", "nextjs", "react", "cloudflare", "neon", "supabase"),
        ("outils et technologies", "gestion de projet"),
    ),
    (
        ("marketing", "pub", "publicite", "campagne", "campagnes", "meta", "google ads", "cpm",
         "ctr", "cpc", "impressions", "medical talent", "hopital americain"),
        ("marketing, publicite et analyse", "clients"),
    ),
    (
        ("qui suis", "parle moi de moi", "sais tu sur moi", "tu sais sur moi", "sais sur moi",
         "retiens sur moi", "connais sur moi", "a propos de moi", "ma vie", "mon profil",
         "presente moi", "resume ma vie", "mes infos", "tout sur moi", "tu me connais"),
        ("2. profil general", "profil general", "relation actuelle", "environnement professionnel"),
    ),
]


def load_user_profile() -> str:
    if not USER_PROFILE_FILE.exists():
        return ""
    try:
        return USER_PROFILE_FILE.read_text(encoding="utf-8", errors="replace").strip()
    except Exception:
        return ""


def parse_user_profile_sections(text: str | None = None) -> list[dict[str, Any]]:
    raw = load_user_profile() if text is None else (text or "")
    if not raw.strip():
        return []
    sections: list[dict[str, Any]] = []
    cur_h1 = ""
    cur_title = "Introduction"
    cur_lines: list[str] = []

    def _flush() -> None:
        body = "\n".join(cur_lines).strip()
        if body:
            full_title = f"{cur_h1} — {cur_title}" if (cur_h1 and cur_title != cur_h1 and cur_title != "Introduction") else cur_title
            sections.append({
                "title": full_title,
                "h1": cur_h1,
                "heading": cur_title,
                "body": body,
                "norm_title": _norm(full_title),
                "norm_body": _norm(body),
            })

    for line in raw.splitlines():
        m1 = re.match(r"^#\s+(.+)$", line)
        m2 = re.match(r"^##\s+(.+)$", line)
        if m1:
            _flush()
            cur_h1 = m1.group(1).strip()
            cur_title = cur_h1
            cur_lines = []
        elif m2:
            _flush()
            cur_title = m2.group(1).strip()
            cur_lines = []
        else:
            cur_lines.append(line)
    _flush()
    return sections


def get_user_profile_meta() -> dict[str, Any]:
    exists = USER_PROFILE_FILE.exists()
    text = load_user_profile() if exists else ""
    secs = parse_user_profile_sections(text) if text else []
    updated_at = ""
    if exists:
        try:
            updated_at = datetime.datetime.fromtimestamp(USER_PROFILE_FILE.stat().st_mtime).isoformat(timespec="seconds")
        except Exception:
            pass
    return {
        "exists": bool(text),
        "path": str(USER_PROFILE_FILE),
        "chars": len(text),
        "kb": round(len(text.encode("utf-8")) / 1024.0, 1) if text else 0.0,
        "sections_count": len(secs),
        "updated_at": updated_at,
        "headings": [s["heading"] for s in secs[:24]],
    }


def save_user_profile(content: str) -> dict[str, Any]:
    clean = (content or "").replace("\r\n", "\n").strip()
    if not clean:
        return {"ok": False, "meta": get_user_profile_meta(), "reply": "Le fichier de profil est vide, monsieur."}
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = USER_PROFILE_FILE.with_suffix(".md.tmp")
    tmp.write_text(clean + "\n", encoding="utf-8")
    os.replace(tmp, USER_PROFILE_FILE)
    meta = get_user_profile_meta()
    return {
        "ok": True,
        "meta": meta,
        "reply": f"Dossier personnel enregistré ({meta['sections_count']} sections, {meta['kb']} Ko), monsieur.",
    }


def build_starter_profile_markdown(
    user_name: str = "",
    role: str = "",
    city: str = "",
    bio: str = "",
    projects: str = "",
    preferences: str = "",
) -> str:
    """Build a clean, structured personal Markdown profile from the First-Run Setup Wizard."""
    today = datetime.date.today().isoformat()
    nm = (user_name or "Utilisateur").strip()
    lines = [
        f"# PROFIL UTILISATEUR — {nm.upper()}",
        f"**Dernière mise à jour :** {today}",
        "",
        "# 2. Profil général",
        f"- **Prénom :** {nm}",
    ]
    if city.strip():
        lines.append(f"- **Ville / pays :** {city.strip()}")
    if role.strip():
        lines.append(f"- **Activité / rôle :** {role.strip()}")
    lines.append("- **Langue principale :** français")
    if bio.strip():
        lines.extend(["", "# 3. Contexte & présentation", bio.strip()])
    if projects.strip():
        lines.extend(["", "# 6. Projets personnels et professionnels", projects.strip()])
    if preferences.strip():
        lines.extend(["", "# 4. Préférences de collaboration", preferences.strip()])
    lines.extend([
        "",
        "# 17. Confidentialité",
        "- Fichier strictement local dans `./data/user_profile.md` (ne jamais y stocker de mots de passe ni de clés API).",
    ])
    return "\n".join(lines).strip() + "\n"


def clear_user_profile() -> dict[str, Any]:
    try:
        if USER_PROFILE_FILE.exists():
            USER_PROFILE_FILE.unlink()
    except Exception:
        pass
    return {"ok": True, "meta": get_user_profile_meta(), "reply": "Dossier personnel effacé, monsieur."}


def _build_core_identity_brief(sections: list[dict[str, Any]]) -> str:
    """Compact always-on personal & professional anchor (~650 chars) extracted from user_profile.md."""
    if not sections:
        return ""
    picks: list[str] = []
    # 1. Core profile (Section 2)
    for s in sections:
        if "profil general" in s["norm_title"] or s["norm_title"].startswith("2."):
            lines = [ln.strip() for ln in s["body"].splitlines() if ln.strip().startswith("- ")][:6]
            if lines:
                picks.append("Identité : " + " | ".join(ln[2:] for ln in lines))
            break
    # 2. Agency / Work (Section 3)
    for s in sections:
        if "environnement professionnel" in s["norm_title"] or s["norm_title"].startswith("3."):
            lines = [ln.strip() for ln in s["body"].splitlines() if ln.strip().startswith("- ")][:3]
            if lines:
                picks.append("Travail : " + " | ".join(ln[2:] for ln in lines))
            break
    # 3. Personal & Family core (Section 14)
    for s in sections:
        if "relation actuelle" in s["norm_title"] or "vie personnelle" in s["norm_title"]:
            lines = [ln.strip() for ln in s["body"].splitlines() if ln.strip().startswith("- ")][:2]
            if lines:
                picks.append("Vie personnelle (discrétion requise) : " + " | ".join(ln[2:] for ln in lines))
            break
    # 4. List of project headings under #6 & #7
    proj_names = [
        re.sub(r"^\d+(?:\.\d+)?\s*", "", s["heading"]).strip()
        for s in sections
        if re.match(r"^(6|7)\.\d+", s["heading"])
    ]
    if proj_names:
        picks.append("Projets connus : " + ", ".join(proj_names[:14]) + ".")
    # Fallback for custom user files without numbered headings: first 500 chars
    if not picks:
        raw_first = sections[0]["body"].replace("\n", " ").strip()
        picks.append(raw_first[:520])
    picks.append(
        "Règle dossier perso : distingue faits confirmés / pistes à confirmer / infos anciennes ; "
        "n'invente jamais ; reste discret sur la vie privée sauf si la question porte dessus."
    )
    return "\n".join(f"- {p}" for p in picks)


def retrieve_profile_context(question: str, max_chars: int = 3800) -> tuple[str, list[str]]:
    """Return the most relevant full sections from data/user_profile.md for the current question."""
    sections = parse_user_profile_sections()
    if not sections or not (question or "").strip():
        return "", []

    nq = _norm(question)
    q_tokens = [tok for tok in re.findall(r"[a-z0-9]{2,}", nq) if tok not in _PROFILE_STOPWORDS]

    # Collect boosted heading fragments triggered by French life/work phrasing
    boosted_targets: list[str] = []
    for triggers, targets in _PROFILE_TOPIC_BOOSTS:
        if any(tr in nq for tr in triggers):
            boosted_targets.extend(targets)

    scored: list[tuple[float, dict[str, Any]]] = []
    for sec in sections:
        # Skip meta intro/toc unless directly asked about rules
        if sec["norm_title"].startswith("profil utilisateur"):
            continue
        score = 0.0
        nt = sec["norm_title"]
        nb = sec["norm_body"]

        for bt in boosted_targets:
            if bt in nt:
                score += 6.0
            elif bt in nb:
                score += 2.5

        for tok in q_tokens:
            if tok in nt:
                score += 4.5
            elif len(tok) >= 3 and re.search(rf"\b{re.escape(tok)}", nb):
                score += 1.6

        if score >= 2.2:
            scored.append((score, sec))

    if not scored:
        return "", []

    scored.sort(key=lambda x: x[0], reverse=True)
    chosen_blocks: list[str] = []
    chosen_titles: list[str] = []
    used = 0
    for _sc, sec in scored[:5]:
        block = f"### {sec['title']}\n{sec['body']}"
        if used + len(block) > max_chars:
            rem = max_chars - used
            if rem > 260:
                chosen_blocks.append(block[:rem].rsplit("\n", 1)[0] + "\n…")
                chosen_titles.append(sec["heading"])
            break
        chosen_blocks.append(block)
        chosen_titles.append(sec["heading"])
        used += len(block) + 2

    return "\n\n".join(chosen_blocks), chosen_titles


# =============================================================================
# 3. PERSISTENT CONVERSATIONS (Resume, Switch, Search, Delete)
# =============================================================================
def _load_convs_store() -> dict[str, Any]:
    if CONVS_FILE.exists():
        try:
            data = json.loads(CONVS_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("conversations"), list):
                return data
        except Exception:
            pass
    cid = "conv-" + uuid.uuid4().hex[:8]
    now = datetime.datetime.now().isoformat(timespec="seconds")
    store = {
        "active_id": cid,
        "conversations": [
            {"id": cid, "title": "Discussion principale", "created_at": now, "updated_at": now, "messages": []}
        ],
    }
    _atomic_write(CONVS_FILE, store)
    return store


def _save_convs_store(store: dict[str, Any]) -> None:
    _atomic_write(CONVS_FILE, store)


def list_conversations_summary() -> dict[str, Any]:
    st = _load_convs_store()
    items = []
    for c in reversed(st["conversations"]):
        msgs = c.get("messages") or []
        items.append({
            "id": c["id"],
            "title": c.get("title") or "Sans titre",
            "updated_at": c.get("updated_at") or c.get("created_at") or "",
            "message_count": len(msgs),
            "preview": (msgs[-1]["content"][:90] if msgs else ""),
        })
    return {"active_id": st.get("active_id"), "conversations": items[:25]}


def get_active_conversation() -> dict[str, Any]:
    st = _load_convs_store()
    aid = st.get("active_id")
    for c in st["conversations"]:
        if c["id"] == aid:
            return c
    if st["conversations"]:
        st["active_id"] = st["conversations"][-1]["id"]
        _save_convs_store(st)
        return st["conversations"][-1]
    return create_new_conversation()["conversation"]


def get_active_conversation_summary() -> str:
    st = _load_convs_store()
    aid = st.get("active_id")
    for c in st["conversations"]:
        if c["id"] == aid:
            return str(c.get("summary") or "").strip()
    return ""


def update_active_conversation_summary(summary_text: str, summarized_count: int) -> None:
    clean = " ".join((summary_text or "").strip().split())
    if not clean:
        return
    st = _load_convs_store()
    aid = st.get("active_id")
    for c in st["conversations"]:
        if c["id"] == aid:
            c["summary"] = clean[:900]
            c["summarized_count"] = int(summarized_count)
            _save_convs_store(st)
            return


def get_turns_needing_summary(keep_recent_msgs: int = 12) -> tuple[str, list[dict[str, str]], int]:
    """Return (existing_summary, older_messages_to_fold, new_summarized_count) when history grows long."""
    st = _load_convs_store()
    aid = st.get("active_id")
    for c in st["conversations"]:
        if c["id"] == aid:
            msgs = c.get("messages") or []
            prev_count = int(c.get("summarized_count") or 0)
            cutoff = len(msgs) - keep_recent_msgs
            if cutoff <= prev_count + 3:
                return "", [], prev_count
            chunk = [
                {"role": m.get("role", "user"), "content": str(m.get("content") or "")[:320]}
                for m in msgs[prev_count:cutoff]
                if m.get("role") in ("user", "assistant")
            ]
            return str(c.get("summary") or ""), chunk, cutoff
    return "", [], 0


def get_llm_history(max_pairs: int = 8) -> list[dict[str, str]]:
    conv = get_active_conversation()
    msgs = conv.get("messages") or []
    out: list[dict[str, str]] = []
    for m in msgs[-(max_pairs * 2):]:
        role = m.get("role")
        content = m.get("llm_content") or m.get("content") or ""
        if role in ("user", "assistant") and content:
            out.append({"role": role, "content": str(content)})
    return out


def append_conversation_turn(
    user_text: str,
    assistant_text: str,
    llm_assistant_text: str | None = None,
    sources: list[dict[str, Any]] | None = None,
) -> None:
    prefs = load_prefs()
    if not prefs["privacy"].get("save_history", True):
        return
    st = _load_convs_store()
    aid = st.get("active_id")
    target = None
    for c in st["conversations"]:
        if c["id"] == aid:
            target = c
            break
    if target is None:
        cid = "conv-" + uuid.uuid4().hex[:8]
        now = datetime.datetime.now().isoformat(timespec="seconds")
        target = {"id": cid, "title": "Nouvelle discussion", "created_at": now, "updated_at": now, "messages": []}
        st["conversations"].append(target)
        st["active_id"] = cid

    now = datetime.datetime.now().isoformat(timespec="seconds")
    if not target["messages"] and user_text.strip():
        target["title"] = user_text.strip()[:48]
    target["messages"].append({"role": "user", "content": user_text, "ts": now})
    target["messages"].append({
        "role": "assistant",
        "content": assistant_text,
        "llm_content": llm_assistant_text or assistant_text,
        "sources": sources or [],
        "ts": now,
    })
    # Cap per-conversation length cleanly
    if len(target["messages"]) > 80:
        target["messages"] = target["messages"][-80:]
    target["updated_at"] = now
    # Keep at most 30 persistent conversations
    if len(st["conversations"]) > 30:
        st["conversations"] = st["conversations"][-30:]
    _save_convs_store(st)


def create_new_conversation(title: str = "Nouvelle discussion") -> dict[str, Any]:
    st = _load_convs_store()
    cid = "conv-" + uuid.uuid4().hex[:8]
    now = datetime.datetime.now().isoformat(timespec="seconds")
    conv = {"id": cid, "title": title, "created_at": now, "updated_at": now, "messages": []}
    st["conversations"].append(conv)
    st["active_id"] = cid
    _save_convs_store(st)
    return {
        "ok": True,
        "conversation": conv,
        "list": list_conversations_summary(),
        "reply": "Nouvelle conversation ouverte, monsieur. Je vous écoute.",
    }


def select_conversation(conv_id: str) -> dict[str, Any]:
    st = _load_convs_store()
    for c in st["conversations"]:
        if c["id"] == conv_id:
            st["active_id"] = conv_id
            _save_convs_store(st)
            return {
                "ok": True,
                "conversation": c,
                "list": list_conversations_summary(),
                "reply": f"Conversation « {c.get('title', 'Sans titre')} » reprise ({len(c.get('messages', []))} messages), monsieur.",
            }
    return {"ok": False, "reply": "Conversation introuvable, monsieur."}


def delete_conversation(conv_id: str) -> dict[str, Any]:
    st = _load_convs_store()
    st["conversations"] = [c for c in st["conversations"] if c["id"] != conv_id]
    if not st["conversations"]:
        cid = "conv-" + uuid.uuid4().hex[:8]
        now = datetime.datetime.now().isoformat(timespec="seconds")
        st["conversations"] = [{"id": cid, "title": "Discussion principale", "created_at": now, "updated_at": now, "messages": []}]
    if st.get("active_id") == conv_id:
        st["active_id"] = st["conversations"][-1]["id"]
    _save_convs_store(st)
    return {"ok": True, "list": list_conversations_summary(), "reply": "Discussion supprimée, monsieur."}


def clear_all_conversations() -> dict[str, Any]:
    cid = "conv-" + uuid.uuid4().hex[:8]
    now = datetime.datetime.now().isoformat(timespec="seconds")
    st = {
        "active_id": cid,
        "conversations": [{"id": cid, "title": "Discussion principale", "created_at": now, "updated_at": now, "messages": []}],
    }
    _save_convs_store(st)
    return {"ok": True, "list": list_conversations_summary(), "reply": "Tout l'historique des conversations a été effacé, monsieur."}


# =============================================================================
# 4. PROACTIVE REMINDERS & TIMED ALERTS
# =============================================================================
def load_reminders() -> list[dict[str, Any]]:
    if not REMINDERS_FILE.exists():
        _atomic_write(REMINDERS_FILE, [])
        return []
    try:
        data = json.loads(REMINDERS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def add_reminder_in(seconds: float, text: str) -> dict[str, Any]:
    clean = " ".join((text or "").strip().split())
    if not clean:
        return {"ok": False, "reminders": load_reminders(), "reply": "Que dois-je vous rappeler, monsieur ?"}
    due_ts = time.time() + max(5.0, float(seconds))
    due_dt = datetime.datetime.fromtimestamp(due_ts)
    item = {
        "id": "rem-" + uuid.uuid4().hex[:8],
        "text": clean,
        "due_ts": due_ts,
        "due_iso": due_dt.strftime("%Y-%m-%d %H:%M:%S"),
        "triggered": False,
        "created_at": datetime.datetime.now().isoformat(timespec="seconds"),
    }
    rems = load_reminders()
    rems.append(item)
    _atomic_write(REMINDERS_FILE, rems)
    mins = round(seconds / 60.0, 1)
    when_lbl = f"à {due_dt.strftime('%H:%M')}" if seconds >= 60 else f"dans {int(seconds)} secondes"
    return {
        "ok": True,
        "item": item,
        "reminders": active_reminders(),
        "reply": f"Rappel programmé {when_lbl} ({mins:g} min) : « {clean} », monsieur.",
    }


def add_reminder_at(hour: int, minute: int, text: str) -> dict[str, Any]:
    now = datetime.datetime.now()
    target = now.replace(hour=max(0, min(23, hour)), minute=max(0, min(59, minute)), second=0, microsecond=0)
    if target <= now:
        target += datetime.timedelta(days=1)
    return add_reminder_in((target - now).total_seconds(), text)


def active_reminders() -> list[dict[str, Any]]:
    return [r for r in load_reminders() if not r.get("triggered")]


def delete_reminder(rem_id: str) -> dict[str, Any]:
    rems = [r for r in load_reminders() if r.get("id") != rem_id]
    _atomic_write(REMINDERS_FILE, rems)
    return {"ok": True, "reminders": active_reminders(), "reply": "Rappel supprimé, monsieur."}


def pop_due_reminders() -> list[dict[str, Any]]:
    """Return any proactive reminders whose due time has arrived and mark them triggered."""
    prefs = load_prefs()
    if not prefs.get("proactive_enabled", True):
        return []
    now_ts = time.time()
    rems = load_reminders()
    due: list[dict[str, Any]] = []
    changed = False
    for r in rems:
        if not r.get("triggered") and float(r.get("due_ts", 0)) <= now_ts:
            r["triggered"] = True
            r["triggered_at"] = datetime.datetime.now().isoformat(timespec="seconds")
            due.append(r)
            changed = True
    if changed:
        _atomic_write(REMINDERS_FILE, rems[-50:])
    return due


# =============================================================================
# 5. DYNAMIC PERSONA BUILDER (Name, Tone, Detail, Profile, Sources, User Memory)
# =============================================================================
def build_dynamic_system_prompt(
    base_fallback_name: str = "Pytt",
    native_tools_enabled: bool = False,
    question: str = "",
    profile_budget: int = 3800,
) -> str:
    prefs = load_prefs()
    name = prefs.get("assistant_name") or base_fallback_name
    tone = TONE_INSTRUCTIONS.get(prefs.get("tone", "majordome"), TONE_INSTRUCTIONS["majordome"])
    profile = prefs.get("profile", "travail")
    detail = (
        DETAIL_INSTRUCTIONS["court"]
        if profile == "conduite"
        else DETAIL_INSTRUCTIONS.get(prefs.get("detail_level", "equilibre"), DETAIL_INSTRUCTIONS["equilibre"])
    )
    prof_rule = PROFILE_INSTRUCTIONS.get(profile, PROFILE_INSTRUCTIONS["travail"])

    mems = load_memories()
    mem_block = ""
    if mems:
        lines = "\n".join(f"- {m['text']}" for m in mems[-14:])
        mem_block = f"\n\nMÉMOIRE PERSONNALISÉE DE L'UTILISATEUR :\n{lines}"

    profile_block = ""
    prof_sections = parse_user_profile_sections()
    if prof_sections:
        core_brief = _build_core_identity_brief(prof_sections)
        if core_brief:
            profile_block += f"\n\nDOSSIER PERSONNEL — REPÈRES ESSENTIELS :\n{core_brief}"
        if question and profile_budget > 0:
            matched_ctx, _titles = retrieve_profile_context(question, max_chars=profile_budget)
            if matched_ctx:
                profile_block += (
                    "\n\nDOSSIER PERSONNEL — EXTRAITS PERTINENTS POUR CETTE QUESTION "
                    "(utilise ces faits fidèlement si la question concerne l'utilisateur, sa vie, son travail ou ses projets) :\n"
                    f"{matched_ctx}"
                )

    conv_summary = get_active_conversation_summary()
    summary_block = ""
    if conv_summary:
        summary_block = f"\n\nRÉSUMÉ DES ÉCHANGES PRÉCÉDENTS DE CETTE DISCUSSION :\n{conv_summary}"

    if native_tools_enabled:
        tools_section = (
            "OUTILS NATIFS DISPONIBLES (très important) :\n"
            "- Tu disposes de vrais outils pour agir sur le PC Windows de l'utilisateur (lancer/fermer une appli ou un dossier sur C:/D:, "
            "chercher et lire des fichiers sur C:/D:, interroger la galaxie de documents, voir l'écran, contrôler le son/média, "
            "chercher sur le Web, enregistrer un souvenir personnel ou créer un rappel).\n"
            "- Dès que l'utilisateur veut exécuter une action concrète (même formulée librement ou avec une faute de dictée vocale), "
            "APPELLE l'outil correspondant au lieu de lui dire de cliquer sur une icône ! Tu peux enchaîner plusieurs outils si besoin.\n"
            "- Pour une simple question de culture générale, de conseil, de rédaction ou de conversation, réponds directement sans appeler d'outil."
        )
    else:
        tools_section = (
            "BALISES D'ACTION PC :\n"
            "- Ouvrir une application, navigateur, dossier ou site -> [LAUNCH:nom]\n"
            "- Fermer une application -> [CLOSE:nom]\n"
            "- Analyser l'écran -> [VISION]\n"
            "- Volume/média/bureau -> [MEDIA:vol_up|vol_down|vol_mute|media_play_pause|media_next|media_prev|show_desktop]\n"
            "- Chercher un fichier -> [SEARCH_PC:mot-clé]\n"
            "- Nombre total de documents -> [COUNT]\n"
            "- Besoin d'Internet -> [OFFLINE]"
        )

    return (
        f"Tu es {name}, {tone}, en français.\n\n"
        f"RÈGLES :\n"
        f"1. {detail}\n"
        f"2. {prof_rule}\n"
        f"3. L'utilisateur te parle souvent au micro : corrige mentalement les petites erreurs phonétiques de dictée "
        f"(ex. « ouh plus navigateur edge » = « ouvre le navigateur Edge », « tchat gpt » = « ChatGPT ») et réponds à son intention réelle.\n"
        f"4. Si des NOTES ou EXTRAITS DE FICHIERS sont fournis ci-dessous, ne les utilise QUE s'ils ont un vrai rapport avec la demande et cite leur nom clairement. "
        f"Si la question est une discussion courante sans lien avec ces notes, IGNORE les notes totalement.\n"
        f"5. Pour toute question générale (culture, code, business, design, sciences, conseils, rédaction, traduction…), réponds de façon brillante, structurée, naturelle et précise. "
        f"Si une information est incertaine, dis-le honnêtement au lieu d'inventer.\n"
        f"6. Évite le markdown lourd inutile (tableaux complexes, étoiles en excès) afin que tes réponses soient agréables à lire ET fluides à l'oral.\n"
        f"7. Si on demande ton coût, réponds : rien, tu vis sur cette machine.\n"
        f"8. N'écris JAMAIS de balises <tool_call>, <function=...>, <parameter=...>, <think> ou de JSON technique dans ta réponse texte : réponds toujours en français naturel.\n\n"
        f"{tools_section}"
        f"{summary_block}"
        f"{profile_block}"
        f"{mem_block}"
    )
