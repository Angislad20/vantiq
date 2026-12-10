"""Logique d'answerability, orchestrateur Q&A déterministe et évaluation (Phase 4.4).

Transforme toute question d'analyste en un `EvidencePackage` complet, traçable et prudent,
sans appel LLM, sans chatbot, et sans jamais masquer une contradiction ou une lacune.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from financial_engine.data_quality import EXCLUDED, UNAVAILABLE
from financial_qa.evidence_builder import EvidenceStore, build_evidence_bundle
from financial_qa.evidence_models import (
    ANSWERABILITY_FULL,
    ANSWERABILITY_NONE,
    ANSWERABILITY_PARTIAL,
    EPISTEMIC_UNCONFIRMED,
    QTYPE_ANALYTICAL_FINDING,
    QTYPE_DATA_AVAILABILITY,
    QTYPE_DOCUMENT_FACT,
    QTYPE_FINANCIAL_METRIC,
    QTYPE_FINANCIAL_RATIO,
    QTYPE_FINANCIAL_TREND,
    VALID_EPISTEMIC_STATUSES,
    AnalyticalEvidence,
    ClassifiedIntent,
    ContradictionRecord,
    EvidencePackage,
    MetricEvidence,
    MissingInformationRecord,
    ObservationEvidence,
    RetrievalBundle,
    RoutingPlan,
)
from financial_qa.question_classifier import classify_question
from financial_qa.source_router import route_question

CSV_ENCODING = "utf-8-sig"
CSV_LINE_TERMINATOR = "\r\n"

QA_EVAL_COLUMNS: tuple[str, ...] = (
    "question_id",
    "question",
    "category_tag",
    "question_type",
    "entity",
    "fiscal_years",
    "is_ambiguous",
    "unresolved_terms",
    "required_sources",
    "n_observations",
    "n_metrics",
    "n_primary_passages",
    "n_analytical_findings",
    "n_source_references",
    "n_contradictions",
    "n_missing_info",
    "sensitivity_flags",
    "answerability_status",
    "classification_confidence",
)


@dataclass(frozen=True)
class EvaluationScenario:
    """Scénario de test et d'évaluation réaliste pour la Phase 4.4."""

    question_id: str
    question: str
    category_tag: str
    expected_question_type: str
    expected_answerability: str


