"""VANTIQ — Phase 4.1, 4.2 & 4.3 : Document Ingestion, Chunking & Dual-Index Retrieval."""

from __future__ import annotations

from typing import Any

from document_intelligence.chunk_models import (
    CONTENT_CERTIFICATION_FOOTER,
    CONTENT_DOCUMENT_HEADER,
    CONTENT_FINANCIAL_TABLE,
    CONTENT_NARRATIVE_TEXT,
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
    STATUS_DUPLICATE,
    STATUS_FAILED,
    STATUS_INCOMPLETE,
    STATUS_INGESTED,
    STATUS_NEEDS_REVIEW,
    DocumentRecord,
    PageRecord,
    ValidationIssue,
)
from document_intelligence.retrieval_models import (
    SCOPE_ANALYTICAL,
    SCOPE_BOTH_SEPARATED,
    SCOPE_PRIMARY,
    SOURCE_ANALYTICAL_FINDING,
    SOURCE_PRIMARY_DOCUMENT,
    AnalyticalRecord,
    BenchmarkQuestion,
    DualRetrievalResponse,
    ExpectedPassage,
    IndexRetrievalResponse,
    RetrievalFilters,
    RetrievedPassage,
)

__all__ = [
    "ALL_VARIANTS",
    "CHUNK_QUALITY_COLUMNS",
    "CONTENT_CERTIFICATION_FOOTER",
    "CONTENT_DOCUMENT_HEADER",
    "CONTENT_FINANCIAL_TABLE",
    "CONTENT_NARRATIVE_TEXT",
    "INVENTORY_COLUMNS",
    "LAYOUT_SINGLE_STREAM",
    "LAYOUT_TWO_COLUMN",
    "METHOD_EMPTY",
    "METHOD_FAILED",
    "METHOD_HYBRID",
    "METHOD_OCR",
    "METHOD_PYMUPDF",
    "PAGE_QUALITY_COLUMNS",
    "QUALITY_EMPTY",
    "QUALITY_FAILED",
    "QUALITY_HIGH",
    "QUALITY_LOW",
    "QUALITY_MEDIUM",
    "SCOPE_ANALYTICAL",
    "SCOPE_BOTH_SEPARATED",
    "SCOPE_PRIMARY",
    "SOURCE_ANALYTICAL_FINDING",
    "SOURCE_PRIMARY_DOCUMENT",
    "STATUS_DUPLICATE",
    "STATUS_FAILED",
    "STATUS_INCOMPLETE",
    "STATUS_INGESTED",
    "STATUS_NEEDS_REVIEW",
    "TABLE_STATUS_SIDE_BY_SIDE",
    "TABLE_STATUS_STRUCTURED",
    "TABLE_STATUS_TEXTUAL_ONLY",
    "UNIT_STATUS_INHERITED_HEADER",
    "UNIT_STATUS_PRINTED_IN_TABLE",
    "UNIT_STATUS_UNCONFIRMED",
    "VARIANT_BM25_METADATA",
    "AnalyticalRecord",
    "BenchmarkQuestion",
    "ChunkValidationIssue",
    "ChunkingConfig",
    "DocumentChunk",
    "DocumentRecord",
    "DualIndexRetriever",
    "DualRetrievalResponse",
    "ExpectedPassage",
    "IndexRetrievalResponse",
    "PageReconstructionResult",
    "PageRecord",
    "RetrievalFilters",
    "RetrievedPassage",
    "StructuredDataLink",
    "TableRowExtract",
    "TableStructure",
    "ValidationIssue",
    "chunk_document_pages",
    "ingest_directory",
    "load_benchmark_questions",
    "reconstruct_and_compare_page",
    "run_chunking_pipeline",
    "run_ingestion_pipeline",
    "run_retrieval_evaluation",
    "validate_chunks_batch",
    "validate_ingestion_batch",
]


def __getattr__(name: str) -> Any:
    if name in {"INVENTORY_COLUMNS", "PAGE_QUALITY_COLUMNS", "ingest_directory", "run_ingestion_pipeline"}:
        from document_intelligence import inventory

        return getattr(inventory, name)
    if name == "validate_ingestion_batch":
        from document_intelligence import validator

        return validator.validate_ingestion_batch
    if name in {"CHUNK_QUALITY_COLUMNS", "chunk_document_pages", "run_chunking_pipeline"}:
        from document_intelligence import chunker

        return getattr(chunker, name)
    if name in {"reconstruct_and_compare_page", "validate_chunks_batch"}:
        from document_intelligence import chunk_validator

        return getattr(chunk_validator, name)
    if name in {"ALL_VARIANTS", "VARIANT_BM25_METADATA", "DualIndexRetriever"}:
        from document_intelligence import retriever

        return getattr(retriever, name)
    if name in {"load_benchmark_questions", "run_retrieval_evaluation"}:
        from document_intelligence import retrieval_evaluator

        return getattr(retrieval_evaluator, name)
    raise AttributeError(f"module 'document_intelligence' has no attribute {name!r}")
