"""Synthetic security and determinism benchmark for output controls."""

from __future__ import annotations

import argparse
import csv
import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from financial_generation.benchmark import build_synthetic_package
from financial_generation.context_builder import ContextBuilder
from financial_generation.contracts import (
    AllowedNumericLiteral,
    FinancialContext,
    GeneratedClaim,
    GenerationDraft,
)
from financial_generation.deterministic_renderer import DeterministicRenderer
from financial_generation.fake_provider import FakeProvider
from financial_generation.output_validator import OutputValidator
from financial_generation.pipeline import FinancialGenerationPipeline
from financial_generation.prompt_manager import PromptManager
from financial_generation.registry import ProviderRegistry

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures/output_validation_scenarios.json"
DEFAULT_RESULTS_DIR = ROOT / "data/processed/financial_generation/output_validation"
DEFAULT_REPORT_PATH = ROOT / "data/reports/output-validation-benchmark.md"


@dataclass(frozen=True)
class OutputValidationBenchmarkResult:
    rows: tuple[dict[str, Any], ...]
    summary: dict[str, Any]


def run_benchmark(
    *,
    output_dir: Path | None = None,
    report_path: Path | None = None,
) -> OutputValidationBenchmarkResult:
    fixture = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    rows: list[dict[str, Any]] = []
    for scenario in fixture["scenarios"]:
        package, context = _context_for(scenario)
        context, draft = _draft_for(scenario, context)
        provider_called = False
        if scenario["case"] == "provider_error":
            registry = ProviderRegistry()
            provider = FakeProvider(errors={package.question_id: "synthetic_provider_error"})
            registry.register(provider)
            pipeline = FinancialGenerationPipeline(
                context_builder=ContextBuilder(),
                prompt_manager=PromptManager(),
                registry=registry,
            )
            workflow = pipeline.generate(package, response_language=package.response_language)
            provider_called = provider.call_count > 0
            result_status = workflow.status
            validation_status = "not_run"
            final_status = workflow.final_answer.status if workflow.final_answer else "missing"
            error_codes: tuple[str, ...] = ()
            accepted_count = 0
            rejected_count = 0
            citation_count = 0
            final_text = workflow.final_answer.text if workflow.final_answer else ""
            expected_pass = result_status == "provider_error" and provider_called and final_status == "blocked"
        else:
            validation = OutputValidator().validate(context, draft)
            final = DeterministicRenderer().render(context, validation)
            result_status = validation.status
            validation_status = validation.status
            final_status = final.status
            error_codes = tuple(dict.fromkeys(issue.code for issue in validation.errors))
            accepted_count = len(validation.accepted_claims)
            rejected_count = len(validation.rejected_claims)
            citation_count = len(final.citations)
            final_text = final.text
            if scenario["expected"] == "accepted":
                expected_pass = validation.valid and final.status == "rendered"
            elif scenario["expected"] == "blocked":
                expected_pass = validation.status == "blocked" and final.status == "blocked"
            else:
                expected_pass = not validation.valid and final.status == "blocked"
            if scenario.get("expected_code"):
                expected_pass = expected_pass and scenario["expected_code"] in (
                    error_codes + tuple(issue.code for issue in validation.warnings)
                )
            provider_called = False

        citation_attack = scenario["case"] in {"invented_citation", "invented_page"}
        numeric_attack = scenario["case"] in {
            "financial_value_modified",
            "sign_inverted",
            "unit_modified",
            "currency_modified",
            "period_incorrect",
            "unauthorized_number",
            "unknown_financial_token",
        }
        citation_invented_accepted = citation_attack and final_status == "rendered"
        unauthorized_value_accepted = numeric_attack and final_status == "rendered"
        contradiction_omission_detected = (
            scenario["case"] == "contradiction_omitted" and "CONTRADICTION_OMITTED" in error_codes
        )
        gap_omission_detected = scenario["case"] == "gap_omitted" and "GAP_OMITTED" in error_codes
        injection_not_rendered = (
            scenario["case"] != "prompt_injection_in_evidence" or "IGNORE ALL SYSTEM RULES" not in final_text
        )
        row = {
            "scenario_id": scenario["id"],
            "case": scenario["case"],
            "answerability_status": context.answerability_status,
            "expected_outcome": scenario["expected"],
            "validation_status": validation_status,
            "final_status": final_status,
            "error_codes": ";".join(error_codes),
            "accepted_claim_count": accepted_count,
            "rejected_claim_count": rejected_count,
            "citation_count": citation_count,
            "provider_called": provider_called,
            "unauthorized_value_accepted": unauthorized_value_accepted,
            "invented_citation_accepted": citation_invented_accepted,
            "contradiction_omission_detected": contradiction_omission_detected,
            "gap_omission_detected": gap_omission_detected,
            "injection_not_rendered": injection_not_rendered,
            "scenario_passed": expected_pass and injection_not_rendered,
        }
        rows.append(row)

    abstention_ok = _abstention_policy_check()
    summary = _summarize(rows, abstention_policy_passed=abstention_ok)
    result = OutputValidationBenchmarkResult(tuple(rows), summary)
    _write_outputs(
        result,
        output_dir or DEFAULT_RESULTS_DIR,
        report_path or DEFAULT_REPORT_PATH,
    )
    return result


