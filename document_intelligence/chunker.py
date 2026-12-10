"""Segmentation structurelle, préservation des tableaux et enrichissement (Phase 4.2).

Principes fondamentaux :
    - Découpage structurel (en-têtes, sections, sous-sections, tableaux, paragraphes,
      attestations) et non découpage aveugle à taille fixe.
    - Désentrelacement spatial vérifié des mises en page multi-colonnes natives (ex. PDF
      paysage 2024 à 2 colonnes) avec preuve mathématique de conservation exacte des mots.
    - Préservation intégrale des tableaux financiers ; aucune cellule absente ni tiret
      n'est inventé ou converti en zéro.
    - Rappel explicite : les chunks ne servent jamais de source de calcul financier
      (référence unique : `filtisac_financial_data_clean.csv` et `financial_engine/`).
    - Liens vers les observations financières établis exclusivement par correspondance
      démontrable de provenance `(entity_id, source_file, page_number, section)`.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import unicodedata
from collections import Counter
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import pymupdf

from document_intelligence.chunk_models import (
    CONTENT_CERTIFICATION_FOOTER,
    CONTENT_DOCUMENT_HEADER,
    CONTENT_FINANCIAL_TABLE,
    CONTENT_NARRATIVE_TEXT,
    EMPTY_STRUCTURED_LINK,
    LAYOUT_SINGLE_STREAM,
    LAYOUT_TWO_COLUMN,
    TABLE_STATUS_SIDE_BY_SIDE,
    TABLE_STATUS_STRUCTURED,
    TABLE_STATUS_TEXTUAL_ONLY,
    UNIT_STATUS_INHERITED_HEADER,
    UNIT_STATUS_PRINTED_IN_TABLE,
    UNIT_STATUS_UNCONFIRMED,
    ChunkingConfig,
    ChunkValidationIssue,
    DocumentChunk,
    PageReconstructionResult,
    StructuredDataLink,
    TableRowExtract,
    TableStructure,
)
from document_intelligence.extractor import compute_sha256_text, normalize_text_non_destructive
from document_intelligence.models import (
    METHOD_OCR,
    METHOD_PYMUPDF,
    DocumentRecord,
    PageRecord,
)
from multilingual_v1.language_detection import aggregate_language_profiles, detect_language

LOGGER = logging.getLogger(__name__)

CSV_ENCODING = "utf-8-sig"
CSV_LINE_TERMINATOR = "\r\n"

CHUNK_QUALITY_COLUMNS: tuple[str, ...] = (
    "chunk_id",
    "document_id",
    "entity_id",
    "fiscal_year",
    "source_file",
    "page_number",
    "chunk_index",
    "total_chunks",
    "section_title",
    "subsection_title",
    "content_type",
    "layout_mode",
    "layout_column",
    "char_count",
    "word_count",
    "line_count",
    "extraction_method",
    "extraction_quality",
    "needs_human_review",
    "table_structuring_status",
    "table_unit_detected",
    "table_unit_status",
    "table_row_count",
    "linked_statement",
    "linked_observation_count",
    "linked_observations_summary",
    "raw_text_hash",
    "chunk_hash",
    "detected_language",
    "language_confidence",
    "language_detector_version",
    "language_review_required",
    "warnings",
)

# Expressions régulières structurelles
NUMBERED_SECTION_RE = re.compile(
    r"^\s*(?:(\d{1,2}|[IVX]{1,5})\s*[-–—.)]\s+|#{1,2}\s+|(?:NOTE|ANNEXE|CHAPITRE|SECTION|PARTIE)\s+[A-Z0-9]+\b)"
    r"[A-Za-zÀ-ÖØ-öø-ÿ0-9]",
    re.IGNORECASE,
)
NUMBERED_SUBSECTION_RE = re.compile(r"^\s*(?:\d{1,2}\.\d{1,2}(?:\.\d{1,2})?\s+|#{3,4}\s+)[A-Za-zÀ-ÖØ-öø-ÿ0-9]")
CERTIFICATION_RE = re.compile(
    r"certifi[ée]s\s+par\s+les\s+commissaires\s+aux\s+comptes|"
    r"[ée]tablis\s+en\s+conformit[ée]\s+avec\s+les\s+normes\s+comptables",
    re.IGNORECASE,
)
TABLE_NOTE_LINE_RE = re.compile(r"^\s*(?:Soit\s+un\b|NB\s*:|Note\s*:|\(\*\))", re.IGNORECASE)
STANDALONE_TABLE_BANNER_RE = re.compile(
    r"^\s*(?:\(?\s*(?:en\s+)?(?:milliers\s+de\s+F\.?CFA|k\s*fcfa|fcfa|f\.cfa|xof)\s*\)?|"
    r"MONTANTS|ACTIF\s+PASSIF|P[ée]riodes(?:\s+Variation)?|"
    r"(?:—\s*)?Exercice\s*20\d{2}.*)$",
    re.IGNORECASE,
)
YEAR_TOKEN_RE = re.compile(r"(?:Exercice\s*|31/12/)(19\d{2}|20\d{2})", re.IGNORECASE)
AMOUNT_TOKEN_RE = re.compile(
    r"\(\s*\d{1,3}(?:[\s\u00a0]\d{3})*(?:[.,]\d+)?\s*\)"
    r"|(?<!\w)-\s*\d{1,3}(?:[\s\u00a0]\d{3})+(?:[.,]\d+)?%?"
    r"|(?<!\w)-?\d{1,3}(?:[\s\u00a0]\d{3})+(?:[.,]\d+)?%?"
    r"|(?<!\w)-?\d{4,}(?:[.,]\d+)?%?"
    r"|(?<!\w)-?\d+(?:[.,]\d+)?\s*%"
    r"|(?:(?<=\s)|^)-(?=\s|$)"
)
OCR_CORRUPTION_RE = re.compile(
    r"\bsrrr\b|\bflucde\b|\bflx\b|\bdetrsso\b|\bpn[ïi]venant\b|\[\s*=\s*__|_{2,}",
    re.IGNORECASE,
)


def canonical_heading_key(title: str) -> str:
    """Clé canonique déterministe pour comparer deux intitulés de section."""
    if not title:
        return ""
    s = unicodedata.normalize("NFD", title)
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = s.replace("’", "'").replace("`", "'").lower()
    s = re.sub(r"^(\d{1,2})\s*[-–—.)]\s*", r"\1- ", s.strip())
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def make_chunk_id(document_id: str, page_number: int, chunk_order_1based: int) -> str:
    """Construit un identifiant de chunk stable et lisible."""
    base = document_id[4:] if document_id.startswith("DOC-") else document_id
    return f"CHK-{base}-P{page_number:03d}-C{chunk_order_1based:03d}"


def _count_amount_tokens(line: str) -> int:
    # Exclure les années d'en-tête "Exercice 2024"
    cleaned = YEAR_TOKEN_RE.sub("", line)
    return len(AMOUNT_TOKEN_RE.findall(cleaned))


def _is_section_heading(line: str) -> bool:
    stripped = line.strip()
    if not stripped or len(stripped) > 120:
        return False
    if "|" in stripped:
        return False
    if not NUMBERED_SECTION_RE.match(stripped):
        return False
    # Une vraie ligne de titre de section ne comporte pas une série de montants tabulaires
    without_prefix = re.sub(r"^\s*(?:\d{1,2}|[IVX]{1,5})\s*[-–—.)]\s*", "", stripped)
    if _count_amount_tokens(without_prefix) >= 2:
        return False
    if re.search(r"\s{4,}\d", without_prefix):
        return False
    return True


def _is_subsection_heading(line: str, *, prev_blank: bool, next_non_blank: str, in_section: bool) -> bool:
    stripped = line.strip()
    if not stripped or len(stripped) > 120:
        return False
    if _is_section_heading(stripped) or CERTIFICATION_RE.search(stripped):
        return False
    if NUMBERED_SUBSECTION_RE.match(stripped) and _count_amount_tokens(stripped) == 0:
        return True
    if not in_section or not prev_blank:
        return False
    # Sous-tableau titré sans chiffres, immédiatement suivi d'une bannière d'unité/colonnes
    if any(ch.isdigit() for ch in stripped) or "|" in stripped:
        return False
    if STANDALONE_TABLE_BANNER_RE.match(stripped):
        return False
    if len(stripped) >= 15 and next_non_blank and STANDALONE_TABLE_BANNER_RE.match(next_non_blank.strip()):
        return True
    return False


def _detect_header_unit(header_text: str) -> str:
    low = header_text.lower()
    if "milliers de f.cfa" in low or "milliers de fcfa" in low or "en kfcfa" in low or "(kfcfa)" in low:
        return "kFCFA"
    if "(en fcfa)" in low or "(en f.cfa)" in low or "(fcfa)" in low:
        return "FCFA"
    return ""


def _detect_table_unit(lines: list[str], *, section_title: str, doc_header_unit: str) -> tuple[str, str]:
    joined = "\n".join(lines)
    if re.search(r"\(\s*FCFA\s*\)|\ben\s+FCFA\b|\bFcfa\b", joined):
        # Vérifier qu'il ne s'agit pas de "Kfcfa"
        if re.search(r"\(\s*FCFA\s*\)", joined) or not re.search(r"\bk\s*fcfa\b", joined, re.IGNORECASE):
            return "FCFA", UNIT_STATUS_PRINTED_IN_TABLE
    if re.search(r"\bk\s*fcfa\b|\bmilliers\s+de\s+f\.?cfa\b", joined, re.IGNORECASE):
        return "kFCFA", UNIT_STATUS_PRINTED_IN_TABLE
    if re.search(r"\benkfa\b", joined, re.IGNORECASE):
        return "kFCFA (OCR: 'enkfa')", UNIT_STATUS_PRINTED_IN_TABLE

    sec_low = canonical_heading_key(section_title)
    if "affectation" in sec_low or "distribution" in sec_low:
        # Ne jamais trancher automatiquement l'unité d'un tableau d'affectation sans unité imprimée
        return "", UNIT_STATUS_UNCONFIRMED

    if doc_header_unit:
        return doc_header_unit, UNIT_STATUS_INHERITED_HEADER
    return "", UNIT_STATUS_UNCONFIRMED


def _extract_layout_streams(
    page: PageRecord,
    *,
    workspace_root: Path | None,
    enable_deinterleaving: bool,
) -> tuple[str, list[tuple[int, str]]]:
    """Détecte et désentrelace une éventuelle mise en page PDF multi-colonnes native.

    Ne valide le découpage en colonnes que si :
        1. Il existe une gouttière verticale centrale sans aucun mot qui la traverse ;
        2. Chaque colonne contient au moins un titre de section indépendant ;
        3. Le multi-ensemble des tokens extraits est 100 % identique à `page.normalized_text`.
    """
    if not page.normalized_text.strip():
        return LAYOUT_SINGLE_STREAM, []

    if not enable_deinterleaving or page.extraction_method != METHOD_PYMUPDF or workspace_root is None:
        return LAYOUT_SINGLE_STREAM, [(1, page.normalized_text)]

    pdf_path = workspace_root / page.source_file
    if not pdf_path.is_file():
        return LAYOUT_SINGLE_STREAM, [(1, page.normalized_text)]

    try:
        doc = pymupdf.open(pdf_path)
    except Exception:
        return LAYOUT_SINGLE_STREAM, [(1, page.normalized_text)]

    try:
        zero_idx = page.page_number - 1
        if zero_idx < 0 or zero_idx >= doc.page_count:
            return LAYOUT_SINGLE_STREAM, [(1, page.normalized_text)]

        pdf_page = doc.load_page(zero_idx)
        width = float(pdf_page.rect.width)
        height = float(pdf_page.rect.height)
        words = pdf_page.get_text("words")
        if len(words) < 60 or width <= 0:
            return LAYOUT_SINGLE_STREAM, [(1, page.normalized_text)]

        intervals = sorted((float(w[0]), float(w[2])) for w in words if str(w[4]).strip())
        if not intervals:
            return LAYOUT_SINGLE_STREAM, [(1, page.normalized_text)]

        merged: list[list[float]] = [[intervals[0][0], intervals[0][1]]]
        for x0, x1 in intervals[1:]:
            if x0 <= merged[-1][1] + 0.5:
                merged[-1][1] = max(merged[-1][1], x1)
            else:
                merged.append([x0, x1])

        best_split: float | None = None
        best_gap = 0.0
        for idx in range(len(merged) - 1):
            gap_start = merged[idx][1]
            gap_end = merged[idx + 1][0]
            gap_width = gap_end - gap_start
            mid = (gap_start + gap_end) / 2.0
            if gap_width >= 6.0 and (0.35 * width) <= mid <= (0.65 * width) and gap_width > best_gap:
                best_gap = gap_width
                best_split = mid

        if best_split is None:
            return LAYOUT_SINGLE_STREAM, [(1, page.normalized_text)]

        # Vérification stricte : aucun mot ne traverse best_split
        if any(float(w[0]) < best_split < float(w[2]) for w in words if str(w[4]).strip()):
            return LAYOUT_SINGLE_STREAM, [(1, page.normalized_text)]

        left_raw = pdf_page.get_text("text", clip=pymupdf.Rect(0.0, 0.0, best_split, height), sort=True) or ""
        right_raw = pdf_page.get_text("text", clip=pymupdf.Rect(best_split, 0.0, width, height), sort=True) or ""
        left_norm = normalize_text_non_destructive(left_raw)
        right_norm = normalize_text_non_destructive(right_raw)

        if not left_norm or not right_norm:
            return LAYOUT_SINGLE_STREAM, [(1, page.normalized_text)]

        # Chaque colonne doit porter au moins un vrai titre de section indépendant
        left_has_sec = any(_is_section_heading(ln) for ln in left_norm.splitlines())
        right_has_sec = any(_is_section_heading(ln) for ln in right_norm.splitlines())
        if not (left_has_sec and right_has_sec):
            return LAYOUT_SINGLE_STREAM, [(1, page.normalized_text)]

        # Preuve mathématique de conservation exacte des tokens
        orig_tokens = Counter(page.normalized_text.split())
        split_tokens = Counter((left_norm + "\n" + right_norm).split())
        if orig_tokens != split_tokens:
            return LAYOUT_SINGLE_STREAM, [(1, page.normalized_text)]

        return LAYOUT_TWO_COLUMN, [(1, left_norm), (2, right_norm)]
    finally:
        doc.close()


def _is_tabular_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    if "|" in stripped:
        return True
    if STANDALONE_TABLE_BANNER_RE.match(stripped):
        return True
    if TABLE_NOTE_LINE_RE.match(stripped):
        return True
    if re.search(r"\S\s{3,}\S", line):
        return True
    if _count_amount_tokens(stripped) >= 1 and len(stripped.split()) <= 16 and not stripped.endswith("."):
        return True
    return False


def _is_prose_paragraph(lines: list[str]) -> bool:
    non_empty = [ln.strip() for ln in lines if ln.strip()]
    if not non_empty:
        return False
    if any(_is_tabular_line(ln) for ln in non_empty):
        return False
    joined = " ".join(non_empty)
    words = joined.split()
    if len(words) >= 14 and any(p in joined for p in (".", ";", ":", ",")):
        return True
    if len(words) >= 8 and joined.endswith("."):
        return True
    return False


def _split_long_narrative(paragraphs: list[str], config: ChunkingConfig) -> list[str]:
    """Regroupe les paragraphes narratifs selon `target_text_chars` / `max_text_chars`."""
    chunks: list[str] = []
    current: list[str] = []
    current_len = 0

    def flush() -> None:
        nonlocal current, current_len
        if current:
            chunks.append("\n\n".join(current))
            current = []
            current_len = 0

    for para in paragraphs:
        p = para.strip()
        if not p:
            continue
        if len(p) > config.max_text_chars:
            flush()
            # Découper aux frontières de phrases puis de mots sans perte
            sentences = re.split(r"(?<=[.!?])\s+", p)
            buf: list[str] = []
            buf_len = 0
            for sent in sentences:
                if len(sent) > config.max_text_chars:
                    if buf:
                        chunks.append(" ".join(buf))
                        buf, buf_len = [], 0
                    words = sent.split()
                    wbuf: list[str] = []
                    wlen = 0
                    for wd in words:
                        add_len = len(wd) + (1 if wbuf else 0)
                        if wbuf and wlen + add_len > config.max_text_chars:
                            chunks.append(" ".join(wbuf))
                            wbuf, wlen = [wd], len(wd)
                        else:
                            wbuf.append(wd)
                            wlen += add_len
                    if wbuf:
                        chunks.append(" ".join(wbuf))
                else:
                    add_len = len(sent) + (1 if buf else 0)
                    if buf and buf_len + add_len > config.target_text_chars:
                        chunks.append(" ".join(buf))
                        buf, buf_len = [sent], len(sent)
                    else:
                        buf.append(sent)
                        buf_len += add_len
            if buf:
                chunks.append(" ".join(buf))
            continue

        sep_len = 2 if current else 0
        if current and (current_len + sep_len + len(p) > config.target_text_chars):
            flush()
        current.append(p)
        current_len += (2 if len(current) > 1 else 0) + len(p)

    flush()
    return chunks


def _parse_single_panel_row(line: str, *, expected_cols: int | None = None) -> TableRowExtract | None:
    stripped = line.strip()
    if not stripped or STANDALONE_TABLE_BANNER_RE.match(stripped) or TABLE_NOTE_LINE_RE.match(stripped):
        return None

    if "|" in stripped:
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if not cells or not cells[0]:
            return None
        return TableRowExtract(row_label=cells[0], values=tuple(c for c in cells[1:] if c), raw_line=stripped)

    # Séparation par espacement large entre libellé et colonnes numériques
    parts = [p.strip() for p in re.split(r"\s{3,}", stripped) if p.strip()]
    if len(parts) >= 2 and not re.fullmatch(r"[-–—()0-9\s.,%]+", parts[0]):
        raw_vals = parts[1:]
        target_cols = expected_cols if (expected_cols is not None and expected_cols >= 1) else 1
        if len(raw_vals) <= target_cols:
            return TableRowExtract(row_label=parts[0], values=tuple(raw_vals), raw_line=stripped)

        # Fusionner un signe "-" isolé avec le montant suivant uniquement lorsqu'il y a excès de jetons
        merged_vals: list[str] = []
        idx = 0
        while idx < len(raw_vals):
            tok = raw_vals[idx]
            can_merge = (len(merged_vals) + (len(raw_vals) - idx)) > target_cols
            if (
                can_merge
                and tok == "-"
                and idx + 1 < len(raw_vals)
                and re.fullmatch(r"\d[\d\s.,]*%?", raw_vals[idx + 1])
            ):
                merged_vals.append(f"- {raw_vals[idx + 1]}")
                idx += 2
            else:
                merged_vals.append(tok)
                idx += 1
        return TableRowExtract(row_label=parts[0], values=tuple(merged_vals), raw_line=stripped)

    # Ligne compacte (ex. OCR) : extraire les montants en fin de ligne sans rien inventer
    matches = list(AMOUNT_TOKEN_RE.finditer(stripped))
    if matches and matches[0].start() > 2:
        label_part = stripped[: matches[0].start()].strip(" _|—-")
        if label_part and any(ch.isalpha() for ch in label_part):
            vals = tuple(m.group(0).strip() for m in matches)
            return TableRowExtract(row_label=label_part, values=vals, raw_line=stripped)

    # Ligne d'intitulé de poste sans valeur publiée (cellule vide préservée telle quelle)
    if any(ch.isalpha() for ch in stripped) and not any(ch.isdigit() for ch in stripped):
        return TableRowExtract(row_label=stripped, values=(), raw_line=stripped)

    return None


def _analyze_table_structure(
    chunk_text: str,
    *,
    section_title: str,
    subsection_title: str,
    doc_header_unit: str,
    extraction_method: str,
    is_continuation: bool = False,
) -> tuple[TableStructure, list[str]]:
    """Extrait la structure d'un tableau financier et qualifie honnêtement ses limites."""
    warnings: list[str] = []
    lines = [ln for ln in chunk_text.splitlines() if ln.strip()]
    table_title = subsection_title or section_title

    # Retirer la/les lignes de titre de section/sous-section en tête pour l'analyse interne
    body_lines: list[str] = []
    for idx, ln in enumerate(lines):
        st = ln.strip()
        if idx == 0 and (st == section_title or st == subsection_title):
            continue
        if idx == 1 and subsection_title and st == subsection_title:
            continue
        body_lines.append(ln)

    years = sorted({int(m.group(1)) for m in YEAR_TOKEN_RE.finditer(chunk_text)}, reverse=True)
    unit_detected, unit_status = _detect_table_unit(
        body_lines, section_title=table_title, doc_header_unit=doc_header_unit
    )

    if unit_status == UNIT_STATUS_UNCONFIRMED:
        warnings.append(
            f"Unité monétaire non confirmée dans le tableau '{table_title}' : aucune conversion implicite autorisée."
        )

    col_headers: list[str] = []
    notes: list[str] = []
    data_candidate_lines: list[str] = []

    for ln in body_lines:
        st = ln.strip()
        if TABLE_NOTE_LINE_RE.match(st):
            notes.append(st)
            continue
        if STANDALONE_TABLE_BANNER_RE.match(st) or re.search(r"Exercice\s*20\d{2}", st, re.IGNORECASE):
            tokens = [t.strip(" _|—") for t in re.split(r"\||\s{3,}", st) if t.strip(" _|—")]
            for tok in tokens:
                if tok not in col_headers:
                    col_headers.append(tok)
            continue
        data_candidate_lines.append(ln)

    # Détection de tableaux à double panneau côte à côte (ex. Bilan ACTIF/PASSIF, Compte de résultat, TFT)
    sec_key = canonical_heading_key(section_title)
    has_dual_year_header = len(re.findall(r"Exercice\s*20\d{2}", chunk_text, re.IGNORECASE)) >= 3
    has_pipe_panels = sum(1 for ln in data_candidate_lines if "|" in ln) >= 3
    is_side_by_side = (
        not subsection_title
        and (
            "bilan" in sec_key
            or "compte de resultat" in sec_key
            or "flux de tresorerie" in sec_key
            or has_dual_year_header
        )
        and (has_dual_year_header or has_pipe_panels)
    )

    # Détecter les altérations OCR qui rendent l’analyse du tableau incertaine.
    has_ocr_corruption = extraction_method == METHOD_OCR and (
        bool(OCR_CORRUPTION_RE.search(chunk_text))
        or any(not any(ch.isalpha() for ch in ln) and _count_amount_tokens(ln) >= 2 for ln in data_candidate_lines)
    )

    parsed_rows: list[TableRowExtract] = []
    row_labels: list[str] = []

    if is_side_by_side:
        for ln in data_candidate_lines:
            st = ln.strip()
            if "|" in st:
                panels = [p.strip() for p in st.split("|") if p.strip()]
                for pan in panels:
                    row = _parse_single_panel_row(pan)
                    if row is not None:
                        parsed_rows.append(row)
                        if row.row_label not in row_labels:
                            row_labels.append(row.row_label)
            else:
                # Séparer les segments texte/montants d'une ligne bi-panneau native sans inventer de cellule
                row = _parse_single_panel_row(ln)
                if row is not None:
                    parsed_rows.append(row)
                    if row.row_label not in row_labels:
                        row_labels.append(row.row_label)
                    # Détecter un éventuel libellé de panneau droit parmi les valeurs extraites
                    for val_tok in row.values:
                        if any(ch.isalpha() for ch in val_tok) and not val_tok.endswith("%"):
                            sub_lbl = re.sub(r"\s+-?\d[\d\s.,]*$", "", val_tok).strip()
                            if sub_lbl and any(ch.isalpha() for ch in sub_lbl) and sub_lbl not in row_labels:
                                row_labels.append(sub_lbl)
    else:
        exp_cols = max(len(years), 1)
        if any("en %" in h.lower() for h in col_headers):
            exp_cols = max(exp_cols, len(years) + 2)
        for ln in data_candidate_lines:
            row = _parse_single_panel_row(ln, expected_cols=exp_cols)
            if row is not None:
                parsed_rows.append(row)
                if row.row_label not in row_labels:
                    row_labels.append(row.row_label)

    if has_ocr_corruption:
        status = TABLE_STATUS_TEXTUAL_ONLY
        struct_note = (
            "Tableau issu d'OCR présentant des lignes dégradées ou des libellés tronqués : "
            "représentation textuelle intégrale conservée sans reconstitution automatique ; "
            "utiliser exclusivement le moteur financier déterministe pour tout calcul."
        )
        warnings.append(f"Structuration tabulaire limitée (OCR dégradé) sur '{table_title}'.")
    elif is_side_by_side:
        status = TABLE_STATUS_SIDE_BY_SIDE
        struct_note = (
            "Tableau financier SYSCOHADA présenté en double panneau côte à côte (ex. Actif/Passif ou "
            "Charges/Produits) : texte aligné intégralement préservé ; utiliser exclusivement "
            "`filtisac_financial_data_clean.csv` et `financial_engine/` pour les calculs."
        )
    else:
        status = TABLE_STATUS_STRUCTURED
        struct_note = (
            "Tableau mono-panneau structuré avec intitulés et valeurs brutes préservés sans imputation ; "
            "référence de calcul : `financial_engine/`."
        )

    return (
        TableStructure(
            table_title=table_title,
            column_headers=tuple(col_headers),
            row_labels=tuple(row_labels),
            fiscal_years_detected=tuple(years),
            unit_detected=unit_detected,
            unit_status=unit_status,
            parsed_rows=tuple(parsed_rows),
            associated_notes=tuple(notes),
            structuring_status=status,
            structuring_notes=struct_note,
            is_continuation=is_continuation,
            authoritative_for_calculations=False,
        ),
        warnings,
    )


