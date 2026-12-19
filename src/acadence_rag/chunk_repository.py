"""Replace the PostgreSQL chunk snapshot for a single resource."""

from collections.abc import Iterable
from contextlib import contextmanager
from dataclasses import dataclass

import numpy as np

from acadence_rag import db
from acadence_rag.embeddings.chunks import EmbeddedChunk
from acadence_rag.ingestion.models import ChunkRecord


@dataclass(frozen=True)
class Claim:
    resource_id: int
    offering_id: int
    version: int
    sha256: str | None


class IngestionConflict(RuntimeError):
    """The resource is missing, busy, expired or owned by a newer worker."""


@contextmanager
def ingestion(resource_id: int, offering_id: int, *, storage_key: str | None = None):
    """Acquire before parsing. A crashed process loses its claim after one hour."""
    with db.connect() as conn:
        row = conn.execute(
            """
            UPDATE public.resources SET ingestion_version = ingestion_version + 1,
                processing_status = 'PROCESSING', updated_at = now(),
                lease_until = clock_timestamp() + interval '1 hour'
            WHERE resource_id = %s AND offering_id = %s
              AND (lease_until IS NULL OR lease_until <= clock_timestamp())
              AND (%s::text IS NULL OR (storage_key = %s AND sha256 IS NOT NULL
                   AND processing_status IN ('PENDING', 'PROCESSING')))
            RETURNING ingestion_version, sha256
            """,
            (resource_id, offering_id, storage_key, storage_key),
        ).fetchone()
        if row is None:
            raise IngestionConflict(
                "Missing resource, wrong offering or active ingestion"
            )
    claim = Claim(resource_id, offering_id, *row)
    try:
        yield claim
    finally:
        # A committed snapshot or a successor's lease must never be marked failed.
        with db.connect() as conn:
            conn.execute(
                """
                UPDATE public.resources SET processing_status = 'FAILED',
                    lease_until = NULL, updated_at = now()
                WHERE resource_id = %s AND offering_id = %s
                  AND ingestion_version = %s AND processing_status = 'PROCESSING'
                """,
                (resource_id, offering_id, claim.version),
            )


def replace_resource_chunks(
    claim: Claim,
    records: Iterable[ChunkRecord],
    embedded_chunks: Iterable[EmbeddedChunk],
) -> None:
    """Atomically replace a resource's chunks, including an empty snapshot."""
    resource_id, offering_id = claim.resource_id, claim.offering_id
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
        # Fence stale workers and commit READY in the same transaction as the rows.
        cursor.execute(
            """
            UPDATE public.resources SET processing_status = 'READY',
                lease_until = NULL, updated_at = now()
            WHERE resource_id = %s AND offering_id = %s AND ingestion_version = %s
              AND processing_status = 'PROCESSING' AND lease_until > clock_timestamp()
              AND sha256 IS NOT DISTINCT FROM %s
            """,
            (resource_id, offering_id, claim.version, claim.sha256),
        )
        if cursor.rowcount != 1:
            raise IngestionConflict("Expired or superseded ingestion")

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
                    "embedded"
                    if record.chunk_id in vectors
                    else record.processing_status,
                    vectors.get(record.chunk_id),
                )
                for record in records
            ],
        )