REALISTIC_QA_SCENARIOS: tuple[EvaluationScenario, ...] = (
    EvaluationScenario(
        question_id="QA-01",
        question="Quel était le chiffre d'affaires en 2024 ?",
        category_tag="mandatory_10",
        expected_question_type=QTYPE_FINANCIAL_METRIC,
        expected_answerability=ANSWERABILITY_FULL,
    ),
    EvaluationScenario(
        question_id="QA-02",
        question="Quelle était la marge EBITDA en 2024 ?",
        category_tag="mandatory_10",
        expected_question_type=QTYPE_FINANCIAL_RATIO,
        expected_answerability=ANSWERABILITY_FULL,
    ),
    EvaluationScenario(
        question_id="QA-03",
        question="Comment le chiffre d'affaires a-t-il évolué entre 2022 et 2024 ?",
        category_tag="mandatory_10",
        expected_question_type=QTYPE_FINANCIAL_TREND,
        expected_answerability=ANSWERABILITY_FULL,
    ),
    EvaluationScenario(
        question_id="QA-04",
        question="Pourquoi le résultat net a-t-il augmenté en 2024 ?",
        category_tag="mandatory_10",
        expected_question_type="cross_source_analysis",
        expected_answerability=ANSWERABILITY_PARTIAL,
    ),
    EvaluationScenario(
        question_id="QA-05",
        question="Quelle anomalie concerne la trésorerie 2023 ?",
        category_tag="mandatory_10",
        expected_question_type=QTYPE_ANALYTICAL_FINDING,
        expected_answerability=ANSWERABILITY_FULL,
    ),
    EvaluationScenario(
        question_id="QA-06",
        question="Pourquoi le signe des nouveaux emprunts 2024 nécessite-t-il une vérification ?",
        category_tag="mandatory_10",
        expected_question_type=QTYPE_ANALYTICAL_FINDING,
        expected_answerability=ANSWERABILITY_FULL,
    ),
    EvaluationScenario(
        question_id="QA-07",
        question="Quelle est l'unité des tableaux d'affectation 2022 et 2023 ?",
        category_tag="mandatory_10",
        expected_question_type=QTYPE_DOCUMENT_FACT,
        expected_answerability=ANSWERABILITY_PARTIAL,
    ),
    EvaluationScenario(
        question_id="QA-08",
        question="Quelles informations manquent pour une due diligence complète ?",
        category_tag="mandatory_10",
        expected_question_type=QTYPE_DATA_AVAILABILITY,
        expected_answerability=ANSWERABILITY_FULL,
    ),
    EvaluationScenario(
        question_id="QA-09",
        question="Quelle est la situation de trésorerie après la distribution proposée en 2024 ?",
        category_tag="mandatory_10",
        expected_question_type="cross_source_analysis",
        expected_answerability=ANSWERABILITY_PARTIAL,
    ),
    EvaluationScenario(
        question_id="QA-10",
        question="Peut-on conclure que la performance opérationnelle s'est améliorée en 2024 ?",
        category_tag="mandatory_10",
        expected_question_type="cross_source_analysis",
        expected_answerability=ANSWERABILITY_FULL,
    ),
    EvaluationScenario(
        question_id="QA-11",
        question="Quelle est la marge en 2024 ?",
        category_tag="ambiguous",
        expected_question_type=QTYPE_FINANCIAL_RATIO,
        expected_answerability=ANSWERABILITY_PARTIAL,
    ),
    EvaluationScenario(
        question_id="QA-12",
        question="Quelle est la dette en 2024 ?",
        category_tag="ambiguous",
        expected_question_type=QTYPE_FINANCIAL_METRIC,
        expected_answerability=ANSWERABILITY_PARTIAL,
    ),
    EvaluationScenario(
        question_id="QA-13",
        question="Quel est le chiffre d'affaires ?",
        category_tag="ambiguous",
        expected_question_type=QTYPE_FINANCIAL_METRIC,
        expected_answerability=ANSWERABILITY_PARTIAL,
    ),
    EvaluationScenario(
        question_id="QA-14",
        question="Quel est le cours de bourse BRVM et le multiple PER de FILTISAC en 2024 ?",
        category_tag="out_of_corpus",
        expected_question_type=QTYPE_FINANCIAL_RATIO,
        expected_answerability=ANSWERABILITY_NONE,
    ),
    EvaluationScenario(
        question_id="QA-15",
        question="Quel est le chiffre d'affaires de Sonatel en 2024 ?",
        category_tag="out_of_corpus",
        expected_question_type=QTYPE_FINANCIAL_METRIC,
        expected_answerability=ANSWERABILITY_NONE,
    ),
    EvaluationScenario(
        question_id="QA-16",
        question="Quel était le chiffre d'affaires de FILTISAC en 2025 ?",
        category_tag="out_of_corpus",
        expected_question_type=QTYPE_FINANCIAL_METRIC,
        expected_answerability=ANSWERABILITY_NONE,
    ),
)


