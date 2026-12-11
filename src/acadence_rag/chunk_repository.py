"""Replace the PostgreSQL chunk snapshot for a single resource."""

from collections.abc import Iterable

import numpy as np

from acadence_rag import db
from acadence_rag.embeddings.chunks import EmbeddedChunk
from acadence_rag.ingestion.models import ChunkRecord


def replace_resource_chunks(
    resource_id: int,
    offering_id: int,
    records: Iterable[ChunkRecord],
    embedded_chunks: Iterable[EmbeddedChunk],
) -> None:
    """Atomically replace a resource's chunks, including an empty snapshot."""
    records = list(records)
    by_id = {record.chunk_id: record for record in records}
    if len(by_id) != len(records):
        raise ValueError("Duplicate chunk IDs in resource snapshot")
    if any(
        (record.resource_id, record.offering_id) != (resource_id, offering_id)
        for record in records
    ):
        raise ValueError("Chunk does not belong to the specified resource and offering")

    vectors = {}
    for embedded in embedded_chunks:
        record = embedded.record
        if (
            by_id.get(record.chunk_id) != record
            or record.processing_status != "ready_for_embedding"
            or record.chunk_id in vectors
        ):
            raise ValueError(f"Unexpected or duplicate embedding for {record.chunk_id}")
        if embedded.vector.shape != (384,) or not np.isfinite(embedded.vector).all():
            raise ValueError(
                f"Expected a finite 384-dimensional vector for {record.chunk_id}"
            )
        vectors[record.chunk_id] = embedded.vector

    if any(
        record.processing_status == "ready_for_embedding"
        and record.chunk_id not in vectors
        for record in records
    ):
        raise ValueError("Every ready chunk must have an embedding")

    with db.connect() as connection, connection.cursor() as cursor:
        # Lock the resource even when it has no chunks so replacements serialize.
        cursor.execute(
            """
            SELECT offering_id FROM public.resources
            WHERE resource_id = %s FOR NO KEY UPDATE
            """,
            (resource_id,),
        )
        if cursor.fetchone() != (offering_id,):
            raise ValueError("Resource does not exist in the specified offering")

        cursor.execute(
            "DELETE FROM public.document_chunks WHERE resource_id = %s",
            (resource_id,),
        )
        # A global chunk ID collision fails the insert and rolls back the delete.
        cursor.executemany(
            """
            INSERT INTO public.document_chunks (
                chunk_id, resource_id, offering_id, chunk_index, parent_chunk_id,
                subchunk_index, content_type, text, headings, page_numbers,
                source_refs, processing_status, embedding
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            [
                (
                    record.chunk_id,
                    record.resource_id,
                    record.offering_id,
                    record.chunk_index,
                    record.parent_chunk_id,
                    record.subchunk_index,
                    record.content_type,
                    record.text,
                    record.headings,
                    record.page_numbers,
                    record.source_refs,
                    record.processing_status,
                    vectors.get(record.chunk_id),
                )
                for record in records
            ],
        )
