"""Modèles de données immuables pour l'inventaire et l'ingestion documentaire (Phase 4.1.1)."""

from __future__ import annotations

from dataclasses import dataclass

METHOD_PYMUPDF = "pymupdf_native"
METHOD_OCR = "ocr_tesseract"
METHOD_HYBRID = "hybrid_pymupdf_ocr"
METHOD_EMPTY = "empty_unreadable"
METHOD_FAILED = "failed"

STATUS_INGESTED = "ingested"
STATUS_NEEDS_REVIEW = "needs_human_review"
STATUS_INCOMPLETE = "incomplete_coverage"
STATUS_DUPLICATE = "duplicate"
STATUS_FAILED = "failed"

QUALITY_HIGH = "high"
QUALITY_MEDIUM = "medium"
QUALITY_LOW = "low"
QUALITY_EMPTY = "empty"
QUALITY_FAILED = "failed"


@dataclass(frozen=True)
class PageRecord:
    """Page extraite avec séparation stricte `raw_text` / `normalized_text` et provenance complète."""

    document_id: str
    source_file: str
    page_number: int
    raw_text: str
    normalized_text: str
    extraction_method: str
    extraction_quality: str
    char_count: int
    word_count: int
    digit_count: int
    line_count: int
    raw_text_hash: str
    normalized_text_hash: str
    image_coverage_ratio: float
    abnormal_char_ratio: float
    replacement_char_count: int
    ocr_trigger_signals: tuple[str, ...]
    ocr_engine: str
    ocr_engine_version: str
    ocr_requested_language: str
    ocr_language: str
    ocr_config: str
    ocr_dpi: int | None
    ocr_mean_confidence: float | None
    ocr_word_count: int | None
    ocr_low_conf_word_ratio: float | None
    visual_render_path: str
    needs_human_review: bool
    warnings: tuple[str, ...]
    detected_language: str = "unknown"
    language_confidence: float = 0.0
    language_detector_version: str = ""
    language_review_required: bool = True

    def to_quality_csv_row(self, raw_text_store: str) -> dict[str, str]:
        return {
            "document_id": self.document_id,
            "source_file": self.source_file,
            "page_number": str(self.page_number),
            "extraction_method": self.extraction_method,
            "extraction_quality": self.extraction_quality,
            "char_count": str(self.char_count),
            "word_count": str(self.word_count),
            "digit_count": str(self.digit_count),
            "line_count": str(self.line_count),
            "raw_text_hash": self.raw_text_hash,
            "normalized_text_hash": self.normalized_text_hash,
            "image_coverage_ratio": f"{self.image_coverage_ratio:.4f}",
            "abnormal_char_ratio": f"{self.abnormal_char_ratio:.4f}",
            "replacement_char_count": str(self.replacement_char_count),
            "ocr_trigger_signals": "; ".join(self.ocr_trigger_signals),
            "ocr_engine": self.ocr_engine,
            "ocr_engine_version": self.ocr_engine_version,
            "ocr_requested_language": self.ocr_requested_language,
            "ocr_language": self.ocr_language,
            "ocr_config": self.ocr_config,
            "ocr_dpi": str(self.ocr_dpi) if self.ocr_dpi is not None else "",
            "ocr_mean_confidence": f"{self.ocr_mean_confidence:.2f}" if self.ocr_mean_confidence is not None else "",
            "ocr_word_count": str(self.ocr_word_count) if self.ocr_word_count is not None else "",
            "ocr_low_conf_word_ratio": (
                f"{self.ocr_low_conf_word_ratio:.4f}" if self.ocr_low_conf_word_ratio is not None else ""
            ),
            "visual_render_path": self.visual_render_path,
            "raw_text_store": raw_text_store,
            "needs_human_review": "true" if self.needs_human_review else "false",
            "warnings": "; ".join(self.warnings),
            "detected_language": self.detected_language,
            "language_confidence": f"{self.language_confidence:.3f}",
            "language_detector_version": self.language_detector_version,
            "language_review_required": "true" if self.language_review_required else "false",
        }

    def to_jsonl_dict(self) -> dict[str, object]:
        return {
            "document_id": self.document_id,
            "source_file": self.source_file,
            "page_number": self.page_number,
            "raw_text": self.raw_text,
            "normalized_text": self.normalized_text,
            "extraction_method": self.extraction_method,
            "extraction_quality": self.extraction_quality,
            "raw_text_hash": self.raw_text_hash,
            "normalized_text_hash": self.normalized_text_hash,
            "image_coverage_ratio": self.image_coverage_ratio,
            "abnormal_char_ratio": self.abnormal_char_ratio,
            "replacement_char_count": self.replacement_char_count,
            "ocr_trigger_signals": list(self.ocr_trigger_signals),
            "ocr_engine": self.ocr_engine,
            "ocr_engine_version": self.ocr_engine_version,
            "ocr_requested_language": self.ocr_requested_language,
            "ocr_language": self.ocr_language,
            "ocr_config": self.ocr_config,
            "ocr_dpi": self.ocr_dpi,
            "ocr_mean_confidence": self.ocr_mean_confidence,
            "ocr_word_count": self.ocr_word_count,
            "ocr_low_conf_word_ratio": self.ocr_low_conf_word_ratio,
            "visual_render_path": self.visual_render_path,
            "needs_human_review": self.needs_human_review,
            "warnings": list(self.warnings),
            "detected_language": self.detected_language,
            "language_confidence": self.language_confidence,
            "language_detector_version": self.language_detector_version,
            "language_review_required": self.language_review_required,
        }


