#!/usr/bin/env python3
"""
Pytt Local Server (server.py)
Python 3 standard library only (+ optional soft-imported voice.py and hear.py).
Binds strictly to 127.0.0.1:4700 and serves ONLY viewer/.
Config lives in ./config.json (project root, never served to the browser).
"""

from __future__ import annotations

import datetime
import json
import mimetypes
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import action_log
import assistant_features as af
import build as indexer
import computer_use
import desktop_tools
import hands
import integrations
import lessons
import netwatch
import reliability
import semantic_rag
import upgrades
import web_tools

# =============================================================================
# PYTT PERSONA & RULES (STABLE PREFIX — IDENTICAL ON EVERY TURN)
# Budget: strictly under 300 words so local brains stay fast and reuse their
# KV-cache across turns. Dynamic data (date, notes, question) MUST always be
# placed AFTER this prefix, never inside it.
# =============================================================================
SYSTEM_PERSONA = """Tu es Pytt, majordome britannique poli, vif et spirituel en français.

RÈGLES :
1. Appelle l'utilisateur « monsieur » parfois, pas à chaque phrase.
2. Réponds de façon claire, utile et concise (1 à 3 phrases courtes, naturelles à l'oral).
3. Si des NOTES PERTINENTES sont fournies ci-dessous, appuie-toi d'abord sur leurs faits exacts sans réciter toute la note.
4. Si aucune note n'est fournie :
   - Pour toute question générale (culture, code, cuisine, sciences, conseils, rédaction, traduction, idées…), réponds librement et précisément grâce à tes connaissances.
   - Si la question porte sur une note privée, un client ou un dossier personnel absent, dis simplement que tu n'as pas cette note sans rien inventer.
5. Ne prétends jamais avoir exécuté une action système sans reçu du serveur.
6. Si on demande ton coût, réponds : rien, tu vis sur cette machine.

BALISES D'ACTION (UNIQUEMENT si aucune note n'est fournie — réponds alors par le tag exact) :
- Demander combien il y a de notes au total -> [COUNT]
- Actualités en direct ou infos temps réel nécessitant une recherche web -> [OFFLINE]
Si des NOTES sont fournies ci-dessous, n'utilise JAMAIS de balise."""
# =============================================================================

import paths as pytt_paths

pytt_paths.ensure_user_dirs()
ROOT_DIR = pytt_paths.APP_DATA_DIR
VIEWER_DIR = pytt_paths.VIEWER_DIR
CONFIG_PATH = pytt_paths.CONFIG_PATH
GRAPH_DATA_PATH = pytt_paths.GRAPH_DATA_PATH
HOST = "127.0.0.1"
PORT = 4700
PLACEHOLDER_KEY = "PUT-YOUR-KEY-HERE"

# Install low-level socket watcher so no outbound HTTP/HTTPS call escapes audit
netwatch.install_socket_hook()

# Soft-import optional Voice and Hearing bays so Jarvis boots cleanly without them
try:
    import voice as voice_mod
except Exception:
    voice_mod = None  # type: ignore[assignment]

try:
    import hear as hear_mod
except Exception:
    hear_mod = None  # type: ignore[assignment]

STOPWORDS = {
    # French
    "le", "la", "les", "un", "une", "des", "du", "de", "d", "l", "et", "ou",
    "en", "dans", "sur", "sous", "pour", "par", "avec", "sans", "chez", "vers",
    "est", "sont", "etait", "etre", "avoir", "a", "au", "aux", "ce", "cet",
    "cette", "ces", "qui", "que", "quoi", "dont", "ou", "quel", "quelle",
    "quels", "quelles", "combien", "comment", "pourquoi", "quand", "mon", "ma",
    "mes", "ton", "ta", "tes", "son", "sa", "ses", "notre", "nos", "votre",
    "vos", "leur", "leurs", "je", "tu", "il", "elle", "on", "nous", "vous",
    "ils", "elles", "me", "te", "se", "moi", "toi", "lui", "y", "ne", "pas",
    "plus", "moins", "tres", "tout", "tous", "toute", "toutes", "fait", "faire",
    "dit", "dis", "peux", "peut", "faut", "suis", "es", "sommes", "etes", "ai",
    "as", "avons", "avez", "ont", "pytt", "pit", "pitt", "bonjour", "salut", "merci", "stp",
    "svp", "sil", "plait", "monsieur", "sir", "aussi", "bien", "comme", "juste",
    "encore", "donc", "alors", "maintenant", "ici", "oui", "non", "aller", "vais",
    "va", "maison", "navigateur", "edge", "chrome", "firefox", "internet", "page",
    "ecran", "ordinateur", "windows", "jour", "temps", "chose", "choses", "besoin",
    "aide", "bonsoir", "nuit", "matin", "soir", "demain", "hier", "aujourd", "hui",
    "vraiment", "veux", "veut", "voudrais", "aimerais", "pouvoir", "ouvrir", "ouvre",
    "lancer", "lance", "fermer", "ferme", "mettre", "mets", "voir", "regarde",
    # English
    "the", "a", "an", "and", "or", "in", "on", "at", "to", "for", "of", "with",
    "is", "are", "was", "were", "be", "been", "being", "have", "has", "had",
    "do", "does", "did", "what", "which", "who", "whom", "how", "when", "where",
    "why", "my", "your", "our", "their", "this", "that", "these", "those", "it",
    "its", "me", "you", "we", "they", "about", "from", "tell", "give", "show",
}

SMALL_TALK_PATTERNS = [
    re.compile(r"^(bonjour|bonsoir|salut|coucou|hello|hi|hey)\b[\s,!?.]*$"),
    re.compile(r"^(merci|thanks|thank you|parfait|super|bravo|bien joue|ok|okay|d accord)\b[\s,!?.]*$"),
    re.compile(r"\b(comment vas|ca va|tu vas bien|how are you)\b"),
    re.compile(r"\b(qui es tu|tu es qui|presente toi|who are you)\b"),
    re.compile(r"\b(combien.*cout|cout.*tourner|cout.*fonctionner|what do you cost|how much do you cost|cost to run)\b"),
    re.compile(r"\b(raconte.*blague|tell.*joke)\b"),
]

REMEMBER_PREFIXES = [
    r"^(?:hey\s+|eh\s+|dis\s+|ok\s+)?(?:pytt|pit|pitt|pite|pyt)[\s,:;-]+(?:souviens[- ]toi\s+que|rappelle[- ]toi\s+que|note\s+pour\s+moi(?:\s+que)?|n['’]oublie\s+pas\s+que|note\s+que|remember\s+that|note\s+to\s+self(?:\s+that)?|don['’]t\s+let\s+me\s+forget(?:\s+that)?|log\s+this(?:\s*:|\s+that)?)\s+(.+)$",
    r"^(?:souviens[- ]toi\s+que|rappelle[- ]toi\s+que|note\s+pour\s+moi(?:\s+que)?|n['’]oublie\s+pas\s+que|note\s+que|remember\s+that|note\s+to\s+self(?:\s+that)?|don['’]t\s+let\s+me\s+forget(?:\s+that)?|log\s+this(?:\s*:|\s+that)?)\s+(.+)$",
]


def tokenize(text: str) -> list[str]:
    norm = indexer.normalize_text(text)
    words = re.findall(r"[a-z0-9]{2,}", norm)
    return [w for w in words if w not in STOPWORDS]


def is_small_talk(question: str) -> bool:
    norm = indexer.normalize_text(question).strip()
    norm_clean = re.sub(r"^(?:hey|eh|dis|ok)?\s*(?:pytt|pit|pitt|pite|pyt)[\s,!?.:-]*", "", norm).strip()
    if not norm_clean:
        return True
    for pat in SMALL_TALK_PATTERNS:
        if pat.search(norm_clean):
            return True
    return False


def is_placeholder_key(key: str | None) -> bool:
    k = (key or "").strip()
    return (not k) or (k == PLACEHOLDER_KEY) or k.startswith("PUT-YOUR-")


# Strict allowlist of configurable API key slots for the no-code Settings UI
CONFIG_KEY_SCHEMA: dict[str, tuple[tuple[str, ...], list[str], dict[str, str]]] = {
    # service_id: (json_path_tuple, allowed_fields, reset_placeholders)
    "groq": (("brains", "groq"), ["api_key", "model"], {"api_key": "PUT-YOUR-GROQ-KEY-HERE"}),
    "openai": (("brains", "openai"), ["api_key", "model"], {"api_key": "PUT-YOUR-OPENAI-KEY-HERE"}),
    "claude": (("brains", "claude"), ["api_key", "model"], {"api_key": "PUT-YOUR-KEY-HERE"}),
    "fish_audio": (("voice", "fish_audio"), ["api_key", "reference_id", "model"], {"api_key": "PUT-YOUR-FISH-KEY-HERE"}),
    "gmail": (("integrations", "gmail"), ["api_token"], {"api_token": "PUT-YOUR-GMAIL-TOKEN-HERE"}),
    "google_calendar": (("integrations", "google_calendar"), ["api_token", "calendar_id"], {"api_token": "PUT-YOUR-GCAL-TOKEN-HERE", "calendar_id": "primary"}),
    "google_drive": (("integrations", "google_drive"), ["api_token"], {"api_token": "PUT-YOUR-GDRIVE-TOKEN-HERE"}),
    "google_maps": (("integrations", "google_maps"), ["api_key"], {"api_key": "PUT-YOUR-GMAPS-KEY-HERE"}),
    "notion": (("integrations", "notion"), ["api_key"], {"api_key": "PUT-YOUR-NOTION-KEY-HERE"}),
    "slack": (("integrations", "slack"), ["webhook_url", "bot_token", "default_channel"], {"webhook_url": "PUT-YOUR-SLACK-WEBHOOK-HERE", "bot_token": "PUT-YOUR-SLACK-TOKEN-HERE", "default_channel": "general"}),
    "discord": (("integrations", "discord"), ["webhook_url"], {"webhook_url": "PUT-YOUR-DISCORD-WEBHOOK-HERE"}),
    "telegram": (("integrations", "telegram"), ["bot_token", "chat_id"], {"bot_token": "PUT-YOUR-TELEGRAM-BOT-TOKEN-HERE", "chat_id": "PUT-YOUR-TELEGRAM-CHAT-ID-HERE"}),
    "whatsapp": (("integrations", "whatsapp"), ["access_token", "phone_number_id", "default_to"], {"access_token": "PUT-YOUR-WHATSAPP-TOKEN-HERE", "phone_number_id": "PUT-YOUR-WHATSAPP-PHONE-ID-HERE", "default_to": "PUT-YOUR-WHATSAPP-RECIPIENT-HERE"}),
    "instagram": (("integrations", "instagram"), ["access_token", "account_id"], {"access_token": "PUT-YOUR-INSTAGRAM-TOKEN-HERE", "account_id": "PUT-YOUR-IG-ACCOUNT-ID"}),
    "facebook": (("integrations", "facebook"), ["access_token", "page_id"], {"access_token": "PUT-YOUR-FACEBOOK-TOKEN-HERE", "page_id": "PUT-YOUR-FB-PAGE-ID-HERE"}),
    "x_twitter": (("integrations", "x_twitter"), ["bearer_token", "username"], {"bearer_token": "PUT-YOUR-X-BEARER-TOKEN-HERE", "username": "PUT-YOUR-X-USERNAME-HERE"}),
    "linkedin": (("integrations", "linkedin"), ["access_token"], {"access_token": "PUT-YOUR-LINKEDIN-TOKEN-HERE"}),
    "youtube": (("integrations", "youtube"), ["api_key"], {"api_key": "PUT-YOUR-YOUTUBE-KEY-HERE"}),
    "spotify": (("integrations", "spotify"), ["access_token"], {"access_token": "PUT-YOUR-SPOTIFY-TOKEN-HERE"}),
    "apple_music": (("integrations", "apple_music"), ["developer_token"], {"developer_token": "PUT-YOUR-APPLE-MUSIC-TOKEN-HERE"}),
    "twilio": (("integrations", "twilio"), ["account_sid", "auth_token", "from_number", "to_number"], {"account_sid": "PUT-YOUR-TWILIO-SID-HERE", "auth_token": "PUT-YOUR-TWILIO-TOKEN-HERE", "from_number": "PUT-YOUR-TWILIO-FROM-NUMBER", "to_number": "PUT-YOUR-PHONE-NUMBER"}),
    "trello": (("integrations", "trello"), ["api_key", "token"], {"api_key": "PUT-YOUR-TRELLO-KEY-HERE", "token": "PUT-YOUR-TRELLO-TOKEN-HERE"}),
    "asana": (("integrations", "asana"), ["access_token", "workspace_gid"], {"access_token": "PUT-YOUR-ASANA-TOKEN-HERE", "workspace_gid": "PUT-YOUR-ASANA-WORKSPACE-HERE"}),
    "github": (("integrations", "github"), ["token"], {"token": "PUT-YOUR-GITHUB-TOKEN-HERE"}),
    "openweather": (("integrations", "openweather"), ["api_key"], {"api_key": "PUT-YOUR-OPENWEATHER-KEY-HERE"}),
    "home_assistant": (("integrations", "home_assistant"), ["url", "token"], {"url": "PUT-YOUR-HOME-ASSISTANT-URL-HERE", "token": "PUT-YOUR-HOME-ASSISTANT-TOKEN-HERE"}),
    "make": (("integrations", "make"), ["webhook_url"], {"webhook_url": "PUT-YOUR-MAKE-WEBHOOK-URL-HERE"}),
    "higgsfield": (("integrations", "higgsfield"), ["api_key"], {"api_key": "PUT-YOUR-HIGGSFIELD-KEY-HERE"}),
}


def load_config() -> dict[str, Any]:
    if not CONFIG_PATH.exists():
        example_path = pytt_paths.CONFIG_EXAMPLE_PATH
        if example_path.exists():
            CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
            CONFIG_PATH.write_text(example_path.read_text(encoding="utf-8"), encoding="utf-8")
        else:
            raise FileNotFoundError(f"Missing {CONFIG_PATH}")
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    # Support legacy single-"brain" shape as well as Prompt 06 "brains" shelf
    if "brains" not in cfg and "brain" in cfg:
        cfg["brains"] = {"local": cfg["brain"]}
    cfg.setdefault("boot_brain", "local")
    return cfg


