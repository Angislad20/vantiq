"""VANTIQ — Phase 4.4 : Evidence Grounding & Financial Q&A Architecture (sans LLM)."""

from __future__ import annotations

from typing import Any

from financial_qa.evidence_models import (
    ANSWERABILITY_FULL,
    ANSWERABILITY_NONE,
    ANSWERABILITY_PARTIAL,
    EPISTEMIC_ABSENT,
    EPISTEMIC_CONDITIONAL,
    EPISTEMIC_CONFIRMED,
    EPISTEMIC_CONTRADICTORY,
    EPISTEMIC_UNCONFIRMED,
    QTYPE_ANALYTICAL_FINDING,
    QTYPE_CROSS_SOURCE,
    QTYPE_DATA_AVAILABILITY,
    QTYPE_DOCUMENT_FACT,
    QTYPE_FINANCIAL_METRIC,
    QTYPE_FINANCIAL_RATIO,
    QTYPE_FINANCIAL_TREND,
    ClassifiedIntent,
    EvidencePackage,
    RoutingPlan,
)

__all__ = [
    "ANSWERABILITY_FULL",
    "ANSWERABILITY_NONE",
    "ANSWERABILITY_PARTIAL",
    "EPISTEMIC_ABSENT",
    "EPISTEMIC_CONDITIONAL",
    "EPISTEMIC_CONFIRMED",
    "EPISTEMIC_CONTRADICTORY",
    "EPISTEMIC_UNCONFIRMED",
    "QTYPE_ANALYTICAL_FINDING",
    "QTYPE_CROSS_SOURCE",
    "QTYPE_DATA_AVAILABILITY",
    "QTYPE_DOCUMENT_FACT",
    "QTYPE_FINANCIAL_METRIC",
    "QTYPE_FINANCIAL_RATIO",
    "QTYPE_FINANCIAL_TREND",
    "ClassifiedIntent",
    "EvidencePackage",
    "FinancialQAOrchestrator",
    "RoutingPlan",
    "classify_question",
    "route_question",
    "run_qa_evaluation",
]


def __getattr__(name: str) -> Any:
    if name in {"FinancialQAOrchestrator", "run_qa_evaluation"}:
        from financial_qa import qa_orchestrator

        return getattr(qa_orchestrator, name)
    if name == "classify_question":
        from financial_qa import question_classifier

        return question_classifier.classify_question
    if name == "route_question":
        from financial_qa import source_router

        return source_router.route_question
    raise AttributeError(f"module 'financial_qa' has no attribute {name!r}")
