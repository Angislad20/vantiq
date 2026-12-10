"""Politique OCR bilingue opt-in, séparant la langue ciblée de la langue détectée."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from multilingual_v1.language_detection import LanguageProfile, detect_language


@dataclass(frozen=True)
class OCRCandidate:
    requested_language: str
    actual_language: str
    text: str
    mean_confidence: float | None
    detected_language: str
    detection_confidence: float
    warnings: tuple[str, ...] = ()


def preferred_ocr_languages(profile: LanguageProfile) -> tuple[str, ...]:
    """Renvoie les essais séparés réellement demandables par Tesseract ; aucun combo supposé."""
    if profile.language == "fr":
        return ("fra",)
    if profile.language == "en":
        return ("eng",)
    # Les pages mixtes, tabulaires ou trop courtes sont essayées séparément.
    return ("fra", "eng")


def choose_ocr_candidate(candidates: Iterable[OCRCandidate]) -> tuple[OCRCandidate | None, tuple[str, ...]]:
    items = list(candidates)
    if not items:
        return None, ("Aucun résultat OCR candidat exploitable.",)

    def score(candidate: OCRCandidate) -> tuple[float, float, str]:
        confidence = candidate.mean_confidence if candidate.mean_confidence is not None else 0.0
        lang_match = (candidate.actual_language == "fra" and candidate.detected_language == "fr") or (
            candidate.actual_language == "eng" and candidate.detected_language == "en"
        )
        if candidate.actual_language == "fra+eng" and candidate.detected_language == "mixed":
            lang_match = True
        return (confidence + (12.0 if lang_match else 0.0), confidence, candidate.actual_language)

    chosen = sorted(items, key=score, reverse=True)[0]
    warnings = [f"OCR automatique : {len(items)} candidat(s), meilleur résultat avec '{chosen.actual_language}'."]
    if chosen.requested_language and chosen.requested_language != chosen.actual_language:
        warnings.append(
            f"Modèle demandé '{chosen.requested_language}', modèle réellement utilisé '{chosen.actual_language}'."
        )
    if chosen.detected_language == "unknown" or chosen.detection_confidence < 0.62:
        warnings.append("Langue du texte OCR incertaine ; revue humaine requise.")
    elif chosen.actual_language == "fra" and chosen.detected_language not in {"fr", "mixed"}:
        warnings.append("Le texte OCR détecté ne correspond pas au modèle français utilisé.")
    elif chosen.actual_language == "eng" and chosen.detected_language not in {"en", "mixed"}:
        warnings.append("Le texte OCR détecté ne correspond pas au modèle anglais utilisé.")
    return chosen, tuple(warnings)


def profile_ocr_candidate(
    requested_language: str,
    actual_language: str,
    text: str,
    mean_confidence: float | None,
    warnings: tuple[str, ...] = (),
) -> OCRCandidate:
    profile = detect_language(text)
    return OCRCandidate(
        requested_language=requested_language,
        actual_language=actual_language,
        text=text,
        mean_confidence=mean_confidence,
        detected_language=profile.language,
        detection_confidence=profile.confidence,
        warnings=warnings,
    )

