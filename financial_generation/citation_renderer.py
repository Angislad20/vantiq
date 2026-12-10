"""Deterministic citations built only from authorized evidence references."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from financial_generation.contracts import FinancialContext, GeneratedClaim


@dataclass(frozen=True)
class RenderedCitation:
    citation_id: str
    marker: str
    claim_id: str
    evidence_id: str
    evidence_kind: str
    document_name: str
    document_id: str
    page_number: int | None
    fiscal_year: int | None
    section: str
    language: str
    extraction_method: str
    source_document_ids: tuple[str, ...]
    limited_metadata: bool
    display_text: str


@dataclass(frozen=True)
class CitationRenderResult:
    citations: tuple[RenderedCitation, ...]
    warnings: tuple[str, ...]


class CitationRenderingError(ValueError):
    """A citation request refers to an evidence ID not present in context."""


class CitationRenderer:
    """Render citation metadata without accepting provider-authored references."""

    def render_claims(
        self,
        context: FinancialContext,
        claims: tuple[GeneratedClaim, ...],
    ) -> CitationRenderResult:
        requests = tuple((claim.claim_id, evidence_id) for claim in claims for evidence_id in claim.evidence_ids)
        return self.render_evidence_links(context, requests)

    def render_evidence_links(
        self,
        context: FinancialContext,
        requests: tuple[tuple[str, str], ...],
    ) -> CitationRenderResult:
        evidence_by_id = {item.evidence_id: item for item in context.evidence_references}
        citations: list[RenderedCitation] = []
        warnings: list[str] = []
        seen: set[tuple[str, str]] = set()
        for claim_id, evidence_id in requests:
            key = (claim_id, evidence_id)
            if key in seen:
                continue
            seen.add(key)
            evidence = evidence_by_id.get(evidence_id)
            if evidence is None:
                raise CitationRenderingError(f"Preuve absente du contexte autorisé: {evidence_id}.")
            display, limited = self._display_text(evidence)
            if limited:
                warnings.append(f"CITATION_METADATA_INCOMPLETE:{evidence_id}")
            citation_seed = f"{claim_id}\0{evidence_id}".encode()
            citation_id = "CIT-" + hashlib.sha256(citation_seed).hexdigest()[:20].upper()
            citations.append(
                RenderedCitation(
                    citation_id=citation_id,
                    marker=f"[{len(citations) + 1}]",
                    claim_id=claim_id,
                    evidence_id=evidence_id,
                    evidence_kind=evidence.evidence_kind,
                    document_name=evidence.document_name,
                    document_id=evidence.document_id,
                    page_number=evidence.page_number,
                    fiscal_year=evidence.fiscal_year,
                    section=evidence.section,
                    language=evidence.language,
                    extraction_method=evidence.extraction_method,
                    source_document_ids=evidence.source_document_ids,
                    limited_metadata=limited,
                    display_text=display,
                )
            )
        return CitationRenderResult(tuple(citations), tuple(dict.fromkeys(warnings)))

    @staticmethod
    def _display_text(evidence: object) -> tuple[str, bool]:
        document_name = str(getattr(evidence, "document_name", ""))
        document_id = str(getattr(evidence, "document_id", ""))
        page_number = getattr(evidence, "page_number", None)
        fiscal_year = getattr(evidence, "fiscal_year", None)
        section = str(getattr(evidence, "section", ""))
        evidence_id = str(getattr(evidence, "evidence_id", ""))

        parts: list[str] = []
        if document_name:
            parts.append(document_name)
        elif document_id:
            parts.append(document_id)
        else:
            parts.append(f"Preuve {evidence_id}")
        if fiscal_year is not None:
            parts.append(str(fiscal_year))
        if page_number is not None:
            parts.append(f"p. {page_number}")
        if section:
            parts.append(section)
        missing_core = not (document_name or document_id) or page_number is None
        if missing_core:
            parts.append("métadonnées limitées")
        return ", ".join(parts), missing_core
