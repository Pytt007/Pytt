#!/usr/bin/env python3
"""
Pytt Opt-In Online Web & Map Tools (web_tools.py)
Python 3 standard library only.
Provides zero-API-key online tools when the user explicitly enables online mode:
  - Live Weather (Open-Meteo)
  - Live Web / Encyclopedia Search (Wikipedia FR/EN + DuckDuckGo Instant Answer)
  - Worldwide Geocoding (OpenStreetMap Nominatim, cached locally on disk)
  - Cached OpenStreetMap Tiles (.cache/tiles/ on D:)
STRICT OFFLINE LAW: NEVER called automatically at boot or during offline drill;
all requests flow through netwatch.urlopen so every host is transparently logged.
"""

from __future__ import annotations

import json
import os
import re
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import netwatch
import paths as pytt_paths

ROOT_DIR = pytt_paths.APP_DATA_DIR
TILE_CACHE_DIR = pytt_paths.CACHE_DIR / "tiles"
GEO_CACHE_FILE = pytt_paths.CACHE_DIR / "geocode_cache.json"
USER_AGENT = "Pytt-Local-Assistant/1.0 (+http://127.0.0.1:4700)"

WMO_FR = {
    0: "ciel dégagé",
    1: "principalement dégagé",
    2: "partiellement nuageux",
    3: "couvert",
    45: "brouillard",
    48: "brouillard givrant",
    51: "bruine légère",
    53: "bruine modérée",
    55: "bruine dense",
    61: "pluie faible",
    63: "pluie modérée",
    65: "forte pluie",
    71: "chute de neige faible",
    73: "neige modérée",
    75: "forte neige",
    80: "averses faibles",
    81: "averses modérées",
    82: "fortes averses",
    95: "orage",
    96: "orage avec grêle",
    99: "orage violent",
}


