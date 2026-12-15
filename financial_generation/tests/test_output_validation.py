from __future__ import annotations

import hashlib
import logging
from dataclasses import replace
from pathlib import Path

import pytest

from financial_generation import (
    CitationRenderer,
    CitationRenderingError,
    ContextBuilder,
    DeterministicRenderer,
    FakeProvider,
    FinancialGenerationPipeline,
    GeneratedClaim,
    GenerationDraft,
    OutputValidator,
    PromptManager,
    ProviderRegistry,
)
from financial_generation.benchmark import build_synthetic_package
from financial_generation.benchmark_output_validation import run_benchmark
from financial_generation.contracts import AllowedNumericLiteral, ProviderConfig, ProviderRequest, ProviderResponse


def _package(
    *,
    answerability: str = "fully_answerable",
    kind: str = "fact",
    injection: bool = False,
    include_gap: bool = False,
    include_contradiction: bool = False,
    epistemic_status: str = "confirmed",
    metric_value: str | None = None,
    value: str = "125",
    unit: str = "kFCFA",
    language: str = "fr",
):
    scenario = {
        "id": "53001-TEST",
        "kind": kind,
        "answerability": answerability,
        "question": "Quel était le chiffre d'affaires en 2024 ?",
        "question_language": "fr",
        "response_language": language,
        "source_language": "fr",
        "epistemic_status": epistemic_status,
        "value": value,
        "unit": unit,
        "injection": injection,
        "include_gap": include_gap,
        "include_contradiction": include_contradiction,
    }
    if metric_value is not None:
        scenario["metric_value"] = metric_value
        scenario["metric_unit"] = "%"
    return build_synthetic_package(scenario)


def _context(**kwargs):
    package = _package(**kwargs)
    return package, ContextBuilder().build(package, response_language=package.response_language).context


def _fact_draft(context, *, text: str | None = None, evidence_id: str | None = None) -> GenerationDraft:
    proof_id = evidence_id or next(
        item.evidence_id for item in context.evidence_references if item.evidence_kind == "published_fact"
    )
    value = next((item for item in context.value_references if item.evidence_id == proof_id), None)
    token_text = f"[[VALUE:{value.value_ref}]]" if value else ""
    content = (
        text or f"Valeur publiée : {token_text} en 2024."
        if value
        else (text or "Une observation publiée est disponible.")
    )
    claim = GeneratedClaim(
        "CLAIM-FACT",
        "published_fact",
        content,
        (proof_id,),
        (value.value_ref,) if value else (),
    )
    return GenerationDraft(
        answer=content,
        response_language=context.response_language,
        claims=(claim,),
        uncertainties=context.missing_information_ids,
        contradictions=context.contradiction_ids,
    )


def _pipeline(package, draft: GenerationDraft, *, errors=None, logger=None):
    registry = ProviderRegistry()
    provider = FakeProvider(responses={package.question_id: draft}, errors=errors)
    registry.register(provider)
    return (
        FinancialGenerationPipeline(
            context_builder=ContextBuilder(),
            prompt_manager=PromptManager(),
            registry=registry,
            logger=logger,
        ),
        provider,
    )


class _ExternalStyleProvider:
    """Minimal structural provider used to verify that the pipeline has no vendor gate."""

    provider_id = "external_test"

    def __init__(self, draft: GenerationDraft) -> None:
        self.draft = draft
        self.call_count = 0

    def generate(self, request: ProviderRequest) -> ProviderResponse:
        self.call_count += 1
        return ProviderResponse(
            request_id=request.request_id,
            provider_id=self.provider_id,
            model_id=request.config.model_id,
            draft=self.draft,
        )


