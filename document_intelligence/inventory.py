"""Inventaire documentaire, orchestration d'ingestion et génération de rapports (Phase 4.1.1)."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from document_intelligence.extractor import DEFAULT_OCR_LANGUAGE, extract_pdf_pages
from document_intelligence.models import (
    METHOD_FAILED,
    STATUS_FAILED,
    STATUS_INGESTED,
    DocumentRecord,
    PageRecord,
    ValidationIssue,
)
from document_intelligence.validator import validate_ingestion_batch
from multilingual_v1.language_detection import aggregate_language_profiles, detect_language

LOGGER = logging.getLogger(__name__)

CSV_ENCODING = "utf-8-sig"
CSV_LINE_TERMINATOR = "\r\n"

DATE_PREFIX_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})_")
FISCAL_YEAR_RE = re.compile(r"exercice[_-]?(\d{4})", re.IGNORECASE)
PDF_DATE_RE = re.compile(r"D:(\d{4})(\d{2})(\d{2})")

INVENTORY_COLUMNS: tuple[str, ...] = (
    "document_id",
    "entity_id",
    "entity_name",
    "fiscal_year",
    "document_type",
    "document_title",
    "publication_date",
    "source_file",
    "file_hash",
    "file_size_bytes",
    "pdf_page_count",
    "pages_processed",
    "pages_with_text",
    "pages_requiring_ocr",
    "pages_failed",
    "page_coverage_ratio",
    "extraction_method",
    "ocr_engine",
    "ocr_engine_version",
    "ocr_language",
    "ocr_config",
    "document_status",
    "ingestion_timestamp",
    "pdf_creator",
    "pdf_producer",
    "pdf_creation_date",
    "warnings",
    "detected_language",
    "language_confidence",
    "language_detector_version",
    "language_review_required",
)

PAGE_QUALITY_COLUMNS: tuple[str, ...] = (
    "document_id",
    "source_file",
    "page_number",
    "extraction_method",
    "extraction_quality",
    "char_count",
    "word_count",
    "digit_count",
    "line_count",
    "raw_text_hash",
    "normalized_text_hash",
    "image_coverage_ratio",
    "abnormal_char_ratio",
    "replacement_char_count",
    "ocr_trigger_signals",
    "ocr_engine",
    "ocr_engine_version",
    "ocr_requested_language",
    "ocr_language",
    "ocr_config",
    "ocr_dpi",
    "ocr_mean_confidence",
    "ocr_word_count",
    "ocr_low_conf_word_ratio",
    "visual_render_path",
    "raw_text_store",
    "needs_human_review",
    "warnings",
    "detected_language",
    "language_confidence",
    "language_detector_version",
    "language_review_required",
)


def compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_filename_metadata(
    pdf_path: Path,
    *,
    default_entity_id: str = "FILTISAC_CI",
    default_entity_name: str = "FILTISAC S.A.",
) -> tuple[str, str, int | None, str, str, str]:
    """Extrait `(entity_id, entity_name, fiscal_year, document_type, document_title, publication_date)`."""
    name = pdf_path.name
    pub_date = ""
    if m_date := DATE_PREFIX_RE.search(name):
        pub_date = f"{m_date.group(1)}-{m_date.group(2)}-{m_date.group(3)}"

    fy: int | None = None
    if m_fy := FISCAL_YEAR_RE.search(name):
        fy = int(m_fy.group(1))

    lower = name.lower()
    if "etats_financiers" in lower or "financial_statements" in lower:
        doc_type = "financial_statements"
        title_prefix = "États financiers"
    elif "rapport_annuel" in lower or "annual_report" in lower:
        doc_type = "annual_report"
        title_prefix = "Rapport annuel"
    else:
        doc_type = "corporate_document"
        title_prefix = pdf_path.stem

    title = (
        f"{title_prefix} exercice {fy} — {default_entity_name}"
        if fy is not None
        else f"{title_prefix} — {default_entity_name}"
    )
    return default_entity_id, default_entity_name, fy, doc_type, title, pub_date


def _format_pdf_date(raw_pdf_date: str) -> str:
    if m := PDF_DATE_RE.search(raw_pdf_date):
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return ""


def make_document_id(entity_id: str, fiscal_year: int | None, file_hash: str) -> str:
    fy_part = f"FY{fiscal_year}" if fiscal_year is not None else "FYNA"
    return f"DOC-{entity_id}-{fy_part}-{file_hash[:8].upper()}"


def ingest_directory(
    input_dir: Path,
    *,
    workspace_root: Path,
    entity_id: str = "FILTISAC_CI",
    entity_name: str = "FILTISAC S.A.",
    visual_review_dir: Path | None = None,
    ingestion_timestamp: str | None = None,
    ocr_lang: str = DEFAULT_OCR_LANGUAGE,
    tessdata_dir: Path | None = None,
) -> tuple[list[DocumentRecord], list[PageRecord], list[ValidationIssue]]:
    """Ingère tous les PDF d'un répertoire de manière complète, déterministe et traçable."""
    ts = ingestion_timestamp or datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    pdf_files = sorted(p for p in input_dir.rglob("*.pdf") if p.is_file())
    LOGGER.info("Découverte de %d fichier(s) PDF dans %s", len(pdf_files), input_dir)

    raw_docs: list[DocumentRecord] = []
    all_pages: list[PageRecord] = []
    doc_id_counts: Counter[str] = Counter()

    for pdf_path in pdf_files:
        try:
            rel_source = pdf_path.resolve().relative_to(workspace_root.resolve()).as_posix()
        except ValueError:
            rel_source = pdf_path.as_posix()

        file_hash = compute_file_sha256(pdf_path)
        file_size = pdf_path.stat().st_size
        eid, ename, fy, doc_type, doc_title, pub_date = parse_filename_metadata(
            pdf_path, default_entity_id=entity_id, default_entity_name=entity_name
        )
        base_doc_id = make_document_id(eid, fy, file_hash)
        doc_id_counts[base_doc_id] += 1
        doc_id = (
            base_doc_id if doc_id_counts[base_doc_id] == 1 else f"{base_doc_id}-DUP{doc_id_counts[base_doc_id] - 1}"
        )

        pdf_page_count, pdf_meta, pages, doc_method, ocr_meta, doc_warns = extract_pdf_pages(
            pdf_path,
            document_id=doc_id,
            source_file=rel_source,
            workspace_root=workspace_root,
            visual_review_dir=visual_review_dir,
            ocr_lang=ocr_lang,
            tessdata_dir=tessdata_dir,
        )

        pdf_creation_iso = _format_pdf_date(pdf_meta.get("creation_date", ""))
        effective_pub_date = pub_date or pdf_creation_iso
        initial_status = STATUS_FAILED if doc_method == METHOD_FAILED else STATUS_INGESTED
        doc_language = aggregate_language_profiles([detect_language(p.raw_text) for p in pages])

        raw_docs.append(
            DocumentRecord(
                document_id=doc_id,
                entity_id=eid,
                entity_name=ename,
                fiscal_year=fy,
                document_type=doc_type,
                document_title=doc_title,
                publication_date=effective_pub_date,
                source_file=rel_source,
                file_hash=file_hash,
                file_size_bytes=file_size,
                pdf_page_count=pdf_page_count,
                pages_processed=len(pages),
                pages_with_text=sum(1 for p in pages if p.char_count > 0),
                pages_requiring_ocr=sum(1 for p in pages if bool(p.ocr_trigger_signals)),
                pages_failed=sum(1 for p in pages if p.extraction_method == METHOD_FAILED),
                page_coverage_ratio=round(len(pages) / pdf_page_count, 4) if pdf_page_count > 0 else 0.0,
                extraction_method=doc_method,
                ocr_engine=ocr_meta["engine"],
                ocr_engine_version=ocr_meta["version"],
                ocr_language=ocr_meta["language"],
                ocr_config=ocr_meta["config"],
                document_status=initial_status,
                ingestion_timestamp=ts,
                pdf_creator=pdf_meta.get("creator", ""),
                pdf_producer=pdf_meta.get("producer", ""),
                pdf_creation_date=pdf_creation_iso,
                warnings=tuple(doc_warns),
                detected_language=doc_language.language,
                language_confidence=doc_language.confidence,
                language_detector_version=doc_language.detector_version,
                language_review_required=doc_language.human_review_required,
            )
        )
        all_pages.extend(pages)

    return validate_ingestion_batch(raw_docs, all_pages)