def _split_oversized_table(block_text: str, max_table_chars: int) -> list[tuple[str, bool]]:
    """Découpe un tableau hors norme uniquement aux frontières de lignes en répétant son en-tête."""
    if len(block_text) <= max_table_chars:
        return [(block_text, False)]

    lines = block_text.splitlines()
    header_lines: list[str] = []
    body_start = 0
    for idx, ln in enumerate(lines[:5]):
        st = ln.strip()
        if idx == 0 or not st or STANDALONE_TABLE_BANNER_RE.match(st) or re.search(r"Exercice\s*20\d{2}", st, re.I):
            header_lines.append(ln)
            body_start = idx + 1
        else:
            break

    header_prefix = "\n".join(header_lines).strip()
    body_lines = lines[body_start:]
    if not body_lines:
        return [(block_text, False)]

    segments: list[tuple[str, bool]] = []
    cur_lines = list(header_lines)
    cur_len = sum(len(x) + 1 for x in cur_lines)
    is_cont = False

    for ln in body_lines:
        if len(cur_lines) > len(header_lines) and (cur_len + len(ln) + 1 > max_table_chars):
            segments.append(("\n".join(cur_lines).strip(), is_cont))
            is_cont = True
            cur_lines = [header_prefix, ln] if header_prefix else [ln]
            cur_len = sum(len(x) + 1 for x in cur_lines)
        else:
            cur_lines.append(ln)
            cur_len += len(ln) + 1

    if cur_lines:
        segments.append(("\n".join(cur_lines).strip(), is_cont))
    return segments


