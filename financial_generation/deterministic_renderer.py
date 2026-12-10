"""Deterministically render validated claims, exact authorized values and citations."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from financial_generation.citation_renderer import CitationRenderer, RenderedCitation
from financial_generation.contracts import FinancialContext
from financial_generation.output_validator import OutputValidationResult
from financial_generation.validation import VALUE_TOKEN_RE
from financial_generation.value_validator import FinancialValueValidator

FinalAnswerStatus = Literal["rendered", "abstained", "blocked"]


@dataclass(frozen=True)
class RenderedClaim:
    claim_id: str
    claim_type: str
    text: str
    citation_ids: tuple[str, ...]
    human_review_required: bool


@dataclass(frozen=True)
class FinalFinancialAnswer:
    request_id: str
    response_language: str
    answerability_status: str
    status: FinalAnswerStatus
    text: str
    rendered_claims: tuple[RenderedClaim, ...]
    citations: tuple[RenderedCitation, ...]
    validation_status: str
    semantic_review_required: bool
    rejected_claim_ids: tuple[str, ...]
    error_codes: tuple[str, ...]
    warnings: tuple[str, ...]


class DeterministicRenderer:
    """Build final user-facing text without LLM calls or financial calculations."""

    def __init__(
        self,
        *,
        citation_renderer: CitationRenderer | None = None,
        value_validator: FinancialValueValidator | None = None,
    ) -> None:
        self.citation_renderer = citation_renderer or CitationRenderer()
        self.value_validator = value_validator or FinancialValueValidator()

    def render(
        self,
        context: FinancialContext,
        validation: OutputValidationResult,
    ) -> FinalFinancialAnswer:
        rejected_ids = tuple(item.claim.claim_id for item in validation.rejected_claims)
        error_codes = tuple(dict.fromkeys(issue.code for issue in validation.errors))
        warnings = [f"{issue.code}:{issue.message}" for issue in validation.warnings]
        if not validation.valid or not validation.accepted_claims:
            if not validation.accepted_claims and validation.status != "blocked":
                error_codes = tuple(dict.fromkeys((*error_codes, "NO_VALID_CLAIMS")))
            return FinalFinancialAnswer(
                request_id=context.request_id,
                response_language=context.response_language,
                answerability_status=context.answerability_status,
                status="blocked",
                text="",
                rendered_claims=(),
                citations=(),
                validation_status=validation.status,
                semantic_review_required=True,
                rejected_claim_ids=rejected_ids,
                error_codes=error_codes,
                warnings=tuple(warnings),
            )

        context_note_requests: list[tuple[str, str]] = []
        contradiction_ids = tuple(dict.fromkeys((*context.contradiction_ids, *validation.contradiction_ids)))
        gap_ids = tuple(dict.fromkeys((*context.missing_information_ids, *validation.uncertainty_ids)))
        limitation_ids = tuple(
            evidence_id
            for evidence_id in dict.fromkeys(validation.limitation_ids)
            if evidence_id not in set(contradiction_ids) | set(gap_ids)
        )
        context_note_requests.extend(("CONTEXT-CONTRADICTIONS", evidence_id) for evidence_id in contradiction_ids)
        context_note_requests.extend(("CONTEXT-GAPS", evidence_id) for evidence_id in gap_ids)
        context_note_requests.extend(("CONTEXT-LIMITATIONS", evidence_id) for evidence_id in limitation_ids)
        claim_requests = tuple(
            (claim.claim_id, evidence_id) for claim in validation.accepted_claims for evidence_id in claim.evidence_ids
        )
        citation_result = self.citation_renderer.render_evidence_links(
            context,
            claim_requests + tuple(context_note_requests),
        )
        warnings.extend(citation_result.warnings)
        by_claim: dict[str, list[RenderedCitation]] = {}
        for citation in citation_result.citations:
            by_claim.setdefault(citation.claim_id, []).append(citation)

        values = {item.value_ref: item for item in context.value_references}
        rendered_claims: list[RenderedClaim] = []
        paragraphs: list[str] = []
        for claim in validation.accepted_claims:
            text = self._replace_value_tokens(claim.content, values)
            label = self._claim_label(claim.claim_type, context.response_language)
            citations = by_claim.get(claim.claim_id, [])
            markers = " ".join(item.marker for item in citations)
            paragraph = f"**{label}.** {text}" + (f" {markers}" if markers else "")
            paragraphs.append(paragraph)
            rendered_claims.append(
                RenderedClaim(
                    claim_id=claim.claim_id,
                    claim_type=claim.claim_type,
                    text=text,
                    citation_ids=tuple(item.citation_id for item in citations),
                    human_review_required=(
                        claim.claim_type in {"interpretation", "hypothesis"} or validation.semantic_review_required
                    ),
                )
            )

        if contradiction_ids:
            note_citations = by_claim.get("CONTEXT-CONTRADICTIONS", [])
            markers = " ".join(item.marker for item in note_citations)
            note = (
                "Une ou plusieurs contradictions demeurent non résolues"
                if context.response_language == "fr"
                else "One or more contradictions remain unresolved"
            )
            paragraphs.append(
                f"**{self._section_label('contradiction', context.response_language)}.** {note}. {markers}".rstrip()
            )
        if gap_ids:
            note_citations = by_claim.get("CONTEXT-GAPS", [])
            markers = " ".join(item.marker for item in note_citations)
            note = (
                "Des informations nécessaires restent absentes du corpus"
                if context.response_language == "fr"
                else "Some information needed to answer remains absent from the corpus"
            )
            paragraphs.append(
                f"**{self._section_label('gap', context.response_language)}.** {note}. {markers}".rstrip()
            )
        if limitation_ids:
            note_citations = by_claim.get("CONTEXT-LIMITATIONS", [])
            markers = " ".join(item.marker for item in note_citations)
            note = (
                "Des réserves supplémentaires restent applicables"
                if context.response_language == "fr"
                else "Additional limitations remain applicable"
            )
            paragraphs.append(
                f"**{self._section_label('limitation', context.response_language)}.** {note}. {markers}".rstrip()
            )
        if context.coverage_warnings or context.excluded_evidence_ids:
            note = (
                "La couverture du contexte est limitée par des exclusions ou des limites de budget"
                if context.response_language == "fr"
                else "Context coverage is limited by exclusions or budget constraints"
            )
            paragraphs.append(f"**{self._section_label('coverage', context.response_language)}.** {note}.")
            warnings.append("CONTEXT_COVERAGE_LIMITED")

        if rejected_ids:
            warning = (
                f"{len(rejected_ids)} claim(s) ont été écartées par les contrôles."
                if context.response_language == "fr"
                else f"{len(rejected_ids)} claim(s) were rejected by validation."
            )
            paragraphs.append(f"_{warning}_")

        if citation_result.citations:
            ref_heading = "Références" if context.response_language == "fr" else "References"
            paragraphs.append("**" + ref_heading + "**")
            paragraphs.extend(
                f"{item.marker} {self._escape_metadata(item.display_text)}" for item in citation_result.citations
            )

        return FinalFinancialAnswer(
            request_id=context.request_id,
            response_language=context.response_language,
            answerability_status=context.answerability_status,
            status="rendered",
            text="\n\n".join(paragraphs),
            rendered_claims=tuple(rendered_claims),
            citations=citation_result.citations,
            validation_status=validation.status,
            semantic_review_required=True,
            rejected_claim_ids=rejected_ids,
            error_codes=error_codes,
            warnings=tuple(dict.fromkeys(warnings)),
        )

    def render_abstention(
        self,
        context: FinancialContext,
        *,
        message: str,
        evidence_ids: tuple[str, ...],
    ) -> FinalFinancialAnswer:
        requests = tuple(("ABSTENTION", evidence_id) for evidence_id in evidence_ids)
        citation_result = self.citation_renderer.render_evidence_links(context, requests)
        warnings = list(citation_result.warnings)
        markers = " ".join(item.marker for item in citation_result.citations)
        text = message + (f" {markers}" if markers else "")
        if citation_result.citations:
            heading = "Références" if context.response_language == "fr" else "References"
            text += (
                "\n\n**"
                + heading
                + "**\n"
                + "\n".join(
                    f"{item.marker} {self._escape_metadata(item.display_text)}" for item in citation_result.citations
                )
            )
        return FinalFinancialAnswer(
            request_id=context.request_id,
            response_language=context.response_language,
            answerability_status=context.answerability_status,
            status="abstained",
            text=text,
            rendered_claims=(),
            citations=citation_result.citations,
            validation_status="not_applicable",
            semantic_review_required=False,
            rejected_claim_ids=(),
            error_codes=(),
            warnings=tuple(warnings),
        )

    def blocked(
        self,
        context: FinancialContext,
        *,
        validation: OutputValidationResult | None = None,
        error_code: str = "GENERATION_BLOCKED",
    ) -> FinalFinancialAnswer:
        return FinalFinancialAnswer(
            request_id=context.request_id,
            response_language=context.response_language,
            answerability_status=context.answerability_status,
            status="blocked",
            text="",
            rendered_claims=(),
            citations=(),
            validation_status=validation.status if validation else "not_run",
            semantic_review_required=True,
            rejected_claim_ids=(
                tuple(item.claim.claim_id for item in validation.rejected_claims) if validation else ()
            ),
            error_codes=tuple(
                dict.fromkeys(
                    (error_code, *(issue.code for issue in validation.errors)) if validation else (error_code,)
                )
            ),
            warnings=tuple(issue.code for issue in validation.warnings) if validation else (),
        )

    def _replace_value_tokens(self, text: str, values: dict[str, object]) -> str:
        def replace_token(match: re.Match[str]) -> str:
            value_ref = match.group(1)
            value = values.get(value_ref)
            if value is None:
                raise ValueError(f"Jeton financier non autorisé au rendu: {value_ref}.")
            return self.value_validator.display_value(value)  # type: ignore[arg-type]

        return VALUE_TOKEN_RE.sub(replace_token, text)

    @staticmethod
    def _claim_label(claim_type: str, language: str) -> str:
        labels = {
            "fr": {
                "published_fact": "Fait publié",
                "calculated_metric": "Métrique calculée",
                "analytical_finding": "Constat analytique",
                "interpretation": "Interprétation · revue humaine requise",
                "hypothesis": "Hypothèse · à confirmer",
                "limitation": "Limite ou réserve",
            },
            "en": {
                "published_fact": "Published fact",
                "calculated_metric": "Calculated metric",
                "analytical_finding": "Analytical finding",
                "interpretation": "Interpretation · human review required",
                "hypothesis": "Hypothesis · requires confirmation",
                "limitation": "Limitation or caveat",
            },
        }
        return labels[language][claim_type]

    @staticmethod
    def _section_label(kind: str, language: str) -> str:
        labels = {
            "fr": {
                "contradiction": "Contradiction",
                "gap": "Information manquante",
                "coverage": "Limite de couverture",
                "limitation": "Réserve",
            },
            "en": {
                "contradiction": "Contradiction",
                "gap": "Missing information",
                "coverage": "Coverage limitation",
                "limitation": "Limitation",
            },
        }
        return labels[language][kind]

    @staticmethod
    def _escape_metadata(text: str) -> str:
        return text.replace("`", "\\`").replace("[", "\\[").replace("]", "\\]")
