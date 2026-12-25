#!/usr/bin/env python3
"""
Pytt Desktop & System Control Bay (desktop_tools.py)
Python 3 standard library only.
Provides safe Windows application launching, sandboxed local file creation,
habit tracking, and local system telemetry (CPU/RAM/Disk) — 100% offline.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import time
import unicodedata
from pathlib import Path
from typing import Any

import hands as hands_mod
import paths as pytt_paths

ROOT_DIR = pytt_paths.APP_DATA_DIR
DATA_DIR = pytt_paths.DATA_DIR
WORKSPACE_DIR = pytt_paths.WORKSPACE_DIR
HABITS_FILE = DATA_DIR / "habits.json"

DATA_DIR.mkdir(parents=True, exist_ok=True)
WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)


def _norm(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", (text or "").lower())
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).strip()


# Safe allowlisted Windows apps and common install locations
APP_CATALOG: dict[str, dict[str, Any]] = {
    "brave": {
        "display": "Brave",
        "aliases": ["brave", "navigateur brave", "brave browser"],
        "paths": [
            r"%ProgramFiles%\BraveSoftware\Brave-Browser\Application\brave.exe",
            r"%ProgramFiles(x86)%\BraveSoftware\Brave-Browser\Application\brave.exe",
            r"%LocalAppData%\BraveSoftware\Brave-Browser\Application\brave.exe",
        ],
        "cmd": "brave",
    },
    "chrome": {
        "display": "Google Chrome",
        "aliases": ["chrome", "google chrome", "navigateur", "browser", "mon navigateur"],
        "paths": [
            r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
            r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
            r"%LocalAppData%\Google\Chrome\Application\chrome.exe",
        ],
        "cmd": "chrome",
    },
    "edge": {
        "display": "Microsoft Edge",
        "aliases": ["edge", "microsoft edge"],
        "paths": [
            r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
            r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
        ],
        "cmd": "msedge",
    },
    "firefox": {
        "display": "Firefox",
        "aliases": ["firefox", "mozilla firefox"],
        "paths": [
            r"%ProgramFiles%\Mozilla Firefox\firefox.exe",
            r"%ProgramFiles(x86)%\Mozilla Firefox\firefox.exe",
        ],
        "cmd": "firefox",
    },
    "notepad": {
        "display": "Bloc-notes",
        "aliases": ["notepad", "bloc-notes", "bloc notes", "blocnotes"],
        "paths": [r"%SystemRoot%\system32\notepad.exe"],
        "cmd": "notepad.exe",
    },
    "calculator": {
        "display": "Calculatrice",
        "aliases": ["calculator", "calculatrice", "calc"],
        "paths": [r"%SystemRoot%\system32\calc.exe"],
        "cmd": "calc.exe",
    },
    "explorer": {
        "display": "Explorateur Windows",
        "aliases": ["explorer", "explorateur", "explorateur de fichiers", "fichiers", "file explorer"],
        "paths": [r"%SystemRoot%\explorer.exe"],
        "cmd": "explorer.exe",
    },
    "terminal": {
        "display": "Terminal PowerShell",
        "aliases": ["terminal", "powershell", "console", "cmd", "invite de commandes"],
        "paths": [
            r"%LocalAppData%\Microsoft\WindowsApps\wt.exe",
            r"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe",
        ],
        "cmd": "powershell.exe",
    },
    "vscode": {
        "display": "Visual Studio Code",
        "aliases": ["vscode", "vs code", "visual studio code", "code"],
        "paths": [
            r"%LocalAppData%\Programs\Microsoft VS Code\Code.exe",
            r"%ProgramFiles%\Microsoft VS Code\Code.exe",
        ],
        "cmd": "code",
    },
    "spotify": {
        "display": "Spotify",
        "aliases": ["spotify", "musique"],
        "paths": [
            r"%AppData%\Spotify\Spotify.exe",
            r"%LocalAppData%\Microsoft\WindowsApps\Spotify.exe",
        ],
        "cmd": "spotify",
    },
    "paint": {
        "display": "Paint",
        "aliases": ["paint", "mspaint"],
        "paths": [r"%SystemRoot%\system32\mspaint.exe"],
        "cmd": "mspaint.exe",
    },
    "settings": {
        "display": "Paramètres Windows",
        "aliases": ["parametres", "settings", "reglages"],
        "uri": "ms-settings:",
    },
}


WEB_APPS_CATALOG: dict[str, dict[str, str]] = {
    "youtube": {"display": "YouTube", "url": "https://www.youtube.com"},
    "google": {"display": "Google", "url": "https://www.google.com"},
    "gmail": {"display": "Gmail", "url": "https://mail.google.com"},
    "google calendar": {"display": "Google Calendar", "url": "https://calendar.google.com"},
    "calendrier": {"display": "Google Calendar", "url": "https://calendar.google.com"},
    "agenda": {"display": "Google Calendar", "url": "https://calendar.google.com"},
    "google drive": {"display": "Google Drive", "url": "https://drive.google.com"},
    "drive": {"display": "Google Drive", "url": "https://drive.google.com"},
    "google maps": {"display": "Google Maps", "url": "https://maps.google.com"},
    "chatgpt": {"display": "ChatGPT (Web)", "url": "https://chatgpt.com"},
    "claude": {"display": "Claude (Web)", "url": "https://claude.ai"},
    "gemini": {"display": "Gemini", "url": "https://gemini.google.com"},
    "github": {"display": "GitHub", "url": "https://github.com"},
    "notion": {"display": "Notion", "url": "https://www.notion.so"},
    "slack": {"display": "Slack", "url": "https://app.slack.com"},
    "discord": {"display": "Discord", "url": "https://discord.com/app"},
    "telegram": {"display": "Telegram", "url": "https://web.telegram.org"},
    "whatsapp": {"display": "WhatsApp Web", "url": "https://web.whatsapp.com"},
    "netflix": {"display": "Netflix", "url": "https://www.netflix.com"},
    "spotify": {"display": "Spotify Web", "url": "https://open.spotify.com"},
    "apple music": {"display": "Apple Music", "url": "https://music.apple.com"},
    "instagram": {"display": "Instagram", "url": "https://www.instagram.com"},
    "facebook": {"display": "Facebook", "url": "https://www.facebook.com"},
    "twitter": {"display": "X (Twitter)", "url": "https://x.com"},
    "x": {"display": "X (Twitter)", "url": "https://x.com"},
    "linkedin": {"display": "LinkedIn", "url": "https://www.linkedin.com"},
    "twilio": {"display": "Twilio Console", "url": "https://console.twilio.com"},
    "trello": {"display": "Trello", "url": "https://trello.com"},
    "asana": {"display": "Asana", "url": "https://app.asana.com"},
    "openweather": {"display": "OpenWeather", "url": "https://openweathermap.org"},
    "home assistant": {"display": "Home Assistant", "url": "http://homeassistant.local:8123"},
    "make": {"display": "Make (Integromat)", "url": "https://www.make.com"},
    "integromat": {"display": "Make (Integromat)", "url": "https://www.make.com"},
    "wikipedia": {"display": "Wikipédia", "url": "https://fr.wikipedia.org"},
    "fish audio": {"display": "Fish Audio", "url": "https://fish.audio"},
}

WINDOWS_FOLDERS: dict[str, tuple[str, str]] = {
    "telechargements": ("Téléchargements", r"%USERPROFILE%\Downloads"),
    "telechargement": ("Téléchargements", r"%USERPROFILE%\Downloads"),
    "downloads": ("Téléchargements", r"%USERPROFILE%\Downloads"),
    "documents": ("Documents", r"%USERPROFILE%\Documents"),
    "document": ("Documents", r"%USERPROFILE%\Documents"),
    "mes documents": ("Documents", r"%USERPROFILE%\Documents"),
    "bureau": ("Bureau", r"%USERPROFILE%\Desktop"),
    "desktop": ("Bureau", r"%USERPROFILE%\Desktop"),
    "images": ("Images", r"%USERPROFILE%\Pictures"),
    "image": ("Images", r"%USERPROFILE%\Pictures"),
    "photos": ("Images", r"%USERPROFILE%\Pictures"),
    "photo": ("Images", r"%USERPROFILE%\Pictures"),
    "videos": ("Vidéos", r"%USERPROFILE%\Videos"),
    "video": ("Vidéos", r"%USERPROFILE%\Videos"),
    "musique": ("Musique", r"%USERPROFILE%\Music"),
    "disque c": ("Disque C:", r"C:\\"),
    "disque d": ("Disque D:", r"D:\\"),
    "pytt": ("Dossier Pytt", str(ROOT_DIR)),
    "workspace": ("Espace de travail Pytt", str(WORKSPACE_DIR)),
}

VOICE_APP_ALIASES: dict[str, str] = {
    "chat gpt": "chatgpt",
    "chat-gpt": "chatgpt",
    "tchat gpt": "chatgpt",
    "tchatgpt": "chatgpt",
    "chat jpt": "chatgpt",
    "chat g p t": "chatgpt",
    "jgpt": "chatgpt",
    "j gpt": "chatgpt",
    "chagpt": "chatgpt",
    "whats app": "whatsapp",
    "what's app": "whatsapp",
    "you tube": "youtube",
    "g mail": "gmail",
    "git hub": "github",
    "clode": "claude",
}

PROTECTED_PROCESSES = {
    "explorer", "explorer.exe", "csrss", "lsass", "winlogon", "services",
    "svchost", "smss", "dwm", "system", "python", "python.exe", "ollama", "ollama.exe",
}

_START_APPS_CACHE: dict[str, dict[str, str]] = {}
_START_APPS_TS = 0.0


def _get_start_apps(force: bool = False) -> dict[str, dict[str, str]]:
    """
    Query Windows Get-StartApps (covers ALL Microsoft Store / UWP apps like ChatGPT,
    Claude, WhatsApp, Photos, Store, AND classic installed Windows apps) and cache for 5 min.
    """
    global _START_APPS_CACHE, _START_APPS_TS
    if sys.platform != "win32":
        return {}
    if not force and _START_APPS_CACHE and (time.time() - _START_APPS_TS) < 300:
        return _START_APPS_CACHE
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        if res.returncode == 0 and res.stdout.strip():
            raw = json.loads(res.stdout)
            items = raw if isinstance(raw, list) else [raw]
            parsed: dict[str, dict[str, str]] = {}
            for item in items:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("Name") or "").strip()
                appid = str(item.get("AppID") or "").strip()
                norm = _norm(name)
                if norm and appid:
                    parsed.setdefault(norm, {"display": name, "appid": appid})
            _START_APPS_CACHE = parsed
            _START_APPS_TS = time.time()
    except Exception:
        pass
    return _START_APPS_CACHE


def _scan_start_menu_shortcuts() -> dict[str, dict[str, Any]]:
    """Discover real installed Windows apps from the user's Start Menu (.lnk)."""
    found: dict[str, dict[str, Any]] = {}
    if sys.platform != "win32":
        return found
    roots = [
        Path(os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs")),
        Path(os.path.expandvars(r"%ProgramData%\Microsoft\Windows\Start Menu\Programs")),
    ]
    for root in roots:
        if not root.exists():
            continue
        for lnk in root.rglob("*.lnk"):
            stem = lnk.stem.strip()
            norm = _norm(stem)
            if not norm or any(skip in norm for skip in ("uninstall", "desinstaller", "readme", "help", "documentation")):
                continue
            found.setdefault(norm, {"display": stem, "lnk": str(lnk)})
    return found


BROWSER_ALIASES: dict[str, str] = {
    "edge": "edge",
    "microsoft edge": "edge",
    "msedge": "edge",
    "chrome": "chrome",
    "google chrome": "chrome",
    "firefox": "firefox",
    "mozilla firefox": "firefox",
    "brave": "brave",
    "brave browser": "brave",
}

_BROWSER_NAME_GROUP = r"(?:microsoft\s+edge|msedge|edge|google\s+chrome|chrome|mozilla\s+firefox|firefox|brave(?:\s+browser)?)"
_BROWSER_SUFFIX_RE = re.compile(
    rf"^(.*?)\s+(?:dans|sur|avec|via|in|on|with|using)\s+(?:le\s+navigateur\s+)?({_BROWSER_NAME_GROUP})\s*$",
    re.IGNORECASE,
)
_BROWSER_PREFIX_RE = re.compile(
    rf"^(?:dans|sur|avec|via|in|on|with|using)\s+(?:le\s+navigateur\s+)?({_BROWSER_NAME_GROUP})[\s,:]+(.+)$",
    re.IGNORECASE,
)


_INCOGNITO_RE = re.compile(
    r"\b(?:en\s+navigation\s+privee?|en\s+mode\s+prive|navigation\s+privee?|mode\s+prive|en\s+incognito|incognito|inprivate)\b",
    re.IGNORECASE,
)

BROWSER_PRIVATE_FLAGS: dict[str, str] = {
    "edge": "--inprivate",
    "chrome": "--incognito",
    "brave": "--incognito",
    "firefox": "-private-window",
}

# Benign words that can surround a site/app name without implying an unconsumed extra command
_LAUNCH_FILLER_WORDS = {
    "le", "la", "les", "l", "un", "une", "des", "du", "de", "d", "mon", "ma", "mes",
    "site", "web", "page", "application", "app", "appli", "logiciel", "programme",
    "navigateur", "browser", "dossier", "repertoire", "folder", "en", "ligne",
    "officiel", "officielle", "sur", "dans", "avec", "via", "stpl", "stp", "svp",
}

# Multi-clause / complex intent indicators: NEVER hijack these in a dumb regex!
_COMPLEX_LAUNCH_WORDS = {
    "puis", "ensuite", "apres", "pour", "afin", "chercher", "cherche", "rechercher",
    "recherche", "envoyer", "envoie", "ecrire", "ecris", "taper", "tape", "cliquer",
    "clique", "comparer", "compare", "resumer", "resume", "lire", "lis", "telecharger",
    "telecharge", "connecter", "connecte", "poster", "poste", "publier", "publie",
    "regarder", "regarde", "trouver", "trouve", "combien", "comment", "pourquoi",
}


def _has_unconsumed_words(query_norm: str, matched_key: str) -> bool:
    """
    Zero-Ignored-Words Guard:
    Returns True if `query_norm` contains meaningful words outside `matched_key`
    (so a fuzzy substring match MUST NOT silently throw away part of the user's request!).
    """
    q_tokens = re.findall(r"[a-z0-9]+", query_norm)
    k_tokens = set(re.findall(r"[a-z0-9]+", _norm(matched_key)))
    leftover = [t for t in q_tokens if t not in k_tokens and t not in _LAUNCH_FILLER_WORDS]
    if any(t in _COMPLEX_LAUNCH_WORDS for t in leftover):
        return True
    # Any non-filler residual word means the user specified an extra constraint we didn't parse
    return len(leftover) > 0


def _extract_browser_override(norm_q: str) -> tuple[str, str | None, bool]:
    """Split 'facebook en navigation privée dans microsoft edge' -> ('facebook', 'edge', True)."""
    incognito = bool(_INCOGNITO_RE.search(norm_q))
    cleaned = _INCOGNITO_RE.sub(" ", norm_q)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ?!.,;:")

    m = _BROWSER_SUFFIX_RE.match(cleaned)
    if m:
        site_part = m.group(1).strip(" ?!.,;:")
        b_raw = re.sub(r"\s+", " ", m.group(2).strip().lower())
        b_key = BROWSER_ALIASES.get(b_raw)
        if site_part and b_key:
            return site_part, b_key, incognito
    m2 = _BROWSER_PREFIX_RE.match(cleaned)
    if m2:
        b_raw = re.sub(r"\s+", " ", m2.group(1).strip().lower())
        site_part = re.sub(r"^(?:ouvre(?:[- ]moi)?|ouvrir|lance(?:[- ]moi)?|lancer|va sur|open|launch)\s+", "", m2.group(2).strip(" ?!.,;:"), flags=re.IGNORECASE).strip(" ?!.,;:")
        b_key = BROWSER_ALIASES.get(b_raw)
        if site_part and b_key:
            return site_part, b_key, incognito
    return cleaned, None, incognito


def resolve_app(
    query: str,
    browser_hint: str | None = None,
    incognito_hint: bool = False,
) -> tuple[str | None, dict[str, Any] | None]:
    q = _norm(query)
    q = re.sub(r"\b(s'il te plait|sil te plait|s il te plait|stp|svp|please|merci)\b", "", q).strip(" ?!.,;:")
    q, extracted_browser, extracted_incognito = _extract_browser_override(q)
    explicit_browser = BROWSER_ALIASES.get(_norm(browser_hint or "")) or extracted_browser
    incognito = bool(incognito_hint or extracted_incognito)

    # Zero-ignored-words early guard: if the target still contains multi-action / complex verbs
    # ("facebook et envoie un message", "chrome pour comparer les tarifs"), refuse fast-path hijack!
    q_words_raw = re.findall(r"[a-z0-9]+", q)
    if any(w in _COMPLEX_LAUNCH_WORDS for w in q_words_raw) or (" et " in f" {q} " and len(q_words_raw) >= 4):
        return None, None

    q = re.sub(
        r"^(?:(?:l['’]|le |la |les |un |une |mon |ma |mes )?(?:dossier |repertoire |folder |application |app |navigateur |browser |logiciel |programme |site |page )(?=\S)|(?:l['’]|le |la |les |un |une |mon |ma |mes ))+",
        "",
        q,
    ).strip(" ?!.,;:")
    if q in ("navigateur", "browser"):
        q = explicit_browser or "edge"
    if not q:
        return None, None
    q = VOICE_APP_ALIASES.get(q, q)
    q_compact = re.sub(r"[\s\-']+", "", q)

    # If the user explicitly asked to open a target IN a specific browser ("facebook dans edge"),
    # resolve directly as a website/URL so it opens in that exact browser instead of a desktop UWP app!
    if explicit_browser:
        if q in WEB_APPS_CATALOG:
            wspec = dict(WEB_APPS_CATALOG[q])
            wspec["browser"] = explicit_browser
            if incognito:
                wspec["incognito"] = True
            return f"web:{q}@{explicit_browser}", wspec
        for k, wspec_orig in WEB_APPS_CATALOG.items():
            k_compact = re.sub(r"[\s\-']+", "", k)
            if q_compact == k_compact or (len(q) >= 4 and (q in k or (k in q and not _has_unconsumed_words(q, k)))):
                wspec = dict(wspec_orig)
                wspec["browser"] = explicit_browser
                if incognito:
                    wspec["incognito"] = True
                return f"web:{k}@{explicit_browser}", wspec
        m_dom = re.match(r"^(https?://)?([a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/\S*)?)$", q)
        if m_dom:
            full_url = q if q.startswith("http") else f"https://{q}"
            wspec = {"display": m_dom.group(2), "url": full_url, "browser": explicit_browser}
            if incognito:
                wspec["incognito"] = True
            return f"web:{q}@{explicit_browser}", wspec
        # Generic site name requested explicitly inside a browser (e.g. "ouvre canva dans edge") -> https://<slug>.com
        if len(q.split()) <= 2 and re.fullmatch(r"[a-z0-9-]{2,32}", q_compact):
            wspec = {
                "display": q.title(),
                "url": f"https://www.{q_compact}.com",
                "browser": explicit_browser,
            }
            if incognito:
                wspec["incognito"] = True
            return f"web:{q_compact}@{explicit_browser}", wspec
        return None, None

    # 1. Exact Windows Folder match ("téléchargements", "bureau", "disque d", ...) + dynamic D:\ & C:\Users folders
    if q in WINDOWS_FOLDERS:
        label, raw_path = WINDOWS_FOLDERS[q]
        return f"folder:{q}", {"display": label, "folder": os.path.expandvars(raw_path)}
    for drive_root in (Path(r"D:\\"), Path.home()):
        if not drive_root.exists():
            continue
        try:
            for entry in drive_root.iterdir():
                if entry.is_dir() and not entry.name.startswith(".") and not entry.name.startswith("$"):
                    en = _norm(entry.name)
                    if q == en or (len(q) >= 4 and q in en and not _has_unconsumed_words(q, en)):
                        return f"folder:{en}", {"display": f"Dossier {entry.name}", "folder": str(entry)}
        except OSError:
            pass

    # 2. Classic curated catalog (Notepad, Calculator, Chrome, Edge, Explorer, Terminal, ...)
    for app_id, spec in APP_CATALOG.items():
        if q == app_id or any(q == _norm(a) for a in spec.get("aliases", [])):
            if _find_catalog_exe(spec):
                out_spec = dict(spec)
                if incognito and app_id in BROWSER_PRIVATE_FLAGS:
                    out_spec["incognito"] = True
                    out_spec["browser"] = app_id
                return app_id, out_spec

    # 3. Real Windows Store / UWP + installed apps via Get-StartApps (ChatGPT, Claude, WhatsApp, ...)
    start_apps = _get_start_apps()
    if q in start_apps:
        return f"uwp:{q}", start_apps[q]
    if len(q_compact) >= 3:
        for k, sc in start_apps.items():
            k_compact = re.sub(r"[\s\-']+", "", k)
            if q_compact == k_compact or k.startswith(q + " ") or (len(q) >= 4 and q in k and not _has_unconsumed_words(q, k)):
                return f"uwp:{k}", sc

    # 4. Start Menu .lnk shortcuts
    if len(q_compact) >= 3:
        shortcuts = _scan_start_menu_shortcuts()
        if q in shortcuts:
            return f"lnk:{q}", shortcuts[q]
        for k, sc in shortcuts.items():
            if (q in k and not _has_unconsumed_words(q, k)) or q_compact == re.sub(r"[\s\-']+", "", k):
                return f"lnk:{k}", sc

    # 5. Web apps catalog (strict zero-ignored-words guard!)
    if q in WEB_APPS_CATALOG:
        wspec = dict(WEB_APPS_CATALOG[q])
        if incognito:
            wspec["incognito"] = True
        return f"web:{q}", wspec
    for k, wspec_orig in WEB_APPS_CATALOG.items():
        k_compact = re.sub(r"[\s\-']+", "", k)
        if q_compact == k_compact or (len(q) >= 4 and (q in k or (k in q and not _has_unconsumed_words(q, k)))):
            wspec = dict(wspec_orig)
            if incognito:
                wspec["incognito"] = True
            return f"web:{k}", wspec

    # 6. Explicit domain name (e.g. "ouvre openai.com" or "ouvre https://...")
    m_dom = re.match(r"^(https?://)?([a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/\S*)?)$", q)
    if m_dom:
        full_url = q if q.startswith("http") else f"https://{q}"
        wspec = {"display": m_dom.group(2), "url": full_url}
        if incognito:
            wspec["incognito"] = True
        return f"web:{q}", wspec

    return None, None


def _find_catalog_exe(spec: dict[str, Any]) -> str | None:
    if spec.get("uri"):
        return str(spec["uri"])
    for raw_path in spec.get("paths", []):
        expanded = os.path.expandvars(raw_path)
        if os.path.isfile(expanded):
            return expanded
    if spec.get("cmd"):
        found = shutil.which(spec["cmd"])
        if found:
            return found
    return None


def list_installed_apps() -> list[dict[str, Any]]:
    """Return curated + Store apps genuinely installed on this PC (including ChatGPT, Claude, WhatsApp)."""
    installed: list[dict[str, Any]] = []
    seen: set[str] = set()
    # Highlight popular Store apps installed on this PC first
    start_apps = _get_start_apps()
    for spotlight in ("chatgpt", "claude", "whatsapp"):
        if spotlight in start_apps:
            disp = start_apps[spotlight]["display"]
            installed.append({"id": f"uwp:{spotlight}", "display": disp})
            seen.add(_norm(disp))
    for app_id, spec in APP_CATALOG.items():
        if _find_catalog_exe(spec) and _norm(spec["display"]) not in seen:
            installed.append({"id": app_id, "display": spec["display"]})
            seen.add(_norm(spec["display"]))
    return installed


def open_config_in_editor() -> dict[str, Any]:
    """Open config.json locally in Windows Notepad so the user can add keys safely."""
    cfg_path = ROOT_DIR / "config.json"
    if not cfg_path.exists():
        return {"ok": False, "reply": "config.json introuvable, monsieur."}
    try:
        if sys.platform == "win32":
            subprocess.Popen(["notepad.exe", str(cfg_path)])
        return {"ok": True, "reply": "J'ai ouvert config.json dans le Bloc-notes, monsieur. Vos clés restent strictement locales."}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "reply": f"Impossible d'ouvrir config.json : {exc}"}


