"""Tests HTTP des contrats API, sans chargement du corpus réel."""

from __future__ import annotations

from types import SimpleNamespace

from fastapi.testclient import TestClient

from vantiq_api.main import create_app


class StubService:
    provider_config = SimpleNamespace(provider_id="fake", model_id="fake-deterministic-v1")

    def companies(self):
        return (SimpleNamespace(entity_id="ENTITY-1", name="Société exemple", fiscal_years=(2023, 2024)),)

    def metrics(self, entity_id: str, fiscal_year: int | None = None, *, all_years: bool = False):
        if entity_id != "ENTITY-1" or (not all_years and fiscal_year not in (None, 2023, 2024)):
            from vantiq_app.service import UnknownEntityError

            raise UnknownEntityError(entity_id)
        return (
            SimpleNamespace(
                entity_id=entity_id,
                fiscal_year=fiscal_year or 2024,
                category="profitability",
                metric_code="revenue",
                label="Chiffre d’affaires",
                value="1000",
                unit="kFCFA",
                formula="revenue",
                quality_status="verified",
                quality_notes="",
                source_observation_ids=("OBS-1",),
                source_documents=("report.pdf",),
            ),
        )

    def due_diligence(self, entity_id: str):
        if entity_id != "ENTITY-1":
            from vantiq_app.service import UnknownEntityError

            raise UnknownEntityError(entity_id)
        finding = SimpleNamespace(
            finding_type="further_investigation",
            fiscal_years=(2024,),
            metric_codes=("net_margin",),
            observation_ids=("OBS-1",),
            title="Résultat HAO dominant en 2024",
            explanation="Le résultat HAO dépasse le résultat d'exploitation.",
        )
        return SimpleNamespace(
            entity_id=entity_id,
            entity_name="Société exemple",
            fiscal_years=(2023, 2024),
            investment_readiness_status="investigation_required",
            readiness_summary="Revue complémentaire requise.",
            quality_summary=SimpleNamespace(reliable=10, conditional=4, unavailable=2, excluded=0, total=16),
            improvements=(),
            deteriorations=(),
            trend_breaks=(),
            accounting_cash_divergences=(),
            unusual_movements=(),
            further_investigations=(finding,),
        )

    def ask(self, question: str, *, response_language: str | None = None):
        citation = SimpleNamespace(
            citation_id="CIT-1",
            marker="[1]",
            evidence_id="EV-1",
            evidence_kind="published_fact",
            document_name="report.pdf",
            document_id="DOC-1",
            page_number=4,
            fiscal_year=2024,
            section="Résultat",
            language="fr",
            extraction_method="text_layer",
            display_text="report.pdf, 2024, p. 4",
            limited_metadata=False,
        )
        final = SimpleNamespace(
            request_id="REQ-1",
            response_language=response_language or "fr",
            answerability_status="fully_answerable",
            status="rendered",
            text=(
                "The report supports the published figure. [1]"
                if response_language == "en"
                else "Le rapport confirme la valeur publiée. [1]"
            ),
            validation_status="valid",
            semantic_review_required=True,
            citations=(citation,),
            warnings=(),
            error_codes=(),
        )
        evidence = SimpleNamespace(
            citation=citation,
            excerpt="Une observation source synthétique.",
            epistemic_status="confirmed",
            verification_status="verified",
            reliability_level="high",
        )
        return SimpleNamespace(
            original_question=question,
            question_language="fr",
            response_language=response_language or "fr",
            final_answer=final,
            evidence=(evidence,),
        )


def test_health_and_corpus_routes_return_public_contracts() -> None:
    client = TestClient(create_app(service=StubService()))

    assert client.get("/api/v1/health").json() == {
        "status": "ready",
        "service": "vantiq",
        "generation_provider": "fake",
        "generation_model": "fake-deterministic-v1",
        "supported_providers": ["fake", "deterministic", "ollama", "openai", "anthropic"],
    }
    companies = client.get("/api/v1/companies")
    assert companies.status_code == 200
    assert companies.json()[0]["fiscal_years"] == [2023, 2024]

    metrics = client.get("/api/v1/companies/ENTITY-1/metrics?fiscal_year=2024")
    assert metrics.status_code == 200
    assert metrics.json()[0]["unit"] == "kFCFA"
    assert metrics.json()[0]["source_observation_ids"] == ["OBS-1"]


def test_question_route_returns_deterministic_answer_and_citations() -> None:
    client = TestClient(create_app(service=StubService()))

    response = client.post(
        "/api/v1/questions",
        json={"question": "Quel chiffre est publié ?", "response_language": "en"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["answer"].startswith("The report supports")
    assert body["response_language"] == "en"
    assert body["status"] == "rendered"
    assert body["citations"][0]["evidence_id"] == "EV-1"
    assert body["evidence"][0]["citation_id"] == "CIT-1"
    assert "raw" not in body


def test_unavailable_corpus_is_reported_without_exposing_startup_details() -> None:
    def broken_factory():
        raise RuntimeError("synthetic startup detail")

    with TestClient(create_app(service_factory=broken_factory)) as client:
        assert client.get("/api/v1/health").json()["status"] == "not_ready"
        response = client.get("/api/v1/companies")

    assert response.status_code == 503
    assert "synthetic startup detail" not in response.text


def test_question_request_rejects_blank_or_extra_fields() -> None:
    client = TestClient(create_app(service=StubService()))

    assert client.post("/api/v1/questions", json={"question": "  "}).status_code == 422
    assert client.post(
        "/api/v1/questions",
        json={"question": "Question valide", "financial_context": "do not accept"},
    ).status_code == 422


def test_due_diligence_route_returns_executive_analysis_and_404_for_unknown() -> None:
    client = TestClient(create_app(service=StubService()))

    response = client.get("/api/v1/companies/ENTITY-1/due-diligence")
    assert response.status_code == 200
    body = response.json()
    assert body["investment_readiness_status"] == "investigation_required"
    assert body["quality_summary"]["reliable"] == 10
    assert body["further_investigations"][0]["title"] == "Résultat HAO dominant en 2024"

    missing = client.get("/api/v1/companies/UNKNOWN/due-diligence")
    assert missing.status_code == 404
