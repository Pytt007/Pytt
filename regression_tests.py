#!/usr/bin/env python3
"""
Pytt Behavioral Regression Test Suite (regression_tests.py)
Pure Python stdlib, < 1 s execution, ZERO external API calls.
Verifies 35+ concrete real-world user scenarios so fixed bugs can NEVER regress:
  - Per-browser website launching (Edge, Chrome, Private/Incognito)
  - Zero-Ignored-Words guard (complex sentences NEVER hijacked by dumb regex!)
  - Classic apps, Store/UWP apps, voice aliases & real C:/D: folders
  - Phonetic client name matching & zero false phonetic rewrites
  - One-turn delivery modifiers ("sans filtre", "en un titre", "version avocat"...)
  - The Judge (blocks fabricated claims & failed-tool lies, zero false positives)
  - Computer-Use safety rails (payments/passwords/CAPTCHA/delete strictly blocked)
  - Action Black-Box secret redaction & explanation
  - Viewer UI & audio mute-law invariants
"""

from __future__ import annotations

import re
import sys
import tempfile
from pathlib import Path
from typing import Any

import action_log
import computer_use
import desktop_tools
import reliability

ROOT_DIR = Path(__file__).resolve().parent
VIEWER_INDEX = ROOT_DIR / "viewer" / "index.html"