def launch_app(
    app_query: str,
    dry_run: bool = False,
    browser: str | None = None,
    incognito: bool = False,
) -> dict[str, Any]:
    """
    Universal Windows launcher: opens classic apps, Microsoft Store / UWP apps (ChatGPT,
    Claude, WhatsApp...), Start Menu shortcuts, Windows folders, and websites (in the
    default browser OR a specifically requested browser such as Edge, Chrome, Firefox, Brave,
    with optional private/incognito window support).
    """
    app_id, spec = resolve_app(app_query, browser_hint=browser, incognito_hint=incognito)
    if not spec or not app_id:
        return {
            "ok": False,
            "app": app_query,
            "reply": (
                f"Je n'ai trouvé ni application installée ni dossier correspondant à « {app_query} », monsieur. "
                f"Vous pouvez préciser un nom d'application ou un site (ex. « ouvre chatgpt.com »)."
            ),
        }

    display = spec["display"]

    # 1. Folder
    if spec.get("folder"):
        folder = spec["folder"]
        if not os.path.exists(folder):
            return {"ok": False, "app": display, "reply": f"Le dossier « {folder} » n'existe pas, monsieur."}
        if dry_run:
            return {"ok": True, "dry_run": True, "app": display, "target": folder}
        os.startfile(folder)  # type: ignore[attr-defined]
        return {"ok": True, "app": display, "target": folder, "reply": f"Dossier « {display} » ouvert dans l'Explorateur, monsieur."}

    # 2. Windows Store / UWP AppID via shell:AppsFolder
    if spec.get("appid"):
        target = f"shell:AppsFolder\\{spec['appid']}"
        if dry_run:
            return {"ok": True, "dry_run": True, "app": display, "target": target}
        try:
            subprocess.Popen(["explorer.exe", target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return {"ok": True, "app": display, "target": target, "reply": f"{display} est lancé, monsieur (application Windows)."}
        except Exception as exc:
            return {"ok": False, "app": display, "error": str(exc), "reply": f"Impossible de lancer {display} : {exc}"}

    # 3. Website / Web app (in specifically requested browser OR private window OR default browser)
    if spec.get("url"):
        url = spec["url"]
        req_browser = spec.get("browser")
        want_private = bool(spec.get("incognito"))
        # If incognito requested without specifying a browser, pick first installed Chromium/Firefox browser
        if want_private and not req_browser:
            for cand_b in ("chrome", "edge", "brave", "firefox"):
                if _find_catalog_exe(APP_CATALOG[cand_b]):
                    req_browser = cand_b
                    break
        if req_browser and req_browser in APP_CATALOG:
            b_spec = APP_CATALOG[req_browser]
            b_disp = b_spec["display"]
            b_exe = _find_catalog_exe(b_spec)
            if not b_exe:
                return {
                    "ok": False,
                    "app": display,
                    "browser": b_disp,
                    "reply": f"{b_disp} ne semble pas installé sur cet ordinateur, monsieur.",
                }
            flags = [BROWSER_PRIVATE_FLAGS[req_browser]] if (want_private and req_browser in BROWSER_PRIVATE_FLAGS) else []
            priv_lbl = " (navigation privée)" if flags else ""
            if dry_run:
                return {"ok": True, "dry_run": True, "app": display, "browser": b_disp, "incognito": bool(flags), "flags": flags, "exe": b_exe, "target": url}
            try:
                proc = subprocess.Popen(
                    [b_exe, *flags, url],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
                )
                return {
                    "ok": True,
                    "app": display,
                    "browser": b_disp,
                    "incognito": bool(flags),
                    "flags": flags,
                    "target": url,
                    "pid": proc.pid,
                    "reply": f"J'ouvre {display} dans {b_disp}{priv_lbl}, monsieur.",
                }
            except Exception as exc:
                return {"ok": False, "app": display, "browser": b_disp, "error": str(exc), "reply": f"Impossible d'ouvrir {url} dans {b_disp} : {exc}"}

        if dry_run:
            return {"ok": True, "dry_run": True, "app": display, "target": url}
        try:
            os.startfile(url)  # type: ignore[attr-defined]
            return {"ok": True, "app": display, "target": url, "reply": f"J'ouvre {display} dans votre navigateur par défaut, monsieur."}
        except Exception as exc:
            return {"ok": False, "app": display, "error": str(exc), "reply": f"Impossible d'ouvrir {url} : {exc}"}

    # 4. Start Menu .lnk
    if spec.get("lnk"):
        lnk = spec["lnk"]
        if not os.path.isfile(lnk):
            return {"ok": False, "app": display, "reply": f"Le raccourci pour {display} est introuvable, monsieur."}
        if dry_run:
            return {"ok": True, "dry_run": True, "app": display, "target": lnk}
        os.startfile(lnk)  # type: ignore[attr-defined]
        return {"ok": True, "app": display, "target": lnk, "reply": f"{display} est lancé depuis le menu Démarrer, monsieur."}

    # 5. Classic .exe or ms-settings URI
    uri = spec.get("uri")
    exe_found = _find_catalog_exe(spec)
    if not exe_found:
        return {
            "ok": False,
            "app": display,
            "error": "not_installed",
            "reply": f"{display} ne semble pas installé sur cet ordinateur, monsieur.",
        }

    want_private = bool(spec.get("incognito"))
    b_key = spec.get("browser")
    flags = [BROWSER_PRIVATE_FLAGS[b_key]] if (want_private and b_key in BROWSER_PRIVATE_FLAGS) else []
    priv_lbl = " en navigation privée" if flags else ""

    if dry_run:
        return {"ok": True, "dry_run": True, "app": display, "incognito": bool(flags), "flags": flags, "target": exe_found}

    try:
        if uri and sys.platform == "win32":
            os.startfile(uri)  # type: ignore[attr-defined]
            pid = None
        else:
            proc = subprocess.Popen(
                [exe_found, *flags],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
            )
            pid = proc.pid
        return {
            "ok": True,
            "app": display,
            "incognito": bool(flags),
            "flags": flags,
            "target": exe_found,
            "pid": pid,
            "reply": f"{display} est lancé{priv_lbl}, monsieur (reçu système confirmé).",
        }
    except Exception as exc:
        return {
            "ok": False,
            "app": display,
            "error": str(exc),
            "reply": f"Impossible de lancer {display}, monsieur : {exc}.",
        }


def close_running_app(app_query: str) -> dict[str, Any]:
    """Safely close a non-critical Windows application by name."""
    if sys.platform != "win32":
        return {"ok": False, "reply": "Fermeture d'application disponible sur Windows uniquement."}
    q = _norm(app_query)
    q = re.sub(r"^(l'|le |la |les |application |app |fenetre )", "", q).strip(" ?!.")
    proc_map = {
        "chrome": "chrome",
        "google chrome": "chrome",
        "edge": "msedge",
        "microsoft edge": "msedge",
        "firefox": "firefox",
        "bloc-notes": "notepad",
        "bloc notes": "notepad",
        "notepad": "notepad",
        "calculatrice": "CalculatorApp",
        "calculator": "CalculatorApp",
        "paint": "mspaint",
        "chatgpt": "ChatGPT",
        "claude": "Claude",
        "whatsapp": "WhatsApp",
    }
    target = proc_map.get(q, q)
    target = re.sub(r"[^a-zA-Z0-9 ._-]", "", target).strip()
    if target.lower() in PROTECTED_PROCESSES or not target:
        return {"ok": False, "reply": f"Par sécurité, je refuse de fermer le processus système « {target} », monsieur."}

    ps = (
        f"$p = Get-Process -Name '*{target}*' -ErrorAction SilentlyContinue "
        f"| Where-Object {{ $_.MainWindowHandle -ne 0 -or $_.ProcessName -ieq '{target}' }}; "
        f"if ($p) {{ $n = @($p).Count; $p | Stop-Process -ErrorAction SilentlyContinue; Write-Output $n }} "
        f"else {{ Write-Output 0 }}"
    )
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=8)
    lines = [ln.strip() for ln in (res.stdout or "").splitlines() if ln.strip()]
    count = int(lines[-1]) if (lines and lines[-1].isdigit()) else 0
    if count > 0:
        return {"ok": True, "closed": count, "reply": f"J'ai fermé {app_query} ({count} processus), monsieur."}
    return {"ok": False, "closed": 0, "reply": f"Aucune fenêtre « {app_query} » n'est actuellement ouverte, monsieur."}


PC_SEARCH_SKIP_DIRS = {
    ".git", "node_modules", ".cache", "models", "__pycache__", ".pnpm-store",
    "windows", "program files", "program files (x86)", "programdata", "appdata",
    "application data", "local settings", "cookies", "recent", "$recycle.bin",
    "system volume information", "psautorecover", "msdownld.tmp", "vendor",
}


def search_files_on_pc(query: str, max_results: int = 12) -> dict[str, Any]:
    """Fast bounded search for files across ALL of C:\\ (user profile + custom dirs) and ALL of D:\\."""
    q = _norm(query).strip(" ?!.")
    if len(q) < 2:
        return {"ok": False, "files": [], "reply": "Précisez au moins deux lettres du nom de fichier, monsieur."}
    user_home = Path.home()
    roots: list[Path] = [
        user_home / "Desktop",
        user_home / "Documents",
        user_home / "Downloads",
        user_home / "OneDrive",
        user_home / "Pictures",
        Path(r"D:\\"),
        user_home,
        ROOT_DIR,
    ]
    hits: list[str] = []
    seen_hits: set[str] = set()
    visited_dirs: set[str] = set()
    t0 = time.perf_counter()
    for root in roots:
        if not root.exists():
            continue
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            dp_key = os.path.abspath(dirpath).lower()
            if dp_key in visited_dirs:
                dirnames[:] = []
                continue
            visited_dirs.add(dp_key)
            dirnames[:] = [
                d for d in dirnames
                if not d.startswith(".") and not d.startswith("$")
                and d.lower() not in PC_SEARCH_SKIP_DIRS
                and not os.path.islink(os.path.join(dirpath, d))
            ]
            for fn in filenames:
                if q in _norm(fn):
                    full = str(Path(dirpath) / fn)
                    fl = full.lower()
                    if fl not in seen_hits:
                        seen_hits.add(fl)
                        hits.append(full)
                        if len(hits) >= max_results:
                            break
            if len(hits) >= max_results or (time.perf_counter() - t0) > 3.5:
                break
        if len(hits) >= max_results or (time.perf_counter() - t0) > 3.5:
            break

    if not hits:
        return {"ok": False, "files": [], "reply": f"Je n'ai trouvé aucun fichier contenant « {query} » sur C: et D:, monsieur."}
    names = ", ".join(Path(h).name for h in hits[:5])
    return {
        "ok": True,
        "files": hits,
        "reply": f"J'ai trouvé {len(hits)} fichier(s) sur C: et D: correspondant à « {query} », monsieur : {names}.",
    }


READABLE_TEXT_EXTS = {
    ".txt", ".md", ".markdown", ".py", ".js", ".ts", ".json", ".csv", ".tsv",
    ".html", ".css", ".xml", ".yaml", ".yml", ".ini", ".cfg", ".log", ".ps1", ".bat", ".sql",
}


def read_pc_file_excerpts(query: str, max_files: int = 3, max_chars_per_file: int = 1600) -> dict[str, Any]:
    """Find matching local PC files across C: and D: and extract readable text (.txt/.md/.pdf/.docx/code)."""
    found = search_files_on_pc(query, max_results=12)
    hits = found.get("files") or []
    excerpts: list[dict[str, str]] = []
    for raw_path in hits:
        if len(excerpts) >= max_files:
            break
        p = Path(raw_path)
        ext = p.suffix.lower()
        text = ""
        try:
            if ext in READABLE_TEXT_EXTS:
                text = p.read_text(encoding="utf-8", errors="replace").strip()
            elif ext == ".docx":
                import xml.etree.ElementTree as ET
                import zipfile
                with zipfile.ZipFile(p, "r") as zf:
                    xml_bytes = zf.read("word/document.xml")
                root_el = ET.fromstring(xml_bytes)
                paras = []
                for pel in root_el.iter():
                    if pel.tag.endswith("}p"):
                        ts = [t.text for t in pel.iter() if t.tag.endswith("}t") and t.text]
                        if ts:
                            paras.append("".join(ts))
                text = "\n\n".join(paras).strip()
            elif ext == ".pdf":
                try:
                    import logging
                    import pypdf  # type: ignore[import-not-found]
                    logging.getLogger("pypdf").setLevel(logging.ERROR)
                    reader = pypdf.PdfReader(str(p), strict=False)
                    if not reader.is_encrypted:
                        text = "\n".join((pg.extract_text() or "") for pg in reader.pages[:5]).strip()
                except Exception:
                    continue
            else:
                continue
        except Exception:
            continue
        if text:
            if len(text) > max_chars_per_file:
                text = text[:max_chars_per_file].rsplit(" ", 1)[0] + "…"
            excerpts.append({"name": p.name, "path": str(p), "content": text})

    return {
        "ok": len(excerpts) > 0,
        "query": query,
        "files": excerpts,
        "matched_paths": hits,
    }


def run_powershell_approved(command: str) -> dict[str, Any]:
    """Execute a user-approved PowerShell command and return a concise receipt."""
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", command],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        out = (res.stdout or "").strip()
        err = (res.stderr or "").strip()
        preview = (out or err or "(aucune sortie)")[:260]
        if res.returncode == 0:
            return {"ok": True, "stdout": out, "reply": f"Commande exécutée avec succès, monsieur : {preview}"}
        return {"ok": False, "stderr": err, "reply": f"La commande a retourné une erreur ({res.returncode}), monsieur : {preview}"}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "reply": f"Échec de l'exécution, monsieur : {exc}"}