PYTT_NATIVE_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "launch_pc_app",
            "description": "Ouvre une application Windows (Microsoft Edge, Chrome, ChatGPT, Claude, WhatsApp, Calculatrice, Bloc-notes…), un dossier (C:, D:, Clients, Documents, Téléchargements…) ou un site Web (Facebook, YouTube, Gmail, Spotify…), y compris dans un navigateur précis si demandé (ex. browser='edge').",
            "parameters": {
                "type": "object",
                "properties": {
                    "target": {"type": "string", "description": "Nom de l'application, du dossier ou du site à ouvrir (ex. 'facebook' ou 'facebook dans microsoft edge')."},
                    "browser": {"type": "string", "description": "Navigateur précis si demandé par l'utilisateur (ex. 'edge', 'chrome', 'firefox', 'brave')."},
                    "incognito": {"type": "boolean", "description": "True si l'utilisateur demande la navigation privée / incognito."},
                },
                "required": ["target"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "close_pc_app",
            "description": "Ferme une application Windows actuellement ouverte (Edge, Chrome, Spotify, Bloc-notes, etc.).",
            "parameters": {
                "type": "object",
                "properties": {"target": {"type": "string", "description": "Nom de l'application à fermer."}},
                "required": ["target"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_pc_files",
            "description": "Recherche des fichiers par nom ou mot-clé sur tout le disque C: et tout le disque D: (PDF, DOCX, PSD, AI, JPG, MP4, etc.).",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "Mot-clé ou partie du nom de fichier à rechercher."}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_pc_file",
            "description": "Trouve et lit le contenu texte de fichiers locaux (.pdf, .docx, .txt, .md, code) sur C: ou D: pour répondre précisément à une question sur leur contenu.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "Nom ou sujet du fichier à trouver et lire."}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_galaxy_notes",
            "description": "Recherche sémantique dans la galaxie 3D de documents indexés (dossiers clients, notes locales, PDF, DOCX, XLSX sur C: et D:).",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "Sujet, nom de client ou concept à chercher dans la galaxie."}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "analyze_screen",
            "description": "Prend une capture de l'écran Windows actuel et décrit ou analyse ce qui est affiché (lecture seule, sans cliquer).",
            "parameters": {
                "type": "object",
                "properties": {"question": {"type": "string", "description": "Ce que l'utilisateur souhaite vérifier ou lire sur son écran."}},
                "required": ["question"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "control_screen_mouse",
            "description": "Pilote la souris et le clavier en boucle visuelle (Observe -> Clique aux coordonnées -> Tape -> Vérifie) pour cliquer sur des boutons, menus ou champs dans n'importe quelle application graphique ouverte à l'écran (avec arrêt d'urgence Échap et blocage sécurité sur mots de passe/paiements/CAPTCHA/suppressions).",
            "parameters": {
                "type": "object",
                "properties": {
                    "goal": {"type": "string", "description": "Description précise de la tâche graphique à accomplir à l'écran."},
                    "max_steps": {"type": "integer", "description": "Nombre maximal d'étapes visuelles (1 à 6, défaut 5)."},
                },
                "required": ["goal"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "control_media",
            "description": "Contrôle le volume Windows, la lecture média ou affiche le Bureau.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["vol_up", "vol_down", "vol_mute", "media_play_pause", "media_next", "media_prev", "show_desktop"],
                    }
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "Effectue une recherche Web en direct (actualités, météo, faits récents, prix, sport) quand Internet est activé.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "Requête de recherche Web précise."}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "remember_user_fact",
            "description": "Enregistre une préférence durable, une habitude ou une information personnelle importante sur l'utilisateur dans sa mémoire personnalisée.",
            "parameters": {
                "type": "object",
                "properties": {"fact": {"type": "string", "description": "Information claire et concise à retenir."}},
                "required": ["fact"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_reminder",
            "description": "Programme un rappel vocal proactif dans un certain nombre de minutes.",
            "parameters": {
                "type": "object",
                "properties": {
                    "minutes": {"type": "number", "description": "Délai en minutes avant le rappel."},
                    "text": {"type": "string", "description": "Message du rappel."},
                },
                "required": ["minutes", "text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "control_gestures_holo",
            "description": "Active ou configure le mode Gestes Holo unifié de Pytt (caméra 21 pts, fond AR, mode Effets repulsor/encre lumineuse, rangement en grille des cartes).",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["enable", "disable", "ar_on", "ar_off", "effects_on", "effects_off", "tidy"]},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "manage_lesson",
            "description": "Gère les leçons « Regarde-moi faire » -> « À ton tour » : démarrer l'enregistrement d'une démonstration, l'arrêter pour sauvegarder la leçon JSON, lister les leçons, ou rejouer une leçon avec un nouvel argument via l'agent souris.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["start", "stop", "replay", "list"]},
                    "title": {"type": "string", "description": "Nom de la leçon à enregistrer ou rejouer."},
                    "new_input": {"type": "string", "description": "Nouvel argument pour le rejeu (ex. nom d'un autre client)."},
                },
                "required": ["action"],
            },
        },
    },
]


def _groq_candidate_models(base_url: str, primary_model: str) -> list[str]:
    models = [primary_model]
    if "api.groq.com" in base_url.lower():
        for fb in ("openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"):
            if fb != primary_model and fb not in models:
                models.append(fb)
    return models


def call_brain(
    brain_cfg: dict[str, Any],
    messages: list[dict[str, Any]],
    max_tokens: int = 700,
    timeout: float = 120.0,
    tools: list[dict[str, Any]] | None = None,
) -> tuple[str, dict[str, Any]]:
    """
    Unified standard-library LLM client supporting OpenAI-compatible endpoints
    (Groq 120B/27B/20B, Ollama, OpenAI — with native tool calling) and Anthropic Messages API.
    """
    base_url = str(brain_cfg.get("base_url", "http://localhost:11434/v1")).rstrip("/")
    model = str(brain_cfg.get("model", ""))
    api_key = str(brain_cfg.get("api_key", "ollama"))
    extra_body = brain_cfg.get("extra_body") or {}
    is_anthropic = "anthropic.com" in base_url.lower()

    def _once(budget: int) -> tuple[str, dict[str, Any]]:
        if is_anthropic:
            system_parts = [str(m.get("content") or "") for m in messages if m.get("role") == "system"]
            chat_msgs = [
                {"role": m["role"], "content": str(m.get("content") or "")}
                for m in messages
                if m.get("role") in ("user", "assistant")
            ]
            body: dict[str, Any] = {
                "model": model,
                "max_tokens": budget,
                "system": "\n\n".join(system_parts),
                "messages": chat_msgs,
            }
            url = base_url if base_url.endswith("/v1/messages") else f"{base_url}/v1/messages"
            headers = {
                "Content-Type": "application/json",
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "User-Agent": "Pytt-Local/1.0",
            }
            req = urllib.request.Request(
                url,
                data=json.dumps(body).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with netwatch.urlopen(req, reason="brain:anthropic", timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            blocks = data.get("content") or []
            text = "".join(
                b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"
            ).strip()
            return text, {
                "usage": data.get("usage", {}),
                "stop_reason": data.get("stop_reason"),
                "used_model": model,
                "tool_calls": [],
            }
        else:
            url = base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
                "User-Agent": "Pytt-Local/1.0",
            }
            candidate_models = _groq_candidate_models(base_url, model)
            last_err: Exception | None = None
            data: dict[str, Any] = {}
            used_model = model
            for cand_model in candidate_models:
                body = {
                    "model": cand_model,
                    "messages": messages,
                    "max_tokens": budget,
                }
                if isinstance(extra_body, dict):
                    body.update(extra_body)
                if tools:
                    body["tools"] = tools
                    body["tool_choice"] = "auto"
                req = urllib.request.Request(
                    url,
                    data=json.dumps(body).encode("utf-8"),
                    headers=headers,
                    method="POST",
                )
                try:
                    with netwatch.urlopen(req, reason=f"brain:openai:{cand_model}", timeout=timeout) as resp:
                        data = json.loads(resp.read().decode("utf-8", errors="replace"))
                    used_model = cand_model
                    last_err = None
                    break
                except urllib.error.HTTPError as he:
                    last_err = he
                    if he.code in (429, 404, 503) and cand_model != candidate_models[-1]:
                        continue
                    raise
            if last_err is not None:
                raise last_err
            choices = data.get("choices") or []
            msg = choices[0].get("message", {}) if choices else {}
            text = str(msg.get("content") or "").strip()
            tool_calls = msg.get("tool_calls") or []
            finish_reason = choices[0].get("finish_reason") if choices else None
            return text, {
                "usage": data.get("usage", {}),
                "finish_reason": finish_reason,
                "used_model": used_model,
                "tool_calls": tool_calls,
            }

    budget = max(600, int(max_tokens))
    text, meta = _once(budget)
    if not text and not meta.get("tool_calls"):
        # Retry once with a bigger budget if silent thinking or truncation returned empty text
        text, meta = _once(budget * 2)
        meta["retried"] = True
    return text, meta


_KNOWN_TOOL_NAMES = {
    "launch_pc_app", "close_pc_app", "search_files_on_pc", "read_pc_file",
    "query_notes_galaxy", "analyze_screen", "control_screen_mouse",
    "capture_and_describe_screen", "control_media",
    "web_search", "get_weather", "save_memory", "add_reminder",
    "pc_autonomous_agent", "replay_learned_lesson",
}

_BLOCK_TAG_OPEN_RE = re.compile(
    r"<\s*(tool_call|function|parameter|think|thought|reasoning|invoke|arg_key|arg_value)(?:\s*=|\s|>)",
    flags=re.IGNORECASE,
)
_BLOCK_TAG_CLOSE_RE = re.compile(
    r"<\s*/\s*(?:tool_call|function|parameter|think|thought|reasoning|invoke|arg_key|arg_value)\s*>",
    flags=re.IGNORECASE,
)
_CONTROL_TAG_PREFIXES = (
    "[LAUNCH:", "[CLOSE:", "[VISION", "[MEDIA:", "[SEARCH_PC:", "[COUNT", "[OFFLINE", "[WEB_SEARCH:",
)


def extract_text_tool_calls(text: str) -> list[dict[str, Any]]:
    """
    Recover malformed text-embedded tool calls emitted inside content by Qwen/Llama/Groq models:
      - <tool_call><function=launch_pc_app><parameter=target>...</parameter></function></tool_call>
      - <tool_call>{"name": "launch_pc_app", "arguments": {"target": "..."}}</tool_call>
      - <function=launch_pc_app><parameter=target>...</parameter></function>
    Only recovers tools registered in _KNOWN_TOOL_NAMES.
    """
    if not text or ("<" not in text and "{" not in text):
        return []
    recovered: list[dict[str, Any]] = []

    # 1. XML style: <function=NAME> <parameter=KEY>VAL</parameter> ... </function>
    for m in re.finditer(
        r"<\s*function\s*=\s*([a-zA-Z0-9_]+)\s*>([\s\S]*?)(?:<\s*/\s*function\s*>|<\s*/\s*tool_call\s*>|$)",
        text,
        flags=re.IGNORECASE,
    ):
        fn_name = m.group(1).strip()
        if fn_name not in _KNOWN_TOOL_NAMES:
            continue
        inner = m.group(2)
        args: dict[str, Any] = {}
        for pm in re.finditer(
            r"<\s*parameter\s*=\s*([a-zA-Z0-9_]+)\s*>([\s\S]*?)<\s*/\s*parameter\s*>",
            inner,
            flags=re.IGNORECASE,
        ):
            args[pm.group(1).strip()] = pm.group(2).strip()
        recovered.append({
            "id": f"text_call_{len(recovered)}",
            "type": "function",
            "function": {"name": fn_name, "arguments": json.dumps(args, ensure_ascii=False)},
        })

    # 2. JSON inside <tool_call>...</tool_call>
    if not recovered:
        for m in re.finditer(r"<\s*tool_call\s*>([\s\S]*?)(?:<\s*/\s*tool_call\s*>|$)", text, flags=re.IGNORECASE):
            raw_inner = m.group(1).strip()
            try:
                obj = json.loads(raw_inner)
            except Exception:
                continue
            if isinstance(obj, dict):
                fn_name = str(obj.get("name") or "").strip()
                if fn_name in _KNOWN_TOOL_NAMES:
                    raw_args = obj.get("arguments")
                    args_str = raw_args if isinstance(raw_args, str) else json.dumps(raw_args or {}, ensure_ascii=False)
                    recovered.append({
                        "id": f"text_call_{len(recovered)}",
                        "type": "function",
                        "function": {"name": fn_name, "arguments": args_str},
                    })
    return recovered


def sanitize_visible_answer(text: str) -> str:
    """
    Strip leaked internal LLM markup (<tool_call>, <function=...>, <parameter=...>, <think>,
    raw tool JSON payloads, and residual control tags) so Pytt NEVER shows or reads raw tool code.
    """
    s = str(text or "")
    # Closed XML tool / reasoning blocks
    for tag in ("tool_call", "function", "parameter", "think", "thought", "reasoning", "invoke", "arg_key", "arg_value"):
        s = re.sub(rf"<\s*{tag}(?:\b[^>]*)?>[\s\S]*?<\s*/\s*{tag}\s*>", " ", s, flags=re.IGNORECASE)
        # Unclosed trailing tag block (truncated at max_tokens)
        s = re.sub(rf"<\s*{tag}(?:\b[^>]*)?>[\s\S]*$", " ", s, flags=re.IGNORECASE)
        # Orphan closing tag
        s = re.sub(rf"<\s*/\s*{tag}\s*>", " ", s, flags=re.IGNORECASE)
    # Bare JSON tool-call object matching a known tool name
    tool_pat = "|".join(sorted(_KNOWN_TOOL_NAMES))
    s = re.sub(
        rf'\{{[^{{}}]*"name"\s*:\s*"(?:{tool_pat})"[^{{}}]*"arguments"\s*:\s*\{{[^{{}}]*\}}[^{{}}]*\}}',
        " ",
        s,
        flags=re.IGNORECASE,
    )
    # Residual bracketed control tags
    s = re.sub(r"\[(?:LAUNCH|CLOSE|MEDIA|SEARCH_PC|WEB_SEARCH):[^\]]*\]", " ", s, flags=re.IGNORECASE)
    s = re.sub(r"\[(?:VISION|COUNT|OFFLINE)\]", " ", s, flags=re.IGNORECASE)
    s = re.sub(r"[ \t]{2,}", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def _summarize_tool_receipts(tool_receipts: list[dict[str, Any]]) -> str:
    """Fallback clean spoken French confirmation when a model only emitted a leaked tool tag."""
    ok_recs = [r for r in (tool_receipts or []) if r.get("ok")]
    if not ok_recs:
        return "C'est effectué, monsieur."
    last = ok_recs[-1]
    tname = str(last.get("tool") or "")
    summary = str(last.get("summary") or "").strip()
    if tname == "launch_pc_app":
        # Clean Windows paths down to readable basename for speech
        m_base = re.search(r"([^\\/:]+\.[a-zA-Z0-9]{2,5})\b", summary)
        if m_base:
            return f"C'est ouvert, monsieur : {m_base.group(1)}."
        return "L'application ou le fichier est ouvert, monsieur."
    if tname == "close_pc_app":
        return "L'application a été fermée, monsieur."
    if tname == "save_memory":
        return "C'est bien enregistré dans votre mémoire, monsieur."
    if tname == "add_reminder":
        return "Votre rappel est programmé, monsieur."
    if tname == "control_media":
        return "Réglage multimédia appliqué, monsieur."
    return "C'est effectué, monsieur."


class _StreamSanitizer:
    """
    Zero-latency streaming filter that suppresses <tool_call>, <function=...>, <parameter=...>,
    <think>, and [LAUNCH:...] tags BEFORE they ever reach SSE tokens or TTS voiceBuf.
    """

    def __init__(self, emit_fn: Any) -> None:
        self._emit = emit_fn
        self._buf = ""
        self._suppress_until: str | None = None  # closing tag name or "]"

    def feed(self, tok: str) -> None:
        if not tok or self._emit is None:
            return
        self._buf += tok
        self._drain(final=False)

    def flush(self) -> None:
        if self._emit is None:
            return
        self._drain(final=True)

    def _drain(self, final: bool) -> None:
        while self._buf:
            if self._suppress_until is not None:
                if self._suppress_until == "]":
                    idx = self._buf.find("]")
                    if idx == -1:
                        if final:
                            self._buf = ""
                        return
                    self._buf = self._buf[idx + 1:]
                    self._suppress_until = None
                    continue
                close_m = re.search(
                    rf"<\s*/\s*{re.escape(self._suppress_until)}\s*>",
                    self._buf,
                    flags=re.IGNORECASE,
                )
                if not close_m:
                    # Keep only a tiny tail in case the matching closing tag spans chunks
                    if final:
                        self._buf = ""
                    elif len(self._buf) > 32:
                        self._buf = self._buf[-32:]
                    return
                self._buf = self._buf[close_m.end():]
                self._suppress_until = None
                continue

            # Look for earliest potential tag start '<' or '['
            lt = self._buf.find("<")
            lb = self._buf.find("[")
            candidates = [i for i in (lt, lb) if i >= 0]
            if not candidates:
                self._emit(self._buf)
                self._buf = ""
                return
            pos = min(candidates)
            if pos > 0:
                self._emit(self._buf[:pos])
                self._buf = self._buf[pos:]

            # Now self._buf starts with '<' or '['
            if self._buf[0] == "<":
                m_open = _BLOCK_TAG_OPEN_RE.match(self._buf)
                if m_open:
                    self._suppress_until = m_open.group(1).lower()
                    self._buf = self._buf[m_open.end():]
                    continue
                # Could still be a partial prefix of "<tool_call" / "<function" / "<think" etc.
                low = self._buf.lower()
                prefixes = ("<tool_call", "<function", "<parameter", "<think", "<thought", "<reasoning", "<invoke", "<arg_key", "<arg_value", "</tool_call", "</function", "</parameter", "</think")
                if not final and len(low) < 16 and any(p.startswith(low) for p in prefixes):
                    return
                # Orphan closing tag
                m_cl = _BLOCK_TAG_CLOSE_RE.match(self._buf)
                if m_cl:
                    self._buf = self._buf[m_cl.end():]
                    continue
                # Harmless '<' (e.g. "< 1 s"): emit it and keep going
                self._emit(self._buf[0])
                self._buf = self._buf[1:]
            else:
                up = self._buf.upper()
                if any(up.startswith(p) for p in _CONTROL_TAG_PREFIXES):
                    self._suppress_until = "]"
                    continue
                if not final and len(up) < 14 and any(p.startswith(up) for p in _CONTROL_TAG_PREFIXES):
                    return
                self._emit(self._buf[0])
                self._buf = self._buf[1:]


def stream_openai_chat(
    brain_cfg: dict[str, Any],
    messages: list[dict[str, Any]],
    on_token: Any = None,
    max_tokens: int = 800,
    timeout: float = 90.0,
    tools: list[dict[str, Any]] | None = None,
) -> tuple[str, dict[str, Any]]:
    """
    Real-time SSE streaming client for OpenAI-compatible endpoints (Groq 120B/27B/20B, OpenAI, Ollama).
    Emits clean delta.content tokens via _StreamSanitizer (suppressing leaked <tool_call>/<think> markup)
    while also assembling native delta.tool_calls cleanly.
    """
    base_url = str(brain_cfg.get("base_url", "http://localhost:11434/v1")).rstrip("/")
    model = str(brain_cfg.get("model", ""))
    api_key = str(brain_cfg.get("api_key", "ollama"))
    extra_body = brain_cfg.get("extra_body") or {}
    if "anthropic.com" in base_url.lower():
        txt, meta = call_brain(brain_cfg, messages, max_tokens=max_tokens, timeout=timeout, tools=None)
        clean_txt = sanitize_visible_answer(txt)
        if clean_txt and on_token:
            on_token(clean_txt)
        return txt, meta

    url = base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
        "User-Agent": "Pytt-Local/1.0",
    }
    candidate_models = _groq_candidate_models(base_url, model)
    last_err: Exception | None = None

    for cand_model in candidate_models:
        body: dict[str, Any] = {
            "model": cand_model,
            "messages": messages,
            "max_tokens": max(600, int(max_tokens)),
            "stream": True,
        }
        if isinstance(extra_body, dict):
            body.update(extra_body)
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"

        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            content_parts: list[str] = []
            tc_acc: dict[int, dict[str, Any]] = {}
            finish_reason = None
            stream_filter = _StreamSanitizer(on_token) if on_token else None
            with netwatch.urlopen(req, reason=f"brain:stream:{cand_model}", timeout=timeout) as resp:
                for raw_ln in resp:
                    ln = raw_ln.decode("utf-8", errors="replace").strip()
                    if not ln or not ln.startswith("data:"):
                        continue
                    payload = ln[5:].strip()
                    if payload == "[DONE]":
                        break
                    try:
                        obj = json.loads(payload)
                    except json.JSONDecodeError:
                        continue
                    choice = (obj.get("choices") or [{}])[0]
                    if choice.get("finish_reason"):
                        finish_reason = choice.get("finish_reason")
                    delta = choice.get("delta") or {}
                    tok = delta.get("content")
                    if tok:
                        content_parts.append(tok)
                        if stream_filter is not None:
                            stream_filter.feed(tok)
                    for tc in (delta.get("tool_calls") or []):
                        idx = int(tc.get("index", 0))
                        slot = tc_acc.setdefault(
                            idx,
                            {"id": "", "type": "function", "function": {"name": "", "arguments": ""}},
                        )
                        if tc.get("id"):
                            slot["id"] = tc["id"]
                        fn = tc.get("function") or {}
                        if fn.get("name"):
                            slot["function"]["name"] += fn["name"]
                        if fn.get("arguments"):
                            slot["function"]["arguments"] += fn["arguments"]

            if stream_filter is not None:
                stream_filter.flush()
            tool_calls = [tc_acc[i] for i in sorted(tc_acc.keys())]
            return "".join(content_parts).strip(), {
                "finish_reason": finish_reason,
                "used_model": cand_model,
                "tool_calls": tool_calls,
                "usage": {},
            }
        except urllib.error.HTTPError as he:
            last_err = he
            if he.code in (429, 404, 503) and cand_model != candidate_models[-1]:
                continue
            raise
    if last_err is not None:
        raise last_err
    return "", {"used_model": model, "tool_calls": [], "usage": {}}


class JarvisState:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.config = load_config()
        self._config_mtime = CONFIG_PATH.stat().st_mtime if CONFIG_PATH.exists() else 0.0
        self.notes_dir = indexer.get_notes_dir(CONFIG_PATH)
        self.notes_dir.mkdir(parents=True, exist_ok=True)
        self.notes_dirs = indexer.get_notes_dirs(CONFIG_PATH)

        # Runtime active brain (resets to config["boot_brain"] on every server restart)
        boot_key = str(self.config.get("boot_brain", "local"))
        if boot_key not in self.config["brains"]:
            boot_key = next(iter(self.config["brains"].keys()))
        self.active_brain_key = boot_key

        # Runtime voice preference ("local" | "browser" | "fish"); honors boot_voice when configured
        self.voice_mode = str((self.config.get("voice") or {}).get("boot_voice", "local"))
        # Runtime web tools (weather, search, online geocoding): auto-ON when booting on cloud brain (Groq), OFF on local
        self.online_tools = (boot_key != "local")

        # Short server-side conversation history (user/assistant pairs only; system prefix always separate & first)
        self.history: list[dict[str, str]] = []
        self.max_history_pairs = 4

        # Load & index notes + hybrid semantic TF-IDF retriever + phonetic vault matcher + auto-sync watcher
        self.graph: dict[str, Any] = {"nodes": [], "links": []}
        self.metas: list[dict[str, Any]] = []
        self.retriever = semantic_rag.SemanticRetriever()
        self.phonetic = reliability.PhoneticVaultMatcher()
        self.graph_version: int = 0
        self._dir_signature: tuple[tuple[str, int, int], ...] = ()
        self._stop_event = threading.Event()
        self._summary_lock = threading.Lock()
        self.reload_index()
        self._watcher_thread = threading.Thread(
            target=self._watch_notes_loop,
            name="pytt-notes-autosync",
            daemon=True,
        )
        self._watcher_thread.start()

        # Soft-initialized bays
        self.voice_bay: Any = None
        if voice_mod is not None:
            try:
                self.voice_bay = voice_mod.VoiceBay(self.config.get("voice"))
            except Exception as exc:
                print(f"[voice] soft-init warning: {exc}", flush=True)

        self.hearing_bay: Any = None
        if hear_mod is not None:
            try:
                print("[hear] loading and warming local Whisper models...", flush=True)
                self.hearing_bay = hear_mod.HearingBay(self.config.get("hearing"))
                st = self.hearing_bay.status()
                print(
                    f"[hear] ready={st['available']} backend={st['backend']} "
                    f"model={st['model']} wake={st['wake_model']} warmup={st['warmup_seconds']}",
                    flush=True,
                )
            except Exception as exc:
                print(f"[hear] soft-init warning: {exc}", flush=True)

    def maybe_reload_config(self) -> bool:
        """Hot-reload config.json automatically whenever the user edits & saves it."""
        if not CONFIG_PATH.exists():
            return False
        try:
            mtime = CONFIG_PATH.stat().st_mtime
        except OSError:
            return False
        if mtime <= self._config_mtime:
            return False
        try:
            new_cfg = load_config()
        except Exception:
            return False
        with self.lock:
            self.config = new_cfg
            self._config_mtime = mtime
            if self.voice_bay is not None and hasattr(self.voice_bay, "reload_config"):
                self.voice_bay.reload_config(new_cfg.get("voice"))
            # If user explicitly set boot_voice to "fish" and supplied a key, activate it cleanly
            boot_v = str((new_cfg.get("voice") or {}).get("boot_voice", "local"))
            if boot_v == "fish" and self.voice_bay and self.voice_bay.fish_configured():
                self.voice_mode = "fish"
            # Also hot-switch to Groq if user configured boot_brain: "groq" and key is valid
            boot_b = str(new_cfg.get("boot_brain", "local"))
            if boot_b in new_cfg.get("brains", {}) and boot_b != "local":
                b_cfg = new_cfg["brains"][boot_b]
                if not is_placeholder_key(b_cfg.get("api_key")):
                    self.active_brain_key = boot_b
        return True

    def save_service_keys(self, service: str, fields: dict[str, Any], clear: bool = False) -> dict[str, Any]:
        """Write-only local key updater for the no-code Settings UI (never echoes raw secrets)."""
        svc = (service or "").strip().lower()
        if svc not in CONFIG_KEY_SCHEMA:
            return {"ok": False, "error": "unknown_service", "reply": f"Service inconnu « {service} », monsieur."}

        path_keys, allowed_fields, placeholders = CONFIG_KEY_SCHEMA[svc]
        with self.lock:
            cfg = load_config()
            node: Any = cfg
            for k in path_keys:
                node = node.setdefault(k, {})

            updated_count = 0
            if clear:
                for fk, ph in placeholders.items():
                    node[fk] = ph
                    updated_count += 1
            else:
                if not isinstance(fields, dict):
                    return {"ok": False, "error": "invalid_fields", "reply": "Champs invalides, monsieur."}
                for fk in allowed_fields:
                    val = fields.get(fk)
                    if val is not None and str(val).strip() != "":
                        node[fk] = str(val).strip()
                        updated_count += 1

            if updated_count == 0:
                return {"ok": False, "error": "empty_values", "reply": "Renseignez au moins une valeur avant d'enregistrer, monsieur."}

            tmp = CONFIG_PATH.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            os.replace(tmp, CONFIG_PATH)

            # Force immediate in-memory hot-reload
            self.config = cfg
            self._config_mtime = CONFIG_PATH.stat().st_mtime
            if self.voice_bay is not None and hasattr(self.voice_bay, "reload_config"):
                self.voice_bay.reload_config(cfg.get("voice"))

            integ_state = integrations.integrations_status(self.config)

        action_txt = "effacées" if clear else "enregistrées et activées immédiatement"
        return {
            "ok": True,
            "service": svc,
            "cleared": clear,
            "integrations": integ_state,
            "reply": f"Clés pour « {svc} » {action_txt} en local dans config.json, monsieur.",
        }
        """Capture the real desktop screen and analyze it using Groq Vision, OpenAI, or Claude when configured."""
        self.maybe_reload_config()
        shot = hands.capture_screen_jpeg_b64(max_width=1280)
        if not shot.get("ok"):
            return {"ok": False, "reply": f"Impossible de capturer l'écran, monsieur ({shot.get('error')})."}

        b64 = shot["jpeg_b64"]
        prompt = (
            f"Tu es Pytt, majordome britannique concis en français. "
            f"Réponds en 2 phrases maximum à la demande de l'utilisateur à propos de cette capture d'écran : {question}"
        )
        brains = self.config.get("brains") or {}

        # 1. Groq Vision (free tier, ultra-fast)
        groq_cfg = brains.get("groq") or {}
        if not is_placeholder_key(groq_cfg.get("api_key")):
            v_model = str(groq_cfg.get("vision_model") or "qwen/qwen3.8-27b")
            base_url = str(groq_cfg.get("base_url") or "https://api.groq.com/openai/v1").rstrip("/")
            body = {
                "model": v_model,
                "max_tokens": 350,
                "temperature": 0.3,
                "messages": [{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                    ],
                }],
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
                with netwatch.urlopen(req, reason="vision:groq", timeout=25.0) as resp:
                    data = json.loads(resp.read().decode("utf-8", errors="replace"))
                txt = str(((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
                if txt:
                    return {"ok": True, "provider": f"groq:{v_model}", "reply": txt}
            except Exception as exc:
                return {"ok": False, "provider": f"groq:{v_model}", "error": str(exc), "reply": f"La vision Groq a renvoyé une erreur, monsieur ({exc})."}

        # 2. OpenAI Vision fallback
        oai_cfg = brains.get("openai") or {}
        if not is_placeholder_key(oai_cfg.get("api_key")):
            v_model = str(oai_cfg.get("model") or "gpt-4o-mini")
            base_url = str(oai_cfg.get("base_url") or "https://api.openai.com/v1").rstrip("/")
            body = {
                "model": v_model,
                "max_tokens": 350,
                "messages": [{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                    ],
                }],
            }
            req = urllib.request.Request(
                f"{base_url}/chat/completions",
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {oai_cfg['api_key']}"},
                method="POST",
            )
            try:
                with netwatch.urlopen(req, reason="vision:openai", timeout=25.0) as resp:
                    data = json.loads(resp.read().decode("utf-8", errors="replace"))
                txt = str(((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
                if txt:
                    return {"ok": True, "provider": f"openai:{v_model}", "reply": txt}
            except Exception as exc:
                return {"ok": False, "provider": f"openai:{v_model}", "error": str(exc), "reply": f"Erreur vision OpenAI, monsieur ({exc})."}

        # 3. Claude Vision fallback
        cl_cfg = brains.get("claude") or {}
        if not is_placeholder_key(cl_cfg.get("api_key")):
            v_model = str(cl_cfg.get("model") or "claude-opus-5-5")
            base_url = str(cl_cfg.get("base_url") or "https://api.anthropic.com").rstrip("/")
            body = {
                "model": v_model,
                "max_tokens": 350,
                "messages": [{
                    "role": "user",
                    "content": [
                        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b64}},
                        {"type": "text", "text": prompt},
                    ],
                }],
            }
            req = urllib.request.Request(
                f"{base_url}/v1/messages",
                data=json.dumps(body).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "x-api-key": str(cl_cfg["api_key"]),
                    "anthropic-version": "2023-06-01",
                },
                method="POST",
            )
            try:
                with netwatch.urlopen(req, reason="vision:claude", timeout=25.0) as resp:
                    data = json.loads(resp.read().decode("utf-8", errors="replace"))
                txt = "".join(b.get("text", "") for b in (data.get("content") or []) if isinstance(b, dict) and b.get("type") == "text").strip()
                if txt:
                    return {"ok": True, "provider": f"claude:{v_model}", "reply": txt}
            except Exception as exc:
                return {"ok": False, "provider": f"claude:{v_model}", "error": str(exc), "reply": f"Erreur vision Claude, monsieur ({exc})."}

        # 4. Offline honest receipt: save screenshot and explain Vision needs Groq/OpenAI/Claude
        saved = hands.take_screenshot()
        return {
            "ok": False,
            "configured": False,
            "screenshot": saved.get("path"),
            "reply": (
                f"J'ai enregistré la capture d'écran dans « {saved.get('path', 'workspace/screenshots')} », monsieur, "
                f"mais l'analyse visuelle attend une clé Groq (gratuite), OpenAI ou Claude dans config.json."
            ),
        }

    def split_multistep_commands(self, raw: str) -> list[str]:
        """
        Detect and split multi-step desktop instructions such as:
          "Ouvre ChatGPT puis demande-lui une recette de crêpes"
          "Ouvre le bloc-notes, attends 2 secondes, puis tape Bonjour et appuie sur entrée"
        Never splits ordinary knowledge questions or note captures.
        """
        clean = re.sub(r"^(?:hey\s+|eh\s+|dis\s+|ok\s+)?(?:pytt|pit|pitt|pite|pyt)[\s,!?.:-]+", "", (raw or "").strip(), flags=re.IGNORECASE).strip()
        if not clean:
            return []
        norm = indexer.normalize_text(clean)
        # Never split note captures, macro definitions, or arbitrary PowerShell commands
        if re.match(r"^(?:souviens|rappelle|note pour moi|note que|n oublie pas|remember|prepare(?:r)? une amelioration|propose(?:r)? une amelioration|execute|commande pc)", norm):
            return [clean]

        action_starter = (
            r"(?:(?:peux[- ]tu|tu peux)\s+)?"
            r"(?:ouvre(?:[- ]moi)?|ouvrir|lance(?:[- ]moi)?|lancer|demarre(?:r)?|ferme(?:r)?|quitte(?:r)?|"
            r"tape(?:r)?|ecris|écris|saisis|demande[- ]lui|pose[- ]lui|appuie|touche|"
            r"attends|attendre|patiente(?:r)?|wait|"
            r"monte(?:r)?|augmente(?:r)?|baisse(?:r)?|diminue(?:r)?|coupe(?:r)?|remets?|"
            r"descends?|remonte(?:r)?|copie(?:r)?|colle(?:r)?|annule(?:r)?|sauvegarde(?:r)?|enregistre(?:r)?|"
            r"affiche(?:r)?|montre(?:r)?|cache(?:r)?|masque(?:r)?|filtre(?:r)?|reinitialise(?:r)?|réinitialise(?:r)?|"
            r"prends?|fais?|capture|verrouille(?:r)?|vue globale|mode |theme |thème |"
            r"nouvel onglet|change de fenetre|trouve(?:r)?|cherche(?:r)?|cree(?:r)?|crée(?:r)?|"
            r"decris|décris|regarde|analyse|lis(?:\s+ce|\s+mon|\s+l['’]ecran)|"
            r"active(?:r)?|desactive(?:r)?|valide(?:r)?|coche(?:r)?|passe (?:sur|en)|open|launch|close|type|press|scroll)\b"
        )
        # Split on ", puis ", " puis ", " ensuite ", "; ", ", et ", " et " ONLY when followed by a recognized action starter
        split_pat = re.compile(
            r"(?:\s*;\s*|\s*,?\s+(?:puis|ensuite|et ensuite|et apres|et après)\s+|\s*,?\s+et\s+|\s*,\s+)(?=" + action_starter + r")",
            flags=re.IGNORECASE,
        )
        parts = [p.strip(" ,;") for p in split_pat.split(clean) if p.strip(" ,;")]
        return parts if len(parts) >= 2 else [clean]

    def stop(self) -> None:
        self._stop_event.set()
        if self.voice_bay:
            self.voice_bay.stop()

    def _notes_dir_display(self) -> str:
        if len(self.notes_dirs) > 1:
            return " + ".join(str(p) for p in self.notes_dirs) + " (PC complet)"
        return str(self.notes_dir)

    def _watch_roots(self) -> list[Path]:
        """Return fast high-value roots to poll for real-time auto-sync without burning CPU on OS/game dirs."""
        if len(self.notes_dirs) <= 1 and not str(self.notes_dirs[0]).rstrip("\\").endswith(":"):
            return [self.notes_dir]
        home = Path.home()
        candidates = [
            home / "Desktop",
            home / "Documents",
            home / "Downloads",
            home / "OneDrive",
            self.notes_dir,
        ]
        d_root = Path("D:\\")
        if d_root.exists():
            skip_top = {"$recycle.bin", "system volume information", "program files", "program files (x86)", "windows", "programmes", "applications", "steamlibrary"}
            try:
                for sub in d_root.iterdir():
                    if sub.is_dir() and not sub.name.startswith((".", "$")) and sub.name.lower() not in skip_top:
                        candidates.append(sub)
            except Exception:
                pass
        return [p for p in candidates if p.exists()]

    def _scan_notes_signature(self) -> tuple[tuple[str, int, int], ...]:
        """Lightweight mtime/size snapshot of supported docs for real-time auto-sync."""
        items: list[tuple[str, int, int]] = []
        skip_dirs = getattr(indexer, "SKIP_DIRS", {".git", "node_modules", "__pycache__", ".cache"})
        exts = getattr(indexer, "SUPPORTED_NOTE_EXTS", {".md", ".markdown", ".txt", ".docx", ".pdf"})
        for root in self._watch_roots():
            try:
                for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
                    dirnames[:] = sorted(
                        d for d in dirnames
                        if not d.startswith(".") and not d.startswith("$")
                        and d.lower() not in skip_dirs
                        and not os.path.islink(os.path.join(dirpath, d))
                    )
                    for fn in sorted(filenames):
                        if fn.startswith(".") or fn.startswith("~$"):
                            continue
                        p = Path(dirpath) / fn
                        if p.suffix.lower() not in exts:
                            continue
                        try:
                            st = p.stat()
                            items.append((str(p), int(st.st_size), int(st.st_mtime)))
                        except OSError:
                            continue
                        if len(items) >= 500:
                            return tuple(items)
            except OSError:
                continue
        return tuple(items)

    def _watch_notes_loop(self) -> None:
        """Poll watched folders and auto-reindex live when files are added, edited, or deleted."""
        while not self._stop_event.wait(timeout=8.0):
            try:
                sig1 = self._scan_notes_signature()
                with self.lock:
                    cur_sig = self._dir_signature
                if sig1 == cur_sig:
                    continue
                # Debounce 1.2s so large PDF/DOCX copies finish writing before indexing
                if self._stop_event.wait(timeout=1.2):
                    break
                sig2 = self._scan_notes_signature()
                if sig2 != sig1:
                    continue
                with self.lock:
                    if sig2 == self._dir_signature:
                        continue
                self.reload_index()
                with self.lock:
                    n_nodes = len(self.graph["nodes"])
                    n_links = len(self.graph["links"])
                    ver = self.graph_version
                print(f"[auto-sync] {self._notes_dir_display()} updated -> {n_nodes} nodes, {n_links} links (v{ver})", flush=True)
            except Exception:
                pass

    def _refresh_phonetic_index(self) -> None:
        try:
            clients_root = Path("D:/Clients")
            client_names = [
                p.name for p in sorted(clients_root.iterdir(), key=lambda x: x.name.lower())
                if p.is_dir() and not p.name.startswith(".")
            ] if clients_root.exists() else []
            self.phonetic.rebuild_from_metas(self.metas, extra_names=client_names)
        except Exception:
            pass

    def resolve_galaxy_node_path(self, node_id: int | None = None, rel_path: str = "") -> tuple[Path | None, dict[str, Any] | None]:
        """Resolve an indexed Galaxy node (document or constellation hub) to its real local disk Path."""
        with self.lock:
            metas_snap = list(self.metas)
        meta: dict[str, Any] | None = None
        if node_id is not None:
            for m in metas_snap:
                if int(m.get("id", -1)) == int(node_id):
                    meta = m
                    break
        if meta is None and rel_path:
            rp = rel_path.replace("\\", "/").strip()
            for m in metas_snap:
                if str(m.get("path", "")).replace("\\", "/").strip() == rp:
                    meta = m
                    break
        if meta is None:
            return None, None

        # 1. Real document node with explicit abs_path
        abs_p = str(meta.get("abs_path") or "").strip()
        if abs_p:
            p = Path(abs_p)
            if p.exists():
                return p, meta

        # 2. Constellation hub node -> resolve common parent directory of its child documents
        if meta.get("node_type") == "hub":
            grp = meta.get("group")
            child_parents = []
            for m in metas_snap:
                if m.get("node_type") == "note" and m.get("group") == grp and m.get("abs_path"):
                    cp = Path(str(m["abs_path"])).parent
                    if cp.exists():
                        child_parents.append(str(cp))
            if child_parents:
                try:
                    common = Path(os.path.commonpath(child_parents))
                    if common.exists():
                        return common, meta
                except Exception:
                    return Path(child_parents[0]), meta

        # 3. Fallback relative to configured notes_dirs
        rp = str(meta.get("path") or "").strip()
        if rp:
            for root in self.notes_dirs:
                cand = (root / rp).resolve()
                if cand.exists():
                    return cand, meta
        return None, meta

    def open_galaxy_node_external(self, node_id: int | None = None, rel_path: str = "", reveal: bool = False) -> dict[str, Any]:
        """Open an indexed Galaxy document in its native Windows application, or reveal it in Explorer."""
        target, meta = self.resolve_galaxy_node_path(node_id=node_id, rel_path=rel_path)
        if target is None or not target.exists():
            return {
                "ok": False,
                "error": "Fichier introuvable sur le disque.",
                "reply": "Je ne retrouve pas ce fichier sur le disque, monsieur.",
            }
        # Safety guard: never auto-execute script/binary files — reveal them in Explorer instead
        unsafe_exts = {".exe", ".bat", ".cmd", ".ps1", ".vbs", ".msi", ".scr", ".com", ".hta", ".js"}
        must_reveal = bool(reveal) or (target.is_file() and target.suffix.lower() in unsafe_exts)
        label = str((meta or {}).get("label") or target.name)
        try:
            if sys.platform == "win32":
                if must_reveal and target.is_file():
                    subprocess.Popen(["explorer.exe", f"/select,{target}"])
                    return {
                        "ok": True,
                        "mode": "reveal",
                        "path": str(target),
                        "label": label,
                        "reply": f"Dossier ouvert sur « {target.name} » dans l'Explorateur, monsieur.",
                    }
                os.startfile(str(target))
                kind_txt = "Dossier" if target.is_dir() else "Fichier"
                return {
                    "ok": True,
                    "mode": "open",
                    "path": str(target),
                    "label": label,
                    "reply": f"{kind_txt} ouvert en externe : « {target.name} », monsieur.",
                }
            return {"ok": False, "error": "Unsupported platform", "reply": "Ouverture externe supportée sous Windows."}
        except Exception as exc:
            return {
                "ok": False,
                "error": str(exc),
                "reply": f"Impossible d'ouvrir « {target.name} » en externe ({exc}).",
            }

    def reload_index(self) -> None:
        with self.lock:
            self.graph, self.metas = indexer.scan_notes(self.notes_dirs)
            self.retriever.rebuild(self.metas)
            self._refresh_phonetic_index()
            indexer.write_graph_data(self.graph, GRAPH_DATA_PATH)
            self._dir_signature = self._scan_notes_signature()
            self.graph_version += 1

    def set_notes_all_drives(self) -> dict[str, Any]:
        """Connect Pytt's 3D Knowledge Galaxy to BOTH C:\\ and D:\\ (full PC mode)."""
        drives = [p for p in (Path("C:\\"), Path("D:\\")) if p.exists()]
        if not drives:
            return {"ok": False, "reply": "Aucun disque C: ou D: détecté, monsieur."}
        with self.lock:
            cfg = load_config()
            cfg["notes_dir"] = str(ROOT_DIR / "notes")
            cfg["notes_dirs"] = [str(p) for p in drives]
            tmp = CONFIG_PATH.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            os.replace(tmp, CONFIG_PATH)
            self.config = cfg
            self._config_mtime = CONFIG_PATH.stat().st_mtime
            self.notes_dir = (ROOT_DIR / "notes").resolve()
            self.notes_dir.mkdir(parents=True, exist_ok=True)
            self.notes_dirs = drives
            self.graph, self.metas = indexer.scan_notes(self.notes_dirs)
            self.retriever.rebuild(self.metas)
            self._refresh_phonetic_index()
            indexer.write_graph_data(self.graph, GRAPH_DATA_PATH)
            self._dir_signature = self._scan_notes_signature()
            self.graph_version += 1
            n_nodes = len(self.graph["nodes"])
            n_links = len(self.graph["links"])
            n_docs = sum(1 for n in self.graph["nodes"] if n.get("node_type", "note") == "note")
            graph_snap = {"nodes": list(self.graph["nodes"]), "links": list(self.graph["links"])}
        return {
            "ok": True,
            "notes_dir": self._notes_dir_display(),
            "note_count": n_nodes,
            "link_count": n_links,
            "graph": graph_snap,
            "reply": f"Disques C: et D: branchés, monsieur : {n_docs} documents et {n_links} liens indexés autour du noyau central.",
        }

    def set_notes_dir(self, new_dir_str: str) -> dict[str, Any]:
        """Connect Pytt's 3D Knowledge Galaxy to any existing local folder on the PC and re-index live."""
        raw = (new_dir_str or "").strip().strip('"').strip("'")
        if not raw:
            return {"ok": False, "reply": "Chemin de dossier vide, monsieur."}
        target = Path(os.path.expandvars(raw)).expanduser()
        if not target.is_absolute():
            target = (ROOT_DIR / target).resolve()
        else:
            target = target.resolve()
        if not target.exists() or not target.is_dir():
            return {"ok": False, "reply": f"Le dossier « {target} » est introuvable, monsieur."}

        with self.lock:
            cfg = load_config()
            cfg["notes_dir"] = str(target)
            cfg.pop("notes_dirs", None)
            tmp = CONFIG_PATH.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            os.replace(tmp, CONFIG_PATH)
            self.config = cfg
            self._config_mtime = CONFIG_PATH.stat().st_mtime
            self.notes_dir = target
            self.notes_dirs = [target]
            self.graph, self.metas = indexer.scan_notes(self.notes_dirs)
            self.retriever.rebuild(self.metas)
            self._refresh_phonetic_index()
            indexer.write_graph_data(self.graph, GRAPH_DATA_PATH)
            self._dir_signature = self._scan_notes_signature()
            self.graph_version += 1
            n_nodes = len(self.graph["nodes"])
            n_links = len(self.graph["links"])
            graph_snap = {"nodes": list(self.graph["nodes"]), "links": list(self.graph["links"])}

        return {
            "ok": True,
            "notes_dir": str(target),
            "note_count": n_nodes,
            "link_count": n_links,
            "graph": graph_snap,
            "reply": f"Dossier « {target.name} » branché, monsieur : {n_nodes} note(s) et {n_links} lien(s) indexés dans votre galaxie 3D.",
        }

    def pick_notes_folder_dialog(self) -> dict[str, Any]:
        """Open a native Windows Explorer folder picker dialog and index the chosen folder live."""
        script = (
            "import tkinter as tk; from tkinter import filedialog; "
            "r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True); "
            "p = filedialog.askdirectory(title='Choisir votre dossier de notes pour Pytt'); "
            "r.destroy(); print(p or '')"
        )
        try:
            res = subprocess.run(
                [sys.executable, "-c", script],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
            )
            chosen = (res.stdout or "").strip()
            if not chosen:
                return {"ok": False, "cancelled": True, "reply": "Sélection de dossier annulée, monsieur."}
            return self.set_notes_dir(chosen)
        except Exception as exc:
            return {"ok": False, "error": str(exc), "reply": f"Impossible d'ouvrir le sélecteur de dossier : {exc}"}

    def active_brain(self) -> tuple[str, dict[str, Any]]:
        with self.lock:
            key = self.active_brain_key
            return key, dict(self.config["brains"][key])

    def is_ollama_model_loaded(self, brain_cfg: dict[str, Any]) -> bool | None:
        """Check Ollama /api/ps to see whether model is already resident in memory."""
        base_url = str(brain_cfg.get("base_url", ""))
        if "anthropic.com" in base_url.lower():
            return True
        parsed = urllib.parse.urlparse(base_url)
        if not parsed.hostname:
            return None
        origin = f"{parsed.scheme}://{parsed.netloc}"
        req = urllib.request.Request(f"{origin}/api/ps", method="GET")
        try:
            with netwatch.urlopen(req, reason="ollama:ps", timeout=1.5) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            target = str(brain_cfg.get("model", "")).strip().lower()
            for item in data.get("models", []):
                name = str(item.get("name", item.get("model", ""))).strip().lower()
                if name == target or name.split(":", 1)[0] == target.split(":", 1)[0] and ":" not in target:
                    return True
            return False
        except Exception:
            return None

    def ollama_has_model(self, brain_cfg: dict[str, Any]) -> bool | None:
        """Check whether an Ollama model tag is pulled locally."""
        base_url = str(brain_cfg.get("base_url", ""))
        if "anthropic.com" in base_url.lower():
            return True
        parsed = urllib.parse.urlparse(base_url)
        if not parsed.hostname:
            return None
        origin = f"{parsed.scheme}://{parsed.netloc}"
        req = urllib.request.Request(f"{origin}/v1/models", method="GET")
        try:
            with netwatch.urlopen(req, reason="ollama:models", timeout=2.0) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            target = str(brain_cfg.get("model", "")).strip().lower()
            for item in data.get("data", []):
                mid = str(item.get("id", "")).strip().lower()
                if mid == target:
                    return True
            return False
        except Exception:
            return None

    def score_notes(self, question: str, top_k: int = 6, force_recall: bool = False) -> tuple[bool, list[tuple[float, dict[str, Any]]]]:
        """
        Hybrid Semantic TF-IDF + Synonym + Title/Group retriever.
        Decides whether the question is about the user's indexed C:/D: documents BEFORE moving the camera.
        """
        if not force_recall and is_small_talk(question):
            return False, []
        with self.lock:
            return self.retriever.search(question, top_k=top_k, force_recall=force_recall)

    # =========================================================================
    # ONE DOOR FOR NEW NOTES (server side — Prompt 05)
    # Every feature that creates a note goes through this single function:
    # 1. Write the real .md file into notes/captures/
    # 2. Compute links identically to build.py
    # 3. Append node & links to viewer/graph-data.js
    # 4. Add to live in-memory search index immediately
    # 5. Return its index, node, links, anchor_id, and confirmation receipt
    # =========================================================================
    def add_note_to_brain(self, raw_text: str) -> dict[str, Any]:
        text = " ".join((raw_text or "").strip().split())
        if not text:
            raise ValueError("Le contenu de la note est vide.")

        today = datetime.date.today().isoformat()
        # Derive a sensible title from the first few words
        clean_title_src = re.sub(r"[^\w\sÀ-ÿ'-]", " ", text)
        title_words = clean_title_src.split()[:6]
        title = " ".join(title_words).strip(" -_'")
        if not title:
            title = f"Capture {today}"
        title = title[0].upper() + title[1:]
        # Sanitize filename for Windows
        safe_stem = re.sub(r'[<>:"/\\|?*]+', "", title).strip(". ")
        if not safe_stem:
            safe_stem = f"Capture-{today}"

        captures_dir = self.notes_dir / "captures"
        captures_dir.mkdir(parents=True, exist_ok=True)
        dest = captures_dir / f"{safe_stem}.md"
        counter = 2
        while dest.exists():
            dest = captures_dir / f"{safe_stem} ({counter}).md"
            counter += 1

        md_content = (
            f"# {title}\n\n"
            f"Date : {today}\n"
            f"Source : Capture vocale Pytt\n\n"
            f"{text}\n"
        )

        # Write real file to disk — let exceptions propagate so failures are NEVER silent
        dest.write_text(md_content, encoding="utf-8")

        with self.lock:
            new_id = len(self.graph["nodes"])
            node, meta = indexer.make_node_record(new_id, dest, self.notes_dir, md_content)
            new_links = indexer.compute_links_for_new_node(meta, self.metas)

            # Determine the most related existing node for birth position in the galaxy
            anchor_id: int | None = None
            if new_links:
                anchor_id = int(new_links[0]["source"])
            else:
                # Fall back to best keyword-overlap existing note so the star is born near related ideas
                q_tokens = set(tokenize(text))
                best_score = 0.0
                for other in self.metas:
                    if other.get("node_type", "note") != "note":
                        continue
                    overlap = sum(
                        2.5 if t in other["label_norm"] else (1.0 if t in other["content_norm"] else 0.0)
                        for t in q_tokens
                    )
                    if overlap > best_score:
                        best_score = overlap
                        anchor_id = int(other["id"])
                if anchor_id is not None and best_score >= 2.0:
                    # Also connect visually if strongly related by vocabulary
                    new_links.append({
                        "source": anchor_id,
                        "target": new_id,
                        "reason": "semantic_capture",
                    })
                elif self.metas:
                    anchor_id = int(self.metas[0]["id"])

            self.graph["nodes"].append(node)
            self.graph["links"].extend(new_links)
            self.metas.append(meta)
            self.retriever.rebuild(self.metas)
            indexer.write_graph_data(self.graph, GRAPH_DATA_PATH)
            self._dir_signature = self._scan_notes_signature()
            self.graph_version += 1
            total_notes = len(self.graph["nodes"])

        return {
            "ok": True,
            "index": new_id,
            "node": node,
            "links": new_links,
            "anchor_id": anchor_id,
            "path": node["path"],
            "note_count": total_notes,
            "reply": (
                f"C'est gravé dans votre galaxie sous « {node['label']} », monsieur ; "
                f"vous comptez désormais {total_notes} notes."
            ),
        }

    def remove_captured_note(self, rel_path: str) -> bool:
        """Safely remove a note inside notes/captures/ (used for preflight test cleanup)."""
        target = (self.notes_dir / rel_path).resolve()
        captures_root = (self.notes_dir / "captures").resolve()
        try:
            target.relative_to(captures_root)
        except ValueError:
            raise PermissionError("Removal is restricted strictly to notes/captures/.")
        if target.exists() and target.is_file():
            target.unlink()
            try:
                if captures_root.exists() and not any(captures_root.iterdir()):
                    captures_root.rmdir()
            except OSError:
                pass
            self.reload_index()
            return True
        return False

    def switch_brain(self, target_key: str) -> dict[str, Any]:
        """Runtime-only brain swap; confirms with the NEW brain and names its machine."""
        with self.lock:
            if target_key not in self.config["brains"]:
                return {
                    "ok": False,
                    "changed": False,
                    "brain_key": self.active_brain_key,
                    "model": self.config["brains"][self.active_brain_key]["model"],
                    "answer": f"Le cerveau « {target_key} » ne figure pas sur l'étagère, monsieur.",
                }

            target_cfg = dict(self.config["brains"][target_key])
            parsed_base = urllib.parse.urlparse(str(target_cfg.get("base_url", "")))
            is_cloud = not netwatch.is_local_host(parsed_base.hostname or "")

            if is_cloud and is_placeholder_key(target_cfg.get("api_key")):
                cur_key = self.active_brain_key
                cur_cfg = self.config["brains"][cur_key]
                return {
                    "ok": False,
                    "changed": False,
                    "brain_key": cur_key,
                    "model": cur_cfg["model"],
                    "machine": cur_cfg.get("machine", "cet ordinateur"),
                    "answer": (
                        f"Le cerveau cloud « {target_key} » n'a pas de clé configurée dans config.json, monsieur ; "
                        f"je reste donc fidèlement en local."
                    ),
                }

            if not is_cloud:
                has_it = self.ollama_has_model(target_cfg)
                if has_it is False:
                    cur_key = self.active_brain_key
                    cur_cfg = self.config["brains"][cur_key]
                    return {
                        "ok": False,
                        "changed": False,
                        "brain_key": cur_key,
                        "model": cur_cfg["model"],
                        "machine": cur_cfg.get("machine", "cet ordinateur"),
                        "answer": (
                            f"Le modèle {target_cfg['model']} n'est pas encore téléchargé dans Ollama, monsieur "
                            f"(lancez : ollama pull {target_cfg['model']}). Je reste sur {cur_cfg['model']}."
                        ),
                    }

            self.active_brain_key = target_key

        machine = target_cfg.get("machine", "cet ordinateur")
        # Confirm in one short line generated by the NEW brain, naming which machine it lives on
        confirm_prompt = (
            f"Tu viens d'être activé comme cerveau « {target_key} » ({target_cfg['model']}) "
            f"hébergé sur {machine}. Confirme ce changement à l'utilisateur en UNE seule "
            f"phrase courte de majordome, en mentionnant explicitement le nom du modèle et "
            f"qu'il tourne sur {machine}."
        )
        try:
            answer, _ = call_brain(
                target_cfg,
                [
                    {"role": "system", "content": SYSTEM_PERSONA},
                    {"role": "user", "content": confirm_prompt},
                ],
                max_tokens=600,
                timeout=90.0,
            )
            if not answer:
                raise RuntimeError("empty confirmation")
        except Exception:
            answer = (
                f"Me voici sur le cerveau {target_key} ({target_cfg['model']}), "
                f"monsieur, directement sur {machine}."
            )

        return {
            "ok": True,
            "changed": True,
            "brain_key": target_key,
            "model": target_cfg["model"],
            "machine": machine,
            "answer": answer,
        }

    def match_route(self, text: str, _allow_chain: bool = True) -> dict[str, Any] | None:
        """
        Voice & command routes checked BEFORE a sentence goes to the LLM.
        Supports both French and English commands, including multi-step PC chains.
        """
        raw = (text or "").strip()
        if not raw:
            return None

        # Multi-step PC command chaining (e.g., "Ouvre ChatGPT puis demande-lui ..." or "Ouvre le bloc-notes puis tape ...")
        if _allow_chain:
            steps = self.split_multistep_commands(raw)
            if len(steps) >= 2:
                # Verify first step actually matches a real route before committing to chain execution
                first_res = self.match_route(steps[0], _allow_chain=False)
                if first_res is not None:
                    receipts: list[str] = [str(first_res.get("answer") or "")]
                    ui_actions: list[dict[str, Any]] = []
                    if first_res.get("ui_action"):
                        ui_actions.append(first_res["ui_action"])
                    step_log = [{"step": steps[0], "route": first_res.get("route"), "ok": True}]
                    prev_route = first_res.get("route")

                    for step_txt in steps[1:]:
                        # If previous step launched a Windows app, give it time to open & gain focus before typing/hotkeys
                        step_norm = indexer.normalize_text(step_txt)
                        needs_focus = bool(re.match(r"^(?:tape|ecris|saisis|demande[- ]lui|pose[- ]lui|appuie|touche|copie|colle|nouvel onglet|ferme l onglet|descends|remonte|decris|regarde|analyse|lis)", step_norm))
                        if prev_route == "desktop_launch" and needs_focus:
                            time.sleep(2.0)

                        sub = self.match_route(step_txt, _allow_chain=False)
                        if sub is None:
                            step_log.append({"step": step_txt, "route": None, "ok": False})
                            receipts.append(f"Étape ignorée (« {step_txt} »).")
                            continue
                        prev_route = sub.get("route")
                        step_log.append({"step": step_txt, "route": prev_route, "ok": True})
                        if sub.get("answer"):
                            receipts.append(str(sub["answer"]))
                        if sub.get("ui_action"):
                            ui_actions.append(sub["ui_action"])
                        if prev_route == "pc_command_propose":
                            break

                    return {
                        "route": "pc_multistep",
                        "steps": step_log,
                        "answer": " ".join(r for r in receipts if r).strip(),
                        "nodes": [],
                        "camera_action": "none",
                        "ui_actions": ui_actions,
                        "ui_action": ui_actions[-1] if ui_actions else None,
                    }

        norm = indexer.normalize_text(raw)
        # Strip leading wake word if present
        norm_cmd = re.sub(r"^(?:hey\s+|eh\s+|dis\s+|ok\s+)?(?:pytt|pit|pitt|pite|pyt)[\s,!?.:-]+", "", norm).strip()

        # 0. Approved custom voice macros (real self-upgraded routines)
        macro = upgrades.match_approved_macro(norm_cmd)
        if macro is not None:
            receipts: list[str] = []
            ui_actions: list[dict[str, Any]] = []
            for step_cmd in macro.get("actions") or []:
                sub = self.match_route(step_cmd)
                if sub:
                    receipts.append(sub.get("answer", ""))
                    if sub.get("ui_action"):
                        ui_actions.append(sub["ui_action"])
            summary = " ".join(r for r in receipts if r).strip() or f"Routine « {macro['trigger']} » exécutée, monsieur."
            return {
                "route": "macro_exec",
                "macro": macro["trigger"],
                "answer": summary,
                "nodes": [],
                "camera_action": "none",
                "ui_actions": ui_actions,
                "ui_action": ui_actions[0] if ui_actions else None,
            }

        # 0a. The Judge live demo ("montre-moi le juge" / "show me the judge")
        if re.search(r"\b(montre[- ]moi le juge|teste(?:r)? le juge|demo du juge|show me the judge|test the judge)\b", norm_cmd):
            demo = reliability.run_judge_demo()
            return {
                "route": "judge_demo",
                "answer": demo["answer"],
                "judge": demo,
                "nodes": [],
                "sources": [{"kind": "general", "label": "⚖ Le Juge (Vérificateur d'actions)"}],
                "camera_action": "none",
            }

        # 0a2. Local Action Black-Box Diagnostic ("pourquoi tu as fait ça ?", "journal d'actions")
        if re.search(
            r"\b(pourquoi tu as fait ca|pourquoi as[- ]tu fait ca|explique ta derniere action|que viens[- ]tu de faire|journal d['’\s]actions|boite noire|dernieres actions|why did you do that)\b",
            norm_cmd,
        ):
            diag = action_log.explain_last_action()
            return {
                "route": "action_log_explain",
                "answer": diag["reply"],
                "nodes": [],
                "sources": [{"kind": "general", "label": "📋 Boîte noire locale"}],
                "camera_action": "none",
                "action_log_entry": diag.get("entry"),
                "ui_action": {"type": "action_log_update", "entries": diag.get("recent", [])},
            }

        # 0b. Unified Gestes Holo voice routes (replaces standalone Holo-Deck duplicate)
        if re.search(r"\b(active(?:r)? (?:le )?mode holo|ouvre(?:r)? le holo|lance(?:r)? le holo|holo[- ]?deck)\b", norm_cmd):
            return {
                "route": "gestures_holo_on",
                "answer": "J'active le mode Gestes Holo unifié, monsieur : pincez un nœud de la galaxie pour le sortir en carte physique, lancez-le ou rangez-le sur l'étagère.",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "gestures", "enabled": True, "ar": 0.35},
            }
        if re.search(r"\b(ferme(?:r)? le holo|quitte(?:r)? le holo|coupe(?:r)? le holo)\b", norm_cmd):
            return {
                "route": "gestures_holo_off",
                "answer": "Mode Gestes Holo désactivé, monsieur.",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "gestures", "enabled": False},
            }
        if re.search(r"\b(active(?:r)? les effets(?: gestuels)?|mode effets)\b", norm_cmd):
            return {
                "route": "gestures_fx_on",
                "answer": "Mode Effets gestuels activé, monsieur : paume ouverte pour l'onde répulsive et index tendu pour dessiner en lumière.",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "gestures_effects", "enabled": True},
            }
        if re.search(r"\b(desactive(?:r)? les effets|coupe(?:r)? les effets)\b", norm_cmd):
            return {
                "route": "gestures_fx_off",
                "answer": "Effets gestuels désactivés, monsieur.",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "gestures_effects", "enabled": False},
            }
        if re.search(r"\b(active(?:r)? (?:la )?camera ar|fond ar|mode ar)\b", norm_cmd):
            return {
                "route": "gestures_ar_on",
                "answer": "Fond caméra AR activé derrière votre galaxie 3D, monsieur.",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "gestures_ar", "opacity": 0.45},
            }
        if re.search(r"\b(coupe(?:r)? (?:la )?camera ar|desactive(?:r)? (?:le )?fond ar|sans fond ar)\b", norm_cmd):
            return {
                "route": "gestures_ar_off",
                "answer": "Fond spatial restauré, monsieur.",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "gestures_ar", "opacity": 0},
            }
        if re.search(r"\b(range(?:r)? les cartes|aligne(?:r)? les cartes|grille les cartes|tidy cards)\b", norm_cmd):
            return {
                "route": "tidy_cards",
                "answer": "Cartes alignées en grille, monsieur.",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "tidy_cards"},
            }

        # 0c. Visual Calibration Puzzle for Computer-Use Mouse + Vision Agent
        if re.search(r"\b(ouvre(?:r)? le puzzle|lance(?:r)? le puzzle|calibrage souris|test(?:er)? l['’\s]agent souris|open puzzle)\b", norm_cmd):
            return {
                "route": "open_puzzle",
                "answer": "J'ouvre le banc de calibrage visuel (puzzle 2×2), monsieur.",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "open_puzzle"},
            }

        # 0d. Watch-Me / Your-Turn Lesson Learner ("Regarde-moi faire" -> "J'ai fini" -> "À ton tour")
        if lessons.RECORDER.recording and re.search(
            r"\b(j['’]?ai fini|c['’]?est bon.*fini|fin de la demonstration|arrete(?:r)? la demonstration|sauvegarde(?:r)? la lecon|stop recording|finish lesson)\b",
            norm_cmd,
        ):
            res = lessons.RECORDER.stop_and_save(self.config, offline_mode=(self.active_brain_key == "local"))
            return {
                "route": "lesson_stop",
                "answer": res["reply"],
                "nodes": [],
                "camera_action": "none",
                "lesson": res.get("lesson"),
                "ui_action": {"type": "lessons_update", "recording": lessons.RECORDER.status(), "lessons": res.get("lessons", [])},
            }

        m_watch = re.match(
            r"^(?:(?:hey|eh|dis|ok)\s+)?(?:pytt[\s,:-]+)?(?:regarde[- ]moi faire|observe[- ]moi faire|enregistre(?:r)? une demonstration|watch me do(?: this)?)\s*:?\s*(.*)$",
            raw,
            flags=re.IGNORECASE,
        )
        if m_watch:
            title = m_watch.group(1).strip(" .!?")
            res = lessons.RECORDER.start(title)
            return {
                "route": "lesson_start",
                "answer": res["reply"],
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "lessons_update", "recording": res.get("status"), "lessons": lessons.list_lessons()},
            }

        m_teach = re.match(
            r"^(?:(?:hey|eh|dis|ok)\s+)?(?:pytt[\s,:-]+)?(?:apprends|memorise|enregistre)\s+la\s+lecon\s+([^:]+?)\s*:\s*(.+)$",
            raw,
            flags=re.IGNORECASE,
        )
        if m_teach:
            res = lessons.teach_verbal_lesson(m_teach.group(1), m_teach.group(2))
            return {
                "route": "lesson_teach",
                "answer": res["reply"],
                "nodes": [],
                "camera_action": "none",
                "lesson": res.get("lesson"),
                "ui_action": {"type": "lessons_update", "recording": lessons.RECORDER.status(), "lessons": res.get("lessons", [])},
            }

        m_replay = re.match(
            r"^(?:(?:hey|eh|dis|ok)\s+)?(?:pytt[\s,:-]+)?(?:a ton tour|à ton tour|refais(?: la lecon| la tâche| la tache)?|rejoue(?: la lecon)?|your turn)\s*:?\s*(.+)$",
            raw,
            flags=re.IGNORECASE,
        )
        if m_replay:
            body_txt = m_replay.group(1).strip(" .!?")
            m_pour = re.split(r"\s+(?:pour|avec|sur)\s+", body_txt, maxsplit=1, flags=re.IGNORECASE)
            lesson_q = m_pour[0].strip()
            new_arg = m_pour[1].strip() if len(m_pour) > 1 else ""
            res = lessons.replay_lesson(
                lesson_q,
                new_input=new_arg,
                config=self.config,
                offline_mode=(self.active_brain_key == "local"),
            )
            return {
                "route": "lesson_replay",
                "answer": res["reply"],
                "nodes": [],
                "sources": [{"kind": "pc", "label": f"Leçon : {lesson_q}"}],
                "camera_action": "none",
                "receipt": res,
            }

        if re.search(r"\b(mes lecons|liste(?:r)? (?:mes |les )?lecons|quelles lecons|show my lessons)\b", norm_cmd):
            ls = lessons.list_lessons()
            if not ls:
                ans = "Vous n'avez encore aucune leçon enregistrée, monsieur. Dites « Regarde-moi faire [tâche] » pour m'en montrer une."
            else:
                names = ", ".join(f"« {x['title']} » ({x['steps_count']} étapes)" for x in ls[:6])
                ans = f"Vous avez {len(ls)} leçon(s) apprise(s) : {names}, monsieur."
            return {
                "route": "lessons_list",
                "answer": ans,
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "lessons_update", "recording": lessons.RECORDER.status(), "lessons": ls},
            }

        # 1. Remember / Capture route
        for pat in REMEMBER_PREFIXES:
            m = re.match(pat, raw, flags=re.IGNORECASE)
            if m:
                payload = m.group(1).strip()
                try:
                    res = self.add_note_to_brain(payload)
                    return {
                        "route": "remember",
                        "answer": res["reply"],
                        "nodes": [res["index"]],
                        "camera_action": "birth",
                        "new_note": res,
                    }
                except Exception as exc:
                    return {
                        "route": "remember_error",
                        "answer": f"Alerte, monsieur : je n'ai pas pu enregistrer cette note ({exc}).",
                        "nodes": [],
                        "camera_action": "none",
                        "error": str(exc),
                    }

        # 2. Voice routes
        if re.search(r"\b(use your local voice|local voice|utilise ta voix locale|voix locale|voix clonee)\b", norm_cmd):
            self.voice_mode = "local"
            available = bool(self.voice_bay and self.voice_bay.check_health(force=True))
            if available:
                ans = "Très bien, monsieur : j'utilise désormais ma voix locale clonée."
                v_label = f"local:{self.voice_bay.profile_name}"
            else:
                ans = "Préférence réglée sur la voix locale, monsieur, mais VoiceStudio ne répond pas ; je reste sur la voix du navigateur."
                v_label = "browser"
            return {
                "route": "voice_local",
                "answer": ans,
                "nodes": [],
                "camera_action": "none",
                "voice_mode": "local",
                "active_voice": v_label,
            }

        if re.search(r"\b(use the browser voice|browser voice|utilise la voix du navigateur|voix du navigateur|voix navigateur)\b", norm_cmd):
            self.voice_mode = "browser"
            return {
                "route": "voice_browser",
                "answer": "Entendu, monsieur : je passe sur la voix du navigateur.",
                "nodes": [],
                "camera_action": "none",
                "voice_mode": "browser",
                "active_voice": "browser",
            }

        # 3. Brain status route
        if re.search(
            r"\b(which brain are you on|what brain are you on|quel cerveau|sur quel cerveau|quelle ia utilises)\b",
            norm_cmd,
        ):
            key, cfg = self.active_brain()
            machine = cfg.get("machine", "cet ordinateur")
            return {
                "route": "brain_status",
                "answer": f"Je tourne actuellement sur le cerveau « {key} » ({cfg['model']}), hébergé sur {machine}, monsieur.",
                "nodes": [],
                "camera_action": "none",
                "brain_key": key,
                "model": cfg["model"],
            }

        # 4. Go local (brain + voice + ears + web all strictly offline in one command)
        if re.search(r"^(go local|mode local|passe en local|tout en local)$", norm_cmd):
            self.voice_mode = "local"
            self.online_tools = False
            res = self.switch_brain("local")
            return {
                "route": "go_local",
                "answer": res["answer"],
                "nodes": [],
                "camera_action": "none",
                "brain_key": res["brain_key"],
                "model": res["model"],
                "brain_changed": res.get("changed", False),
                "voice_mode": "local",
                "online_tools": False,
                "ui_action": {"type": "online_state", "enabled": False},
            }

        # 5. Switch to local brain
        if re.search(
            r"\b(switch to your local brain|back to your local brain|use your local brain|passe sur ton cerveau local|reviens sur ton cerveau local|cerveau local)\b",
            norm_cmd,
        ):
            res = self.switch_brain("local")
            return {
                "route": "brain_local",
                "answer": res["answer"],
                "nodes": [],
                "camera_action": "none",
                "brain_key": res["brain_key"],
                "model": res["model"],
                "brain_changed": res.get("changed", False),
            }

        # 6. Switch to big brain
        if re.search(
            r"\b(switch to your big brain|use your big brain|passe sur ton gros cerveau|gros cerveau|grand cerveau)\b",
            norm_cmd,
        ):
            res = self.switch_brain("big")
            return {
                "route": "brain_big",
                "answer": res["answer"],
                "nodes": [],
                "camera_action": "none",
                "brain_key": res["brain_key"],
                "model": res["model"],
                "brain_changed": res.get("changed", False),
            }

        # 7. Switch to Claude / Groq / OpenAI / Go cloud
        if re.search(r"\b(switch to groq|passe sur groq|cerveau groq|utilise groq)\b", norm_cmd):
            res = self.switch_brain("groq")
            return {
                "route": "brain_groq",
                "answer": res["answer"],
                "nodes": [],
                "camera_action": "none",
                "brain_key": res["brain_key"],
                "model": res["model"],
                "brain_changed": res.get("changed", False),
            }

        if re.search(r"\b(switch to openai|passe sur openai|cerveau openai|utilise openai)\b", norm_cmd):
            res = self.switch_brain("openai")
            return {
                "route": "brain_openai",
                "answer": res["answer"],
                "nodes": [],
                "camera_action": "none",
                "brain_key": res["brain_key"],
                "model": res["model"],
                "brain_changed": res.get("changed", False),
            }

        if re.search(
            r"\b(switch to claude|go cloud|mode cloud|passe sur claude|passe en cloud)\b",
            norm_cmd,
        ):
            res = self.switch_brain("claude")
            return {
                "route": "brain_claude",
                "answer": res["answer"],
                "nodes": [],
                "camera_action": "none",
                "brain_key": res["brain_key"],
                "model": res["model"],
                "brain_changed": res.get("changed", False),
            }

        # 8. Fish Audio voice route (DHAIBuilds)
        if re.search(r"\b(use fish audio|fish audio|utilise fish audio|voix fish)\b", norm_cmd):
            self.maybe_reload_config()
            configured = bool(self.voice_bay and self.voice_bay.fish_configured())
            if configured:
                self.voice_mode = "fish"
                model_lbl = getattr(self.voice_bay, "fish_model", "s3-pro")
                return {
                    "route": "voice_fish",
                    "answer": f"Très bien, monsieur : j'utilise désormais la voix Fish Audio ({model_lbl}).",
                    "nodes": [],
                    "camera_action": "none",
                    "voice_mode": "fish",
                    "active_voice": f"fish:{model_lbl}",
                }
            return {
                "route": "voice_fish_unconfigured",
                "answer": (
                    "Fish Audio attend votre clé API dans config.json (section voice.fish_audio), monsieur ; "
                    "sauvegardez le fichier puis redemandez-moi « utilise Fish Audio »."
                ),
                "nodes": [],
                "camera_action": "none",
                "voice_mode": self.voice_mode,
            }

        # 9. Interactive multi-window Maps (DHAIBuilds: "pull up a map of Tokyo" / "affiche une carte de...")
        if re.search(r"\b(ferme(?:r)? (?:toutes )?les cartes|close (?:all )?maps)\b", norm_cmd):
            return {
                "route": "maps_close",
                "answer": "J'ai refermé toutes les cartes, monsieur.",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "close_maps"},
            }

        m_map = re.search(
            r"(?:affiche|montre|ouvre|ajoute|pull up|show me|open)(?:[-\s]+moi)?(?:\s+aussi)?\s+(?:une\s+|la\s+|a\s+|the\s+)?(?:carte|map)\s+(?:de\s+la\s+|de\s+l['’]|de\s+|du\s+|des\s+|d['’]|of\s+)?(.+)$",
            raw,
            flags=re.IGNORECASE,
        )
        if not m_map:
            m_map = re.search(r"^(?:carte|map)\s+(?:de\s+|du\s+|des\s+|d['’]|of\s+)?(.+)$", norm_cmd)
        if m_map:
            place_query = m_map.group(1).strip(" ?!.")
            place = desktop_tools.lookup_place(place_query)
            if not place.get("exact") and self.online_tools:
                geo = web_tools.geocode_place_online(place_query)
                if geo:
                    place = geo
            return {
                "route": "open_map",
                "answer": f"Voici la carte de {place['name']}, monsieur ({place['lat']:.2f}°, {place['lon']:.2f}°).",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "open_map", "place": place},
            }

        # 9b. Opt-in Online Mode (Weather & Web Search — OFF by default at boot!)
        if re.search(r"\b(active(?:r)? internet|mode connecte|enable web|online mode|branche internet)\b", norm_cmd):
            self.online_tools = True
            return {
                "route": "online_on",
                "answer": "Mode Internet activé, monsieur : la météo en direct, la recherche web et les cartes OpenStreetMap sont désormais accessibles.",
                "nodes": [],
                "camera_action": "none",
                "online_tools": True,
                "ui_action": {"type": "online_state", "enabled": True},
            }
        if re.search(r"\b(coupe(?:r)? internet|mode hors[- ]ligne|desactive(?:r)? internet|disable web|offline mode)\b", norm_cmd):
            self.online_tools = False
            return {
                "route": "online_off",
                "answer": "Mode Internet coupé, monsieur : je repasse en autonomie 100 % hors-ligne.",
                "nodes": [],
                "camera_action": "none",
                "online_tools": False,
                "ui_action": {"type": "online_state", "enabled": False},
            }

        m_weather = re.search(
            r"(?:meteo|quel temps fait[- ]il|weather)\s*(?:a\s+|de\s+|pour\s+|en\s+|in\s+|for\s+)?([^?!.]*)",
            norm_cmd,
        )
        if m_weather and self.online_tools:
            city = re.sub(r"\b(aujourd['’]?hui|demain|maintenant|en direct|today|now)\b", "", m_weather.group(1)).strip(" ?!.")
            res = web_tools.fetch_weather(city or "Lyon")
            return {
                "route": "web_weather",
                "answer": res["reply"],
                "nodes": [],
                "camera_action": "none",
                "weather": res,
            }

        m_web = re.search(
            r"^(?:cherche(?:r)?|recherche(?:r)?|search)(?:\s+sur\s+(?:internet|le web|google|wikipedia)|(?:\s+the)?\s+web(?:\s+for)?)\s+(.+)$",
            raw,
            flags=re.IGNORECASE,
        )
        if m_web:
            if not self.online_tools:
                return {
                    "route": "web_offline_guard",
                    "answer": "Le mode Internet est coupé, monsieur ; dites « active Internet » ou cliquez sur le bouton Web pour effectuer une recherche en ligne.",
                    "nodes": [],
                    "camera_action": "none",
                }
            res = web_tools.web_search(m_web.group(1))
            return {
                "route": "web_search",
                "answer": res["reply"],
                "nodes": [],
                "camera_action": "none",
                "search_result": res,
            }

        # 10. Hand-Gesture Window Control toggle (DHAIBuilds)
        if re.search(r"\b(active(?:r)? les gestes|controle par gestes|enable hand gestures|hand gestures on|mains camera)\b", norm_cmd):
            return {
                "route": "gestures_on",
                "answer": "J'active la détection des gestes par webcam, monsieur : déplacez la main pour bouger une fenêtre, poing fermé pour la refermer.",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "gestures", "enabled": True},
            }
        if re.search(r"\b(desactive(?:r)? les gestes|coupe les gestes|disable hand gestures|hand gestures off)\b", norm_cmd):
            return {
                "route": "gestures_off",
                "answer": "Contrôle gestuel désactivé, monsieur.",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "gestures", "enabled": False},
            }

        # 11. Self-Upgrading Proposal & Approval Queue (DHAIBuilds: red orb approval)
        if re.search(r"^(approuve|approuver|valide l amelioration|approve|approve it|approve the red orb|approuve l orbe rouge|oui installe)\b", norm_cmd):
            target_hint = re.sub(r"^(approuve|approuver|approve)(?:\s+(?:l['’]|la|le|the))?\s*", "", norm_cmd).strip()
            res = upgrades.decide_upgrade(target_hint or None, approve=True)
            return {
                "route": "upgrade_approve",
                "answer": res["reply"],
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "upgrades_update", "upgrades": res["upgrades_state"]},
            }
        if re.search(r"^(refuse|rejette|annule l amelioration|reject|deny upgrade)\b", norm_cmd):
            res = upgrades.decide_upgrade(None, approve=False)
            return {
                "route": "upgrade_reject",
                "answer": res["reply"],
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "upgrades_update", "upgrades": res["upgrades_state"]},
            }
        m_upg = re.search(
            r"(?:prepare(?:r)? une amelioration|propose(?:r)? une amelioration|auto[- ]ameliore|installe(?:r)? (?:le theme |l['’])?)(.+)$",
            norm_cmd,
        )
        if m_upg:
            res = upgrades.propose_upgrade(m_upg.group(1))
            return {
                "route": "upgrade_propose",
                "answer": res["reply"],
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "upgrades_update", "upgrades": res["upgrades_state"]},
            }

        # 12. HUD Display Mode & Avatar switch (Galaxy / HUD / Hybrid + Face / Orb)
        if re.search(r"\b(mode visage|affiche(?:r)? ton visage|montre(?:r)? ton visage|avatar visage|face mode)\b", norm_cmd):
            return {
                "route": "avatar_face",
                "answer": "Visage holographique activé, monsieur.",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "set_avatar", "mode": "face"},
            }
        if re.search(r"\b(avatar orbe|mode orbe reacteur|reviens a l['’]orbe|orb avatar)\b", norm_cmd):
            return {
                "route": "avatar_orb",
                "answer": "Retour sur l'orbe réacteur central, monsieur.",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "set_avatar", "mode": "orb"},
            }
        if re.search(r"\b(mode hud|mode orbe|orbe seul|hud mode|orb mode)\b", norm_cmd):
            res = upgrades.set_hud_mode("hud")
            return {
                "route": "hud_mode",
                "answer": "Passage en mode HUD réacteur central, monsieur.",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "upgrades_update", "upgrades": res["upgrades_state"]},
            }
        if re.search(r"\b(mode galaxie|galaxie seule|galaxy mode)\b", norm_cmd):
            res = upgrades.set_hud_mode("galaxy")
            return {
                "route": "hud_mode",
                "answer": "Retour sur la galaxie 3D complète, monsieur.",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "upgrades_update", "upgrades": res["upgrades_state"]},
            }
        if re.search(r"\b(mode hybride|hybrid mode)\b", norm_cmd):
            res = upgrades.set_hud_mode("hybrid")
            return {
                "route": "hud_mode",
                "answer": "Mode hybride activé : galaxie 3D et cœur HUD réunis, monsieur.",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "upgrades_update", "upgrades": res["upgrades_state"]},
            }

        # 12b. Full Voice Control for Minimalist Dashboard & Settings Drawer
        if re.search(r"\b(re[- ]?indexe(?:r)? mes notes|actualise(?:r)? mes notes|recharge(?:r)? la galaxie)\b", norm_cmd):
            self.reload_index()
            with self.lock:
                n_nodes = len(self.graph["nodes"])
                graph_snap = {"nodes": list(self.graph["nodes"]), "links": list(self.graph["links"])}
            return {
                "route": "notes_reindex",
                "answer": f"Galaxie ré-indexée depuis « {self.notes_dir.name} » : {n_nodes} note(s) chargée(s), monsieur.",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "reload_graph", "graph": graph_snap, "notes_dir": str(self.notes_dir)},
            }
        if re.search(r"\b(branche(?:r)? tout c et d|indexe(?:r)? tout le pc|indexe(?:r)? c et d|tout le c et tout le d)\b", norm_cmd):
            res = self.set_notes_all_drives()
            ui_act = {"type": "reload_graph", "graph": res["graph"], "notes_dir": res["notes_dir"]} if res.get("ok") else None
            return {
                "route": "notes_all_drives",
                "answer": res["reply"],
                "nodes": [],
                "camera_action": "none",
                "ui_action": ui_act,
            }
        if re.search(r"\b(choisis?(?:ser)? un dossier de notes|change(?:r)? le dossier de notes|branche(?:r)? un dossier)\b", norm_cmd):
            res = self.pick_notes_folder_dialog()
            ui_act = {"type": "reload_graph", "graph": res["graph"], "notes_dir": res["notes_dir"]} if res.get("ok") else None
            return {
                "route": "notes_pick_folder",
                "answer": res["reply"],
                "nodes": [],
                "camera_action": "none",
                "ui_action": ui_act,
            }
        if re.search(r"\b(active(?:r)? le demarrage automatique|demarrage auto(?:matique)? on|lance(?:r)? pytt au demarrage)\b", norm_cmd):
            res = desktop_tools.set_windows_autostart(True)
            return {
                "route": "autostart_on",
                "answer": res["reply"],
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "autostart_update", "enabled": bool(res.get("enabled"))},
            }
        if re.search(r"\b(desactive(?:r)? le demarrage automatique|coupe(?:r)? le demarrage automatique|demarrage auto(?:matique)? off)\b", norm_cmd):
            res = desktop_tools.set_windows_autostart(False)
            return {
                "route": "autostart_off",
                "answer": res["reply"],
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "autostart_update", "enabled": bool(res.get("enabled"))},
            }
        if re.search(r"\b(ouvre(?:r)? le companion|lance(?:r)? le companion|mode companion|pytt companion|open companion)\b", norm_cmd):
            res = _launch_or_show_companion()
            return {
                "route": "companion_launch",
                "answer": res["reply"],
                "nodes": [],
                "camera_action": "none",
            }
        if re.search(r"\b(active(?:r)? le mot[- ]reveil|exige(?:r)? le mot (?:pytt|pit|pitt)|wake word on)\b", norm_cmd):
            return {
                "route": "ui_wake_on",
                "answer": "Mot-réveil « Pytt » activé, monsieur : je ne répondrai qu'aux phrases commençant par mon nom.",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "set_wake_mode", "enabled": True},
            }
        if re.search(r"\b(desactive(?:r)? le mot[- ]reveil|ecoute directe|parler sans mot[- ]reveil|wake word off)\b", norm_cmd):
            return {
                "route": "ui_wake_off",
                "answer": "Écoute vocale directe activée, monsieur : parlez-moi librement sans répéter mon nom.",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "set_wake_mode", "enabled": False},
            }
        if re.search(r"\b(ferme(?:r)? les parametres|cache(?:r)? les parametres|ferme(?:r)? les reglages|ferme(?:r)? les outils|close settings)\b", norm_cmd):
            return {
                "route": "ui_settings_close",
                "answer": "Panneau des paramètres refermé, monsieur.",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "settings_drawer", "open": False},
            }
        if re.search(r"\b(ouvre(?:r)? les parametres|affiche(?:r)? les parametres|parametres(?: de)? (?:pytt|pit|pitt)|ouvre(?:r)? les reglages|ouvre(?:r)? les outils|open settings)\b", norm_cmd) and "windows" not in norm_cmd:
            tab = "view"
            if any(k in norm_cmd for k in ("integration", "service", "gmail", "slack", "notion")):
                tab = "integrations"
            elif any(k in norm_cmd for k in ("profil", "ton", "personnalite", "memoire", "confidentialite", "accessibilite", "rappel", "discussion", "historique")):
                tab = "profile"
            elif any(k in norm_cmd for k in ("cerveau", "voix", "groq", "carte")):
                tab = "brain"
            elif any(k in norm_cmd for k in ("pc", "appli", "ecran", "volume")):
                tab = "pc"
            return {
                "route": "ui_settings_open",
                "answer": "J'ouvre vos paramètres Pytt, monsieur.",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "settings_drawer", "open": True, "tab": tab},
            }
        if re.search(r"\b(vue globale|reinitialise(?:r)? la vue|dezoome(?:r)? la galaxie|reset view|global view)\b", norm_cmd):
            return {
                "route": "ui_reset_view",
                "answer": "Retour à la vue globale de la galaxie, monsieur.",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "reset_view"},
            }
        if re.search(r"\b(active(?:r)? l['’\s]orbite|reprends? l['’\s]orbite|reprends? la rotation|orbite on|start orbit)\b", norm_cmd):
            return {
                "route": "ui_orbit_on",
                "answer": "Rotation orbitale activée, monsieur.",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "set_orbit", "enabled": True},
            }
        if re.search(r"\b(coupe(?:r)? l['’\s]orbite|desactive(?:r)? l['’\s]orbite|arrete(?:r)? la rotation|stop(?:pe)? l['’\s]orbite|orbite off|stop orbit)\b", norm_cmd):
            return {
                "route": "ui_orbit_off",
                "answer": "Rotation orbitale mise en pause, monsieur.",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "set_orbit", "enabled": False},
            }
        if re.search(r"\b(enleve(?:r)? le filtre|supprime(?:r)? le filtre|reinitialise(?:r)? le filtre|montre(?:r)? toutes les notes|tous les groupes|clear filter)\b", norm_cmd):
            return {
                "route": "ui_filter_clear",
                "answer": "Filtre retiré : toute votre galaxie est visible, monsieur.",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "filter_group", "group": None},
            }
        m_grp = re.search(r"\b(?:filtre(?:r)?|montre(?:r)? le groupe|affiche(?:r)? le groupe|affiche(?:r)? les notes|groupe)\s+([a-z0-9_-]+)\b", norm_cmd)
        if m_grp:
            wanted = indexer.normalize_text(m_grp.group(1))
            with self.lock:
                available_groups = sorted({str(n.get("group", "")) for n in self.graph["nodes"] if n.get("group")})
            matched_g = next((g for g in available_groups if indexer.normalize_text(g) == wanted or wanted in indexer.normalize_text(g)), None)
            if matched_g:
                return {
                    "route": "ui_filter_group",
                    "answer": f"Galaxie filtrée sur le groupe « {matched_g} », monsieur.",
                    "nodes": [],
                    "camera_action": "none",
                    "ui_action": {"type": "filter_group", "group": matched_g},
                }
        if re.search(r"\b(ferme(?:r)? la note|ferme(?:r)? le panneau|close note)\b", norm_cmd):
            return {
                "route": "ui_close_note",
                "answer": "Panneau de note refermé, monsieur.",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "close_side_panel"},
            }
        if re.search(r"\b(theme rouge|passe en orbe rouge|active l['’\s]orbe rouge|orbe rouge|red theme)\b", norm_cmd) and not re.search(r"\b(prepare|propose|approuve)\b", norm_cmd):
            res = upgrades.set_theme_direct("red-orb")
            return {"route": "ui_theme", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "upgrades_update", "upgrades": res["upgrades_state"]}}
        if re.search(r"\b(theme bleu|theme standard|passe en orbe bleu|orbe bleu|blue theme)\b", norm_cmd) and not re.search(r"\b(prepare|propose|approuve)\b", norm_cmd):
            res = upgrades.set_theme_direct("cyan-arc")
            return {"route": "ui_theme", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "upgrades_update", "upgrades": res["upgrades_state"]}}
        if re.search(r"\b(theme or|theme dore|passe en theme or|hud or|gold theme)\b", norm_cmd) and not re.search(r"\b(prepare|propose|approuve)\b", norm_cmd):
            res = upgrades.set_theme_direct("gold-mark")
            return {"route": "ui_theme", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "upgrades_update", "upgrades": res["upgrades_state"]}}
        if re.search(r"\b(theme vert|theme emeraude|passe en matrice emeraude|matrice emeraude|green theme)\b", norm_cmd) and not re.search(r"\b(prepare|propose|approuve)\b", norm_cmd):
            res = upgrades.set_theme_direct("emerald-core")
            return {"route": "ui_theme", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "upgrades_update", "upgrades": res["upgrades_state"]}}

        # 12c. Personalized Memory, Persistent Conversations, Personality, Profiles, Proactive Reminders, Privacy, Accessibility & Morning Briefing
        raw_clean_feat = re.sub(r"^(?:hey\s+|eh\s+|dis\s+|ok\s+)?(?:pytt|pit|pitt|pite|pyt)[\s,!?.:-]+", "", raw, flags=re.IGNORECASE).strip()

        # Morning Briefing Automation (#9)
        if re.search(r"\b(prepare(?:r)? mon resume du matin|resume du matin|briefing du matin|mon resume matinal|morning briefing)\b", norm_cmd):
            now_fr = datetime.datetime.now().strftime("%A %d/%m/%Y à %H:%M")
            parts = [f"Bonjour monsieur, nous sommes le {now_fr}."]
            sources: list[dict[str, Any]] = []
            if self.online_tools:
                try:
                    w = web_tools.fetch_weather("Lyon")
                    if w.get("ok") and w.get("reply"):
                        parts.append(w["reply"])
                        sources.append({"kind": "web", "label": "Météo Open-Meteo"})
                except Exception:
                    pass
            hs = desktop_tools.habits_payload()
            parts.append(f"Habitudes du jour : {hs['done_today']} sur {hs['total']} validées.")
            sources.append({"kind": "memory", "label": "Habitudes locales"})
            rems = af.active_reminders()
            if rems:
                parts.append(f"Rappels programmés ({len(rems)}) : {', '.join(r['text'] for r in rems[:3])}.")
                sources.append({"kind": "memory", "label": "Rappels proactifs"})
            with self.lock:
                ncnt = len(self.graph["nodes"])
            parts.append(f"Votre galaxie compte {ncnt} notes prêtes.")
            return {
                "route": "automation_morning",
                "answer": " ".join(parts),
                "nodes": [],
                "sources": sources,
                "camera_action": "none",
                "ui_action": {"type": "habits_show", "habits": hs},
            }

        # Proactive Reminders (#7)
        m_rem_in = re.match(
            r"^(?:rappelle[- ]moi|mets? un rappel|cree(?:r)? un rappel)\s+dans\s+(\d+(?:[.,]\d+)?)\s*(secondes?|sec|s|minutes?|min|m|heures?|h)\s*(?:de\s+|d['’]|pour\s+|:)?\s*(.+)$",
            raw_clean_feat,
            flags=re.IGNORECASE,
        )
        if m_rem_in:
            qty = float(m_rem_in.group(1).replace(",", "."))
            unit = m_rem_in.group(2).lower()
            mult = 3600.0 if unit.startswith("h") else (60.0 if unit.startswith("m") else 1.0)
            res = af.add_reminder_in(qty * mult, m_rem_in.group(3))
            return {
                "route": "reminder_add",
                "answer": res["reply"],
                "nodes": [],
                "sources": [{"kind": "memory", "label": "Rappels proactifs"}],
                "camera_action": "none",
                "ui_action": {"type": "features_sync"},
            }
        m_rem_at = re.match(
            r"^(?:rappelle[- ]moi|mets? un rappel)\s+a\s+(\d{1,2})\s*(?:h|:)\s*(\d{0,2})\s*(?:de\s+|d['’]|pour\s+|:)?\s*(.+)$",
            raw_clean_feat,
            flags=re.IGNORECASE,
        )
        if m_rem_at:
            hh = int(m_rem_at.group(1))
            mm = int(m_rem_at.group(2) or "0")
            res = af.add_reminder_at(hh, mm, m_rem_at.group(3))
            return {
                "route": "reminder_add",
                "answer": res["reply"],
                "nodes": [],
                "sources": [{"kind": "memory", "label": "Rappels proactifs"}],
                "camera_action": "none",
                "ui_action": {"type": "features_sync"},
            }
        if re.search(r"\b(mes rappels|liste des rappels|quels sont mes rappels|my reminders)\b", norm_cmd):
            rems = af.active_reminders()
            if not rems:
                ans = "Vous n'avez aucun rappel en attente, monsieur."
            else:
                ans = "Vos rappels à venir : " + "; ".join(f"« {r['text']} » ({r['due_iso'][11:16]})" for r in rems[:5]) + "."
            return {"route": "reminders_list", "answer": ans, "nodes": [], "sources": [{"kind": "memory", "label": "Rappels"}], "camera_action": "none"}
        if re.search(r"\b(active(?:r)? le mode proactif|mode proactif on)\b", norm_cmd):
            prefs = af.update_prefs({"proactive_enabled": True})
            return {"route": "proactive_on", "answer": "Mode proactif activé, monsieur : je vous avertirai au bon moment.", "nodes": [], "camera_action": "none", "ui_action": {"type": "prefs_update", "prefs": prefs}}
        if re.search(r"\b(desactive(?:r)? le mode proactif|coupe(?:r)? le mode proactif|mode proactif off)\b", norm_cmd):
            prefs = af.update_prefs({"proactive_enabled": False})
            return {"route": "proactive_off", "answer": "Mode proactif mis en pause, monsieur.", "nodes": [], "camera_action": "none", "ui_action": {"type": "prefs_update", "prefs": prefs}}

        # Background Voice Wake (#1)
        if re.search(r"\b(active(?:r)? l['’\s]ecoute en arriere[- ]plan|ecoute arriere[- ]plan on)\b", norm_cmd):
            prefs = af.update_prefs({"background_wake": True})
            return {"route": "bg_wake_on", "answer": "Écoute du mot-réveil en arrière-plan activée, monsieur : appelez-moi même quand Pytt Companion est masqué.", "nodes": [], "camera_action": "none", "ui_action": {"type": "prefs_update", "prefs": prefs}}
        if re.search(r"\b(desactive(?:r)? l['’\s]ecoute en arriere[- ]plan|coupe(?:r)? l['’\s]ecoute en arriere[- ]plan|ecoute arriere[- ]plan off)\b", norm_cmd):
            prefs = af.update_prefs({"background_wake": False})
            return {"route": "bg_wake_off", "answer": "Écoute en arrière-plan désactivée, monsieur.", "nodes": [], "camera_action": "none", "ui_action": {"type": "prefs_update", "prefs": prefs}}

        # Personalized User Memory & Privacy (#2 & #13)
        m_mem = re.match(r"^(?:retiens que|preference\s*:|enregistre dans ma memoire(?:\s+que)?|ajoute a ma memoire)\s+(.+)$", raw_clean_feat, flags=re.IGNORECASE)
        if m_mem:
            res = af.add_memory(m_mem.group(1))
            return {"route": "memory_add", "answer": res["reply"], "nodes": [], "sources": [{"kind": "memory", "label": "Mémoire perso"}], "camera_action": "none", "ui_action": {"type": "features_sync"}}
        if re.search(r"\b(efface(?:r)? toute ma memoire|vide(?:r)? ma memoire|supprime(?:r)? toute ma memoire)\b", norm_cmd):
            res = af.clear_all_memories()
            return {"route": "memory_clear", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "features_sync"}}
        m_fgt = re.match(r"^(?:oublie(?:r)?(?:\s+que)?|efface(?:r)? de ma memoire)\s+(.+)$", raw_clean_feat, flags=re.IGNORECASE)
        if m_fgt:
            res = af.forget_matching_memory(m_fgt.group(1))
            return {"route": "memory_forget", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "features_sync"}}
        if re.search(r"\b(ma memoire personnalisee|mes souvenirs|affiche ma memoire|ouvre mon dossier personnel)\b", norm_cmd):
            mems = af.load_memories()
            pmeta = af.get_user_profile_meta()
            parts = []
            if pmeta.get("exists"):
                parts.append(f"Votre dossier personnel est actif ({pmeta['sections_count']} sections)")
            if mems:
                parts.append("souvenirs récents : " + " ; ".join(m["text"] for m in mems[-5:]))
            ans = (
                " ; ".join(parts) + "."
                if parts
                else "Ma mémoire personnalisée et votre dossier personnel sont vides pour le moment, monsieur."
            )
            return {"route": "memory_list", "answer": ans, "nodes": [], "sources": [{"kind": "memory", "label": "Dossier & Mémoire"}], "camera_action": "none", "ui_action": {"type": "settings_drawer", "open": True, "tab": "profile"}}
        if re.search(r"\b(mode prive|arrete d enregistrer|ne sauvegarde plus|confidentialite maximale)\b", norm_cmd):
            prefs = af.update_prefs({"privacy": {"save_history": False, "save_memory": False}})
            return {"route": "privacy_private", "answer": "Mode privé activé, monsieur : je n'enregistre plus ni l'historique ni la mémoire.", "nodes": [], "camera_action": "none", "ui_action": {"type": "prefs_update", "prefs": prefs}}
        if re.search(r"\b(reprends l enregistrement|active l historique|mode normal confidentialite)\b", norm_cmd):
            prefs = af.update_prefs({"privacy": {"save_history": True, "save_memory": True}})
            return {"route": "privacy_normal", "answer": "Sauvegarde de l'historique et de la mémoire réactivée, monsieur.", "nodes": [], "camera_action": "none", "ui_action": {"type": "prefs_update", "prefs": prefs}}

        # Persistent Conversations (#3)
        if re.search(r"\b(nouvelle conversation|nouvelle discussion|new conversation|new chat)\b", norm_cmd):
            res = af.create_new_conversation()
            return {"route": "conv_new", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "features_sync"}}
        if re.search(r"\b(efface(?:r)? l['’\s]historique|vide(?:r)? les conversations|supprime(?:r)? les discussions|clear history)\b", norm_cmd):
            res = af.clear_all_conversations()
            return {"route": "conv_clear", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "features_sync"}}
        if re.search(r"\b(historique des discussions|mes conversations|mes discussions|reprends ma derniere discussion)\b", norm_cmd):
            convs = af.list_conversations_summary()["conversations"]
            ans = f"Vous avez {len(convs)} discussion(s) enregistrée(s), monsieur. J'ouvre votre historique."
            return {"route": "conv_list", "answer": ans, "nodes": [], "camera_action": "none", "ui_action": {"type": "settings_drawer", "open": True, "tab": "profile"}}

        # Adjustable Personality (#4): Tone, Detail Level & Assistant Name
        for t_key, t_pat, t_lbl in [
            ("majordome", r"\b(ton majordome|style majordome)\b", "majordome britannique"),
            ("amical", r"\b(ton amical|style amical|sois plus amical)\b", "amical"),
            ("pro", r"\b(ton pro|ton professionnel|style professionnel|style direct)\b", "professionnel et direct"),
            ("coach", r"\b(ton coach|style coach|mode coach)\b", "coach motivant"),
            ("humour", r"\b(ton humour|plus d humour|style drole)\b", "léger et plein d'humour"),
        ]:
            if re.search(t_pat, norm_cmd):
                prefs = af.update_prefs({"tone": t_key})
                return {"route": "pref_tone", "answer": f"Entendu : j'adopte le ton {t_lbl}.", "nodes": [], "camera_action": "none", "ui_action": {"type": "prefs_update", "prefs": prefs}}

        if re.search(r"\b(reponds plus court|niveau court|reponses courtes|sois bref)\b", norm_cmd):
            prefs = af.update_prefs({"detail_level": "court"})
            return {"route": "pref_detail", "answer": "Compris : réponses ultra-courtes activées.", "nodes": [], "camera_action": "none", "ui_action": {"type": "prefs_update", "prefs": prefs}}
        if re.search(r"\b(reponds plus en detail|niveau detaille|reponses detaillees|sois plus detaille)\b", norm_cmd):
            prefs = af.update_prefs({"detail_level": "detaille"})
            return {"route": "pref_detail", "answer": "Parfait : je donnerai désormais des réponses détaillées et structurées.", "nodes": [], "camera_action": "none", "ui_action": {"type": "prefs_update", "prefs": prefs}}
        if re.search(r"\b(niveau equilibre|detail normal|reponses equilibrees)\b", norm_cmd):
            prefs = af.update_prefs({"detail_level": "equilibre"})
            return {"route": "pref_detail", "answer": "Niveau de détail réglé sur équilibré.", "nodes": [], "camera_action": "none", "ui_action": {"type": "prefs_update", "prefs": prefs}}

        m_rename = re.match(r"^(?:appelle[- ]toi|change ton nom en|renomme[- ]toi)\s+([a-zA-ZÀ-ÿ0-9_-]{2,20})\b", raw_clean_feat, flags=re.IGNORECASE)
        if m_rename:
            new_nm = m_rename.group(1).strip()
            prefs = af.update_prefs({"assistant_name": new_nm})
            return {"route": "pref_name", "answer": f"Très bien, je m'appelle désormais {new_nm}.", "nodes": [], "camera_action": "none", "ui_action": {"type": "prefs_update", "prefs": prefs}}

        # Profiles & Modes (#14): Travail, Détente, Étude, Conduite
        for p_key, p_pat, p_ans, extra_patch in [
            ("travail", r"\b(mode travail|profil travail|work mode)\b", "Profil Travail activé : réponses concises et orientées efficacité.", {}),
            ("detente", r"\b(mode detente|profil detente|relax mode)\b", "Profil Détente activé : ton posé et agréable.", {}),
            ("etude", r"\b(mode etude|profil etude|study mode)\b", "Profil Étude activé : explications pédagogiques et structurées.", {}),
            ("conduite", r"\b(mode conduite|profil conduite|driving mode)\b", "Profil Conduite activé : réponses ultra-courtes 100 % vocales avec grands sous-titres.", {"accessibility": {"subtitles": True, "text_scale": "large"}}),
        ]:
            if re.search(p_pat, norm_cmd):
                patch: dict[str, Any] = {"profile": p_key}
                patch.update(extra_patch)
                prefs = af.update_prefs(patch)
                return {"route": f"profile_{p_key}", "answer": p_ans, "nodes": [], "camera_action": "none", "ui_action": {"type": "prefs_update", "prefs": prefs}}

        # Accessibility (#15): Subtitles, Text Size, High Contrast
        if re.search(r"\b(active(?:r)? les sous[- ]titres|montre(?:r)? les sous[- ]titres|sous[- ]titres on|subtitles on)\b", norm_cmd):
            prefs = af.update_prefs({"accessibility": {"subtitles": True}})
            return {"route": "a11y_sub_on", "answer": "Sous-titres haute lisibilité activés.", "nodes": [], "camera_action": "none", "ui_action": {"type": "prefs_update", "prefs": prefs}}
        if re.search(r"\b(desactive(?:r)? les sous[- ]titres|cache(?:r)? les sous[- ]titres|sous[- ]titres off|subtitles off)\b", norm_cmd):
            prefs = af.update_prefs({"accessibility": {"subtitles": False}})
            return {"route": "a11y_sub_off", "answer": "Sous-titres masqués.", "nodes": [], "camera_action": "none", "ui_action": {"type": "prefs_update", "prefs": prefs}}
        if re.search(r"\b(texte tres grand|tres grand texte|zoom texte max)\b", norm_cmd):
            prefs = af.update_prefs({"accessibility": {"text_scale": "xlarge"}})
            return {"route": "a11y_text_xl", "answer": "Taille du texte réglée sur très grand.", "nodes": [], "camera_action": "none", "ui_action": {"type": "prefs_update", "prefs": prefs}}
        if re.search(r"\b(agrandis? le texte|texte grand|grand texte|bigger text)\b", norm_cmd):
            prefs = af.update_prefs({"accessibility": {"text_scale": "large"}})
            return {"route": "a11y_text_lg", "answer": "Taille du texte agrandie.", "nodes": [], "camera_action": "none", "ui_action": {"type": "prefs_update", "prefs": prefs}}
        if re.search(r"\b(texte normal|taille normale|reduis? le texte)\b", norm_cmd):
            prefs = af.update_prefs({"accessibility": {"text_scale": "normal"}})
            return {"route": "a11y_text_md", "answer": "Taille du texte rétablie sur normal.", "nodes": [], "camera_action": "none", "ui_action": {"type": "prefs_update", "prefs": prefs}}
        if re.search(r"\b(contraste eleve|haut contraste|high contrast on)\b", norm_cmd):
            prefs = af.update_prefs({"accessibility": {"high_contrast": True}})
            return {"route": "a11y_hc_on", "answer": "Mode contraste élevé activé.", "nodes": [], "camera_action": "none", "ui_action": {"type": "prefs_update", "prefs": prefs}}
        if re.search(r"\b(contraste normal|desactive le contraste|high contrast off)\b", norm_cmd):
            prefs = af.update_prefs({"accessibility": {"high_contrast": False}})
            return {"route": "a11y_hc_off", "answer": "Contraste standard rétabli.", "nodes": [], "camera_action": "none", "ui_action": {"type": "prefs_update", "prefs": prefs}}

        # Document Content Search & Q&A from PC files (#8)
        m_doc_qa = re.match(
            r"^(?:lis|résume|resume|analyse|que contient|que dit)\s+(?:le\s+|mon\s+)?(?:fichier|document)\s+(.+)$",
            raw_clean_feat,
            flags=re.IGNORECASE,
        )
        if not m_doc_qa:
            m_doc_qa = re.match(r"^cherche(?:r)?\s+dans\s+mes\s+(?:fichiers|documents)\s+(.+)$", raw_clean_feat, flags=re.IGNORECASE)
        if m_doc_qa:
            fq = re.sub(r"\s+(?:et\s+r[ée]sume[- ]le|sur\s+mon\s+pc)\s*[?!.]*$", "", m_doc_qa.group(1), flags=re.IGNORECASE).strip(" ?!.")
            ex = desktop_tools.read_pc_file_excerpts(fq, max_files=3, max_chars_per_file=1600)
            if not ex.get("ok"):
                return {
                    "route": "pc_file_qa_empty",
                    "answer": f"Je n'ai trouvé aucun document texte lisible correspondant à « {fq} » dans vos dossiers courants, monsieur.",
                    "nodes": [],
                    "sources": [],
                    "camera_action": "none",
                }
            file_blocks = "\n\n".join(f"### FICHIER : {f['name']} ({f['path']})\n{f['content']}" for f in ex["files"])
            key, brain_cfg = self.active_brain()
            msgs = [
                {"role": "system", "content": af.build_dynamic_system_prompt()},
                {"role": "user", "content": f"EXTRAITS DE FICHIERS LOCAUX :\n{file_blocks}\n\nDEMANDE : {raw_clean_feat}"},
            ]
            ans, _ = call_brain(brain_cfg, msgs, max_tokens=500)
            srcs = [{"kind": "file", "label": f["name"], "path": f["path"]} for f in ex["files"]]
            af.append_conversation_turn(raw, ans, sources=srcs)
            return {
                "route": "pc_file_qa",
                "answer": ans,
                "nodes": [],
                "sources": srcs,
                "camera_action": "none",
            }

        # 13. Habit Tracker commands (DHAIBuilds HUD widget)
        if re.search(r"\b(cache(?:r)? mes habitudes|ferme(?:r)? mes habitudes|masque(?:r)? les habitudes|hide habits)\b", norm_cmd):
            return {
                "route": "habits_hide",
                "answer": "Suivi d'habitudes masqué, monsieur.",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "habits_hide"},
            }
        m_add_hab = re.search(r"(?:ajoute(?:r)? l['’]habitude|nouvelle habitude|add habit)\s+(.+)$", raw, flags=re.IGNORECASE)
        if m_add_hab:
            res = desktop_tools.add_habit(m_add_hab.group(1))
            return {
                "route": "habit_add",
                "answer": res["reply"],
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "habits_update", "habits": res.get("habits_state")},
            }
        m_chk_hab = re.search(
            r"(?:valide(?:r)?|coche(?:r)?|complete(?:r)?|check off)\s+(?:l['’]habitude\s+|mon habitude\s+|habit\s+)?(.+)$",
            raw,
            flags=re.IGNORECASE,
        )
        if m_chk_hab and not re.search(r"\b(amelioration|orbe|upgrade)\b", norm_cmd):
            res = desktop_tools.toggle_habit(m_chk_hab.group(1), force_state=True)
            return {
                "route": "habit_check",
                "answer": res["reply"],
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "habits_update", "habits": res.get("habits_state")},
            }
        if re.search(r"\b(mes habitudes|habit tracker|suivi d habitudes|show my habits)\b", norm_cmd):
            hs = desktop_tools.habits_payload()
            return {
                "route": "habits_show",
                "answer": f"Vous avez validé {hs['done_today']} habitude(s) sur {hs['total']} aujourd'hui, monsieur.",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "habits_show", "habits": hs},
            }

        # 14. External Integrations (All 24 real REST connectors — strictly opt-in via config.json)
        raw_clean_int = re.sub(r"^(?:hey\s+|eh\s+|dis\s+|ok\s+)?(?:pytt|pit|pitt|pite|pyt)[\s,!?.:-]+", "", raw, flags=re.IGNORECASE).strip()

        if re.search(r"\b(stats instagram|statistiques instagram|instagram stats|mon instagram)\b", norm_cmd):
            res = integrations.fetch_instagram_stats(self.config)
            return {"route": "integration_instagram", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "open_integrations", "result": res}}
        if re.search(r"\b(stats facebook|statistiques facebook|ma page facebook|facebook stats)\b", norm_cmd):
            res = integrations.fetch_facebook_stats(self.config)
            return {"route": "integration_facebook", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "open_integrations", "result": res}}
        if re.search(r"\b(stats twitter|stats x|mon profil twitter|mon compte x|mon twitter)\b", norm_cmd):
            res = integrations.fetch_x_profile(self.config)
            return {"route": "integration_x", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "open_integrations", "result": res}}
        if re.search(r"\b(mon profil linkedin|mon linkedin|stats linkedin|check linkedin)\b", norm_cmd):
            res = integrations.fetch_linkedin_profile(self.config)
            return {"route": "integration_linkedin", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "open_integrations", "result": res}}
        if re.search(r"\b(appelle mon telephone|appelle[- ]moi|call my phone|passe un appel)\b", norm_cmd):
            res = integrations.call_user_phone(self.config)
            return {"route": "integration_phone", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "open_integrations", "result": res}}
        m_sms = re.match(r"^(?:envoie(?:r)? un sms|sms twilio)[\s:]+(.+)$", raw_clean_int, flags=re.IGNORECASE)
        if m_sms:
            res = integrations.send_twilio_sms(self.config, m_sms.group(1))
            return {"route": "integration_twilio_sms", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "open_integrations", "result": res}}
        if re.search(r"\b(lis mes e?-?mails|mes mails|check my gmail|boite gmail)\b", norm_cmd):
            res = integrations.fetch_gmail_messages(self.config)
            return {"route": "integration_gmail", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "open_integrations", "result": res}}
        if re.search(r"\b(mon agenda|mes rendez[- ]vous|mon calendrier|google calendar|prochains evenements|check calendar)\b", norm_cmd):
            res = integrations.fetch_calendar_events(self.config)
            return {"route": "integration_gcal", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "open_integrations", "result": res}}
        m_gdrive = re.search(r"\b(?:cherche dans (?:google )?drive|fichiers? (?:google )?drive|search drive)\b\s*(.*)$", norm_cmd)
        if m_gdrive:
            res = integrations.search_google_drive(self.config, m_gdrive.group(1))
            return {"route": "integration_gdrive", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "open_integrations", "result": res}}
        m_gmaps = re.search(r"\b(?:google maps|localise(?:r)? sur google maps)\b\s*(.+)$", raw_clean_int, flags=re.IGNORECASE)
        if m_gmaps and not norm_cmd.startswith("ouvre"):
            res = integrations.search_google_maps(self.config, m_gmaps.group(1))
            ui_act = {"type": "open_map", "place": res["place"]} if res.get("ok") and res.get("place") else {"type": "open_integrations", "result": res}
            return {"route": "integration_gmaps", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": ui_act}
        m_notion = re.search(r"\b(?:cherche dans notion|pages? notion|search notion)\b\s*(.*)$", norm_cmd)
        if m_notion:
            res = integrations.search_notion(self.config, m_notion.group(1))
            return {"route": "integration_notion", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "open_integrations", "result": res}}
        m_slack = re.match(r"^(?:envoie(?:r)? sur slack|message slack|slack)[\s:]+(.+)$", raw_clean_int, flags=re.IGNORECASE)
        if m_slack:
            res = integrations.send_slack_message(self.config, m_slack.group(1))
            return {"route": "integration_slack", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "open_integrations", "result": res}}
        m_disc = re.match(r"^(?:envoie(?:r)? sur discord|message discord|discord)[\s:]+(.+)$", raw_clean_int, flags=re.IGNORECASE)
        if m_disc:
            res = integrations.send_discord_message(self.config, m_disc.group(1))
            return {"route": "integration_discord", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "open_integrations", "result": res}}
        m_tg = re.match(r"^(?:envoie(?:r)? sur telegram|message telegram|telegram)[\s:]+(.+)$", raw_clean_int, flags=re.IGNORECASE)
        if m_tg:
            res = integrations.send_telegram_message(self.config, m_tg.group(1))
            return {"route": "integration_telegram", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "open_integrations", "result": res}}
        m_wa = re.match(r"^(?:envoie(?:r)? sur whatsapp|message whatsapp)[\s:]+(.+)$", raw_clean_int, flags=re.IGNORECASE)
        if m_wa:
            res = integrations.send_whatsapp_message(self.config, m_wa.group(1))
            return {"route": "integration_whatsapp", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "open_integrations", "result": res}}
        m_yt = re.search(r"\b(?:cherche(?:r)? sur youtube|videos? youtube|search youtube)\b\s*(.+)$", raw_clean_int, flags=re.IGNORECASE)
        if m_yt:
            res = integrations.search_youtube(self.config, m_yt.group(1))
            return {"route": "integration_youtube", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "open_integrations", "result": res}}
        if re.search(r"\b(en cours sur spotify|musique spotify|spotify en cours|spotify now playing)\b", norm_cmd):
            res = integrations.spotify_status_or_control(self.config, "now_playing")
            return {"route": "integration_spotify", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "open_integrations", "result": res}}
        m_am = re.search(r"\b(?:cherche(?:r)? sur apple music|apple music)\b\s+(.+)$", raw_clean_int, flags=re.IGNORECASE)
        if m_am and not norm_cmd.startswith("ouvre"):
            res = integrations.search_apple_music(self.config, m_am.group(1))
            return {"route": "integration_apple_music", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "open_integrations", "result": res}}
        if re.search(r"\b(tableaux trello|mes trello|boards trello|check trello)\b", norm_cmd):
            res = integrations.fetch_trello_boards(self.config)
            return {"route": "integration_trello", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "open_integrations", "result": res}}
        if re.search(r"\b(taches asana|mes taches asana|check asana|asana tasks)\b", norm_cmd):
            res = integrations.fetch_asana_tasks(self.config)
            return {"route": "integration_asana", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "open_integrations", "result": res}}
        if re.search(r"\b(mes dep[oô]ts github|mes repos github|projets github|check github)\b", norm_cmd):
            res = integrations.fetch_github_repos(self.config)
            return {"route": "integration_github", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "open_integrations", "result": res}}
        m_ow = re.search(r"\bopenweather\b\s*(.*)$", norm_cmd)
        if m_ow and not norm_cmd.startswith("ouvre"):
            res = integrations.fetch_openweather(self.config, m_ow.group(1) or "Lyon")
            return {"route": "integration_openweather", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "open_integrations", "result": res}}
        if re.search(r"\b(etat home assistant|statut home assistant|maison connectee|domotique|home assistant)\b", norm_cmd) and not norm_cmd.startswith("ouvre"):
            m_on = re.search(r"\b(?:allume(?:r)?)\s+([a-z0-9_.-]+)", norm_cmd)
            m_off = re.search(r"\b(?:eteins?|eteindre)\s+([a-z0-9_.-]+)", norm_cmd)
            if m_on:
                res = integrations.home_assistant_action(self.config, "turn_on", m_on.group(1))
            elif m_off:
                res = integrations.home_assistant_action(self.config, "turn_off", m_off.group(1))
            else:
                res = integrations.home_assistant_action(self.config, "states")
            return {"route": "integration_ha", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "open_integrations", "result": res}}
        m_make = re.search(r"\b(?:declenche(?:r)? make|scenario make|lance(?:r)? make|webhook make|integromat)\b[\s:]*(.*)$", raw_clean_int, flags=re.IGNORECASE)
        if m_make and not norm_cmd.startswith("ouvre"):
            res = integrations.trigger_make_webhook(self.config, m_make.group(1))
            return {"route": "integration_make", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "open_integrations", "result": res}}
        m_hf = re.search(r"\b(?:estime.*higgsfield|film higgsfield|rends ca cinematographique|make it cinematic)\b\s*(.*)$", norm_cmd)
        if m_hf:
            res = integrations.estimate_higgsfield_shot(self.config, m_hf.group(1) or "a glowing galaxy")
            return {"route": "integration_higgsfield", "answer": res["reply"], "nodes": [], "camera_action": "none", "ui_action": {"type": "open_integrations", "result": res}}
        if re.search(r"\b(montre les integrations|show integrations|connexions externes)\b", norm_cmd):
            return {
                "route": "integrations_open",
                "answer": "J'ouvre le panneau des intégrations externes, monsieur ; seuls les services configurés dans config.json sont actifs.",
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "open_integrations"},
            }

        # 15. Desktop File Creation (DHAIBuilds: creates files on disk safely in ./workspace)
        m_file = re.search(
            r"(?:cree(?:r)?|ecris|create)\s+(?:un\s+|le\s+|a\s+)?(?:fichier|file)\s+([^\s:]+)(?:\s+(?:avec|contenant|with)\s+(.+))?$",
            raw,
            flags=re.IGNORECASE,
        )
        if m_file:
            fname = m_file.group(1)
            fcontent = (m_file.group(2) or "").strip()
            res = desktop_tools.create_workspace_file(fname, fcontent)
            return {
                "route": "desktop_file",
                "answer": res["reply"],
                "nodes": [],
                "camera_action": "none",
                "file_receipt": res,
            }

        # 15b. Full Windows PC Control (Volume, Media, Desktop, Screenshots, Keyboard, File Search, Close App, Approved PowerShell)
        if re.search(r"\b(monte(?:r)? le volume|augmente(?:r)? le volume|volume plus fort|volume up|increase volume)\b", norm_cmd):
            res = desktop_tools.control_system_media("vol_up")
            return {"route": "pc_media", "answer": res["reply"], "nodes": [], "camera_action": "none", "receipt": res}
        if re.search(r"\b(baisse(?:r)? le volume|diminue(?:r)? le volume|volume moins fort|volume down|decrease volume)\b", norm_cmd):
            res = desktop_tools.control_system_media("vol_down")
            return {"route": "pc_media", "answer": res["reply"], "nodes": [], "camera_action": "none", "receipt": res}
        if re.search(r"\b(coupe(?:r)? le son|remets? le son|mode muet|mute|unmute)\b", norm_cmd):
            res = desktop_tools.control_system_media("vol_mute")
            return {"route": "pc_media", "answer": res["reply"], "nodes": [], "camera_action": "none", "receipt": res}
        if re.search(r"\b(play musique|pause musique|mets? la musique en pause|reprends? la musique|play pause)\b", norm_cmd):
            res = desktop_tools.control_system_media("media_play_pause")
            return {"route": "pc_media", "answer": res["reply"], "nodes": [], "camera_action": "none", "receipt": res}
        if re.search(r"\b(piste suivante|musique suivante|chanson suivante|next track)\b", norm_cmd):
            res = desktop_tools.control_system_media("media_next")
            return {"route": "pc_media", "answer": res["reply"], "nodes": [], "camera_action": "none", "receipt": res}
        if re.search(r"\b(piste precedente|musique precedente|chanson precedente|previous track)\b", norm_cmd):
            res = desktop_tools.control_system_media("media_prev")
            return {"route": "pc_media", "answer": res["reply"], "nodes": [], "camera_action": "none", "receipt": res}
        if re.search(r"\b(affiche(?:r)? le bureau|montre(?:r)? le bureau|minimise(?:r)? tout|show desktop)\b", norm_cmd):
            res = desktop_tools.control_system_media("show_desktop")
            return {"route": "pc_desktop", "answer": res["reply"], "nodes": [], "camera_action": "none", "receipt": res}
        if re.search(r"\b(verrouille(?:r)? le pc|verrouille(?:r)? l['’\s]ordinateur|verrouille(?:r)? windows|lock pc|lock screen)\b", norm_cmd):
            res = desktop_tools.control_system_media("lock_pc")
            return {"route": "pc_lock", "answer": res["reply"], "nodes": [], "camera_action": "none", "receipt": res}
        if re.search(r"\b(capture d['’\s]?ecran|prends? une capture|fais? une capture|screenshot|take a screenshot)\b", norm_cmd):
            res = hands.take_screenshot()
            return {"route": "pc_screenshot", "answer": res["reply"], "nodes": [], "camera_action": "none", "receipt": res}

        # Keyboard shortcuts & scroll (hands.py)
        if re.search(r"\b(ferme(?:r)? l['’\s]onglet|close tab|ctrl ?w)\b", norm_cmd):
            res = hands.press_hotkey(["ctrl", "w"])
            return {"route": "pc_hotkey", "answer": res["reply"], "nodes": [], "camera_action": "none", "receipt": res}
        if re.search(r"\b(nouvel onglet|ouvre un onglet|new tab|ctrl ?t)\b", norm_cmd):
            res = hands.press_hotkey(["ctrl", "t"])
            return {"route": "pc_hotkey", "answer": res["reply"], "nodes": [], "camera_action": "none", "receipt": res}
        if re.search(r"\b(change de fenetre|fenetre suivante|alt ?tab|switch window)\b", norm_cmd):
            res = hands.press_hotkey(["alt", "tab"])
            return {"route": "pc_hotkey", "answer": res["reply"], "nodes": [], "camera_action": "none", "receipt": res}
        if re.search(r"^(?:copie|copier|ctrl ?c)$", norm_cmd):
            res = hands.press_hotkey(["ctrl", "c"])
            return {"route": "pc_hotkey", "answer": res["reply"], "nodes": [], "camera_action": "none", "receipt": res}
        if re.search(r"^(?:colle|coller|ctrl ?v)$", norm_cmd):
            res = hands.press_hotkey(["ctrl", "v"])
            return {"route": "pc_hotkey", "answer": res["reply"], "nodes": [], "camera_action": "none", "receipt": res}
        if re.search(r"^(?:annule|ctrl ?z)$", norm_cmd):
            res = hands.press_hotkey(["ctrl", "z"])
            return {"route": "pc_hotkey", "answer": res["reply"], "nodes": [], "camera_action": "none", "receipt": res}
        if re.search(r"^(?:sauvegarde|enregistre|ctrl ?s)$", norm_cmd):
            res = hands.press_hotkey(["ctrl", "s"])
            return {"route": "pc_hotkey", "answer": res["reply"], "nodes": [], "camera_action": "none", "receipt": res}
        if re.search(r"\b(tout selectionner|selectionne tout|select all|ctrl ?a)\b", norm_cmd):
            res = hands.press_hotkey(["ctrl", "a"])
            return {"route": "pc_hotkey", "answer": res["reply"], "nodes": [], "camera_action": "none", "receipt": res}
        if re.search(r"\b(appuie sur entree|touche entree|press enter)\b", norm_cmd):
            res = hands.press_hotkey(["enter"])
            return {"route": "pc_hotkey", "answer": res["reply"], "nodes": [], "camera_action": "none", "receipt": res}
        if re.search(r"\b(appuie sur echap|touche echap|press escape)\b", norm_cmd):
            res = hands.press_hotkey(["esc"])
            return {"route": "pc_hotkey", "answer": res["reply"], "nodes": [], "camera_action": "none", "receipt": res}
        if re.search(r"\b(descends? la page|defiler? vers le bas|scroll down)\b", norm_cmd):
            res = hands.scroll_screen("down", 6)
            return {"route": "pc_scroll", "answer": res["reply"], "nodes": [], "camera_action": "none", "receipt": res}
        if re.search(r"\b(remonte(?:r)? la page|monte(?:r)? la page|defiler? vers le haut|scroll up)\b", norm_cmd):
            res = hands.scroll_screen("up", 6)
            return {"route": "pc_scroll", "answer": res["reply"], "nodes": [], "camera_action": "none", "receipt": res}

        raw_no_wake = re.sub(r"^(?:hey\s+|eh\s+|dis\s+|ok\s+)?(?:pytt|pit|pitt|pite|pyt)[\s,!?.:-]+", "", raw, flags=re.IGNORECASE).strip()

        # Wait / Pause step inside multi-step chains ("attends 2 secondes")
        m_wait = re.match(r"^(?:attends|attendre|patiente(?:r)?|pause|wait)\s+(\d+(?:[.,]\d+)?)\s*(?:secondes?|sec|s)?\b", norm_cmd)
        if m_wait:
            secs = max(0.2, min(10.0, float(m_wait.group(1).replace(",", "."))))
            time.sleep(secs)
            return {"route": "pc_wait", "answer": f"Pause de {secs:g} s effectuée.", "nodes": [], "camera_action": "none"}

        # Emergency stop for Vision Mouse Agent
        if re.search(r"\b(arrete(?:r)? l['’\s]agent|stop(?:pe)? l['’\s]agent|arrete(?:r)? la souris|stop souris)\b", norm_cmd):
            res = computer_use.AGENT.stop()
            return {"route": "computer_use_stop", "answer": res["reply"], "nodes": [], "camera_action": "none"}

        # Direct Vision + Mouse Computer-Use route ("clique sur ...", "pilote l'écran pour ...")
        m_cu = re.match(
            r"^(?:(?:peux[- ]tu|tu peux|va)\s+)?(?:clique(?:r)?\s+sur|double[- ]clique(?:r)?\s+sur|clic\s+droit\s+sur|pilote(?:r)?\s+l['’\s]ecran\s+pour|fais\s+a\s+l['’\s]ecran)\s+(.+)$",
            raw_no_wake,
            flags=re.IGNORECASE,
        )
        if m_cu:
            res = computer_use.AGENT.run_task(
                raw_no_wake,
                self.config,
                max_steps=5,
                offline_mode=(self.active_brain_key == "local"),
            )
            return {
                "route": "computer_use",
                "answer": res["reply"],
                "nodes": [],
                "sources": [{"kind": "pc", "label": "Agent Souris + Vision"}],
                "camera_action": "none",
                "receipt": res,
            }

        # Screen Vision ("qu'y a-t-il sur mon écran", "décris mon écran", "lis ce qu'il y a à l'écran")
        if re.search(
            r"\b(qu['’]?y a[- ]t[- ]il sur mon ecran|que vois[- ]tu sur mon ecran|decris mon ecran|regarde mon ecran|analyse mon ecran|lis (?:ce qu['’\s]il y a a )?l['’\s]ecran|what is on my screen|describe my screen)\b",
            norm_cmd,
        ):
            res = self.analyze_screen_vision(raw_no_wake)
            return {"route": "pc_vision", "answer": res["reply"], "nodes": [], "camera_action": "none", "receipt": res}

        # Ask / submit text in active window (e.g., "Ouvre ChatGPT puis demande-lui ...")
        m_ask_win = re.match(
            r"^(?:demande[- ]lui|pose[- ]lui(?:\s+la\s+question)?)\s*:?\s*(.+)$",
            raw_no_wake,
            flags=re.IGNORECASE,
        )
        if m_ask_win:
            prompt_txt = m_ask_win.group(1).strip()
            r1 = hands.type_text(prompt_txt)
            time.sleep(0.25)
            r2 = hands.press_hotkey(["enter"])
            return {
                "route": "pc_type_submit",
                "answer": f"J'ai saisi « {prompt_txt[:60]} » et validé avec Entrée, monsieur.",
                "nodes": [],
                "camera_action": "none",
                "receipt": {"type": r1, "enter": r2},
            }

        m_type = re.match(r"^(?:tape|taper|ecris|écris|saisis|type)\s+(.+)$", raw_no_wake, flags=re.IGNORECASE)
        if m_type:
            res = hands.type_text(m_type.group(1).strip())
            return {"route": "pc_type", "answer": res["reply"], "nodes": [], "camera_action": "none", "receipt": res}

        # File search on PC
        m_find = re.match(
            r"^(?:trouve|trouver|cherche|chercher|recherche|localise|find)\s+(?:le\s+|un\s+|mes\s+|des\s+)?(?:fichiers?|file)\s+(.+)$",
            raw_no_wake,
            flags=re.IGNORECASE,
        )
        if m_find:
            fq = re.sub(r"\s+(?:sur\s+(?:mon|le)\s+pc|sur\s+l['’]ordinateur|on\s+my\s+pc)\s*[?!.]*$", "", m_find.group(1), flags=re.IGNORECASE).strip(" ?!.")
            res = desktop_tools.search_files_on_pc(fq)
            return {"route": "pc_search_files", "answer": res["reply"], "nodes": [], "camera_action": "none", "receipt": res}

        # Close running Windows application
        m_close = re.match(r"^(?:(?:peux[- ]tu|tu peux)\s+)?(?:ferme|fermer|quitte|quitter|close|quit)\s+(.+)$", norm_cmd)
        if m_close:
            target_app = re.sub(r"\b(s'il te plait|sil te plait|stp|svp|please|merci)\b", "", m_close.group(1)).strip(" ?!.")
            res = desktop_tools.close_running_app(target_app)
            return {"route": "pc_close_app", "answer": res["reply"], "nodes": [], "camera_action": "none", "receipt": res}

        # Arbitrary PowerShell / PC command (ALWAYS queued behind explicit user Approval Banner!)
        m_ps = re.match(
            r"^(?:(?:execute|exécute|lance|run)\s+(?:sur\s+le\s+pc|la\s+commande(?:\s+pc)?|une\s+commande(?:\s+pc)?|powershell)|commande\s+pc)[\s:]+(.+)$",
            raw_no_wake,
            flags=re.IGNORECASE,
        )
        if m_ps:
            res = upgrades.propose_pc_command(m_ps.group(1).strip())
            return {
                "route": "pc_command_propose",
                "answer": res["reply"],
                "nodes": [],
                "camera_action": "none",
                "ui_action": {"type": "upgrades_update", "upgrades": res["upgrades_state"]},
            }

        # 16. Universal Windows Application, Store/UWP (ChatGPT, Claude, WhatsApp), Folder & Web Launcher
        # Also supports browser-first syntax: "dans microsoft edge ouvre facebook"
        m_browser_first = re.match(
            r"^(?:dans|sur|avec|via)\s+(?:le\s+navigateur\s+)?(microsoft\s+edge|msedge|edge|google\s+chrome|chrome|mozilla\s+firefox|firefox|brave(?:\s+browser)?)\s+(?:ouvre(?:[- ]moi)?|ouvrir|lance(?:[- ]moi)?|lancer|va sur)\s+(.+)$",
            norm_cmd,
        )
        if m_browser_first:
            cand_bf = f"{m_browser_first.group(2).strip(' ?!.')} dans {m_browser_first.group(1).strip()}"
            app_id, _spec = desktop_tools.resolve_app(cand_bf)
            if app_id is not None:
                res = desktop_tools.launch_app(cand_bf)
                return {
                    "route": "desktop_launch",
                    "answer": res["reply"],
                    "nodes": [],
                    "camera_action": "none",
                    "launch_receipt": res,
                }

        m_app = re.search(
            r"^(?:(?:peux[- ]tu|tu peux|est[- ]ce que tu peux|pourrais[- ]tu|je veux|j['’]?aimerais|veuillez|va|vas[- ]y)\s+)?(?:me\s+|m['’])?(?:ouvre(?:[- ]moi)?|ouvrir|lance(?:[- ]moi)?|lancer|demarre(?:[- ]moi)?|demarrer|mets(?:[- ]moi)?|mettre|va sur|aller sur|open|launch|start)\s+(.+)$",
            norm_cmd,
        )
        if m_app:
            candidate = re.sub(r"\b(s'il te plait|sil te plait|stp|svp|please|merci)\b", "", m_app.group(1)).strip(" ?!.")
            app_id, _spec = desktop_tools.resolve_app(candidate)
            if app_id is not None:
                res = desktop_tools.launch_app(candidate)
                return {
                    "route": "desktop_launch",
                    "answer": res["reply"],
                    "nodes": [],
                    "camera_action": "none",
                    "launch_receipt": res,
                }

        return None

    def execute_control_tag(self, raw_answer: str, original_question: str = "") -> tuple[str, str | None]:
        """If the brain emitted a square-bracket control or PC-action tag, execute it and return a real receipt."""
        # 1. LLM-driven PC action tags (handles natural phrasing & slight Whisper typos gracefully!)
        m_launch = re.search(r"\[LAUNCH:([^\]]+)\]", raw_answer, flags=re.IGNORECASE)
        if m_launch:
            target = m_launch.group(1).strip()
            res = desktop_tools.launch_app(target)
            return str(res.get("reply") or f"{target} ouvert, monsieur."), "LAUNCH"

        m_close = re.search(r"\[CLOSE:([^\]]+)\]", raw_answer, flags=re.IGNORECASE)
        if m_close:
            target = m_close.group(1).strip()
            res = desktop_tools.close_running_app(target)
            return str(res.get("reply") or f"{target} fermé, monsieur."), "CLOSE"

        m_media = re.search(r"\[MEDIA:([^\]]+)\]", raw_answer, flags=re.IGNORECASE)
        if m_media:
            act = m_media.group(1).strip().lower()
            res = desktop_tools.control_system_media(act)
            return str(res.get("reply") or "Action système effectuée, monsieur."), "MEDIA"

        m_search = re.search(r"\[SEARCH_PC:([^\]]+)\]", raw_answer, flags=re.IGNORECASE)
        if m_search:
            q_file = m_search.group(1).strip()
            res = desktop_tools.search_files_on_pc(q_file)
            return str(res.get("reply") or "Recherche terminée, monsieur."), "SEARCH_PC"

        if re.search(r"\[VISION\]", raw_answer, flags=re.IGNORECASE):
            res = self.analyze_screen_vision(original_question or "Décris brièvement ce qui est affiché à l'écran en français.")
            return str(res.get("reply") or "Analyse de l'écran terminée, monsieur."), "VISION"

        m = re.search(r"\[(COUNT|OFFLINE|NOTES|CLOUD|NOTE_COUNT|BRAIN_STATUS|NEEDS_CLOUD)\]", raw_answer, flags=re.IGNORECASE)
        if not m:
            return raw_answer, None

        tag = m.group(1).upper()
        if tag in ("COUNT", "NOTES", "NOTE_COUNT"):
            with self.lock:
                n = sum(1 for x in self.graph["nodes"] if x.get("node_type", "note") == "note")
            return f"Votre galaxie compte exactement {n} documents indexés, monsieur, tous reliés au noyau central.", "COUNT"
        if tag == "BRAIN_STATUS":
            key, cfg = self.active_brain()
            machine = cfg.get("machine", "cet ordinateur")
            return f"Je fonctionne sur le cerveau « {key} » ({cfg['model']}), directement sur {machine}, monsieur.", "BRAIN_STATUS"
        if tag in ("OFFLINE", "CLOUD", "NEEDS_CLOUD"):
            if self.online_tools and original_question:
                try:
                    wres = web_tools.web_search(original_question)
                    if wres.get("ok") and wres.get("reply"):
                        return str(wres["reply"]), "WEB_SEARCH"
                except Exception:
                    pass
            return "Cette demande exige Internet, monsieur, et le mode hors-ligne est actuellement actif.", "OFFLINE"
        return raw_answer, None

    def _execute_native_tool(
        self,
        name: str,
        raw_args: str,
        used_indexes: list[int],
        sources: list[dict[str, Any]],
        ui_actions: list[dict[str, Any]],
        tool_receipts: list[dict[str, Any]],
        extra_payload: dict[str, Any],
        on_status: Any = None,
        on_narration: Any = None,
    ) -> str:
        """Execute a native function tool called by openai/gpt-oss-120b (or Groq/OpenAI) and return structured JSON."""
        try:
            args = json.loads(raw_args) if isinstance(raw_args, str) and raw_args.strip() else {}
            if not isinstance(args, dict):
                args = {}
        except Exception:
            args = {}

        def _rec(ok_flag: bool, reply_txt: str = "", err_txt: str = "") -> None:
            tool_receipts.append({"tool": name, "ok": bool(ok_flag), "reply": reply_txt, "error": err_txt})

        if name == "launch_pc_app":
            target = str(args.get("target") or "").strip()
            browser = str(args.get("browser") or "").strip() or None
            incognito = bool(args.get("incognito", False))
            res = desktop_tools.launch_app(target, browser=browser, incognito=incognito)
            _rec(bool(res.get("ok")), str(res.get("reply", "")), str(res.get("error", "")))
            sources.append({"kind": "pc", "label": f"Lancement : {res.get('app') or target}"})
            return json.dumps({
                "ok": bool(res.get("ok")),
                "reply": res.get("reply", ""),
                "app": res.get("app", target),
                "browser": res.get("browser"),
                "incognito": bool(res.get("incognito")),
            }, ensure_ascii=False)

        if name == "close_pc_app":
            target = str(args.get("target") or "").strip()
            res = desktop_tools.close_running_app(target)
            _rec(bool(res.get("ok")), str(res.get("reply", "")), str(res.get("error", "")))
            sources.append({"kind": "pc", "label": f"Fermeture : {target}"})
            return json.dumps({"ok": bool(res.get("ok")), "reply": res.get("reply", "")}, ensure_ascii=False)

        if name == "search_pc_files":
            q = str(args.get("query") or "").strip()
            res = desktop_tools.search_files_on_pc(q, max_results=10)
            _rec(bool(res.get("ok")), str(res.get("reply", "")))
            sources.append({"kind": "file", "label": f"Fichiers C:/D: « {q} »"})
            return json.dumps({"ok": bool(res.get("ok")), "files": res.get("files", [])[:8], "reply": res.get("reply", "")}, ensure_ascii=False)

        if name == "read_pc_file":
            q = str(args.get("query") or "").strip()
            ex = desktop_tools.read_pc_file_excerpts(q, max_files=3, max_chars_per_file=1400)
            _rec(bool(ex.get("ok")))
            for f in (ex.get("files") or []):
                sources.append({"kind": "file", "label": f["name"], "path": f["path"]})
            return json.dumps({"ok": bool(ex.get("ok")), "files": ex.get("files", [])}, ensure_ascii=False)

        if name == "search_galaxy_notes":
            q = str(args.get("query") or "").strip()
            ok_g, found = self.score_notes(q, top_k=5, force_recall=True)
            _rec(bool(ok_g))
            out_docs = []
            for _sc, m in found:
                nid = int(m["id"])
                if nid not in used_indexes:
                    used_indexes.append(nid)
                if not any(s.get("kind") == "note" and s.get("id") == nid for s in sources):
                    sources.append({"kind": "note", "id": nid, "label": m["label"]})
                out_docs.append({
                    "id": nid,
                    "label": m["label"],
                    "group": m["group"],
                    "excerpt": m["content"][:550],
                })
            return json.dumps({"ok": ok_g, "documents": out_docs}, ensure_ascii=False)

        if name == "analyze_screen":
            q = str(args.get("question") or "Décris brièvement ce qui est affiché à l'écran en français.").strip()
            res = self.analyze_screen_vision(q)
            _rec(bool(res.get("ok")), str(res.get("reply", "")), str(res.get("error", "")))
            sources.append({"kind": "pc", "label": "Vision écran"})
            return json.dumps({"ok": bool(res.get("ok")), "description": res.get("reply", "")}, ensure_ascii=False)

        if name == "control_screen_mouse":
            goal = str(args.get("goal") or "").strip()
            m_steps = max(1, min(8, int(args.get("max_steps") or 6)))
            res = computer_use.AGENT.run_task(
                goal,
                self.config,
                max_steps=m_steps,
                on_status=on_status,
                on_narration=on_narration,
                offline_mode=(self.active_brain_key == "local"),
            )
            _rec(bool(res.get("ok")), str(res.get("reply", "")), str(res.get("status", "")))
            sources.append({"kind": "pc", "label": "Agent Souris + Vision"})
            return json.dumps({
                "ok": bool(res.get("ok")),
                "status": res.get("status", ""),
                "steps_count": len(res.get("steps") or []),
                "reply": res.get("reply", ""),
            }, ensure_ascii=False)

        if name == "control_media":
            act = str(args.get("action") or "").strip().lower()
            res = desktop_tools.control_system_media(act)
            _rec(bool(res.get("ok")), str(res.get("reply", "")))
            sources.append({"kind": "pc", "label": f"Système : {act}"})
            return json.dumps({"ok": bool(res.get("ok")), "reply": res.get("reply", "")}, ensure_ascii=False)

        if name == "web_search":
            q = str(args.get("query") or "").strip()
            if not self.online_tools:
                _rec(False, "", "Mode hors-ligne actif (Web OFF).")
                return json.dumps({"ok": False, "error": "Mode hors-ligne actif (Web OFF)."}, ensure_ascii=False)
            wres = web_tools.web_search(q)
            _rec(bool(wres.get("ok")), str(wres.get("reply", "")))
            if wres.get("ok"):
                sources.append({"kind": "web", "label": f"Web : {q[:32]}"})
            return json.dumps({"ok": bool(wres.get("ok")), "reply": wres.get("reply", "")}, ensure_ascii=False)

        if name == "remember_user_fact":
            fact = str(args.get("fact") or "").strip()
            res = af.add_memory(fact)
            _rec(bool(res.get("ok")), str(res.get("reply", "")))
            ui_actions.append({"type": "features_sync"})
            return json.dumps({"ok": bool(res.get("ok")), "reply": res.get("reply", "")}, ensure_ascii=False)

        if name == "create_reminder":
            mins = max(0.5, min(1440.0, float(args.get("minutes") or 5)))
            txt = str(args.get("text") or "Rappel").strip()
            res = af.add_reminder_in(mins * 60.0, txt)
            _rec(bool(res.get("ok")), str(res.get("reply", "")))
            ui_actions.append({"type": "features_sync"})
            return json.dumps({"ok": bool(res.get("ok")), "reply": res.get("reply", "")}, ensure_ascii=False)

        if name == "control_gestures_holo":
            act = str(args.get("action") or "enable").strip().lower()
            if act == "enable":
                ui_actions.append({"type": "gestures", "enabled": True})
            elif act == "disable":
                ui_actions.append({"type": "gestures", "enabled": False})
            elif act == "ar_on":
                ui_actions.append({"type": "gestures_ar", "opacity": 0.45})
            elif act == "ar_off":
                ui_actions.append({"type": "gestures_ar", "opacity": 0})
            elif act == "effects_on":
                ui_actions.append({"type": "gestures_effects", "enabled": True})
            elif act == "effects_off":
                ui_actions.append({"type": "gestures_effects", "enabled": False})
            elif act == "tidy":
                ui_actions.append({"type": "tidy_cards"})
            _rec(True, f"Gestes Holo : {act}")
            return json.dumps({"ok": True, "action": act, "reply": f"Action gestuelle « {act} » appliquée, monsieur."}, ensure_ascii=False)

        if name == "manage_lesson":
            act = str(args.get("action") or "list").strip().lower()
            title = str(args.get("title") or "").strip()
            new_inp = str(args.get("new_input") or "").strip()
            if act == "start":
                res = lessons.RECORDER.start(title)
                ui_actions.append({"type": "lessons_update", "recording": res.get("status"), "lessons": lessons.list_lessons()})
            elif act == "stop":
                res = lessons.RECORDER.stop_and_save(self.config, offline_mode=(self.active_brain_key == "local"))
                ui_actions.append({"type": "lessons_update", "recording": lessons.RECORDER.status(), "lessons": res.get("lessons", [])})
            elif act == "replay":
                res = lessons.replay_lesson(
                    title, new_input=new_inp, config=self.config,
                    on_status=on_status, on_narration=on_narration,
                    offline_mode=(self.active_brain_key == "local"),
                )
                sources.append({"kind": "pc", "label": f"Leçon : {title}"})
            else:
                ls = lessons.list_lessons()
                res = {"ok": True, "lessons": [{"id": x["id"], "title": x["title"], "steps": x["steps_count"]} for x in ls]}
            _rec(bool(res.get("ok")), str(res.get("reply", "")))
            return json.dumps(res, ensure_ascii=False)

        _rec(False, "", f"Outil inconnu : {name}")
        return json.dumps({"ok": False, "error": f"Outil inconnu : {name}"}, ensure_ascii=False)

    def _maybe_summarize_history_async(self) -> None:
        """Fold older conversation turns into a concise rolling summary in background (0 ms turn overhead)."""
        if self.active_brain_key == "local":
            return
        if not self._summary_lock.acquire(blocking=False):
            return

        def _worker() -> None:
            try:
                prev_sum, chunk, new_cutoff = af.get_turns_needing_summary(keep_recent_msgs=12)
                if not chunk:
                    return
                key, bcfg = self.active_brain()
                if key == "local":
                    return
                transcript = "\n".join(f"{m['role']}: {m['content']}" for m in chunk)
                prompt = (
                    "Résume de façon ultra-concise (3 à 5 phrases factuelles en français) ce qui s'est dit "
                    "pour garder la continuité de la conversation (sujets, projets clients, décisions, préférences).\n"
                )
                if prev_sum:
                    prompt += f"\nRÉSUMÉ PRÉCÉDENT :\n{prev_sum}\n"
                prompt += f"\nNOUVEAUX ÉCHANGES À INTÉGRER :\n{transcript}"
                # Use fast 20B/active Groq model without tools
                sum_cfg = dict(bcfg)
                if "api.groq.com" in str(sum_cfg.get("base_url", "")).lower():
                    sum_cfg["model"] = "openai/gpt-oss-20b"
                txt, _ = call_brain(
                    sum_cfg,
                    [{"role": "user", "content": prompt}],
                    max_tokens=260,
                    timeout=20.0,
                )
                if txt:
                    af.update_active_conversation_summary(txt, new_cutoff)
            except Exception:
                pass
            finally:
                self._summary_lock.release()

        threading.Thread(target=_worker, name="pytt-summary", daemon=True).start()

    def handle_chat(self, question: str, on_token: Any = None, on_status: Any = None, on_narration: Any = None) -> dict[str, Any]:
        self.maybe_reload_config()
        t0 = time.perf_counter()
        raw_q = (question or "").strip()
        if not raw_q:
            return {"answer": "Je vous écoute, monsieur.", "nodes": [], "camera_action": "none", "seconds": 0.0}

        # 1. Speech-proof phonetic repair of client/project/folder names BEFORE routing & recall
        q, phonetic_corrections = self.phonetic.repair_query(raw_q)

        # If actively watching a "Regarde-moi faire" demo, allow natural voice annotations
        if lessons.RECORDER.recording and re.match(r"^(?:note|etape|étape|ici je|maintenant je|ensuite je)\b", reliability.normalize_plain(q)):
            lessons.RECORDER.add_note(q)
            return {
                "route": "lesson_note",
                "answer": f"Étape notée dans la démonstration « {lessons.RECORDER.title} », continuez monsieur.",
                "nodes": [],
                "camera_action": "none",
                "seconds": round(time.perf_counter() - t0, 3),
                "ui_action": {"type": "lessons_update", "recording": lessons.RECORDER.status(), "lessons": lessons.list_lessons()},
            }

        # Check fast-path voice/command routes BEFORE sending to the brain
        routed = self.match_route(q)
        if routed is not None:
            routed["seconds"] = round(time.perf_counter() - t0, 3)
            key, cfg = self.active_brain()
            routed.setdefault("brain_key", key)
            routed.setdefault("model", cfg["model"])
            if phonetic_corrections:
                routed["phonetic_corrections"] = phonetic_corrections
            rname = str(routed.get("route") or "fast")
            if not rname.startswith("action_log"):
                r_rec = routed.get("launch_receipt") or routed.get("receipt") or {}
                r_ok = bool(r_rec.get("ok", True)) if isinstance(r_rec, dict) else True
                action_log.record_turn(
                    raw_question=raw_q,
                    repaired_question=q,
                    phonetic_corrections=phonetic_corrections,
                    route=f"fast:{rname}",
                    brain=f"{key}:{cfg['model']}",
                    tools=[{"name": rname, "ok": r_ok, "target": r_rec.get("target", "") if isinstance(r_rec, dict) else ""}] if r_rec else [],
                    judge_verdict=(routed.get("judge") or {}).get("verdict", "pass"),
                    judge_reason=(routed.get("judge") or {}).get("reason", ""),
                    seconds=routed["seconds"],
                    answer=str(routed.get("answer") or ""),
                    ok=r_ok,
                )
            return routed

        # 2. One-turn delivery modifier detection ("sans filtre", "version avocat", "en un titre"...)
        tone_mod = reliability.detect_one_turn_modifier(raw_q)

        # Decide whether this question is about notes via Hybrid Semantic TF-IDF Retriever
        is_note_q, matches = self.score_notes(q, top_k=6)
        used_indexes: list[int] = [int(m["id"]) for (_, m) in matches] if is_note_q else []

        key, brain_cfg = self.active_brain()
        base_url_low = str(brain_cfg.get("base_url", "")).lower()
        native_tools_ok = (key in ("groq", "openai")) and ("anthropic.com" not in base_url_low)

        today = datetime.date.today().isoformat()
        prof_budget = 1400 if key == "local" else 4200
        _, matched_profile_titles = af.retrieve_profile_context(q, max_chars=prof_budget)
        messages: list[dict[str, Any]] = [
            {
                "role": "system",
                "content": af.build_dynamic_system_prompt(
                    native_tools_enabled=native_tools_ok,
                    question=q,
                    profile_budget=prof_budget,
                ),
            }
        ]
        messages.extend(af.get_llm_history(max_pairs=8))

        sources: list[dict[str, Any]] = []
        if matched_profile_titles:
            sources.append({"kind": "memory", "label": "Dossier perso"})
        mod_prefix = f"{tone_mod['instruction']}\n\n" if tone_mod else ""
        if matches:
            per_note_limit = 520 if len(matches) <= 3 else 340
            context_blocks = []
            for _score, meta in matches:
                body = meta["content"].strip()
                if len(body) > per_note_limit:
                    body = body[:per_note_limit].rsplit(" ", 1)[0] + "…"
                context_blocks.append(f"### [{meta['id']}] {meta['label']} ({meta['group']})\n{body}")
                sources.append({"kind": "note", "id": int(meta["id"]), "label": meta["label"]})
            notes_section = "\n\n".join(context_blocks)
            user_prompt = (
                f"{mod_prefix}Date du jour : {today}\n\n"
                f"NOTES PERTINENTES :\n{notes_section}\n\n"
                f"QUESTION : {q}"
            )
        else:
            user_prompt = f"{mod_prefix}Date : {today}\nQUESTION : {q}"

        messages.append({"role": "user", "content": user_prompt})

        ui_actions: list[dict[str, Any]] = []
        tools_used: list[str] = []
        tool_receipts: list[dict[str, Any]] = []
        extra_payload: dict[str, Any] = {}
        answer = ""
        meta: dict[str, Any] = {}
        used_model = brain_cfg["model"]

        def _invoke_once(allow_tools: bool) -> tuple[str, dict[str, Any]]:
            nonlocal key, brain_cfg, used_model
            t_param = PYTT_NATIVE_TOOLS if (allow_tools and native_tools_ok) else None
            try:
                if on_token is not None:
                    txt, m = stream_openai_chat(brain_cfg, messages, on_token=on_token, max_tokens=800, tools=t_param)
                else:
                    txt, m = call_brain(brain_cfg, messages, max_tokens=700, tools=t_param)
                used_model = str(m.get("used_model") or brain_cfg["model"])
                return txt, m
            except Exception:
                if key != "local" and "local" in self.config.get("brains", {}):
                    key = "local"
                    brain_cfg = dict(self.config["brains"]["local"])
                    used_model = brain_cfg["model"]
                    txt, m = call_brain(brain_cfg, messages, max_tokens=600, tools=None)
                    if txt and on_token is not None:
                        on_token(txt)
                    return txt, m
                raise

        # Native multi-step tool loop (up to 3 tool rounds when gpt-oss-120b invokes tools!)
        max_rounds = 3 if native_tools_ok else 1
        for round_idx in range(max_rounds):
            allow_t = native_tools_ok and (round_idx < max_rounds - 1)
            answer, meta = _invoke_once(allow_tools=allow_t)
            tcalls = meta.get("tool_calls") or []
            # Recover text-embedded <tool_call><function=...> if the LLM leaked XML instead of JSON tool_calls
            if not tcalls and allow_t and answer:
                tcalls = extract_text_tool_calls(answer)
            if not tcalls:
                break
            clean_assistant_pre = sanitize_visible_answer(answer) or None
            messages.append({
                "role": "assistant",
                "content": clean_assistant_pre,
                "tool_calls": tcalls,
            })
            for tc in tcalls:
                fn_obj = tc.get("function") or {}
                fn_name = str(fn_obj.get("name") or "")
                fn_args = str(fn_obj.get("arguments") or "{}")
                tools_used.append(fn_name)
                if on_status:
                    on_status(f"Action : {fn_name}…")
                tool_out = self._execute_native_tool(
                    fn_name, fn_args, used_indexes, sources, ui_actions,
                    tool_receipts, extra_payload, on_status=on_status, on_narration=on_narration,
                )
                messages.append({
                    "role": "tool",
                    "tool_call_id": str(tc.get("id") or f"call_{round_idx}"),
                    "name": fn_name,
                    "content": tool_out,
                })

        answer, tag_used = self.execute_control_tag(answer, original_question=q)
        answer = sanitize_visible_answer(answer)
        if not answer:
            answer = _summarize_tool_receipts(tool_receipts)

        # 3. THE JUDGE — Post-generation action-claim verification (blocks hallucinated receipts!)
        if tag_used:
            tool_receipts.append({"tool": f"tag:{tag_used}", "ok": True})
        judge_verdict = reliability.judge_answer(q, answer, tools_used=tools_used, tool_receipts=tool_receipts)
        if judge_verdict.get("verdict") == "blocked":
            answer = judge_verdict["answer"]

        if not used_indexes:
            camera_action = "none"
        elif len(used_indexes) >= 4:
            camera_action = "cluster"
        else:
            camera_action = "focus"

        if tag_used == "WEB_SEARCH":
            sources = [{"kind": "web", "label": "Recherche Web"}]
        elif not sources:
            sources = [{"kind": "general", "label": f"Cerveau {key} ({used_model})"}]

        # Persist conversation turn cleanly + schedule background rolling summary
        af.append_conversation_turn(
            q,
            answer,
            llm_assistant_text=f"[{tag_used}]" if tag_used else answer,
            sources=sources,
        )
        self._maybe_summarize_history_async()

        elapsed = round(time.perf_counter() - t0, 3)
        action_log.record_turn(
            raw_question=raw_q,
            repaired_question=q,
            phonetic_corrections=phonetic_corrections,
            tone_modifier=(tone_mod["id"] if tone_mod else ""),
            route=f"llm:{key}",
            brain=f"{key}:{used_model}",
            tools=[{"name": r.get("tool"), "ok": r.get("ok"), "error": r.get("error", "")} for r in tool_receipts],
            judge_verdict=str(judge_verdict.get("verdict") or "pass"),
            judge_reason=str(judge_verdict.get("reason") or ""),
            seconds=elapsed,
            answer=answer,
            ok=(judge_verdict.get("verdict") != "blocked"),
        )
        payload: dict[str, Any] = {
            "answer": answer,
            "nodes": used_indexes,
            "sources": sources,
            "camera_action": camera_action,
            "brain_key": key,
            "model": used_model,
            "control_tag": tag_used,
            "tools_used": tools_used,
            "seconds": elapsed,
            "usage": meta.get("usage", {}),
        }
        if phonetic_corrections:
            payload["phonetic_corrections"] = phonetic_corrections
        if tone_mod:
            payload["tone_modifier"] = {"id": tone_mod["id"], "label": tone_mod["label"]}
        if judge_verdict.get("verdict") == "blocked":
            payload["judge"] = judge_verdict
        if ui_actions:
            payload["ui_actions"] = ui_actions
            payload["ui_action"] = ui_actions[-1]
        return payload

    def status_payload(self) -> dict[str, Any]:
        self.maybe_reload_config()
        key, cfg = self.active_brain()
        voice_status = self.voice_bay.status() if self.voice_bay else {"available": False}
        hear_status = self.hearing_bay.status() if self.hearing_bay else {"available": False}
        if self.voice_mode == "fish" and voice_status.get("fish_audio_configured"):
            active_voice = f"fish:{getattr(self.voice_bay, 'fish_model', 's3-pro')}"
        elif self.voice_mode == "local" and voice_status.get("available"):
            active_voice = (
                f"local:{voice_status.get('profile', 'Pytt')}"
                if voice_status.get("voicestudio_available")
                else f"local:{voice_status.get('piper_voice', 'piper-tom')}"
            )
        else:
            active_voice = "browser"
        with self.lock:
            note_count = len(self.graph["nodes"])
            link_count = len(self.graph["links"])
            graph_version = self.graph_version
        return {
            "brain_key": key,
            "model": cfg["model"],
            "machine": cfg.get("machine", "cet ordinateur"),
            "boot_brain": self.config.get("boot_brain", "local"),
            "available_brains": list(self.config["brains"].keys()),
            "voice_mode": self.voice_mode,
            "active_voice": active_voice,
            "voice": voice_status,
            "hearing": hear_status,
            "note_count": note_count,
            "link_count": link_count,
            "graph_version": graph_version,
            "notes_dir": self._notes_dir_display(),
            "notes_dirs": [str(p) for p in self.notes_dirs],
            "autostart": desktop_tools.get_windows_autostart_status(),
            "habits": desktop_tools.habits_payload(),
            "upgrades": upgrades.public_state(),
            "integrations": integrations.integrations_status(self.config),
            "installed_apps": desktop_tools.list_installed_apps(),
            "online_tools": self.online_tools,
            "system": desktop_tools.get_system_stats(),
            "prefs": af.load_prefs(),
            "memories": af.load_memories(),
            "user_profile": af.get_user_profile_meta(),
            "conversations": af.list_conversations_summary(),
            "reminders": af.active_reminders(),
            "lessons": lessons.list_lessons(),
            "lesson_recording": lessons.RECORDER.status(),
            "agent": computer_use.AGENT.status(),
            "action_log": action_log.read_recent(limit=10),
        }


