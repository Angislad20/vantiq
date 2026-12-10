"""Extraction documentaire hybride multi-signaux : PyMuPDF natif + OCR Tesseract `fra` (Phase 4.1.1).

Améliorations Phase 4.1.1 :
    - Détection multi-signaux des pages nécessitant un OCR (longueur texte natif,
      proportion de caractères anormaux, caractères de remplacement / CID, couverture
      graphique/image de la page, qualité apparente de l'extraction).
    - Configuration OCR française (`fra` par défaut), avec recherche explicite de
      `fra.traineddata` dans les répertoires tessdata système sans jamais prétendre
      utiliser une langue absente.
    - Séparation stricte et non destructive de `raw_text` (brut) et `normalized_text`.
    - Enregistrement complet des métadonnées OCR (moteur, version, langue, config,
      résolution DPI, confiance moyenne, nombre de mots, proportion sous seuil).
"""

from __future__ import annotations

import hashlib
import logging
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import pymupdf
import pytesseract
from PIL import Image
from pytesseract import Output

from document_intelligence.models import (
    METHOD_EMPTY,
    METHOD_FAILED,
    METHOD_HYBRID,
    METHOD_OCR,
    METHOD_PYMUPDF,
    QUALITY_EMPTY,
    QUALITY_FAILED,
    QUALITY_HIGH,
    QUALITY_LOW,
    QUALITY_MEDIUM,
    PageRecord,
)
from multilingual_v1.language_detection import detect_language
from multilingual_v1.ocr import choose_ocr_candidate, preferred_ocr_languages, profile_ocr_candidate

LOGGER = logging.getLogger(__name__)

MIN_NATIVE_CHARS = 50
MIN_NATIVE_COMPACT_TABLE_CHARS = 15
HIGH_IMAGE_COVERAGE_THRESHOLD = 0.50
MODERATE_IMAGE_COVERAGE_THRESHOLD = 0.25
ABNORMAL_CHAR_RATIO_THRESHOLD = 0.15

OCR_DPI = 300
OCR_HIGH_CONF_THRESHOLD = 85.0
OCR_LOW_CONF_THRESHOLD = 65.0
DEFAULT_OCR_LANGUAGE = "fra"

SYSTEM_TESSDATA_CANDIDATES: tuple[Path, ...] = (
    Path("/usr/share/tesseract-ocr/5/tessdata"),
    Path("/usr/share/tesseract-ocr/4.00/tessdata"),
    Path("/usr/share/tessdata"),
)

CID_PATTERN = re.compile(r"\(cid:\d+\)")
MULTI_BLANK_LINES_RE = re.compile(r"\n{3,}")


@dataclass(frozen=True)
class NativeAssessment:
    """Évaluation multi-signaux de la qualité d'extraction native d'une page."""

    char_count: int
    image_coverage_ratio: float
    abnormal_char_ratio: float
    replacement_char_count: int
    requires_ocr: bool
    trigger_signals: tuple[str, ...]
    warnings: tuple[str, ...]


def normalize_text_non_destructive(raw_text: str) -> str:
    """Normalise un texte sans jamais modifier `raw_text` (opération réversible/traçable)."""
    if not raw_text:
        return ""
    txt = unicodedata.normalize("NFC", raw_text)
    txt = txt.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    cleaned_lines = [ln.rstrip() for ln in txt.splitlines()]
    txt = "\n".join(cleaned_lines).strip()
    return MULTI_BLANK_LINES_RE.sub("\n\n", txt)


def compute_sha256_text(text: str) -> str:
    if not text.strip():
        return ""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _is_normal_char(ch: str) -> bool:
    if ch in ("\n", "\r", "\t", " "):
        return True
    cat = unicodedata.category(ch)
    # Lettres, chiffres, ponctuation courante, symboles monétaires/mathématiques
    return cat[0] in ("L", "N", "P", "S") and ch != "\ufffd"


def compute_image_coverage_ratio(page: pymupdf.Page) -> float:
    """Calcule la proportion de surface de page couverte par des images raster intégrées."""
    page_area = float(page.rect.width * page.rect.height)
    if page_area <= 0:
        return 0.0
    total_img_area = 0.0
    for info in page.get_image_info():
        bbox = info.get("bbox")
        if not bbox or len(bbox) != 4:
            continue
        w = max(0.0, float(bbox[2]) - float(bbox[0]))
        h = max(0.0, float(bbox[3]) - float(bbox[1]))
        total_img_area += w * h
    return min(1.0, round(total_img_area / page_area, 4))


