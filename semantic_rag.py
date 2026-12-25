#!/usr/bin/env python3
"""
Pytt Hybrid Semantic RAG Engine (semantic_rag.py)
Pure Python standard library (zero external dependencies, ~10 ms build over 200+ docs).
Combines:
  1. French/English stemming + stopword filtering
  2. TF-IDF cosine similarity over unigrams + bigrams
  3. Curated French semantic synonym expansion (e.g. "ecologique"/"vert" -> "durable"/"environnement",
     "branding"/"couleurs" -> "charte"/"guideline", "tarif" -> "devis"/"facture")
  4. Weighted Title + Constellation Group boosting + strict anti-noise gate
"""

from __future__ import annotations

import math
import re
import unicodedata
from typing import Any

SEMANTIC_STOPWORDS = {
    # French everyday / conversational words (never pull random PDFs)
    "le", "la", "les", "un", "une", "des", "du", "de", "d", "l", "et", "ou",
    "en", "dans", "sur", "sous", "pour", "par", "avec", "sans", "chez", "vers",
    "est", "sont", "etait", "etre", "avoir", "a", "au", "aux", "ce", "cet",
    "cette", "ces", "qui", "que", "quoi", "dont", "quel", "quelle", "quels",
    "quelles", "combien", "comment", "pourquoi", "quand", "mon", "ma", "mes",
    "ton", "ta", "tes", "son", "sa", "ses", "notre", "nos", "votre", "vos",
    "leur", "leurs", "je", "tu", "il", "elle", "on", "nous", "vous", "ils",
    "elles", "me", "te", "se", "moi", "toi", "lui", "y", "ne", "pas", "plus",
    "moins", "tres", "tout", "tous", "toute", "toutes", "fait", "faire", "dit",
    "dis", "peux", "peut", "faut", "suis", "es", "sommes", "etes", "ai", "as",
    "avons", "avez", "ont", "pytt", "pit", "pitt", "bonjour", "salut", "merci",
    "stp", "svp", "sil", "plait", "monsieur", "sir", "aussi", "bien", "comme",
    "juste", "encore", "donc", "alors", "maintenant", "ici", "oui", "non",
    "aller", "vais", "va", "maison", "navigateur", "edge", "chrome", "firefox",
    "internet", "page", "ecran", "ordinateur", "windows", "jour", "temps",
    "chose", "choses", "besoin", "aide", "bonsoir", "nuit", "matin", "soir",
    "demain", "hier", "aujourd", "hui", "vraiment", "veux", "veut", "voudrais",
    "aimerais", "pouvoir", "ouvrir", "ouvre", "lancer", "lance", "fermer",
    "ferme", "mettre", "mets", "voir", "regarde", "parle", "parler", "donne",
    "donner", "trouve", "trouver", "cherche", "chercher", "montre", "montrer",
    "dis", "dire", "savoir", "sais", "peux", "pourrais", "estce", "cest",
    "document", "documents", "fichier", "fichiers", "dossier", "dossiers",
    "note", "notes", "info", "infos", "information", "informations",
    # English
    "the", "a", "an", "and", "or", "in", "on", "at", "to", "for", "of", "with",
    "is", "are", "was", "were", "be", "been", "being", "have", "has", "had",
    "do", "does", "did", "what", "which", "who", "whom", "how", "when", "where",
    "why", "my", "your", "our", "their", "this", "that", "these", "those", "it",
    "its", "me", "you", "we", "they", "about", "from", "tell", "give", "show",
}

