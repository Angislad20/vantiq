"""Modèle de traçabilité pour une future traduction ; aucun moteur actif ici."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from multilingual_v1 import TERMINOLOGY_VERSION

PROTECTED_TOKEN_RE = re.compile(
    r"(?<!\w)(?:DOC-[A-Z0-9_-]+|CHK-[A-Z0-9_-]+|OBS-\d+|ISSUE-[A-Z0-9_-]+|A\d{3}|"
    r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
    r"\s+\d{1,2},?\s+\d{4}|"
    r"\(?-?\d[\d\s\u00a0.,]*\)?%?|(?:k?FCFA|XOF|USD|EUR|CFA|\$m|€m|\$bn|€bn|\$|€)|"
    r"(?:19|20)\d{2}|(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}))(?=\W|$)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class TranslationRecord:
    translation_id: str
    source_document_id: str
    source_page_number: int | None
    source_chunk_id: str | None
    source_language: str
    target_language: str
    original_text: str
    translated_text: str
    translation_method: str = "not_configured"
    translation_status: str = "not_started"
    terminology_version: str = TERMINOLOGY_VERSION
    human_review_required: bool = True
    original_text_sha256: str = ""
    protected_tokens_original: tuple[str, ...] = ()
    protected_tokens_translated: tuple[str, ...] = ()
    integrity_status: str = "not_checked"

    def to_dict(self) -> dict[str, object]:
        return {
            "translation_id": self.translation_id,
            "source_document_id": self.source_document_id,
            "source_page_number": self.source_page_number,
            "source_chunk_id": self.source_chunk_id,
            "source_language": self.source_language,
            "target_language": self.target_language,
            "original_text": self.original_text,
            "translated_text": self.translated_text,
            "translation_method": self.translation_method,
            "translation_status": self.translation_status,
            "terminology_version": self.terminology_version,
            "human_review_required": self.human_review_required,
            "original_text_sha256": self.original_text_sha256,
            "protected_tokens_original": list(self.protected_tokens_original),
            "protected_tokens_translated": list(self.protected_tokens_translated),
            "integrity_status": self.integrity_status,
        }


def protected_tokens(text: str) -> tuple[str, ...]:
    return tuple(PROTECTED_TOKEN_RE.findall(text or ""))


def check_translation_integrity(
    original_text: str,
    translated_text: str,
) -> tuple[bool, tuple[str, ...], tuple[str, ...]]:
    """Vérifie la séquence exacte montants/devises/unités/années/dates reconnue par le motif."""
    source = protected_tokens(original_text)
    target = protected_tokens(translated_text)
    if source == target:
        return True, source, target
    return False, source, target


def make_translation_record(
    *, translation_id: str, source_document_id: str, source_page_number: int | None,
    source_chunk_id: str | None, source_language: str, target_language: str,
    original_text: str, translated_text: str = "",
) -> TranslationRecord:
    digest = hashlib.sha256(original_text.encode("utf-8")).hexdigest()
    if not translated_text:
        return TranslationRecord(
            translation_id, source_document_id, source_page_number, source_chunk_id,
            source_language, target_language, original_text, "",
            original_text_sha256=digest, protected_tokens_original=protected_tokens(original_text),
        )
    valid, source, target = check_translation_integrity(original_text, translated_text)
    return TranslationRecord(
        translation_id, source_document_id, source_page_number, source_chunk_id,
        source_language, target_language, original_text, translated_text,
        translation_method="external_not_included",
        translation_status="integrity_passed" if valid else "integrity_failed",
        human_review_required=not valid, original_text_sha256=digest,
        protected_tokens_original=source, protected_tokens_translated=target,
        integrity_status="passed" if valid else "failed",
    )

