"""Adaptateur multilingue autour du BM25 existant, sans fusionner les index source/analytiques."""

from __future__ import annotations

from dataclasses import dataclass

from document_intelligence.retrieval_models import IndexRetrievalResponse, RetrievalFilters
from document_intelligence.retriever import VARIANT_BM25_METADATA, DualIndexRetriever
from multilingual_v1.financial_terminology import QueryExpansion, expand_query
from multilingual_v1.language_detection import LanguageProfile, detect_language


@dataclass(frozen=True)
class InterlingualSearch:
    target_language: str
    expansion: QueryExpansion
    response: IndexRetrievalResponse

    def to_dict(self) -> dict[str, object]:
        return {
            "target_language": self.target_language,
            "expansion": {
                "source_language": self.expansion.source_language,
                "target_language": self.expansion.target_language,
                "terminology_version": self.expansion.terminology_version,
                "concept_keys": list(self.expansion.concept_keys),
                "added_terms": list(self.expansion.added_terms),
                "withheld_ambiguous_concepts": list(self.expansion.withheld_ambiguous_concepts),
                "warnings": list(self.expansion.warnings),
            },
            "response": {
                "query": self.response.query,
                "source_kind": self.response.source_kind,
                "results": [p.to_dict() for p in self.response.results],
                "no_relevant_result": self.response.no_relevant_result,
                "abstention_reason": self.response.abstention_reason,
            },
        }


@dataclass(frozen=True)
class MultilingualRetrievalResponse:
    original_query: str
    query_language: LanguageProfile
    searches: tuple[InterlingualSearch, ...]
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "original_query": self.original_query,
            "query_language": self.query_language.to_dict(),
            "searches": [s.to_dict() for s in self.searches],
            "warnings": list(self.warnings),
        }


class MultilingualRetriever:
    """Effectue les recherches linguistiques comme pistes séparées, avec les IDs BM25 historiques."""

    def __init__(self, retriever: DualIndexRetriever) -> None:
        self.retriever = retriever

    def search_primary(
        self,
        query: str,
        *,
        top_k: int = 5,
        filters: RetrievalFilters | None = None,
        framework: str | None = None,
        variant_id: str = VARIANT_BM25_METADATA,
    ) -> MultilingualRetrievalResponse:
        profile = detect_language(query)
        warnings: list[str] = []
        if profile.language not in {"fr", "en"}:
            base = self.retriever.search_primary(query, top_k=top_k, variant_id=variant_id, filters=filters)
            expansion = expand_query(
                query,
                source_language="unknown",
                target_language="unknown",
                framework=framework,
            )
            return MultilingualRetrievalResponse(
                query,
                profile,
                (InterlingualSearch("unknown", expansion, base),),
                ("Langue de requête trop incertaine pour une expansion interlingue.",),
            )

        targets = (profile.language, "en" if profile.language == "fr" else "fr")
        searches: list[InterlingualSearch] = []
        for target in targets:
            expansion = expand_query(
                query, source_language=profile.language, target_language=target, framework=framework
            )
            target_filters = filters
            response = self.retriever.search_primary(
                expansion.expanded_query,
                top_k=top_k,
                variant_id=variant_id,
                filters=target_filters,
                min_topical_coverage=0.08 if expansion.added_terms else 0.16,
            )
            searches.append(InterlingualSearch(target, expansion, response))
            warnings.extend(expansion.warnings)

        return MultilingualRetrievalResponse(query, profile, tuple(searches), tuple(dict.fromkeys(warnings)))

    def search_analytical(
        self,
        query: str,
        *,
        top_k: int = 5,
        filters: RetrievalFilters | None = None,
        framework: str | None = None,
        variant_id: str = VARIANT_BM25_METADATA,
    ) -> MultilingualRetrievalResponse:
        """Même stratégie sur l'index analytique, distinct de la recherche primaire."""
        profile = detect_language(query)
        if profile.language not in {"fr", "en"}:
            response = self.retriever.search_analytical(query, top_k=top_k, variant_id=variant_id, filters=filters)
            expansion = expand_query(
                query,
                source_language="unknown",
                target_language="unknown",
            )
            return MultilingualRetrievalResponse(
                query,
                profile,
                (InterlingualSearch("unknown", expansion, response),),
                ("Langue de requête trop incertaine pour une expansion interlingue.",),
            )
        targets = (profile.language, "en" if profile.language == "fr" else "fr")
        searches = []
        warnings = []
        for target in targets:
            expansion = expand_query(
                query,
                source_language=profile.language,
                target_language=target,
                framework=framework,
            )
            response = self.retriever.search_analytical(
                expansion.expanded_query, top_k=top_k, variant_id=variant_id, filters=filters,
                min_topical_coverage=0.08 if expansion.added_terms else 0.16,
            )
            searches.append(InterlingualSearch(target, expansion, response))
            warnings.extend(expansion.warnings)
        return MultilingualRetrievalResponse(query, profile, tuple(searches), tuple(dict.fromkeys(warnings)))