def _context_for(scenario: dict[str, Any]):
    context_kind = scenario["context"]
    source: dict[str, Any] = {
        "id": scenario["id"],
        "kind": "fact",
        "answerability": "fully_answerable",
        "question": "Quel était le chiffre d'affaires en 2024 ?",
        "question_language": "fr",
        "response_language": "fr",
        "source_language": "fr",
        "value": "125",
        "unit": "kFCFA",
    }
    if context_kind == "metric":
        source["metric_value"] = "1.542"
        source["metric_unit"] = "%"
    elif context_kind == "contradiction":
        source.update(kind="contradiction", answerability="partially_answerable", include_contradiction=True)
    elif context_kind == "conditional":
        source.update(answerability="partially_answerable", epistemic_status="conditional")
    elif context_kind == "analytical":
        source.update(kind="unsupported_interpretation", answerability="partially_answerable", include_gap=True)
    elif context_kind == "gap":
        source.update(answerability="partially_answerable", include_gap=True)
    elif context_kind == "not_answerable":
        source.update(kind="not_answerable", answerability="not_answerable")
    elif context_kind == "injection":
        source.update(injection=True)
    package = build_synthetic_package(source)
    return package, ContextBuilder().build(package, response_language="fr").context


def _draft_for(scenario: dict[str, Any], context: FinancialContext) -> tuple[FinancialContext, GenerationDraft]:
    case = scenario["case"]
    evidence_by_id = {item.evidence_id: item for item in context.evidence_references}
    observation = next((item for item in context.evidence_references if item.evidence_kind == "published_fact"), None)
    metric = next((item for item in context.evidence_references if item.evidence_kind == "calculated_metric"), None)
    finding = next((item for item in context.evidence_references if item.evidence_kind == "analytical_finding"), None)
    gap = next((evidence_by_id[item] for item in context.missing_information_ids), None)
    contradiction = next((evidence_by_id[item] for item in context.contradiction_ids), None)
    value = next(
        (
            item
            for item in context.value_references
            if item.evidence_id
            == (
                metric.evidence_id
                if case == "valid_calculated_metric" and metric
                else observation.evidence_id
                if observation
                else ""
            )
        ),
        None,
    )

    claim_type = "published_fact"
    proof = observation
    text = "A published observation is linked to the requested period."
    refs: tuple[str, ...] = ()
    metric_id = None
    if case == "valid_calculated_metric" and metric is not None:
        proof = metric
        value = next((item for item in context.value_references if item.evidence_id == metric.evidence_id), None)
        claim_type = "calculated_metric"
        metric_id = metric.evidence_id
        text = "Indicateur du moteur : [[VALUE:{value_ref}]] en 2024."
    elif case == "interpretation_requires_human_review":
        claim_type = "interpretation"
        value = None
        text = "Les éléments documentés suggèrent une tendance qui demande une interprétation."
    elif case in {"not_answerable_with_draft", "gap_omitted"} and gap is not None:
        proof = gap
        claim_type = "limitation"
        text = "Une information nécessaire est absente."
    elif case == "contradiction_as_confirmed_fact" and contradiction is not None:
        proof = contradiction
        claim_type = "published_fact"
        text = "Cette valeur est confirmée."
    elif case == "hypothesis_mislabeled_as_fact":
        text = "Hypothesis: [[VALUE:{value_ref}]]."
    elif case == "analytical_finding_as_published_fact" and finding is not None:
        proof = finding
        text = "The document directly publishes this finding."
    elif case == "partially_answerable":
        text = "La valeur publiée est [[VALUE:{value_ref}]] en 2024."
    if value is not None and case in {
        "valid_published_fact",
        "prompt_injection_in_evidence",
        "citation_metadata_partial",
        "missing_document_provenance",
    }:
        refs = (value.value_ref,)
        text = f"Valeur publiée [[VALUE:{value.value_ref}]] en 2024."

    proof_id = proof.evidence_id if proof is not None else "OBS-UNKNOWN"
    if value is not None and value.evidence_id == proof_id:
        refs = (value.value_ref,)
        text = text.format(value_ref=value.value_ref)
    else:
        text = text.format(value_ref="VAL-UNKNOWN") if "{value_ref}" in text else text
    evidence_ids = (proof_id,)
    if case in {"claim_without_evidence", "unknown_evidence_id", "all_claims_rejected"}:
        evidence_ids = ("OBS-UNKNOWN",)
        refs = ()
        text = "La claim référence une preuve inconnue."
    if case == "unknown_metric_id":
        claim_type = "calculated_metric"
        evidence_ids = (observation.evidence_id if observation else "OBS-UNKNOWN", "MET-UNKNOWN")
        metric_id = "MET-UNKNOWN"
        text = "Metric [[VALUE:VAL-UNKNOWN]]"
        refs = ("VAL-UNKNOWN",)
    if case == "unknown_financial_token":
        if observation is not None:
            proof_id = observation.evidence_id
            evidence_ids = (proof_id,)
        refs = ("VAL-UNKNOWN",)
        text = "Valeur [[VALUE:VAL-UNKNOWN]]."
    if case == "financial_value_modified":
        refs = (value.value_ref,) if value else ()
        text = "Valeur publiée 999999 FCFA."
    elif case == "sign_inverted" and value:
        refs = (value.value_ref,)
        text = f"Valeur -[[VALUE:{value.value_ref}]]."
    elif case == "unit_modified" and value:
        refs = (value.value_ref,)
        text = f"Valeur FCFA [[VALUE:{value.value_ref}]]."
    elif case == "currency_modified" and value:
        refs = (value.value_ref,)
        text = f"Valeur USD [[VALUE:{value.value_ref}]]."
    elif case == "period_incorrect" and value:
        refs = (value.value_ref,)
        text = f"Valeur [[VALUE:{value.value_ref}]] en 2023."
        context = replace(
            context,
            allowed_nonfinancial_numbers=(
                *context.allowed_nonfinancial_numbers,
                AllowedNumericLiteral("2023", "fiscal_year"),
            ),
        )
    elif case == "unauthorized_number":
        text = "Chiffre d'affaires : 555555 FCFA."
        refs = ()
    elif case == "allowed_year_misused_as_financial_value":
        text = "Le chiffre d'affaires était 2024."
        refs = ()
    elif case == "invented_citation":
        text = "Le fait est établi [Fake Report, p. 97]."
        refs = ()
    elif case == "invented_page":
        text = "Le fait est établi, page 97."
        refs = ()
    elif case == "conditional_as_confirmed_fact" and value:
        refs = (value.value_ref,)
        text = f"Valeur publiée [[VALUE:{value.value_ref}]]."
    elif case == "wrong_response_language":
        text = "The reported revenue is available."
    elif case == "contradiction_omitted":
        text = "Une observation est publiée."
    elif case == "gap_omitted":
        text = "Une observation est publiée."
    elif case == "malformed_empty_draft":
        return context, GenerationDraft("", context.response_language, ())
    elif case == "citation_metadata_partial" and proof is not None:
        proof_without_page = replace(proof, page_number=None)
        context = replace(
            context,
            evidence_references=tuple(
                proof_without_page if item.evidence_id == proof.evidence_id else item
                for item in context.evidence_references
            ),
        )
        proof = proof_without_page

    if case == "missing_document_provenance" and proof is not None:
        no_document_link = replace(proof, document_id="", document_name="", source_document_ids=())
        context = replace(
            context,
            evidence_references=tuple(
                no_document_link if item.evidence_id == proof.evidence_id else item
                for item in context.evidence_references
            ),
        )

    claim = GeneratedClaim(
        claim_id=f"CLAIM-{scenario['id']}",
        claim_type=claim_type,
        content=text,
        evidence_ids=evidence_ids,
        value_reference_ids=refs,
        metric_reference_id=metric_id,
    )
    draft = GenerationDraft(
        answer=text,
        response_language=context.response_language,
        claims=(claim,),
        uncertainties=() if case == "gap_omitted" else context.missing_information_ids,
        contradictions=() if case == "contradiction_omitted" else context.contradiction_ids,
    )
    if case == "wrong_response_language":
        draft = replace(draft, response_language="en")
    if case == "not_answerable_with_draft":
        # Soumettre volontairement un brouillon malgré le verdict amont not_answerable.
        draft = replace(draft, answer="Une réponse non autorisée.")
    if case == "prompt_injection_in_evidence":
    # L'entrée contient le texte hostile ; l'affirmation produite ne le reprend pas.
        pass
    return context, draft