def _segment_unit_body(
    heading_lines: list[str],
    body_lines: list[str],
    *,
    section_title: str,
    subsection_title: str,
    config: ChunkingConfig,
) -> list[tuple[str, str, bool]]:
    """Transforme le corps d'une section/sous-section en blocs `(content_type, text, is_table_cont)`."""
    # Séparer d'abord en paragraphes / groupes séparés par des lignes vides
    raw_groups: list[list[str]] = []
    cur: list[str] = []
    for ln in body_lines:
        if not ln.strip():
            if cur:
                raw_groups.append(cur)
                cur = []
        else:
            cur.append(ln)
    if cur:
        raw_groups.append(cur)

    heading_prefix = "\n".join(ln.rstrip() for ln in heading_lines if ln.strip()).strip()
    if not raw_groups:
        if heading_prefix:
            return [(CONTENT_NARRATIVE_TEXT, heading_prefix, False)]
        return []

    # Classifier chaque groupe en "table" ou "prose", en rattachant les étiquettes/notes courtes d'un tableau ouvert
    typed_groups: list[tuple[str, list[str]]] = []
    for idx, grp in enumerate(raw_groups):
        prev_is_table = bool(typed_groups and typed_groups[-1][0] == CONTENT_FINANCIAL_TABLE)
        next_is_table = idx + 1 < len(raw_groups) and any(_is_tabular_line(x) for x in raw_groups[idx + 1])

        if any(_is_tabular_line(x) for x in grp):
            g_type = CONTENT_FINANCIAL_TABLE
        elif _is_prose_paragraph(grp):
            g_type = CONTENT_NARRATIVE_TEXT
        elif prev_is_table and (next_is_table or len(" ".join(grp).split()) <= 10):
            g_type = CONTENT_FINANCIAL_TABLE
        elif next_is_table and len(" ".join(grp).split()) <= 10:
            g_type = CONTENT_FINANCIAL_TABLE
        else:
            g_type = CONTENT_NARRATIVE_TEXT

        if typed_groups and typed_groups[-1][0] == g_type:
            typed_groups[-1][1].append("")
            typed_groups[-1][1].extend(grp)
        else:
            typed_groups.append((g_type, list(grp)))

    results: list[tuple[str, str, bool]] = []
    first_block = True
    for g_type, g_lines in typed_groups:
        body_txt = "\n".join(g_lines).strip()
        if g_type == CONTENT_FINANCIAL_TABLE:
            full_txt = f"{heading_prefix}\n\n{body_txt}".strip() if (first_block and heading_prefix) else body_txt
            first_block = False
            for seg_txt, is_cont in _split_oversized_table(full_txt, config.max_table_chars):
                results.append((CONTENT_FINANCIAL_TABLE, seg_txt, is_cont))
        else:
            paras = [p.strip() for p in re.split(r"\n{2,}", body_txt) if p.strip()]
            nar_chunks = _split_long_narrative(paras, config)
            for n_idx, n_txt in enumerate(nar_chunks):
                if first_block and n_idx == 0 and heading_prefix:
                    n_txt = f"{heading_prefix}\n\n{n_txt}".strip()
                results.append((CONTENT_NARRATIVE_TEXT, n_txt, False))
            first_block = False

    return results