@dataclass(frozen=True)
class DocumentRecord:
    """Enregistrement d'inventaire stable d'un document source avec métriques de couverture."""

    document_id: str
    entity_id: str
    entity_name: str
    fiscal_year: int | None
    document_type: str
    document_title: str
    publication_date: str
    source_file: str
    file_hash: str
    file_size_bytes: int
    pdf_page_count: int
    pages_processed: int
    pages_with_text: int
    pages_requiring_ocr: int
    pages_failed: int
    page_coverage_ratio: float
    extraction_method: str
    ocr_engine: str
    ocr_engine_version: str
    ocr_language: str
    ocr_config: str
    document_status: str
    ingestion_timestamp: str
    pdf_creator: str
    pdf_producer: str
    pdf_creation_date: str
    warnings: tuple[str, ...]
    detected_language: str = "unknown"
    language_confidence: float = 0.0
    language_detector_version: str = ""
    language_review_required: bool = True

    def to_inventory_csv_row(self) -> dict[str, str]:
        return {
            "document_id": self.document_id,
            "entity_id": self.entity_id,
            "entity_name": self.entity_name,
            "fiscal_year": str(self.fiscal_year) if self.fiscal_year is not None else "",
            "document_type": self.document_type,
            "document_title": self.document_title,
            "publication_date": self.publication_date,
            "source_file": self.source_file,
            "file_hash": self.file_hash,
            "file_size_bytes": str(self.file_size_bytes),
            "pdf_page_count": str(self.pdf_page_count),
            "pages_processed": str(self.pages_processed),
            "pages_with_text": str(self.pages_with_text),
            "pages_requiring_ocr": str(self.pages_requiring_ocr),
            "pages_failed": str(self.pages_failed),
            "page_coverage_ratio": f"{self.page_coverage_ratio:.4f}",
            "extraction_method": self.extraction_method,
            "ocr_engine": self.ocr_engine,
            "ocr_engine_version": self.ocr_engine_version,
            "ocr_language": self.ocr_language,
            "ocr_config": self.ocr_config,
            "document_status": self.document_status,
            "ingestion_timestamp": self.ingestion_timestamp,
            "pdf_creator": self.pdf_creator,
            "pdf_producer": self.pdf_producer,
            "pdf_creation_date": self.pdf_creation_date,
            "warnings": "; ".join(self.warnings),
            "detected_language": self.detected_language,
            "language_confidence": f"{self.language_confidence:.3f}",
            "language_detector_version": self.language_detector_version,
            "language_review_required": "true" if self.language_review_required else "false",
        }


@dataclass(frozen=True)
class ValidationIssue:
    """Anomalie ou alerte relevée lors du contrôle qualité d'ingestion."""

    check_name: str
    severity: str  # Niveaux possibles : "error" ou "warning".
    document_id: str
    page_number: int | None
    details: str