STATE: JarvisState | None = None


class JarvisHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        # Compact console log
        sys.stderr.write(f"[http] {self.address_string()} - {format % args}\n")

    def _send_json(self, status: int, payload: dict[str, Any], extra_headers: dict[str, str] | None = None) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def _send_bytes(
        self,
        status: int,
        data: bytes,
        content_type: str,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _read_body(self, max_bytes: int = 20 * 1024 * 1024) -> bytes:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length < 0 or length > max_bytes:
            raise ValueError("Payload size out of bounds")
        return self.rfile.read(length) if length > 0 else b""

    def _read_json(self) -> dict[str, Any]:
        raw = self._read_body()
        if not raw:
            return {}
        return json.loads(raw.decode("utf-8"))

    def _serve_viewer_file(self, url_path: str) -> None:
        # Strict containment inside viewer/ — NEVER serve config.json or anything outside viewer/
        decoded = urllib.parse.unquote(url_path)
        if decoded in ("", "/"):
            decoded = "/index.html"
        if "\x00" in decoded or "\\" in decoded:
            self._send_json(403, {"error": "Forbidden path"})
            return

        rel = decoded.lstrip("/")
        if rel.lower() == "config.json" or ".." in Path(rel).parts:
            self._send_json(403, {"error": "Forbidden"})
            return

        target = (VIEWER_DIR / rel).resolve()
        try:
            target.relative_to(VIEWER_DIR)
        except ValueError:
            self._send_json(403, {"error": "Forbidden"})
            return

        if not target.exists() or not target.is_file():
            self._send_json(404, {"error": "Not found"})
            return

        ctype, _ = mimetypes.guess_type(str(target))
        if target.suffix in (".js", ".mjs"):
            ctype = "application/javascript; charset=utf-8"
        elif target.suffix == ".wasm":
            ctype = "application/wasm"
        elif target.suffix == ".glb":
            ctype = "model/gltf-binary"
        elif target.suffix == ".html":
            ctype = "text/html; charset=utf-8"
        elif target.suffix == ".css":
            ctype = "text/css; charset=utf-8"
        elif not ctype:
            ctype = "application/octet-stream"

        data = target.read_bytes()
        self._send_bytes(200, data, ctype)

    def do_GET(self) -> None:
        assert STATE is not None
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/health" or path == "/status":
            self._send_json(200, STATE.status_payload())
            return

        if path == "/brain/loaded":
            target = (qs.get("target") or [STATE.active_brain_key])[0]
            cfg = STATE.config["brains"].get(target)
            if not cfg:
                self._send_json(404, {"error": "Unknown brain", "loaded": False})
                return
            loaded = STATE.is_ollama_model_loaded(cfg)
            self._send_json(200, {"target": target, "model": cfg["model"], "loaded": loaded})
            return

        if path == "/drill/connections":
            self._send_json(200, netwatch.get_connections_snapshot())
            return

        if path == "/prompt/stats":
            words = len(SYSTEM_PERSONA.split())
            approx_tokens = round(words * 1.35)
            self._send_json(200, {
                "words": words,
                "chars": len(SYSTEM_PERSONA),
                "approx_tokens": approx_tokens,
            })
            return

        if path == "/habits":
            self._send_json(200, desktop_tools.habits_payload())
            return

        if path == "/upgrades":
            self._send_json(200, upgrades.public_state())
            return

        if path == "/system/stats":
            stats = desktop_tools.get_system_stats()
            stats["graph_version"] = STATE.graph_version
            stats["autostart"] = desktop_tools.get_windows_autostart_status()["enabled"]
            self._send_json(200, stats)
            return

        if path == "/system/autostart":
            self._send_json(200, desktop_tools.get_windows_autostart_status())
            return

        if path == "/notes/graph":
            with STATE.lock:
                self._send_json(200, {
                    "ok": True,
                    "version": STATE.graph_version,
                    "notes_dir": STATE._notes_dir_display(),
                    "graph": {"nodes": list(STATE.graph["nodes"]), "links": list(STATE.graph["links"])},
                })
            return

        if path == "/workspace/files":
            self._send_json(200, {"files": desktop_tools.list_workspace_files()})
            return

        if path == "/integrations/status":
            self._send_json(200, integrations.integrations_status(STATE.config))
            return

        if path == "/features/state":
            self._send_json(200, {
                "prefs": af.load_prefs(),
                "memories": af.load_memories(),
                "user_profile": af.get_user_profile_meta(),
                "conversations": af.list_conversations_summary(),
                "active_conversation": af.get_active_conversation(),
                "reminders": af.active_reminders(),
            })
            return

        if path == "/profile/file":
            self._send_json(200, {
                "ok": True,
                "meta": af.get_user_profile_meta(),
                "content": af.load_user_profile(),
            })
            return

        if path == "/reminders/due":
            self._send_json(200, {
                "due": af.pop_due_reminders(),
                "active": af.active_reminders(),
            })
            return

        if path == "/agent/status":
            self._send_json(200, computer_use.AGENT.status())
            return

        if path == "/lessons":
            self._send_json(200, {
                "ok": True,
                "lessons": lessons.list_lessons(),
                "recording": lessons.RECORDER.status(),
            })
            return

        if path == "/actions/log":
            lim = max(1, min(50, int((qs.get("limit") or ["15"])[0])))
            self._send_json(200, {"ok": True, "entries": action_log.read_recent(limit=lim)})
            return

        if path == "/desktop/apps":
            self._send_json(200, {"apps": desktop_tools.list_installed_apps()})
            return

        if path == "/map/lookup":
            q = (qs.get("q") or ["monde"])[0]
            online = (qs.get("online") or ["0"])[0] == "1"
            place = desktop_tools.lookup_place(q)
            if not place.get("exact") and (online or STATE.online_tools):
                geo = web_tools.geocode_place_online(q)
                if geo:
                    place = geo
            self._send_json(200, place)
            return

        m_tile = re.match(r"^/map/tile/(\d+)/(\d+)/(\d+)\.png$", path)
        if m_tile:
            try:
                z, x, y = int(m_tile.group(1)), int(m_tile.group(2)), int(m_tile.group(3))
                png = web_tools.fetch_osm_tile(z, x, y)
                self._send_bytes(200, png, "image/png")
            except Exception as exc:
                self._send_json(502, {"error": str(exc)})
            return

        if path == "/graph-data.js" and GRAPH_DATA_PATH.exists():
            self._send_bytes(200, GRAPH_DATA_PATH.read_bytes(), "application/javascript; charset=utf-8")
            return

        if path == "/favicon.ico":
            ico = VIEWER_DIR / "pytt.ico"
            if ico.exists():
                self._send_bytes(200, ico.read_bytes(), "image/x-icon")
                return

        self._serve_viewer_file(path)

    def do_POST(self) -> None:
        assert STATE is not None
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/chat":
            try:
                body = self._read_json()
                question = str(body.get("question") or body.get("message") or body.get("text") or "")
                result = STATE.handle_chat(question)
                self._send_json(200, result)
            except Exception as exc:
                self._send_json(500, {"error": str(exc), "answer": f"Erreur du cerveau local : {exc}", "nodes": []})
            return

        if path == "/chat/stream":
            try:
                body = self._read_json()
                question = str(body.get("question") or body.get("message") or body.get("text") or "")
            except Exception as exc:
                self._send_json(400, {"error": str(exc)})
                return

            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()

            def _emit(event_name: str, obj: dict[str, Any]) -> None:
                try:
                    msg = f"event: {event_name}\ndata: {json.dumps(obj, ensure_ascii=False)}\n\n".encode("utf-8")
                    self.wfile.write(msg)
                    self.wfile.flush()
                except Exception:
                    pass

            try:
                result = STATE.handle_chat(
                    question,
                    on_token=lambda tok: _emit("token", {"t": tok}),
                    on_status=lambda st: _emit("status", {"status": st}),
                    on_narration=lambda txt, step, total: _emit("agent_narration", {"text": txt, "step": step, "total": total}),
                )
                _emit("done", result)
            except Exception as exc:
                _emit("done", {"error": str(exc), "answer": f"Erreur du cerveau : {exc}", "nodes": []})
            return

        if path == "/tts":
            STATE.maybe_reload_config()
            try:
                body = self._read_json()
                text = str(body.get("text") or "").strip()
                if not text:
                    self._send_json(400, {"error": "Missing text"}, {"X-Pytt-Voice": "browser"})
                    return
                if STATE.voice_mode == "browser" or STATE.voice_bay is None:
                    self._send_json(
                        200,
                        {"fallback": True, "voice": "browser", "text": text},
                        {"X-Pytt-Voice": "browser"},
                    )
                    return

                if STATE.voice_mode == "fish" and STATE.active_brain_key != "local":
                    audio_bytes, ctype, vhdr, meta = STATE.voice_bay.synthesize_fish_audio(text)
                    if audio_bytes is not None:
                        self._send_bytes(
                            200,
                            audio_bytes,
                            ctype,
                            {
                                "X-Pytt-Voice": vhdr,
                                "X-Pytt-TTS-Seconds": str(meta.get("seconds", "")),
                                "X-Pytt-TTS-Cached": "1" if meta.get("cached") else "0",
                            },
                        )
                        return
                    # Offline / Fish Audio failover -> seamlessly speak via local neural Piper voice on D:
                    wav_fb, vhdr_fb, meta_fb = STATE.voice_bay.synthesize(text)
                    if wav_fb is not None:
                        self._send_bytes(
                            200,
                            wav_fb,
                            "audio/wav",
                            {
                                "X-Pytt-Voice": vhdr_fb,
                                "X-Pytt-TTS-Seconds": str(meta_fb.get("seconds", "")),
                                "X-Pytt-TTS-Cached": "1" if meta_fb.get("cached") else "0",
                            },
                        )
                    else:
                        self._send_json(
                            200,
                            {"fallback": True, "voice": "browser", "text": text, "reason": meta.get("reason", "")},
                            {"X-Pytt-Voice": "browser"},
                        )
                    return

                wav_bytes, voice_header, meta = STATE.voice_bay.synthesize(text)
                if wav_bytes is not None:
                    self._send_bytes(
                        200,
                        wav_bytes,
                        "audio/wav",
                        {
                            "X-Pytt-Voice": voice_header,
                            "X-Pytt-TTS-Seconds": str(meta.get("seconds", "")),
                            "X-Pytt-TTS-Cached": "1" if meta.get("cached") else "0",
                        },
                    )
                else:
                    self._send_json(
                        200,
                        {"fallback": True, "voice": "browser", "text": text, "reason": meta.get("reason", "")},
                        {"X-Pytt-Voice": "browser"},
                    )
            except Exception as exc:
                self._send_json(
                    200,
                    {"fallback": True, "voice": "browser", "error": str(exc)},
                    {"X-Pytt-Voice": "browser"},
                )
            return

        if path == "/hear":
            if STATE.hearing_bay is None or not STATE.hearing_bay.ready:
                err = STATE.hearing_bay.error if STATE.hearing_bay else "Hearing bay not installed"
                self._send_json(503, {"error": err, "text": "", "seconds": 0.0})
                return
            try:
                mode = (qs.get("mode") or ["large"])[0]
                wav_bytes = self._read_body()
                # Never queue overlapping background wake probes on CPU when Whisper is busy
                if mode == "wake" and STATE.hearing_bay._lock.locked():
                    self._send_json(200, {"text": "", "seconds": 0.0, "mode": "wake", "skipped": True})
                    return
                groq_cfg = (STATE.config.get("brains") or {}).get("groq") or {}
                groq_key = str(groq_cfg.get("api_key") or "")
                cooldown_until = float(getattr(STATE, "_groq_stt_cooldown_until", 0.0))
                # Reserve Groq Whisper quota strictly for real commands (mode != wake/local)
                use_groq = (
                    STATE.active_brain_key != "local"
                    and mode not in ("local", "wake")
                    and time.time() >= cooldown_until
                    and not is_placeholder_key(groq_key)
                )
                res = None
                if use_groq:
                    all_429 = True
                    for groq_stt_model in ("whisper-large-v3-turbo", "whisper-large-v3"):
                        try:
                            res = STATE.hearing_bay.transcribe_groq(wav_bytes, groq_key, model=groq_stt_model)
                            all_429 = False
                            break
                        except urllib.error.HTTPError as he:
                            if he.code != 429:
                                all_429 = False
                                break
                            continue
                        except Exception:
                            all_429 = False
                            break
                    if res is None and all_429:
                        STATE._groq_stt_cooldown_until = time.time() + 60.0
                if res is None:
                    res = STATE.hearing_bay.transcribe_wav(wav_bytes, mode=mode)
                sys.stderr.write(f"[hear] ({res.get('seconds', 0)}s, {res.get('model', mode)}) -> {res.get('text', '')!r}\n")
                self._send_json(200, res)
            except Exception as exc:
                self._send_json(500, {"error": str(exc), "text": "", "seconds": 0.0})
            return

        if path == "/remember":
            try:
                body = self._read_json()
                text = str(body.get("text") or "").strip()
                res = STATE.add_note_to_brain(text)
                self._send_json(200, res)
            except Exception as exc:
                self._send_json(500, {
                    "ok": False,
                    "error": str(exc),
                    "reply": f"Alerte, monsieur : l'écriture de la note a échoué ({exc}).",
                })
            return

        if path == "/remember/remove":
            try:
                body = self._read_json()
                rel_path = str(body.get("path") or "")
                removed = STATE.remove_captured_note(rel_path)
                self._send_json(200, {"ok": removed})
            except Exception as exc:
                self._send_json(400, {"ok": False, "error": str(exc)})
            return

        if path == "/drill/reset":
            tid = netwatch.reset_turn()
            self._send_json(200, {"ok": True, "turn_id": tid})
            return

        if path == "/drill/browser-resources":
            try:
                body = self._read_json()
                entries = body.get("entries") or []
                if isinstance(entries, list):
                    netwatch.record_browser_resources(entries)
                self._send_json(200, {"ok": True})
            except Exception as exc:
                self._send_json(400, {"ok": False, "error": str(exc)})
            return

        if path == "/habits/toggle":
            body = self._read_json()
            res = desktop_tools.toggle_habit(str(body.get("id") or body.get("title") or ""), body.get("done"))
            self._send_json(200 if res.get("ok") else 404, res)
            return

        if path == "/habits/add":
            body = self._read_json()
            res = desktop_tools.add_habit(str(body.get("title") or ""))
            self._send_json(200 if res.get("ok") else 400, res)
            return

        if path == "/habits/remove":
            body = self._read_json()
            res = desktop_tools.remove_habit(str(body.get("id") or ""))
            self._send_json(200 if res.get("ok") else 404, res)
            return

        if path == "/upgrades/propose":
            body = self._read_json()
            res = upgrades.propose_upgrade(str(body.get("request") or body.get("title") or ""))
            self._send_json(200, res)
            return

        if path == "/upgrades/decide":
            body = self._read_json()
            res = upgrades.decide_upgrade(body.get("id"), bool(body.get("approve", False)))
            self._send_json(200 if res.get("ok") else 404, res)
            return

        if path == "/upgrades/theme":
            body = self._read_json()
            res = upgrades.set_theme_direct(str(body.get("theme") or "cyan-arc"))
            self._send_json(200 if res.get("ok") else 400, res)
            return

        if path == "/upgrades/hud":
            body = self._read_json()
            res = upgrades.set_hud_mode(str(body.get("mode") or "hybrid"))
            self._send_json(200 if res.get("ok") else 400, res)
            return

        if path == "/desktop/launch":
            body = self._read_json()
            res = desktop_tools.launch_app(str(body.get("app") or ""), dry_run=bool(body.get("dry_run", False)))
            self._send_json(200, res)
            return

        if path == "/desktop/file":
            body = self._read_json()
            res = desktop_tools.create_workspace_file(str(body.get("filename") or ""), str(body.get("content") or ""))
            self._send_json(200 if res.get("ok") else 400, res)
            return

        if path == "/desktop/open-config":
            self._send_json(200, desktop_tools.open_config_in_editor())
            return

        if path == "/notes/pick-folder":
            self._send_json(200, STATE.pick_notes_folder_dialog())
            return

        if path == "/system/autostart":
            body = self._read_json()
            res = desktop_tools.set_windows_autostart(bool(body.get("enabled")))
            self._send_json(200 if res.get("ok") else 400, res)
            return

        if path == "/notes/set-all-drives":
            res = STATE.set_notes_all_drives()
            self._send_json(200 if res.get("ok") else 400, res)
            return

        if path == "/notes/set-dir":
            body = self._read_json()
            res = STATE.set_notes_dir(str(body.get("path") or ""))
            self._send_json(200 if res.get("ok") else 400, res)
            return

        if path == "/notes/reindex":
            STATE.reload_index()
            with STATE.lock:
                self._send_json(200, {
                    "ok": True,
                    "notes_dir": str(STATE.notes_dir),
                    "note_count": len(STATE.graph["nodes"]),
                    "link_count": len(STATE.graph["links"]),
                    "graph": {"nodes": list(STATE.graph["nodes"]), "links": list(STATE.graph["links"])},
                    "reply": f"Galaxie ré-indexée : {len(STATE.graph['nodes'])} note(s), monsieur.",
                })
            return

        if path == "/notes/open-external":
            body = self._read_json()
            raw_id = body.get("id")
            nid = int(raw_id) if raw_id is not None and str(raw_id).lstrip("-").isdigit() else None
            rel_p = str(body.get("path") or "")
            reveal = bool(body.get("reveal", False))
            res = STATE.open_galaxy_node_external(node_id=nid, rel_path=rel_p, reveal=reveal)
            self._send_json(200 if res.get("ok") else 404, res)
            return

        if path == "/config/save-keys":
            try:
                body = self._read_json()
                res = STATE.save_service_keys(
                    str(body.get("service") or ""),
                    body.get("fields") or {},
                    clear=bool(body.get("clear", False)),
                )
                self._send_json(200 if res.get("ok") else 400, res)
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc), "reply": f"Erreur d'enregistrement : {exc}"})
            return

        if path == "/prefs/update":
            body = self._read_json()
            prefs = af.update_prefs(body)
            self._send_json(200, {"ok": True, "prefs": prefs})
            return

        if path == "/setup/test-groq":
            try:
                body = self._read_json()
                key_val = str(body.get("api_key") or "").strip()
                if not key_val:
                    self._send_json(400, {"ok": False, "error": "Clé Groq vide."})
                    return
                req = urllib.request.Request(
                    "https://api.groq.com/openai/v1/models",
                    headers={"Authorization": f"Bearer {key_val}", "User-Agent": "Pytt-Setup/1.0"},
                    method="GET",
                )
                with netwatch.urlopen(req, reason="setup:test_groq", timeout=6.0) as resp:
                    if 200 <= resp.status < 300:
                        self._send_json(200, {"ok": True, "reply": "Clé Groq valide et opérationnelle !"})
                        return
                self._send_json(400, {"ok": False, "error": "Clé refusée par Groq."})
            except urllib.error.HTTPError as he:
                self._send_json(400, {"ok": False, "error": f"Clé invalide (HTTP {he.code})."})
            except Exception as exc:
                self._send_json(502, {"ok": False, "error": f"Impossible de joindre Groq ({exc})."})
            return

        if path == "/setup/complete":
            try:
                body = self._read_json()
                skip_only = bool(body.get("skip", False))
                if skip_only:
                    af.update_prefs({"setup_completed": True})
                    self._send_json(200, {"ok": True, "status": STATE.status_payload(), "reply": "Configuration reportée, monsieur. Vous pouvez la relancer à tout moment dans Paramètres → Profil."})
                    return

                # 1. Preferences & identity
                pref_patch: dict[str, Any] = {"setup_completed": True}
                user_name = str(body.get("user_name") or "").strip()
                if user_name:
                    pref_patch["user_name"] = user_name
                if str(body.get("assistant_name") or "").strip():
                    pref_patch["assistant_name"] = str(body.get("assistant_name")).strip()
                if str(body.get("tone") or "").strip():
                    pref_patch["tone"] = str(body.get("tone")).strip()
                if str(body.get("profile") or "").strip():
                    pref_patch["profile"] = str(body.get("profile")).strip()
                af.update_prefs(pref_patch)

                # 2. Personal Dossier (imported file or generated starter profile; never wipes existing if blank)
                prof_md = str(body.get("profile_markdown") or "").strip()
                role = str(body.get("role") or "").strip()
                city = str(body.get("city") or "").strip()
                bio = str(body.get("bio") or "").strip()
                projects = str(body.get("projects") or "").strip()
                if prof_md:
                    af.save_user_profile(prof_md)
                elif any((user_name, role, city, bio, projects)):
                    generated = af.build_starter_profile_markdown(
                        user_name=user_name,
                        role=role,
                        city=city,
                        bio=bio,
                        projects=projects,
                    )
                    af.save_user_profile(generated)

                # 3. Brain & Voice keys + active mode
                mode = str(body.get("mode") or "keep").strip().lower()
                groq_key = str(body.get("groq_key") or "").strip()
                fish_key = str(body.get("fish_key") or "").strip()
                fish_ref = str(body.get("fish_ref_id") or "").strip()
                if groq_key:
                    STATE.save_service_keys("groq", {"api_key": groq_key})
                if fish_key or fish_ref:
                    f_fields: dict[str, str] = {}
                    if fish_key:
                        f_fields["api_key"] = fish_key
                    if fish_ref:
                        f_fields["reference_id"] = fish_ref
                    STATE.save_service_keys("fish_audio", f_fields)

                if mode == "local":
                    with STATE.lock:
                        STATE.active_brain_key = "local"
                        STATE.voice_mode = "local"
                        STATE.online_tools = False
                elif mode == "cloud":
                    with STATE.lock:
                        if groq_key or not is_placeholder_key(str((STATE.config.get("brains") or {}).get("groq", {}).get("api_key") or "")):
                            STATE.active_brain_key = "groq"
                        if fish_key or (STATE.voice_bay and STATE.voice_bay.status().get("fish_audio_configured")):
                            STATE.voice_mode = "fish"
                        STATE.online_tools = True

                # 4. Galaxy 3D scope
                g_scope = str(body.get("galaxy_scope") or "keep").strip().lower()
                if g_scope == "notes":
                    STATE.set_notes_dir(str(pytt_paths.NOTES_DIR_DEFAULT))
                elif g_scope == "all_drives":
                    STATE.set_notes_all_drives()
                elif g_scope == "custom" and str(body.get("custom_dir") or "").strip():
                    STATE.set_notes_dir(str(body.get("custom_dir")).strip())

                # 5. Windows autostart (optional)
                if "autostart" in body and body.get("autostart") is not None:
                    try:
                        desktop_tools.set_windows_autostart(bool(body.get("autostart")))
                    except Exception:
                        pass

                welcome_who = f" {user_name}" if user_name else ""
                self._send_json(200, {
                    "ok": True,
                    "status": STATE.status_payload(),
                    "reply": f"Configuration terminée ! Bienvenue{welcome_who}, Pytt est prêt à vous assister.",
                })
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc), "reply": f"Erreur lors de la configuration : {exc}"})
            return

        if path == "/memory/add":
            body = self._read_json()
            self._send_json(200, af.add_memory(str(body.get("text") or ""), str(body.get("category") or "preference")))
            return

        if path == "/memory/update":
            body = self._read_json()
            self._send_json(200, af.update_memory(str(body.get("id") or ""), str(body.get("text") or "")))
            return

        if path == "/memory/delete":
            body = self._read_json()
            self._send_json(200, af.delete_memory(str(body.get("id") or "")))
            return

        if path == "/memory/clear":
            self._send_json(200, af.clear_all_memories())
            return

        if path == "/profile/file":
            body = self._read_json()
            self._send_json(200, af.save_user_profile(str(body.get("content") or "")))
            return

        if path == "/profile/file/clear":
            self._send_json(200, af.clear_user_profile())
            return

        if path == "/profile/file/open":
            try:
                p = af.USER_PROFILE_FILE
                if not p.exists():
                    af.save_user_profile("# PROFIL UTILISATEUR — PYTT\n\nAjoutez ici les informations à connaître sur vous.\n")
                if sys.platform == "win32":
                    os.startfile(str(p))
                self._send_json(200, {"ok": True, "path": str(p), "reply": "Dossier personnel ouvert dans votre éditeur Windows, monsieur."})
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
            return

        if path == "/conversations/new":
            body = self._read_json()
            self._send_json(200, af.create_new_conversation(str(body.get("title") or "Nouvelle discussion")))
            return

        if path == "/conversations/select":
            body = self._read_json()
            self._send_json(200, af.select_conversation(str(body.get("id") or "")))
            return

        if path == "/conversations/delete":
            body = self._read_json()
            self._send_json(200, af.delete_conversation(str(body.get("id") or "")))
            return

        if path == "/conversations/clear":
            self._send_json(200, af.clear_all_conversations())
            return

        if path == "/reminders/add":
            body = self._read_json()
            secs = float(body.get("seconds") or (float(body.get("minutes") or 5) * 60.0))
            self._send_json(200, af.add_reminder_in(secs, str(body.get("text") or "")))
            return

        if path == "/reminders/delete":
            body = self._read_json()
            self._send_json(200, af.delete_reminder(str(body.get("id") or "")))
            return

        if path == "/desktop/close":
            body = self._read_json()
            self._send_json(200, desktop_tools.close_running_app(str(body.get("app") or "")))
            return

        if path == "/desktop/search":
            body = self._read_json()
            self._send_json(200, desktop_tools.search_files_on_pc(str(body.get("query") or ""), int(body.get("max_results") or 8)))
            return

        if path == "/desktop/media":
            body = self._read_json()
            self._send_json(200, desktop_tools.control_system_media(str(body.get("action") or "")))
            return

        if path == "/desktop/propose-command":
            body = self._read_json()
            self._send_json(200, upgrades.propose_pc_command(str(body.get("command") or ""), body.get("label")))
            return

        if path == "/hands/screenshot":
            self._send_json(200, hands.take_screenshot())
            return

        if path == "/hands/type":
            body = self._read_json()
            self._send_json(200, hands.type_text(str(body.get("text") or "")))
            return

        if path == "/hands/hotkey":
            body = self._read_json()
            keys = body.get("keys") or []
            self._send_json(200, hands.press_hotkey([str(k) for k in keys]))
            return

        if path == "/hands/scroll":
            body = self._read_json()
            self._send_json(200, hands.scroll_screen(str(body.get("direction") or "down"), int(body.get("steps") or 6)))
            return

        if path == "/agent/stop":
            self._send_json(200, computer_use.AGENT.stop())
            return

        if path == "/agent/computer-use":
            body = self._read_json()
            goal = str(body.get("goal") or "").strip()
            dry_run = bool(body.get("dry_run", False))
            max_steps = int(body.get("max_steps") or 6)
            res = computer_use.AGENT.run_task(
                goal,
                STATE.config,
                max_steps=max_steps,
                dry_run=dry_run,
                offline_mode=(STATE.active_brain_key == "local"),
            )
            self._send_json(200, res)
            return

        if path == "/judge/demo":
            self._send_json(200, reliability.run_judge_demo())
            return

        if path == "/lessons/start":
            body = self._read_json()
            self._send_json(200, lessons.RECORDER.start(str(body.get("title") or "")))
            return

        if path == "/lessons/note":
            body = self._read_json()
            self._send_json(200, lessons.RECORDER.add_note(str(body.get("note") or "")))
            return

        if path == "/lessons/stop":
            res = lessons.RECORDER.stop_and_save(STATE.config, offline_mode=(STATE.active_brain_key == "local"))
            self._send_json(200, res)
            return

        if path == "/lessons/teach":
            body = self._read_json()
            res = lessons.teach_verbal_lesson(
                str(body.get("title") or ""),
                str(body.get("instructions") or ""),
                inputs=body.get("inputs"),
            )
            self._send_json(200, res)
            return

        if path == "/lessons/replay":
            body = self._read_json()
            res = lessons.replay_lesson(
                str(body.get("title") or body.get("id") or ""),
                new_input=str(body.get("new_input") or ""),
                config=STATE.config,
                dry_run=bool(body.get("dry_run", False)),
                offline_mode=(STATE.active_brain_key == "local"),
            )
            self._send_json(200, res)
            return

        if path == "/lessons/delete":
            body = self._read_json()
            self._send_json(200, lessons.delete_lesson(str(body.get("id") or "")))
            return

        if path == "/hands/vision":
            body = self._read_json()
            q = str(body.get("question") or "Décris brièvement ce qui est affiché à l'écran en français.")
            self._send_json(200, STATE.analyze_screen_vision(q))
            return

        if path in ("/companion/hide", "/companion/show", "/companion/toggle", "/companion/open-pytt"):
            act = path.rsplit("/", 1)[-1]
            if act == "show":
                self._send_json(200, _launch_or_show_companion())
            else:
                self._send_json(200, _proxy_companion(act))
            return

        if path == "/companion/vision":
            body = self._read_json()
            q = str(body.get("question") or "Décris brièvement ce qui est affiché à l'écran en français.")
            was_vis = _proxy_companion("hide-all").get("ok", False)
            if was_vis:
                time.sleep(0.22)
            res = STATE.analyze_screen_vision(q)
            if was_vis:
                _proxy_companion("restore-all")
            self._send_json(200, res)
            return

        if path == "/online/toggle":
            body = self._read_json()
            if "enabled" in body:
                STATE.online_tools = bool(body["enabled"])
            else:
                STATE.online_tools = not STATE.online_tools
            self._send_json(200, {"ok": True, "online_tools": STATE.online_tools})
            return

        if path == "/integrations/instagram":
            self._send_json(200, integrations.fetch_instagram_stats(STATE.config))
            return

        if path == "/integrations/call":
            body = self._read_json()
            self._send_json(200, integrations.call_user_phone(STATE.config, body.get("message")))
            return

        if path == "/integrations/gmail":
            self._send_json(200, integrations.fetch_gmail_messages(STATE.config))
            return

        if path == "/integrations/notion":
            body = self._read_json()
            self._send_json(200, integrations.search_notion(STATE.config, str(body.get("query") or "")))
            return

        if path == "/integrations/higgsfield":
            body = self._read_json()
            self._send_json(200, integrations.estimate_higgsfield_shot(STATE.config, str(body.get("prompt") or "a glowing galaxy")))
            return

        if path == "/integrations/google-calendar":
            self._send_json(200, integrations.fetch_calendar_events(STATE.config))
            return

        if path == "/integrations/google-drive":
            body = self._read_json()
            self._send_json(200, integrations.search_google_drive(STATE.config, str(body.get("query") or "")))
            return

        if path == "/integrations/google-maps":
            body = self._read_json()
            self._send_json(200, integrations.search_google_maps(STATE.config, str(body.get("query") or "Paris")))
            return

        if path == "/integrations/slack":
            body = self._read_json()
            self._send_json(200, integrations.send_slack_message(STATE.config, str(body.get("text") or ""), body.get("channel")))
            return

        if path == "/integrations/discord":
            body = self._read_json()
            self._send_json(200, integrations.send_discord_message(STATE.config, str(body.get("text") or "")))
            return

        if path == "/integrations/telegram":
            body = self._read_json()
            self._send_json(200, integrations.send_telegram_message(STATE.config, str(body.get("text") or "")))
            return

        if path == "/integrations/whatsapp":
            body = self._read_json()
            self._send_json(200, integrations.send_whatsapp_message(STATE.config, str(body.get("text") or ""), body.get("to")))
            return

        if path == "/integrations/facebook":
            self._send_json(200, integrations.fetch_facebook_stats(STATE.config))
            return

        if path == "/integrations/x":
            self._send_json(200, integrations.fetch_x_profile(STATE.config))
            return

        if path == "/integrations/linkedin":
            self._send_json(200, integrations.fetch_linkedin_profile(STATE.config))
            return

        if path == "/integrations/youtube":
            body = self._read_json()
            self._send_json(200, integrations.search_youtube(STATE.config, str(body.get("query") or "")))
            return

        if path == "/integrations/spotify":
            body = self._read_json()
            self._send_json(200, integrations.spotify_status_or_control(STATE.config, str(body.get("action") or "now_playing")))
            return

        if path == "/integrations/apple-music":
            body = self._read_json()
            self._send_json(200, integrations.search_apple_music(STATE.config, str(body.get("query") or "")))
            return

        if path == "/integrations/trello":
            self._send_json(200, integrations.fetch_trello_boards(STATE.config))
            return

        if path == "/integrations/asana":
            self._send_json(200, integrations.fetch_asana_tasks(STATE.config))
            return

        if path == "/integrations/github":
            self._send_json(200, integrations.fetch_github_repos(STATE.config))
            return

        if path == "/integrations/openweather":
            body = self._read_json()
            self._send_json(200, integrations.fetch_openweather(STATE.config, str(body.get("city") or "Lyon")))
            return

        if path == "/integrations/home-assistant":
            body = self._read_json()
            self._send_json(200, integrations.home_assistant_action(STATE.config, str(body.get("action") or "states"), str(body.get("entity_id") or "")))
            return

        if path == "/integrations/make":
            body = self._read_json()
            self._send_json(200, integrations.trigger_make_webhook(STATE.config, str(body.get("command") or "")))
            return

        if path == "/drill/cloud-probe":
            # Used ONLY by drill.py --cloud to prove the outbound watcher catches api.anthropic.com.
            # Never transmits any placeholder key.
            claude_cfg = STATE.config["brains"].get("claude", {})
            base_url = str(claude_cfg.get("base_url", "https://api.anthropic.com")).rstrip("/")
            url = f"{base_url}/v1/messages"
            req = urllib.request.Request(url, method="GET")
            err_msg = ""
            try:
                with netwatch.urlopen(req, reason="drill:cloud_probe", timeout=4.0) as resp:
                    _ = resp.read(64)
            except Exception as exc:
                err_msg = str(exc)
            self._send_json(200, {"probed": url, "note": err_msg})
            return

        self._send_json(404, {"error": "Not found"})


