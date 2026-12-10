"""Adaptateur bilingue pour Financial QA ; la langue de réponse est une préférence de présentation."""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Protocol

from financial_qa.evidence_models import EvidenceLanguageRecord, EvidencePackage
from multilingual_v1.financial_terminology import QueryExpansion, expand_query
from multilingual_v1.language_detection import (
    LanguageProfile,
    aggregate_language_profiles,
    detect_language,
)


class QAProcessor(Protocol):
    def process_question(self, question: str, *, question_id: str = "Q-ADHOC") -> EvidencePackage: ...


@dataclass(frozen=True)
class MultilingualQAResult:
    original_question: str
    question_language: LanguageProfile
    response_language: str
    terminology_expansion: QueryExpansion
    evidence_package: EvidencePackage
    evidence_languages: tuple[EvidenceLanguageRecord, ...]
    translation_engine_status: str = "not_configured"

    def to_dict(self) -> dict[str, object]:
        return {
            "original_question": self.original_question,
            "question_language": self.question_language.to_dict(),
            "response_language": self.response_language,
            "terminology_expansion": {
                "version": self.terminology_expansion.terminology_version,
                "concept_keys": list(self.terminology_expansion.concept_keys),
                "added_terms": list(self.terminology_expansion.added_terms),
                "withheld_ambiguous_concepts": list(self.terminology_expansion.withheld_ambiguous_concepts),
                "warnings": list(self.terminology_expansion.warnings),
            },
            "evidence_languages": [
                {
                    "evidence_id": e.evidence_id,
                    "document": e.document,
                    "page_number": e.page_number,
                    "language": e.language,
                    "confidence": e.confidence,
                    "human_review_required": e.human_review_required,
                }
                for e in self.evidence_languages
            ],
            "translation_engine_status": self.translation_engine_status,
            "evidence_package": self.evidence_package.to_dict(),
        }


class MultilingualFinancialQA:
    def __init__(self, processor: QAProcessor, *, language_metadata_path: Path | None = None) -> None:
        self.processor = processor
        self.source_profiles: dict[str, LanguageProfile] = {}
        metadata_path = language_metadata_path or (
            Path.cwd()
            / "data/processed/document_intelligence/multilingual_v1/language_metadata.jsonl"
        )
        if metadata_path.is_file():
            profiles_by_source: dict[str, list[LanguageProfile]] = {}
            for line in metadata_path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                record = json.loads(line)
                source_file = str(record.get("source_file") or "")
                if record.get("record_kind") != "page_language" or not source_file:
                    continue
                profiles_by_source.setdefault(source_file, []).append(
                    LanguageProfile(
                        language=str(record.get("detected_language") or "unknown"),
                        confidence=float(record.get("confidence") or 0.0),
                        detector_version=str(record.get("detector_version") or ""),
                        method=str(record.get("method") or ""),
                        human_review_required=bool(record.get("human_review_required", True)),
                        french_marker_count=int(record.get("french_marker_count") or 0),
                        english_marker_count=int(record.get("english_marker_count") or 0),
                        lexical_token_count=int(record.get("lexical_token_count") or 0),
                    )
                )
            self.source_profiles = {
                source_file: aggregate_language_profiles(profiles)
                for source_file, profiles in profiles_by_source.items()
            }

    def process_question(
        self,
        question: str,
        *,
        response_language: str,
        question_id: str = "Q-ADHOC",
        framework: str | None = None,
    ) -> MultilingualQAResult:
        if response_language not in {"fr", "en"}:
            raise ValueError("response_language doit valoir 'fr' ou 'en'.")
        question_profile = detect_language(question)
        if question_profile.language == "en":
            expansion = expand_query(question, source_language="en", target_language="fr", framework=framework)
        elif question_profile.language == "fr":
            expansion = expand_query(question, source_language="fr", target_language="en", framework=framework)
        else:
            expansion = expand_query(
                question,
                source_language=question_profile.language,
                target_language=response_language,
                framework=framework,
            )

        # Seul le lexique ajoute des alias de recherche, aucune traduction de phrase n'est produite.
        enriched_question = expansion.expanded_query
        package = self.processor.process_question(enriched_question, question_id=question_id)
        passage_profiles: list[EvidenceLanguageRecord] = []
        profile_by_source: dict[str, LanguageProfile] = {}
        for passage in package.retrieval_results.primary_passages:
            language = detect_language(passage.excerpt)
            profile_by_source[passage.document] = language
            passage_profiles.append(
                EvidenceLanguageRecord(
                    evidence_id=passage.passage_id,
                    document=passage.document,
                    page_number=passage.page_number,
                    language=language.language,
                    confidence=language.confidence,
                    human_review_required=language.human_review_required or passage.needs_human_review,
                )
            )

        source_items = [
            *((obs.evidence_id, obs.document, obs.page_number) for obs in package.financial_observations),
            *(
                (metric.metric_evidence_id, metric.document, metric.page_number)
                for metric in package.calculated_metrics
            ),
            *((finding.finding_id, finding.document, finding.page_number) for finding in package.analytical_findings),
            *((ref.ref_id, ref.document, ref.page_number) for ref in package.source_references),
        ]
        for evidence_id, document, page_number in source_items:
            if any(item.evidence_id == evidence_id for item in passage_profiles):
                continue
            source_profiles = [
                profile_by_source.get(source, self.source_profiles.get(source, detect_language("")))
                for source in document.split(";")
                if source in profile_by_source or source in self.source_profiles
            ]
            evidence_profile = (
                aggregate_language_profiles(source_profiles) if source_profiles else detect_language("")
            )
            passage_profiles.append(
                EvidenceLanguageRecord(
                    evidence_id=evidence_id,
                    document=document,
                    page_number=page_number,
                    language=evidence_profile.language,
                    confidence=evidence_profile.confidence,
                    human_review_required=evidence_profile.human_review_required,
                )
            )

        package = replace(
            package,
            original_question=question,
            question_language=question_profile.language,
            question_language_confidence=question_profile.confidence,
            response_language=response_language,
            evidence_languages=tuple(passage_profiles),
        )
        return MultilingualQAResult(
            original_question=question,
            question_language=question_profile,
            response_language=response_language,
            terminology_expansion=expansion,
            evidence_package=package,
            evidence_languages=tuple(passage_profiles),
        )

