"""Tests de l'orchestration complète sur fixtures synthétiques."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

from financial_generation.benchmark import build_synthetic_package
from financial_generation.context_builder import ContextBuilder
from financial_generation.contracts import GeneratedClaim, GenerationDraft, ProviderConfig, ProviderResponse
from financial_generation.pipeline import FinancialGenerationPipeline
from financial_generation.prompt_manager import PromptManager
from financial_generation.registry import ProviderRegistry
from financial_generation.tests.test_context_generation import _scenario
from multilingual_v1.financial_qa import MultilingualFinancialQA
from vantiq_app.service import FinancialAssistantService


class SyntheticQuestionProcessor:
    def process_question(self, question: str, *, question_id: str = "Q-ADHOC"):
        package = build_synthetic_package(_scenario("B01-FACT"))
        return replace(package, question_id=question_id, original_question=question)


class ContextDraftProvider:
    provider_id = "service_test"

    def __init__(self) -> None:
        self.calls = 0

    def generate(self, request):
        self.calls += 1
        context = request.context
        proof = context.evidence_references[0]
        value = next((item for item in context.value_references if item.evidence_id == proof.evidence_id), None)
        language = context.response_language
        content = (
            f"A published figure is available [[VALUE:{value.value_ref}]]."
            if language == "en" and value
            else f"Une valeur publiée est disponible [[VALUE:{value.value_ref}]]."
            if value
            else "A source fact is available." if language == "en" else "Un fait source est disponible."
        )
        claim = GeneratedClaim(
            claim_id="CLAIM-1",
            claim_type="published_fact",
            content=content,
            evidence_ids=(proof.evidence_id,),
            value_reference_ids=(value.value_ref,) if value else (),
        )
        draft = GenerationDraft(
            answer="raw-provider-answer-must-not-be-rendered",
            response_language=language,
            claims=(claim,),
        )
        return ProviderResponse(
            request_id=request.request_id,
            provider_id=self.provider_id,
            model_id=request.config.model_id,
            draft=draft,
            duration_ms=1,
        )


def _service(tmp_path: Path) -> tuple[FinancialAssistantService, ContextDraftProvider]:
    provider = ContextDraftProvider()
    registry = ProviderRegistry()
    registry.register(provider)
    generation = FinancialGenerationPipeline(
        context_builder=ContextBuilder(),
        prompt_manager=PromptManager(),
        registry=registry,
    )
    multilingual = MultilingualFinancialQA(
        SyntheticQuestionProcessor(),
        language_metadata_path=tmp_path / "absent-language-metadata.jsonl",
    )
    service = FinancialAssistantService(
        qa=SimpleNamespace(store=SimpleNamespace()),  # type: ignore[arg-type]
        multilingual_qa=multilingual,
        generation=generation,
        provider_config=ProviderConfig(provider_id="service_test", model_id="test-model"),
    )
    return service, provider


def test_service_runs_question_through_qa_context_provider_validation_and_rendering(tmp_path: Path) -> None:
    service, provider = _service(tmp_path)
    answer = service.ask("Quel chiffre est publié ?", response_language="fr")

    assert provider.calls == 1
    assert answer.final_answer.status == "rendered"
    assert answer.final_answer.answerability_status == "fully_answerable"
    assert answer.final_answer.request_id.startswith("REQ-")
    assert "raw-provider-answer-must-not-be-rendered" not in answer.final_answer.text
    assert len(answer.final_answer.citations) == 1
    assert answer.evidence[0].citation.evidence_id == answer.final_answer.citations[0].evidence_id
    assert "125 kFCFA" in answer.evidence[0].excerpt


def test_service_preserves_original_question_and_explicit_response_language(tmp_path: Path) -> None:
    service, _ = _service(tmp_path)
    answer = service.ask("Quel chiffre est publié ?", response_language="en")

    assert answer.original_question == "Quel chiffre est publié ?"
    assert answer.question_language == "fr"
    assert answer.response_language == "en"
    assert answer.final_answer.response_language == "en"
    assert "A published figure" in answer.final_answer.text