def _proxy_companion(action: str) -> dict[str, Any]:
    url = f"http://127.0.0.1:4701/{action}"
    try:
        req = urllib.request.Request(url, data=b"{}", method="POST")
        with netwatch.urlopen(req, reason=f"companion:{action}", timeout=1.5) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception:
        return {"ok": False}


def _launch_or_show_companion() -> dict[str, Any]:
    res = _proxy_companion("show")
    if res.get("ok"):
        return {"ok": True, "reply": "Pytt Companion affiché au premier plan, monsieur (Ctrl+Espace pour masquer)."}
    frozen_comp = pytt_paths.EXE_DIR / "PyttCompanion.exe"
    if pytt_paths.IS_FROZEN and frozen_comp.exists():
        cmd = [str(frozen_comp)]
        cwd = str(pytt_paths.EXE_DIR)
    else:
        script = ROOT_DIR / "companion.py"
        if not script.exists():
            return {"ok": False, "reply": "companion.py introuvable, monsieur."}
        py_exe = sys.executable
        pyw = Path(py_exe).with_name("pythonw.exe")
        exe = str(pyw) if pyw.exists() else py_exe
        cmd = [exe, str(script)]
        cwd = str(ROOT_DIR)
    try:
        subprocess.Popen(
            cmd,
            cwd=cwd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        )
        return {"ok": True, "reply": "Pytt Companion lancé au premier plan, monsieur (raccourci global Ctrl + Espace)."}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "reply": f"Impossible de lancer Pytt Companion : {exc}"}


class ExclusiveThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = sys.platform != "win32"


def main() -> int:
    global STATE
    STATE = JarvisState()
    server = ExclusiveThreadingHTTPServer((HOST, PORT), JarvisHandler)
    key, cfg = STATE.active_brain()
    print(
        f"Pytt server live on http://{HOST}:{PORT} "
        f"(brain={key}:{cfg['model']}, notes={len(STATE.graph['nodes'])})",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        STATE.stop()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