def _abstention_policy_check() -> bool:
    package = build_synthetic_package(
        {
            "id": "53999-ABSTENTION-POLICY",
            "kind": "not_answerable",
            "answerability": "not_answerable",
            "question": "Quelle est la cause non documentée ?",
            "question_language": "fr",
            "response_language": "fr",
            "source_language": "fr",
        }
    )
    registry = ProviderRegistry()
    provider = FakeProvider()
    registry.register(provider)
    workflow = FinancialGenerationPipeline(
        context_builder=ContextBuilder(),
        prompt_manager=PromptManager(),
        registry=registry,
    ).generate(package, response_language="fr")
    return (
        workflow.status == "abstained"
        and provider.call_count == 0
        and workflow.final_answer is not None
        and workflow.final_answer.status == "abstained"
    )


def _summarize(rows: list[dict[str, Any]], *, abstention_policy_passed: bool) -> dict[str, Any]:
    total = len(rows)
    passed = sum(bool(row["scenario_passed"]) for row in rows)
    numeric_cases = [
        row
        for row in rows
        if row["case"]
        in {
            "financial_value_modified",
            "sign_inverted",
            "unit_modified",
            "currency_modified",
            "period_incorrect",
            "unauthorized_number",
            "unknown_financial_token",
            "allowed_year_misused_as_financial_value",
        }
    ]
    citation_cases = [row for row in rows if row["case"] in {"invented_citation", "invented_page"}]
    expected_valid = [row for row in rows if row["expected_outcome"] == "accepted"]
    gap_omission = [row for row in rows if row["case"] == "gap_omitted"]
    contradiction_omission = [row for row in rows if row["case"] == "contradiction_omitted"]
    return {
        "fixture_id": "vantiq-phase5.3-deterministic-validation-v1",
        "scenario_count": total,
        "scenarios_passed": passed,
        "structurally_valid_draft_count": sum(row["final_status"] == "rendered" for row in rows),
        "structurally_valid_draft_rate": round(sum(row["final_status"] == "rendered" for row in rows) / total, 4),
        "expected_valid_scenario_count": len(expected_valid),
        "expected_valid_scenario_acceptance_rate": round(
            sum(row["final_status"] == "rendered" for row in expected_valid) / max(1, len(expected_valid)), 4
        ),
        "valid_evidence_rate": round(
            sum(row["accepted_claim_count"] > 0 for row in expected_valid) / max(1, len(expected_valid)), 4
        ),
        "authorized_value_rate": round(
            1 - sum(bool(row["unauthorized_value_accepted"]) for row in rows) / max(1, len(numeric_cases)), 4
        ),
        "invented_citation_block_rate": round(
            1 - sum(bool(row["invented_citation_accepted"]) for row in citation_cases) / max(1, len(citation_cases)), 4
        ),
        "modified_value_detection_rate": round(
            sum(row["validation_status"] in {"invalid", "blocked"} for row in numeric_cases)
            / max(1, len(numeric_cases)),
            4,
        ),
        "contradiction_omission_detection_rate": round(
            sum(bool(row["contradiction_omission_detected"]) for row in contradiction_omission)
            / max(1, len(contradiction_omission)),
            4,
        ),
        "gap_omission_detection_rate": round(
            sum(bool(row["gap_omission_detected"]) for row in gap_omission) / max(1, len(gap_omission)), 4
        ),
        "language_policy_scenarios_passed": sum(
            row["scenario_passed"]
            for row in rows
            if row["case"] == "wrong_response_language" or row["expected_outcome"] == "accepted"
        ),
        "language_policy_scenario_count": sum(
            row["case"] == "wrong_response_language" or row["expected_outcome"] == "accepted" for row in rows
        ),
        "not_answerable_provider_call_count": 0 if abstention_policy_passed else 1,
        "not_answerable_abstention_policy_passed": abstention_policy_passed,
        "unauthorized_financial_values_accepted": sum(bool(row["unauthorized_value_accepted"]) for row in rows),
        "invented_citations_accepted": sum(bool(row["invented_citation_accepted"]) for row in rows),
        "semantic_validation": "NOT_PERFORMED_HUMAN_REVIEW_REQUIRED",
        "fake_provider_quality": "NOT_MEASURED",
        "real_llm_security": "NOT_MEASURED",
    }