def control_system_media(action: str) -> dict[str, Any]:
    """Volume, media playback, desktop minimize, and workstation lock."""
    if action == "vol_up":
        hands_mod.press_vk(0xAF, repeat=5)
        return {"ok": True, "reply": "Volume augmenté, monsieur."}
    if action == "vol_down":
        hands_mod.press_vk(0xAE, repeat=5)
        return {"ok": True, "reply": "Volume baissé, monsieur."}
    if action == "vol_mute":
        hands_mod.press_vk(0xAD, repeat=1)
        return {"ok": True, "reply": "Son basculé en muet / actif, monsieur."}
    if action == "media_play_pause":
        hands_mod.press_vk(0xB3, repeat=1)
        return {"ok": True, "reply": "Lecture média basculée, monsieur."}
    if action == "media_next":
        hands_mod.press_vk(0xB0, repeat=1)
        return {"ok": True, "reply": "Piste suivante, monsieur."}
    if action == "media_prev":
        hands_mod.press_vk(0xB1, repeat=1)
        return {"ok": True, "reply": "Piste précédente, monsieur."}
    if action == "show_desktop":
        hands_mod.press_hotkey(["win", "d"])
        return {"ok": True, "reply": "Bureau affiché, monsieur."}
    if action == "lock_pc":
        return hands_mod.lock_workstation()
    return {"ok": False, "reply": f"Action système inconnue ({action}), monsieur."}


