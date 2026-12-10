"""Modèles de données immuables pour la recherche documentaire et l'évaluation (Phase 4.3).

Sépare strictement :
    - `SOURCE_PRIMARY_DOCUMENT` : passages publiés dans les PDF financiers sources (25 chunks Phase 4.2) ;
    - `SOURCE_ANALYTICAL_FINDING` : constats analytiques dérivés par VANTIQ (anomalies Phase 1 A001-A012
      et investigations Phase 2.1 ISSUE-*), qui ne doivent jamais être présentés comme des textes publiés.
"""

from __future__ import annotations

from dataclasses import dataclass

SOURCE_PRIMARY_DOCUMENT = "primary_document"
SOURCE_ANALYTICAL_FINDING = "analytical_finding"

SCOPE_PRIMARY = "primary"
SCOPE_ANALYTICAL = "analytical"
SCOPE_BOTH_SEPARATED = "both_separated"

RELIABILITY_PRIMARY_HIGH = "primary_native_high"
RELIABILITY_PRIMARY_MEDIUM = "primary_native_medium"
RELIABILITY_PRIMARY_OCR_REVIEW = "primary_ocr_needs_human_review"
RELIABILITY_ANALYTICAL_VERIFIED = "verified_analytical_finding"
RELIABILITY_ANALYTICAL_PROVISIONAL = "provisional_hypothesis_unconfirmed"

FLAG_OCR_HUMAN_REVIEW = "ocr_needs_human_review"
FLAG_NON_AUTHORITATIVE_TABLE = "non_authoritative_table_for_calculations"
FLAG_UNCONFIRMED_UNIT = "unconfirmed_unit"
FLAG_DASH_OR_BLANK_CELLS = "contains_dash_or_blank_never_zero"
FLAG_SIDE_BY_SIDE_LAYOUT = "side_by_side_table_layout"
FLAG_OCR_DEGRADED_TABLE = "ocr_degraded_table_structure"
FLAG_ANALYTICAL_NOT_PUBLISHED = "analytical_conclusion_not_published_fact"
FLAG_CROSS_DOC_DISCREPANCY = "cross_document_discrepancy_exposed"

PRIMARY_TABLE_AUTHORITY_NOTICE = (
    "Passage issu d'un tableau financier publié : non autoritatif pour le calcul de ratios ou totaux ; "
    "utiliser exclusivement `filtisac_financial_data_clean.csv` et `financial_engine/` pour les chiffres officiels."
)
PRIMARY_TEXT_AUTHORITY_NOTICE = "Passage textuel publié dans le document financier source (en-tête ou mention légale)."
ANALYTICAL_AUTHORITY_NOTICE = (
    "Constat analytique produit par VANTIQ (Phases 1 à 2.1) : conclusion d'audit dérivée, "
    "jamais publiée telle quelle dans les états financiers originaux."
)


@dataclass(frozen=True)
class RetrievalFilters:
    """Filtres déterministes sur les métadonnées des chunks ou constats."""

    entity_id: str | None = None
    fiscal_years: tuple[int, ...] = ()
    include_comparative_years: bool = False
    document_ids: tuple[str, ...] = ()
    section_query: str | None = None
    content_types: tuple[str, ...] = ()
    needs_human_review: bool | None = None
    languages: tuple[str, ...] = ()


@dataclass(frozen=True)
class AnalyticalRecord:
    """Entrée de l'index analytique séparé (anomalie A001-A012 ou dossier ISSUE-* Phase 2.1)."""

    finding_id: str
    finding_type: str  # Origines possibles : "phase1_anomaly" ou "phase2_1_investigation".
    entity_id: str
    entity_name: str
    fiscal_years: tuple[int, ...]
    title: str
    summary_text: str
    severity: str
    status: str
    reliability_level: str
    source_file: str
    referenced_pdf_files: tuple[str, ...]
    referenced_chunk_ids: tuple[str, ...]
    related_anomaly_ids: tuple[str, ...]
    related_observation_ids: tuple[str, ...]
    sensitivity_flags: tuple[str, ...]


