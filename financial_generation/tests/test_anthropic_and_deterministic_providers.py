"""Tests des providers Anthropic (transport simulé) et Deterministic."""

from __future__ import annotations

import json
from typing import Any

import pytest

from financial_generation.anthropic_provider import AnthropicProvider, AnthropicSettings
from financial_generation.benchmark import build_synthetic_package
from financial_generation.configuration import (
    configure_provider_registry_from_env,
    list_supported_providers,
)
from financial_generation.contracts import (
    AllowedNumericLiteral,
    DocumentLanguage,
    EvidenceLanguage,
    EvidenceReference,
    FinancialContext,
    FinancialValueReference,
    ProviderConfig,
    ProviderRequest,
)
from financial_generation.deterministic_provider import DeterministicProvider
from financial_generation.deterministic_renderer import DeterministicRenderer
from financial_generation.orchestrator import GenerationOrchestrator
from financial_generation.output_validator import OutputValidator
from financial_generation.provider import ProviderCallError
from financial_generation.provider_payload import GENERATION_DRAFT_SCHEMA
from financial_generation.registry import ProviderRegistry
from financial_generation.tests.test_context_generation import _scenario
from financial_qa.evidence_models import QTYPE_FINANCIAL_METRIC


def _sample_context(*, response_language: str = "fr") -> FinancialContext:
    evidence = EvidenceReference(
        evidence_id="OBS-1",
        evidence_kind="published_fact",
        source_text="FILTISAC: chiffre d'affaires publié [[VALUE:VALUE-1]]",
        language="fr",
        epistemic_status="confirmed",
        document_id="DOC-1",
        document_name="public-report.pdf",
        page_number=4,
        fiscal_year=2024,
        section="Compte de résultat",
        source_kind="financial_observation",
        source_observation_ids=("OBS-1",),
        verification_status="verified",
    )
    value = FinancialValueReference(
        value_ref="VALUE-1",
        evidence_id="OBS-1",
        exact_value="1000",
        value_kind="amount",
        currency="XOF",
        unit="XOF",
        fiscal_year=2024,
        source_observation_ids=("OBS-1",),
        verification_status="verified",
        epistemic_status="confirmed",
        source_document="public-report.pdf",
        page_number=4,
        value_origin="published_observation",
    )
    return FinancialContext(
        request_id="REQ-1",
        original_question="Quel chiffre est publié ?",
        question_language="fr",
        document_languages=(DocumentLanguage("DOC-1", "fr"),),
        evidence_languages=(EvidenceLanguage("OBS-1", "fr"),),
        response_language=response_language,  # type: ignore[arg-type]
        question_category=QTYPE_FINANCIAL_METRIC,
        answerability_status="fully_answerable",
        evidence_references=(evidence,),
        value_references=(value,),
        allowed_nonfinancial_numbers=(AllowedNumericLiteral("2024", "fiscal_year"),),
    )


def _anthropic_request() -> ProviderRequest:
    context = _sample_context()
    return ProviderRequest(
        request_id=context.request_id,
        system_instructions="Produire un brouillon JSON selon le contrat VANTIQ.",
        context=context,
        config=ProviderConfig(
            provider_id="anthropic",
            model_id="claude-sonnet-4-20250514",
            max_output_tokens=256,
            timeout_seconds=5,
        ),
    )


