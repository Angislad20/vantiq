"""Versioned, static French and English instructions for GenerationDraft output."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from financial_generation.contracts import FinancialContext

PROMPT_VERSION = "2.0.0"
PROMPT_CONTRACT_VERSION = "vantiq-financial-generation-1.0.0"
type PromptLanguage = Literal["fr", "en"]


@dataclass(frozen=True)
class PromptTemplate:
    prompt_id: str
    version: str
    language: PromptLanguage
    contract_version: str
    system_instructions: str


class PromptManager:
    """Loads immutable prompt files; evidence content is never interpolated into system text."""

    def __init__(self, prompt_directory: Path | None = None) -> None:
        self.prompt_directory = prompt_directory or Path(__file__).resolve().parent / "prompts"

    def for_context(self, context: FinancialContext) -> PromptTemplate:
        language: PromptLanguage = context.response_language
        path = self.prompt_directory / f"{language}_v2.md"
        if not path.is_file():
            raise FileNotFoundError(f"Prompt versionné absent: {path}")
        instructions = path.read_text(encoding="utf-8").strip()
        prompt_id = f"vantiq_financial_answer_{language}"
        if not instructions:
            raise ValueError(f"Le prompt {prompt_id} est vide.")
        return PromptTemplate(
            prompt_id=prompt_id,
            version=PROMPT_VERSION,
            language=language,
            contract_version=PROMPT_CONTRACT_VERSION,
            system_instructions=instructions,
        )
