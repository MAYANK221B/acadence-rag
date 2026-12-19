from dataclasses import dataclass


@dataclass(frozen=True)
class SearchHit:
    chunk_id: str
    resource_id: int
    offering_id: int
    title: str | None
    content_type: str
    text: str
    headings: list[str]
    page_numbers: list[int]
    source_refs: list[str]
    similarity: float
    cosine_rank: int | None = None
    rerank_score: float | None = None