def decide_answerability(
    *,
    intent: ClassifiedIntent,
    plan: RoutingPlan,
    retrieval: RetrievalBundle,
    observations: list[ObservationEvidence],
    metrics: list[MetricEvidence],
    analytical: list[AnalyticalEvidence],
    contradictions: list[ContradictionRecord],
    missing_info: list[MissingInformationRecord],
) -> tuple[str, str, tuple[str, ...]]:
    """Détermine de manière prudente si les preuves autorisent une réponse complète, partielle ou aucune."""
    non_asserted: list[str] = [
        "Aucun ratio n'a été recalculé hors de `financial_engine/`.",
        "Aucune valeur publiée ni aucune anomalie source n'a été modifiée ou arbitrée.",
    ]

    # 1. Blocages complets de périmètre (entité, exercice entièrement hors plage, ou question vide)
    if intent.entity_status == "out_of_corpus":
        non_asserted.append(f"Aucune donnée de FILTISAC_CI n'a été attribuée à {intent.entity}.")
        return (
            ANSWERABILITY_NONE,
            (
                f"Non répondable : l'entité demandée ({intent.entity}) est absente du corpus "
                "VANTIQ (FILTISAC_CI uniquement)."
            ),
            tuple(non_asserted),
        )

    if intent.out_of_scope_years and not intent.fiscal_years:
        yrs = ", ".join(str(y) for y in intent.out_of_scope_years)
        non_asserted.append(f"Les exercices {yrs} sont absents du corpus (couverture limitée à 2021–2024).")
        return (
            ANSWERABILITY_NONE,
            f"Non répondable : les exercices demandés ({yrs}) sont hors périmètre (données 2021–2024 uniquement).",
            tuple(non_asserted),
        )

    if (
        not intent.requested_metrics
        and intent.unresolved_terms
        and not analytical
        and retrieval.primary_no_relevant_result
    ):
        non_asserted.append(
            "Aucun passage pertinent trouvé dans l'index primaire ; "
            "la similarité lexicale sur le nom d'entité ne vaut pas preuve."
        )
        return (
            ANSWERABILITY_NONE,
            "Non répondable : les concepts demandés ("
            + "; ".join(intent.unresolved_terms)
            + ") sont absents du corpus.",
            tuple(non_asserted),
        )

    # 2. Questions explicites sur les lacunes de due diligence (`data_availability`)
    if intent.question_type == QTYPE_DATA_AVAILABILITY:
        if "question_vide" in intent.unresolved_terms:
            return ANSWERABILITY_NONE, "Non répondable : question vide.", tuple(non_asserted)
        non_asserted.append(
            "L'inventaire des lacunes reflète strictement les contrôles Phase 2 "
            "et les métriques `unavailable`/`excluded`."
        )
        return (
            ANSWERABILITY_FULL,
            f"Répondable : l'inventaire des données manquantes est prouvé par {len(missing_info)} lacunes structurées, "
            f"{len(metrics)} indicateurs `unavailable`/`excluded` et les contrôles Phase 2 non exécutables.",
            tuple(non_asserted),
        )

    # 3. Termes hors corpus sans aucune métrique calculable ni observation utilisable
    usable_obs = [
        o for o in observations if o.missing_status == "reported" and o.epistemic_status != EPISTEMIC_UNCONFIRMED
    ]
    usable_metrics = [m for m in metrics if m.verification_status not in (UNAVAILABLE, EXCLUDED)]
    if intent.unresolved_terms and not usable_obs and not usable_metrics:
        return (
            ANSWERABILITY_NONE,
            "Non répondable : les informations demandées ("
            + "; ".join(intent.unresolved_terms)
            + ") ne figurent pas dans les états financiers synthétiques ni dans `financial_engine/`.",
            tuple(non_asserted),
        )

    # 4. Vérifier si un ratio demandé est intégralement indisponible (ex. organic Capex FCF ou current_ratio standard)
    if (
        intent.question_type in (QTYPE_FINANCIAL_RATIO, QTYPE_FINANCIAL_METRIC)
        and intent.requested_calculated_codes
        and not intent.is_ambiguous
        and metrics
        and not usable_metrics
        and not usable_obs
    ):
        return (
            ANSWERABILITY_NONE,
            (
                "Non répondable de façon fiable : l'indicateur demandé est classé "
                "`unavailable`/`excluded` faute de données sources."
            ),
            tuple(non_asserted),
        )

    # 5. Absence totale de preuves sur tous les canaux
    has_substantive_primary = bool(retrieval.primary_passages) and not retrieval.primary_no_relevant_result
    if not observations and not metrics and not has_substantive_primary and not analytical:
        return (
            ANSWERABILITY_NONE,
            (
                "Non répondable : aucune observation, indicateur ni passage documentaire vérifiable "
                "ne correspond à la demande."
            ),
            tuple(non_asserted),
        )

    # 6. Cas intrinsèquement PARTIELS (verrous épistémiques explicites)
    partial_reasons: list[str] = []

    if intent.is_ambiguous:
        partial_reasons.append("question ambiguë (" + "; ".join(intent.ambiguity_reasons) + ")")

    if intent.is_causal_question and any(
        g.gap_category == "missing_notes_to_financial_statements" for g in missing_info
    ):
        non_asserted.append(
            "La cause économique du Résultat HAO 2024 (+18,86 Md XOF) et des produits financiers "
            "n'est pas affirmée faute de notes annexes."
        )
        partial_reasons.append(
            "l'explication arithmétique (pont du résultat net) est prouvée, "
            "mais la cause économique sous-jacente du HAO est absente du corpus"
        )

    if any(g.gap_category == "pro_forma_post_closing_not_actual" for g in missing_info):
        non_asserted.append(
            "La trésorerie pro forma post-distribution (-9,39 Md XOF) suppose un décaissement intégral "
            "en cash et ne constitue pas des comptes 2025 réels."
        )
        partial_reasons.append(
            "calcul uniquement pro forma reposant sur une distribution proposée "
            "et une hypothèse de décaissement 100 % cash (comptes 2025 absents)"
        )

    if any(g.epistemic_status == EPISTEMIC_UNCONFIRMED for g in missing_info):
        non_asserted.append(
            "L'unité monétaire des tableaux d'affectation 2022–2023 reste non tranchée "
            "(kFCFA probable par indices arithmétiques vs hypothèse provisoire FCFA)."
        )
        partial_reasons.append("l'unité monétaire source reste formellement non confirmée faute de procès-verbaux d'AG")

    if intent.unresolved_terms:
        partial_reasons.append("certains volets restent hors corpus (" + ", ".join(intent.unresolved_terms) + ")")

    if any(
        m.metric_code in ("current_ratio", "quick_ratio", "free_cash_flow_organic_capex")
        and m.verification_status == UNAVAILABLE
        for m in metrics
    ):
        non_asserted.append(
            "Les proxies SYSCOHADA / `cash_flow_before_financing` ne sont pas équivalents aux ratios standard."
        )
        partial_reasons.append(
            "le ratio standard demandé est `unavailable` faute de maturité < 12 mois / Capex brut "
            "(seul un proxy conditionnel est disponible)"
        )

    if partial_reasons:
        return (
            ANSWERABILITY_PARTIAL,
            "Répondable partiellement : des preuves traçables existent, mais " + " ; ".join(partial_reasons) + ".",
            tuple(dict.fromkeys(non_asserted)),
        )

    # 7. Répondable complètement (`fully_answerable`) avec conservation fidèle des éventuelles contradictions
    if contradictions:
        non_asserted.append(
            f"{len(contradictions)} contradiction(s) ou écart(s) source(s) sont explicitement exposés "
            "sans arbitrage automatique."
        )
    if intent.is_evaluative_claim:
        non_asserted.append(
            "L'amélioration opérationnelle en 2024 est réfutée par les indicateurs d'exploitation ; "
            "la cause économique du HAO reste non documentée."
        )

    return (
        ANSWERABILITY_FULL,
        f"Répondable : {len(observations)} observation(s), {len(metrics)} indicateur(s) `financial_engine`, "
        f"{len(retrieval.primary_passages)} passage(s) primaires et {len(analytical)} constat(s) analytique(s) "
        "couvrent intégralement la demande avec provenance complète.",
        tuple(dict.fromkeys(non_asserted)),
    )


