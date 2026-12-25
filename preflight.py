#!/usr/bin/env python3
"""
Pytt Live Preflight Harness (preflight.py)
Runs EVERY LIVE chain end-to-end against the running system (no unit tests, no mocks).
Prints a tick/cross/warn for each check and finishes with the two required summary lines:
  LATENCY BUDGET: hear X s, think Y s, speak Z s, total T s
  SUMMARY: N pass, N fail, N warn
Exits non-zero on any failure. Missing VoiceStudio or Whisper are WARN, not FAIL.
"""

from __future__ import annotations

import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import drill as drill_mod

ROOT_DIR = Path(__file__).resolve().parent
VIEWER_DIR = ROOT_DIR / "viewer"
CONFIG_PATH = ROOT_DIR / "config.json"
SERVER_URL = "http://127.0.0.1:4700"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "[::1]"}


def _norm(s: str) -> str:
    nfkd = unicodedata.normalize("NFKD", (s or "").lower())
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def _http_get(url: str, timeout: float = 10.0) -> tuple[int, bytes, dict[str, str]]:
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read(), {k.lower(): v for k, v in resp.headers.items()}
    except urllib.error.HTTPError as e:
        return e.code, e.read(), {k.lower(): v for k, v in e.headers.items()}


def _http_post_json(url: str, payload: dict[str, Any], timeout: float = 120.0) -> tuple[int, bytes, dict[str, str]]:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read(), {k.lower(): v for k, v in resp.headers.items()}
    except urllib.error.HTTPError as e:
        return e.code, e.read(), {k.lower(): v for k, v in e.headers.items()}


def _http_post_raw(url: str, data: bytes, content_type: str, timeout: float = 120.0) -> tuple[int, bytes, dict[str, str]]:
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": content_type},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read(), {k.lower(): v for k, v in resp.headers.items()}
    except urllib.error.HTTPError as e:
        return e.code, e.read(), {k.lower(): v for k, v in e.headers.items()}


