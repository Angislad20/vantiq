"""Zero-cost deterministic synthesis provider for offline / showcase usage.

Builds strictly grounded ``GenerationDraft`` objects directly from the
authorized ``FinancialContext`` without invoking any external or local LLM.
Every financial number is emitted exclusively via ``[[VALUE:...]]`` tokens and
every claim respects VANTIQ's epistemic status and provenance rules.
"""

from __future__ import annotations

import re
import time

from financial_generation.contracts import (
    EvidenceReference,
    FinancialValueReference,
    GeneratedClaim,
    GenerationDraft,
    ProviderRequest,
    ProviderResponse,
)

_PROVIDER_ID = "deterministic"
_MODEL_ID = "vantiq-deterministic-synthesis-v1"
_MAX_CLAIMS = 6
_DIGIT_RE = re.compile(r"\d")


class DeterministicProvider:
    """In-process deterministic provider that synthesizes grounded drafts at zero cost."""

    def __init__(self, *, model_id: str = _MODEL_ID) -> None:
        if not model_id.strip():
            raise ValueError("model_id doit être non vide.")
        self._model_id = model_id

    @property
    def provider_id(self) -> str:
        return _PROVIDER_ID

    def generate(self, request: ProviderRequest) -> ProviderResponse:
        started = time.perf_counter()
        context = request.context
        lang = context.response_language

        values_by_evidence: dict[str, list[FinancialValueReference]] = {}
        for value in context.value_references:
            values_by_evidence.setdefault(value.evidence_id, []).append(value)

        allowed_years = {
            literal.value
            for literal in context.allowed_nonfinancial_numbers
            if literal.kind == "fiscal_year"
        }
        allowed_metric_ids = set(context.metric_reference_ids)

        allowed_evidence_ids = context.allowed_evidence_ids
        claims: list[GeneratedClaim] = []
        seen_fact_keys: set[tuple[str, str, int | None]] = set()
        primary_evidences = [
            ev
            for ev in context.evidence_references
            if ev.evidence_kind in ("calculated_metric", "published_fact", "analytical_finding")
        ]

        for evidence in primary_evidences:
            if len(claims) >= _MAX_CLAIMS:
                break
            linked_values = _valid_values_for_evidence(
                evidence,
                values_by_evidence.get(evidence.evidence_id, []),
                allowed_evidence_ids,
            )
            if linked_values is None:
                continue
            dedup_label = _extract_source_label(evidence.source_text) or evidence.metric_code
            dedup_val = linked_values[0].exact_value if linked_values else ""
            fact_key = (dedup_label.lower(), dedup_val, evidence.fiscal_year)
            if dedup_val and fact_key in seen_fact_keys:
                continue
            claim = _build_claim_for_evidence(
                index=len(claims) + 1,
                evidence=evidence,
                linked_values=linked_values,
                allowed_years=allowed_years,
                allowed_metric_ids=allowed_metric_ids,
                lang=lang,
            )
            if claim is not None:
                if dedup_val:
                    seen_fact_keys.add(fact_key)
                claims.append(claim)

        if not claims:
            for evidence in context.evidence_references[:_MAX_CLAIMS]:
                linked_values = values_by_evidence.get(evidence.evidence_id, [])
                claim = _build_limitation_claim(
                    index=len(claims) + 1,
                    evidence=evidence,
                    linked_values=linked_values,
                    allowed_years=allowed_years,
                    lang=lang,
                )
                claims.append(claim)

        answer_text = " ".join(claim.content for claim in claims)
        draft = GenerationDraft(
            answer=answer_text,
            response_language=lang,
            claims=tuple(claims),
            uncertainties=context.missing_information_ids,
            contradictions=context.contradiction_ids,
            limitations=tuple(
                ev.evidence_id
                for ev in context.evidence_references
                if ev.evidence_kind == "missing_information"
                and ev.evidence_id not in context.missing_information_ids
            ),
            abstention_reason="",
        )
        duration_ms = (time.perf_counter() - started) * 1000
        return ProviderResponse(
            request_id=request.request_id,
            provider_id=self.provider_id,
            model_id=request.config.model_id or self._model_id,
            draft=draft,
            duration_ms=duration_ms,
            input_tokens=0,
            output_tokens=0,
            attempt_count=1,
            response_count=1,
            rejected_response_count=0,
            done_reason="deterministic",
        )