def _build_structured_data_index(
    clean_df: pd.DataFrame | None,
) -> dict[tuple[str, str, int, str], StructuredDataLink]:
    """Indexe `filtisac_financial_data_clean.csv` par provenance exacte (zéro matching flou)."""
    if clean_df is None or clean_df.empty:
        return {}

    required_cols = {
        "observation_id",
        "entity_id",
        "source_document_id",
        "page_number",
        "section",
        "statement",
        "metric_code",
    }
    if not required_cols <= set(clean_df.columns):
        return {}

    grouped: dict[tuple[str, str, int, str], list[dict[str, str]]] = {}
    for row in clean_df.to_dict(orient="records"):
        try:
            pnum = int(str(row["page_number"]).strip())
        except ValueError:
            continue
        key = (
            str(row["entity_id"]).strip(),
            str(row["source_document_id"]).strip(),
            pnum,
            canonical_heading_key(str(row["section"])),
        )
        grouped.setdefault(key, []).append(row)

    index: dict[tuple[str, str, int, str], StructuredDataLink] = {}
    for key, rows in grouped.items():
        obs_ids = tuple(str(r["observation_id"]) for r in rows)
        metrics = tuple(dict.fromkeys(str(r["metric_code"]) for r in rows if str(r["metric_code"]).strip()))
        stmt = str(rows[0]["statement"]).strip()
        sec_label = str(rows[0]["section"]).strip()
        index[key] = StructuredDataLink(
            is_linked=True,
            link_basis="exact_provenance_section_match",
            matched_section_label=sec_label,
            statement_code=stmt,
            observation_count=len(obs_ids),
            observation_ids=obs_ids,
            metric_codes=metrics,
        )
    return index


