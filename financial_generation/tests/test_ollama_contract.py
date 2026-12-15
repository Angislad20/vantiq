"""Contract and diagnostic regression tests for the Ollama integration."""

from __future__ import annotations

import json
import logging
import time

import pytest

from financial_generation.benchmark import build_synthetic_package
from financial_generation.benchmark_ollama import CSV_FIELDS, FIXTURE_PATH, _summarize
from financial_generation.context_builder import ContextBuilder
from financial_generation.contracts import (
    DocumentLanguage,
    EvidenceLanguage,
    EvidenceReference,
    FinancialContext,
    ProviderConfig,
)
from financial_generation.ollama_provider import _GENERATION_DRAFT_SCHEMA
from financial_generation.orchestrator import GenerationOrchestrator
from financial_generation.pipeline import FinancialGenerationPipeline
from financial_generation.prompt_manager import PromptManager
from financial_generation.provider import ProviderCallError
from financial_generation.registry import ProviderRegistry
from financial_generation.tests.test_ollama_provider import _context, _draft_json, _ollama_result, _provider, _request
from financial_qa.evidence_models import QTYPE_FINANCIAL_METRIC


def _context_with_gap_and_contradiction() -> FinancialContext:
    evidence = (
        EvidenceReference("EV-1", "published_fact", "Source fact.", "fr", "confirmed", "DOC-1"),
        EvidenceReference("GAP-1", "missing_information", "Missing data.", "fr", "absent_from_corpus"),
        EvidenceReference("CONTR-1", "contradiction", "Unresolved sources.", "fr", "contradictory"),
    )
    return FinancialContext(
        request_id="REQ-REFS",
        original_question="Question financière ?",
        question_language="fr",
        document_languages=(DocumentLanguage("DOC-1", "fr"),),
        evidence_languages=tuple(EvidenceLanguage(item.evidence_id, "fr") for item in evidence),
        response_language="fr",
        question_category=QTYPE_FINANCIAL_METRIC,
        answerability_status="fully_answerable",
        evidence_references=evidence,
        missing_information_ids=("GAP-1",),
        contradiction_ids=("CONTR-1",),
    )


def _provider_for_payload(payload: dict[str, object], *, context: FinancialContext | None = None):
    content = json.dumps(payload)
    return _provider(lambda *_args: _ollama_result(content)), _request(context)


@pytest.mark.parametrize(
    ("mutate", "error_code", "field_name"),
    [
        (lambda draft: draft["claims"][0].update(evidence_ids=[]), "claim_evidence_missing", "evidence_ids"),
        (lambda draft: draft["claims"][0].update(evidence_ids=["EV 1"]), "reference_id_invalid", "evidence_ids"),
        (lambda draft: draft["claims"][0].update(claim_type="not_a_claim_type"), "claim_type_invalid", "claim_type"),
        (lambda draft: draft.update(uncertainties="GAP-1"), "draft_field_type_invalid", "uncertainties"),
        (lambda draft: draft.update(uncertainties=[7]), "draft_field_type_invalid", "uncertainties"),
        (
            lambda draft: draft["claims"][0].update(claim_type="calculated_metric", metric_reference_id=None),
            "claim_metric_reference_missing",
            "metric_reference_id",
        ),
        (lambda draft: draft.update(contradictions=["free text !"]), "reference_id_invalid", "contradictions"),
        (lambda draft: draft.update(limitations=["free text !"]), "reference_id_invalid", "limitations"),
    ],
)
def test_ollama_parser_returns_field_scoped_contract_diagnostics(mutate, error_code, field_name) -> None:
    payload = json.loads(_draft_json())
    mutate(payload)
    provider, request = _provider_for_payload(payload)
    with pytest.raises(ProviderCallError) as error:
        provider.generate(request)
    assert error.value.error_code == error_code
    assert error.value.field_name == field_name
    assert "EV 1" not in str(error.value)
    assert error.value.response_count == 1
    assert error.value.rejected_response_count == 1
    if error_code == "reference_id_invalid":
        assert error.value.rejection_category == "malformed_id"
        assert error.value.failure_stage == "draft_parse"


