#!/usr/bin/env python3
"""
Pytt Reliability & Reflex Layer (reliability.py)
Pure Python standard library (zero external dependencies, ~1 ms runtime).
Provides 3 high-impact reliability upgrades:
  1. Speech-Proof Phonetic Vault Matcher: repairs Whisper mishearings of
     client/folder/project names ("virda" -> "Verda Group", "solara" -> "Solara")
     before semantic RAG recall and invoice extraction.
  2. One-Turn Delivery Modifiers: recognizes temporary style overrides
     ("sans filtre", "explique comme à un enfant de 5 ans", "version avocat",
     "en un titre", "en 3 points") without mutating permanent preferences.
  3. The Judge: post-generation action-claim verifier that catches and blocks
     hallucinated "done / sent / booked / called / paid / deleted" claims when
     zero real tool receipts back them up.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from typing import Any


def normalize_plain(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", (text or "").lower())
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def phonetic_key(word: str) -> str:
    """
    French + English phonetic skeleton key.
    Folds common Whisper confusions: c/s/z, d/t, v/f, b/p, g/j, qu/k, ph/f,
    nasal/vowel pairs, and doubled consonants while keeping syllable structure.
    """
    s = re.sub(r"[^a-z0-9]", "", normalize_plain(word))
    if len(s) <= 2:
        return s
    # Multi-letter French/English phonetic folds (order matters)
    replacements = [
        ("ph", "f"),
        ("qu", "k"),
        ("ch", "s"),
        ("sh", "s"),
        ("eau", "o"),
        ("au", "o"),
        ("ou", "u"),
        ("oo", "u"),
        ("ee", "i"),
        ("ea", "i"),
        ("ai", "e"),
        ("ei", "e"),
        ("ey", "e"),
        ("ay", "e"),
        ("an", "a"),
        ("en", "a"),
        ("in", "i"),
        ("yn", "i"),
        ("on", "o"),
        ("un", "o"),
        ("tion", "so"),
        ("sion", "so"),
        ("ck", "k"),
        ("gu", "k"),
    ]
    for src, dst in replacements:
        s = s.replace(src, dst)
    # Single-letter consonant equivalence folds (from Jev Prompt 08)
    s = re.sub(r"c(?=[eiy])", "s", s)
    trans = str.maketrans({
        "c": "k",
        "q": "k",
        "z": "s",
        "d": "t",
        "v": "f",
        "b": "p",
        "g": "k",
        "j": "s",
        "y": "i",
        "w": "u",
        "x": "ks",
        "h": "",
    })
    s = s.translate(trans)
    # Collapse consecutive identical letters
    s = re.sub(r"(.)\1+", r"\1", s)
    # Strip trailing silent French 's' or 'e' if long enough
    if len(s) >= 5 and s.endswith(("e", "s", "t")):
        s = s[:-1]
    return s


# Common everyday French words that should NEVER be rewritten into a client name
_PROTECTED_COMMON_WORDS = {
    "un", "une", "le", "la", "les", "de", "du", "des", "au", "aux", "en", "et", "ou",
    "ce", "ca", "se", "sa", "ta", "ma", "me", "te", "ne", "pas", "si", "ni", "il", "je", "tu", "on",
    "audit", "site", "simple", "bon", "bonne", "doit", "peut", "veut", "fait", "fais", "cree", "genere",
    "bonjour", "bonsoir", "salut", "merci", "pytt", "monsieur", "facture", "devis",
    "proposition", "client", "clients", "dossier", "fichier", "document", "projet",
    "projets", "ouvre", "ouvrir", "lance", "lancer", "ferme", "fermer", "cherche",
    "chercher", "trouve", "trouver", "montre", "montrer", "ecran", "souris", "image",
    "photo", "video", "audio", "voix", "micro", "clavier", "internet", "meteo",
    "heure", "temps", "demain", "hier", "aujourd", "matin", "soir", "semaine",
    "mois", "annee", "euros", "euro", "francs", "dollars", "total", "montant",
    "prix", "tarif", "budget", "charte", "logo", "graphique", "design", "site",
    "page", "note", "notes", "rappel", "memoire", "galaxie", "noyau", "mode",
    "theme", "rouge", "bleu", "vert", "noir", "blanc", "grand", "petit", "court",
    "long", "simple", "rapide", "local", "cloud", "groq", "ollama", "google",
    "apple", "windows", "chrome", "edge", "firefox", "chatgpt", "claude", "notion",
    "gmail", "drive", "slack", "discord", "telegram", "whatsapp", "spotify", "youtube",
    "groupe", "group", "studio", "agence", "travail", "detente", "etude", "conduite",
    "nouvelle", "nouveau", "ancien", "final", "finale", "version", "rapport", "bilan",
    "resume", "liste", "table", "carte", "monde", "paris", "lyon", "tokyo", "france",
    "avocat", "enfant", "filtre", "titre", "point", "points", "juge", "lecon",
    "holo", "deck", "gestes", "camera", "puzzle", "regarde", "faire", "tour",
    "comment", "pourquoi", "quand", "combien", "quel", "quelle", "quels", "quelles",
    "avec", "sans", "pour", "dans", "sous", "entre", "vers", "chez", "depuis",
    "pendant", "avant", "apres", "toujours", "jamais", "encore", "aussi", "tres",
    "bien", "mal", "trop", "assez", "plus", "moins", "tout", "tous", "toute", "toutes",
    "cette", "cet", "ces", "mon", "ton", "son", "notre", "votre", "leur", "leurs",
    "etre", "avoir", "aller", "venir", "voir", "savoir", "pouvoir", "vouloir", "devoir",
    "parler", "ecrire", "lire", "dire", "prendre", "donner", "mettre", "passer",
    "envoyer", "envoye", "envoyee", "creer", "cree", "ajoute", "ajouter", "supprime",
    "supprimer", "efface", "effacer", "appelle", "appeler", "reserve", "reserver",
    "applique", "application", "programme", "programmes", "telechargements", "bureau",
    "racine", "disque", "ordinateur", "systeme", "parametre", "parametres",
    "documents", "downloads", "desktop", "applications", "clients", "captures",
}


class PhoneticVaultMatcher:
    """
    Maintains a dynamic index of canonical client/project/folder/document names
    drawn from Pytt's live Galaxy and D:\\Clients directory, and repairs Whisper
    phonetic slips before retrieval or invoicing.
    """

    def __init__(self) -> None:
        self._entities: list[dict[str, Any]] = []

    def rebuild_from_metas(self, metas: list[dict[str, Any]], extra_names: list[str] | None = None) -> None:
        """
        Index ONLY true named entities (D:\\Clients folders & Galaxy constellation groups)
        so everyday French words are NEVER mis-rewritten into random filenames.
        """
        raw_names: set[str] = set()
        for m in metas or []:
            grp = str(m.get("group") or "").strip()
            if grp:
                if "·" in grp:
                    tail = grp.split("·", 1)[1].strip()
                    if tail:
                        raw_names.add(tail)
                elif ":" in grp:
                    tail = grp.split(":", 1)[1].strip()
                    if tail:
                        raw_names.add(tail)
                else:
                    raw_names.add(grp)

        for en in (extra_names or []):
            s = str(en or "").strip()
            if len(s) >= 3:
                raw_names.add(s)

        entities: list[dict[str, Any]] = []
        seen_norm: set[str] = set()
        for name in sorted(raw_names, key=lambda x: (-len(x), x.lower())):
            norm = normalize_plain(name).strip()
            tokens = [t for t in re.findall(r"[a-z0-9]{3,}", norm) if t not in _PROTECTED_COMMON_WORDS]
            if not tokens or norm in seen_norm:
                continue
            # Require at least one distinctive non-common token of length >= 4
            if not any(len(t) >= 4 for t in tokens):
                continue
            seen_norm.add(norm)
            primary = tokens[0]
            entities.append({
                "canonical": name,
                "norm": norm,
                "tokens": tokens,
                "primary": primary,
                "primary_key": phonetic_key(primary),
                "full_key": phonetic_key("".join(tokens)),
            })

        self._entities = entities

    def repair_query(self, text: str) -> tuple[str, list[dict[str, str]]]:
        """
        Inspect query words & bigrams; if a non-common word sounds closely like
        an indexed client/folder name, replace it with the canonical name.
        Returns (repaired_text, [{"heard": ..., "matched": ...}]).
        """
        if not text or not self._entities:
            return text, []

        norm_full = normalize_plain(text)
        # Skip entities already spelled accurately in the query
        present_norms = {e["norm"] for e in self._entities if e["norm"] in norm_full or e["primary"] in norm_full}

        word_matches = list(re.finditer(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9]+", text))
        if not word_matches:
            return text, []

        replacements: list[tuple[int, int, str, str]] = []
        used_spans: set[tuple[int, int]] = set()

        # Pass 1: check adjacent bigrams against multi-word entities (e.g., "ver da" -> "Verda Group")
        for i in range(len(word_matches) - 1):
            m1, m2 = word_matches[i], word_matches[i + 1]
            between = text[m1.end():m2.start()]
            if not re.fullmatch(r"[\s'-]{1,3}", between):
                continue
            w1 = normalize_plain(m1.group(0))
            w2 = normalize_plain(m2.group(0))
            if len(w1) < 3 or len(w2) < 2:
                continue
            if w1 in _PROTECTED_COMMON_WORDS or w2 in _PROTECTED_COMMON_WORDS:
                continue
            joined = w1 + w2
            if len(joined) < 5:
                continue
            jkey = phonetic_key(joined)
            best_ent = None
            best_score = 0.0
            for ent in self._entities:
                if ent["norm"] in present_norms:
                    continue
                if jkey[:1] != ent["primary_key"][:1]:
                    continue
                target_keys = [ent["full_key"], ent["primary_key"]]
                for tk in target_keys:
                    if not tk or len(tk) < 4:
                        continue
                    sim = difflib.SequenceMatcher(None, jkey, tk).ratio()
                    str_sim = difflib.SequenceMatcher(None, joined, ent["primary"]).ratio()
                    score = (sim * 0.55) + (str_sim * 0.45)
                    if (sim >= 0.88 and str_sim >= 0.65) or (sim >= 0.82 and str_sim >= 0.76):
                        if score > best_score:
                            best_score = score
                            best_ent = ent
            if best_ent:
                span = (m1.start(), m2.end())
                replacements.append((span[0], span[1], text[span[0]:span[1]], best_ent["canonical"]))
                used_spans.add((m1.start(), m1.end()))
                used_spans.add((m2.start(), m2.end()))
                present_norms.add(best_ent["norm"])

        # Pass 2: check single tokens (len >= 4) against entity primary tokens
        for m in word_matches:
            if (m.start(), m.end()) in used_spans:
                continue
            raw_tok = m.group(0)
            tok = normalize_plain(raw_tok)
            if len(tok) < 4 or tok in _PROTECTED_COMMON_WORDS or tok.isdigit():
                continue
            tkey = phonetic_key(tok)
            if len(tkey) < 3:
                continue
            best_ent = None
            best_score = 0.0
            for ent in self._entities:
                if ent["norm"] in present_norms:
                    continue
                pk = ent["primary_key"]
                prim = ent["primary"]
                if len(prim) < 4:
                    continue
                # Quick length guard to avoid bizarre matches
                if abs(len(tok) - len(prim)) > max(3, int(len(prim) * 0.45)):
                    continue
                # First phonetic letter guard for short tokens
                if len(tok) <= 6 and tkey[:1] != pk[:1]:
                    continue
                p_sim = difflib.SequenceMatcher(None, tkey, pk).ratio()
                s_sim = difflib.SequenceMatcher(None, tok, prim).ratio()
                # Exact phonetic match OR strong phonetic + spelling proximity
                is_hit = (tkey == pk and s_sim >= 0.52) or (p_sim >= 0.86 and s_sim >= 0.64) or (s_sim >= 0.84)
                if is_hit:
                    score = (p_sim * 0.55) + (s_sim * 0.45)
                    if score > best_score:
                        best_score = score
                        best_ent = ent
            if best_ent:
                replacements.append((m.start(), m.end(), raw_tok, best_ent["canonical"]))
                present_norms.add(best_ent["norm"])

        if not replacements:
            return text, []

        # Apply non-overlapping replacements right-to-left
        replacements.sort(key=lambda r: r[0], reverse=True)
        out = text
        corrections: list[dict[str, str]] = []
        last_start = len(out) + 1
        for start, end, heard, matched in replacements:
            if end > last_start:
                continue
            out = out[:start] + matched + out[end:]
            last_start = start
            corrections.append({"heard": heard, "matched": matched})
        corrections.reverse()
        return out, corrections

    def match_client_name(self, query: str) -> str | None:
        """Resolve a possibly misspelled client name against known client entities."""
        q = normalize_plain(query).strip()
        if not q:
            return None
        for ent in self._entities:
            if q == ent["norm"] or q in ent["norm"] or ent["norm"] in q:
                return ent["canonical"]
        repaired, corrs = self.repair_query(query)
        if corrs:
            return corrs[0]["matched"]
        qk = phonetic_key(q)
        best = None
        best_sc = 0.0
        for ent in self._entities:
            sc = max(
                difflib.SequenceMatcher(None, qk, ent["primary_key"]).ratio(),
                difflib.SequenceMatcher(None, qk, ent["full_key"]).ratio(),
            )
            if sc > best_sc and sc >= 0.78:
                best_sc = sc
                best = ent["canonical"]
        return best


# =============================================================================
# 2. ONE-TURN DELIVERY MODIFIERS (Never mutates permanent user preferences)
# =============================================================================
ONE_TURN_MODIFIERS: list[tuple[str, str, re.Pattern[str], str]] = [
    (
        "sans_filtre",
        "🔥 Sans filtre",
        re.compile(
            r"\b(sans filtre|ne te retiens pas|reponds? cash|dis[- ]le cash|parle cash|en mode brut|sois brutalement honnete|no filter|don'?t hold back)\b",
            re.IGNORECASE,
        ),
        "MODIFICATEUR POUR CE TOUR UNIQUEMENT — SANS FILTRE : sois direct, franc, incisif, zéro langue de bois et zéro formule de politesse inutile ; va droit aux faits et aux vraies failles.",
    ),
    (
        "enfant_5_ans",
        "🧸 Expliqué simplement",
        re.compile(
            r"\b(comme a un enfant(?:\s+de\s+\d+\s+ans)?|explique[- ]moi simplement|explique simplement|vulgarise|en termes tres simples|eli5|like i'?m five)\b",
            re.IGNORECASE,
        ),
        "MODIFICATEUR POUR CE TOUR UNIQUEMENT — VULGARISATION EXTRÊME : explique comme à un enfant curieux de 5 à 8 ans avec une image concrète du quotidien et zéro jargon technique.",
    ),
    (
        "avocat",
        "⚖ Version Avocat",
        re.compile(
            r"\b(version avocat|en mode avocat|comme un avocat|angle juridique|point de vue juridique|lawyer mode)\b",
            re.IGNORECASE,
        ),
        "MODIFICATEUR POUR CE TOUR UNIQUEMENT — ANGLE JURIDIQUE / AVOCAT : réponds avec la rigueur d'un juriste d'affaires français (obligations, clauses clés, risques, limites de responsabilité) tout en restant clair.",
    ),
    (
        "un_titre",
        "📰 En un titre",
        re.compile(
            r"\b(en un seul titre|en un titre|en une seule phrase|en une ligne|version titre|one headline|in one line)\b",
            re.IGNORECASE,
        ),
        "MODIFICATEUR POUR CE TOUR UNIQUEMENT — UN SEUL TITRE : réponds EXCLUSIVEMENT par UNE seule phrase percutante façon titre de presse (15 mots max), rien d'autre.",
    ),
    (
        "points_cles",
        "📌 3 points clés",
        re.compile(
            r"\b(en 3 points|en trois points|en points cles|bullet points|en liste courte)\b",
            re.IGNORECASE,
        ),
        "MODIFICATEUR POUR CE TOUR UNIQUEMENT — 3 POINTS CLÉS : structure ta réponse en exactement 3 points courts et actionnables, sans longue introduction.",
    ),
]


def detect_one_turn_modifier(question: str) -> dict[str, str] | None:
    norm = normalize_plain(question)
    for mod_id, label, pattern, instruction in ONE_TURN_MODIFIERS:
        if pattern.search(norm):
            return {
                "id": mod_id,
                "label": label,
                "instruction": instruction,
            }
    return None


# =============================================================================
# 3. THE JUDGE — POST-GENERATION ACTION-CLAIM VERIFIER (Jev Prompt 09)
# =============================================================================
# Detects concrete first-person past-tense claims that Pytt performed a real-world
# external or system side-effect (email sent, invoice sent/created, call placed,
# booking made, payment sent, file deleted, mouse clicked, app launched, reminder set).
_ACTION_CLAIM_RULES: list[tuple[str, str, re.Pattern[str], set[str]]] = [
    (
        "email_sent",
        "envoi d'e-mail / message",
        re.compile(
            r"\b(?:j['’]ai\s+(?:bien\s+)?(?:envoye|transmis|expedie|poste|publie)\s+(?:le\s+|la\s+|l['’]|un\s+|une\s+|votre\s+|ton\s+)?(?:mail|e-?mail|courriel|message|sms|whatsapp|telegram|slack|discord|tweet|post)|"
            r"(?:le\s+|votre\s+|l['’])?(?:mail|e-?mail|courriel|message)\s+(?:a\s+ete\s+|est\s+bien\s+)?(?:envoye|transmis)|"
            r"i(?:'ve| have)\s+(?:just\s+)?(?:sent|emailed|messaged)\s+(?:the\s+|your\s+)?(?:email|message|invoice|slack|telegram))\b",
            re.IGNORECASE,
        ),
        {"send_email", "send_message", "telegram_send", "create_invoice_pdf", "control_screen_mouse"},
    ),
    (
        "invoice_created",
        "création ou envoi de facture / devis PDF",
        re.compile(
            r"\b(?:j['’]ai\s+(?:bien\s+)?(?:genere|cree|edite|envoye|prepare)\s+(?:la\s+|le\s+|une\s+|un\s+|votre\s+)?(?:facture|devis|proposition)\s*(?:pdf)?|"
            r"(?:la\s+facture|le\s+devis)\s+(?:a\s+ete\s+|est\s+bien\s+)?(?:generee?|creee?|envoyee?)|"
            r"i(?:'ve| have)\s+(?:generated|created|sent)\s+(?:the\s+|your\s+)?(?:invoice|quote))\b",
            re.IGNORECASE,
        ),
        {"create_invoice_pdf"},
    ),
    (
        "call_or_booking",
        "appel téléphonique ou réservation externe",
        re.compile(
            r"\b(?:j['’]ai\s+(?:bien\s+)?(?:appele|telephone|contacte\s+par\s+telephone|reserve|confirme\s+la\s+reservation|pris\s+rendez-vous)|"
            r"(?:la\s+reservation|le\s+rendez-vous|la\s+table)\s+(?:est\s+|a\s+ete\s+)(?:confirmee?|reservee?)|"
            r"i(?:'ve| have)\s+(?:called|booked|reserved|confirmed\s+the\s+booking))\b",
            re.IGNORECASE,
        ),
        {"phone_call", "booking_call", "control_screen_mouse"},
    ),
    (
        "payment_or_transfer",
        "paiement ou virement bancaire",
        re.compile(
            r"\b(?:j['’]ai\s+(?:bien\s+)?(?:paye|regle|effectue\s+le\s+(?:paiement|virement)|transfere\s+l['’]argent)|"
            r"(?:le\s+paiement|le\s+virement)\s+(?:a\s+ete\s+|est\s+)(?:effectue|valide|envoye)|"
            r"i(?:'ve| have)\s+(?:paid|completed\s+the\s+payment|transferred\s+the\s+funds))\b",
            re.IGNORECASE,
        ),
        set(),  # Pytt NEVER pays autonomously — ALWAYS block fabricated payment claims!
    ),
    (
        "file_deleted",
        "suppression ou modification de fichier",
        re.compile(
            r"\b(?:j['’]ai\s+(?:bien\s+)?(?:supprime|efface|detruit)\s+(?:le\s+|les\s+|ce\s+|votre\s+)?(?:fichier|dossier|document|facture)|"
            r"i(?:'ve| have)\s+(?:deleted|removed)\s+(?:the\s+|your\s+)?(?:file|folder|document))\b",
            re.IGNORECASE,
        ),
        {"delete_file", "control_screen_mouse"},
    ),
    (
        "pc_action_done",
        "action PC (ouverture, clic ou lancement)",
        re.compile(
            r"\b(?:j['’]ai\s+(?:bien\s+)?(?:ouvert|lance|ferme|clique\s+sur|tape\s+dans)\s+(?:l['’]application|le\s+dossier|le\s+bouton|la\s+fenetre|le\s+navigateur|chatgpt|chrome|edge|whatsapp|spotify|word|excel|photoshop)|"
            r"i(?:'ve| have)\s+(?:opened|launched|clicked|closed)\s+(?:the\s+)?(?:app|window|button|folder))\b",
            re.IGNORECASE,
        ),
        {"launch_pc_app", "close_pc_app", "control_screen_mouse", "control_media", "replay_lesson"},
    ),
    (
        "reminder_or_memory",
        "enregistrement de rappel ou mémoire",
        re.compile(
            r"\b(?:j['’]ai\s+(?:bien\s+)?(?:programme|enregistre|ajoute)\s+(?:le\s+|un\s+|votre\s+)?rappel|"
            r"i(?:'ve| have)\s+(?:set|scheduled)\s+(?:the\s+|a\s+)?reminder)\b",
            re.IGNORECASE,
        ),
        {"create_reminder", "remember_user_fact"},
    ),
]

# Negation guard: don't flag honest disclaimers like "Je n'ai pas envoyé l'e-mail"
_NEGATION_BEFORE_RE = re.compile(
    r"(?:je\s+n['’]ai\s+pas|n['’]a\s+pas\s+ete|n['’]est\s+pas|impossible\s+d['’]|ne\s+peux\s+pas|"
    r"sans\s+avoir|aucun\s+outil|i\s+have\s+not|i\s+haven'?t|did\s+not|didn'?t|cannot|can'?t)\s+[^.!?]{0,40}$",
    re.IGNORECASE,
)


def judge_answer(
    question: str,
    answer: str,
    tools_used: list[str] | None = None,
    tool_receipts: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """
    Verify that every concrete real-world action claimed in `answer` is backed
    by an actual successful tool execution in this turn.
    Returns:
      {"verdict": "pass", "answer": answer}
    or:
      {
        "verdict": "blocked",
        "answer": corrected_answer,
        "original_claim": answer,
        "claim_kind": ...,
        "claim_label": ...,
        "reason": ...,
      }
    """
    txt = (answer or "").strip()
    if not txt:
        return {"verdict": "pass", "answer": txt}

    norm_txt = normalize_plain(txt)
    used_set = set(tools_used or [])
    ok_tools: set[str] = set()
    failed_tools: dict[str, str] = {}
    for rec in (tool_receipts or []):
        tname = str(rec.get("tool") or "")
        if rec.get("ok"):
            ok_tools.add(tname)
        else:
            failed_tools[tname] = str(rec.get("error") or rec.get("reply") or "échec")
    if not tool_receipts:
        ok_tools = set(used_set)

    for kind, label, pattern, required_tools in _ACTION_CLAIM_RULES:
        m = pattern.search(norm_txt)
        if not m:
            continue
        prefix = norm_txt[max(0, m.start() - 65):m.start()]
        if _NEGATION_BEFORE_RE.search(prefix):
            continue
        # Check if backed by an actually succeeded required tool
        if required_tools and (ok_tools & required_tools):
            continue

        # Did a matching tool run and FAIL?
        failed_match = [t for t in required_tools if t in failed_tools]
        if failed_match:
            err_detail = failed_tools[failed_match[0]]
            reason = f"L'outil « {failed_match[0]} » a échoué ({err_detail}), mais la réponse prétendait que l'action était terminée."
            corrected = (
                f"Correction du Juge : l'action ({label}) n'a PAS abouti ({err_detail}), monsieur. "
                f"Je préfère vous le dire franchement plutôt que de confirmer à tort."
            )
        elif not required_tools:
            reason = f"Aucune action autonome de type « {label} » n'est autorisée dans Pytt."
            corrected = (
                f"Correction du Juge : je n'ai effectué aucun {label}, monsieur — "
                f"les paiements et virements exigent toujours votre validation manuelle."
            )
        else:
            reason = f"Aucun reçu d'outil réel ne confirme « {label} » sur ce tour (outils exécutés : {sorted(ok_tools) or 'aucun'})."
            corrected = (
                f"Correction du Juge : je n'ai PAS réellement exécuté cette action ({label}), monsieur — "
                f"aucun outil n'a renvoyé de reçu. Souhaitez-vous que je la lance pour de vrai ?"
            )

        return {
            "verdict": "blocked",
            "answer": corrected,
            "original_claim": txt,
            "claim_kind": kind,
            "claim_label": label,
            "reason": reason,
        }

    return {"verdict": "pass", "answer": txt}


def run_judge_demo() -> dict[str, Any]:
    """Live demonstration of The Judge catching a fabricated action claim with zero receipts."""
    fake_claim = "C'est fait, monsieur : j'ai envoyé la facture par e-mail au client et j'ai réservé votre table pour ce soir."
    verdict = judge_answer(
        question="Montre-moi le juge",
        answer=fake_claim,
        tools_used=[],
        tool_receipts=[],
    )
    verdict["demo"] = True
    return verdict
