"""Modèles de données immuables pour la segmentation documentaire et l'enrichissement (Phase 4.2)."""

from __future__ import annotations

from dataclasses import dataclass

CONTENT_DOCUMENT_HEADER = "document_header"
CONTENT_FINANCIAL_TABLE = "financial_table"
CONTENT_NARRATIVE_TEXT = "narrative_text"
CONTENT_CERTIFICATION_FOOTER = "certification_footer"

VALID_CONTENT_TYPES: frozenset[str] = frozenset(
    {
        CONTENT_DOCUMENT_HEADER,
        CONTENT_FINANCIAL_TABLE,
        CONTENT_NARRATIVE_TEXT,
        CONTENT_CERTIFICATION_FOOTER,
    }
)

TABLE_STATUS_STRUCTURED = "structured"
TABLE_STATUS_SIDE_BY_SIDE = "partially_structured_side_by_side"
TABLE_STATUS_TEXTUAL_ONLY = "textual_only_unreliable_structure"

UNIT_STATUS_PRINTED_IN_TABLE = "printed_in_table"
UNIT_STATUS_INHERITED_HEADER = "inherited_from_document_header"
UNIT_STATUS_UNCONFIRMED = "unconfirmed_in_table"

LAYOUT_SINGLE_STREAM = "single_stream"
LAYOUT_TWO_COLUMN = "two_column_deinterleaved"


@dataclass(frozen=True)
class ChunkingConfig:
    """Paramètres configurables de segmentation structurelle."""

    target_text_chars: int = 1200
    max_text_chars: int = 2000
    min_text_chars: int = 80
    max_table_chars: int = 8000
    enable_pdf_column_deinterleaving: bool = True


@dataclass(frozen=True)
class TableRowExtract:
    """Ligne tabulaire extraite sans invention ni imputation de cellules absentes."""

    row_label: str
    values: tuple[str, ...]
    raw_line: str

    def to_dict(self) -> dict[str, object]:
        return {
            "row_label": self.row_label,
            "values": list(self.values),
            "raw_line": self.raw_line,
        }


@dataclass(frozen=True)
class TableStructure:
    """Représentation enrichie d'un bloc tabulaire et de ses limites de structuration."""

    table_title: str
    column_headers: tuple[str, ...]
    row_labels: tuple[str, ...]
    fiscal_years_detected: tuple[int, ...]
    unit_detected: str
    unit_status: str
    parsed_rows: tuple[TableRowExtract, ...]
    associated_notes: tuple[str, ...]
    structuring_status: str
    structuring_notes: str
    is_continuation: bool = False
    authoritative_for_calculations: bool = False

    def to_dict(self) -> dict[str, object]:
        return {
            "table_title": self.table_title,
            "column_headers": list(self.column_headers),
            "row_labels": list(self.row_labels),
            "fiscal_years_detected": list(self.fiscal_years_detected),
            "unit_detected": self.unit_detected,
            "unit_status": self.unit_status,
            "parsed_rows": [r.to_dict() for r in self.parsed_rows],
            "associated_notes": list(self.associated_notes),
            "structuring_status": self.structuring_status,
            "structuring_notes": self.structuring_notes,
            "is_continuation": self.is_continuation,
            "authoritative_for_calculations": self.authoritative_for_calculations,
        }


@dataclass(frozen=True)
class StructuredDataLink:
    """Lien démontrable par provenance exacte vers `filtisac_financial_data_clean.csv`."""

    is_linked: bool
    link_basis: str  # Modes possibles : "exact_provenance_section_match" ou "none".
    matched_section_label: str
    statement_code: str
    observation_count: int
    observation_ids: tuple[str, ...]
    metric_codes: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "is_linked": self.is_linked,
            "link_basis": self.link_basis,
            "matched_section_label": self.matched_section_label,
            "statement_code": self.statement_code,
            "observation_count": self.observation_count,
            "observation_ids": list(self.observation_ids),
            "metric_codes": list(self.metric_codes),
        }


EMPTY_STRUCTURED_LINK = StructuredDataLink(
    is_linked=False,
    link_basis="none",
    matched_section_label="",
    statement_code="",
    observation_count=0,
    observation_ids=(),
    metric_codes=(),
)