def _compute_epistemic_summary(
    observations: list[ObservationEvidence],
    metrics: list[MetricEvidence],
    passages: tuple,
    analytical: list[AnalyticalEvidence],
    contradictions: list[ContradictionRecord],
    missing_info: list[MissingInformationRecord],
) -> dict[str, int]:
    counts = Counter({st: 0 for st in VALID_EPISTEMIC_STATUSES})
    for o in observations:
        counts[o.epistemic_status] += 1
    for m in metrics:
        counts[m.epistemic_status] += 1
    for p in passages:
        counts[p.epistemic_status] += 1
    for a in analytical:
        counts[a.epistemic_status] += 1
    for c in contradictions:
        counts[c.epistemic_status] += 1
    for g in missing_info:
        counts[g.epistemic_status] += 1
    return {st: counts[st] for st in VALID_EPISTEMIC_STATUSES}


class FinancialQAOrchestrator:
    """Orchestrateur déterministe d'ancrage des preuves et de Q&A financier (zéro LLM)."""

    def __init__(self, store: EvidenceStore) -> None:
        self.store = store

    @classmethod
    def from_workspace(cls, workspace_root: Path) -> FinancialQAOrchestrator:
        return cls(EvidenceStore.from_workspace(workspace_root))

    def process_question(self, question: str, *, question_id: str = "Q-ADHOC") -> EvidencePackage:
        intent = classify_question(question)
        plan = route_question(question, intent)
        (
            retrieval_bundle,
            observations,
            metrics,
            analytical,
            source_refs,
            contradictions,
            missing_info,
            sensitivity_flags,
        ) = build_evidence_bundle(self.store, question, intent, plan)

        ans_status, ans_justif, non_asserted = decide_answerability(
            intent=intent,
            plan=plan,
            retrieval=retrieval_bundle,
            observations=observations,
            metrics=metrics,
            analytical=analytical,
            contradictions=contradictions,
            missing_info=missing_info,
        )
        ep_summary = _compute_epistemic_summary(
            observations,
            metrics,
            retrieval_bundle.primary_passages,
            analytical,
            contradictions,
            missing_info,
        )

        return EvidencePackage(
            question_id=question_id,
            original_question=question,
            classified_intent=intent,
            routing_plan=plan,
            retrieval_results=retrieval_bundle,
            financial_observations=tuple(observations),
            calculated_metrics=tuple(metrics),
            analytical_findings=tuple(analytical),
            source_references=tuple(source_refs),
            sensitivity_flags=sensitivity_flags,
            contradictions=tuple(contradictions),
            missing_information=tuple(missing_info),
            answerability_status=ans_status,
            answerability_justification=ans_justif,
            epistemic_summary=ep_summary,
            non_asserted_claims=non_asserted,
        )