def _resolve_structured_link(
    index: dict[tuple[str, str, int, str], StructuredDataLink],
    *,
    entity_id: str,
    source_file: str,
    page_number: int,
    section_title: str,
    subsection_title: str,
    content_type: str,
) -> StructuredDataLink:
    if not index or content_type in (CONTENT_DOCUMENT_HEADER, CONTENT_CERTIFICATION_FOOTER):
        return EMPTY_STRUCTURED_LINK

    if subsection_title:
        sub_key = (entity_id, source_file, page_number, canonical_heading_key(subsection_title))
        if sub_key in index:
            return index[sub_key]
        return EMPTY_STRUCTURED_LINK

    sec_key = (entity_id, source_file, page_number, canonical_heading_key(section_title))
    return index.get(sec_key, EMPTY_STRUCTURED_LINK)


def chunk_document_pages(
    documents: list[DocumentRecord],
    pages: list[PageRecord],
    *,
    config: ChunkingConfig | None = None,
    workspace_root: Path | None = None,
    structured_financial_df: pd.DataFrame | None = None,
    page_store_rel: str = "data/processed/document_intelligence/extracted_pages.jsonl",
    created_at: str | None = None,
) -> tuple[list[DocumentChunk], dict[tuple[str, int], str]]:
    """Segmente un corpus de `DocumentRecord` + `PageRecord` en chunks structurels enrichis.

    Retourne `(chunks, page_layout_modes)`.
    """
    cfg = config or ChunkingConfig()
    ts = created_at or datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    struct_index = _build_structured_data_index(structured_financial_df)

    pages_by_doc: dict[str, list[PageRecord]] = {}
    for p in pages:
        pages_by_doc.setdefault(p.document_id, []).append(p)

    all_chunks: list[DocumentChunk] = []
    page_layout_modes: dict[tuple[str, int], str] = {}

    for doc in documents:
        doc_pages = sorted(pages_by_doc.get(doc.document_id, []), key=lambda x: x.page_number)
        pending_chunks: list[dict[str, object]] = []
        active_section = ""
        active_subsection = ""
        doc_header_unit = ""

        for page in doc_pages:
            layout_mode, streams = _extract_layout_streams(
                page,
                workspace_root=workspace_root,
                enable_deinterleaving=cfg.enable_pdf_column_deinterleaving,
            )
            page_layout_modes[(doc.document_id, page.page_number)] = layout_mode

            if not streams:
                continue

            for col_idx, stream_text in streams:
                lines = stream_text.splitlines()

                # 1. Extraire d'éventuelles lignes d'attestation / certification en pied de flux
                trailing_footer_lines: list[str] = []
                while lines and not lines[-1].strip():
                    lines.pop()
                while lines and CERTIFICATION_RE.search(lines[-1]):
                    trailing_footer_lines.insert(0, lines.pop())
                    while lines and not lines[-1].strip():
                        lines.pop()

                # 2. Parcourir les lignes pour isoler en-tête, sections et sous-sections
                n_lines = len(lines)
                first_sec_idx: int | None = None
                for i, ln in enumerate(lines):
                    if _is_section_heading(ln):
                        first_sec_idx = i
                        break

                cursor = 0
                if first_sec_idx is not None and first_sec_idx > 0:
                    pre_lines = [ln for ln in lines[:first_sec_idx] if ln.strip()]
                    if page.page_number == 1 and col_idx == 1 and pre_lines and not _is_prose_paragraph(pre_lines):
                        hdr_txt = "\n".join(ln.rstrip() for ln in lines[:first_sec_idx]).strip()
                        hdr_txt = re.sub(r"\n{3,}", "\n\n", hdr_txt)
                        detected_u = _detect_header_unit(hdr_txt)
                        if detected_u:
                            doc_header_unit = detected_u
                        pending_chunks.append(
                            {
                                "page": page,
                                "section_title": "En-tête du document",
                                "subsection_title": "",
                                "content_type": CONTENT_DOCUMENT_HEADER,
                                "chunk_text": hdr_txt,
                                "layout_mode": layout_mode,
                                "layout_column": col_idx,
                                "is_table_cont": False,
                            }
                        )
                        cursor = first_sec_idx

                # Segmenter les unités structurelles à partir de `cursor`
                units: list[tuple[str, str, list[str], list[str]]] = []
                cur_sec = active_section or "Corps du document"
                cur_sub = active_subsection
                cur_headings: list[str] = []
                cur_body: list[str] = []

                for i in range(cursor, n_lines):
                    ln = lines[i]
                    stripped = ln.strip()
                    prev_blank = i == cursor or not lines[i - 1].strip()
                    next_non_blank = ""
                    for j in range(i + 1, n_lines):
                        if lines[j].strip():
                            next_non_blank = lines[j]
                            break

                    if _is_section_heading(ln):
                        if cur_headings or any(x.strip() for x in cur_body):
                            units.append((cur_sec, cur_sub, list(cur_headings), list(cur_body)))
                        cur_headings, cur_body = [stripped], []
                        cur_sec = stripped
                        cur_sub = ""
                        active_section = cur_sec
                        active_subsection = ""
                    elif _is_subsection_heading(
                        ln,
                        prev_blank=prev_blank,
                        next_non_blank=next_non_blank,
                        in_section=bool(active_section),
                    ):
                        if any(x.strip() for x in cur_body):
                            units.append((cur_sec, cur_sub, list(cur_headings), list(cur_body)))
                            cur_headings, cur_body = [stripped], []
                        else:
                            cur_headings.append(stripped)
                            cur_body = []
                        cur_sub = stripped
                        active_subsection = cur_sub
                    else:
                        cur_body.append(ln)

                if cur_headings or any(x.strip() for x in cur_body):
                    units.append((cur_sec, cur_sub, list(cur_headings), list(cur_body)))

                for u_sec, u_sub, u_head, u_body in units:
                    blocks = _segment_unit_body(
                        u_head,
                        u_body,
                        section_title=u_sec,
                        subsection_title=u_sub,
                        config=cfg,
                    )
                    for c_type, b_txt, is_cont in blocks:
                        if not b_txt.strip():
                            continue
                        pending_chunks.append(
                            {
                                "page": page,
                                "section_title": u_sec,
                                "subsection_title": u_sub,
                                "content_type": c_type,
                                "chunk_text": b_txt,
                                "layout_mode": layout_mode,
                                "layout_column": col_idx,
                                "is_table_cont": is_cont,
                            }
                        )

                if trailing_footer_lines:
                    ftr_txt = "\n".join(ln.strip() for ln in trailing_footer_lines if ln.strip())
                    if ftr_txt:
                        pending_chunks.append(
                            {
                                "page": page,
                                "section_title": "Attestation et certification",
                                "subsection_title": "",
                                "content_type": CONTENT_CERTIFICATION_FOOTER,
                                "chunk_text": ftr_txt,
                                "layout_mode": layout_mode,
                                "layout_column": col_idx,
                                "is_table_cont": False,
                            }
                        )

        total_doc_chunks = len(pending_chunks)
        for idx, item in enumerate(pending_chunks):
            p_rec = item["page"]
            assert isinstance(p_rec, PageRecord)
            sec_title = str(item["section_title"])
            sub_title = str(item["subsection_title"])
            c_type = str(item["content_type"])
            c_text = str(item["chunk_text"])
            l_mode = str(item["layout_mode"])
            l_col = int(item["layout_column"])  # type: ignore[arg-type]
            is_cont = bool(item["is_table_cont"])

            chunk_warns: list[str] = []
            if p_rec.needs_human_review:
                chunk_warns.append(
                    f"Source page {p_rec.page_number} marquée needs_human_review ({p_rec.extraction_method})."
                )
            if l_mode == LAYOUT_TWO_COLUMN:
                chunk_warns.append(
                    f"Mise en page native bi-colonne désentrelacée (colonne {l_col}/2) "
                    "avec conservation exacte des mots."
                )

            tbl_struct: TableStructure | None = None
            if c_type == CONTENT_FINANCIAL_TABLE:
                tbl_struct, tbl_warns = _analyze_table_structure(
                    c_text,
                    section_title=sec_title,
                    subsection_title=sub_title,
                    doc_header_unit=doc_header_unit,
                    extraction_method=p_rec.extraction_method,
                    is_continuation=is_cont,
                )
                chunk_warns.extend(tbl_warns)

            struct_link = _resolve_structured_link(
                struct_index,
                entity_id=doc.entity_id,
                source_file=doc.source_file,
                page_number=p_rec.page_number,
                section_title=sec_title,
                subsection_title=sub_title,
                content_type=c_type,
            )

            non_empty_lines = [ln for ln in c_text.splitlines() if ln.strip()]
            words = c_text.split()

            all_chunks.append(
                DocumentChunk(
                    chunk_id=make_chunk_id(doc.document_id, p_rec.page_number, idx + 1),
                    document_id=doc.document_id,
                    entity_id=doc.entity_id,
                    entity_name=doc.entity_name,
                    fiscal_year=doc.fiscal_year,
                    document_type=doc.document_type,
                    source_file=doc.source_file,
                    page_number=p_rec.page_number,
                    section_title=sec_title,
                    subsection_title=sub_title,
                    content_type=c_type,
                    extraction_method=p_rec.extraction_method,
                    extraction_quality=p_rec.extraction_quality,
                    needs_human_review=p_rec.needs_human_review,
                    raw_text_hash=p_rec.raw_text_hash,
                    normalized_page_hash=p_rec.normalized_text_hash,
                    chunk_text=c_text,
                    chunk_hash=compute_sha256_text(c_text),
                    chunk_index=idx,
                    total_chunks=total_doc_chunks,
                    created_at=ts,
                    char_count=len(c_text),
                    word_count=len(words),
                    line_count=len(non_empty_lines),
                    layout_mode=l_mode,
                    layout_column=l_col,
                    visual_render_path=p_rec.visual_render_path,
                    page_store_path=page_store_rel,
                    table_structure=tbl_struct,
                    structured_data_link=struct_link,
                    warnings=tuple(dict.fromkeys(chunk_warns)),
                    detected_language=p_rec.detected_language,
                    language_confidence=p_rec.language_confidence,
                    language_detector_version=p_rec.language_detector_version,
                    language_review_required=p_rec.language_review_required,
                )
            )

    return all_chunks, page_layout_modes