@dataclass(frozen=True)
class DocumentChunk:
    """Unité documentaire segmentée avec métadonnées obligatoires et provenance complète."""

    chunk_id: str
    document_id: str
    entity_id: str
    entity_name: str
    fiscal_year: int | None
    document_type: str
    source_file: str
    page_number: int
    section_title: str
    subsection_title: str
    content_type: str
    extraction_method: str
    extraction_quality: str
    needs_human_review: bool
    raw_text_hash: str
    normalized_page_hash: str
    chunk_text: str
    chunk_hash: str
    chunk_index: int
    total_chunks: int
    created_at: str
    char_count: int
    word_count: int
    line_count: int
    layout_mode: str
    layout_column: int
    visual_render_path: str
    page_store_path: str
    table_structure: TableStructure | None
    structured_data_link: StructuredDataLink
    warnings: tuple[str, ...]
    detected_language: str = "unknown"
    language_confidence: float = 0.0
    language_detector_version: str = ""
    language_review_required: bool = True

    def to_jsonl_dict(self) -> dict[str, object]:
        return {
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "entity_id": self.entity_id,
            "entity_name": self.entity_name,
            "fiscal_year": self.fiscal_year,
            "document_type": self.document_type,
            "source_file": self.source_file,
            "page_number": self.page_number,
            "section_title": self.section_title,
            "subsection_title": self.subsection_title,
            "content_type": self.content_type,
            "extraction_method": self.extraction_method,
            "extraction_quality": self.extraction_quality,
            "needs_human_review": self.needs_human_review,
            "raw_text_hash": self.raw_text_hash,
            "normalized_page_hash": self.normalized_page_hash,
            "chunk_text": self.chunk_text,
            "chunk_hash": self.chunk_hash,
            "chunk_index": self.chunk_index,
            "total_chunks": self.total_chunks,
            "created_at": self.created_at,
            "char_count": self.char_count,
            "word_count": self.word_count,
            "line_count": self.line_count,
            "layout_mode": self.layout_mode,
            "layout_column": self.layout_column,
            "visual_render_path": self.visual_render_path,
            "page_store_path": self.page_store_path,
            "table_structure": self.table_structure.to_dict() if self.table_structure is not None else None,
            "structured_data_link": self.structured_data_link.to_dict(),
            "warnings": list(self.warnings),
            "detected_language": self.detected_language,
            "language_confidence": self.language_confidence,
            "language_detector_version": self.language_detector_version,
            "language_review_required": self.language_review_required,
        }

    def to_quality_csv_row(self) -> dict[str, str]:
        tbl = self.table_structure
        lnk = self.structured_data_link
        obs_preview = ""
        if lnk.observation_ids:
            if len(lnk.observation_ids) <= 4:
                obs_preview = ";".join(lnk.observation_ids)
            else:
                obs_preview = f"{lnk.observation_ids[0]}..{lnk.observation_ids[-1]} ({lnk.observation_count})"
        return {
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "entity_id": self.entity_id,
            "fiscal_year": str(self.fiscal_year) if self.fiscal_year is not None else "",
            "source_file": self.source_file,
            "page_number": str(self.page_number),
            "chunk_index": str(self.chunk_index),
            "total_chunks": str(self.total_chunks),
            "section_title": self.section_title,
            "subsection_title": self.subsection_title,
            "content_type": self.content_type,
            "layout_mode": self.layout_mode,
            "layout_column": str(self.layout_column),
            "char_count": str(self.char_count),
            "word_count": str(self.word_count),
            "line_count": str(self.line_count),
            "extraction_method": self.extraction_method,
            "extraction_quality": self.extraction_quality,
            "needs_human_review": "true" if self.needs_human_review else "false",
            "table_structuring_status": tbl.structuring_status if tbl is not None else "",
            "table_unit_detected": tbl.unit_detected if tbl is not None else "",
            "table_unit_status": tbl.unit_status if tbl is not None else "",
            "table_row_count": str(len(tbl.row_labels)) if tbl is not None else "",
            "linked_statement": lnk.statement_code,
            "linked_observation_count": str(lnk.observation_count),
            "linked_observations_summary": obs_preview,
            "raw_text_hash": self.raw_text_hash,
            "chunk_hash": self.chunk_hash,
            "warnings": "; ".join(self.warnings),
            "detected_language": self.detected_language,
            "language_confidence": f"{self.language_confidence:.3f}",
            "language_detector_version": self.language_detector_version,
            "language_review_required": "true" if self.language_review_required else "false",
        }


@dataclass(frozen=True)
class PageReconstructionResult:
    """Bilan mathématique de reconstruction entre une page source et ses chunks."""

    document_id: str
    page_number: int
    layout_mode: str
    chunk_count: int
    source_non_ws_chars: int
    chunks_non_ws_chars: int
    char_retention_ratio: float
    source_word_count: int
    chunks_word_count: int
    token_retention_ratio: float
    missing_tokens: tuple[str, ...]
    extra_tokens: tuple[str, ...]
    is_exact_token_conservation: bool
    segmentation_differences_note: str


@dataclass(frozen=True)
class ChunkValidationIssue:
    """Anomalie ou alerte relevée lors de la validation de la couche de chunks."""

    check_name: str
    severity: str  # Niveaux possibles : "error", "warning" ou "info".
    document_id: str
    page_number: int | None
    chunk_id: str
    details: str
