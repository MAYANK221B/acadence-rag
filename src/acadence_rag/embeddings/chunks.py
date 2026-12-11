"""Generate in-memory embeddings for validated chunk records."""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import NDArray

from acadence_rag.embeddings.input import embedding_input
from acadence_rag.ingestion.models import ChunkRecord

if TYPE_CHECKING:
    from acadence_rag.embeddings.encoder import EmbeddingService


@dataclass(frozen=True, eq=False)
class EmbeddedChunk:
    record: ChunkRecord
    vector: NDArray[np.float32]


def embed_chunk_records(
    records: Iterable[ChunkRecord], service: "EmbeddingService"
) -> list[EmbeddedChunk]:
    """Embed ready records in input order using the supplied encoder."""
    eligible = [
        record
        for record in records
        if record.processing_status == "ready_for_embedding"
    ]
    if not eligible:
        return []

    inputs = [
        embedding_input("\n".join(record.headings), record.text) for record in eligible
    ]
    vectors = service.encode(inputs)
    return [
        EmbeddedChunk(record=record, vector=vector)
        for record, vector in zip(eligible, vectors, strict=True)
    ]