def assess_native_extraction(
    page: pymupdf.Page,
    native_text: str,
    *,
    min_native_chars: int = MIN_NATIVE_CHARS,
) -> NativeAssessment:
    """Combine plusieurs signaux pour décider si une page nécessite un OCR."""
    stripped = native_text.strip()
    char_count = len(stripped)
    image_cov = compute_image_coverage_ratio(page)

    repl_count = native_text.count("\ufffd") + len(CID_PATTERN.findall(native_text))
    non_ws = [ch for ch in stripped if not ch.isspace()]
    abnormal_count = sum(1 for ch in non_ws if not _is_normal_char(ch))
    abnormal_ratio = round(abnormal_count / len(non_ws), 4) if non_ws else 0.0

    signals: list[str] = []
    warnings: list[str] = []
    requires_ocr = False

    if char_count == 0:
        signals.append("no_native_text")
        requires_ocr = True
    if repl_count > 0:
        signals.append(f"replacement_or_cid_chars={repl_count}")
        requires_ocr = True
    if abnormal_ratio > ABNORMAL_CHAR_RATIO_THRESHOLD:
        signals.append(f"abnormal_char_ratio={abnormal_ratio:.2%}")
        requires_ocr = True
    if image_cov >= HIGH_IMAGE_COVERAGE_THRESHOLD and char_count < 250:
        signals.append(f"predominantly_graphical_page(img_cov={image_cov:.2%},chars={char_count})")
        requires_ocr = True
    elif char_count < min_native_chars:
        if image_cov >= MODERATE_IMAGE_COVERAGE_THRESHOLD or char_count < MIN_NATIVE_COMPACT_TABLE_CHARS:
            signals.append(f"short_native_text(chars={char_count},img_cov={image_cov:.2%})")
            requires_ocr = True
        else:
        # Conserver une page native courte si elle est propre et peu illustrée.
            warnings.append(
                f"Texte natif court ({char_count} car. < {min_native_chars}) sans contenu graphique dominant "
                f"(img_cov={image_cov:.2%}) : conservé en extraction native, revue recommandée."
            )

    return NativeAssessment(
        char_count=char_count,
        image_coverage_ratio=image_cov,
        abnormal_char_ratio=abnormal_ratio,
        replacement_char_count=repl_count,
        requires_ocr=requires_ocr,
        trigger_signals=tuple(signals),
        warnings=tuple(warnings),
    )


def resolve_tesseract_language(
    requested_lang: str = DEFAULT_OCR_LANGUAGE,
    tessdata_dir: Path | None = None,
) -> tuple[str, str, str, list[str]]:
    """Vérifie la disponibilité réelle du modèle Tesseract demandé sans jamais mentir.

    Retourne : `(actual_lang, tessdata_flag, engine_version, warnings)`
    """
    warnings: list[str] = []
    try:
        engine_version = str(pytesseract.get_tesseract_version())
    except Exception:  # pragma: no cover - dépend de l'installation système
        engine_version = "unknown"

    requested_parts = [p.strip() for p in requested_lang.split("+") if p.strip()]
    search_dirs: list[Path] = []
    if tessdata_dir is not None:
        search_dirs.append(tessdata_dir)
    search_dirs.extend(SYSTEM_TESSDATA_CANDIDATES)

    # 1. Vérifier si un répertoire tessdata contient tous les modèles demandés
    for d in search_dirs:
        if d.is_dir() and all((d / f"{part}.traineddata").is_file() for part in requested_parts):
            return "+".join(requested_parts), f"--tessdata-dir {d}", engine_version, warnings

    # 2. Vérifier les langues par défaut de Tesseract
    try:
        default_langs = set(pytesseract.get_languages(config=""))
    except Exception as exc:  # pragma: no cover
        warnings.append(f"Impossible d'interroger Tesseract ({exc}) ; langue non confirmée.")
        return "", "", engine_version, warnings

    if all(part in default_langs for part in requested_parts):
        return "+".join(requested_parts), "", engine_version, warnings

        # 3. Utiliser un modèle de repli seulement s'il est installé.
    present = [p for p in requested_parts if p in default_langs]
    if present:
        chosen = "+".join(present)
    elif "eng" in default_langs:
        chosen = "eng"
    else:
        chosen = next(iter(sorted(default_langs)), "")

    missing = [p for p in requested_parts if p not in default_langs]
    warnings.append(
        f"Modèle(s) Tesseract introuvable(s) pour '{', '.join(missing)}' : fallback explicite sur '{chosen}' "
        "(la langue demandée n'est pas disponible)."
    )
    return chosen, "", engine_version, warnings


