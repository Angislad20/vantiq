"""Shared serialization and parsing for provider-neutral financial drafts."""

from __future__ import annotations

import json
import re

from financial_generation.contracts import FinancialContext, GeneratedClaim, GenerationDraft

REFERENCE_ID_PATTERN = r"^[A-Za-z][A-Za-z0-9_.:-]{0,127}$"
REFERENCE_ID_SCHEMA: dict[str, object] = {
    "type": "string",
    "minLength": 1,
    "maxLength": 128,
    "pattern": REFERENCE_ID_PATTERN,
}
GENERATION_DRAFT_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "answer": {"type": "string", "minLength": 1},
        "response_language": {"type": "string", "enum": ["fr", "en"]},
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "claim_id": dict(REFERENCE_ID_SCHEMA),
                    "claim_type": {
                        "type": "string",
                        "enum": [
                            "published_fact",
                            "calculated_metric",
                            "analytical_finding",
                            "interpretation",
                            "hypothesis",
                            "limitation",
                        ],
                    },
                    "content": {"type": "string", "minLength": 1},
                    "evidence_ids": {
                        "type": "array",
                        "minItems": 1,
                        "items": dict(REFERENCE_ID_SCHEMA),
                    },
                    "value_reference_ids": {
                        "type": "array",
                        "items": dict(REFERENCE_ID_SCHEMA),
                    },
                    "metric_reference_id": {"anyOf": [dict(REFERENCE_ID_SCHEMA), {"type": "null"}]},
                },
                "required": [
                    "claim_id",
                    "claim_type",
                    "content",
                    "evidence_ids",
                    "value_reference_ids",
                    "metric_reference_id",
                ],
                "additionalProperties": False,
            },
        },
        "uncertainties": {"type": "array", "items": dict(REFERENCE_ID_SCHEMA)},
        "contradictions": {"type": "array", "items": dict(REFERENCE_ID_SCHEMA)},
        "limitations": {"type": "array", "items": dict(REFERENCE_ID_SCHEMA)},
        "abstention_reason": {"type": "string"},
    },
    "required": [
        "answer",
        "response_language",
        "claims",
        "uncertainties",
        "contradictions",
        "limitations",
        "abstention_reason",
    ],
    "additionalProperties": False,
}

_AUTHORIZATION_LIST_FIELDS = (
    "authorized_evidence",
    "authorized_values",
    "metric_reference_ids",
    "allowed_nonfinancial_numbers",
    "missing_information_ids",
    "contradiction_ids",
)


class DraftParseError(ValueError):
    """Safe parser diagnostic that retains only an error code and field name."""

    def __init__(self, code: str, field_name: str = "") -> None:
        self.code = code
        self.field_name = field_name
        super().__init__(code)


def serialize_financial_context(context: FinancialContext) -> dict[str, object]:
    """Serialize only the authorized context, preserving empty authorization lists."""
    source_payload: dict[str, object] = {
        "request_id": context.request_id,
        "question": context.original_question,
        "question_language": context.question_language,
        "response_language": context.response_language,
        "document_languages": [
            {"document_id": item.document_id, "language": item.language} for item in context.document_languages
        ],
        "evidence_languages": [
            {"evidence_id": item.evidence_id, "language": item.language} for item in context.evidence_languages
        ],
        "question_category": context.question_category,
        "answerability_status": context.answerability_status,
        "authorized_evidence": [
            _evidence_payload(
                {
                    "evidence_id": item.evidence_id,
                    "kind": item.evidence_kind,
                    "source_text_untrusted": item.source_text,
                    "untrusted_content": item.untrusted_content,
                    "language": item.language,
                    "epistemic_status": item.epistemic_status,
                    "fiscal_year": item.fiscal_year,
                    "verification_status": item.verification_status,
                    "reservations": item.reservations,
                }
            )
            for item in context.evidence_references
        ],
        "authorized_values": [
            _omit_empty(
                {
                    "value_ref": item.value_ref,
                    "token": f"[[VALUE:{item.value_ref}]]",
                    "evidence_id": item.evidence_id,
                    "value_kind": item.value_kind,
                    "fiscal_year": item.fiscal_year,
                    "period_role": item.period_role,
                    "epistemic_status": item.epistemic_status,
                    "condition_status": item.condition_status,
                    "metric_code": item.metric_code,
                }
            )
            for item in context.value_references
        ],
        "metric_reference_ids": context.metric_reference_ids,
        "allowed_nonfinancial_numbers": [
            {"value": item.value, "kind": item.kind} for item in context.allowed_nonfinancial_numbers
        ],
        "missing_information_ids": context.missing_information_ids,
        "contradiction_ids": context.contradiction_ids,
        "abstention_reason": context.abstention_reason,
        "answerability_explanation": context.answerability_explanation,
        "non_asserted_claims": context.non_asserted_claims,
        "sensitivity_flags": context.sensitivity_flags,
        "epistemic_summary": context.epistemic_summary,
        "excluded_evidence_ids": context.excluded_evidence_ids,
        "coverage_warnings": context.coverage_warnings,
    }
    payload = _omit_empty(source_payload)
    for field_name in _AUTHORIZATION_LIST_FIELDS:
        payload[field_name] = source_payload[field_name]
    return payload


