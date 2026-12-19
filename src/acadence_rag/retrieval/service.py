from __future__ import annotations

from dataclasses import replace
from functools import cache
from typing import TYPE_CHECKING

from acadence_rag import db
from acadence_rag.embeddings.input import embedding_input

from .models import SearchHit
from .repository import DEFAULT_MIN_SIMILARITY, DEFAULT_TOP_K, nearest

if TYPE_CHECKING:
    from sentence_transformers import CrossEncoder

    from acadence_rag.embeddings.encoder import EmbeddingService


@cache
def _reranker() -> CrossEncoder:
    from sentence_transformers import CrossEncoder

    return CrossEncoder("cross-encoder/ms-marco-MiniLM-L6-v2")


def search(
    question: str,
    *,
    user_id: int,
    offering_id: int,
    top_k: int = DEFAULT_TOP_K,
    min_similarity: float | None = None,
    encoder: EmbeddingService | None = None,
    candidate_k: int | None = None,
    rerank: bool = True,
) -> list[SearchHit]:
    """Use the authenticated actor ID supplied by the trusted caller."""
    question = question.strip()
    if not question:
        raise ValueError("Enter a question")
    if user_id <= 0 or offering_id <= 0 or top_k <= 0:
        raise ValueError("User ID, offering ID and top K must be positive")
    if min_similarity is not None and not -1 <= min_similarity <= 1:
        raise ValueError("Minimum similarity must be between -1 and 1")
    # A short paraphrase may score poorly in cosine space but strongly as a pair.
    # Keep explicit CLI thresholds and cosine-only searches as strict filters.
    use_pair_filter = rerank and min_similarity is None
    if min_similarity is None:
        min_similarity = -1.0 if use_pair_filter else DEFAULT_MIN_SIMILARITY
    if candidate_k is None:
        candidate_k = max(10, top_k)
    if candidate_k < top_k:
        raise ValueError("Candidate count must be at least top K")
    if encoder is None:
        from acadence_rag.embeddings.encoder import EmbeddingService

        encoder = EmbeddingService()
    vector = encoder.encode([question])[0]
    with db.connect() as conn:
        hits = nearest(
            conn,
            vector,
            user_id=user_id,
            offering_id=offering_id,
            top_k=candidate_k if rerank else top_k,
            min_similarity=min_similarity,
        )
    if not hits or not rerank:
        return hits

    pairs = [
        (question, embedding_input("\n".join(hit.headings), hit.text)) for hit in hits
    ]
    scores = _reranker().predict(pairs, show_progress_bar=False)
    ranked = [
        replace(hit, cosine_rank=rank, rerank_score=float(score))
        for rank, (hit, score) in enumerate(zip(hits, scores, strict=True), start=1)
    ]
    if use_pair_filter:
        # Zero is a provisional raw logit boundary for this MS MARCO model.
        ranked = [
            hit for hit in ranked
            if hit.similarity >= DEFAULT_MIN_SIMILARITY or hit.rerank_score > 0
        ]
    # Stable sorting preserves cosine order for equal cross-encoder scores.
    ranked.sort(key=lambda hit: hit.rerank_score, reverse=True)
    return ranked[:top_k]
