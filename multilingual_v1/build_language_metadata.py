"""Génère des profils linguistiques en sidecar, sans réécrire les artefacts historiques."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from multilingual_v1 import LANGUAGE_DETECTOR_VERSION, MULTILINGUAL_SCHEMA_VERSION
from multilingual_v1.language_detection import aggregate_language_profiles, detect_language


def build_language_metadata(workspace_root: Path, output_path: Path | None = None) -> list[dict[str, object]]:
    root = workspace_root / "data" / "processed" / "document_intelligence"
    page_path = root / "extracted_pages.jsonl"
    chunk_path = root / "document_chunks.jsonl"
    if not page_path.is_file() or not chunk_path.is_file():
        raise FileNotFoundError(
            "Les artefacts Phase 4.1/4.2 extracted_pages.jsonl et document_chunks.jsonl sont requis."
        )

    page_records: list[dict[str, object]] = []
    by_document: dict[str, list[object]] = {}
    for line in page_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        profile = detect_language(str(record.get("raw_text") or ""))
        document_id = str(record.get("document_id") or "")
        page_number = int(record.get("page_number") or 0)
        by_document.setdefault(document_id, []).append(profile)
        page_records.append(
            {
                "schema_version": MULTILINGUAL_SCHEMA_VERSION,
                "record_kind": "page_language",
                "document_id": document_id,
                "source_file": str(record.get("source_file") or ""),
                "page_number": page_number,
                "raw_text_hash": str(record.get("raw_text_hash") or ""),
                **profile.to_dict(),
                "detected_language": profile.language,
                # Distinguer la langue demandée à l’OCR, celle utilisée et celle détectée.
                "ocr_requested_language": str(record.get("ocr_requested_language") or ""),
                "ocr_language_used": str(record.get("ocr_language") or ""),
                "ocr_engine": str(record.get("ocr_engine") or ""),
                "ocr_engine_version": str(record.get("ocr_engine_version") or ""),
                "ocr_dpi": record.get("ocr_dpi"),
            }
        )

    document_records: list[dict[str, object]] = []
    for document_id, profiles in sorted(by_document.items()):
        profile = aggregate_language_profiles(profiles)
        document_records.append(
            {
                "schema_version": MULTILINGUAL_SCHEMA_VERSION,
                "record_kind": "document_language",
                "document_id": document_id,
                **profile.to_dict(),
                "detected_language": profile.language,
            }
        )

    chunk_records: list[dict[str, object]] = []
    for line in chunk_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        profile = detect_language(str(record.get("chunk_text") or ""))
        chunk_records.append(
            {
                "schema_version": MULTILINGUAL_SCHEMA_VERSION,
                "record_kind": "chunk_language",
                "chunk_id": str(record.get("chunk_id") or ""),
                "document_id": str(record.get("document_id") or ""),
                "page_number": record.get("page_number"),
                "chunk_hash": str(record.get("chunk_hash") or ""),
                **profile.to_dict(),
                "detected_language": profile.language,
            }
        )

    records = [*document_records, *page_records, *chunk_records]
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w", encoding="utf-8", newline="\n") as stream:
            for record in records:
                stream.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    destination = args.output or (
        args.workspace / "data/processed/document_intelligence/multilingual_v1/language_metadata.jsonl"
    )
    records = build_language_metadata(args.workspace, destination)
    print(f"{len(records)} profils linguistiques écrits dans {destination}")
    print(f"Version du détecteur : {LANGUAGE_DETECTOR_VERSION}")


if __name__ == "__main__":
    main()

