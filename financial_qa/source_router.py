"""Routeur déterministe des sources financières et documentaires (Phase 4.4).

Applique les règles d'autorité VANTIQ :
    - Les grandeurs chiffrées publiées proviennent des `Observation` de `filtisac_financial_data_clean.csv` ;
    - Les ratios, agrégats et évolutions proviennent exclusivement des `MetricRecord` de `financial_engine/` ;
    - Les passages textuels et contextes publiés proviennent de l'index `primary_document` ;
    - Les anomalies (`A001`–`A012`), contrôles Phase 2 et dossiers `ISSUE-*` proviennent de l'index
      `analytical_finding` et de `financial_validation_checks.csv` ;
    - Aucune conclusion analytique n'est jamais confondue avec un texte publié.
"""

from __future__ import annotations

from document_intelligence.retriever import infer_query_metadata_hints
from financial_qa.evidence_models import (
    QTYPE_ANALYTICAL_FINDING,
    QTYPE_CROSS_SOURCE,
    QTYPE_DATA_AVAILABILITY,
    QTYPE_DOCUMENT_FACT,
    QTYPE_FINANCIAL_METRIC,
    QTYPE_FINANCIAL_RATIO,
    QTYPE_FINANCIAL_TREND,
    ClassifiedIntent,
    RoutingPlan,
)
from financial_qa.question_classifier import KNOWN_CORPUS_YEARS

STANDARD_PROHIBITIONS: tuple[str, ...] = (
    "Ne jamais recalculer les ratios financiers en dehors de `financial_engine/`.",
    "Ne jamais modifier ni corriger automatiquement une valeur publiée ou une anomalie source.",
    "Ne jamais confondre `primary_document` (publié) et `analytical_finding` (conclusions VANTIQ).",
    "Ne jamais présenter une hypothèse économique non documentée comme une cause confirmée.",
)