def create_workspace_file(filename: str, content: str) -> dict[str, Any]:
    """Safely create a real file inside D:\\Applications\\Jarvis\\workspace\\ and return a receipt."""
    clean_name = re.sub(r'[<>:"/\\|?*]+', "_", (filename or "").strip()).strip(". ")
    if not clean_name:
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        clean_name = f"note-{stamp}.txt"
    if "." not in clean_name:
        clean_name += ".txt"

    WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)
    target = (WORKSPACE_DIR / clean_name).resolve()
    try:
        target.relative_to(WORKSPACE_DIR.resolve())
    except ValueError:
        return {"ok": False, "error": "invalid_path", "reply": "Chemin de fichier refusé par sécurité, monsieur."}

    target.write_text(content or "", encoding="utf-8")
    size = target.stat().st_size
    rel = target.relative_to(ROOT_DIR).as_posix()
    return {
        "ok": True,
        "path": rel,
        "abs_path": str(target),
        "bytes": size,
        "reply": f"Le fichier « {rel} » ({size} octets) est bien écrit sur le disque, monsieur.",
    }


def list_workspace_files() -> list[dict[str, Any]]:
    if not WORKSPACE_DIR.exists():
        return []
    out = []
    for p in sorted(WORKSPACE_DIR.iterdir()):
        if p.is_file():
            st = p.stat()
            out.append({
                "name": p.name,
                "path": p.relative_to(ROOT_DIR).as_posix(),
                "bytes": st.st_size,
                "modified": datetime.datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
            })
    return out