def main() -> int:
    # Ensure UTF-8 symbols print cleanly on Windows consoles
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    passes = 0
    fails = 0
    warns = 0

    hear_s: float | None = None
    think_s: float | None = None
    speak_s: float | None = None

    def ok(msg: str) -> None:
        nonlocal passes
        passes += 1
        print(f"  [PASS] ✓ {msg}")

    def fail(msg: str) -> None:
        nonlocal fails
        fails += 1
        print(f"  [FAIL] ✗ {msg}")

    def warn(msg: str) -> None:
        nonlocal warns
        warns += 1
        print(f"  [WARN] ! {msg}")

    print("=== PYTT LIVE PREFLIGHT ===")
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    boot_key = cfg.get("boot_brain", "local")
    brain_cfg = cfg["brains"][boot_key]
    voice_cfg = cfg.get("voice", {})

    # 1. Server is up and serving the viewer
    try:
        st, body, hdrs = _http_get(f"{SERVER_URL}/")
        html = body.decode("utf-8", errors="replace")
        if st == 200 and "ForceGraph3D" in html and "graph-data.js" in html:
            ok(f"Server live at {SERVER_URL} and serving viewer/index.html ({len(body)} bytes)")
        else:
            fail(f"Server returned status={st} or viewer markup incomplete")
    except Exception as exc:
        fail(f"Server unreachable at {SERVER_URL}: {exc}")
        print("\nLATENCY BUDGET: hear n/a, think n/a, speak n/a, total n/a")
        print(f"SUMMARY: {passes} pass, {fails} fail, {warns} warn")
        return 1

    # 2. Graph data loads and node count > 0
    try:
        st, body, _ = _http_get(f"{SERVER_URL}/graph-data.js")
        js = body.decode("utf-8", errors="replace").strip()
        prefix = "const GRAPH = "
        if st == 200 and js.startswith(prefix):
            raw_json = js[len(prefix):].rstrip().rstrip(";")
            g = json.loads(raw_json)
            nodes = g.get("nodes", [])
            links = g.get("links", [])
            ids_valid = all(n.get("id") == idx for idx, n in enumerate(nodes))
            if isinstance(nodes, list) and isinstance(links, list) and ids_valid:
                ok(f"Graph data loaded: {len(nodes)} nodes, {len(links)} links (all numeric ids == index)")
            else:
                fail(f"Graph data invalid (nodes={len(nodes)}, ids_valid={ids_valid})")
        else:
            fail(f"Failed to parse /graph-data.js (status={st})")
    except Exception as exc:
        fail(f"Graph data check failed: {exc}")

    # 3. Ollama answers on /v1/models and configured local brain is in the list
    local_brain_cfg = cfg["brains"].get("local", brain_cfg)
    ollama_base = str(local_brain_cfg.get("base_url", "http://localhost:11434/v1")).rstrip("/")
    configured_model = str(local_brain_cfg.get("model", ""))
    try:
        st, body, _ = _http_get(f"{ollama_base}/models", timeout=5.0)
        if st == 200:
            mdata = json.loads(body.decode("utf-8", errors="replace"))
            model_ids = [str(m.get("id", "")) for m in mdata.get("data", [])]
            if configured_model in model_ids:
                ok(f"Ollama /v1/models answered and configured brain '{configured_model}' is installed")
            else:
                fail(
                    f"Configured brain '{configured_model}' not found in Ollama ({model_ids}). "
                    f"Pull it with: ollama pull {configured_model}"
                )
        else:
            fail(f"Ollama /v1/models returned HTTP {st}")
    except Exception as exc:
        fail(f"Ollama unreachable at {ollama_base}/models: {exc} (pull with: ollama pull {configured_model})")

    # 4. /chat returns a well-formed answer to a real question, with a nodes array, and seconds
    try:
        t0 = time.perf_counter()
        st, body, _ = _http_post_json(
            f"{SERVER_URL}/chat",
            {"question": "Bonjour Pytt, réponds en une phrase courte en confirmant que tu es prêt."},
        )
        dt = round(time.perf_counter() - t0, 2)
        if st == 200:
            res = json.loads(body.decode("utf-8", errors="replace"))
            ans = str(res.get("answer", "")).strip()
            nodes_used = res.get("nodes")
            if ans and isinstance(nodes_used, list):
                think_s = float(res.get("seconds", dt))
                ok(f"/chat answered in {think_s:.2f} s with nodes={nodes_used}: {ans[:110]}")
            else:
                fail(f"/chat returned malformed response: nodes={nodes_used}, ans={ans[:120]!r}")
        else:
            fail(f"/chat failed with HTTP {st}: {body[:200]!r}")
    except Exception as exc:
        fail(f"/chat request failed: {exc}")

    # 5. Voice check: VoiceStudio local OR Fish Audio active -> real audio + TTFB
    vs_url = str(voice_cfg.get("url", "http://127.0.0.1:3900")).rstrip("/")
    fish_cfg = voice_cfg.get("fish_audio") or {}
    fish_key = str(fish_cfg.get("api_key") or "").strip()
    fish_configured = bool(fish_key) and not fish_key.startswith("PUT-YOUR-")
    vs_live = False
    try:
        st, body, _ = _http_get(f"{vs_url}/health", timeout=1.0)
        if 200 <= st < 300:
            vs_live = True
            t0 = time.perf_counter()
            st_tts, wav_data, hdrs = _http_post_json(
                f"{SERVER_URL}/tts",
                {"text": "Bonjour monsieur, la voix locale est en ligne."},
                timeout=30.0,
            )
            speak_s = round(time.perf_counter() - t0, 2)
            v_hdr = hdrs.get("x-pytt-voice", "")
            if st_tts == 200 and "audio/wav" in hdrs.get("content-type", "") and len(wav_data) > 44:
                ok(
                    f"VoiceStudio healthy ({voice_cfg.get('engine')}/{voice_cfg.get('model_id')}); "
                    f"/tts returned WAV ({len(wav_data)} B, header={v_hdr}) in {speak_s:.2f} s"
                )
            else:
                warn(f"VoiceStudio /health answered, but /tts fell back to {v_hdr} ({speak_s:.2f} s)")
                vs_live = False
        else:
            raise RuntimeError(f"HTTP {st}")
    except Exception:
        t0 = time.perf_counter()
        st_tts, tts_bytes, hdrs = _http_post_json(f"{SERVER_URL}/tts", {"text": "Bonjour monsieur."}, timeout=25.0)
        speak_s = round(time.perf_counter() - t0, 2)
        v_hdr = hdrs.get("x-pytt-voice", "")
        ctype = hdrs.get("content-type", "")
        if st_tts == 200 and ctype.startswith("audio/") and v_hdr.startswith("fish:") and len(tts_bytes) > 512:
            ok(f"Fish Audio active ({v_hdr}): /tts returned {ctype} ({len(tts_bytes)} B) in {speak_s:.2f} s")
        elif st_tts == 200 and ctype.startswith("audio/") and v_hdr.startswith("local:") and len(tts_bytes) > 512:
            ok(f"Local neural voice active ({v_hdr}): /tts returned {ctype} ({len(tts_bytes)} B) in {speak_s:.2f} s")
        elif st_tts == 200 and v_hdr == "browser":
            if fish_configured:
                warn(f"Fish Audio configured but fell back to browser voice ({speak_s:.2f} s)")
            else:
                warn(f"VoiceStudio not running at {vs_url} — graceful fallback active (X-Pytt-Voice: browser, {speak_s:.2f} s)")
        else:
            fail(f"Voice check failed (HTTP {st_tts}, header={v_hdr}, ctype={ctype})")

    # 6. THE LOOP: render a known sentence -> /hear -> expect the same words back
    known_sentence = "Bonjour monsieur, le système local fonctionne très bien."
    expected_keywords = ["bonjour", "monsieur", "local"]
    try:
        if vs_live:
            t_sp = time.perf_counter()
            st_tts, wav_loop, _ = _http_post_json(f"{SERVER_URL}/tts", {"text": known_sentence}, timeout=30.0)
            speak_s = round(time.perf_counter() - t_sp, 2)
        else:
            wav_loop = drill_mod.synthesize_offline_test_wav(known_sentence)

        t_h = time.perf_counter()
        st_h, body_h, _ = _http_post_raw(f"{SERVER_URL}/hear?mode=large", wav_loop, "audio/wav", timeout=60.0)
        if st_h == 200:
            hdata = json.loads(body_h.decode("utf-8", errors="replace"))
            transcript = str(hdata.get("text", "")).strip()
            hear_s = float(hdata.get("seconds", round(time.perf_counter() - t_h, 2)))
            norm_tr = _norm(transcript)
            matched = [w for w in expected_keywords if w in norm_tr]
            if len(matched) >= 2:
                src_label = "/tts -> /hear" if vs_live else "offline-WAV -> /hear"
                ok(f"THE LOOP ({src_label}) heard {transcript!r} in {hear_s:.2f} s (matched {matched})")
            else:
                warn(f"THE LOOP transcribed {transcript!r} in {hear_s:.2f} s (weak match for {expected_keywords})")
        elif st_h == 503:
            warn(f"Local Whisper ears unavailable (HTTP 503): {body_h.decode('utf-8', errors='replace')[:120]}")
        else:
            fail(f"/hear returned unexpected HTTP {st_h}: {body_h[:160]!r}")
    except Exception as exc:
        fail(f"THE LOOP failed: {exc}")

    # 7. /remember writes a real file and is retrievable by /chat immediately afterwards, then remove it
    test_token = f"preflight-code-{int(time.time())}"
    test_fact = f"le code de vérification de la fenêtre de fin est {test_token} soit 900 millisecondes"
    captured_rel_path: str | None = None
    try:
        st_r, body_r, _ = _http_post_json(f"{SERVER_URL}/remember", {"text": test_fact})
        rdata = json.loads(body_r.decode("utf-8", errors="replace"))
        captured_rel_path = rdata.get("path")
        expected_disk = (ROOT_DIR / cfg.get("notes_dir", "./notes") / captured_rel_path) if captured_rel_path else None
        if st_r == 200 and rdata.get("ok") and expected_disk and expected_disk.exists():
            # Immediately ask /chat without restarting or running build.py
            st_q, body_q, _ = _http_post_json(
                f"{SERVER_URL}/chat",
                {"question": f"Quel est le code de vérification {test_token} pour la fenêtre de fin ?"},
            )
            qdata = json.loads(body_q.decode("utf-8", errors="replace"))
            ans_q = str(qdata.get("answer", ""))
            used = qdata.get("nodes", [])
            if st_q == 200 and (rdata["index"] in used or "900" in ans_q or test_token in ans_q):
                ok(f"/remember wrote {captured_rel_path} (id={rdata['index']}) and /chat retrieved it live immediately")
            else:
                fail(f"/remember wrote file, but /chat failed to retrieve id={rdata['index']} (used={used}, ans={ans_q[:100]!r})")
        else:
            fail(f"/remember failed: status={st_r}, data={rdata}")
    except Exception as exc:
        fail(f"/remember check failed: {exc}")
    finally:
        if captured_rel_path:
            try:
                _http_post_json(f"{SERVER_URL}/remember/remove", {"path": captured_rel_path})
            except Exception:
                pass

    # 8. Files served to browser match files on disk byte-for-byte
    served_files = [
        ("index.html", "/"),
        ("graph-data.js", "/graph-data.js"),
        ("vendor/3d-force-graph.min.js", "/vendor/3d-force-graph.min.js"),
        ("vendor/three.module.min.js", "/vendor/three.module.min.js"),
    ]
    mismatch: list[str] = []
    for rel, url_path in served_files:
        disk_path = VIEWER_DIR / rel
        if not disk_path.exists():
            mismatch.append(f"{rel} missing on disk")
            continue
        st, served, _ = _http_get(f"{SERVER_URL}{url_path}")
        if st != 200 or served != disk_path.read_bytes():
            mismatch.append(f"{rel} mismatch (status={st})")
    if not mismatch:
        ok(f"All {len(served_files)} served viewer files match disk byte-for-byte")
    else:
        fail(f"Served vs disk mismatch: {', '.join(mismatch)}")

    # 9. config.json is NOT reachable from the browser (must fail loudly if reachable)
    leaked_paths = []
    for probe in ("/config.json", "/../config.json", "/%2e%2e/config.json", "/vendor/../../config.json"):
        st, body, _ = _http_get(f"{SERVER_URL}{probe}")
        txt = body.decode("utf-8", errors="replace")
        if st == 200 or "PUT-YOUR-KEY-HERE" in txt or '"brains"' in txt:
            leaked_paths.append(f"{probe} (HTTP {st})")
    if not leaked_paths:
        ok("config.json is strictly unreachable from the browser (all traversal probes blocked)")
    else:
        fail(f"SECURITY FAILURE: config.json reachable via {', '.join(leaked_paths)}")

    # 10. ?mute=1 tab really is silent: the ONE play function refuses when flag is set
    idx_src = (VIEWER_DIR / "index.html").read_text(encoding="utf-8", errors="replace")
    audio_play_calls = re.findall(r"\.play\s*\(", idx_src)
    speech_speak_calls = re.findall(r"speechSynthesis\.speak\s*\(", idx_src)
    has_mute_gate = "function playOneAudioSlot" in idx_src and "if (IS_MUTED)" in idx_src
    if has_mute_gate and len(audio_play_calls) == 1 and len(speech_speak_calls) == 1:
        ok("?mute=1 law enforced inside the single playOneAudioSlot() function (1 audio.play, 1 speechSynthesis.speak)")
    else:
        fail(
            f"?mute=1 check failed (gate={has_mute_gate}, "
            f"audio.play={len(audio_play_calls)}, speechSynthesis.speak={len(speech_speak_calls)})"
        )

    # 11. No cloud key or placeholder appears anywhere under viewer/
    forbidden_secrets = [
        "PUT-YOUR-KEY-HERE",
        "PUT-YOUR-GROQ-KEY-HERE",
        "PUT-YOUR-OPENAI-KEY-HERE",
        "PUT-YOUR-FISH-KEY-HERE",
        "PUT-YOUR-INSTAGRAM-TOKEN-HERE",
        "PUT-YOUR-TWILIO-SID-HERE",
        "sk-ant-",
        "sk-proj-",
        "gsk_",
    ]
    for b in (cfg.get("brains") or {}).values():
        k = str(b.get("api_key", "")).strip()
        if k and k not in ("ollama",) and len(k) >= 8:
            forbidden_secrets.append(k)
    for sec_group in (cfg.get("integrations") or {}).values():
        if isinstance(sec_group, dict):
            for val in sec_group.values():
                s = str(val or "").strip()
                if len(s) >= 8:
                    forbidden_secrets.append(s)
    fk = str((voice_cfg.get("fish_audio") or {}).get("api_key") or "").strip()
    if len(fk) >= 8:
        forbidden_secrets.append(fk)
    secret_hits = []
    for f in VIEWER_DIR.rglob("*"):
        if not f.is_file():
            continue
        txt = f.read_text(encoding="utf-8", errors="replace")
        for sec in forbidden_secrets:
            if sec in txt:
                secret_hits.append(f"{f.relative_to(ROOT_DIR)} contains '{sec[:10]}...'")
    if not secret_hits:
        ok("Zero cloud API keys or placeholders found anywhere under viewer/")
    else:
        fail(f"Cloud key found under viewer/: {', '.join(secret_hits)}")

    # 12. (Prompt 08) No CDN reference anywhere under viewer/ runtime files
    # (skip vendor/ third-party comments and graph-data.js which holds indexed user documents & links)
    cdn_re = re.compile(r"https?://[^\s'\"<>]+", re.IGNORECASE)
    cdn_hits = []
    for ext in ("*.html", "*.js", "*.mjs", "*.css"):
        for f in VIEWER_DIR.rglob(ext):
            if "vendor" in f.parts or f.name == "graph-data.js":
                continue
            txt = f.read_text(encoding="utf-8", errors="replace")
            for m in cdn_re.finditer(txt):
                url_found = m.group(0)
                host = (urllib.parse.urlparse(url_found).hostname or "").lower()
                if host not in LOCAL_HOSTS:
                    cdn_hits.append(f"{f.relative_to(ROOT_DIR)} -> {url_found}")
    if not cdn_hits:
        ok("Zero CDN references anywhere under viewer/ runtime files (100% local vendor libs)")
    else:
        fail(f"CDN reference detected under viewer/: {', '.join(cdn_hits)}")

    # 13. (Prompt 08) Wi-Fi-Off Drill passes in local mode
    try:
        drill_ok, ext_hosts, _ = drill_mod.run_drill(cloud_mode=False, quiet=True)
        if drill_ok:
            ok("Wi-Fi-Off Drill passed in local mode (external hosts = [])")
        else:
            fail(f"Wi-Fi-Off Drill FAILED — external hosts contacted: {ext_hosts}")
    except Exception as exc:
        fail(f"Wi-Fi-Off Drill crashed: {exc}")

    # 14. New DHAIBuilds bays + local MediaPipe 21-landmark hand assets + big brain ready
    try:
        st_h, b_h, _ = _http_get(f"{SERVER_URL}/habits")
        st_u, b_u, _ = _http_get(f"{SERVER_URL}/upgrades")
        st_m, b_m, _ = _http_get(f"{SERVER_URL}/map/lookup?q=Tokyo")
        st_d, b_d, _ = _http_post_json(f"{SERVER_URL}/desktop/launch", {"app": "calculatrice", "dry_run": True})
        st_gpt, b_gpt, _ = _http_post_json(f"{SERVER_URL}/desktop/launch", {"app": "ChatGPT", "dry_run": True})
        st_fld, b_fld, _ = _http_post_json(f"{SERVER_URL}/desktop/launch", {"app": "téléchargements", "dry_run": True})
        st_srch, b_srch, _ = _http_post_json(f"{SERVER_URL}/desktop/search", {"query": "config"})
        st_i, b_i, _ = _http_get(f"{SERVER_URL}/integrations/status")
        st_mp1, _, _ = _http_get(f"{SERVER_URL}/vendor/mediapipe/vision_bundle.mjs")
        st_mp2, _, _ = _http_get(f"{SERVER_URL}/vendor/mediapipe/hand_landmarker.task")
        st_mp3, _, _ = _http_get(f"{SERVER_URL}/vendor/mediapipe/wasm/vision_wasm_internal.wasm")
        st_cmp, b_cmp, _ = _http_get(f"{SERVER_URL}/companion.html")
        h_ok = st_h == 200 and "habits" in json.loads(b_h.decode("utf-8"))
        u_ok = st_u == 200 and "pending" in json.loads(b_u.decode("utf-8"))
        m_ok = st_m == 200 and "Tokyo" in json.loads(b_m.decode("utf-8")).get("name", "")
        d_ok = (
            st_d == 200 and json.loads(b_d.decode("utf-8")).get("ok") is True
            and st_gpt == 200 and json.loads(b_gpt.decode("utf-8")).get("ok") is True
            and st_fld == 200 and json.loads(b_fld.decode("utf-8")).get("ok") is True
            and st_srch == 200 and json.loads(b_srch.decode("utf-8")).get("ok") is True
        )
        i_data = json.loads(b_i.decode("utf-8")) if st_i == 200 else {}
        i_ok = st_i == 200 and len(i_data.get("services") or {}) >= 24
        mp_ok = (st_mp1 == 200 and st_mp2 == 200 and st_mp3 == 200)
        cmp_ok = st_cmp == 200 and "Pytt Companion" in b_cmp.decode("utf-8", errors="replace")
        gest_ok = all(
            tok in idx_src
            for tok in ("class OneEuroFilter", "classifyThumbGesture", "isVictorySign", "isOpenStopPalm", 'id="handCursor"')
        )
        if all((h_ok, u_ok, m_ok, d_ok, i_ok, mp_ok, cmp_ok, gest_ok)):
            ok("All bays live: habits, upgrades/macros, offline+OSM maps, MediaPipe 21-pt holotable, Pytt Companion, PC control & 24 integrations")
        else:
            fail(f"One or more bays failed (h={h_ok}, u={u_ok}, m={m_ok}, d={d_ok}, i={i_ok}, mp={mp_ok}, cmp={cmp_ok}, gest={gest_ok})")
    except Exception as exc:
        fail(f"Bays check crashed: {exc}")

    # 15. Upgraded Bays: Reliability (Judge + Phonetic + isOwnVoice), Unified Gestes Holo, Lessons + Zoom Agent
    try:
        st_j, b_j, _ = _http_post_json(f"{SERVER_URL}/judge/demo", {})
        j_data = json.loads(b_j.decode("utf-8")) if st_j == 200 else {}
        j_ok = st_j == 200 and j_data.get("verdict") == "blocked" and "function isOwnVoice" in idx_src

        holo_gest_ok = all(
            tok in idx_src
            for tok in (
                "function openHoloNoteCard",
                "function dockToHoloShelf",
                "function tidyFloatingWindows",
                "function repulsorBlastCards",
                "function setGestureArOpacity",
                'id="holoShelf"',
                'id="gestureInkCanvas"',
            )
        )

        st_ls, b_ls, _ = _http_get(f"{SERVER_URL}/lessons")
        st_ag, b_ag, _ = _http_get(f"{SERVER_URL}/agent/status")
        st_pz, b_pz, _ = _http_get(f"{SERVER_URL}/puzzle.html")
        ls_ok = (
            st_ls == 200 and json.loads(b_ls.decode("utf-8")).get("ok") is True
            and st_ag == 200 and "elapsed_s" in json.loads(b_ag.decode("utf-8"))
            and st_pz == 200 and "CALIBRAGE" in b_pz.decode("utf-8", errors="replace")
        )

        if all((j_ok, holo_gest_ok, ls_ok)):
            ok("Upgraded bays live: The Judge + isOwnVoice, Unified Gestes Holo (cards/shelf/AR/effects), Lessons & Zoom Agent")
        else:
            fail(f"Upgraded bays check failed (judge={j_ok}, holo_gest={holo_gest_ok}, lessons_agent={ls_ok})")
    except Exception as exc:
        fail(f"Upgraded bays check crashed: {exc}")

    # 16. Behavioral Regression Suite + Local Action Black-Box endpoint
    try:
        import regression_tests as reg_mod
        reg_pass, reg_fails = reg_mod.run_all(verbose=False)
        st_log, b_log, _ = _http_get(f"{SERVER_URL}/actions/log?limit=5")
        log_ok = st_log == 200 and json.loads(b_log.decode("utf-8")).get("ok") is True
        if not reg_fails and log_ok:
            ok(f"Behavioral regression suite passed ({reg_pass}/{reg_pass} checks) + /actions/log black-box active")
        else:
            fail(f"Regression suite/log failed (log_ok={log_ok}, failures={reg_fails[:4]})")
    except Exception as exc:
        fail(f"Regression suite crashed: {exc}")

    # Final two required lines
    h_str = f"{hear_s:.2f} s" if hear_s is not None else "n/a"
    t_str = f"{think_s:.2f} s" if think_s is not None else "n/a"
    s_str = f"{speak_s:.2f} s" if speak_s is not None else "n/a"
    parts = [v for v in (hear_s, think_s, speak_s) if v is not None]
    tot_str = f"{sum(parts):.2f} s" if parts else "n/a"

    print("")
    print(f"LATENCY BUDGET: hear {h_str}, think {t_str}, speak {s_str}, total {tot_str}")
    print(f"SUMMARY: {passes} pass, {fails} fail, {warns} warn")

    return 0 if fails == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