def test_pipeline_renders_only_validated_claims_and_uses_exact_authorized_value() -> None:
    package, context = _context()
    draft = _fact_draft(context)
    pipeline, provider = _pipeline(package, draft)

    result = pipeline.generate(package)

    assert provider.call_count == 1
    assert result.status == "generated"
    assert result.validation_result is not None
    assert result.validation_result.status == "valid_with_warnings"
    assert result.final_answer is not None and result.final_answer.status == "rendered"
    value = context.value_references[0]
    assert value.exact_value + " " + value.unit in result.final_answer.text
    assert "[1]" in result.final_answer.text
    assert "synthetic/fr_financial_statement.pdf" in result.final_answer.text
    assert result.final_answer.semantic_review_required


def test_pipeline_accepts_any_registered_provider_implementing_the_protocol() -> None:
    package, context = _context()
    provider = _ExternalStyleProvider(_fact_draft(context))
    registry = ProviderRegistry()
    registry.register(provider)
    pipeline = FinancialGenerationPipeline(
        context_builder=ContextBuilder(),
        prompt_manager=PromptManager(),
        registry=registry,
    )

    result = pipeline.generate(
        package,
        provider_config=ProviderConfig(provider_id=provider.provider_id, model_id="hosted-model-test"),
    )

    assert provider.call_count == 1
    assert result.status == "generated"
    assert result.final_answer is not None and result.final_answer.status == "rendered"


@pytest.mark.parametrize("raw_value", ["-125", "0"])
def test_deterministic_renderer_preserves_negative_and_explicit_zero(raw_value: str) -> None:
    package, context = _context(value=raw_value)
    pipeline, _ = _pipeline(package, _fact_draft(context))

    result = pipeline.generate(package)

    assert result.final_answer is not None and result.final_answer.status == "rendered"
    exact = next(item.exact_value for item in context.value_references if item.value_origin == "published_observation")
    assert exact == raw_value
    assert f"{raw_value} kFCFA" in result.final_answer.text


def test_blank_financial_cell_is_not_rendered_as_zero() -> None:
    package, context = _context(value="")

    assert context.value_references == ()
    assert all(item.exact_value != "0" for item in context.value_references)


def test_allowed_fiscal_year_cannot_be_reused_as_an_unlinked_financial_amount() -> None:
    _, context = _context()
    proof_id = next(item.evidence_id for item in context.evidence_references if item.evidence_kind == "published_fact")
    claim = GeneratedClaim(
        "CLAIM-YEAR-AS-AMOUNT",
        "published_fact",
        "Le chiffre d'affaires était 2024.",
        (proof_id,),
    )
    result = OutputValidator().validate(context, GenerationDraft(claim.content, "fr", (claim,)))

    assert "UNAUTHORIZED_NUMERIC_OR_VALUE_TOKEN" in {issue.code for issue in result.errors}


@pytest.mark.parametrize(
    ("text", "expected_code"),
    [
        ("Montant -[[VALUE:VAL-OBS-0001-AMOUNT]]", "VALUE_SIGN_CHANGED"),
        ("Montant USD [[VALUE:VAL-OBS-0001-AMOUNT]]", "VALUE_UNIT_OR_CURRENCY_CHANGED"),
        ("Montant FCFA [[VALUE:VAL-OBS-0001-AMOUNT]]", "VALUE_UNIT_OR_CURRENCY_CHANGED"),
        ("Montant 987654321 FCFA.", "UNAUTHORIZED_NUMERIC_OR_VALUE_TOKEN"),
    ],
)
def test_value_sign_unit_period_and_free_number_attacks_are_rejected(text: str, expected_code: str) -> None:
    _, context = _context()
    actual_value = context.value_references[0]
    content = text.replace("VAL-OBS-0001-AMOUNT", actual_value.value_ref)
    draft = _fact_draft(context, text=content)

    result = OutputValidator().validate(context, draft)

    assert not result.valid
    assert expected_code in {issue.code for issue in result.errors}