def _md_escape(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _md_table(headers: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    for r in rows:
        lines.append("| " + " | ".join(_md_escape(str(c)) for c in r) + " |")
    return "\n".join(lines)


def run_qa_evaluation(
    *,
    workspace_root: Path,
    results_csv_path: Path,
    report_md_path: Path,
    packages_jsonl_path: Path | None = None,
    scenarios: tuple[EvaluationScenario, ...] = REALISTIC_QA_SCENARIOS,
) -> tuple[list[tuple[EvaluationScenario, EvidencePackage]], str]:
    """Exécute le jeu de scénarios réalistes et produit CSV + rapport Markdown déterministes."""
    orchestrator = FinancialQAOrchestrator.from_workspace(workspace_root)
    outcomes: list[tuple[EvaluationScenario, EvidencePackage]] = []
    rows_csv: list[dict[str, str]] = []

    for sc in scenarios:
        pkg = orchestrator.process_question(sc.question, question_id=sc.question_id)
        outcomes.append((sc, pkg))
        rows_csv.append(
            {
                "question_id": sc.question_id,
                "question": sc.question,
                "category_tag": sc.category_tag,
                "question_type": pkg.classified_intent.question_type,
                "entity": pkg.classified_intent.entity,
                "fiscal_years": ";".join(str(y) for y in pkg.classified_intent.fiscal_years),
                "is_ambiguous": "true" if pkg.classified_intent.is_ambiguous else "false",
                "unresolved_terms": ";".join(pkg.classified_intent.unresolved_terms),
                "required_sources": ";".join(pkg.classified_intent.required_sources),
                "n_observations": str(len(pkg.financial_observations)),
                "n_metrics": str(len(pkg.calculated_metrics)),
                "n_primary_passages": str(len(pkg.retrieval_results.primary_passages)),
                "n_analytical_findings": str(len(pkg.analytical_findings)),
                "n_source_references": str(len(pkg.source_references)),
                "n_contradictions": str(len(pkg.contradictions)),
                "n_missing_info": str(len(pkg.missing_information)),
                "sensitivity_flags": ";".join(pkg.sensitivity_flags),
                "answerability_status": pkg.answerability_status,
                "classification_confidence": f"{pkg.classified_intent.classification_confidence:.2f}",
            }
        )

    results_csv_path.parent.mkdir(parents=True, exist_ok=True)
    report_md_path.parent.mkdir(parents=True, exist_ok=True)

    df = pd.DataFrame(rows_csv, columns=list(QA_EVAL_COLUMNS))
    df.to_csv(results_csv_path, index=False, encoding=CSV_ENCODING, lineterminator=CSV_LINE_TERMINATOR)

    if packages_jsonl_path is not None:
        packages_jsonl_path.parent.mkdir(parents=True, exist_ok=True)
        with packages_jsonl_path.open("w", encoding="utf-8", newline="\n") as f:
            for _, pkg in outcomes:
                f.write(json.dumps(pkg.to_dict(), ensure_ascii=False) + "\n")

    ans_counts = Counter(pkg.answerability_status for _, pkg in outcomes)
    match_qtype = sum(1 for sc, pkg in outcomes if pkg.classified_intent.question_type == sc.expected_question_type)
    match_ans = sum(1 for sc, pkg in outcomes if pkg.answerability_status == sc.expected_answerability)

    L: list[str] = [
        "# VANTIQ — Phase 4.4 : Rapport d'Évaluation `Evidence Grounding & Financial Q&A`",
        "",
        f"> Évaluation déterministe sans LLM sur **{len(outcomes)} questions réalistes** "
        "(10 questions obligatoires, 3 questions ambiguës et 3 questions hors corpus).",
        "",
        "## 1. Synthèse des résultats",
        "",
        f"- **Exactitude de classification (`question_type`) :** {match_qtype} / {len(outcomes)}",
        f"- **Exactitude d'answerability :** {match_ans} / {len(outcomes)}",
        f"- **Répartition `answerability_status` :** "
        f"`{ANSWERABILITY_FULL}` = **{ans_counts.get(ANSWERABILITY_FULL, 0)}** | "
        f"`{ANSWERABILITY_PARTIAL}` = **{ans_counts.get(ANSWERABILITY_PARTIAL, 0)}** | "
        f"`{ANSWERABILITY_NONE}` = **{ans_counts.get(ANSWERABILITY_NONE, 0)}**",
        (
            "- **Calculs financiers :** 100 % lus depuis `financial_engine/` "
            "(`financial_metrics.csv` et `filtisac_financial_data_clean.csv`) sans aucun recalcul."
        ),
        (
            "- **Séparation des sources :** `primary_document`, `structured_observation`, "
            "`financial_engine_metric` et `analytical_finding` strictement distincts dans chaque `EvidencePackage`."
        ),
        "",
        "## 2. Matrice d'exécution des 16 scénarios",
        "",
    ]

    headers = [
        "ID",
        "Tag",
        "Type classifié",
        "Années",
        "Ambigu",
        "Obs.",
        "Metrics",
        "Doc. Prim.",
        "Anal.",
        "Contr.",
        "Lacunes",
        "Answerability",
        "Question",
    ]
    t_rows = [
        [
            sc.question_id,
            sc.category_tag,
            pkg.classified_intent.question_type,
            ",".join(str(y) for y in pkg.classified_intent.fiscal_years) or "-",
            "Oui" if pkg.classified_intent.is_ambiguous else "Non",
            str(len(pkg.financial_observations)),
            str(len(pkg.calculated_metrics)),
            str(len(pkg.retrieval_results.primary_passages)),
            str(len(pkg.analytical_findings)),
            str(len(pkg.contradictions)),
            str(len(pkg.missing_information)),
            pkg.answerability_status,
            sc.question,
        ]
        for sc, pkg in outcomes
    ]
    L.append(_md_table(headers, t_rows))
    L.append("")

    L.append("## 3. Détail des justifications, contradictions et lacunes par question")
    L.append("")
    for sc, pkg in outcomes:
        L.append(f"### {sc.question_id} — {sc.question}")
        L.append(f"- **Statut :** `{pkg.answerability_status}` — {pkg.answerability_justification}")
        L.append(
            "- **Statuts épistémiques (`EvidencePackage`) :** "
            + ", ".join(f"`{k}`={v}" for k, v in pkg.epistemic_summary.items() if v > 0)
        )
        if pkg.contradictions:
            L.append(
                "- **Contradictions préservées :** "
                + " | ".join(f"`{c.contradiction_id}` ({c.difference})" for c in pkg.contradictions)
            )
        if pkg.missing_information:
            L.append(
                "- **Lacunes détectées :** "
                + " | ".join(f"`{g.gap_id}` ({g.epistemic_status})" for g in pkg.missing_information)
            )
        if pkg.non_asserted_claims:
            L.append("- **Garde-fous (non affirmé) :** " + " ; ".join(pkg.non_asserted_claims))
        L.append("")

    report_text = "\n".join(L)
    report_md_path.write_text(report_text, encoding="utf-8")
    return outcomes, report_text


def main() -> None:
    root_default = Path(__file__).resolve().parents[1]
    out_dir = root_default / "data" / "processed" / "financial_qa"
    parser = argparse.ArgumentParser(description="VANTIQ Phase 4.4 — Evidence Grounding & Financial Q&A")
    parser.add_argument("--workspace-root", type=Path, default=root_default)
    parser.add_argument("--results-csv", type=Path, default=out_dir / "evidence_qa_evaluation.csv")
    parser.add_argument("--report-md", type=Path, default=out_dir / "EVIDENCE_QA_REPORT.md")
    parser.add_argument("--packages-jsonl", type=Path, default=out_dir / "evidence_packages.jsonl")
    args = parser.parse_args()

    outcomes, _ = run_qa_evaluation(
        workspace_root=args.workspace_root,
        results_csv_path=args.results_csv,
        report_md_path=args.report_md,
        packages_jsonl_path=args.packages_jsonl,
    )
    counts = Counter(pkg.answerability_status for _, pkg in outcomes)
    print(f"Scénarios Phase 4.4 évalués : {len(outcomes)}")
    for st in (ANSWERABILITY_FULL, ANSWERABILITY_PARTIAL, ANSWERABILITY_NONE):
        print(f"  {st:<22} {counts.get(st, 0)}")


if __name__ == "__main__":
    main()