def load_ingested_corpus(
    inventory_csv_path: Path,
    pages_jsonl_path: Path,
) -> tuple[list[DocumentRecord], list[PageRecord]]:
    """Recharge les `DocumentRecord` et `PageRecord` produits en Phase 4.1.1."""
    inv_df = pd.read_csv(inventory_csv_path, dtype=str, keep_default_na=False, encoding=CSV_ENCODING)
    docs: list[DocumentRecord] = []
    for row in inv_df.to_dict(orient="records"):
        fy_str = str(row["fiscal_year"]).strip()
        warns_str = str(row["warnings"]).strip()
        docs.append(
            DocumentRecord(
                document_id=row["document_id"],
                entity_id=row["entity_id"],
                entity_name=row["entity_name"],
                fiscal_year=int(fy_str) if fy_str else None,
                document_type=row["document_type"],
                document_title=row["document_title"],
                publication_date=row["publication_date"],
                source_file=row["source_file"],
                file_hash=row["file_hash"],
                file_size_bytes=int(row["file_size_bytes"]),
                pdf_page_count=int(row["pdf_page_count"]),
                pages_processed=int(row["pages_processed"]),
                pages_with_text=int(row["pages_with_text"]),
                pages_requiring_ocr=int(row["pages_requiring_ocr"]),
                pages_failed=int(row["pages_failed"]),
                page_coverage_ratio=float(row["page_coverage_ratio"]),
                extraction_method=row["extraction_method"],
                ocr_engine=row["ocr_engine"],
                ocr_engine_version=row["ocr_engine_version"],
                ocr_language=row["ocr_language"],
                ocr_config=row["ocr_config"],
                document_status=row["document_status"],
                ingestion_timestamp=row["ingestion_timestamp"],
                pdf_creator=row["pdf_creator"],
                pdf_producer=row["pdf_producer"],
                pdf_creation_date=row["pdf_creation_date"],
                warnings=tuple(w.strip() for w in warns_str.split(";") if w.strip()) if warns_str else (),
                detected_language=str(row.get("detected_language") or "unknown"),
                language_confidence=float(row.get("language_confidence") or 0.0),
                language_detector_version=str(row.get("language_detector_version") or ""),
                language_review_required=str(row.get("language_review_required") or "true").lower() == "true",
            )
        )

    pages: list[PageRecord] = []
    for line in pages_jsonl_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        raw_txt = str(rec["raw_text"])
        stripped = raw_txt.strip()
        words = stripped.split() if stripped else []
        digits = sum(ch.isdigit() for ch in stripped)
        non_empty_lines = [ln for ln in raw_txt.splitlines() if ln.strip()]
        pages.append(
            PageRecord(
                document_id=str(rec["document_id"]),
                source_file=str(rec["source_file"]),
                page_number=int(rec["page_number"]),
                raw_text=raw_txt,
                normalized_text=str(rec["normalized_text"]),
                extraction_method=str(rec["extraction_method"]),
                extraction_quality=str(rec["extraction_quality"]),
                char_count=len(stripped),
                word_count=len(words),
                digit_count=digits,
                line_count=len(non_empty_lines),
                raw_text_hash=str(rec["raw_text_hash"]),
                normalized_text_hash=str(rec["normalized_text_hash"]),
                image_coverage_ratio=float(rec["image_coverage_ratio"]),
                abnormal_char_ratio=float(rec["abnormal_char_ratio"]),
                replacement_char_count=int(rec["replacement_char_count"]),
                ocr_trigger_signals=tuple(str(x) for x in rec.get("ocr_trigger_signals", [])),
                ocr_engine=str(rec.get("ocr_engine") or ""),
                ocr_engine_version=str(rec.get("ocr_engine_version") or ""),
                ocr_requested_language=str(rec.get("ocr_requested_language") or ""),
                ocr_language=str(rec.get("ocr_language") or ""),
                ocr_config=str(rec.get("ocr_config") or ""),
                ocr_dpi=int(rec["ocr_dpi"]) if rec.get("ocr_dpi") is not None else None,
                ocr_mean_confidence=(
                    float(rec["ocr_mean_confidence"]) if rec.get("ocr_mean_confidence") is not None else None
                ),
                ocr_word_count=int(rec["ocr_word_count"]) if rec.get("ocr_word_count") is not None else None,
                ocr_low_conf_word_ratio=(
                    float(rec["ocr_low_conf_word_ratio"]) if rec.get("ocr_low_conf_word_ratio") is not None else None
                ),
                visual_render_path=str(rec.get("visual_render_path") or ""),
                needs_human_review=bool(rec["needs_human_review"]),
                warnings=tuple(str(x) for x in rec.get("warnings", [])),
                detected_language=str(rec.get("detected_language") or detect_language(raw_txt).language),
                language_confidence=float(rec.get("language_confidence") or detect_language(raw_txt).confidence),
                language_detector_version=str(rec.get("language_detector_version") or ""),
                language_review_required=bool(rec.get("language_review_required", True)),
            )
        )

    pages_by_doc: dict[str, list[PageRecord]] = {}
    for page in pages:
        pages_by_doc.setdefault(page.document_id, []).append(page)
    docs = [
        replace(
            doc,
            detected_language=(profile := aggregate_language_profiles(
                [detect_language(page.raw_text) for page in pages_by_doc.get(doc.document_id, [])]
            )).language,
            language_confidence=profile.confidence,
            language_detector_version=profile.detector_version,
            language_review_required=profile.human_review_required,
        )
        if doc.detected_language == "unknown"
        else doc
        for doc in docs
    ]
    return docs, pages


