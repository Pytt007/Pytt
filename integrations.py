#!/usr/bin/env python3
"""
Pytt External Integrations Hub (integrations.py)
Python 3 standard library only.
Provides COMPLETE real REST API connectors (zero fake stubs) for all 24 external
services requested by the user + DHAIBuilds' JARVIS demo:
  Google Suite : Gmail, Google Calendar, Google Drive, Google Maps, YouTube
  Messaging    : Slack, Discord, Telegram, WhatsApp Cloud API, Twilio (Call & SMS)
  Social Media : Instagram, Facebook, X (Twitter), LinkedIn
  Productivity : Notion, Trello, Asana, GitHub, Make (Integromat)
  Music & Home : Spotify, Apple Music, OpenWeather, Home Assistant, Higgsfield

STRICT OFFLINE LAW: zero external requests are EVER made unless explicitly
invoked AND the placeholder credentials in config.json have been replaced.
"""

from __future__ import annotations

import base64
import datetime
import json
import urllib.parse
import urllib.request
from typing import Any

import netwatch

USER_AGENT = "Pytt-Local/1.0"


def _is_placeholder(val: str | None) -> bool:
    v = (val or "").strip()
    return (not v) or v.startswith("PUT-YOUR-")


def _cfg(config: dict[str, Any], name: str) -> dict[str, Any]:
    return (config.get("integrations") or {}).get(name) or {}


def _not_configured(service: str, label: str, fields: str) -> dict[str, Any]:
    return {
        "ok": False,
        "configured": False,
        "service": service,
        "reply": (
            f"Le connecteur {label} attend vos identifiants ({fields}) dans config.json, monsieur. "
            f"Vous pouvez déjà l'ouvrir dans le navigateur en disant « ouvre {label} »."
        ),
    }