def parse_generation_draft(raw_content: str) -> GenerationDraft:
    """Parse the common provider contract before context-specific authorization checks."""
    try:
        payload = json.loads(raw_content)
    except (json.JSONDecodeError, TypeError):
        raise DraftParseError("draft_json_invalid") from None
    if not isinstance(payload, dict):
        raise DraftParseError("draft_field_type_invalid", "draft")
    expected_fields = {
        "answer",
        "response_language",
        "claims",
        "uncertainties",
        "contradictions",
        "limitations",
        "abstention_reason",
    }
    if set(payload) - expected_fields:
        raise DraftParseError("draft_field_unknown", "draft")
    missing = expected_fields - set(payload)
    if missing:
        raise DraftParseError("draft_required_field_missing", sorted(missing)[0])

    for field_name in ("answer", "response_language", "abstention_reason"):
        if not isinstance(payload[field_name], str):
            raise DraftParseError("draft_field_type_invalid", field_name)
    if not payload["answer"].strip():
        raise DraftParseError("draft_required_field_missing", "answer")
    if payload["response_language"] not in ("fr", "en"):
        raise DraftParseError("draft_field_value_invalid", "response_language")
    if not isinstance(payload["claims"], list):
        raise DraftParseError("draft_field_type_invalid", "claims")
    claims = tuple(_parse_claim(item) for item in payload["claims"])
    for field_name in ("uncertainties", "contradictions", "limitations"):
        values = payload[field_name]
        if not isinstance(values, list):
            raise DraftParseError("draft_field_type_invalid", field_name)
        for value in values:
            _validate_reference_id(value, field_name)
    try:
        return GenerationDraft(
            answer=payload["answer"],
            response_language=payload["response_language"],  # type: ignore[arg-type]
            claims=claims,
            uncertainties=tuple(payload["uncertainties"]),
            contradictions=tuple(payload["contradictions"]),
            limitations=tuple(payload["limitations"]),
            abstention_reason=payload["abstention_reason"],
        )
    except (TypeError, ValueError):
        raise DraftParseError("draft_field_value_invalid", "claims") from None


def _parse_claim(payload: object) -> GeneratedClaim:
    if not isinstance(payload, dict):
        raise DraftParseError("draft_field_type_invalid", "claims")
    allowed_fields = {
        "claim_id",
        "claim_type",
        "content",
        "evidence_ids",
        "value_reference_ids",
        "metric_reference_id",
    }
    if set(payload) - allowed_fields:
        raise DraftParseError("draft_field_unknown", "claims")
    missing = allowed_fields - set(payload)
    if missing:
        field_name = sorted(missing)[0]
        if field_name == "evidence_ids":
            raise DraftParseError("claim_evidence_missing", field_name)
        raise DraftParseError("draft_required_field_missing", field_name)
    for field_name in ("claim_id", "claim_type", "content"):
        if not isinstance(payload[field_name], str):
            raise DraftParseError("draft_field_type_invalid", field_name)
    if payload["claim_type"] not in {
        "published_fact",
        "calculated_metric",
        "analytical_finding",
        "interpretation",
        "hypothesis",
        "limitation",
    }:
        raise DraftParseError("claim_type_invalid", "claim_type")
    if not payload["content"].strip():
        raise DraftParseError("draft_required_field_missing", "content")
    evidence_ids = payload["evidence_ids"]
    value_reference_ids = payload["value_reference_ids"]
    if not isinstance(evidence_ids, list):
        raise DraftParseError("draft_field_type_invalid", "evidence_ids")
    if not evidence_ids:
        raise DraftParseError("claim_evidence_missing", "evidence_ids")
    if not isinstance(value_reference_ids, list):
        raise DraftParseError("draft_field_type_invalid", "value_reference_ids")
    for reference_id in evidence_ids:
        _validate_reference_id(reference_id, "evidence_ids")
    for reference_id in value_reference_ids:
        _validate_reference_id(reference_id, "value_reference_ids")
    _validate_reference_id(payload["claim_id"], "claim_id")
    metric_reference_id = payload["metric_reference_id"]
    if metric_reference_id is not None:
        _validate_reference_id(metric_reference_id, "metric_reference_id")
    if payload["claim_type"] == "calculated_metric" and metric_reference_id is None:
        raise DraftParseError("claim_metric_reference_missing", "metric_reference_id")
    return GeneratedClaim(
        claim_id=payload["claim_id"],
        claim_type=payload["claim_type"],  # type: ignore[arg-type]
        content=payload["content"],
        evidence_ids=tuple(evidence_ids),
        value_reference_ids=tuple(value_reference_ids),
        metric_reference_id=metric_reference_id,
    )


def _validate_reference_id(value: object, field_name: str) -> None:
    if not isinstance(value, str):
        raise DraftParseError("draft_field_type_invalid", field_name)
    if not re.fullmatch(REFERENCE_ID_PATTERN, value):
        raise DraftParseError("reference_id_invalid", field_name)


def _evidence_payload(payload: dict[str, object]) -> dict[str, object]:
    result = _omit_empty(payload)
    result["reservations"] = payload["reservations"]
    return result


def _omit_empty(payload: dict[str, object]) -> dict[str, object]:
    return {
        key: value
        for key, value in payload.items()
        if value is not None and value != "" and value != () and value != []
    }