def route_question(question: str, intent: ClassifiedIntent) -> RoutingPlan:
    """Construit un plan d'interrogation déterministe et auditable à partir de `ClassifiedIntent`."""
    rationale: list[str] = []
    _, sec_hints = infer_query_metadata_hints(question)

    # Si l'entité ou la totalité des exercices mentionnés sont hors périmètre,
    # ne pas interroger le corpus FILTISAC comme s'il contenait ces données.
    if intent.entity_status == "out_of_corpus":
        rationale.append(f"Entité hors périmètre ({intent.entity}) : aucune donnée FILTISAC ne doit être substituée.")
        return RoutingPlan(
            question_type=intent.question_type,
            consult_financial_observations=False,
            consult_financial_metrics=False,
            consult_financial_analysis=False,
            consult_validation_checks=False,
            consult_primary_documents=False,
            consult_analytical_findings=False,
            primary_top_k=0,
            analytical_top_k=0,
            target_fiscal_years=(),
            include_comparative_years=False,
            primary_section_hints=sec_hints,
            routing_rationale=tuple(rationale),
            prohibitions=STANDARD_PROHIBITIONS,
        )

    if intent.out_of_scope_years and not intent.fiscal_years:
        rationale.append(
            f"Exercice(s) hors périmètre {intent.out_of_scope_years} : "
            "les données 2021–2024 ne peuvent pas servir de substitut."
        )
        return RoutingPlan(
            question_type=intent.question_type,
            consult_financial_observations=False,
            consult_financial_metrics=False,
            consult_financial_analysis=False,
            consult_validation_checks=False,
            consult_primary_documents=False,
            consult_analytical_findings=False,
            primary_top_k=0,
            analytical_top_k=0,
            target_fiscal_years=(),
            include_comparative_years=False,
            primary_section_hints=sec_hints,
            routing_rationale=tuple(rationale),
            prohibitions=STANDARD_PROHIBITIONS,
        )

    if intent.fiscal_years:
        target_years = intent.fiscal_years
        # Pour les analyses transversales / causales portant uniquement sur N, inclure N-1 pour contexte comparatif
        if (
            intent.question_type in (QTYPE_CROSS_SOURCE,)
            and len(target_years) == 1
            and (target_years[0] - 1) in KNOWN_CORPUS_YEARS
        ):
            target_years = (target_years[0] - 1, target_years[0])
            rationale.append(
                f"Ajout de l'exercice comparatif N-1 ({target_years[0]}) "
                f"pour contextualiser l'analyse {target_years[1]}."
            )
    else:
        target_years = KNOWN_CORPUS_YEARS

    include_comp = 2021 in target_years

    consult_obs = False
    consult_metrics = False
    consult_analysis = False
    consult_checks = False
    consult_primary = True
    consult_analytical = False
    prim_k = 5
    anal_k = 4

    qtype = intent.question_type
    if qtype == QTYPE_FINANCIAL_METRIC:
        consult_obs = True
        consult_metrics = bool(intent.requested_calculated_codes)
        consult_checks = True
        consult_analytical = bool(intent.requested_observation_codes)
        rationale.append(
            "Routage `financial_metric` : priorité aux observations normalisées `filtisac_financial_data_clean.csv` "
            "complétées par les passages PDF sources (`primary_document`)."
        )
    elif qtype == QTYPE_FINANCIAL_RATIO:
        consult_obs = True
        consult_metrics = True
        consult_checks = True
        consult_analytical = True
        rationale.append(
            "Routage `financial_ratio` : lecture directe des indicateurs validés de `financial_engine/`, "
            "traçabilité vers les observations numérateur/dénominateur et les tableaux PDF sources."
        )
    elif qtype == QTYPE_FINANCIAL_TREND:
        consult_obs = True
        consult_metrics = True
        consult_analysis = True
        consult_checks = True
        consult_analytical = True
        prim_k = 6
        rationale.append(
            "Routage `financial_trend` : mobilisation multi-exercices des variations/taux de `financial_engine/`, "
            "des séries primaires et des alertes d'écarts inter-documents."
        )
    elif qtype == QTYPE_DOCUMENT_FACT:
        consult_obs = bool(intent.requested_observation_codes)
        consult_metrics = bool(intent.requested_calculated_codes)
        consult_checks = True
        consult_analytical = intent.requires_cross_source_analysis
        rationale.append(
            "Routage `document_fact` : interrogation de l'index `primary_document` (chunks Phase 4.2) et "
            "correspondance structurée vers les observations/anomalies si une rubrique comptable est ciblée."
        )
    elif qtype == QTYPE_ANALYTICAL_FINDING:
        consult_obs = True
        consult_metrics = bool(intent.requested_calculated_codes)
        consult_checks = True
        consult_analytical = True
        anal_k = 5
        rationale.append(
            "Routage `analytical_finding` : interrogation conjointe de l'index analytique (`A001`–`A012`, `ISSUE-*`), "
            "des contrôles Phase 2 et des passages sources `primary_document` en maintenant leur séparation."
        )
    elif qtype == QTYPE_CROSS_SOURCE:
        consult_obs = True
        consult_metrics = True
        consult_analysis = True
        consult_checks = True
        consult_analytical = True
        prim_k = 6
        anal_k = 5
        rationale.append(
            "Routage `cross_source_analysis` : mobilisation complète des 4 couches (observations, `financial_engine/`, "
            "`primary_document`, `analytical_finding`) avec contrôle des lacunes causales."
        )
    elif qtype == QTYPE_DATA_AVAILABILITY:
        consult_obs = True
        consult_metrics = True
        consult_analysis = True
        consult_checks = True
        consult_analytical = True
        consult_primary = True
        rationale.append(
            "Routage `data_availability` : inventaire déterministe depuis les indicateurs `unavailable`/`excluded`, "
            "les 35 contrôles `not_executable` de Phase 2 et les anomalies documentaires ouvertes."
        )

    return RoutingPlan(
        question_type=qtype,
        consult_financial_observations=consult_obs,
        consult_financial_metrics=consult_metrics,
        consult_financial_analysis=consult_analysis,
        consult_validation_checks=consult_checks,
        consult_primary_documents=consult_primary,
        consult_analytical_findings=consult_analytical,
        primary_top_k=prim_k,
        analytical_top_k=anal_k,
        target_fiscal_years=target_years,
        include_comparative_years=include_comp,
        primary_section_hints=sec_hints,
        routing_rationale=tuple(rationale),
        prohibitions=STANDARD_PROHIBITIONS,
    )