def _valid_values_for_evidence(
    evidence: EvidenceReference,
    linked_values: list[FinancialValueReference],
    allowed_evidence_ids: frozenset[str],
) -> list[FinancialValueReference] | None:
    """Filter value references to those backed by complete provenance in context."""
    valid: list[FinancialValueReference] = []
    for value in linked_values:
        if evidence.evidence_kind == "calculated_metric":
            if value.source_observation_ids and not set(value.source_observation_ids).issubset(
                allowed_evidence_ids
            ):
                continue
        elif evidence.evidence_kind == "published_fact":
            if value.value_origin == "published_observation" and (
                not value.source_observation_ids or evidence.evidence_id not in value.source_observation_ids
            ):
                continue
        valid.append(value)
    if linked_values and not valid:
        return None
    return valid


def _is_confirmed_value(value: FinancialValueReference, evidence: EvidenceReference) -> bool:
    status = value.epistemic_status or evidence.epistemic_status
    return status == "confirmed"


def _build_claim_for_evidence(
    *,
    index: int,
    evidence: EvidenceReference,
    linked_values: list[FinancialValueReference],
    allowed_years: set[str],
    allowed_metric_ids: set[str],
    lang: str,
) -> GeneratedClaim | None:
    claim_id = f"CLAIM-{index}"
    year_phrase = _year_phrase(evidence.fiscal_year, allowed_years, lang)
    section_label = _sanitize_label(evidence.section)
    selected_values = linked_values[:2]
    all_confirmed = evidence.epistemic_status == "confirmed" and all(
        _is_confirmed_value(v, evidence) for v in selected_values
    )

    if not all_confirmed:
        return _build_limitation_claim(
            index=index,
            evidence=evidence,
            linked_values=selected_values,
            allowed_years=allowed_years,
            lang=lang,
        )

    value_refs = tuple(v.value_ref for v in selected_values)

    if evidence.evidence_kind == "calculated_metric":
        metric_ref_id = evidence.evidence_id if evidence.evidence_id in allowed_metric_ids else None
        if metric_ref_id is None:
            return _build_limitation_claim(
                index=index,
                evidence=evidence,
                linked_values=selected_values,
                allowed_years=allowed_years,
                lang=lang,
            )
        metric_name = _metric_display_name(selected_values, section_label, lang)
        if value_refs:
            tokens = ", ".join(f"[[VALUE:{ref}]]" for ref in value_refs)
            content = (
                f"Calculated metric {metric_name}{year_phrase} stands at {tokens}."
                if lang == "en"
                else f"L'indicateur calculé {metric_name}{year_phrase} s'établit à {tokens}."
            )
        else:
            content = (
                f"Calculated metric {metric_name}{year_phrase} is documented in the financial engine."
                if lang == "en"
                else f"L'indicateur calculé {metric_name}{year_phrase} est documenté dans le moteur financier."
            )
        return GeneratedClaim(
            claim_id=claim_id,
            claim_type="calculated_metric",
            content=content,
            evidence_ids=(evidence.evidence_id,),
            value_reference_ids=value_refs,
            metric_reference_id=metric_ref_id,
        )

    if evidence.evidence_kind == "published_fact":
        item_label = _extract_source_label(evidence.source_text)
        scope = f" ({section_label})" if section_label else ""
        if value_refs:
            tokens = ", ".join(f"[[VALUE:{ref}]]" for ref in value_refs)
            if item_label:
                content = (
                    f"{item_label}{year_phrase} stands at {tokens}."
                    if lang == "en"
                    else f"{item_label}{year_phrase} : {tokens}."
                )
            else:
                content = (
                    f"Published financial statements{scope}{year_phrase} report {tokens}."
                    if lang == "en"
                    else f"Les états financiers publiés{scope}{year_phrase} indiquent {tokens}."
                )
        else:
            content = (
                f"A published passage{scope}{year_phrase} is available in the primary financial statements."
                if lang == "en"
                else f"Un passage publié{scope}{year_phrase} est disponible dans les états financiers primaires."
            )
        return GeneratedClaim(
            claim_id=claim_id,
            claim_type="published_fact",
            content=content,
            evidence_ids=(evidence.evidence_id,),
            value_reference_ids=value_refs,
        )

    if evidence.evidence_kind == "analytical_finding":
        if value_refs:
            tokens = ", ".join(f"[[VALUE:{ref}]]" for ref in value_refs)
            content = (
                f"VANTIQ analytical due diligence review{year_phrase} highlights a finding involving {tokens}."
                if lang == "en"
                else f"L'analyse de due diligence VANTIQ{year_phrase} relève un constat portant sur {tokens}."
            )
        else:
            content = (
                f"VANTIQ analytical due diligence review{year_phrase} documents a specific point of attention."
                if lang == "en"
                else f"L'analyse de due diligence VANTIQ{year_phrase} documente un point de vigilance spécifique."
            )
        return GeneratedClaim(
            claim_id=claim_id,
            claim_type="analytical_finding",
            content=content,
            evidence_ids=(evidence.evidence_id,),
            value_reference_ids=value_refs,
        )

    return None