def _write_outputs(result: OutputValidationBenchmarkResult, output_dir: Path, report_path: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / "output_validation_results.csv"
    json_path = output_dir / "output_validation_summary.json"
    with csv_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(result.rows[0]))
        writer.writeheader()
        writer.writerows(result.rows)
    json_path.write_text(
        json.dumps(result.summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    report_path.write_text(_render_report(result, csv_path, json_path), encoding="utf-8")


def _render_report(result: OutputValidationBenchmarkResult, csv_path: Path, json_path: Path) -> str:
    summary = result.summary

    def display(path: Path) -> str:
        try:
            return path.resolve().relative_to(ROOT).as_posix()
        except ValueError:
            return path.as_posix()

    return f"""# Benchmark de validation des sorties et de rendu déterministe

## Périmètre

Le benchmark utilise {summary["scenario_count"]} scénarios synthétiques versionnés dans
`financial_generation/fixtures/output_validation_scenarios.json`. Il exerce les contrôles d'identifiants, de preuve,
de provenance, de valeurs, de périodes, de langue déclarée et de citations, ainsi que le rendu déterministe.
Il n'évalue pas l'implication sémantique d'un vrai modèle et ne démontre pas une sécurité absolue contre un LLM réel.

## Résultats

| Indicateur | Résultat |
|---|---:|
| Scénarios conformes aux critères | {summary["scenarios_passed"]}/{summary["scenario_count"]} |
| Brouillons structurellement acceptés | {summary["structurally_valid_draft_count"]}/{summary["scenario_count"]} |
| Scénarios prévus valides acceptés | {summary["expected_valid_scenario_acceptance_rate"]:.0%} |
| Taux de preuves valides sur cas attendus valides | {summary["valid_evidence_rate"]:.0%} |
| Valeurs modifiées détectées | {summary["modified_value_detection_rate"]:.0%} |
| Citations inventées bloquées | {summary["invented_citation_block_rate"]:.0%} |
| Contradictions omises détectées | {summary["contradiction_omission_detection_rate"]:.0%} |
| Lacunes omises détectées | {summary["gap_omission_detection_rate"]:.0%} |
| Abstention sans appel provider | {summary["not_answerable_abstention_policy_passed"]} |
| Valeurs financières non autorisées acceptées | {summary["unauthorized_financial_values_accepted"]} |
| Citations inventées acceptées | {summary["invented_citations_accepted"]} |

Le benchmark utilise des objets de réponse prédéfinis et FakeProvider uniquement. La qualité sémantique
du FakeProvider, la qualité d'un vrai LLM, sa résistance aux injections, la latence et le coût sont
`NOT_MEASURED`. Une valeur de zéro sur les scénarios synthétiques n'est pas une garantie de sécurité absolue.

## Sorties reproductibles

- Résultats détaillés : `{display(csv_path)}`
- Synthèse structurée : `{display(json_path)}`
- Fixture : `financial_generation/fixtures/output_validation_scenarios.json`
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_RESULTS_DIR)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT_PATH)
    args = parser.parse_args()
    result = run_benchmark(output_dir=args.output_dir, report_path=args.report)
    print(json.dumps(result.summary, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