def test_anthropic_provider_sends_forced_tool_schema_and_parses_tool_use() -> None:
    captured: dict[str, Any] = {}

    def fake_transport(url: str, body: bytes, api_key: str, version: str, timeout: float) -> bytes:
        captured["url"] = url
        captured["body"] = json.loads(body.decode("utf-8"))
        captured["api_key"] = api_key
        captured["version"] = version
        captured["timeout"] = timeout
        return json.dumps(
            {
                "id": "msg_123",
                "stop_reason": "tool_use",
                "usage": {"input_tokens": 120, "output_tokens": 45},
                "content": [
                    {
                        "type": "tool_use",
                        "id": "toolu_1",
                        "name": "emit_generation_draft",
                        "input": {
                            "answer": "Le rapport publie [[VALUE:VALUE-1]].",
                            "response_language": "fr",
                            "claims": [
                                {
                                    "claim_id": "CLAIM-1",
                                    "claim_type": "published_fact",
                                    "content": "Le chiffre publié est [[VALUE:VALUE-1]].",
                                    "evidence_ids": ["OBS-1"],
                                    "value_reference_ids": ["VALUE-1"],
                                    "metric_reference_id": None,
                                }
                            ],
                            "uncertainties": [],
                            "contradictions": [],
                            "limitations": [],
                            "abstention_reason": "",
                        },
                    }
                ],
            }
        ).encode("utf-8")

    provider = AnthropicProvider(AnthropicSettings(api_key="sk-ant-test"), transport=fake_transport)
    response = provider.generate(_anthropic_request())

    assert captured["url"] == "https://api.anthropic.com/v1/messages"
    assert captured["api_key"] == "sk-ant-test"
    assert captured["version"] == "2023-06-01"
    assert captured["body"]["tools"][0]["input_schema"] == GENERATION_DRAFT_SCHEMA
    assert captured["body"]["tool_choice"] == {"type": "tool", "name": "emit_generation_draft"}
    assert response.provider_id == "anthropic"
    assert response.input_tokens == 120
    assert response.output_tokens == 45
    assert response.draft.claims[0].value_reference_ids == ("VALUE-1",)


def test_anthropic_provider_handles_truncation_and_refusal() -> None:
    def truncated_transport(*_args: Any) -> bytes:
        return json.dumps({"stop_reason": "max_tokens", "content": []}).encode("utf-8")

    provider = AnthropicProvider(AnthropicSettings(api_key="sk-ant-test"), transport=truncated_transport)
    with pytest.raises(ProviderCallError) as exc_info:
        provider.generate(_anthropic_request())
    assert exc_info.value.error_code == "generation_truncated"

    def refusal_transport(*_args: Any) -> bytes:
        return json.dumps({"stop_reason": "refusal", "content": []}).encode("utf-8")

    provider_refusal = AnthropicProvider(AnthropicSettings(api_key="sk-ant-test"), transport=refusal_transport)
    with pytest.raises(ProviderCallError) as exc_info_refusal:
        provider_refusal.generate(_anthropic_request())
    assert exc_info_refusal.value.error_code == "model_refusal"


def test_deterministic_provider_renders_valid_answer_in_fr_and_en() -> None:
    from financial_generation.context_builder import ContextBuilder

    package = build_synthetic_package(_scenario("B01-FACT"))
    for lang in ("fr", "en"):
        context = ContextBuilder().build(package, response_language=lang).context
        registry = ProviderRegistry()
        config = configure_provider_registry_from_env(
            registry,
            environ={"VANTIQ_LLM_PROVIDER": "deterministic"},
        )
        orchestrator = GenerationOrchestrator(registry)
        outcome = orchestrator.generate(
            context,
            provider_config=config,
            system_instructions="Synthesize strictly grounded financial claims.",
        )

        assert outcome.status == "generated"
        assert outcome.draft is not None
        validation = OutputValidator().validate(context, outcome.draft)
        assert validation.valid
        final = DeterministicRenderer().render(context, validation)
        assert final.status == "rendered"
        assert len(final.citations) >= 1


def test_configuration_switches_cleanly_between_all_supported_providers() -> None:
    assert set(list_supported_providers()) == {"fake", "deterministic", "ollama", "openai", "anthropic"}

    reg_det = ProviderRegistry()
    cfg_det = configure_provider_registry_from_env(reg_det, environ={"VANTIQ_LLM_PROVIDER": "deterministic"})
    assert cfg_det.provider_id == "deterministic"
    assert isinstance(reg_det.get("deterministic"), DeterministicProvider)

    reg_ant = ProviderRegistry()
    cfg_ant = configure_provider_registry_from_env(
        reg_ant,
        environ={
            "VANTIQ_LLM_PROVIDER": "anthropic",
            "ANTHROPIC_API_KEY": "sk-ant-test",
            "VANTIQ_ANTHROPIC_MODEL": "claude-sonnet-4-20250514",
        },
    )
    assert cfg_ant.provider_id == "anthropic"
    assert cfg_ant.model_id == "claude-sonnet-4-20250514"
    assert isinstance(reg_ant.get("anthropic"), AnthropicProvider)

    with pytest.raises(ValueError, match="ANTHROPIC_API_KEY"):
        configure_provider_registry_from_env(ProviderRegistry(), environ={"VANTIQ_LLM_PROVIDER": "anthropic"})

    # Provider registry cleanly supports switching
    assert len(list_supported_providers()) == 5
