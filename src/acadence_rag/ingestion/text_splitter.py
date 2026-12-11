"""Lossless paragraph, sentence and token-aware text splitting."""

import re
from collections.abc import Callable, Iterable, Iterator

from acadence_rag.embeddings.input import MAX_EMBEDDING_TOKENS, embedding_input


class SplitError(ValueError):
    """Content cannot be split within the available embedding budget."""


def _split_after(text: str, pattern: str) -> Iterator[str]:
    start = 0
    for match in re.finditer(pattern, text):
        yield text[start : match.end()]
        start = match.end()
    if start < len(text):
        yield text[start:]


def split_paragraphs(text: str) -> list[str]:
    return list(_split_after(text, r"\r?\n[^\S\r\n]*\r?\n"))


def split_sentences(text: str) -> list[str]:
    return list(_split_after(text, r"(?<=[.!?。！？])\s+|(?<=[。！？])(?=\S)"))


def group_segments(
    segments: Iterable[str],
    count_tokens: Callable[[str], int],
    heading: str = "",
    max_tokens: int = MAX_EMBEDDING_TOKENS,
    *,
    separator: str = "\n\n",
) -> list[str]:
    chunks = []
    current = ""
    for segment in segments:
        candidate = current + separator + segment if current else segment
        if count_tokens(embedding_input(heading, candidate)) <= max_tokens:
            current = candidate
            continue
        if current:
            chunks.append(current)
        if count_tokens(embedding_input(heading, segment)) > max_tokens:
            raise SplitError("A single segment exceeds the embedding budget")
        current = segment
    if current:
        chunks.append(current)
    return chunks


def split_by_tokens(
    text: str,
    tokenizer,
    heading: str = "",
    max_tokens: int = MAX_EMBEDDING_TOKENS,
    *,
    count_tokens: Callable[[str], int] | None = None,
) -> list[str]:
    if not text:
        return []
    if count_tokens is None:

        def count_tokens(value: str) -> int:
            return len(
                tokenizer.encode(value, add_special_tokens=True, truncation=False)
            )

    offsets = tokenizer(
        text,
        add_special_tokens=False,
        truncation=False,
        return_offsets_mapping=True,
    )["offset_mapping"]
    # Shared offsets can occur when several tokens map to one Unicode character.
    boundaries = sorted({start for start, _ in offsets if 0 < start < len(text)})
    boundaries.append(len(text))
    chunks = []
    start_char = start = 0
    while start < len(boundaries):
        last = min(start + max_tokens, len(boundaries))
        for end in range(last - 1, start - 1, -1):
            end_char = boundaries[end]
            piece = text[start_char:end_char]
            if count_tokens(embedding_input(heading, piece)) <= max_tokens:
                chunks.append(piece)
                start_char, start = end_char, end + 1
                break
        else:
            raise SplitError("Embedding context leaves insufficient room for content")
    return chunks


def split_large_paragraph(
    paragraph: str,
    count_tokens: Callable[[str], int],
    tokenizer,
    heading: str = "",
    max_tokens: int = MAX_EMBEDDING_TOKENS,
) -> list[str]:
    if count_tokens(embedding_input(heading, paragraph)) <= max_tokens:
        return [paragraph] if paragraph else []
    pieces = (
        piece
        for sentence in split_sentences(paragraph)
        for piece in (
            [sentence]
            if count_tokens(embedding_input(heading, sentence)) <= max_tokens
            else split_by_tokens(
                sentence,
                tokenizer,
                heading,
                max_tokens,
                count_tokens=count_tokens,
            )
        )
    )
    return group_segments(pieces, count_tokens, heading, max_tokens, separator="")


def split_large_text(
    text: str,
    count_tokens: Callable[[str], int],
    tokenizer,
    heading: str = "",
    max_tokens: int = MAX_EMBEDDING_TOKENS,
) -> list[str]:
    if not text:
        return []
    if count_tokens(embedding_input(heading, text)) <= max_tokens:
        return [text]
    pieces = (
        piece
        for paragraph in split_paragraphs(text)
        for piece in split_large_paragraph(
            paragraph, count_tokens, tokenizer, heading, max_tokens
        )
    )
    return group_segments(pieces, count_tokens, heading, max_tokens, separator="")
