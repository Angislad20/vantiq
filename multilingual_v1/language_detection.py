"""Détection prudente français/anglais sans dépendance statistique externe."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass

from multilingual_v1 import LANGUAGE_DETECTOR_VERSION

SUPPORTED_LANGUAGES = frozenset({"fr", "en", "mixed", "unknown"})

_FR_MARKERS = frozenset(
    {
        "avec", "dans", "des", "du", "est", "et", "exercice", "flux", "impot", "la", "le", "les",
        "net", "resultat", "societe", "tresorerie", "une", "chiffre", "affaires", "bilan", "actif",
        "passif", "capitaux", "produits", "charges", "exploitation", "financier", "annee", "revenu",
        "quel", "quelle", "quels", "quelles", "comment", "etait", "etaient", "de", "pour", "sur",
    }
)
_EN_MARKERS = frozenset(
    {
        "and", "assets", "balance", "cash", "cost", "equity", "expenses", "financial", "for",
        "from", "income", "liabilities", "of", "operating", "profit", "revenue", "sales",
        "statement", "the", "to", "year", "tax", "current", "shareholders", "flow", "flows",
        "what", "was", "were", "which", "how", "did", "in", "is", "are", "during",
    }
)
_WORD_RE = re.compile(r"[a-zà-öø-ÿ]+", re.IGNORECASE)


@dataclass(frozen=True)
class LanguageProfile:
    language: str
    confidence: float
    detector_version: str = LANGUAGE_DETECTOR_VERSION
    method: str = "financial_marker_heuristic"
    human_review_required: bool = True
    french_marker_count: int = 0
    english_marker_count: int = 0
    lexical_token_count: int = 0

    def to_dict(self) -> dict[str, object]:
        return {
            "language": self.language,
            "confidence": self.confidence,
            "detector_version": self.detector_version,
            "method": self.method,
            "human_review_required": self.human_review_required,
            "french_marker_count": self.french_marker_count,
            "english_marker_count": self.english_marker_count,
            "lexical_token_count": self.lexical_token_count,
        }


def _fold(text: str) -> str:
    value = unicodedata.normalize("NFD", text.lower())
    return "".join(ch for ch in value if unicodedata.category(ch) != "Mn")


def detect_language(text: str) -> LanguageProfile:
    """Retourne fr/en/mixed/unknown ; les textes courts et tabulaires restent à vérifier."""
    tokens = _WORD_RE.findall(_fold(text or ""))
    if len(tokens) < 2:
        return LanguageProfile("unknown", 0.0, human_review_required=True, lexical_token_count=len(tokens))

    fr = sum(token in _FR_MARKERS for token in tokens)
    en = sum(token in _EN_MARKERS for token in tokens)
    total_markers = fr + en
    if total_markers == 0:
        return LanguageProfile("unknown", 0.0, human_review_required=True, lexical_token_count=len(tokens))

    balance = min(fr, en) / max(fr, en) if max(fr, en) else 0.0
    marker_density = total_markers / len(tokens)
    if fr >= 2 and en >= 2 and balance >= 0.35:
        confidence = min(0.95, round(0.58 + 0.32 * min(balance, 1.0), 3))
        return LanguageProfile(
            "mixed",
            confidence,
            human_review_required=True,
            french_marker_count=fr,
            english_marker_count=en,
            lexical_token_count=len(tokens),
        )

    dominant = "fr" if fr > en else "en" if en > fr else "unknown"
    dominant_count = max(fr, en)
    confidence = round(min(0.98, (dominant_count / total_markers) * (0.55 + 0.45 * min(marker_density * 3, 1))), 3)
    enough_evidence = dominant_count >= 2 and len(tokens) >= 2 and confidence >= 0.62
    language = dominant if enough_evidence else "unknown"
    return LanguageProfile(
        language,
        confidence if language != "unknown" else min(confidence, 0.5),
        human_review_required=language == "unknown" or confidence < 0.78,
        french_marker_count=fr,
        english_marker_count=en,
        lexical_token_count=len(tokens),
    )


def aggregate_language_profiles(profiles: Iterable[LanguageProfile]) -> LanguageProfile:
    """Agrège des pages en pondérant les indices lexicaux, sans compter les pages vides comme une langue."""
    useful = [p for p in profiles if p.lexical_token_count > 0]
    if not useful:
        return LanguageProfile("unknown", 0.0, human_review_required=True)
    fr = sum(p.french_marker_count for p in useful)
    en = sum(p.english_marker_count for p in useful)
    tokens = sum(p.lexical_token_count for p in useful)
    if fr == 0 and en == 0:
        return LanguageProfile("unknown", 0.0, human_review_required=True, lexical_token_count=tokens)
    balance = min(fr, en) / max(fr, en) if max(fr, en) else 0.0
    if fr >= 2 and en >= 2 and balance >= 0.35:
        lang = "mixed"
        confidence = round(min(0.97, 0.6 + 0.35 * balance), 3)
    else:
        lang = "fr" if fr > en else "en" if en > fr else "unknown"
        confidence = round(max(fr, en) / (fr + en), 3) if fr + en else 0.0
        if max(fr, en) < 2:
            lang, confidence = "unknown", min(confidence, 0.5)
    return LanguageProfile(
        lang,
        confidence,
        human_review_required=lang in {"unknown", "mixed"} or confidence < 0.78,
        french_marker_count=fr,
        english_marker_count=en,
        lexical_token_count=tokens,
    )

