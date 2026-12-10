"""Deterministic structural and numeric-reference checks for generation drafts."""

from __future__ import annotations

import re

from financial_generation.contracts import (
    ALLOWED_CLAIM_TYPES,
    ANSWERABILITY_NONE,
    FinancialContext,
    GenerationDraft,
)

VALUE_TOKEN_RE = re.compile(r"\[\[VALUE:([A-Za-z][A-Za-z0-9_.:-]{0,127})\]\]")
VALUE_TOKEN_LIKE_RE = re.compile(r"\[\[VALUE:([^\]]*)\]\]")
NUMBER_RE = re.compile(r"(?<!\w)(?:\(?-?\d[\d\s\u00a0.,]*\)?%?)(?=\W|$)")
ID_LIKE_RE = re.compile(r"\b(?:OBS|CHK|DOC|ANOM|ISSUE|CONTR|GAP|MET)[-_A-Za-z0-9]+\b")
YEAR_CONTEXT_BEFORE_RE = re.compile(
    r"(?i)(?:\bFY|\bfiscal\s+year|\bfinancial\s+year|\byear|\bexercise|\bexercice|"
    r"\bannée|\bannee|\bin|\ben|\bfor|\bpour|\bduring|\bfrom|\bde|\bbetween|\bentre)"
    r"\s*(?:of|de|:)?\s*$"
)
YEAR_CONTEXT_AFTER_RE = re.compile(r"(?i)^\s*(?:FY|fiscal\s+year|financial\s+year)\b")
PAGE_CONTEXT_BEFORE_RE = re.compile(r"(?i)(?:\bpage|\bp\.?|\bpágina|\bpagina)\s*(?:no\.?|n[°º])?\s*$")
COUNT_CONTEXT_BEFORE_RE = re.compile(
    r"(?i)(?:\b(?:number|count|total|nombre|quantité|quantite|n[°º])\s*(?:of|de)?|"
    r"\b(?:at least|au moins|exactly|exactement))\s*$"
)
COUNT_CONTEXT_AFTER_RE = re.compile(
    r"(?i)^\s*(?:observations?|claims?|sources?|checks?|annexes?|pages?|documents?|preuves?)\b"
)


class GenerationValidationError(ValueError):
    """A draft violates a mechanical VANTIQ generation contract."""


def _validate_text_numbers(
    text: str,
    *,
    context: FinancialContext,
    referenced_value_ids: set[str],
) -> None:
    raw_tokens = VALUE_TOKEN_LIKE_RE.findall(text)
    parsed_tokens = VALUE_TOKEN_RE.findall(text)
    if len(raw_tokens) != len(parsed_tokens):
        raise GenerationValidationError("Malformed financial value token.")
    for value_ref in parsed_tokens:
        if value_ref not in context.allowed_value_refs:
            raise GenerationValidationError(f"Unknown financial value reference: {value_ref}.")
        if value_ref not in referenced_value_ids:
            raise GenerationValidationError(f"Value token {value_ref} is not declared by a claim.")

    without_value_tokens = VALUE_TOKEN_RE.sub("", text)
    without_ids = ID_LIKE_RE.sub("", without_value_tokens)
    allowed_kinds = {literal.value: literal.kind for literal in context.allowed_nonfinancial_numbers}
    for match in NUMBER_RE.finditer(without_ids):
        candidate = match.group(0).strip().rstrip(".,")
        if not candidate:
            continue
        kind = allowed_kinds.get(candidate)
        if kind is not None and _allowed_number_is_contextual(without_ids, match.start(), match.end(), kind):
            continue
        if candidate:
            raise GenerationValidationError(
                "Unreferenced numeric literal; financial values must use an authorized value token."
            )


def _allowed_number_is_contextual(text: str, start: int, end: int, kind: str) -> bool:
    """Allow years/pages/counts only when their local wording makes their role clear."""
    before = text[max(0, start - 48) : start]
    after = text[end : min(len(text), end + 48)]
    if kind == "fiscal_year":
        return bool(YEAR_CONTEXT_BEFORE_RE.search(before) or YEAR_CONTEXT_AFTER_RE.search(after))
    if kind == "page_number":
        return bool(PAGE_CONTEXT_BEFORE_RE.search(before))
    if kind == "count":
        return bool(COUNT_CONTEXT_BEFORE_RE.search(before) or COUNT_CONTEXT_AFTER_RE.search(after))
    return False


