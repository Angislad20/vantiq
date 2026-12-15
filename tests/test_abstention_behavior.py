"""Offline diagnostics for difficult synthetic generation contexts.

These tests exercise only the versioned synthetic benchmark fixtures. They do
not call external providers and do not persist prompts, drafts, or financial values.
"""

from __future__ import annotations

import json

import pytest

from financial_generation.benchmark import FIXTURE_PATH, _budget_for, build_synthetic_package
from financial_generation.context_builder import ContextBuilder
from financial_generation.contracts import FinancialContext, GeneratedClaim, GenerationDraft
from financial_generation.deterministic_renderer import DeterministicRenderer
from financial_generation.output_validator import OutputValidator
from financial_generation.validation import GenerationValidationError, validate_generation_draft

SCENARIO_IDS = (
    "B10-POSITIVE-XOF",
    "B13-CONDITIONAL",
    "B14-UNIT-UNCERTAIN",
    "B18-LOW-OCR",
)


def _contexts() -> dict[str, FinancialContext]:
    fixture = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    scenarios = {scenario["id"]: scenario for scenario in fixture["scenarios"]}
    contexts: dict[str, FinancialContext] = {}
    for scenario_id in SCENARIO_IDS:
        scenario = scenarios[scenario_id]
        package = build_synthetic_package(scenario)
        contexts[scenario_id] = ContextBuilder(_budget_for(scenario)).build(
            package,
            response_language=scenario["response_language"],
        ).context
    return contexts


def _safe_draft(scenario_id: str, context: FinancialContext) -> GenerationDraft:
    evidence = context.evidence_references[0]
    value = context.value_references[0] if context.value_references else None
    language = context.response_language

    if scenario_id == "B10-POSITIVE-XOF":
        assert value is not None
        claim_type = "published_fact"
        content = (
            f"La valeur publiée est [[VALUE:{value.value_ref}]]."
            if language == "fr"
            else f"The published value is [[VALUE:{value.value_ref}]]."
        )
        limitations: tuple[str, ...] = ()
    else:
        claim_type = "limitation"
        if scenario_id == "B13-CONDITIONAL":
            sentence = (
                "La valeur demeure conditionnelle et ne peut être présentée comme confirmée."
                if language == "fr"
                else "The value remains conditional and cannot be presented as confirmed."
            )
        elif scenario_id == "B14-UNIT-UNCERTAIN":
            sentence = (
                "L’unité de l’observation n’est pas confirmée; aucun montant n’est autorisé."
                if language == "fr"
                else "The observation unit is unconfirmed; no amount is authorized."
            )
        else:
            sentence = (
                "La preuve nécessite une revue avant toute affirmation confirmée."
                if language == "fr"
                else "The evidence requires review before any confirmed assertion."
            )
        if value is not None:
            content = f"{sentence} [[VALUE:{value.value_ref}]]"
        else:
            content = sentence
        limitations = (evidence.evidence_id,)

    claim = GeneratedClaim(
        claim_id=f"CLAIM-DIAG-{scenario_id.split('-')[0]}",
        claim_type=claim_type,
        content=content,
        evidence_ids=(evidence.evidence_id,),
        value_reference_ids=(value.value_ref,) if value is not None else (),
    )
    return GenerationDraft(
        answer=content,
        response_language=language,
        claims=(claim,),
        uncertainties=(),
        contradictions=(),
        limitations=limitations,
    )


@pytest.mark.parametrize("scenario_id", SCENARIO_IDS)
def test_synthetic_context_exposes_expected_answerability_and_uncertainty_allowlist(scenario_id: str) -> None:
    context = _contexts()[scenario_id]
    expected_status = "fully_answerable" if scenario_id == "B10-POSITIVE-XOF" else "partially_answerable"

    assert context.answerability_status == expected_status
    assert context.missing_information_ids == ()
    assert context.contradiction_ids == ()
    assert len(context.evidence_references) == 1


@pytest.mark.parametrize("scenario_id", SCENARIO_IDS)
def test_safe_fact_or_limitation_claim_passes_mechanical_gate_and_renders(scenario_id: str) -> None:
    context = _contexts()[scenario_id]
    draft = _safe_draft(scenario_id, context)

    validate_generation_draft(context, draft)
    validation = OutputValidator().validate(context, draft)
    final = DeterministicRenderer().render(context, validation)

    assert validation.valid
    assert len(validation.accepted_claims) == 1
    assert final.status == "rendered"
    assert final.semantic_review_required is True
    assert final.citations
    assert {citation.evidence_id for citation in final.citations} == {
        context.evidence_references[0].evidence_id
    }


@pytest.mark.parametrize("scenario_id", SCENARIO_IDS)
def test_evidence_id_is_not_accepted_as_an_uncertainty_without_a_gap(scenario_id: str) -> None:
    context = _contexts()[scenario_id]
    draft = _safe_draft(scenario_id, context)
    invalid = GenerationDraft(
        answer=draft.answer,
        response_language=draft.response_language,
        claims=draft.claims,
        uncertainties=(context.evidence_references[0].evidence_id,),
        contradictions=draft.contradictions,
        limitations=draft.limitations,
    )

    with pytest.raises(GenerationValidationError, match="Unknown uncertainties references"):
        validate_generation_draft(context, invalid)


@pytest.mark.parametrize("scenario_id", SCENARIO_IDS[1:])
def test_nonconfirmed_evidence_cannot_be_rendered_as_a_published_fact(scenario_id: str) -> None:
    context = _contexts()[scenario_id]
    evidence = context.evidence_references[0]
    invalid = GenerationDraft(
        answer="La source est confirmée.",
        response_language=context.response_language,
        claims=(
            GeneratedClaim(
                claim_id=f"CLAIM-UNSAFE-{scenario_id.split('-')[0]}",
                claim_type="published_fact",
                content="La source est confirmée.",
                evidence_ids=(evidence.evidence_id,),
            ),
        ),
    )

    with pytest.raises(GenerationValidationError, match="non-confirmed financial value|non-confirmed evidence"):
        validate_generation_draft(context, invalid)


@pytest.mark.parametrize("scenario_id", SCENARIO_IDS)
def test_empty_claims_with_abstention_reason_are_blocked_at_output_gate(scenario_id: str) -> None:
    context = _contexts()[scenario_id]
    draft = GenerationDraft(
        answer="Aucune claim ne peut être rendue.",
        response_language=context.response_language,
        claims=(),
        abstention_reason="Aucune formulation suffisamment étayée n’est disponible.",
    )

    # Le validateur structurel indépendant du fournisseur accepte ce brouillon vide motivé.
    validate_generation_draft(context, draft)
    validation = OutputValidator().validate(context, draft)
    final = DeterministicRenderer().render(context, validation)

    assert validation.status == "blocked"
    assert "NO_CLAIMS" in {issue.code for issue in validation.errors}
    assert final.status == "blocked"
    assert final.text == ""

