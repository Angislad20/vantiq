"""Validation déterministe, contrôles d'intégrité et tests de reconstruction des chunks (Phase 4.2)."""

from __future__ import annotations

import re
from collections import Counter

from document_intelligence.chunk_models import (
    CONTENT_CERTIFICATION_FOOTER,
    CONTENT_DOCUMENT_HEADER,
    CONTENT_FINANCIAL_TABLE,
    CONTENT_NARRATIVE_TEXT,
    LAYOUT_SINGLE_STREAM,
    LAYOUT_TWO_COLUMN,
    VALID_CONTENT_TYPES,
    ChunkValidationIssue,
    DocumentChunk,
    PageReconstructionResult,
)
from document_intelligence.extractor import compute_sha256_text
from document_intelligence.models import DocumentRecord, PageRecord

ORPHAN_TABLE_TOTAL_RE = re.compile(
    r"\b(?:TOTAL\s+ACTIF|TOTAL\s+PASSIF|VARIATION\s+DE\s+TRESORERIE)\b",
    re.IGNORECASE,
)


def _counter_to_tuple(counter: Counter[str], limit: int = 25) -> tuple[str, ...]:
    items: list[str] = []
    for tok, cnt in counter.items():
        items.extend([tok] * cnt)
        if len(items) >= limit:
            break
    return tuple(items[:limit])


def reconstruct_and_compare_page(
    page: PageRecord,
    page_chunks: list[DocumentChunk],
    *,
    layout_mode: str = LAYOUT_SINGLE_STREAM,
) -> tuple[PageReconstructionResult, list[ChunkValidationIssue]]:
    """Compare mathématiquement le texte d'une page source et ses chunks segmentés."""
    issues: list[ChunkValidationIssue] = []
    src_text = page.normalized_text.strip()
    reconstructed = "\n\n".join(c.chunk_text for c in page_chunks if c.chunk_text.strip()).strip()

    src_tokens = src_text.split() if src_text else []
    chk_tokens = reconstructed.split() if reconstructed else []

    src_counter = Counter(src_tokens)
    chk_counter = Counter(chk_tokens)

    missing_counter = src_counter - chk_counter
    extra_counter = chk_counter - src_counter

    missing_count = sum(missing_counter.values())
    extra_count = sum(extra_counter.values())

    src_non_ws = sum(len(t) for t in src_tokens)
    chk_non_ws = sum(len(t) for t in chk_tokens)

    if not src_tokens:
        tok_ratio = 1.0 if not chk_tokens else 0.0
        char_ratio = 1.0 if chk_non_ws == 0 else 0.0
    else:
        retained_tokens = len(src_tokens) - missing_count
        tok_ratio = round(retained_tokens / len(src_tokens), 6)
        missing_chars = sum(len(tok) * cnt for tok, cnt in missing_counter.items())
        char_ratio = round((src_non_ws - missing_chars) / src_non_ws, 6) if src_non_ws > 0 else 1.0

    is_exact = missing_count == 0 and extra_count == 0
    has_table_continuation = any(
        c.table_structure is not None and c.table_structure.is_continuation for c in page_chunks
    )

    # Documenter explicitement toute différence de forme liée à la segmentation
    if not src_tokens and not page_chunks:
        diff_note = "Page source vide (0 caractère) : aucun chunk émis, aucun contenu inventé."
    elif is_exact:
        if reconstructed == src_text:
            diff_note = "Identité textuelle stricte après concaténation par double saut de ligne."
        elif " ".join(src_tokens) == " ".join(chk_tokens):
            diff_note = (
                "Ordre séquentiel des mots 100 % identique ; seules les coupures d'espaces/lignes vides "
                "inter-blocs ont été normalisées lors de la séparation des chunks."
            )
        elif layout_mode == LAYOUT_TWO_COLUMN:
            diff_note = (
                "Conservation exacte à 100 % du multi-ensemble des mots et caractères non-espaces ; "
                "ordre de lecture réorganisé colonne gauche puis colonne droite (désentrelacement spatial "
                "de la mise en page paysage bi-colonne)."
            )
        else:
            diff_note = (
                "Conservation exacte à 100 % du multi-ensemble des mots et caractères non-espaces "
                "(réordonnancement mineur d'en-tête/pied de flux)."
            )
    else:
        parts: list[str] = []
        if missing_count > 0:
            preview = ", ".join(_counter_to_tuple(missing_counter, 10))
            parts.append(f"Perte de {missing_count} mot(s) détectée ({preview}).")
            issues.append(
                ChunkValidationIssue(
                    check_name="text_loss",
                    severity="error",
                    document_id=page.document_id,
                    page_number=page.page_number,
                    chunk_id="",
                    details=(
                        f"Page {page.page_number} : {missing_count} mot(s) du texte source absents des chunks "
                        f"(rétention={tok_ratio:.2%}, ex. {preview})."
                    ),
                )
            )
        if extra_count > 0:
            preview_extra = ", ".join(_counter_to_tuple(extra_counter, 10))
            if has_table_continuation:
                parts.append(
                    f"+{extra_count} mot(s) issus de la répétition volontaire d'en-tête sur tableau multi-segments."
                )
            else:
                parts.append(f"Ajout inattendu de {extra_count} mot(s) ({preview_extra}).")
                issues.append(
                    ChunkValidationIssue(
                        check_name="unexpected_extra_tokens",
                        severity="warning",
                        document_id=page.document_id,
                        page_number=page.page_number,
                        chunk_id="",
                        details=(
                            f"Page {page.page_number} : {extra_count} mot(s) supplémentaires hors répétition "
                            f"d'en-tête tabulaire ({preview_extra})."
                        ),
                    )
                )
        diff_note = " ".join(parts)

    return (
        PageReconstructionResult(
            document_id=page.document_id,
            page_number=page.page_number,
            layout_mode=layout_mode,
            chunk_count=len(page_chunks),
            source_non_ws_chars=src_non_ws,
            chunks_non_ws_chars=chk_non_ws,
            char_retention_ratio=char_ratio,
            source_word_count=len(src_tokens),
            chunks_word_count=len(chk_tokens),
            token_retention_ratio=tok_ratio,
            missing_tokens=_counter_to_tuple(missing_counter),
            extra_tokens=_counter_to_tuple(extra_counter),
            is_exact_token_conservation=is_exact,
            segmentation_differences_note=diff_note,
        ),
        issues,
    )