def _build_limitation_claim(
    *,
    index: int,
    evidence: EvidenceReference,
    linked_values: list[FinancialValueReference],
    allowed_years: set[str],
    lang: str,
) -> GeneratedClaim:
    year_phrase = _year_phrase(evidence.fiscal_year, allowed_years, lang)
    value_refs = tuple(v.value_ref for v in linked_values[:2])
    if value_refs:
        tokens = ", ".join(f"[[VALUE:{ref}]]" for ref in value_refs)
        content = (
            f"A conditional or reserved financial element{year_phrase} indicates {tokens} and requires analyst review."
            if lang == "en"
            else (
                f"Un élément financier conditionnel ou sous réserve{year_phrase} "
                f"indique {tokens} et nécessite une revue analyste."
            )
        )
    else:
        content = (
            f"Available financial statements{year_phrase} present a documented limitation or point of caution."
            if lang == "en"
            else (
                f"Les états financiers disponibles{year_phrase} comportent "
                "une limite ou un point de vigilance documenté."
            )
        )
    return GeneratedClaim(
        claim_id=f"CLAIM-{index}",
        claim_type="limitation",
        content=content,
        evidence_ids=(evidence.evidence_id,),
        value_reference_ids=value_refs,
    )


def _year_phrase(fiscal_year: int | None, allowed_years: set[str], lang: str) -> str:
    if fiscal_year is None:
        return ""
    year_str = str(fiscal_year)
    if year_str not in allowed_years:
        return ""
    return f" in {year_str}" if lang == "en" else f" en {year_str}"


def _extract_source_label(source_text: str) -> str:
    """Extract clean human-readable line-item label from observation source_text."""
    if ":" not in source_text:
        return ""
    head = source_text.split(":", 1)[0].strip()
    if not head or len(head) > 80 or _DIGIT_RE.search(head):
        return ""
    lowered = head.lower()
    if any(
        bad in lowered
        for bad in ("constat", "contrôle", "controle", "contradiction", "information manquante", "filtisac")
    ):
        return ""
    return head


def _sanitize_label(raw: str) -> str:
    cleaned = raw.strip()
    if not cleaned or _DIGIT_RE.search(cleaned):
        return ""
    return cleaned


def _metric_display_name(
    linked_values: list[FinancialValueReference],
    section_label: str,
    lang: str,
) -> str:
    for value in linked_values:
        if value.metric_code and not _DIGIT_RE.search(value.metric_code):
            return value.metric_code.replace("_", " ")
    if section_label:
        return section_label
    return "financial indicator" if lang == "en" else "financier"