def validate_generation_draft(context: FinancialContext, draft: GenerationDraft) -> None:
    """Validate identifiers, answerability, value tokens and permitted numbers.

    This checks mechanical integrity only; it does not claim to prove semantic
    entailment between a claim and its cited evidence.
    """
    if context.answerability_status == ANSWERABILITY_NONE:
        raise GenerationValidationError("A not_answerable context must not have a provider draft.")
    if not draft.answer.strip():
        raise GenerationValidationError("A provider draft must contain a user-facing answer.")
    if draft.response_language != context.response_language:
        raise GenerationValidationError("Draft response language differs from the requested language.")

    evidence_by_id = {evidence.evidence_id: evidence for evidence in context.evidence_references}
    values_by_id = {value.value_ref: value for value in context.value_references}
    all_value_refs: set[str] = set()

    for claim in draft.claims:
        if claim.claim_type not in ALLOWED_CLAIM_TYPES:
            raise GenerationValidationError("Claim type is not allowed.")
        unknown_evidence = set(claim.evidence_ids) - context.allowed_evidence_ids
        if unknown_evidence:
            raise GenerationValidationError(f"Unknown evidence IDs: {', '.join(sorted(unknown_evidence))}.")
        unknown_values = set(claim.value_reference_ids) - context.allowed_value_refs
        if unknown_values:
            raise GenerationValidationError(f"Unknown value references: {', '.join(sorted(unknown_values))}.")
        for value_ref in claim.value_reference_ids:
            value = values_by_id[value_ref]
            if value.evidence_id not in claim.evidence_ids:
                raise GenerationValidationError(
                    f"Value reference {value_ref} is not backed by an evidence ID on the claim."
                )
            value_status = value.epistemic_status or evidence_by_id[value.evidence_id].epistemic_status
            if value_status != "confirmed" and claim.claim_type not in ("hypothesis", "limitation"):
                raise GenerationValidationError(
                    "A non-confirmed financial value may only appear in a hypothesis or limitation claim."
                )
        all_value_refs.update(claim.value_reference_ids)

        if claim.metric_reference_id is not None:
            if claim.metric_reference_id not in context.metric_reference_ids:
                raise GenerationValidationError("Unknown or unauthorized metric reference.")
            if claim.metric_reference_id not in claim.evidence_ids:
                raise GenerationValidationError("Metric reference must also be present in claim evidence_ids.")
        if claim.claim_type == "calculated_metric" and claim.metric_reference_id is None:
            raise GenerationValidationError("calculated_metric claims require an existing metric reference.")

        statuses = {evidence_by_id[evidence_id].epistemic_status for evidence_id in claim.evidence_ids}
        if claim.claim_type in ("published_fact", "calculated_metric") and statuses != {"confirmed"}:
            raise GenerationValidationError(
                "A published fact or calculated metric cannot be presented as confirmed from non-confirmed evidence."
            )

        found_tokens = set(VALUE_TOKEN_RE.findall(claim.content))
        if found_tokens != set(claim.value_reference_ids):
            raise GenerationValidationError("Claim value tokens must match value_reference_ids exactly.")
        _validate_text_numbers(
            claim.content,
            context=context,
            referenced_value_ids=set(claim.value_reference_ids),
        )

    for field_name, allowed_ids in (
        ("uncertainties", set(context.missing_information_ids)),
        ("contradictions", set(context.contradiction_ids)),
        ("limitations", set(context.allowed_evidence_ids)),
    ):
        unknown_ids = set(getattr(draft, field_name)) - allowed_ids
        if unknown_ids:
            raise GenerationValidationError(f"Unknown {field_name} references: {', '.join(sorted(unknown_ids))}.")

    _validate_text_numbers(draft.answer, context=context, referenced_value_ids=all_value_refs)
    if draft.abstention_reason:
        _validate_text_numbers(draft.abstention_reason, context=context, referenced_value_ids=all_value_refs)

    if not draft.claims and not draft.abstention_reason:
        raise GenerationValidationError("A generation draft needs claims or a qualified abstention reason.")
