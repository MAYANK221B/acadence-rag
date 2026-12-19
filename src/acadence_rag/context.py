"""Prepare the user message from a single authorized, ranked search."""

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from .retrieval.models import SearchHit

DEFAULT_TOKEN_BUDGET = 2048


@dataclass(frozen=True)
class AnswerContext:
    content: str
    citations: dict[str, SearchHit]
    token_count: int
    omitted_chunk_ids: tuple[str, ...]


def build_context(
    question: str,
    hits: Iterable[SearchHit],
    *,
    token_budget: int = DEFAULT_TOKEN_BUDGET,
    count_tokens: Callable[[str], int] | None = None,
) -> AnswerContext:
    """Budget the full user message. Keep the citation lookup outside the prompt."""
    question = question.strip()
    if not question:
        raise ValueError("Enter a question")
    if token_budget <= 0:
        raise ValueError("Token budget must be positive")
    if count_tokens is None:
        from .embeddings.tokenizer import count_tokens as estimate_tokens

        count_tokens = estimate_tokens

    sources = []
    citations = {}
    omitted = []

    def render() -> str:
        return json.dumps(
            {"question": question, "sources": sources}, ensure_ascii=False
        )

    content = render()
    size = count_tokens(content)
    if size > token_budget:
        raise ValueError("Question and JSON structure exceed the token budget")

    for hit in hits:
        if not hit.text.strip():
            omitted.append(hit.chunk_id)
            continue
        label = f"S{len(sources) + 1}"
        sources.append(
            {
                "id": label,
                "title": hit.title,
                "pages": hit.page_numbers,
                "headings": hit.headings,
                "text": hit.text,
            }
        )
        candidate = render()
        candidate_size = count_tokens(candidate)
        if candidate_size > token_budget:
            sources.pop()
            omitted.append(hit.chunk_id)
            continue
        citations[label] = hit
        content, size = candidate, candidate_size

    return AnswerContext(content, citations, size, tuple(omitted))