@dataclass(frozen=True)
class RetrievedPassage:
    """Résultat individuel retourné par un index avec provenance et signaux de sensibilité."""

    passage_id: str
    source_kind: str  # Types de source : "primary_document" ou "analytical_finding".
    rank: int
    score: float
    query_idf_coverage: float
    document_id: str
    entity_id: str
    entity_name: str
    fiscal_year: int | None
    covered_fiscal_years: tuple[int, ...]
    source_file: str
    page_number: int | None
    section_title: str
    subsection_title: str
    content_type: str
    text: str
    extraction_method: str
    extraction_quality: str
    needs_human_review: bool
    reliability_level: str
    authority_notice: str
    unit_detected: str
    unit_status: str
    table_structuring_status: str
    has_dash_or_blank_cells: bool
    linked_statement: str
    linked_observation_ids: tuple[str, ...]
    matched_terms: tuple[str, ...]
    sensitivity_flags: tuple[str, ...]
    warnings: tuple[str, ...]
    detected_language: str = "unknown"
    language_confidence: float = 0.0
    language_review_required: bool = True

    def to_dict(self) -> dict[str, object]:
        return {
            "passage_id": self.passage_id,
            "source_kind": self.source_kind,
            "rank": self.rank,
            "score": self.score,
            "query_idf_coverage": self.query_idf_coverage,
            "document_id": self.document_id,
            "entity_id": self.entity_id,
            "entity_name": self.entity_name,
            "fiscal_year": self.fiscal_year,
            "covered_fiscal_years": list(self.covered_fiscal_years),
            "source_file": self.source_file,
            "page_number": self.page_number,
            "section_title": self.section_title,
            "subsection_title": self.subsection_title,
            "content_type": self.content_type,
            "text": self.text,
            "extraction_method": self.extraction_method,
            "extraction_quality": self.extraction_quality,
            "needs_human_review": self.needs_human_review,
            "reliability_level": self.reliability_level,
            "authority_notice": self.authority_notice,
            "unit_detected": self.unit_detected,
            "unit_status": self.unit_status,
            "table_structuring_status": self.table_structuring_status,
            "has_dash_or_blank_cells": self.has_dash_or_blank_cells,
            "linked_statement": self.linked_statement,
            "linked_observation_ids": list(self.linked_observation_ids),
            "matched_terms": list(self.matched_terms),
            "sensitivity_flags": list(self.sensitivity_flags),
            "warnings": list(self.warnings),
            "detected_language": self.detected_language,
            "language_confidence": self.language_confidence,
            "language_review_required": self.language_review_required,
        }


@dataclass(frozen=True)
class IndexRetrievalResponse:
    """Réponse typée d'un index unique (primaire OU analytique)."""

    query: str
    variant_id: str
    source_kind: str
    top_k: int
    total_candidates_after_filter: int
    results: tuple[RetrievedPassage, ...]
    no_relevant_result: bool
    abstention_reason: str
    inferred_fiscal_years: tuple[int, ...]
    normalized_query_terms: tuple[str, ...]
    expanded_query_terms: tuple[str, ...]
    unmatched_query_terms: tuple[str, ...]
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class DualRetrievalResponse:
    """Réponse séparant explicitement les passages publiés et les constats analytiques."""

    query: str
    variant_id: str
    index_scope: str
    primary_response: IndexRetrievalResponse | None
    analytical_response: IndexRetrievalResponse | None


@dataclass(frozen=True)
class ExpectedPassage:
    """Passage attendu dans le jeu de référence avec degré de pertinence gradué (2 ou 1)."""

    passage_id: str
    relevance_grade: int  # Priorité 2 : preuve directe indispensable ; priorité 1 : contexte utile.


@dataclass(frozen=True)
class BenchmarkQuestion:
    """Question de référence annotée pour l'évaluation déterministe du retrieval."""

    question_id: str
    question: str
    category: str
    answerable_from_primary_corpus: str  # Couverture possible : "full", "partial" ou "none".
    answerable_with_analytical_index: str  # Valeurs : "full", "partial" ou "none".
    expected_primary_chunks: tuple[ExpectedPassage, ...]
    expected_analytical_findings: tuple[ExpectedPassage, ...]
    reference_documents: tuple[str, ...]
    reference_pages: tuple[int, ...]
    reference_fiscal_years: tuple[int, ...]
    acceptable_evidence_substrings: tuple[str, ...]
    required_sensitivity_flags: tuple[str, ...]
    uncertainties_to_report: tuple[str, ...]
    evaluation_notes: str