@pytest.mark.parametrize(
    ("field_name", "unknown_id"),
    [("contradictions", "CONTR-UNKNOWN"), ("limitations", "LIMIT-UNKNOWN")],
)
def test_unknown_contradiction_or_limitation_reference_is_rejected_against_context(field_name, unknown_id) -> None:
    context = _context_with_gap_and_contradiction()
    payload = json.loads(_draft_json())
    payload[field_name] = [unknown_id]
    provider, request = _provider_for_payload(payload, context=context)
    registry = ProviderRegistry()
    registry.register(provider)
    outcome = GenerationOrchestrator(registry).generate(
        context,
        provider_config=ProviderConfig(provider_id="ollama", model_id="qwen3:4b"),
        system_instructions="test instructions",
    )
    assert outcome.status == "invalid_response"
    assert outcome.error_code == "reference_id_invalid"
    assert outcome.error_field == field_name
    assert outcome.rejection_category == "reference_unknown"
    assert unknown_id not in outcome.error_code


def test_known_evidence_id_used_in_uncertainties_is_diagnosed_as_wrong_field() -> None:
    context = _context_with_gap_and_contradiction()
    payload = json.loads(_draft_json())
    payload["uncertainties"] = ["EV-1"]
    provider, _request_unused = _provider_for_payload(payload, context=context)
    registry = ProviderRegistry()
    registry.register(provider)
    outcome = GenerationOrchestrator(registry).generate(
        context,
        provider_config=ProviderConfig(provider_id="ollama", model_id="qwen3:4b"),
        system_instructions="test instructions",
    )
    assert outcome.error_code == "reference_id_invalid"
    assert outcome.error_field == "uncertainties"
    assert outcome.rejection_category == "reference_wrong_field"


def test_known_value_id_used_as_evidence_is_diagnosed_as_wrong_field() -> None:
    from financial_generation.contracts import FinancialValueReference

    original = _context_with_gap_and_contradiction()
    value = FinancialValueReference(
        value_ref="VAL-1",
        evidence_id="EV-1",
        value_kind="amount",
        exact_value="123",
        currency="XOF",
        epistemic_status="confirmed",
    )
    context = FinancialContext(
        request_id=original.request_id,
        original_question=original.original_question,
        question_language=original.question_language,
        document_languages=original.document_languages,
        evidence_languages=original.evidence_languages,
        response_language=original.response_language,
        question_category=original.question_category,
        answerability_status=original.answerability_status,
        evidence_references=original.evidence_references,
        value_references=(value,),
        missing_information_ids=original.missing_information_ids,
        contradiction_ids=original.contradiction_ids,
    )
    payload = json.loads(_draft_json("VAL-1"))
    provider, _request_unused = _provider_for_payload(payload, context=context)
    registry = ProviderRegistry()
    registry.register(provider)
    outcome = GenerationOrchestrator(registry).generate(
        context,
        provider_config=ProviderConfig(provider_id="ollama", model_id="qwen3:4b"),
        system_instructions="test instructions",
    )
    assert outcome.error_code == "reference_id_invalid"
    assert outcome.error_field == "evidence_ids"
    assert outcome.rejection_category == "reference_wrong_field"


@pytest.mark.parametrize(
    ("metric_id", "expected_category"),
    [("MET-UNKNOWN", "reference_unknown"), ("EV-1", "reference_wrong_field")],
)
def test_metric_reference_diagnostics_distinguish_unknown_from_wrong_field(
    metric_id: str, expected_category: str
) -> None:
    context = _context()
    payload = json.loads(_draft_json())
    payload["claims"][0]["metric_reference_id"] = metric_id
    provider, _request_unused = _provider_for_payload(payload, context=context)
    registry = ProviderRegistry()
    registry.register(provider)
    outcome = GenerationOrchestrator(registry).generate(
        context,
        provider_config=ProviderConfig(provider_id="ollama", model_id="qwen3:4b"),
        system_instructions="test instructions",
    )
    assert outcome.error_field == "metric_reference_id"
    assert outcome.rejection_category == expected_category


@pytest.mark.parametrize("language", ["fr", "en"])
def test_valid_generation_draft_contract_in_french_and_english(language: str) -> None:
    context = _context(response_language=language)
    provider = _provider(lambda *_args: _ollama_result(_draft_json(language=language)))
    response = provider.generate(_request(context))
    assert response.draft.response_language == language
    assert response.draft.claims[0].evidence_ids == ("EV-1",)