def _md_escape(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _md_table(headers: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    for r in rows:
        lines.append("| " + " | ".join(_md_escape(str(c)) for c in r) + " |")
    return "\n".join(lines)


def build_ingestion_report(
    documents: list[DocumentRecord],
    pages: list[PageRecord],
    issues: list[ValidationIssue],
    raw_text_store_rel: str,
) -> str:
    """Construit `DOCUMENT_INGESTION_REPORT.md` (Phase 4.1.1)."""
    status_counts = Counter(d.document_status for d in documents)
    method_counts = Counter(p.extraction_method for p in pages)
    review_pages = [p for p in pages if p.needs_human_review]

    lines: list[str] = [
        "# VANTIQ — Phase 4.1.1 : Rapport d'ingestion documentaire",
        "",
        "> Généré automatiquement par `document_intelligence` (PyMuPDF natif + détection OCR multi-signaux + "
        "Tesseract français `fra`). Aucun livrable des Phases 1 à 3.2.1 n'a été modifié.",
        "",
        "## 1. Synthèse de l'ingestion et couverture des pages",
        "",
        f"- **Documents inventoriés :** **{len(documents)}**",
        f"- **Pages PDF réelles totales :** **{sum(d.pdf_page_count for d in documents)}**",
        f"- **Pages traitées totales :** **{sum(d.pages_processed for d in documents)}**",
        f"- **Stockage `raw_text` + `normalized_text` :** `{raw_text_store_rel}`",
        f"- **Statuts documentaires :** {', '.join(f'`{k}`={v}' for k, v in sorted(status_counts.items()))}",
        f"- **Méthodes par page :** {', '.join(f'`{k}`={v}' for k, v in sorted(method_counts.items()))}",
        f"- **Pages nécessitant une revue humaine :** **{len(review_pages)}**",
        "",
        "## 2. Inventaire et couverture (`DOCUMENT_INVENTORY.csv`)",
        "",
        _md_table(
            [
                "document_id",
                "FY",
                "Pages PDF",
                "Traitées",
                "Avec texte",
                "OCR",
                "Échec",
                "Couverture",
                "Méthode",
                "OCR (lang/ver)",
                "Statut",
            ],
            [
                [
                    f"`{d.document_id}`",
                    str(d.fiscal_year or "—"),
                    str(d.pdf_page_count),
                    str(d.pages_processed),
                    str(d.pages_with_text),
                    str(d.pages_requiring_ocr),
                    str(d.pages_failed),
                    f"{d.page_coverage_ratio * 100:.2f} %",
                    f"`{d.extraction_method}`",
                    f"{d.ocr_language} ({d.ocr_engine_version})" if d.ocr_language else "—",
                    f"`{d.document_status}`",
                ]
                for d in documents
            ],
        ),
        "",
        "## 3. Qualité d'extraction par page (`PAGE_EXTRACTION_QUALITY.csv`)",
        "",
        _md_table(
            [
                "document_id",
                "Page",
                "Méthode",
                "Qualité",
                "Car.",
                "Mots",
                "Img %",
                "Conf. OCR",
                "Mots <65%",
                "Revue humaine",
            ],
            [
                [
                    f"`{p.document_id}`",
                    str(p.page_number),
                    f"`{p.extraction_method}`",
                    f"`{p.extraction_quality}`",
                    str(p.char_count),
                    str(p.word_count),
                    f"{p.image_coverage_ratio * 100:.1f} %",
                    f"{p.ocr_mean_confidence:.2f} %" if p.ocr_mean_confidence is not None else "—",
                    f"{p.ocr_low_conf_word_ratio * 100:.1f} %" if p.ocr_low_conf_word_ratio is not None else "—",
                    "Oui" if p.needs_human_review else "Non",
                ]
                for p in pages
            ],
        ),
        "",
        "## 4. Pages nécessitant une revue humaine et alertes de validation",
        "",
    ]

    if review_pages:
        for p in review_pages:
            lines.append(f"- **`{p.document_id}` — Page {p.page_number}** (`{p.source_file}`)")
            lines.append(
                f"  - Méthode : `{p.extraction_method}` | Qualité : `{p.extraction_quality}` | "
                f"OCR : `{p.ocr_engine} {p.ocr_engine_version}` (`lang={p.ocr_language}`, `{p.ocr_dpi} dpi`) | "
                f"Rendu visuel : `{p.visual_render_path or 'n/a'}`"
            )
            for w in p.warnings:
                lines.append(f"  - Alerte : {w}")
    else:
        lines.append("Aucune page ne nécessite de revue humaine.")
    lines.append("")

    if issues:
        lines.append("### Contrôles qualité déclenchés")
        lines.append("")
        lines.append(
            _md_table(
                ["Contrôle", "Sévérité", "Document", "Page", "Détail"],
                [
                    [
                        f"`{iss.check_name}`",
                        f"`{iss.severity}`",
                        f"`{iss.document_id}`",
                        str(iss.page_number) if iss.page_number is not None else "—",
                        iss.details,
                    ]
                    for iss in issues
                ],
            )
        )
        lines.append("")

    lines.extend(
        [
            "## 5. Règles de traçabilité et limites",
            "",
            "- **Séparation `raw_text` / `normalized_text` :** `extracted_pages.jsonl` conserve le texte brut "
            "exact produit par PyMuPDF ou Tesseract et stocke séparément `normalized_text` (Unicode NFC, fin de "
            "ligne normalisée, espaces insécables convertis) avec deux empreintes SHA-256 distinctes.",
            "- **Validation humaine OCR :** même avec le modèle français `fra` (Tesseract 5.3.4) à 300 dpi, "
            "une confiance OCR élevée ne vaut jamais validation humaine des montants financiers du scan 2023.",
            "- **Mise en page tabulaire dense :** les tableaux financiers juxtaposés sur une page A4 doivent "
            "rester adossés aux tables structurées Phase 1/2 pour tout calcul quantitatif.",
            "",
        ]
    )
    return "\n".join(lines)


def run_ingestion_pipeline(
    *,
    input_dir: Path,
    workspace_root: Path,
    inventory_csv_path: Path,
    page_quality_csv_path: Path,
    report_md_path: Path,
    raw_text_jsonl_path: Path,
    visual_review_dir: Path,
    entity_id: str = "FILTISAC_CI",
    entity_name: str = "FILTISAC S.A.",
    ingestion_timestamp: str | None = None,
    ocr_lang: str = DEFAULT_OCR_LANGUAGE,
    tessdata_dir: Path | None = None,
) -> tuple[list[DocumentRecord], list[PageRecord], list[ValidationIssue]]:
    """Exécute la chaîne complète d'ingestion Phase 4.1.1 et écrit tous les livrables."""
    docs, pages, issues = ingest_directory(
        input_dir,
        workspace_root=workspace_root,
        entity_id=entity_id,
        entity_name=entity_name,
        visual_review_dir=visual_review_dir,
        ingestion_timestamp=ingestion_timestamp,
        ocr_lang=ocr_lang,
        tessdata_dir=tessdata_dir,
    )

    raw_text_jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    with raw_text_jsonl_path.open("w", encoding="utf-8", newline="\n") as fh:
        for p in pages:
            fh.write(json.dumps(p.to_jsonl_dict(), ensure_ascii=False) + "\n")

    try:
        raw_store_rel = raw_text_jsonl_path.resolve().relative_to(workspace_root.resolve()).as_posix()
    except ValueError:
        raw_store_rel = raw_text_jsonl_path.as_posix()

    inventory_csv_path.parent.mkdir(parents=True, exist_ok=True)
    page_quality_csv_path.parent.mkdir(parents=True, exist_ok=True)
    report_md_path.parent.mkdir(parents=True, exist_ok=True)

    inv_df = pd.DataFrame([d.to_inventory_csv_row() for d in docs], columns=list(INVENTORY_COLUMNS))
    inv_df.to_csv(inventory_csv_path, index=False, encoding=CSV_ENCODING, lineterminator=CSV_LINE_TERMINATOR)

    pq_df = pd.DataFrame([p.to_quality_csv_row(raw_store_rel) for p in pages], columns=list(PAGE_QUALITY_COLUMNS))
    pq_df.to_csv(page_quality_csv_path, index=False, encoding=CSV_ENCODING, lineterminator=CSV_LINE_TERMINATOR)

    report_md_path.write_text(build_ingestion_report(docs, pages, issues, raw_store_rel), encoding="utf-8")
    return docs, pages, issues


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(name)s | %(message)s")
    root_default = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="VANTIQ Phase 4.1.1 — Document Inventory & Ingestion")
    parser.add_argument("--input-dir", type=Path, default=root_default / "data" / "raw" / "filtisac")
    parser.add_argument("--workspace-root", type=Path, default=root_default)
    parser.add_argument("--entity-id", default="FILTISAC_CI")
    parser.add_argument("--entity-name", default="FILTISAC S.A.")
    parser.add_argument("--ocr-lang", default=DEFAULT_OCR_LANGUAGE)
    parser.add_argument("--tessdata-dir", type=Path, default=None)
    out_default = root_default / "data" / "processed" / "document_intelligence"
    parser.add_argument("--inventory-csv", type=Path, default=out_default / "DOCUMENT_INVENTORY.csv")
    parser.add_argument("--page-quality-csv", type=Path, default=out_default / "PAGE_EXTRACTION_QUALITY.csv")
    parser.add_argument("--report-md", type=Path, default=out_default / "DOCUMENT_INGESTION_REPORT.md")
    parser.add_argument("--raw-text-jsonl", type=Path, default=out_default / "extracted_pages.jsonl")
    parser.add_argument("--visual-review-dir", type=Path, default=out_default / "visual_review")
    parser.add_argument("--timestamp", default=None)
    args = parser.parse_args()

    docs, pages, issues = run_ingestion_pipeline(
        input_dir=args.input_dir,
        workspace_root=args.workspace_root,
        inventory_csv_path=args.inventory_csv,
        page_quality_csv_path=args.page_quality_csv,
        report_md_path=args.report_md,
        raw_text_jsonl_path=args.raw_text_jsonl,
        visual_review_dir=args.visual_review_dir,
        entity_id=args.entity_id,
        entity_name=args.entity_name,
        ingestion_timestamp=args.timestamp,
        ocr_lang=args.ocr_lang,
        tessdata_dir=args.tessdata_dir,
    )
    print(f"Documents ingérés : {len(docs)} | Pages traitées : {len(pages)} | Alertes : {len(issues)}")
    for d in docs:
        print(
            f"  {d.document_id} | {d.pages_processed}/{d.pdf_page_count} ({d.page_coverage_ratio:.0%}) | "
            f"{d.extraction_method:<15} | ocr={d.ocr_language or '-':<4} | {d.document_status}"
        )


if __name__ == "__main__":
    main()