def _http_get_json(url: str, reason: str, timeout: float = 10.0) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT}, method="GET")
    with netwatch.urlopen(req, reason=reason, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _load_geo_cache() -> dict[str, Any]:
    if GEO_CACHE_FILE.exists():
        try:
            return json.loads(GEO_CACHE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def _save_geo_cache(cache: dict[str, Any]) -> None:
    GEO_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = GEO_CACHE_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, GEO_CACHE_FILE)


def fetch_weather(city: str) -> dict[str, Any]:
    """Fetch live weather via Open-Meteo (free, no API key)."""
    q = (city or "Lyon").strip(" ?!.")
    geo_url = (
        "https://geocoding-api.open-meteo.com/v1/search?"
        + urllib.parse.urlencode({"name": q, "count": 1, "language": "fr", "format": "json"})
    )
    geo = _http_get_json(geo_url, reason="web:open_meteo_geo")
    results = geo.get("results") or []
    if not results:
        return {
            "ok": False,
            "reply": f"Je n'ai trouvé aucune ville nommée « {q} » sur Open-Meteo, monsieur.",
        }
    loc = results[0]
    lat = loc["latitude"]
    lon = loc["longitude"]
    label = loc.get("name", q)
    country = loc.get("country", "")

    fc_url = (
        "https://api.open-meteo.com/v1/forecast?"
        + urllib.parse.urlencode({
            "latitude": lat,
            "longitude": lon,
            "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
            "timezone": "auto",
        })
    )
    fc = _http_get_json(fc_url, reason="web:open_meteo_forecast")
    cur = fc.get("current") or {}
    temp = cur.get("temperature_2m")
    feels = cur.get("apparent_temperature")
    wind = cur.get("wind_speed_10m")
    code = int(cur.get("weather_code", 0) or 0)
    desc = WMO_FR.get(code, f"code météo {code}")

    place_str = f"{label} ({country})" if country else label
    reply = (
        f"À {place_str}, il fait actuellement {temp} °C (ressenti {feels} °C), "
        f"{desc}, avec un vent de {wind} km/h, monsieur."
    )
    return {
        "ok": True,
        "place": place_str,
        "lat": lat,
        "lon": lon,
        "temperature_c": temp,
        "feels_like_c": feels,
        "wind_kmh": wind,
        "description": desc,
        "reply": reply,
    }


def web_search(query: str) -> dict[str, Any]:
    """Search French Wikipedia + DuckDuckGo Instant Answer (free, zero API key)."""
    q = (query or "").strip(" ?!.")
    if not q:
        return {"ok": False, "reply": "Quelle recherche souhaitez-vous effectuer, monsieur ?"}

    # 1. Wikipedia FR search -> summary
    try:
        search_url = (
            "https://fr.wikipedia.org/w/api.php?"
            + urllib.parse.urlencode({
                "action": "opensearch",
                "search": q,
                "limit": 3,
                "namespace": 0,
                "format": "json",
            })
        )
        res = _http_get_json(search_url, reason="web:wikipedia_search")
        titles = res[1] if isinstance(res, list) and len(res) > 1 else []
        if titles:
            top_title = titles[0]
            sum_url = f"https://fr.wikipedia.org/api/rest_v1/page/summary/{urllib.parse.quote(top_title.replace(' ', '_'))}"
            summary = _http_get_json(sum_url, reason="web:wikipedia_summary")
            extract = str(summary.get("extract") or "").strip()
            if extract:
                # Keep to two concise sentences for spoken delivery
                sents = re.split(r"(?<=[.!?])\s+", extract)
                short = " ".join(sents[:2]).strip()
                return {
                    "ok": True,
                    "source": "Wikipédia",
                    "title": top_title,
                    "summary": short,
                    "reply": f"D'après Wikipédia ({top_title}), monsieur : {short}",
                }
    except Exception:
        pass

    # 2. Fallback: DuckDuckGo Instant Answer API
    try:
        ddg_url = (
            "https://api.duckduckgo.com/?"
            + urllib.parse.urlencode({"q": q, "format": "json", "no_html": 1, "skip_disambig": 1})
        )
        ddg = _http_get_json(ddg_url, reason="web:duckduckgo")
        abstract = str(ddg.get("AbstractText") or "").strip()
        if abstract:
            sents = re.split(r"(?<=[.!?])\s+", abstract)
            short = " ".join(sents[:2]).strip()
            src = ddg.get("AbstractSource") or "DuckDuckGo"
            return {
                "ok": True,
                "source": src,
                "summary": short,
                "reply": f"Selon {src}, monsieur : {short}",
            }
    except Exception as exc:
        return {"ok": False, "error": str(exc), "reply": f"La recherche en ligne a échoué, monsieur ({exc})."}

    return {
        "ok": False,
        "reply": f"Je n'ai pas trouvé de résumé direct pour « {q} », monsieur.",
    }


def geocode_place_online(query: str) -> dict[str, Any] | None:
    """Resolve any world city/address via Nominatim and cache locally on disk."""
    key = (query or "").strip().lower()
    if not key:
        return None
    cache = _load_geo_cache()
    if key in cache:
        return dict(cache[key], cached=True)

    url = (
        "https://nominatim.openstreetmap.org/search?"
        + urllib.parse.urlencode({"q": query, "format": "json", "limit": 1, "accept-language": "fr"})
    )
    try:
        items = _http_get_json(url, reason="map:nominatim_geocode", timeout=8.0)
        if items and isinstance(items, list):
            top = items[0]
            display = str(top.get("display_name", query)).split(",")
            short_name = ", ".join(p.strip() for p in display[:2])
            record = {
                "name": short_name,
                "lat": float(top["lat"]),
                "lon": float(top["lon"]),
                "zoom": 10,
                "region": display[-1].strip() if len(display) > 1 else "Monde",
                "exact": True,
            }
            cache[key] = record
            _save_geo_cache(cache)
            return record
    except Exception:
        return None
    return None


def fetch_osm_tile(z: int, x: int, y: int) -> bytes:
    """
    Fetch an OpenStreetMap PNG tile via the local server proxy and cache it
    permanently on D:\\Applications\\Jarvis\\.cache\\tiles\\ so viewed areas
    continue working offline afterwards.
    """
    if z < 0 or z > 18 or x < 0 or y < 0 or x >= (1 << z) or y >= (1 << z):
        raise ValueError("Tile coordinates out of bounds")

    TILE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file = TILE_CACHE_DIR / f"{z}_{x}_{y}.png"
    if cache_file.exists():
        return cache_file.read_bytes()

    url = f"https://tile.openstreetmap.org/{z}/{x}/{y}.png"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT}, method="GET")
    with netwatch.urlopen(req, reason="map:osm_tile", timeout=10.0) as resp:
        png_bytes = resp.read()
    if png_bytes and len(png_bytes) > 64:
        tmp = cache_file.with_suffix(".png.tmp")
        tmp.write_bytes(png_bytes)
        os.replace(tmp, cache_file)
    return png_bytes