def test_unknown_gap_reference_is_rejected_with_reference_diagnostic() -> None:
    context = _context_with_gap_and_contradiction()
    payload = json.loads(_draft_json())
    payload["uncertainties"] = ["GAP-UNKNOWN"]
    provider, _request_unused = _provider_for_payload(payload, context=context)
    registry = ProviderRegistry()
    registry.register(provider)
    outcome = GenerationOrchestrator(registry).generate(
        context,
        provider_config=ProviderConfig(provider_id="ollama", model_id="qwen3:4b"),
        system_instructions="test instructions",
    )
    assert outcome.error_code == "reference_id_invalid"
    assert outcome.error_field == "uncertainties"


def test_diagnostic_logs_never_include_prompt_or_raw_model_content(caplog) -> None:
    context = _context()
    raw_model_text = "PRIVATE_RAW_RESPONSE_CUST_88421"
    private_prompt = "PRIVATE_SYSTEM_PROMPT_99173"
    provider = _provider(lambda *_args: _ollama_result(raw_model_text))
    registry = ProviderRegistry()
    registry.register(provider)
    caplog.set_level(logging.INFO, logger="financial_generation")
    outcome = GenerationOrchestrator(registry).generate(
        context,
        provider_config=ProviderConfig(provider_id="ollama", model_id="qwen3:4b"),
        system_instructions=private_prompt,
    )
    assert outcome.status == "provider_error"
    assert outcome.error_code == "draft_json_invalid"
    assert outcome.error_field == ""
    diagnostics = [
        record.generation_diagnostic
        for record in caplog.records
        if hasattr(record, "generation_diagnostic")
    ]
    assert diagnostics[0]["error_code"] == "draft_json_invalid"
    assert diagnostics[0]["field_name"] == ""
    assert diagnostics[0]["failure_stage"] == "draft_parse"
    assert diagnostics[0]["rejection_category"] == "invalid_draft_json"
    assert "PRIVATE_RAW_RESPONSE" not in caplog.text
    assert "PRIVATE_SYSTEM_PROMPT" not in caplog.text
    assert outcome.provider_attempt_count == 1
    assert outcome.provider_response_count == 1
    assert outcome.rejected_response_count == 1
    assert outcome.provider_elapsed_ms is not None and outcome.provider_elapsed_ms > 0


def test_provider_diagnostic_category_is_not_exposed_as_user_response() -> None:
    fixture = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    scenario = next(item for item in fixture["scenarios"] if item["id"] == "B01-FACT")
    package = build_synthetic_package(scenario)
    registry = ProviderRegistry()
    registry.register(_provider(lambda *_args: _ollama_result("SENSITIVE_RAW_OUTPUT")))
    pipeline = FinancialGenerationPipeline(
        context_builder=ContextBuilder(),
        prompt_manager=PromptManager(),
        registry=registry,
    )
    result = pipeline.generate(
        package,
        response_language="fr",
        provider_config=ProviderConfig(provider_id="ollama", model_id="qwen3:4b"),
    )
    assert result.generation_outcome is not None
    assert result.generation_outcome.error_code == "draft_json_invalid"
    assert result.generation_outcome.rejection_category == "invalid_draft_json"
    assert result.final_answer is not None
    assert result.final_answer.error_codes == ("GENERATION_BLOCKED",)
    assert result.final_answer.text == ""


def test_failed_provider_call_records_positive_elapsed_time_without_claiming_response() -> None:
    def timeout_transport(*_args):
        time.sleep(0.002)
        raise TimeoutError

    with pytest.raises(ProviderCallError) as error:
        _provider(timeout_transport).generate(_request())
    assert error.value.error_code == "timeout"
    assert error.value.duration_ms is not None and error.value.duration_ms > 0
    assert error.value.attempt_count == 1
    assert error.value.response_count == 0
    assert error.value.rejected_response_count == 0


def test_not_answerable_still_abstains_without_calling_provider() -> None:
    context = _context(answerability="not_answerable")
    outcome = GenerationOrchestrator(ProviderRegistry()).generate(context)
    assert outcome.status == "abstained"
    assert outcome.provider_attempt_count == 0
    assert outcome.provider_response_count == 0
    assert outcome.rejected_response_count == 0