# Bidirectional French semantic clusters so conceptual queries match relevant docs
SYNONYM_CLUSTERS: list[tuple[str, ...]] = [
    ("ecologique", "ecologie", "vert", "verte", "durable", "environnement", "green"),
    ("charte", "guideline", "guidelines", "branding", "identite", "graphique", "logo", "typographie", "palette", "couleur", "couleurs", "police"),
    ("facture", "devis", "tarif", "tarifs", "prix", "budget", "cout", "paiement", "montant", "finance"),
    ("contrat", "accord", "convention", "juridique", "conditions", "licence", "license"),
    ("ecole", "scolaire", "eleve", "eleves", "classe", "livret", "campus", "etude", "formation", "cours"),
    ("client", "clients", "marque", "societe", "entreprise", "boite", "projet", "projets", "brief"),
    ("photo", "photos", "image", "images", "visuel", "visuels", "mockup", "maquette", "design", "affiche", "flyer"),
    ("cv", "curriculum", "parcours", "experience", "competences", "candidature"),
    ("reunion", "meeting", "compte", "rendu", "synthese", "resume", "bilan", "planning", "calendrier"),
    ("site", "web", "application", "appli", "mobile", "interface", "ux", "ui"),
]

_SYNONYM_MAP: dict[str, set[str]] = {}
for _cluster in SYNONYM_CLUSTERS:
    _cset = set(_cluster)
    for _w in _cluster:
        _SYNONYM_MAP.setdefault(_w, set()).update(_cset - {_w})


