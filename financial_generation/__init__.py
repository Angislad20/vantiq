"""Controlled financial generation contracts, validation and deterministic rendering."""

from financial_generation.abstention_v2 import (
    ProposalValidation,
    ProposalValidationError,
    resolve_generation_proposal,
    resolve_not_answerable_context,
    resolve_provider_failure,
    validate_proposal_authorizations,
    validate_proposal_structure,
)
from financial_generation.anthropic_provider import AnthropicProvider, AnthropicSettings
from financial_generation.citation_renderer import (
    CitationRenderer,
    CitationRenderingError,
    CitationRenderResult,
    RenderedCitation,
)
from financial_generation.configuration import (
    configure_provider_registry_from_env,
    list_supported_providers,
)
from financial_generation.context_builder import ContextBudget, ContextBudgetReport, ContextBuilder, ContextBuildResult
from financial_generation.contracts import (
    ALLOWED_CLAIM_TYPES,
    CONTRACT_VERSION,
    AllowedNumericLiteral,
    DocumentLanguage,
    EvidenceLanguage,
    EvidenceReference,
    FinancialContext,
    FinancialValueReference,
    GeneratedClaim,
    GenerationDraft,
    ProviderConfig,
    ProviderRequest,
    ProviderResponse,
)
from financial_generation.contracts_v2 import (
    CONTRACT_VERSION_V2,
    AbstentionBasis,
    AbstentionBasisCode,
    AbstentionProposalV2,
    ClaimsProposalV2,
    DecisionRejectionCode,
    DecisionStatus,
    GenerationDecision,
    PartialAbstentionAuthorization,
    ProposalKindV2,
    ProviderProposalV2,
)
from financial_generation.deterministic_provider import DeterministicProvider
from financial_generation.deterministic_renderer import (
    DeterministicRenderer,
    FinalFinancialAnswer,
    RenderedClaim,
)
from financial_generation.evidence_validator import (
    EvidenceValidationIssue,
    EvidenceValidationResult,
    EvidenceValidator,
)
from financial_generation.fake_provider import FakeProvider
from financial_generation.ollama_provider import OllamaProvider, OllamaSettings
from financial_generation.openai_provider import OpenAIProvider, OpenAISettings
from financial_generation.orchestrator import GenerationOrchestrator, GenerationOutcome
from financial_generation.output_validator import (
    OutputValidationResult,
    OutputValidator,
    RejectedClaim,
    ValidationIssue,
)
from financial_generation.pipeline import FinancialGenerationPipeline, FinancialGenerationResult
from financial_generation.prompt_manager import PromptManager, PromptTemplate
from financial_generation.provider import BaseLLMProvider, ProviderCallError
from financial_generation.registry import (
    DuplicateProviderError,
    ProviderRegistry,
    UnknownProviderError,
)
from financial_generation.validation import GenerationValidationError, validate_generation_draft
from financial_generation.value_validator import (
    FinancialValueValidator,
    ValueValidationIssue,
    ValueValidationResult,
)

__all__ = [
    "ALLOWED_CLAIM_TYPES",
    "CONTRACT_VERSION",
    "CONTRACT_VERSION_V2",
    "AbstentionBasis",
    "AbstentionBasisCode",
    "AbstentionProposalV2",
    "AnthropicProvider",
    "AnthropicSettings",
    "CitationRenderer",
    "CitationRenderingError",
    "CitationRenderResult",
    "ContextBudget",
    "ContextBudgetReport",
    "ContextBuildResult",
    "ContextBuilder",
    "ClaimsProposalV2",
    "DeterministicProvider",
    "configure_provider_registry_from_env",
    "list_supported_providers",
    "AllowedNumericLiteral",
    "BaseLLMProvider",
    "DocumentLanguage",
    "DeterministicRenderer",
    "DecisionRejectionCode",
    "DecisionStatus",
    "DuplicateProviderError",
    "EvidenceLanguage",
    "EvidenceReference",
    "EvidenceValidationIssue",
    "EvidenceValidationResult",
    "EvidenceValidator",
    "FakeProvider",
    "FinancialContext",
    "FinancialValueValidator",
    "FinancialGenerationPipeline",
    "FinancialGenerationResult",
    "FinancialValueReference",
    "FinalFinancialAnswer",
    "GeneratedClaim",
    "GenerationDraft",
    "GenerationDecision",
    "GenerationOrchestrator",
    "GenerationOutcome",
    "GenerationValidationError",
    "OutputValidationResult",
    "OutputValidator",
    "OllamaProvider",
    "OllamaSettings",
    "OpenAIProvider",
    "OpenAISettings",
    "ProviderCallError",
    "ProviderConfig",
    "ProviderRegistry",
    "ProviderRequest",
    "ProviderResponse",
    "PromptManager",
    "PromptTemplate",
    "PartialAbstentionAuthorization",
    "ProposalKindV2",
    "ProposalValidation",
    "ProposalValidationError",
    "ProviderProposalV2",
    "RejectedClaim",
    "RenderedCitation",
    "RenderedClaim",
    "UnknownProviderError",
    "ValidationIssue",
    "ValueValidationIssue",
    "ValueValidationResult",
    "validate_generation_draft",
    "validate_proposal_authorizations",
    "validate_proposal_structure",
    "resolve_generation_proposal",
    "resolve_not_answerable_context",
    "resolve_provider_failure",
]