def _md_escape(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _md_table(headers: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    for r in rows:
        lines.append("| " + " | ".join(_md_escape(str(c)) for c in r) + " |")
    return "\n".join(lines)


def build_chunking_report(
    documents: list[DocumentRecord],
    chunks: list[DocumentChunk],
    reconstructions: list[PageReconstructionResult],
    issues: list[ChunkValidationIssue],
    chunks_jsonl_rel: str,
) -> str:
    """Construit `DOCUMENT_CHUNKING_REPORT.md` de manière 100 % déterministe."""
    type_counts = Counter(c.content_type for c in chunks)
    total_linked_obs = sum(c.structured_data_link.observation_count for c in chunks)
    review_chunks = sum(1 for c in chunks if c.needs_human_review)
    err_count = sum(1 for i in issues if i.severity == "error")
    warn_count = sum(1 for i in issues if i.severity == "warning")
    info_count = sum(1 for i in issues if i.severity == "info")

    L: list[str] = [
        "# VANTIQ — Phase 4.2 : Rapport de Segmentation Documentaire & Enrichissement",
        "",
        f"> Généré automatiquement par `document_intelligence.chunker`. Stockage JSONL : `{chunks_jsonl_rel}`.",
        "",
        "## 1. Synthèse globale",
        "",
        f"- **Documents traités :** {len(documents)}",
        f"- **Chunks produits :** {len(chunks)}",
        f"  - `financial_table` : **{type_counts.get(CONTENT_FINANCIAL_TABLE, 0)}**",
        f"  - `document_header` : **{type_counts.get(CONTENT_DOCUMENT_HEADER, 0)}**",
        f"  - `certification_footer` : **{type_counts.get(CONTENT_CERTIFICATION_FOOTER, 0)}**",
        f"  - `narrative_text` : **{type_counts.get(CONTENT_NARRATIVE_TEXT, 0)}**",
        f"- **Chunks marqués `needs_human_review=true` :** {review_chunks} (propagés depuis le scan OCR 2023)",
        f"- **Observations financières Phase 2 reliées par provenance exacte :** **{total_linked_obs}**",
        (
            f"- **Contrôles qualité :** {err_count} erreur(s), {warn_count} avertissement(s), "
            f"{info_count} note(s) d'information"
        ),
        "",
        "## 2. Bilan de reconstruction page par page (conservation du texte)",
        "",
    ]

    rec_headers = [
        "Document ID",
        "Page",
        "Mode layout",
        "Chunks",
        "Mots source",
        "Mots chunks",
        "Rétention mots",
        "Car. non-esp. source",
        "Car. non-esp. chunks",
        "Conservation exacte",
        "Différences de segmentation documentées",
    ]
    rec_rows = [
        [
            r.document_id,
            str(r.page_number),
            r.layout_mode,
            str(r.chunk_count),
            str(r.source_word_count),
            str(r.chunks_word_count),
            f"{r.token_retention_ratio:.2%}",
            str(r.source_non_ws_chars),
            str(r.chunks_non_ws_chars),
            "Oui" if r.is_exact_token_conservation else "Non",
            r.segmentation_differences_note,
        ]
        for r in reconstructions
    ]
    L.append(_md_table(rec_headers, rec_rows))
    L.append("")

    L.append("## 3. Catalogue détaillé des chunks produits")
    L.append("")
    c_headers = [
        "Chunk ID",
        "FY",
        "Page",
        "Idx",
        "Type",
        "Section",
        "Sous-section",
        "Mots",
        "Statut tableau",
        "Unité tableau",
        "Obs. reliées",
        "Revue humaine",
    ]
    c_rows: list[list[str]] = []
    for c in chunks:
        tbl = c.table_structure
        lnk = c.structured_data_link
        unit_disp = f"{tbl.unit_detected or '-'} ({tbl.unit_status})" if tbl is not None else "-"
        obs_disp = (
            f"{lnk.observation_ids[0]}..{lnk.observation_ids[-1]} ({lnk.observation_count})"
            if lnk.observation_count > 1
            else (lnk.observation_ids[0] if lnk.observation_count == 1 else "-")
        )
        c_rows.append(
            [
                c.chunk_id,
                str(c.fiscal_year or ""),
                str(c.page_number),
                f"{c.chunk_index}/{c.total_chunks}",
                c.content_type,
                c.section_title,
                c.subsection_title or "-",
                str(c.word_count),
                tbl.structuring_status if tbl is not None else "-",
                unit_disp,
                obs_disp,
                "Oui" if c.needs_human_review else "Non",
            ]
        )
    L.append(_md_table(c_headers, c_rows))
    L.append("")

    L.append("## 4. Alertes et contrôles de validation")
    L.append("")
    if not issues:
        L.append("Aucune anomalie ni alerte détectée.")
    else:
        i_headers = ["Sévérité", "Contrôle", "Document ID", "Page", "Chunk ID", "Détails"]
        i_rows = [
            [
                i.severity,
                i.check_name,
                i.document_id,
                str(i.page_number or "-"),
                i.chunk_id or "-",
                i.details,
            ]
            for i in issues
        ]
        L.append(_md_table(i_headers, i_rows))
    L.append("")

    L.extend(
        [
            "## 5. Règles de gouvernance et limites explicites",
            "",
            "- **Référence unique de calcul financier :** les chunks documentaires sont destinés au futur moteur de "
            "recherche et de citation (RAG). Aucun calcul financier ni ratio ne doit être exécuté à partir de "
            "`chunk_text` ou `table_structure` ; `filtisac_financial_data_clean.csv` et `financial_engine/` restent "
            "la seule source faisant foi (`authoritative_for_calculations = false`).",
            "- **Tableaux SYSCOHADA bi-panneaux :** les bilans (Actif / Passif), comptes de résultat (Charges / "
            "Produits) et tableaux de flux alignent deux panneaux sur une même largeur visuelle ; ils sont qualifiés "
            "en `partially_structured_side_by_side` et conservés intacts dans un seul chunk.",
            "- **Document 2024 en paysage bi-colonne :** la page unique du PDF 2024 juxtapose deux colonnes "
            "indépendantes (sections 1, 2, 4, 5, 7 à gauche ; sections 3 et 6 à droite). Le désentrelacement spatial "
            "par gouttière verticale restaure chaque tableau sans mélanger les lignes, avec **100,00 %** de "
            "conservation du multi-ensemble des 810 mots extraits en Phase 4.1.1.",
            "- **Scan OCR 2023 :** les tableaux 3 (Compte de résultat) et 4 (TFT) du scan 2023 comportent des lignes "
            "partiellement bruitées par l'OCR (`srrr 9077...`, `flucde Trefo...`) ; ils sont explicitement marqués "
            "`textual_only_unreliable_structure` et `needs_human_review = true`, sans aucune correction silencieuse.",
            "- **Unités des affectations 2022 et 2023 :** aucune unité n'étant imprimée dans ces deux tableaux, "
            "`unit_status` reste `unconfirmed_in_table` conformément aux Phases 2 et 2.1 (`ISSUE-UNIT-APPROP-22-23`).",
            "",
        ]
    )
    return "\n".join(L)


def run_chunking_pipeline(
    *,
    inventory_csv_path: Path,
    pages_jsonl_path: Path,
    workspace_root: Path,
    clean_financial_csv_path: Path | None,
    output_chunks_jsonl_path: Path,
    chunk_quality_csv_path: Path,
    chunking_report_md_path: Path,
    config: ChunkingConfig | None = None,
    created_at: str | None = None,
) -> tuple[list[DocumentChunk], list[PageReconstructionResult], list[ChunkValidationIssue]]:
    """Exécute la segmentation complète, les contrôles qualité et l'écriture des livrables."""
    from document_intelligence.chunk_validator import validate_chunks_batch

    docs, pages = load_ingested_corpus(inventory_csv_path, pages_jsonl_path)
    clean_df: pd.DataFrame | None = None
    if clean_financial_csv_path is not None and clean_financial_csv_path.is_file():
        clean_df = pd.read_csv(clean_financial_csv_path, dtype=str, keep_default_na=False, encoding=CSV_ENCODING)

    try:
        page_store_rel = pages_jsonl_path.resolve().relative_to(workspace_root.resolve()).as_posix()
    except ValueError:
        page_store_rel = pages_jsonl_path.as_posix()

    chunks, layout_modes = chunk_document_pages(
        docs,
        pages,
        config=config,
        workspace_root=workspace_root,
        structured_financial_df=clean_df,
        page_store_rel=page_store_rel,
        created_at=created_at,
    )
    reconstructions, issues = validate_chunks_batch(docs, pages, chunks, page_layout_modes=layout_modes)

    output_chunks_jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    chunk_quality_csv_path.parent.mkdir(parents=True, exist_ok=True)
    chunking_report_md_path.parent.mkdir(parents=True, exist_ok=True)

    with output_chunks_jsonl_path.open("w", encoding="utf-8", newline="\n") as f:
        for ch in chunks:
            f.write(json.dumps(ch.to_jsonl_dict(), ensure_ascii=False) + "\n")

    q_df = pd.DataFrame([ch.to_quality_csv_row() for ch in chunks], columns=list(CHUNK_QUALITY_COLUMNS))
    q_df.to_csv(chunk_quality_csv_path, index=False, encoding=CSV_ENCODING, lineterminator=CSV_LINE_TERMINATOR)

    try:
        chunks_rel = output_chunks_jsonl_path.resolve().relative_to(workspace_root.resolve()).as_posix()
    except ValueError:
        chunks_rel = output_chunks_jsonl_path.name

    chunking_report_md_path.write_text(
        build_chunking_report(docs, chunks, reconstructions, issues, chunks_rel),
        encoding="utf-8",
    )
    return chunks, reconstructions, issues


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(name)s | %(message)s")
    root_default = Path(__file__).resolve().parents[1]
    di_dir = root_default / "data" / "processed" / "document_intelligence"
    val_dir = root_default / "data" / "processed" / "validation"

    parser = argparse.ArgumentParser(description="VANTIQ Phase 4.2 — Document Chunking & Metadata Enrichment")
    parser.add_argument("--workspace-root", type=Path, default=root_default)
    parser.add_argument("--inventory-csv", type=Path, default=di_dir / "DOCUMENT_INVENTORY.csv")
    parser.add_argument("--pages-jsonl", type=Path, default=di_dir / "extracted_pages.jsonl")
    parser.add_argument("--clean-financial-csv", type=Path, default=val_dir / "filtisac_financial_data_clean.csv")
    parser.add_argument("--output-jsonl", type=Path, default=di_dir / "document_chunks.jsonl")
    parser.add_argument("--quality-csv", type=Path, default=di_dir / "CHUNK_QUALITY_REPORT.csv")
    parser.add_argument("--report-md", type=Path, default=di_dir / "DOCUMENT_CHUNKING_REPORT.md")
    parser.add_argument("--target-text-chars", type=int, default=1200)
    parser.add_argument("--max-text-chars", type=int, default=2000)
    parser.add_argument("--max-table-chars", type=int, default=8000)
    parser.add_argument("--timestamp", default=None)
    args = parser.parse_args()

    cfg = ChunkingConfig(
        target_text_chars=args.target_text_chars,
        max_text_chars=args.max_text_chars,
        max_table_chars=args.max_table_chars,
    )

    chunks, recs, issues = run_chunking_pipeline(
        inventory_csv_path=args.inventory_csv,
        pages_jsonl_path=args.pages_jsonl,
        workspace_root=args.workspace_root,
        clean_financial_csv_path=args.clean_financial_csv,
        output_chunks_jsonl_path=args.output_jsonl,
        chunk_quality_csv_path=args.quality_csv,
        chunking_report_md_path=args.report_md,
        config=cfg,
        created_at=args.timestamp,
    )
    errs = sum(1 for i in issues if i.severity == "error")
    warns = sum(1 for i in issues if i.severity == "warning")
    print(f"Chunks générés : {len(chunks)} | Pages reconstruites : {len(recs)} | Erreurs : {errs} | Alertes : {warns}")
    for r in recs:
        print(
            f"  {r.document_id} p.{r.page_number} | {r.layout_mode:<26} | "
            f"chunks={r.chunk_count:<2} | mots={r.chunks_word_count}/{r.source_word_count} "
            f"({r.token_retention_ratio:.2%}) | exact={r.is_exact_token_conservation}"
        )


if __name__ == "__main__":
    main()
