"""Rank only readable, committed snapshots. Keep policy aligned with ResourceServiceImpl."""

import numpy as np
from numpy.typing import NDArray
from psycopg import Connection
from psycopg.rows import class_row

from .models import SearchHit

DEFAULT_TOP_K = 3
DEFAULT_MIN_SIMILARITY = 0.30


_READABLE = """
            FROM public.document_chunks d
            JOIN public.resources r USING (resource_id, offering_id)
            JOIN public.course_memberships m ON m.offering_id = r.offering_id
            JOIN public.users u ON u.user_id = m.user_id
            WHERE m.user_id = %(user_id)s AND r.offering_id = %(offering_id)s
              AND u.account_status = 'ACTIVE'
              AND r.processing_status = 'READY' AND d.processing_status = 'embedded'
              AND d.embedding IS NOT NULL AND vector_norm(d.embedding) > 0
              AND (r.visibility = 'COURSE'
                   OR (r.visibility = 'STAFF_ONLY' AND m.role IN ('TA','PROFESSOR'))
                   OR (r.visibility = 'RESTRICTED' AND EXISTS (
                       SELECT 1 FROM public.resource_access a
                       WHERE a.resource_id = r.resource_id AND a.user_id = m.user_id
                         AND a.offering_id = r.offering_id AND a.permission = 'READ'
                   )))
"""


def still_readable(
    conn: Connection, user_id: int, offering_id: int, hits: list[SearchHit]
) -> bool:
    """Reject a result if any context was revoked or replaced during generation."""
    expected = {
        h.chunk_id: (
            h.resource_id,
            h.text,
            h.title,
            h.page_numbers,
            h.source_refs,
            h.headings,
        )
        for h in hits
    }
    rows = conn.execute(
        "SELECT d.chunk_id, d.resource_id, d.text, r.title, d.page_numbers, d.source_refs, d.headings "
        + _READABLE
        + " AND d.chunk_id = ANY(%(ids)s)",
        {"user_id": user_id, "offering_id": offering_id, "ids": list(expected)},
    )
    return {row[0]: row[1:] for row in rows} == expected


def nearest(
    conn: Connection,
    vector: NDArray[np.float32],
    *,
    user_id: int,
    offering_id: int,
    top_k: int = DEFAULT_TOP_K,
    min_similarity: float = DEFAULT_MIN_SIMILARITY,
) -> list[SearchHit]:
    with conn.cursor(row_factory=class_row(SearchHit)) as cursor:
        cursor.execute(
            """
            SELECT d.chunk_id, d.resource_id, d.offering_id, r.title, d.content_type,
                   d.text, d.headings, d.page_numbers, d.source_refs,
                   1 - (d.embedding <=> %(vector)s) AS similarity
            """
            + _READABLE
            + """
              AND 1 - (d.embedding <=> %(vector)s) >= %(min_similarity)s
            ORDER BY similarity DESC, d.resource_id, d.chunk_index
            LIMIT %(top_k)s
            """,
            {
                "vector": vector,
                "user_id": user_id,
                "offering_id": offering_id,
                "top_k": top_k,
                "min_similarity": min_similarity,
            },
        )
        return cursor.fetchall()