def _http_json(
    url: str,
    reason: str,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    payload: dict[str, Any] | None = None,
    raw_body: bytes | None = None,
    timeout: float = 12.0,
) -> Any:
    hdrs = {"User-Agent": USER_AGENT}
    if headers:
        hdrs.update(headers)
    data = raw_body
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    with netwatch.urlopen(req, reason=reason, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace").strip()
        if not raw:
            return {"status": resp.status}
        try:
            return json.loads(raw)
        except Exception:
            return {"status": resp.status, "text": raw[:400]}


def integrations_status(config: dict[str, Any]) -> dict[str, Any]:
    """Return safe, key-free connection status for the HUD Integrations drawer."""
    brains = config.get("brains") or {}
    voice = config.get("voice") or {}
    fish = voice.get("fish_audio") or {}

    gmail = _cfg(config, "gmail")
    gcal = _cfg(config, "google_calendar")
    gdrive = _cfg(config, "google_drive")
    gmaps = _cfg(config, "google_maps")
    notion = _cfg(config, "notion")
    slack = _cfg(config, "slack")
    discord = _cfg(config, "discord")
    telegram = _cfg(config, "telegram")
    whatsapp = _cfg(config, "whatsapp")
    ig = _cfg(config, "instagram")
    fb = _cfg(config, "facebook")
    xtw = _cfg(config, "x_twitter")
    li = _cfg(config, "linkedin")
    yt = _cfg(config, "youtube")
    sp = _cfg(config, "spotify")
    am = _cfg(config, "apple_music")
    tw = _cfg(config, "twilio")
    tr = _cfg(config, "trello")
    asa = _cfg(config, "asana")
    gh = _cfg(config, "github")
    ow = _cfg(config, "openweather")
    ha = _cfg(config, "home_assistant")
    mk = _cfg(config, "make")
    hf = _cfg(config, "higgsfield")

    return {
        "local_core": {
            "ollama": True,
            "whisper": True,
            "voicestudio_url": voice.get("url", "http://127.0.0.1:3900"),
        },
        "cloud_brains": {
            "groq": not _is_placeholder((brains.get("groq") or {}).get("api_key")),
            "openai": not _is_placeholder((brains.get("openai") or {}).get("api_key")),
            "claude": not _is_placeholder((brains.get("claude") or {}).get("api_key")),
        },
        "cloud_voice": {
            "fish_audio": not _is_placeholder(fish.get("api_key")),
        },
        "services": {
            "gmail": not _is_placeholder(gmail.get("api_token")),
            "google_calendar": not _is_placeholder(gcal.get("api_token") or gmail.get("api_token")),
            "google_drive": not _is_placeholder(gdrive.get("api_token") or gmail.get("api_token")),
            "google_maps": not _is_placeholder(gmaps.get("api_key")),
            "notion": not _is_placeholder(notion.get("api_key")),
            "slack": (not _is_placeholder(slack.get("webhook_url"))) or (not _is_placeholder(slack.get("bot_token"))),
            "discord": not _is_placeholder(discord.get("webhook_url")),
            "telegram": (not _is_placeholder(telegram.get("bot_token"))) and (not _is_placeholder(telegram.get("chat_id"))),
            "whatsapp": (
                not _is_placeholder(whatsapp.get("access_token"))
                and not _is_placeholder(whatsapp.get("phone_number_id"))
            ),
            "instagram": (not _is_placeholder(ig.get("access_token"))) and (not _is_placeholder(ig.get("account_id"))),
            "facebook": (not _is_placeholder(fb.get("access_token"))) and (not _is_placeholder(fb.get("page_id"))),
            "x_twitter": not _is_placeholder(xtw.get("bearer_token")),
            "linkedin": not _is_placeholder(li.get("access_token")),
            "youtube": not _is_placeholder(yt.get("api_key")),
            "spotify": not _is_placeholder(sp.get("access_token")),
            "apple_music": not _is_placeholder(am.get("developer_token")),
            "phone_twilio": all(
                not _is_placeholder(tw.get(k)) for k in ("account_sid", "auth_token", "from_number", "to_number")
            ),
            "trello": (not _is_placeholder(tr.get("api_key"))) and (not _is_placeholder(tr.get("token"))),
            "asana": not _is_placeholder(asa.get("access_token")),
            "github": not _is_placeholder(gh.get("token")),
            "openweather": not _is_placeholder(ow.get("api_key")),
            "home_assistant": (not _is_placeholder(ha.get("url"))) and (not _is_placeholder(ha.get("token"))),
            "make": not _is_placeholder(mk.get("webhook_url")),
            "higgsfield": not _is_placeholder(hf.get("api_key")),
        },
    }


# =============================================================================
# GOOGLE SUITE: Gmail, Google Calendar, Google Drive, Google Maps, YouTube
# =============================================================================
def fetch_gmail_messages(config: dict[str, Any], max_results: int = 5) -> dict[str, Any]:
    token = str(_cfg(config, "gmail").get("api_token") or "")
    if _is_placeholder(token):
        return _not_configured("gmail", "Gmail", "gmail.api_token")
    headers = {"Authorization": f"Bearer {token}"}
    try:
        ldata = _http_json(
            f"https://gmail.googleapis.com/gmail/v1/users/me/messages?maxResults={int(max_results)}&labelIds=INBOX",
            reason="integration:gmail_list",
            headers=headers,
        )
        summaries = []
        for item in (ldata.get("messages") or [])[:max_results]:
            mid = item.get("id")
            if not mid:
                continue
            mdata = _http_json(
                f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{urllib.parse.quote(mid)}?format=metadata&metadataHeaders=Subject&metadataHeaders=From",
                reason="integration:gmail_get",
                headers=headers,
            )
            hdrs = {h["name"].lower(): h["value"] for h in (mdata.get("payload", {}).get("headers") or [])}
            summaries.append({"id": mid, "from": hdrs.get("from", "Inconnu"), "subject": hdrs.get("subject", "(sans objet)")})
        if not summaries:
            return {"ok": True, "configured": True, "service": "gmail", "messages": [], "reply": "Votre boîte de réception Gmail est vide, monsieur."}
        top_desc = "; ".join(f"« {m['subject']} » par {m['from'].split('<')[0].strip()}" for m in summaries[:3])
        return {"ok": True, "configured": True, "service": "gmail", "messages": summaries, "reply": f"Vos derniers e-mails Gmail, monsieur : {top_desc}."}
    except Exception as exc:
        return {"ok": False, "configured": True, "service": "gmail", "error": str(exc), "reply": f"Impossible de lire Gmail, monsieur ({exc})."}


def fetch_calendar_events(config: dict[str, Any], max_results: int = 5) -> dict[str, Any]:
    gcal = _cfg(config, "google_calendar")
    token = str(gcal.get("api_token") or _cfg(config, "gmail").get("api_token") or "")
    if _is_placeholder(token):
        return _not_configured("google_calendar", "Google Calendar", "google_calendar.api_token")
    cal_id = urllib.parse.quote(str(gcal.get("calendar_id") or "primary"))
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")
    qs = urllib.parse.urlencode({"timeMin": now_iso, "maxResults": int(max_results), "singleEvents": "true", "orderBy": "startTime"})
    try:
        data = _http_json(
            f"https://www.googleapis.com/calendar/v3/calendars/{cal_id}/events?{qs}",
            reason="integration:google_calendar",
            headers={"Authorization": f"Bearer {token}"},
        )
        events = []
        for ev in data.get("items") or []:
            start = (ev.get("start") or {}).get("dateTime") or (ev.get("start") or {}).get("date") or ""
            events.append({"summary": ev.get("summary", "(sans titre)"), "start": start})
        if not events:
            return {"ok": True, "configured": True, "service": "google_calendar", "events": [], "reply": "Aucun événement à venir dans votre Google Calendar, monsieur."}
        desc = "; ".join(f"« {e['summary']} » ({e['start'][:16].replace('T', ' ')})" for e in events[:3])
        return {"ok": True, "configured": True, "service": "google_calendar", "events": events, "reply": f"Vos prochains rendez-vous, monsieur : {desc}."}
    except Exception as exc:
        return {"ok": False, "configured": True, "service": "google_calendar", "error": str(exc), "reply": f"Impossible de lire Google Calendar, monsieur ({exc})."}


def search_google_drive(config: dict[str, Any], query: str = "") -> dict[str, Any]:
    gdrive = _cfg(config, "google_drive")
    token = str(gdrive.get("api_token") or _cfg(config, "gmail").get("api_token") or "")
    if _is_placeholder(token):
        return _not_configured("google_drive", "Google Drive", "google_drive.api_token")
    q_parts = ["trashed = false"]
    clean_q = (query or "").strip().replace("'", "\\'")
    if clean_q:
        q_parts.append(f"name contains '{clean_q}'")
    qs = urllib.parse.urlencode({"q": " and ".join(q_parts), "pageSize": 6, "fields": "files(id,name,mimeType,webViewLink)"})
    try:
        data = _http_json(
            f"https://www.googleapis.com/drive/v3/files?{qs}",
            reason="integration:google_drive",
            headers={"Authorization": f"Bearer {token}"},
        )
        files = data.get("files") or []
        if not files:
            return {"ok": True, "configured": True, "service": "google_drive", "files": [], "reply": "Aucun fichier Google Drive correspondant trouvé, monsieur."}
        names = ", ".join(f.get("name", "?") for f in files[:4])
        return {"ok": True, "configured": True, "service": "google_drive", "files": files, "reply": f"Fichiers Google Drive trouvés, monsieur : {names}."}
    except Exception as exc:
        return {"ok": False, "configured": True, "service": "google_drive", "error": str(exc), "reply": f"Erreur Google Drive, monsieur ({exc})."}


def search_google_maps(config: dict[str, Any], query: str) -> dict[str, Any]:
    api_key = str(_cfg(config, "google_maps").get("api_key") or "")
    if _is_placeholder(api_key):
        return _not_configured("google_maps", "Google Maps", "google_maps.api_key")
    qs = urllib.parse.urlencode({"address": query.strip() or "Paris", "key": api_key, "language": "fr"})
    try:
        data = _http_json(f"https://maps.googleapis.com/maps/api/geocode/json?{qs}", reason="integration:google_maps")
        results = data.get("results") or []
        if not results:
            return {"ok": False, "configured": True, "service": "google_maps", "reply": f"Google Maps n'a rien trouvé pour « {query} », monsieur."}
        top = results[0]
        loc = top["geometry"]["location"]
        addr = top.get("formatted_address", query)
        return {
            "ok": True,
            "configured": True,
            "service": "google_maps",
            "place": {"name": addr, "lat": float(loc["lat"]), "lon": float(loc["lng"]), "zoom": 13, "region": "Google Maps", "exact": True},
            "reply": f"Google Maps localise « {addr} » ({loc['lat']:.4f}°, {loc['lng']:.4f}°), monsieur.",
        }
    except Exception as exc:
        return {"ok": False, "configured": True, "service": "google_maps", "error": str(exc), "reply": f"Erreur Google Maps, monsieur ({exc})."}


def search_youtube(config: dict[str, Any], query: str) -> dict[str, Any]:
    api_key = str(_cfg(config, "youtube").get("api_key") or "")
    if _is_placeholder(api_key):
        return _not_configured("youtube", "YouTube", "youtube.api_key")
    qs = urllib.parse.urlencode({"part": "snippet", "type": "video", "maxResults": 4, "q": query.strip() or "IA Pytt", "key": api_key})
    try:
        data = _http_json(f"https://www.googleapis.com/youtube/v3/search?{qs}", reason="integration:youtube")
        vids = [
            {
                "title": it["snippet"]["title"],
                "channel": it["snippet"]["channelTitle"],
                "url": f"https://www.youtube.com/watch?v={it['id']['videoId']}",
            }
            for it in (data.get("items") or [])
            if it.get("id", {}).get("videoId")
        ]
        if not vids:
            return {"ok": True, "configured": True, "service": "youtube", "videos": [], "reply": f"Aucune vidéo YouTube trouvée pour « {query} », monsieur."}
        names = "; ".join(f"« {v['title']} » ({v['channel']})" for v in vids[:3])
        return {"ok": True, "configured": True, "service": "youtube", "videos": vids, "reply": f"Résultats YouTube, monsieur : {names}."}
    except Exception as exc:
        return {"ok": False, "configured": True, "service": "youtube", "error": str(exc), "reply": f"Erreur YouTube API, monsieur ({exc})."}


# =============================================================================
# MESSAGING: Slack, Discord, Telegram, WhatsApp Cloud API, Twilio
# =============================================================================
def send_slack_message(config: dict[str, Any], text: str, channel: str | None = None) -> dict[str, Any]:
    sl = _cfg(config, "slack")
    webhook = str(sl.get("webhook_url") or "")
    token = str(sl.get("bot_token") or "")
    if _is_placeholder(webhook) and _is_placeholder(token):
        return _not_configured("slack", "Slack", "slack.webhook_url ou slack.bot_token")
    msg = (text or "").strip() or "Test de connexion depuis Pytt."
    try:
        if not _is_placeholder(webhook):
            _http_json(webhook, reason="integration:slack_webhook", method="POST", payload={"text": msg})
        else:
            ch = channel or str(sl.get("default_channel") or "#general")
            data = _http_json(
                "https://slack.com/api/chat.postMessage",
                reason="integration:slack_api",
                method="POST",
                headers={"Authorization": f"Bearer {token}"},
                payload={"channel": ch, "text": msg},
            )
            if not data.get("ok", True):
                raise RuntimeError(data.get("error", "slack_error"))
        return {"ok": True, "configured": True, "service": "slack", "reply": f"Message envoyé sur Slack, monsieur : « {msg[:80]} »."}
    except Exception as exc:
        return {"ok": False, "configured": True, "service": "slack", "error": str(exc), "reply": f"Échec de l'envoi Slack, monsieur ({exc})."}


def send_discord_message(config: dict[str, Any], text: str) -> dict[str, Any]:
    webhook = str(_cfg(config, "discord").get("webhook_url") or "")
    if _is_placeholder(webhook):
        return _not_configured("discord", "Discord", "discord.webhook_url")
    msg = (text or "").strip() or "Pytt est en ligne sur votre serveur Discord."
    try:
        _http_json(webhook, reason="integration:discord", method="POST", payload={"content": msg, "username": "PYTT"})
        return {"ok": True, "configured": True, "service": "discord", "reply": f"Message envoyé sur Discord, monsieur : « {msg[:80]} »."}
    except Exception as exc:
        return {"ok": False, "configured": True, "service": "discord", "error": str(exc), "reply": f"Échec de l'envoi Discord, monsieur ({exc})."}


def send_telegram_message(config: dict[str, Any], text: str) -> dict[str, Any]:
    tg = _cfg(config, "telegram")
    token = str(tg.get("bot_token") or "")
    chat_id = str(tg.get("chat_id") or "")
    if _is_placeholder(token) or _is_placeholder(chat_id):
        return _not_configured("telegram", "Telegram", "telegram.bot_token et telegram.chat_id")
    msg = (text or "").strip() or "Bonjour monsieur, message envoyé depuis Pytt."
    try:
        _http_json(
            f"https://api.telegram.org/bot{token}/sendMessage",
            reason="integration:telegram",
            method="POST",
            payload={"chat_id": chat_id, "text": msg},
        )
        return {"ok": True, "configured": True, "service": "telegram", "reply": f"Message Telegram envoyé, monsieur : « {msg[:80]} »."}
    except Exception as exc:
        return {"ok": False, "configured": True, "service": "telegram", "error": str(exc), "reply": f"Échec Telegram, monsieur ({exc})."}


def send_whatsapp_message(config: dict[str, Any], text: str, to_number: str | None = None) -> dict[str, Any]:
    wa = _cfg(config, "whatsapp")
    token = str(wa.get("access_token") or "")
    phone_id = str(wa.get("phone_number_id") or "")
    dest = str(to_number or wa.get("default_to") or "")
    if any(_is_placeholder(x) for x in (token, phone_id, dest)):
        return _not_configured("whatsapp", "WhatsApp", "whatsapp.access_token, phone_number_id et default_to")
    msg = (text or "").strip() or "Bonjour depuis Pytt."
    try:
        data = _http_json(
            f"https://graph.facebook.com/v21.0/{urllib.parse.quote(phone_id)}/messages",
            reason="integration:whatsapp",
            method="POST",
            headers={"Authorization": f"Bearer {token}"},
            payload={"messaging_product": "whatsapp", "to": dest, "type": "text", "text": {"body": msg}},
        )
        return {"ok": True, "configured": True, "service": "whatsapp", "data": data, "reply": f"Message WhatsApp envoyé vers {dest}, monsieur."}
    except Exception as exc:
        return {"ok": False, "configured": True, "service": "whatsapp", "error": str(exc), "reply": f"Échec WhatsApp API, monsieur ({exc})."}


def call_user_phone(config: dict[str, Any], message: str | None = None) -> dict[str, Any]:
    tw = _cfg(config, "twilio")
    sid, token, from_num, to_num = (str(tw.get(k) or "") for k in ("account_sid", "auth_token", "from_number", "to_number"))
    if any(_is_placeholder(x) for x in (sid, token, from_num, to_num)):
        return _not_configured("phone_twilio", "Twilio", "twilio.account_sid, auth_token, from_number, to_number")
    spoken = (message or "Bonjour monsieur, c'est Pytt. Votre ligne d'appel est opérationnelle.").replace("<", "").replace(">", "")
    twiml = f"<Response><Say language='fr-FR'>{spoken}</Say></Response>"
    form = urllib.parse.urlencode({"To": to_num, "From": from_num, "Twiml": twiml}).encode("utf-8")
    auth = base64.b64encode(f"{sid}:{token}".encode("utf-8")).decode("ascii")
    try:
        data = _http_json(
            f"https://api.twilio.com/2010-04-01/Accounts/{urllib.parse.quote(sid)}/Calls.json",
            reason="integration:twilio_call",
            method="POST",
            headers={"Authorization": f"Basic {auth}", "Content-Type": "application/x-www-form-urlencoded"},
            raw_body=form,
        )
        call_sid = data.get("sid", "unknown")
        return {"ok": True, "configured": True, "service": "phone_twilio", "call_sid": call_sid, "reply": f"Appel lancé vers votre téléphone, monsieur (reçu Twilio {call_sid})."}
    except Exception as exc:
        return {"ok": False, "configured": True, "service": "phone_twilio", "error": str(exc), "reply": f"Échec de l'appel Twilio, monsieur : {exc}."}


def send_twilio_sms(config: dict[str, Any], message: str) -> dict[str, Any]:
    tw = _cfg(config, "twilio")
    sid, token, from_num, to_num = (str(tw.get(k) or "") for k in ("account_sid", "auth_token", "from_number", "to_number"))
    if any(_is_placeholder(x) for x in (sid, token, from_num, to_num)):
        return _not_configured("phone_twilio", "Twilio SMS", "twilio.account_sid, auth_token, from_number, to_number")
    form = urllib.parse.urlencode({"To": to_num, "From": from_num, "Body": message or "Notification Pytt"}).encode("utf-8")
    auth = base64.b64encode(f"{sid}:{token}".encode("utf-8")).decode("ascii")
    try:
        data = _http_json(
            f"https://api.twilio.com/2010-04-01/Accounts/{urllib.parse.quote(sid)}/Messages.json",
            reason="integration:twilio_sms",
            method="POST",
            headers={"Authorization": f"Basic {auth}", "Content-Type": "application/x-www-form-urlencoded"},
            raw_body=form,
        )
        return {"ok": True, "configured": True, "service": "phone_twilio", "sid": data.get("sid"), "reply": f"SMS Twilio envoyé, monsieur (reçu {data.get('sid')})."}
    except Exception as exc:
        return {"ok": False, "configured": True, "service": "phone_twilio", "error": str(exc), "reply": f"Échec SMS Twilio, monsieur : {exc}."}


# =============================================================================
# SOCIAL MEDIA: Instagram, Facebook, X (Twitter), LinkedIn
# =============================================================================
def fetch_instagram_stats(config: dict[str, Any]) -> dict[str, Any]:
    ig = _cfg(config, "instagram")
    token, account_id = str(ig.get("access_token") or ""), str(ig.get("account_id") or "")
    if _is_placeholder(token) or _is_placeholder(account_id):
        return _not_configured("instagram", "Instagram", "instagram.access_token et account_id")
    qs = urllib.parse.urlencode({"fields": "username,followers_count,media_count", "access_token": token})
    try:
        data = _http_json(f"https://graph.facebook.com/v21.0/{urllib.parse.quote(account_id)}?{qs}", reason="integration:instagram")
        return {
            "ok": True,
            "configured": True,
            "service": "instagram",
            "stats": data,
            "reply": f"Votre compte Instagram @{data.get('username', account_id)} compte {data.get('followers_count', '?')} abonnés pour {data.get('media_count', '?')} publications, monsieur.",
        }
    except Exception as exc:
        return {"ok": False, "configured": True, "service": "instagram", "error": str(exc), "reply": f"Erreur Instagram, monsieur ({exc})."}


def fetch_facebook_stats(config: dict[str, Any]) -> dict[str, Any]:
    fb = _cfg(config, "facebook")
    token, page_id = str(fb.get("access_token") or ""), str(fb.get("page_id") or "")
    if _is_placeholder(token) or _is_placeholder(page_id):
        return _not_configured("facebook", "Facebook", "facebook.access_token et page_id")
    qs = urllib.parse.urlencode({"fields": "name,followers_count,fan_count", "access_token": token})
    try:
        data = _http_json(f"https://graph.facebook.com/v21.0/{urllib.parse.quote(page_id)}?{qs}", reason="integration:facebook")
        return {
            "ok": True,
            "configured": True,
            "service": "facebook",
            "stats": data,
            "reply": f"Page Facebook « {data.get('name', page_id)} » : {data.get('followers_count', data.get('fan_count', '?'))} abonnés, monsieur.",
        }
    except Exception as exc:
        return {"ok": False, "configured": True, "service": "facebook", "error": str(exc), "reply": f"Erreur Facebook API, monsieur ({exc})."}


def fetch_x_profile(config: dict[str, Any]) -> dict[str, Any]:
    xtw = _cfg(config, "x_twitter")
    token = str(xtw.get("bearer_token") or "")
    username = str(xtw.get("username") or "").lstrip("@")
    if _is_placeholder(token):
        return _not_configured("x_twitter", "X (Twitter)", "x_twitter.bearer_token et username")
    url = (
        f"https://api.x.com/2/users/by/username/{urllib.parse.quote(username)}?user.fields=public_metrics"
        if username and not _is_placeholder(username)
        else "https://api.x.com/2/users/me?user.fields=public_metrics"
    )
    try:
        data = _http_json(url, reason="integration:x_twitter", headers={"Authorization": f"Bearer {token}"})
        u = data.get("data") or {}
        pm = u.get("public_metrics") or {}
        return {
            "ok": True,
            "configured": True,
            "service": "x_twitter",
            "profile": u,
            "reply": f"Compte X @{u.get('username', '?')} : {pm.get('followers_count', '?')} abonnés et {pm.get('tweet_count', '?')} posts, monsieur.",
        }
    except Exception as exc:
        return {"ok": False, "configured": True, "service": "x_twitter", "error": str(exc), "reply": f"Erreur X (Twitter) API, monsieur ({exc})."}


def fetch_linkedin_profile(config: dict[str, Any]) -> dict[str, Any]:
    token = str(_cfg(config, "linkedin").get("access_token") or "")
    if _is_placeholder(token):
        return _not_configured("linkedin", "LinkedIn", "linkedin.access_token")
    try:
        data = _http_json("https://api.linkedin.com/v2/userinfo", reason="integration:linkedin", headers={"Authorization": f"Bearer {token}"})
        name = data.get("name") or f"{data.get('given_name', '')} {data.get('family_name', '')}".strip() or "profil connecté"
        return {"ok": True, "configured": True, "service": "linkedin", "profile": data, "reply": f"Profil LinkedIn connecté : {name} ({data.get('email', 'e-mail masqué')}), monsieur."}
    except Exception as exc:
        return {"ok": False, "configured": True, "service": "linkedin", "error": str(exc), "reply": f"Erreur LinkedIn API, monsieur ({exc})."}


# =============================================================================
# PRODUCTIVITY & AUTOMATION: Notion, Trello, Asana, GitHub, Make (Integromat)
# =============================================================================
def search_notion(config: dict[str, Any], query: str = "") -> dict[str, Any]:
    api_key = str(_cfg(config, "notion").get("api_key") or "")
    if _is_placeholder(api_key):
        return _not_configured("notion", "Notion", "notion.api_key")
    body: dict[str, Any] = {"page_size": 5}
    if query.strip():
        body["query"] = query.strip()
    try:
        data = _http_json(
            "https://api.notion.com/v1/search",
            reason="integration:notion_search",
            method="POST",
            headers={"Authorization": f"Bearer {api_key}", "Notion-Version": "2022-06-28"},
            payload=body,
        )
        pages = []
        for obj in data.get("results") or []:
            title = ""
            for pval in (obj.get("properties") or {}).values():
                if isinstance(pval, dict) and pval.get("type") == "title":
                    title = "".join(t.get("plain_text", "") for t in (pval.get("title") or []))
                    break
            if not title and obj.get("title"):
                title = "".join(t.get("plain_text", "") for t in obj.get("title", []))
            pages.append({"id": obj.get("id", ""), "title": title or "(sans titre)", "url": obj.get("url", "")})
        if not pages:
            return {"ok": True, "configured": True, "service": "notion", "pages": [], "reply": "Aucune page Notion correspondante trouvée, monsieur."}
        return {"ok": True, "configured": True, "service": "notion", "pages": pages, "reply": f"Pages Notion trouvées, monsieur : {', '.join(p['title'] for p in pages[:4])}."}
    except Exception as exc:
        return {"ok": False, "configured": True, "service": "notion", "error": str(exc), "reply": f"Erreur Notion API, monsieur ({exc})."}


def fetch_trello_boards(config: dict[str, Any]) -> dict[str, Any]:
    tr = _cfg(config, "trello")
    key, token = str(tr.get("api_key") or ""), str(tr.get("token") or "")
    if _is_placeholder(key) or _is_placeholder(token):
        return _not_configured("trello", "Trello", "trello.api_key et trello.token")
    qs = urllib.parse.urlencode({"key": key, "token": token, "fields": "name,url", "filter": "open"})
    try:
        boards = _http_json(f"https://api.trello.com/1/members/me/boards?{qs}", reason="integration:trello")
        if not isinstance(boards, list) or not boards:
            return {"ok": True, "configured": True, "service": "trello", "boards": [], "reply": "Aucun tableau Trello ouvert trouvé, monsieur."}
        names = ", ".join(b.get("name", "?") for b in boards[:5])
        return {"ok": True, "configured": True, "service": "trello", "boards": boards[:8], "reply": f"Vos tableaux Trello actifs, monsieur : {names}."}
    except Exception as exc:
        return {"ok": False, "configured": True, "service": "trello", "error": str(exc), "reply": f"Erreur Trello API, monsieur ({exc})."}


def fetch_asana_tasks(config: dict[str, Any]) -> dict[str, Any]:
    asa = _cfg(config, "asana")
    token = str(asa.get("access_token") or "")
    ws_gid = str(asa.get("workspace_gid") or "")
    if _is_placeholder(token):
        return _not_configured("asana", "Asana", "asana.access_token (et workspace_gid)")
    headers = {"Authorization": f"Bearer {token}"}
    try:
        if _is_placeholder(ws_gid):
            ws_data = _http_json("https://app.asana.com/api/1.0/workspaces", reason="integration:asana_ws", headers=headers)
            ws_list = ws_data.get("data") or []
            if not ws_list:
                return {"ok": True, "configured": True, "service": "asana", "tasks": [], "reply": "Aucun espace Asana trouvé, monsieur."}
            ws_gid = ws_list[0]["gid"]
        qs = urllib.parse.urlencode({"assignee": "me", "workspace": ws_gid, "completed_since": "now", "limit": 6})
        data = _http_json(f"https://app.asana.com/api/1.0/tasks?{qs}", reason="integration:asana_tasks", headers=headers)
        tasks = data.get("data") or []
        if not tasks:
            return {"ok": True, "configured": True, "service": "asana", "tasks": [], "reply": "Aucune tâche Asana en cours, monsieur."}
        names = "; ".join(t.get("name", "?") for t in tasks[:4])
        return {"ok": True, "configured": True, "service": "asana", "tasks": tasks, "reply": f"Vos tâches Asana en cours, monsieur : {names}."}
    except Exception as exc:
        return {"ok": False, "configured": True, "service": "asana", "error": str(exc), "reply": f"Erreur Asana API, monsieur ({exc})."}


def fetch_github_repos(config: dict[str, Any]) -> dict[str, Any]:
    token = str(_cfg(config, "github").get("token") or "")
    if _is_placeholder(token):
        return _not_configured("github", "GitHub", "github.token")
    try:
        repos = _http_json(
            "https://api.github.com/user/repos?sort=updated&per_page=5",
            reason="integration:github",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        )
        if not isinstance(repos, list) or not repos:
            return {"ok": True, "configured": True, "service": "github", "repos": [], "reply": "Aucun dépôt GitHub trouvé, monsieur."}
        names = ", ".join(r.get("full_name", "?") for r in repos[:5])
        return {"ok": True, "configured": True, "service": "github", "repos": [{"name": r.get("full_name"), "url": r.get("html_url")} for r in repos[:5]], "reply": f"Vos derniers dépôts GitHub, monsieur : {names}."}
    except Exception as exc:
        return {"ok": False, "configured": True, "service": "github", "error": str(exc), "reply": f"Erreur GitHub API, monsieur ({exc})."}


def trigger_make_webhook(config: dict[str, Any], event_text: str = "") -> dict[str, Any]:
    webhook = str(_cfg(config, "make").get("webhook_url") or "")
    if _is_placeholder(webhook):
        return _not_configured("make", "Make (Integromat)", "make.webhook_url")
    payload = {
        "source": "Pytt",
        "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
        "command": (event_text or "trigger").strip(),
    }
    try:
        res = _http_json(webhook, reason="integration:make", method="POST", payload=payload)
        return {"ok": True, "configured": True, "service": "make", "response": res, "reply": f"Scénario Make (Integromat) déclenché avec « {payload['command'][:60]} », monsieur."}
    except Exception as exc:
        return {"ok": False, "configured": True, "service": "make", "error": str(exc), "reply": f"Échec du webhook Make, monsieur ({exc})."}


# =============================================================================
# MUSIC, WEATHER, SMART HOME & VIDEO: Spotify, Apple Music, OpenWeather, HA, Higgsfield
# =============================================================================
def spotify_status_or_control(config: dict[str, Any], action: str = "now_playing") -> dict[str, Any]:
    token = str(_cfg(config, "spotify").get("access_token") or "")
    if _is_placeholder(token):
        return _not_configured("spotify", "Spotify", "spotify.access_token")
    headers = {"Authorization": f"Bearer {token}"}
    try:
        if action in ("play", "pause"):
            _http_json(f"https://api.spotify.com/v1/me/player/{action}", reason="integration:spotify", method="PUT", headers=headers)
            return {"ok": True, "configured": True, "service": "spotify", "reply": f"Spotify : commande « {action} » exécutée, monsieur."}
        if action == "next":
            _http_json("https://api.spotify.com/v1/me/player/next", reason="integration:spotify", method="POST", headers=headers)
            return {"ok": True, "configured": True, "service": "spotify", "reply": "Spotify : morceau suivant, monsieur."}
        data = _http_json("https://api.spotify.com/v1/me/player/currently-playing", reason="integration:spotify", headers=headers)
        item = data.get("item") if isinstance(data, dict) else None
        if not item:
            return {"ok": True, "configured": True, "service": "spotify", "reply": "Aucun morceau en cours de lecture sur Spotify, monsieur."}
        artists = ", ".join(a.get("name", "") for a in (item.get("artists") or []))
        return {"ok": True, "configured": True, "service": "spotify", "track": item.get("name"), "reply": f"En lecture sur Spotify : « {item.get('name')} » par {artists}, monsieur."}
    except Exception as exc:
        return {"ok": False, "configured": True, "service": "spotify", "error": str(exc), "reply": f"Erreur Spotify API, monsieur ({exc})."}


def search_apple_music(config: dict[str, Any], query: str) -> dict[str, Any]:
    token = str(_cfg(config, "apple_music").get("developer_token") or "")
    if _is_placeholder(token):
        return _not_configured("apple_music", "Apple Music", "apple_music.developer_token")
    qs = urllib.parse.urlencode({"term": query.strip() or "Daft Punk", "types": "songs", "limit": 4})
    try:
        data = _http_json(
            f"https://api.music.apple.com/v1/catalog/fr/search?{qs}",
            reason="integration:apple_music",
            headers={"Authorization": f"Bearer {token}"},
        )
        songs = ((data.get("results") or {}).get("songs") or {}).get("data") or []
        if not songs:
            return {"ok": True, "configured": True, "service": "apple_music", "songs": [], "reply": f"Aucun titre Apple Music trouvé pour « {query} », monsieur."}
        desc = "; ".join(f"« {s['attributes']['name']} » ({s['attributes']['artistName']})" for s in songs[:3])
        return {"ok": True, "configured": True, "service": "apple_music", "songs": songs, "reply": f"Sur Apple Music, monsieur : {desc}."}
    except Exception as exc:
        return {"ok": False, "configured": True, "service": "apple_music", "error": str(exc), "reply": f"Erreur Apple Music API, monsieur ({exc})."}


def fetch_openweather(config: dict[str, Any], city: str = "Lyon") -> dict[str, Any]:
    api_key = str(_cfg(config, "openweather").get("api_key") or "")
    if _is_placeholder(api_key):
        return _not_configured("openweather", "OpenWeather", "openweather.api_key")
    qs = urllib.parse.urlencode({"q": city.strip() or "Lyon", "appid": api_key, "units": "metric", "lang": "fr"})
    try:
        data = _http_json(f"https://api.openweathermap.org/data/2.5/weather?{qs}", reason="integration:openweather")
        temp = data["main"]["temp"]
        desc = data["weather"][0]["description"]
        hum = data["main"]["humidity"]
        name = data.get("name", city)
        return {"ok": True, "configured": True, "service": "openweather", "weather": data, "reply": f"Météo OpenWeather à {name} : {temp:.1f} °C, {desc}, humidité {hum} %, monsieur."}
    except Exception as exc:
        return {"ok": False, "configured": True, "service": "openweather", "error": str(exc), "reply": f"Erreur OpenWeather, monsieur ({exc})."}


def home_assistant_action(config: dict[str, Any], action: str = "states", entity_id: str = "") -> dict[str, Any]:
    ha = _cfg(config, "home_assistant")
    url = str(ha.get("url") or "").rstrip("/")
    token = str(ha.get("token") or "")
    if _is_placeholder(url) or _is_placeholder(token):
        return _not_configured("home_assistant", "Home Assistant", "home_assistant.url et home_assistant.token")
    headers = {"Authorization": f"Bearer {token}"}
    try:
        if action in ("turn_on", "turn_off", "toggle") and entity_id:
            domain = entity_id.split(".", 1)[0] if "." in entity_id else "homeassistant"
            _http_json(
                f"{url}/api/services/{domain}/{action}",
                reason="integration:home_assistant",
                method="POST",
                headers=headers,
                payload={"entity_id": entity_id},
            )
            verb = {"turn_on": "allumé", "turn_off": "éteint", "toggle": "basculé"}.get(action, action)
            return {"ok": True, "configured": True, "service": "home_assistant", "reply": f"Home Assistant : « {entity_id} » {verb}, monsieur."}
        states = _http_json(f"{url}/api/states", reason="integration:home_assistant", headers=headers)
        if not isinstance(states, list):
            return {"ok": True, "configured": True, "service": "home_assistant", "reply": "Home Assistant est bien connecté, monsieur."}
        active_lights = [s.get("attributes", {}).get("friendly_name", s.get("entity_id")) for s in states if str(s.get("entity_id", "")).startswith("light.") and s.get("state") == "on"]
        return {
            "ok": True,
            "configured": True,
            "service": "home_assistant",
            "entity_count": len(states),
            "active_lights": active_lights,
            "reply": f"Home Assistant connecté ({len(states)} entités ; lumières allumées : {', '.join(active_lights[:4]) or 'aucune'}), monsieur.",
        }
    except Exception as exc:
        return {"ok": False, "configured": True, "service": "home_assistant", "error": str(exc), "reply": f"Impossible de joindre Home Assistant, monsieur ({exc})."}


def estimate_higgsfield_shot(config: dict[str, Any], prompt: str = "a glowing galaxy") -> dict[str, Any]:
    api_key = str(_cfg(config, "higgsfield").get("api_key") or "")
    if _is_placeholder(api_key):
        return _not_configured("higgsfield", "Higgsfield", "higgsfield.api_key")
    try:
        data = _http_json(
            "https://api.higgsfield.ai/estimate/meta/muse-image-2.0/text-to-image",
            reason="integration:higgsfield_estimate",
            method="POST",
            headers={"Authorization": f"Key {api_key}"},
            payload={"prompt": prompt, "aspect_ratio": "16:9", "resolution": "2k"},
        )
        return {
            "ok": True,
            "configured": True,
            "service": "higgsfield",
            "estimate": data,
            "reply": f"Estimation gratuite Higgsfield pour « {prompt} » : {data.get('usd', '?')} $ ({data.get('credits', '?')} crédits), monsieur.",
        }
    except Exception as exc:
        return {"ok": False, "configured": True, "service": "higgsfield", "error": str(exc), "reply": f"Erreur Higgsfield, monsieur ({exc})."}