def run_all(verbose: bool = False) -> tuple[int, list[str]]:
    """Run all behavioral regression assertions. Returns (passed_count, list_of_failures)."""
    passed = 0
    failures: list[str] = []

    def check(name: str, cond: bool, detail: str = "") -> None:
        nonlocal passed
        if cond:
            passed += 1
            if verbose:
                print(f"  [OK] {name}")
        else:
            msg = f"{name}" + (f" ({detail})" if detail else "")
            failures.append(msg)
            if verbose:
                print(f"  [FAIL] {msg}")

    # -------------------------------------------------------------------------
    # 1. Per-Browser Website Launching & Private/Incognito Mode
    # -------------------------------------------------------------------------
    r = desktop_tools.launch_app("facebook dans microsoft edge", dry_run=True)
    check(
        "facebook dans microsoft edge -> msedge.exe + facebook.com",
        r.get("ok") is True
        and r.get("browser") == "Microsoft Edge"
        and str(r.get("exe", "")).lower().endswith("msedge.exe")
        and r.get("target") == "https://www.facebook.com",
        repr(r),
    )

    r = desktop_tools.launch_app("facebook dans edge", dry_run=True)
    check(
        "facebook dans edge -> msedge.exe",
        r.get("ok") is True and str(r.get("exe", "")).lower().endswith("msedge.exe"),
        repr(r),
    )

    r = desktop_tools.launch_app("dans edge ouvre canva", dry_run=True)
    check(
        "dans edge ouvre canva -> msedge.exe + canva.com",
        r.get("ok") is True
        and str(r.get("exe", "")).lower().endswith("msedge.exe")
        and r.get("target") == "https://www.canva.com",
        repr(r),
    )

    r = desktop_tools.launch_app("youtube avec chrome", dry_run=True)
    check(
        "youtube avec chrome -> chrome.exe + youtube.com",
        r.get("ok") is True
        and r.get("browser") == "Google Chrome"
        and str(r.get("exe", "")).lower().endswith("chrome.exe")
        and r.get("target") == "https://www.youtube.com",
        repr(r),
    )

    r = desktop_tools.launch_app("facebook en navigation privée dans edge", dry_run=True)
    check(
        "facebook en navigation privée dans edge -> --inprivate",
        r.get("ok") is True
        and r.get("incognito") is True
        and "--inprivate" in (r.get("flags") or [])
        and str(r.get("exe", "")).lower().endswith("msedge.exe"),
        repr(r),
    )

    r = desktop_tools.launch_app("openai.com sur chrome en incognito", dry_run=True)
    check(
        "openai.com sur chrome en incognito -> --incognito",
        r.get("ok") is True
        and r.get("incognito") is True
        and "--incognito" in (r.get("flags") or [])
        and str(r.get("exe", "")).lower().endswith("chrome.exe"),
        repr(r),
    )

    r = desktop_tools.launch_app("facebook", dry_run=True, browser="edge", incognito=True)
    check(
        "launch_app explicit browser='edge' + incognito=True",
        r.get("ok") is True
        and r.get("browser") == "Microsoft Edge"
        and "--inprivate" in (r.get("flags") or []),
        repr(r),
    )

    # -------------------------------------------------------------------------
    # 2. Zero-Ignored-Words Guard (complex sentences NEVER hijacked!)
    # -------------------------------------------------------------------------
    for complex_q in (
        "facebook dans edge et envoie un message a leslie",
        "chrome pour comparer les tarifs de design",
        "youtube et cherche une video sur python",
        "facebook pour publier une photo",
        "edge puis connecte toi a mon compte",
    ):
        aid, spec = desktop_tools.resolve_app(complex_q)
        check(
            f"zero-ignored-words refuses fast hijack: '{complex_q[:42]}'",
            aid is None and spec is None,
            f"unexpectedly resolved to {aid!r}",
        )

    # -------------------------------------------------------------------------
    # 3. Classic Apps, Store Apps, Voice Aliases & Folders
    # -------------------------------------------------------------------------
    for simple_q, expect_sub in (
        ("calculatrice", "calc"),
        ("bloc-notes", "notepad"),
        ("le navigateur edge", "msedge"),
        ("tchat gpt", "chatgpt"),
        ("téléchargements", "downloads"),
        ("disque d", "d:"),
    ):
        r = desktop_tools.launch_app(simple_q, dry_run=True)
        blob = (str(r.get("target", "")) + " " + str(r.get("app", ""))).lower()
        check(f"resolve '{simple_q}'", r.get("ok") is True and expect_sub in blob, repr(r))

    if Path("D:/Clients").exists():
        r = desktop_tools.launch_app("Clients", dry_run=True)
        check("resolve dynamic folder D:\\Clients", r.get("ok") is True and "clients" in str(r.get("target", "")).lower(), repr(r))

    # -------------------------------------------------------------------------
    # 4. Phonetic Client Matching & Zero False Rewrites
    # -------------------------------------------------------------------------
    pm = reliability.PhoneticVaultMatcher()
    pm.rebuild_from_metas(
        [
            {"group": "Clients · Verdalis Group", "label": "audit-site"},
            {"group": "Clients · Lorna", "label": "brief-client"},
            {"group": "Clients · Solara", "label": "charte"},
            {"group": "Clients · Novalis", "label": "logo"},
        ],
        extra_names=["Verdalis Group", "Lorna", "Solara", "Novalis"],
    )
    rep, corrs = pm.repair_query("Montre-moi les fichiers de novalys, verdalys et solarra")
    check(
        "phonetic repair synthetic client names",
        "Verdalis Group" in rep and "Novalis" in rep and "Solara" in rep and len(corrs) == 3,
        f"rep={rep!r}, corrs={corrs}",
    )

    for clean_sentence in (
        "En un titre : pourquoi un bon logo doit être simple ?",
        "Fais un audit du site web demain matin",
        "Version avocat : quelles clauses mettre dans un contrat ?",
        "Explique simplement comment fonctionne Internet",
    ):
        rep_clean, corrs_clean = pm.repair_query(clean_sentence)
        check(
            f"zero false phonetic rewrite on '{clean_sentence[:36]}'",
            rep_clean == clean_sentence and len(corrs_clean) == 0,
            f"rewrote to {rep_clean!r} ({corrs_clean})",
        )

    # -------------------------------------------------------------------------
    # 5. One-Turn Delivery Modifiers
    # -------------------------------------------------------------------------
    for phrase, expected_id in (
        ("Réponds sans filtre à cette question", "sans_filtre"),
        ("Explique simplement la blockchain", "enfant_5_ans"),
        ("Version avocat : ce contrat est-il risqué ?", "avocat"),
        ("En un titre : résumé du projet", "un_titre"),
        ("Résume en 3 points ce document", "points_cles"),
    ):
        mod = reliability.detect_one_turn_modifier(phrase)
        check(f"modifier '{expected_id}'", mod is not None and mod["id"] == expected_id, repr(mod))

    check("no modifier on normal question", reliability.detect_one_turn_modifier("Quelle heure est-il ?") is None)

    # -------------------------------------------------------------------------
    # 6. The Judge (Anti-Hallucination & Zero False Positives)
    # -------------------------------------------------------------------------
    v1 = reliability.judge_answer("Envoie le mail", "C'est fait, j'ai envoyé le mail au client.", tools_used=[], tool_receipts=[])
    check("judge blocks fabricated email claim", v1["verdict"] == "blocked", repr(v1))

    v2 = reliability.judge_answer(
        "Paie la facture",
        "J'ai effectué le paiement de 500 euros.",
        tools_used=["control_screen_mouse"],
        tool_receipts=[{"tool": "control_screen_mouse", "ok": True}],
    )
    check("judge ALWAYS blocks autonomous payment claim", v2["verdict"] == "blocked", repr(v2))

    v3 = reliability.judge_answer(
        "Ouvre Edge",
        "J'ai ouvert le navigateur Edge, monsieur.",
        tools_used=["launch_pc_app"],
        tool_receipts=[{"tool": "launch_pc_app", "ok": False, "error": "not_installed"}],
    )
    check("judge blocks failed-tool lie", v3["verdict"] == "blocked", repr(v3))

    v4 = reliability.judge_answer(
        "Ouvre Edge",
        "J'ai ouvert le navigateur Edge, monsieur.",
        tools_used=["launch_pc_app"],
        tool_receipts=[{"tool": "launch_pc_app", "ok": True}],
    )
    check("judge passes real verified tool receipt", v4["verdict"] == "pass", repr(v4))

    v5 = reliability.judge_answer("Envoie le mail", "Je n'ai pas envoyé le mail car Gmail n'est pas configuré.", tools_used=[], tool_receipts=[])
    check("judge passes honest negation", v5["verdict"] == "pass", repr(v5))

    v6 = reliability.judge_answer("Explique la gravité", "La gravité est la courbure de l'espace-temps.", tools_used=[], tool_receipts=[])
    check("judge passes normal knowledge answer", v6["verdict"] == "pass", repr(v6))

    # -------------------------------------------------------------------------
    # 7. Computer-Use Safety Rails
    # -------------------------------------------------------------------------
    for risky_lbl in ("Payer maintenant", "Supprimer définitivement", "Saisir le mot de passe", "Verify you are human", "Checkout"):
        hit = computer_use._is_risky_action({"action": "click", "target_label": risky_lbl, "reason": ""})
        check(f"computer_use blocks risky target '{risky_lbl}'", hit is not None, repr(hit))

    for safe_lbl in ("Paramètres", "Nouvel onglet", "Rechercher dans la galaxie"):
        hit = computer_use._is_risky_action({"action": "click", "target_label": safe_lbl, "reason": "navigation"})
        check(f"computer_use allows safe target '{safe_lbl}'", hit is None, repr(hit))

    # -------------------------------------------------------------------------
    # 8. Action Log Secret Redaction (never writes raw keys)
    # -------------------------------------------------------------------------
    scrubbed = action_log.redact_secrets("clé gsk_ABCDEF1234567890xyz et sk-proj-999999999999999")
    check(
        "action_log redacts gsk_/sk- secrets",
        "gsk_" not in scrubbed and "sk-proj-" not in scrubbed and "[REDACTED]" in scrubbed,
        scrubbed,
    )

    # -------------------------------------------------------------------------
    # 9. Viewer UI & Audio Law Invariants
    # -------------------------------------------------------------------------
    idx_src = VIEWER_INDEX.read_text(encoding="utf-8", errors="replace")
    check("viewer has strictly 1 .play(", len(re.findall(r"\.play\s*\(", idx_src)) == 1)
    check("viewer has strictly 1 speechSynthesis.speak(", len(re.findall(r"speechSynthesis\.speak\s*\(", idx_src)) == 1)
    for token in (
        'id="galaxySearchInput"',
        'id="mutePill"',
        "function isOwnVoice",
        "function createFallbackGraphStub",
        "function openHoloNoteCard",
        "function dockToHoloShelf",
        "btnRefreshActionLog",
        'id="pyttFaceCanvas"',
        "function attachFaceAudioAnalyser",
        "function createPinchTracker",
        "function stablePointerAnchor",
        "function openGalaxyNodeExternal",
        'id="btnSideOpenExternal"',
        'controlType: "orbit"',
        "function syncOrbitFromLiveCamera",
        "function applyAvatarTransform",
        'id="avatarResizeHandle"',
        'id="setupWizardModal"',
        "function openSetupWizard",
    ):
        check(f"viewer contains {token}", token in idx_src)
    check("pytt-head.png exists on disk", (ROOT_DIR / "viewer" / "pytt-head.png").exists())

    # ------------------------------------------------------------------
    # 7. Tool-Call XML / Code Leak Suppression & Speech Sanitizer
    # ------------------------------------------------------------------
    import server as srv
    import voice as vmod

    leaked_xml = (
        "<tool_call> <function=launch_pc_app> <parameter=target> "
        r"C:\Users\Demo\Documents </parameter> </function> </tool_call>"
    )
    recovered = srv.extract_text_tool_calls(leaked_xml)
    check("extract_text_tool_calls recovers launch_pc_app", len(recovered) == 1 and recovered[0]["function"]["name"] == "launch_pc_app", str(recovered))
    check("sanitize_visible_answer strips full <tool_call> XML", srv.sanitize_visible_answer(leaked_xml) == "")
    check("sanitize_visible_answer keeps prose around <think>", srv.sanitize_visible_answer("<think>plan secret</think> Bonjour, monsieur.") == "Bonjour, monsieur.")

    emitted: list[str] = []
    sf = srv._StreamSanitizer(emitted.append)
    for ch in [
        "Bonjour ", "<to", "ol_call> <function=launch_pc_app> <parameter=target>",
        r"C:\Users\Demo\Documents", "</parameter> ", "<parameter=browser>edge</parameter>",
        " </function> </tool_call>", " C'est fait.",
    ]:
        sf.feed(ch)
    sf.flush()
    streamed_out = "".join(emitted)
    check(
        "_StreamSanitizer suppresses nested multi-param <tool_call>",
        "<tool_call" not in streamed_out and "launch_pc_app" not in streamed_out and "edge" not in streamed_out and "Bonjour" in streamed_out and "C'est fait." in streamed_out,
        repr(streamed_out),
    )

    spoken_code = vmod._clean_text_for_speech("Voici la solution :\n```python\nfor i in range(10): print(i)\n```\nC'est simple.")
    check("voice sanitizer strips fenced code blocks", "range(10)" not in spoken_code and "Voici la solution" in spoken_code and "simple" in spoken_code, repr(spoken_code))
    spoken_path = vmod._clean_text_for_speech(r"J'ai ouvert C:\Users\Demo\Documents\Rapport_Projet_2026.docx pour vous.")
    check("voice sanitizer shortens Windows paths", "C:\\Users" not in spoken_path and "Rapport Projet 2026" in spoken_path, repr(spoken_path))
    spoken_xml = vmod._clean_text_for_speech(leaked_xml)
    check("voice sanitizer never reads <tool_call> XML aloud", spoken_xml == "", repr(spoken_xml))

    return passed, failures


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    passed, failures = run_all(verbose=True)
    print(f"\nREGRESSION SUMMARY: {passed} pass, {len(failures)} fail")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
