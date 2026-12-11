"""Portable chunk records to be persisted by a later storage adapter."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ChunkRecord:
    chunk_id: str
    resource_id: int
    offering_id: int
    chunk_index: int
    content_type: str
    text: str
    headings: list[str]
    page_numbers: list[int]
    source_refs: list[str]
    processing_status: str
    parent_chunk_id: str | None = None
    subchunk_index: int = 0
