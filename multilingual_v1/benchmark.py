"""Petit benchmark reproductible FR/EN sur le corpus FILTISAC et un extrait CRH authentique."""

from __future__ import annotations

import argparse
import csv
import json
from datetime import UTC, datetime
from pathlib import Path

from document_intelligence.chunk_models import CONTENT_FINANCIAL_TABLE, EMPTY_STRUCTURED_LINK, DocumentChunk
from document_intelligence.models import METHOD_PYMUPDF, QUALITY_HIGH
from document_intelligence.retrieval_models import RetrievalFilters
from document_intelligence.retriever import DualIndexRetriever, load_chunks_from_jsonl
from multilingual_v1 import MULTILINGUAL_SCHEMA_VERSION
from multilingual_v1.language_detection import detect_language
from multilingual_v1.retrieval import MultilingualRetriever


def load_reference_chunk(workspace_root: Path) -> DocumentChunk:
    fixture_path = workspace_root / "data/reference/multilingual_v1/crh_2024_ifrs_income_statement_excerpt.json"
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    lines = ["Consolidated Income Statement for the financial year ended December 31, 2024", "2024 $m 2023 $m"]
    lines.extend(f"{r['label']} {r['2024']} {r['2023']}" for r in fixture["rows"])
    text = "\n".join(lines)
    return DocumentChunk(
        chunk_id="CHK-CRH-IFRS-2024-P043-C001",
        document_id=fixture["corpus_id"],
        entity_id="CRH_PLC",
        entity_name=fixture["issuer"],
        fiscal_year=2024,
        document_type="annual_report",
        source_file=fixture["source_url"],
        page_number=int(fixture["pdf_page_number"]),
        section_title=fixture["section"],
        subsection_title="",
        content_type=CONTENT_FINANCIAL_TABLE,
        extraction_method=METHOD_PYMUPDF,
        extraction_quality=QUALITY_HIGH,
        needs_human_review=False,
        raw_text_hash="reference-transcription",
        normalized_page_hash="reference-transcription",
        chunk_text=text,
        chunk_hash="reference-transcription",
        chunk_index=0,
        total_chunks=1,
        created_at="2026-12-09T00:00:00Z",
        char_count=len(text),
        word_count=len(text.split()),
        line_count=len(text.splitlines()),
        layout_mode="single_stream",
        layout_column=0,
        visual_render_path="",
        page_store_path=fixture_path.as_posix(),
        table_structure=None,
        structured_data_link=EMPTY_STRUCTURED_LINK,
        warnings=("Transcription de l'extrait cité dans le manifeste; PDF source non copié localement.",),
        detected_language="en",
        language_confidence=0.95,
        language_detector_version="vantiq-heuristic-fr-en-1.0.0",
        language_review_required=False,
    )


def run_benchmark(workspace_root: Path) -> list[dict[str, object]]:
    root = workspace_root / "data/processed/document_intelligence"
    french_chunks = load_chunks_from_jsonl(root / "document_chunks.jsonl")
    chunks = [*french_chunks, load_reference_chunk(workspace_root)]
    adapter = MultilingualRetriever(DualIndexRetriever(chunks))
    cases = (
        (
            "EN_TO_EN",
            "What was operating profit in 2024?",
            "en",
            "CRH_PLC",
            "CRH_IFRS_AR_2024_PDF_PAGE_043",
        ),
        ("EN_TO_FR", "What was operating profit in 2024?", "fr", "FILTISAC_CI", "FILTISAC_CI"),
        (
            "FR_TO_FR",
            "Quel était le résultat d'exploitation en 2024 ?",
            "fr",
            "FILTISAC_CI",
            "FILTISAC_CI",
        ),
        (
            "FR_TO_EN",
            "Quel était le résultat d'exploitation en 2024 ?",
            "en",
            "CRH_PLC",
            "CRH_IFRS_AR_2024_PDF_PAGE_043",
        ),
    )
    output: list[dict[str, object]] = []
    for case_id, question, expected_language, expected_entity, expected_document in cases:
        if expected_entity == "FILTISAC_CI":
            expected_document = next(
                c.document_id for c in french_chunks if c.entity_id == expected_entity and c.fiscal_year == 2024
            )
        profile = detect_language(question)
        result = adapter.search_primary(
            question,
            top_k=5,
            filters=RetrievalFilters(
                entity_id=expected_entity,
                fiscal_years=(2024,),
                languages=(expected_language,),
            ),
            framework="IFRS" if expected_entity == "CRH_PLC" else "SYSCOHADA",
        )
        passages = [p for search in result.searches for p in search.response.results]
        hits = [p for p in passages if p.document_id.startswith(expected_document)]
        expansion_terms = sorted({term for search in result.searches for term in search.expansion.added_terms})
        output.append(
            {
                "benchmark_version": MULTILINGUAL_SCHEMA_VERSION,
                "case_id": case_id,
                "question": question,
                "expected_query_language": "en" if case_id.startswith("EN") else "fr",
                "detected_query_language": profile.language,
                "expected_source_language": expected_language,
                "expected_entity_id": expected_entity,
                "expected_document_id": expected_document,
                "hit_at_5": bool(hits),
                "returned_document_ids": ";".join(dict.fromkeys(p.document_id for p in passages)),
                "returned_passage_ids": ";".join(dict.fromkeys(p.passage_id for p in passages)),
                "expanded_terms": ";".join(expansion_terms),
                "query_language_confidence": profile.confidence,
            }
        )
    return output