def _run_ocr_on_page(
    page: pymupdf.Page,
    *,
    document_id: str,
    page_number: int,
    visual_review_dir: Path | None,
    workspace_root: Path,
    ocr_dpi: int = OCR_DPI,
    requested_lang: str = DEFAULT_OCR_LANGUAGE,
    tessdata_dir: Path | None = None,
) -> tuple[str, str, str, str, str, float | None, int, float | None, str, list[str]]:
    """Rend la page en PNG `ocr_dpi` et exécute Tesseract avec traçabilité complète."""
    actual_lang, tess_flag, engine_version, warnings = resolve_tesseract_language(
        requested_lang=requested_lang, tessdata_dir=tessdata_dir
    )
    ocr_config = f"{tess_flag} --psm 6".strip()

    pix = page.get_pixmap(dpi=ocr_dpi)
    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)

    visual_path_str = ""
    if visual_review_dir is not None:
        visual_review_dir.mkdir(parents=True, exist_ok=True)
        render_file = visual_review_dir / f"{document_id}_p{page_number:03d}.png"
        pix.save(str(render_file))
        try:
            visual_path_str = render_file.resolve().relative_to(workspace_root.resolve()).as_posix()
        except ValueError:
            visual_path_str = render_file.as_posix()

    if not actual_lang:
        warnings.append("Aucun modèle linguistique Tesseract disponible : OCR impossible.")
        return "", "", engine_version, ocr_config, requested_lang, None, 0, None, visual_path_str, warnings

    raw_text = pytesseract.image_to_string(img, lang=actual_lang, config=ocr_config)
    data = pytesseract.image_to_data(img, lang=actual_lang, config=ocr_config, output_type=Output.DICT)

    confs: list[float] = []
    low_conf_tokens = 0
    for txt, conf_raw in zip(data.get("text", []), data.get("conf", []), strict=False):
        if not str(txt).strip():
            continue
        try:
            c_val = float(conf_raw)
        except (TypeError, ValueError):
            continue
        if c_val >= 0:
            confs.append(c_val)
            if c_val < OCR_LOW_CONF_THRESHOLD:
                low_conf_tokens += 1

    word_count = len(confs)
    mean_conf = round(sum(confs) / word_count, 2) if word_count else None
    low_conf_ratio = round(low_conf_tokens / word_count, 4) if word_count else None

    if mean_conf is None:
        warnings.append("OCR n'a reconnu aucun mot exploitable sur cette page.")
    else:
        if mean_conf < OCR_HIGH_CONF_THRESHOLD:
            warnings.append(
                f"Confiance OCR moyenne modérée/faible ({mean_conf:.2f} % < {OCR_HIGH_CONF_THRESHOLD:.0f} %) ; "
                f"{low_conf_tokens}/{word_count} mots ({low_conf_ratio:.1%}) sous {OCR_LOW_CONF_THRESHOLD:.0f} %."
            )
        elif low_conf_tokens > 0:
            warnings.append(
                f"Confiance OCR moyenne élevée ({mean_conf:.2f} %), mais {low_conf_tokens}/{word_count} mots "
                f"({low_conf_ratio:.1%}) sous {OCR_LOW_CONF_THRESHOLD:.0f} %."
            )
        warnings.append(
            "Rappel qualité : une confiance OCR élevée ne constitue jamais une validation humaine "
            "d'un document financier chiffré."
        )

    return (
        raw_text,
        actual_lang,
        engine_version,
        ocr_config,
        requested_lang,
        mean_conf,
        word_count,
        low_conf_ratio,
        visual_path_str,
        warnings,
    )