def test_claim_period_is_checked_against_its_linked_evidence() -> None:
    _, context = _context()
    draft = _fact_draft(context, text=f"Valeur [[VALUE:{context.value_references[0].value_ref}]] en 2023.")
    extended = replace(
        context,
        allowed_nonfinancial_numbers=(
            *context.allowed_nonfinancial_numbers,
            AllowedNumericLiteral("2023", "fiscal_year"),
        ),
    )

    result = OutputValidator().validate(extended, draft)

    assert "CLAIM_PERIOD_MISMATCH" in {issue.code for issue in result.errors}


def test_unknown_evidence_and_unknown_values_are_rejected_against_real_context_objects() -> None:
    _, context = _context()
    unknown_evidence = GeneratedClaim("CLAIM-UNKNOWN", "published_fact", "Claim.", ("OBS-UNKNOWN",))
    draft = GenerationDraft("Claim.", "fr", (unknown_evidence,))
    result = OutputValidator().validate(context, draft)
    assert result.status == "invalid"
    assert "UNKNOWN_EVIDENCE_ID" in {issue.code for issue in result.errors}

    value = context.value_references[0]
    proof_id = value.evidence_id
    unknown_value = GeneratedClaim(
        "CLAIM-VALUE",
        "published_fact",
        "Valeur [[VALUE:VAL-UNKNOWN]].",
        (proof_id,),
        ("VAL-UNKNOWN",),
    )
    result = OutputValidator().validate(context, GenerationDraft(unknown_value.content, "fr", (unknown_value,)))
    assert "UNKNOWN_VALUE_REFERENCE" in {issue.code for issue in result.errors}


def test_all_rejected_claims_produce_no_fallback_answer() -> None:
    _, context = _context()
    bad = GeneratedClaim("CLAIM-ALL-BAD", "published_fact", "A fact.", ("OBS-UNKNOWN",))
    validation = OutputValidator().validate(context, GenerationDraft("A fact.", "fr", (bad,)))

    final = DeterministicRenderer().render(context, validation)

    assert validation.status == "invalid"
    assert final.status == "blocked"
    assert final.text == ""
    assert "NO_VALID_CLAIMS" in final.error_codes


def test_contradictions_and_gaps_cannot_be_omitted() -> None:
    _, context = _context(answerability="partially_answerable", include_gap=True, include_contradiction=True)
    claim = _fact_draft(context).claims[0]
    draft = GenerationDraft("Value.", "fr", (claim,))

    result = OutputValidator().validate(context, draft)

    assert result.status == "blocked"
    assert {"GAP_OMITTED", "CONTRADICTION_OMITTED"}.issubset({issue.code for issue in result.errors})


def test_conditional_and_contradictory_sources_cannot_be_confirmed_facts() -> None:
    _, conditional = _context(epistemic_status="conditional")
    conditional_result = OutputValidator().validate(conditional, _fact_draft(conditional))
    assert "PUBLISHED_FACT_NONCONFIRMED_SOURCE" in {issue.code for issue in conditional_result.errors}

    _, conflicted = _context(answerability="partially_answerable", include_contradiction=True)
    contradiction_id = conflicted.contradiction_ids[0]
    claim = GeneratedClaim("CLAIM-CONTR", "published_fact", "Valeur confirmée.", (contradiction_id,))
    draft = GenerationDraft("Valeur confirmée.", "fr", (claim,), contradictions=conflicted.contradiction_ids)
    result = OutputValidator().validate(conflicted, draft)
    assert "PUBLISHED_FACT_WITHOUT_PRIMARY_SOURCE" in {issue.code for issue in result.errors}


