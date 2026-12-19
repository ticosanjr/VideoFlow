"""Busca semântica local (SigLIP) e embeddings."""

from vf_vault.search.embedder import (
    BatchSearchItemResult,
    BatchSearchQuery,
    BatchSearchResponse,
    Embedder,
    SearchHit,
    SemanticSearchEngine,
    SiglipEmbedder,
    search_music_lexical,
    search_sfx_lexical,
)

__all__ = [
    "BatchSearchItemResult",
    "BatchSearchQuery",
    "BatchSearchResponse",
    "Embedder",
    "SearchHit",
    "SemanticSearchEngine",
    "SiglipEmbedder",
    "search_music_lexical",
    "search_sfx_lexical",
]
