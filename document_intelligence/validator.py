"""Contrôles qualité, couverture réelle des pages et validation d'ingestion (Phase 4.1.1)."""

from __future__ import annotations

from dataclasses import replace

from document_intelligence.models import (
    METHOD_FAILED,
    METHOD_OCR,
    QUALITY_EMPTY,
    QUALITY_FAILED,
    QUALITY_LOW,
    STATUS_DUPLICATE,
    STATUS_FAILED,
    STATUS_INCOMPLETE,
    STATUS_INGESTED,
    STATUS_NEEDS_REVIEW,
    DocumentRecord,
    PageRecord,
    ValidationIssue,
)


def validate_ingestion_batch(
    documents: list[DocumentRecord],
    pages: list[PageRecord],
) -> tuple[list[DocumentRecord], list[PageRecord], list[ValidationIssue]]:
    """Valide un lot de documents/pages : couverture réelle, doublons, OCR et pagination."""
    issues: list[ValidationIssue] = []
    pages_by_doc: dict[str, list[PageRecord]] = {}
    for p in pages:
        pages_by_doc.setdefault(p.document_id, []).append(p)

    seen_file_hashes: dict[str, str] = {}
    seen_page_hashes: dict[str, tuple[str, int]] = {}

    updated_docs: list[DocumentRecord] = []
    updated_pages_map: dict[tuple[str, int], PageRecord] = {(p.document_id, p.page_number): p for p in pages}

    for doc in documents:
        doc_warns = list(doc.warnings)
        doc_status = doc.document_status
        doc_pages = sorted(pages_by_doc.get(doc.document_id, []), key=lambda x: x.page_number)

        pages_processed = len(doc_pages)
        pages_with_text = sum(1 for p in doc_pages if p.char_count > 0)
        pages_requiring_ocr = sum(1 for p in doc_pages if bool(p.ocr_trigger_signals))
        pages_failed = sum(
            1 for p in doc_pages if p.extraction_method == METHOD_FAILED or p.extraction_quality == QUALITY_FAILED
        )
        coverage_ratio = round(pages_processed / doc.pdf_page_count, 4) if doc.pdf_page_count > 0 else 0.0

        # 1. Doublon de fichier (empreinte SHA-256)
        is_file_duplicate = False
        if doc.file_hash:
            if doc.file_hash in seen_file_hashes:
                orig_id = seen_file_hashes[doc.file_hash]
                msg = f"Doublon de fichier exact (SHA-256 identique à {orig_id})."
                doc_warns.append(msg)
                doc_status = STATUS_DUPLICATE
                is_file_duplicate = True
                issues.append(
                    ValidationIssue(
                        check_name="duplicate_file_hash",
                        severity="warning",
                        document_id=doc.document_id,
                        page_number=None,
                        details=msg,
                    )
                )
            else:
                seen_file_hashes[doc.file_hash] = doc.document_id

        # 2. PDF illisible ou vide
        if doc.pdf_page_count <= 0 or doc_status == STATUS_FAILED:
            msg = f"PDF illisible ou vide (pdf_page_count={doc.pdf_page_count})."
            if msg not in doc_warns:
                doc_warns.append(msg)
            doc_status = STATUS_FAILED
            issues.append(
                ValidationIssue(
                    check_name="unreadable_or_empty_pdf",
                    severity="error",
                    document_id=doc.document_id,
                    page_number=None,
                    details=msg,
                )
            )
            updated_docs.append(
                replace(
                    doc,
                    pages_processed=pages_processed,
                    pages_with_text=pages_with_text,
                    pages_requiring_ocr=pages_requiring_ocr,
                    pages_failed=pages_failed,
                    page_coverage_ratio=coverage_ratio,
                    document_status=doc_status,
                    warnings=tuple(dict.fromkeys(doc_warns)),
                )
            )
            continue

        # 3. Couverture incomplète (pages_processed vs pdf_page_count) et pages manquantes
        expected_nums = list(range(1, doc.pdf_page_count + 1))
        actual_nums = [p.page_number for p in doc_pages]
        missing_nums = sorted(set(expected_nums) - set(actual_nums))
        incomplete = pages_processed != doc.pdf_page_count or bool(missing_nums)
        if pages_processed != doc.pdf_page_count:
            msg = (
                f"Couverture incomplète : pdf_page_count={doc.pdf_page_count}, "
                f"pages_processed={pages_processed} (ratio={coverage_ratio:.2%})."
            )
            doc_warns.append(msg)
            issues.append(
                ValidationIssue(
                    check_name="page_count_consistency",
                    severity="error",
                    document_id=doc.document_id,
                    page_number=None,
                    details=msg,
                )
            )
        if missing_nums:
            msg = f"Pages manquantes par rapport à la pagination originale : {missing_nums}."
            doc_warns.append(msg)
            issues.append(
                ValidationIssue(
                    check_name="missing_pages",
                    severity="error",
                    document_id=doc.document_id,
                    page_number=None,
                    details=msg,
                )
            )

        any_page_needs_review = False
        for p in doc_pages:
            p_warns = list(p.warnings)
            p_review = p.needs_human_review

            if p.char_count == 0 or p.extraction_quality in (QUALITY_EMPTY, QUALITY_FAILED):
                msg = f"Page {p.page_number} sans texte exploitable (extraction_quality={p.extraction_quality})."
                if msg not in p_warns:
                    p_warns.append(msg)
                p_review = True
                issues.append(
                    ValidationIssue(
                        check_name="empty_or_failed_page",
                        severity="error",
                        document_id=doc.document_id,
                        page_number=p.page_number,
                        details=msg,
                    )
                )

            # Distinction stricte : ne pas confondre un doublon de fichier déjà détecté
        # avec un doublon de page dans le document ou entre des documents distincts.
            if p.normalized_text_hash and not is_file_duplicate:
                if p.normalized_text_hash in seen_page_hashes:
                    prev_doc, prev_page = seen_page_hashes[p.normalized_text_hash]
                    scope = "intra-document" if prev_doc == doc.document_id else "inter-documents"
                    msg = f"Page dupliquée ({scope}) : texte normalisé identique à {prev_doc} p.{prev_page}."
                    p_warns.append(msg)
                    p_review = True
                    issues.append(
                        ValidationIssue(
                            check_name="duplicate_page_text",
                            severity="warning",
                            document_id=doc.document_id,
                            page_number=p.page_number,
                            details=msg,
                        )
                    )
                else:
                    seen_page_hashes[p.normalized_text_hash] = (doc.document_id, p.page_number)

            if p.extraction_method == METHOD_OCR:
                sev = "error" if p.extraction_quality == QUALITY_LOW else "warning"
                conf_txt = f"{p.ocr_mean_confidence:.2f} %" if p.ocr_mean_confidence is not None else "n/a"
                issues.append(
                    ValidationIssue(
                        check_name="ocr_quality_review",
                        severity=sev,
                        document_id=doc.document_id,
                        page_number=p.page_number,
                        details=(
                            f"Page {p.page_number} OCR ({p.ocr_engine} {p.ocr_engine_version}, "
                            f"lang={p.ocr_language}, {p.ocr_dpi} dpi, conf={conf_txt}, "
                            f"qualité={p.extraction_quality}) : contrôle visuel humain requis."
                        ),
                    )
                )

            if p_review:
                any_page_needs_review = True

            updated_pages_map[(doc.document_id, p.page_number)] = replace(
                p,
                needs_human_review=p_review,
                warnings=tuple(dict.fromkeys(p_warns)),
            )

        if is_file_duplicate:
            doc_status = STATUS_DUPLICATE
        elif incomplete or pages_failed > 0:
            doc_status = STATUS_INCOMPLETE
        elif any_page_needs_review:
            doc_status = STATUS_NEEDS_REVIEW
        else:
            doc_status = STATUS_INGESTED

        if any_page_needs_review and doc_status == STATUS_NEEDS_REVIEW:
            review_pages = [
                p.page_number
                for p in doc_pages
                if updated_pages_map[(doc.document_id, p.page_number)].needs_human_review
            ]
            doc_warns.append(f"Revue humaine requise sur page(s) : {', '.join(str(n) for n in review_pages)}.")

        updated_docs.append(
            replace(
                doc,
                pages_processed=pages_processed,
                pages_with_text=pages_with_text,
                pages_requiring_ocr=pages_requiring_ocr,
                pages_failed=pages_failed,
                page_coverage_ratio=coverage_ratio,
                document_status=doc_status,
                warnings=tuple(dict.fromkeys(doc_warns)),
            )
        )

    ordered_pages = [updated_pages_map[(p.document_id, p.page_number)] for p in pages]
    return updated_docs, ordered_pages, issues