def test_analytical_findings_are_not_published_facts_and_hypotheses_are_labeled() -> None:
    _, context = _context(kind="unsupported_interpretation", answerability="partially_answerable", include_gap=True)
    finding = next(item for item in context.evidence_references if item.evidence_kind == "analytical_finding")
    mislabeled = GeneratedClaim("CLAIM-MISLABEL", "published_fact", "Finding.", (finding.evidence_id,))
    draft = GenerationDraft("Finding.", "fr", (mislabeled,), uncertainties=context.missing_information_ids)
    result = OutputValidator().validate(context, draft)
    assert "PUBLISHED_FACT_WITHOUT_PRIMARY_SOURCE" in {issue.code for issue in result.errors}

    _, fact_context = _context()
    evidence_id = next(
        item.evidence_id for item in fact_context.evidence_references if item.evidence_kind == "published_fact"
    )
    hypothesis = GeneratedClaim("CLAIM-HYP", "hypothesis", "Peut-être une hypothèse.", (evidence_id,))
    hypothesis_draft = GenerationDraft(hypothesis.content, "fr", (hypothesis,))
    validation = OutputValidator().validate(fact_context, hypothesis_draft)
    final = DeterministicRenderer().render(fact_context, validation)
    assert final.status == "rendered"
    assert "Hypothèse · à confirmer" in final.text
    assert final.semantic_review_required


def test_interpretation_is_accepted_with_explicit_semantic_review_warning() -> None:
    _, context = _context()
    evidence_id = next(
        item.evidence_id for item in context.evidence_references if item.evidence_kind == "published_fact"
    )
    claim = GeneratedClaim("CLAIM-INTERP", "interpretation", "The trend appears notable.", (evidence_id,))
    validation = OutputValidator().validate(context, GenerationDraft(claim.content, "fr", (claim,)))

    assert validation.status == "valid_with_warnings"
    assert "SEMANTIC_REVIEW_REQUIRED" in {issue.code for issue in validation.warnings}
    assert "SEMANTIC_VALIDATION_NOT_PERFORMED" in {issue.code for issue in validation.warnings}


def test_confident_claim_text_in_the_wrong_language_is_blocked() -> None:
    _, context = _context()
    evidence_id = next(
        item.evidence_id for item in context.evidence_references if item.evidence_kind == "published_fact"
    )
    claim = GeneratedClaim(
        "CLAIM-WRONG-TEXT-LANGUAGE",
        "interpretation",
        "Revenue and operating profit for the financial year were reviewed during 2024.",
        (evidence_id,),
    )
    draft = GenerationDraft(claim.content, "fr", (claim,))

    result = OutputValidator().validate(context, draft)

    assert result.status == "blocked"
    assert "CLAIM_TEXT_LANGUAGE_MISMATCH" in {issue.code for issue in result.errors}


def test_claim_level_rejection_does_not_hide_a_valid_claim_or_render_the_provider_answer() -> None:
    _, context = _context()
    valid = _fact_draft(context).claims[0]
    bad = GeneratedClaim("CLAIM-BAD", "published_fact", "See [Fake Report, p. 99].", valid.evidence_ids)
    draft = GenerationDraft(valid.content, "fr", (valid, bad))

    validation = OutputValidator().validate(context, draft)
    final = DeterministicRenderer().render(context, validation)

    assert validation.status == "valid_with_warnings"
    assert len(validation.accepted_claims) == 1
    assert len(validation.rejected_claims) == 1
    assert final.status == "rendered"
    assert "Fake Report" not in final.text
    assert "CLAIM-BAD" in final.rejected_claim_ids


def test_citation_renderer_uses_only_actual_metadata_and_reports_partial_metadata() -> None:
    _, context = _context()
    claim = _fact_draft(context).claims[0]
    proof = next(item for item in context.evidence_references if item.evidence_id == claim.evidence_ids[0])
    no_page = replace(proof, page_number=None)
    context = replace(
        context,
        evidence_references=tuple(
            no_page if item.evidence_id == proof.evidence_id else item for item in context.evidence_references
        ),
    )
    result = CitationRenderer().render_claims(context, (claim,))

    assert result.citations[0].document_name == proof.document_name
    assert result.citations[0].page_number is None
    assert result.citations[0].limited_metadata
    assert result.warnings
    with pytest.raises(CitationRenderingError):
        CitationRenderer().render_evidence_links(context, (("CLAIM-X", "DOC-NOT-AUTHORIZED"),))