def _norm(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", (text or "").lower())
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def _light_stem(word: str) -> str:
    """Gentle French/English suffix stemmer that preserves root specificity."""
    if len(word) <= 4:
        return word
    for suf in ("ements", "ement", "ations", "ation", "iques", "ique", "istes", "iste", "euses", "euse", "ments", "ment", "aux"):
        if word.endswith(suf) and len(word) - len(suf) >= 4:
            return word[:-len(suf)]
    if word.endswith(("es", "er", "ez", "ed", "al")) and len(word) >= 6:
        return word[:-2]
    if word.endswith("s") and not word.endswith("ss") and len(word) >= 5:
        return word[:-1]
    return word


def extract_terms(text: str, include_bigrams: bool = True) -> list[str]:
    norm = _norm(text)
    raw = re.findall(r"[a-z0-9]{2,}", norm)
    clean = [w for w in raw if w not in SEMANTIC_STOPWORDS and not (w.isdigit() and len(w) <= 1)]
    terms: list[str] = []
    for w in clean:
        terms.append(w)
        st = _light_stem(w)
        if st != w:
            terms.append(st)
    if include_bigrams and len(clean) >= 2:
        for i in range(len(clean) - 1):
            terms.append(f"{clean[i]}_{clean[i + 1]}")
    return terms


class SemanticRetriever:
    """In-memory hybrid TF-IDF cosine + semantic synonym + title/group retriever."""

    def __init__(self, metas: list[dict[str, Any]] | None = None) -> None:
        self._docs: list[dict[str, Any]] = []
        self._idf: dict[str, float] = {}
        self.rebuild(metas or [])

    def rebuild(self, metas: list[dict[str, Any]]) -> None:
        docs: list[dict[str, Any]] = []
        df: dict[str, int] = {}

        for meta in metas:
            if meta.get("node_type", "note") != "note":
                continue
            label = str(meta.get("label") or "")
            group = str(meta.get("group") or "")
            content = str(meta.get("content") or "")[:3200]

            title_terms = extract_terms(label, include_bigrams=True)
            group_terms = extract_terms(group, include_bigrams=False)
            body_terms = extract_terms(content, include_bigrams=True)

            tf: dict[str, float] = {}
            for t in body_terms:
                tf[t] = tf.get(t, 0.0) + 1.0
            # Strongly weight title & client constellation group terms
            for t in title_terms:
                tf[t] = tf.get(t, 0.0) + 3.2
            for t in group_terms:
                tf[t] = tf.get(t, 0.0) + 2.6

            for t in tf:
                df[t] = df.get(t, 0) + 1

            docs.append({
                "meta": meta,
                "tf": tf,
                "label_norm": _norm(label),
                "group_norm": _norm(group),
                "label_set": set(extract_terms(label, include_bigrams=False)),
                "group_set": set(group_terms),
            })

        n_docs = max(1, len(docs))
        idf: dict[str, float] = {
            t: math.log((n_docs + 1.0) / (cnt + 1.0)) + 1.0
            for t, cnt in df.items()
        }

        # Precompute normalized TF-IDF vectors for sub-millisecond cosine lookup
        for d in docs:
            vec: dict[str, float] = {}
            norm_sq = 0.0
            for t, freq in d["tf"].items():
                w = (1.0 + math.log(freq)) * idf.get(t, 1.0)
                vec[t] = w
                norm_sq += w * w
            d["vec"] = vec
            d["norm"] = math.sqrt(norm_sq) or 1.0
            del d["tf"]

        self._idf = idf
        self._docs = docs

    def search(
        self,
        query: str,
        top_k: int = 6,
        force_recall: bool = False,
    ) -> tuple[bool, list[tuple[float, dict[str, Any]]]]:
        """
        Return (is_relevant, [(score, meta), ...]).
        When force_recall=True (explicit tool call by LLM), uses a lower recall threshold.
        """
        if not self._docs:
            return False, []

        q_norm = _norm(query)
        base_terms = extract_terms(query, include_bigrams=True)
        if not base_terms:
            return False, []

        # Build query TF-IDF vector with soft synonym expansion (0.45 weight for synonyms)
        q_weights: dict[str, float] = {}
        raw_unigrams = [t for t in base_terms if "_" not in t]
        for t in base_terms:
            q_weights[t] = q_weights.get(t, 0.0) + 1.0
        for u in raw_unigrams:
            for syn in _SYNONYM_MAP.get(u, ()):
                if syn not in q_weights:
                    q_weights[syn] = 0.48
                st_syn = _light_stem(syn)
                if st_syn not in q_weights:
                    q_weights[st_syn] = 0.42

        q_vec: dict[str, float] = {}
        q_norm_sq = 0.0
        for t, raw_w in q_weights.items():
            if t in self._idf:
                w = raw_w * self._idf[t]
                q_vec[t] = w
                q_norm_sq += w * w
        q_len = math.sqrt(q_norm_sq) or 1.0
        raw_uni_set = set(raw_unigrams)

        scored: list[tuple[float, bool, dict[str, Any]]] = []
        for d in self._docs:
            # 1. TF-IDF cosine similarity (0..1 -> scaled 0..10)
            dot = 0.0
            d_vec = d["vec"]
            for t, qw in q_vec.items():
                dw = d_vec.get(t)
                if dw:
                    dot += qw * dw
            cos_score = (dot / (q_len * d["norm"])) * 10.0 if dot > 0 else 0.0

            # 2. Direct title / client constellation group boost
            boost = 0.0
            direct_hit = False
            if len(d["label_norm"]) >= 4 and d["label_norm"] in q_norm:
                boost += 5.5
                direct_hit = True
            for u in raw_uni_set:
                if u in d["label_set"] or (len(u) >= 4 and u in d["label_norm"]):
                    boost += 2.6
                    direct_hit = True
                if u in d["group_set"] or (len(u) >= 4 and u in d["group_norm"]):
                    boost += 2.4
                    direct_hit = True

            total = cos_score + boost
            if total > 0.2:
                scored.append((total, direct_hit, d["meta"]))

        if not scored:
            return False, []

        scored.sort(key=lambda item: item[0], reverse=True)
        top_score, top_direct, _ = scored[0]

        if force_recall:
            min_top = 0.75
        else:
            min_top = 1.95 if top_direct else 2.65
        if top_score < min_top:
            return False, []

        min_keep = max(0.85 if force_recall else 1.5, top_score * 0.38)
        selected = [(s, m) for (s, _d, m) in scored[:top_k] if s >= min_keep]
        if not selected:
            selected = [(scored[0][0], scored[0][2])]
        return True, selected