def validate_chunks_batch(
    documents: list[DocumentRecord],
    pages: list[PageRecord],
    chunks: list[DocumentChunk],
    *,
    page_layout_modes: dict[tuple[str, int], str] | None = None,
) -> tuple[list[PageReconstructionResult], list[ChunkValidationIssue]]:
    """Exécute les 8 familles de contrôles qualité Phase 4.2 sur l'ensemble des chunks."""
    issues: list[ChunkValidationIssue] = []
    layout_map = page_layout_modes or {}

    doc_map = {d.document_id: d for d in documents}
    page_map = {(p.document_id, p.page_number): p for p in pages}

    seen_chunk_ids: set[str] = set()
    seen_hashes_intra: dict[tuple[str, str], str] = {}
    seen_hashes_global: dict[str, tuple[str, str]] = {}

    chunks_by_doc: dict[str, list[DocumentChunk]] = {}
    chunks_by_page: dict[tuple[str, int], list[DocumentChunk]] = {}

    # 1. Contrôles individuels par chunk (identifiants, vide, métadonnées, doublons, provenance)
    for ch in chunks:
        chunks_by_doc.setdefault(ch.document_id, []).append(ch)
        chunks_by_page.setdefault((ch.document_id, ch.page_number), []).append(ch)

        if ch.chunk_id in seen_chunk_ids:
            issues.append(
                ChunkValidationIssue(
                    check_name="non_unique_chunk_id",
                    severity="error",
                    document_id=ch.document_id,
                    page_number=ch.page_number,
                    chunk_id=ch.chunk_id,
                    details=f"Identifiant de chunk non unique : '{ch.chunk_id}'.",
                )
            )
        else:
            seen_chunk_ids.add(ch.chunk_id)

        if not ch.chunk_text.strip() or ch.char_count <= 0:
            issues.append(
                ChunkValidationIssue(
                    check_name="empty_chunk",
                    severity="error",
                    document_id=ch.document_id,
                    page_number=ch.page_number,
                    chunk_id=ch.chunk_id,
                    details="Chunk vide ou ne contenant que des espaces.",
                )
            )

        # Vérification exhaustive des 20 métadonnées obligatoires
        missing_fields: list[str] = []
        for fname in (
            "chunk_id",
            "document_id",
            "entity_id",
            "entity_name",
            "document_type",
            "source_file",
            "section_title",
            "content_type",
            "extraction_method",
            "extraction_quality",
            "raw_text_hash",
            "chunk_hash",
            "created_at",
        ):
            val = getattr(ch, fname, "")
            if not isinstance(val, str) or not val.strip():
                missing_fields.append(fname)

        if ch.page_number < 1:
            missing_fields.append("page_number(<1)")
        if ch.content_type not in VALID_CONTENT_TYPES:
            missing_fields.append(f"content_type_invalid({ch.content_type})")
        if not isinstance(ch.subsection_title, str):
            missing_fields.append("subsection_title")
        if not isinstance(ch.needs_human_review, bool):
            missing_fields.append("needs_human_review")
        if ch.chunk_index < 0 or ch.total_chunks < 1:
            missing_fields.append("chunk_index/total_chunks")
        doc_ref = doc_map.get(ch.document_id)
        if doc_ref is not None and doc_ref.fiscal_year is not None and ch.fiscal_year != doc_ref.fiscal_year:
            missing_fields.append("fiscal_year_mismatch")
        if ch.chunk_text.strip() and ch.chunk_hash != compute_sha256_text(ch.chunk_text):
            missing_fields.append("chunk_hash_mismatch")

        page_ref = page_map.get((ch.document_id, ch.page_number))
        if page_ref is None:
            issues.append(
                ChunkValidationIssue(
                    check_name="orphan_chunk_page",
                    severity="error",
                    document_id=ch.document_id,
                    page_number=ch.page_number,
                    chunk_id=ch.chunk_id,
                    details=f"Le chunk référence une page inexistante ({ch.document_id} p.{ch.page_number}).",
                )
            )
        else:
            if page_ref.raw_text_hash and ch.raw_text_hash != page_ref.raw_text_hash:
                missing_fields.append("raw_text_hash_mismatch")
            if page_ref.needs_human_review and not ch.needs_human_review:
                missing_fields.append("needs_human_review_not_propagated")

        if missing_fields:
            issues.append(
                ChunkValidationIssue(
                    check_name="missing_or_invalid_metadata",
                    severity="error",
                    document_id=ch.document_id,
                    page_number=ch.page_number,
                    chunk_id=ch.chunk_id,
                    details=f"Métadonnées manquantes ou incohérentes : {', '.join(missing_fields)}.",
                )
            )

        # Repérer les doublons au sein d'un document et entre exercices.
        if ch.chunk_hash:
            intra_key = (ch.document_id, ch.chunk_hash)
            if intra_key in seen_hashes_intra:
                prev_cid = seen_hashes_intra[intra_key]
                issues.append(
                    ChunkValidationIssue(
                        check_name="duplicate_chunk_intra_document",
                        severity="error",
                        document_id=ch.document_id,
                        page_number=ch.page_number,
                        chunk_id=ch.chunk_id,
                        details=f"Doublon exact intra-document avec {prev_cid} (même chunk_hash).",
                    )
                )
            else:
                seen_hashes_intra[intra_key] = ch.chunk_id
                if ch.chunk_hash in seen_hashes_global:
                    prev_doc, prev_cid = seen_hashes_global[ch.chunk_hash]
                    if ch.content_type in (CONTENT_CERTIFICATION_FOOTER, CONTENT_DOCUMENT_HEADER):
                        issues.append(
                            ChunkValidationIssue(
                                check_name="duplicate_chunk_inter_document_boilerplate",
                                severity="info",
                                document_id=ch.document_id,
                                page_number=ch.page_number,
                                chunk_id=ch.chunk_id,
                                details=(
                                    f"Mention légale/statutaire identique à {prev_cid} ({prev_doc}) : "
                                    "formule récurrente inter-exercices conservée fidèlement."
                                ),
                            )
                        )
                    else:
                        issues.append(
                            ChunkValidationIssue(
                                check_name="duplicate_chunk_inter_document",
                                severity="warning",
                                document_id=ch.document_id,
                                page_number=ch.page_number,
                                chunk_id=ch.chunk_id,
                                details=f"Contenu identique au chunk {prev_cid} du document {prev_doc}.",
                            )
                        )
                else:
                    seen_hashes_global[ch.chunk_hash] = (ch.document_id, ch.chunk_id)

    # 2. Vérifier le nombre de segments par document.
    for doc in documents:
        d_chunks = chunks_by_doc.get(doc.document_id, [])
        actual_total = len(d_chunks)
        if actual_total == 0:
            continue
        indices = [c.chunk_index for c in d_chunks]
        declared_totals = {c.total_chunks for c in d_chunks}
        if declared_totals != {actual_total} or indices != list(range(actual_total)):
            issues.append(
                ChunkValidationIssue(
                    check_name="chunk_count_consistency",
                    severity="error",
                    document_id=doc.document_id,
                    page_number=None,
                    chunk_id="",
                    details=(
                        f"Incohérence de dénombrement sur {doc.document_id} : produits={actual_total}, "
                        f"total_chunks annoncés={sorted(declared_totals)}, indices={indices}."
                    ),
                )
            )

    # 3. Couverture des pages, détection de tableaux fragmentés et reconstruction mathématique
    reconstructions: list[PageReconstructionResult] = []
    for page in pages:
        pkey = (page.document_id, page.page_number)
        p_chunks = chunks_by_page.get(pkey, [])
        l_mode = layout_map.get(pkey, p_chunks[0].layout_mode if p_chunks else LAYOUT_SINGLE_STREAM)

        if page.normalized_text.strip() and not p_chunks:
            issues.append(
                ChunkValidationIssue(
                    check_name="unrepresented_page",
                    severity="error",
                    document_id=page.document_id,
                    page_number=page.page_number,
                    chunk_id="",
                    details=(
                        f"La page {page.page_number} contient {page.char_count} caractères mais n'est "
                        "représentée par aucun chunk."
                    ),
                )
            )

        # Contrôle de fragmentation abusive de tableaux
        table_groups: dict[tuple[str, str], list[DocumentChunk]] = {}
        for ch in p_chunks:
            if ch.content_type == CONTENT_FINANCIAL_TABLE:
                table_groups.setdefault((ch.section_title, ch.subsection_title), []).append(ch)
            elif ch.content_type == CONTENT_NARRATIVE_TEXT and ORPHAN_TABLE_TOTAL_RE.search(ch.chunk_text):
                issues.append(
                    ChunkValidationIssue(
                        check_name="fragmented_table",
                        severity="error",
                        document_id=page.document_id,
                        page_number=page.page_number,
                        chunk_id=ch.chunk_id,
                        details=(
                            "Ligne de total de tableau financier détectée dans un bloc narratif : "
                            "suspicion de tableau fragmenté."
                        ),
                    )
                )

        for (sec_t, sub_t), t_list in table_groups.items():
            if len(t_list) > 1:
                first_cols = t_list[0].table_structure.column_headers if t_list[0].table_structure else ()
                for cont_ch in t_list[1:]:
                    ts = cont_ch.table_structure
                    missing_ctx = ts is None or not ts.is_continuation or (bool(first_cols) and not ts.column_headers)
                    if missing_ctx:
                        issues.append(
                            ChunkValidationIssue(
                                check_name="fragmented_table",
                                severity="error",
                                document_id=page.document_id,
                                page_number=page.page_number,
                                chunk_id=cont_ch.chunk_id,
                                details=(
                                    f"Tableau '{sub_t or sec_t}' fragmenté en {len(t_list)} segments "
                                    "sans préservation explicite de son en-tête/contexte."
                                ),
                            )
                        )

        rec_res, rec_issues = reconstruct_and_compare_page(page, p_chunks, layout_mode=l_mode)
        reconstructions.append(rec_res)
        issues.extend(rec_issues)

    return reconstructions, issues