def extract_pdf_pages(
    pdf_path: Path,
    *,
    document_id: str,
    source_file: str,
    workspace_root: Path,
    visual_review_dir: Path | None = None,
    min_native_chars: int = MIN_NATIVE_CHARS,
    ocr_dpi: int = OCR_DPI,
    ocr_lang: str = DEFAULT_OCR_LANGUAGE,
    tessdata_dir: Path | None = None,
) -> tuple[int, dict[str, str], list[PageRecord], str, dict[str, str], list[str]]:
    """Extrait l'intégralité des pages d'un PDF (1..pdf_page_count) sans jamais en ignorer."""
    doc_warnings: list[str] = []
    empty_ocr_meta = {"engine": "", "version": "", "language": "", "config": ""}

    if not pdf_path.is_file():
        msg = f"Fichier PDF introuvable : {pdf_path}"
        LOGGER.error(msg)
        return 0, {}, [], METHOD_FAILED, empty_ocr_meta, [msg]

    try:
        doc = pymupdf.open(pdf_path)
    except Exception as exc:
        msg = f"PDF illisible ou corrompu ({pdf_path.name}) : {exc}"
        LOGGER.error(msg)
        return 0, {}, [], METHOD_FAILED, empty_ocr_meta, [msg]

    try:
        if doc.is_encrypted:
            msg = f"PDF chiffré/protégé par mot de passe ({pdf_path.name}) : extraction impossible."
            LOGGER.error(msg)
            return 0, {}, [], METHOD_FAILED, empty_ocr_meta, [msg]

        pdf_page_count = doc.page_count
        raw_meta = doc.metadata or {}
        pdf_meta = {
            "creator": str(raw_meta.get("creator") or "").strip(),
            "producer": str(raw_meta.get("producer") or "").strip(),
            "creation_date": str(raw_meta.get("creationDate") or "").strip(),
            "title": str(raw_meta.get("title") or "").strip(),
        }

        if pdf_page_count == 0:
            msg = f"PDF vide (0 page) : {pdf_path.name}"
            LOGGER.warning(msg)
            return 0, pdf_meta, [], METHOD_FAILED, empty_ocr_meta, [msg]

        pages: list[PageRecord] = []
        used_methods: set[str] = set()
        doc_ocr_meta = dict(empty_ocr_meta)

        for zero_idx in range(pdf_page_count):
            page_num = zero_idx + 1
            page = doc.load_page(zero_idx)
            native_text = page.get_text("text", sort=True) or ""
            assessment = assess_native_extraction(page, native_text, min_native_chars=min_native_chars)

            page_warnings = list(assessment.warnings)
            ocr_engine = ""
            ocr_version = ""
            ocr_req_lang = ""
            ocr_actual_lang = ""
            ocr_config = ""
            ocr_used_dpi: int | None = None
            ocr_conf: float | None = None
            ocr_words: int | None = None
            ocr_low_ratio: float | None = None
            visual_path = ""

            if not assessment.requires_ocr:
                method = METHOD_PYMUPDF
                raw_text = native_text
                quality = QUALITY_HIGH if not assessment.warnings else QUALITY_MEDIUM
                needs_review = bool(assessment.warnings)
                LOGGER.info(
                    "%s p.%d/%d : PyMuPDF natif (%d car., img_cov=%.2f%%)",
                    document_id,
                    page_num,
                    pdf_page_count,
                    assessment.char_count,
                    assessment.image_coverage_ratio * 100,
                )
            else:
                page_warnings.append(
                    f"OCR déclenché par signaux multi-critères : {', '.join(assessment.trigger_signals)}."
                )
                try:
                    if ocr_lang == "auto":
                        candidates = []
                        candidate_runs: dict[
                            str,
                            tuple[str, str, str, str, str, float | None, int, float | None, str, list[str]],
                        ] = {}
                        source_profile = detect_language(native_text)
                        attempted_actual_languages: set[str] = set()
                        for candidate_request in preferred_ocr_languages(source_profile):
                            run = _run_ocr_on_page(
                                page,
                                document_id=document_id,
                                page_number=page_num,
                                visual_review_dir=visual_review_dir,
                                workspace_root=workspace_root,
                                ocr_dpi=ocr_dpi,
                                requested_lang=candidate_request,
                                tessdata_dir=tessdata_dir,
                            )
                            actual_candidate = run[1]
                            if actual_candidate and actual_candidate in attempted_actual_languages:
                                continue
                            if actual_candidate:
                                attempted_actual_languages.add(actual_candidate)
                            candidate = profile_ocr_candidate(run[4], run[1], run[0], run[5], tuple(run[9]))
                            candidates.append(candidate)
                            candidate_runs[candidate.actual_language] = run
                        selected, policy_warnings = choose_ocr_candidate(candidates)
                        if selected is None:
                            raise RuntimeError("Aucun candidat OCR n'a pu être évalué.")
                        (
                            raw_text,
                            ocr_actual_lang,
                            ocr_version,
                            ocr_config,
                            ocr_req_lang,
                            ocr_conf,
                            ocr_words,
                            ocr_low_ratio,
                            visual_path,
                            ocr_warns,
                        ) = candidate_runs[selected.actual_language]
                        ocr_warns = list(dict.fromkeys([*ocr_warns, *policy_warnings]))
                    else:
                        (
                            raw_text,
                            ocr_actual_lang,
                            ocr_version,
                            ocr_config,
                            ocr_req_lang,
                            ocr_conf,
                            ocr_words,
                            ocr_low_ratio,
                            visual_path,
                            ocr_warns,
                        ) = _run_ocr_on_page(
                            page,
                            document_id=document_id,
                            page_number=page_num,
                            visual_review_dir=visual_review_dir,
                            workspace_root=workspace_root,
                            ocr_dpi=ocr_dpi,
                            requested_lang=ocr_lang,
                            tessdata_dir=tessdata_dir,
                        )
                    ocr_engine = "tesseract"
                    ocr_used_dpi = ocr_dpi
                    page_warnings.extend(ocr_warns)
                    doc_ocr_meta = {
                        "engine": ocr_engine,
                        "version": ocr_version,
                        "language": ocr_actual_lang,
                        "config": ocr_config,
                    }

                    if not raw_text.strip():
                        method = METHOD_EMPTY
                        quality = QUALITY_EMPTY
                        needs_review = True
                        page_warnings.append("Page sans texte exploitable même après OCR ; aucun contenu inventé.")
                    elif ocr_conf is not None and ocr_conf < OCR_LOW_CONF_THRESHOLD:
                        method = METHOD_OCR
                        quality = QUALITY_LOW
                        needs_review = True
                    else:
                        method = METHOD_OCR
                        quality = QUALITY_MEDIUM
                        needs_review = True
                    LOGGER.info(
                        "%s p.%d/%d : OCR Tesseract %s (%s, conf=%s, %d mots)",
                        document_id,
                        page_num,
                        pdf_page_count,
                        ocr_version,
                        ocr_actual_lang,
                        ocr_conf,
                        ocr_words,
                    )
                except Exception as exc:
                    raw_text = ""
                    method = METHOD_FAILED
                    quality = QUALITY_FAILED
                    needs_review = True
                    page_warnings.append(f"Échec OCR sur page {page_num} : {exc}")
                    LOGGER.error("%s p.%d : échec OCR (%s)", document_id, page_num, exc)

            used_methods.add(method)
            normalized_text = normalize_text_non_destructive(raw_text)
            language_profile = detect_language(raw_text)
            stripped = raw_text.strip()
            words = stripped.split() if stripped else []
            digits = sum(ch.isdigit() for ch in stripped)
            lines = [ln for ln in raw_text.splitlines() if ln.strip()]

            pages.append(
                PageRecord(
                    document_id=document_id,
                    source_file=source_file,
                    page_number=page_num,
                    raw_text=raw_text,
                    normalized_text=normalized_text,
                    extraction_method=method,
                    extraction_quality=quality,
                    char_count=len(stripped),
                    word_count=len(words),
                    digit_count=digits,
                    line_count=len(lines),
                    raw_text_hash=compute_sha256_text(raw_text),
                    normalized_text_hash=compute_sha256_text(normalized_text),
                    image_coverage_ratio=assessment.image_coverage_ratio,
                    abnormal_char_ratio=assessment.abnormal_char_ratio,
                    replacement_char_count=assessment.replacement_char_count,
                    ocr_trigger_signals=assessment.trigger_signals,
                    ocr_engine=ocr_engine,
                    ocr_engine_version=ocr_version,
                    ocr_requested_language=ocr_req_lang,
                    ocr_language=ocr_actual_lang,
                    ocr_config=ocr_config,
                    ocr_dpi=ocr_used_dpi,
                    ocr_mean_confidence=ocr_conf,
                    ocr_word_count=ocr_words,
                    ocr_low_conf_word_ratio=ocr_low_ratio,
                    visual_render_path=visual_path,
                    needs_human_review=needs_review,
                    warnings=tuple(dict.fromkeys(page_warnings)),
                    detected_language=language_profile.language,
                    language_confidence=language_profile.confidence,
                    language_detector_version=language_profile.detector_version,
                    language_review_required=language_profile.human_review_required,
                )
            )

        if used_methods == {METHOD_PYMUPDF}:
            doc_method = METHOD_PYMUPDF
        elif used_methods == {METHOD_OCR}:
            doc_method = METHOD_OCR
        elif used_methods == {METHOD_EMPTY}:
            doc_method = METHOD_EMPTY
        elif METHOD_PYMUPDF in used_methods and METHOD_OCR in used_methods:
            doc_method = METHOD_HYBRID
        elif used_methods <= {METHOD_EMPTY, METHOD_FAILED}:
            doc_method = METHOD_FAILED
        else:
            doc_method = METHOD_HYBRID

        return pdf_page_count, pdf_meta, pages, doc_method, doc_ocr_meta, doc_warnings
    finally:
        doc.close()