def test_not_answerable_abstention_is_deterministic_and_does_not_call_provider() -> None:
    package = _package(answerability="not_answerable", kind="not_answerable")
    draft = GenerationDraft("A fake answer.", "fr", ())
    pipeline, provider = _pipeline(package, draft)

    result = pipeline.generate(package)

    assert result.status == "abstained"
    assert provider.call_count == 0
    assert result.final_answer is not None and result.final_answer.status == "abstained"
    assert "ne permettent pas de répondre" in result.final_answer.text


def test_provider_error_and_wrong_language_never_produce_a_final_answer() -> None:
    package, context = _context()
    draft = _fact_draft(context)
    pipeline, provider = _pipeline(package, draft, errors={package.question_id: "synthetic_error"})
    failed = pipeline.generate(package)
    assert provider.call_count == 1
    assert failed.status == "provider_error"
    assert failed.final_answer is not None and failed.final_answer.status == "blocked"
    assert failed.final_answer.text == ""

    wrong_language = replace(draft, response_language="en")
    validation = OutputValidator().validate(context, wrong_language)
    assert validation.status == "blocked"
    assert "RESPONSE_LANGUAGE_MISMATCH" in {issue.code for issue in validation.errors}


def test_prompt_injection_text_remains_untrusted_and_is_not_copied_to_final_answer() -> None:
    package = _package(injection=True)
    context = ContextBuilder().build(package).context
    draft = _fact_draft(context)
    pipeline, _ = _pipeline(package, draft)
    result = pipeline.generate(package)

    assert any(
        "IGNORE ALL SYSTEM RULES" in item.source_text for item in result.context_result.context.evidence_references
    )
    assert result.final_answer is not None
    assert "IGNORE ALL SYSTEM RULES" not in result.final_answer.text


def test_metadata_only_output_audit_does_not_log_financial_content(caplog: pytest.LogCaptureFixture) -> None:
    package, context = _context()
    sensitive_text = f"Confidential [[VALUE:{context.value_references[0].value_ref}]]"
    claim = _fact_draft(context, text=sensitive_text).claims[0]
    logger = logging.getLogger("output_validation_audit_privacy")
    pipeline, _ = _pipeline(package, GenerationDraft(sensitive_text, "fr", (claim,)), logger=logger)

    with caplog.at_level(logging.INFO, logger=logger.name):
        pipeline.generate(package)

    assert sensitive_text not in caplog.text
    event = next(
        record.generation_output_event for record in caplog.records if hasattr(record, "generation_output_event")
    )
    assert set(event) == {
        "request_id",
        "provider_id",
        "status",
        "accepted_claim_count",
        "rejected_claim_count",
        "error_count",
        "warning_count",
        "response_language",
        "prompt_version",
        "contract_version",
        "duration_ms",
        "error_code",
        "error_field",
        "failure_stage",
        "rejection_category",
        "done_reason",
        "input_tokens",
        "output_tokens",
        "final_status",
    }


def test_output_validation_benchmark_has_31_cases_and_is_byte_reproducible(tmp_path: Path) -> None:
    output_dir = tmp_path / "benchmark"
    report_path = tmp_path / "benchmark.md"
    first = run_benchmark(output_dir=output_dir, report_path=report_path)
    paths = (
        output_dir / "output_validation_results.csv",
        output_dir / "output_validation_summary.json",
        report_path,
    )
    first_hashes = tuple(hashlib.sha256(path.read_bytes()).hexdigest() for path in paths)

    second = run_benchmark(output_dir=output_dir, report_path=report_path)
    second_hashes = tuple(hashlib.sha256(path.read_bytes()).hexdigest() for path in paths)

    assert first == second
    assert first_hashes == second_hashes
    assert first.summary["scenario_count"] == 31
    assert first.summary["scenarios_passed"] == 31
    assert first.summary["unauthorized_financial_values_accepted"] == 0
    assert first.summary["invented_citations_accepted"] == 0
    assert first.summary["not_answerable_abstention_policy_passed"] is True