def write_benchmark(workspace_root: Path, output_dir: Path) -> list[dict[str, object]]:
    rows = run_benchmark(workspace_root)
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / "retrieval_benchmark_results.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    passed = sum(bool(row["hit_at_5"]) for row in rows)
    cross_rows = [row for row in rows if row["case_id"] in {"EN_TO_FR", "FR_TO_EN"}]
    cross_passed = sum(bool(row["hit_at_5"]) for row in cross_rows)
    lines = [
        "# VANTIQ — Évaluation multilingue Phase 4.5",
        "",
        f"- Version : `{MULTILINGUAL_SCHEMA_VERSION}`",
        f"- Exécution UTC : `{datetime.now(UTC).replace(microsecond=0).isoformat()}`",
        f"- Cas de retrieval : **{passed}/{len(rows)} Hit@5**",
        f"- Cas interlingues : **{cross_passed}/{len(cross_rows)} Hit@5**",
        "- Métriques : langue de question, langue source, entité et document attendus ; "
        "résultats détaillés dans `retrieval_benchmark_results.csv`.",
        "",
        "## Résultats",
        "",
        "| Cas | Langue question → source | Détection | Hit@5 | Document source retourné |",
        "|---|---|---:|---:|---|",
    ]
    for row in rows:
        lines.append(
            f"| `{row['case_id']}` | {row['expected_query_language']} → {row['expected_source_language']} "
            f"| `{row['detected_query_language']}` | {'oui' if row['hit_at_5'] else 'non'} "
            f"| `{row['returned_document_ids'] or '—'}` |"
        )
    lines.extend(
        [
            "",
            "## Limites",
            "",
            "- Le passage anglais est un extrait authentique du rapport annuel IFRS CRH publié, avec son URL "
            "et sa page dans `data/reference/multilingual_v1/`. Le PDF complet n'est pas local ; le benchmark valide "
            "la détection/recherche lexicale, pas l'extraction ou l'OCR anglais du PDF.",
            "- Le test français utilise le corpus primaire FILTISAC 2022–2024 déjà présent. La page OCR 2023 est "
            "conservée dans le corpus historique, mais les quatre scénarios de retrieval ciblent les tableaux 2024.",
            "- Quatre requêtes ciblées ne constituent pas une mesure statistique de qualité de production. Les taux "
            "sont propres à ces exemples et ne doivent pas être généralisés.",
            "- Les alias `contextual` servent au retrieval uniquement ; ils n'attestent aucune équivalence entre "
            "agrégats IFRS et SYSCOHADA.",
            "",
        ]
    )
    (output_dir / "MULTILINGUAL_BENCHMARK_REPORT.md").write_text("\n".join(lines), encoding="utf-8")
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    output_dir = args.output_dir or (
        args.workspace / "data/processed/document_intelligence/multilingual_v1"
    )
    rows = write_benchmark(args.workspace, output_dir)
    print(f"Benchmark: {sum(bool(r['hit_at_5']) for r in rows)}/{len(rows)} Hit@5")
    print(f"Résultats : {output_dir}")


if __name__ == "__main__":
    main()