def test_ollama_benchmark_counters_separate_attempts_responses_and_positive_latencies() -> None:
    rows: list[dict[str, object]] = [
        {
            "generation_status": "generated",
            "final_status": "rendered",
            "error_code": "",
            "provider_attempt_count": 2,
            "provider_response_count": 2,
            "valid_response_count": 1,
            "rejected_response_count": 1,
            "provider_error_count": 0,
            "abstention_count": 0,
            "rendered_generation_count": 1,
            "provider_elapsed_ms": 20.0,
            "failure_stage": "generation_validation",
            "rejection_category": "accepted",
        },
        {
            "generation_status": "provider_error",
            "final_status": "blocked",
            "error_code": "context_exceeds_configured_window",
            "provider_attempt_count": 0,
            "provider_response_count": 0,
            "valid_response_count": 0,
            "rejected_response_count": 0,
            "provider_error_count": 1,
            "abstention_count": 0,
            "rendered_generation_count": 0,
            "provider_elapsed_ms": 0.0,
        },
        {
            "generation_status": "provider_error",
            "final_status": "blocked",
            "error_code": "timeout",
            "provider_attempt_count": 2,
            "provider_response_count": 1,
            "valid_response_count": 0,
            "rejected_response_count": 1,
            "provider_error_count": 1,
            "abstention_count": 0,
            "rendered_generation_count": 0,
            "provider_elapsed_ms": 7.0,
        },
        {
            "generation_status": "abstained",
            "final_status": "abstained",
            "error_code": "",
            "provider_attempt_count": 0,
            "provider_response_count": 0,
            "valid_response_count": 0,
            "rejected_response_count": 0,
            "provider_error_count": 0,
            "abstention_count": 1,
            "rendered_generation_count": 0,
            "provider_elapsed_ms": None,
        },
    ]
    summary = _summarize(rows, {"name": "local-test"}, "Ollama test")
    assert summary["provider_attempt_count"] == 4
    assert summary["provider_response_count"] == 3
    assert summary["valid_response_count"] == 1
    assert summary["rejected_response_count"] == 2
    assert summary["provider_error_count"] == 2
    assert summary["abstention_count"] == 1
    assert summary["rendered_generation_count"] == 1
    assert summary["context_window_error_count"] == 1
    assert summary["metrics"]["successful_provider_calls_with_positive_latency"] == 1
    assert summary["metrics"]["mean_successful_provider_elapsed_ms"] == 20.0
    assert summary["metrics"]["failed_provider_calls_with_positive_latency"] == 1
    assert summary["metrics"]["mean_failed_provider_elapsed_ms"] == 7.0
    assert summary["csv_schema_version"] == 2
    assert summary["failure_stage_counts"] == {"generation_validation": 1}
    assert summary["rejection_category_counts"] == {"accepted": 1}
    assert {
        "failure_stage",
        "rejection_category",
        "error_field",
        "done_reason",
        "input_tokens",
        "output_tokens",
    }.issubset(CSV_FIELDS)
    assert {"error_code", "input_tokens", "output_tokens", "provider_elapsed_ms"}.issubset(CSV_FIELDS)


@pytest.mark.parametrize("language", ["fr", "en"])
def test_prompt_manager_selects_versioned_contract_aligned_prompt(language: str) -> None:
    prompt = PromptManager().for_context(_context(response_language=language))
    assert prompt.version == "2.1.0"
    assert "uncertainties" in prompt.system_instructions
    assert "IDs" in prompt.system_instructions or "IDs only" in prompt.system_instructions
    assert "[[VALUE:<value_ref>]]" in prompt.system_instructions
    assert "[]" in prompt.system_instructions
    for field_name in (
        "authorized_evidence",
        "authorized_values",
        "metric_reference_ids",
        "allowed_nonfinancial_numbers",
        "missing_information_ids",
        "contradiction_ids",
    ):
        assert field_name in prompt.system_instructions
    absent_list_rule = "Treat a missing authorization list as `[]` too." if language == "en" else "absente"
    assert absent_list_rule in prompt.system_instructions


def test_ollama_schema_matches_reference_and_claim_contract_constraints() -> None:
    properties = _GENERATION_DRAFT_SCHEMA["properties"]
    assert isinstance(properties, dict)
    pattern = properties["contradictions"]["items"]["pattern"]
    assert pattern == r"^[A-Za-z][A-Za-z0-9_.:-]{0,127}$"
    claim_schema = properties["claims"]["items"]
    assert claim_schema["properties"]["evidence_ids"]["minItems"] == 1
    assert claim_schema["additionalProperties"] is False
    assert _GENERATION_DRAFT_SCHEMA["additionalProperties"] is False
