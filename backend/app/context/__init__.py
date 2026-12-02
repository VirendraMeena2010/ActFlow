"""Context-aware assistant intelligence for ActFlow.

Assembles relevant context from conversation history, persistent memory,
tasks, commitments, and (when connected) Gmail and Google Calendar, then
ranks items by relevance for the assistant to use when responding.
"""

from app.context.relevance import (
    compute_content_fingerprint,
    deduplicate_context_items,
    extract_query_tokens,
    filter_and_rank_items,
    merge_context_items,
    select_sources,
)
from app.context.service import ContextAssemblyService
from app.context.types import (
    AssembledContext,
    ContextAssemblyConfig,
    ContextAssemblyError,
    ContextItem,
    ContextItemType,
    ContextSource,
    SemanticRetriever,
    SourceResult,
)

__all__ = [
    "ContextAssemblyService",
    "AssembledContext",
    "ContextAssemblyConfig",
    "ContextAssemblyError",
    "ContextItem",
    "ContextItemType",
    "ContextSource",
    "SemanticRetriever",
    "SourceResult",
    "compute_content_fingerprint",
    "deduplicate_context_items",
    "extract_query_tokens",
    "filter_and_rank_items",
    "merge_context_items",
    "select_sources",
]