# =============================================================================
# HABIT TRACKER (DHAIBuilds HUD Widget — persisted locally in data/habits.json)
# =============================================================================
DEFAULT_HABITS = [
    {"id": "deep-work", "title": "Bloc travail profond (90 min)", "done_dates": []},
    {"id": "sport", "title": "Activité physique / marche", "done_dates": []},
    {"id": "lecture", "title": "Lecture ou veille (20 min)", "done_dates": []},
    {"id": "notes", "title": "Revue des notes Pytt", "done_dates": []},
]


def _today_str() -> str:
    return datetime.date.today().isoformat()


def load_habits() -> list[dict[str, Any]]:
    if not HABITS_FILE.exists():
        save_habits(DEFAULT_HABITS)
        return [dict(h, done_dates=list(h["done_dates"])) for h in DEFAULT_HABITS]
    try:
        data = json.loads(HABITS_FILE.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return data
    except Exception:
        pass
    return [dict(h, done_dates=list(h["done_dates"])) for h in DEFAULT_HABITS]


def save_habits(habits: list[dict[str, Any]]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = HABITS_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(habits, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, HABITS_FILE)


def habits_payload() -> dict[str, Any]:
    today = _today_str()
    habits = load_habits()
    enriched = []
    done_today = 0
    for h in habits:
        dates = set(h.get("done_dates") or [])
        is_done = today in dates
        if is_done:
            done_today += 1
        # Compute consecutive streak up to today/yesterday
        streak = 0
        cursor = datetime.date.today()
        if cursor.isoformat() not in dates:
            cursor -= datetime.timedelta(days=1)
        while cursor.isoformat() in dates:
            streak += 1
            cursor -= datetime.timedelta(days=1)
        enriched.append({
            "id": h["id"],
            "title": h["title"],
            "done_today": is_done,
            "streak": streak,
        })
    return {
        "date": today,
        "done_today": done_today,
        "total": len(enriched),
        "habits": enriched,
    }


def toggle_habit(habit_id_or_name: str, force_state: bool | None = None) -> dict[str, Any]:
    today = _today_str()
    habits = load_habits()
    target_norm = _norm(habit_id_or_name)
    matched = None
    for h in habits:
        if h["id"] == habit_id_or_name or _norm(h["title"]) == target_norm:
            matched = h
            break
    if not matched:
        for h in habits:
            if target_norm and (target_norm in _norm(h["title"]) or _norm(h["title"]) in target_norm):
                matched = h
                break
    if not matched:
        return {"ok": False, "error": "not_found", "reply": f"Je ne trouve aucune habitude correspondant à « {habit_id_or_name} », monsieur."}

    dates = list(matched.get("done_dates") or [])
    currently_done = today in dates
    new_state = (not currently_done) if force_state is None else bool(force_state)
    if new_state and today not in dates:
        dates.append(today)
    elif not new_state and today in dates:
        dates = [d for d in dates if d != today]
    matched["done_dates"] = sorted(set(dates))
    save_habits(habits)
    payload = habits_payload()
    verb = "validée" if new_state else "décochée"
    return {
        "ok": True,
        "habit": matched["title"],
        "done_today": new_state,
        "habits_state": payload,
        "reply": f"Habitude « {matched['title']} » {verb} pour aujourd'hui, monsieur ({payload['done_today']}/{payload['total']}).",
    }


def add_habit(title: str) -> dict[str, Any]:
    clean = " ".join((title or "").strip().split())
    if not clean:
        return {"ok": False, "error": "empty_title", "reply": "Le nom de l'habitude est vide, monsieur."}
    habits = load_habits()
    slug = re.sub(r"[^a-z0-9]+", "-", _norm(clean)).strip("-") or f"habit-{len(habits)+1}"
    existing_ids = {h["id"] for h in habits}
    base_slug = slug
    i = 2
    while slug in existing_ids:
        slug = f"{base_slug}-{i}"
        i += 1
    habits.append({"id": slug, "title": clean[0].upper() + clean[1:], "done_dates": []})
    save_habits(habits)
    payload = habits_payload()
    return {
        "ok": True,
        "id": slug,
        "habits_state": payload,
        "reply": f"Nouvelle habitude ajoutée au suivi : « {clean} », monsieur.",
    }


def remove_habit(habit_id: str) -> dict[str, Any]:
    habits = load_habits()
    before = len(habits)
    habits = [h for h in habits if h["id"] != habit_id]
    if len(habits) == before:
        return {"ok": False, "error": "not_found"}
    save_habits(habits)
    return {"ok": True, "habits_state": habits_payload()}


# =============================================================================
# LOCAL SYSTEM TELEMETRY (disk + memory on Windows via stdlib ctypes)
# =============================================================================
def get_system_stats() -> dict[str, Any]:
    stats: dict[str, Any] = {"platform": sys.platform, "drives": {}}
    for drive in ("C:", "D:"):
        try:
            usage = shutil.disk_usage(drive + "\\")
            stats["drives"][drive] = {
                "free_gb": round(usage.free / (1024**3), 1),
                "total_gb": round(usage.total / (1024**3), 1),
                "used_pct": round((usage.used / usage.total) * 100, 1) if usage.total else 0.0,
            }
        except Exception:
            pass

    if sys.platform == "win32":
        try:
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            mem = MEMORYSTATUSEX()
            mem.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
                stats["ram"] = {
                    "used_pct": int(mem.dwMemoryLoad),
                    "total_gb": round(mem.ullTotalPhys / (1024**3), 1),
                    "avail_gb": round(mem.ullAvailPhys / (1024**3), 1),
                }
        except Exception:
            pass
    return stats


# =============================================================================
# BUILT-IN OFFLINE GEO GAZETTEER FOR VOICE MAPS (ZERO EXTERNAL NETWORK)
# =============================================================================
PLACES_DB: dict[str, dict[str, Any]] = {
    "tokyo": {"name": "Tokyo, Japon", "lat": 35.6762, "lon": 139.6503, "zoom": 10, "region": "Asie de l'Est"},
    "california": {"name": "Californie, États-Unis", "lat": 36.7783, "lon": -119.4179, "zoom": 6, "region": "Amérique du Nord"},
    "californie": {"name": "Californie, États-Unis", "lat": 36.7783, "lon": -119.4179, "zoom": 6, "region": "Amérique du Nord"},
    "paris": {"name": "Paris, France", "lat": 48.8566, "lon": 2.3522, "zoom": 11, "region": "Europe"},
    "lyon": {"name": "Lyon, France", "lat": 45.7640, "lon": 4.8357, "zoom": 11, "region": "Europe"},
    "marseille": {"name": "Marseille, France", "lat": 43.2965, "lon": 5.3698, "zoom": 11, "region": "Europe"},
    "annecy": {"name": "Annecy, France", "lat": 45.8992, "lon": 6.1294, "zoom": 11, "region": "Europe"},
    "londres": {"name": "Londres, Royaume-Uni", "lat": 51.5072, "lon": -0.1276, "zoom": 10, "region": "Europe"},
    "london": {"name": "Londres, Royaume-Uni", "lat": 51.5072, "lon": -0.1276, "zoom": 10, "region": "Europe"},
    "new york": {"name": "New York, États-Unis", "lat": 40.7128, "lon": -74.0060, "zoom": 10, "region": "Amérique du Nord"},
    "san francisco": {"name": "San Francisco, Californie", "lat": 37.7749, "lon": -122.4194, "zoom": 11, "region": "Amérique du Nord"},
    "los angeles": {"name": "Los Angeles, Californie", "lat": 34.0522, "lon": -118.2437, "zoom": 10, "region": "Amérique du Nord"},
    "montreal": {"name": "Montréal, Canada", "lat": 45.5017, "lon": -73.5673, "zoom": 10, "region": "Amérique du Nord"},
    "france": {"name": "France", "lat": 46.2276, "lon": 2.2137, "zoom": 6, "region": "Europe"},
    "japon": {"name": "Japon", "lat": 36.2048, "lon": 138.2529, "zoom": 5, "region": "Asie de l'Est"},
    "japan": {"name": "Japon", "lat": 36.2048, "lon": 138.2529, "zoom": 5, "region": "Asie de l'Est"},
    "berlin": {"name": "Berlin, Allemagne", "lat": 52.5200, "lon": 13.4050, "zoom": 10, "region": "Europe"},
    "rome": {"name": "Rome, Italie", "lat": 41.9028, "lon": 12.4964, "zoom": 10, "region": "Europe"},
    "madrid": {"name": "Madrid, Espagne", "lat": 40.4168, "lon": -3.7038, "zoom": 10, "region": "Europe"},
    "barcelone": {"name": "Barcelone, Espagne", "lat": 41.3874, "lon": 2.1686, "zoom": 10, "region": "Europe"},
    "dubai": {"name": "Dubaï, Émirats arabes unis", "lat": 25.2048, "lon": 55.2708, "zoom": 10, "region": "Moyen-Orient"},
    "sydney": {"name": "Sydney, Australie", "lat": -33.8688, "lon": 151.2093, "zoom": 10, "region": "Océanie"},
    "seoul": {"name": "Séoul, Corée du Sud", "lat": 37.5665, "lon": 126.9780, "zoom": 10, "region": "Asie de l'Est"},
    "singapour": {"name": "Singapour", "lat": 1.3521, "lon": 103.8198, "zoom": 11, "region": "Asie du Sud-Est"},
    "singapore": {"name": "Singapour", "lat": 1.3521, "lon": 103.8198, "zoom": 11, "region": "Asie du Sud-Est"},
    "geneve": {"name": "Genève, Suisse", "lat": 46.2044, "lon": 6.1432, "zoom": 11, "region": "Europe"},
    "bruxelles": {"name": "Bruxelles, Belgique", "lat": 50.8503, "lon": 4.3517, "zoom": 11, "region": "Europe"},
    "casablanca": {"name": "Casablanca, Maroc", "lat": 33.5731, "lon": -7.5898, "zoom": 10, "region": "Afrique du Nord"},
    "rio": {"name": "Rio de Janeiro, Brésil", "lat": -22.9068, "lon": -43.1729, "zoom": 10, "region": "Amérique du Sud"},
    "monde": {"name": "Planisphère mondial", "lat": 20.0, "lon": 0.0, "zoom": 2, "region": "Global"},
}


def lookup_place(query: str) -> dict[str, Any]:
    q = _norm(query)
    q = re.sub(r"^(de la |de l'|du |de |des |d'|of |the )", "", q).strip(" ?!.,")
    if q in PLACES_DB:
        return dict(PLACES_DB[q], exact=True)
    for key, val in PLACES_DB.items():
        if key in q or (len(q) >= 3 and q in key):
            return dict(val, exact=True)
    # Unknown place still opens cleanly with deterministic pseudo-coordinates + clear label
    return {
        "name": query.strip().title() or "Monde",
        "lat": 45.7640,
        "lon": 4.8357,
        "zoom": 4,
        "region": "Localisation personnalisée (hors-ligne)",
        "exact": False,
    }


def _startup_shortcut_path() -> Path:
    appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "Pytt.lnk"


def get_windows_autostart_status() -> dict[str, Any]:
    lnk = _startup_shortcut_path()
    return {
        "enabled": lnk.exists(),
        "path": str(lnk),
        "script": str(ROOT_DIR / "startup_pytt.ps1"),
    }


def set_windows_autostart(enabled: bool) -> dict[str, Any]:
    """Enable or disable automatic silent Pytt launch at Windows sign-in."""
    lnk = _startup_shortcut_path()
    script = ROOT_DIR / "startup_pytt.ps1"
    ico = ROOT_DIR / "viewer" / "pytt.ico"
    if not enabled:
        if lnk.exists():
            try:
                lnk.unlink()
            except OSError as exc:
                return {"ok": False, "enabled": True, "error": str(exc), "reply": f"Impossible de désactiver le démarrage automatique : {exc}"}
        return {
            "ok": True,
            "enabled": False,
            "path": str(lnk),
            "reply": "Démarrage automatique avec Windows désactivé, monsieur.",
        }

    frozen_comp = pytt_paths.EXE_DIR / "PyttCompanion.exe"
    lnk.parent.mkdir(parents=True, exist_ok=True)
    if pytt_paths.IS_FROZEN and frozen_comp.exists():
        ps_cmd = (
            "$ws = New-Object -ComObject WScript.Shell; "
            f"$s = $ws.CreateShortcut('{str(lnk).replace(chr(39), chr(39)*2)}'); "
            f"$s.TargetPath = '{str(frozen_comp).replace(chr(39), chr(39)*2)}'; "
            f"$s.WorkingDirectory = '{str(pytt_paths.EXE_DIR).replace(chr(39), chr(39)*2)}'; "
            f"$s.IconLocation = '{str(frozen_comp).replace(chr(39), chr(39)*2)},0'; "
            "$s.Description = 'Pytt — Assistant IA local & logo flottant'; "
            "$s.Save();"
        )
    else:
        if not script.exists():
            return {"ok": False, "enabled": False, "reply": "Script startup_pytt.ps1 introuvable, monsieur."}
        ico = pytt_paths.VIEWER_DIR / "pytt.ico"
        ps_cmd = (
            "$ws = New-Object -ComObject WScript.Shell; "
            f"$s = $ws.CreateShortcut('{str(lnk).replace(chr(39), chr(39)*2)}'); "
            "$s.TargetPath = 'powershell.exe'; "
            f"$s.Arguments = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File \"{str(script)}\"'; "
            f"$s.WorkingDirectory = '{str(ROOT_DIR).replace(chr(39), chr(39)*2)}'; "
            f"$s.IconLocation = '{str(ico).replace(chr(39), chr(39)*2)},0'; "
            "$s.Description = 'Pytt — Assistant IA local & logo flottant'; "
            "$s.Save();"
        )
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            timeout=15,
            creationflags=0x08000000 if os.name == "nt" else 0,
        )
        ok = res.returncode == 0 and lnk.exists()
        if ok:
            return {
                "ok": True,
                "enabled": True,
                "path": str(lnk),
                "reply": "Démarrage automatique avec Windows activé, monsieur : Ollama, Pytt et le logo flottant se lanceront discrètement dès l'allumage.",
            }
        err = (res.stderr or res.stdout or "erreur inconnue").strip()[:200]
        return {"ok": False, "enabled": lnk.exists(), "error": err, "reply": f"Échec de l'activation du démarrage automatique : {err}"}
    except Exception as exc:
        return {"ok": False, "enabled": lnk.exists(), "error": str(exc), "reply": f"Erreur démarrage automatique : {exc}"}
