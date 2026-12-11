"""Opt-in integration test against acadence_db with the five-page fixture."""

import os
from dataclasses import astuple, replace
from pathlib import Path
from uuid import uuid4

import numpy as np
import pytest
from pgvector import Vector
from psycopg.errors import ForeignKeyViolation, UniqueViolation

from acadence_rag import db
from acadence_rag.chunk_repository import replace_resource_chunks
from acadence_rag.embeddings.chunks import EmbeddedChunk, embed_chunk_records
from acadence_rag.ingestion.chunking import build_chunk_records
from acadence_rag.ingestion.parser import convert_pdf


@pytest.fixture
def development_resources():
    with db.connect() as conn:
        (database,) = conn.execute("SELECT current_database()").fetchone()
        assert database == "acadence_db"
        (course,) = conn.execute(
            """
            INSERT INTO public.courses (course_code, course_name, created_at, updated_at)
            VALUES (%s, 'RAG integration test', now(), now()) RETURNING course_id
            """,
            (f"RAG-{uuid4().hex[:24]}",),
        ).fetchone()
        (offering,) = conn.execute(
            """
            INSERT INTO public.course_offerings (course_id, semester, year, section)
            VALUES (%s, 'FALL', 2026, 'TEST') RETURNING offering_id
            """,
            (course,),
        ).fetchone()
        first, second = (
            row[0]
            for row in conn.execute(
                """
                INSERT INTO public.resources (offering_id) VALUES (%s), (%s)
                RETURNING resource_id
                """,
                (offering, offering),
            )
        )

    try:
        yield offering, first, second
    finally:
        with db.connect() as conn:
            for resource in (first, second):
                replace_resource_chunks(resource, offering, [], [])
            conn.execute(
                "DELETE FROM public.resources WHERE resource_id IN (%s, %s)",
                (first, second),
            )
            conn.execute(
                "DELETE FROM public.course_offerings WHERE offering_id = %s",
                (offering,),
            )
            conn.execute("DELETE FROM public.courses WHERE course_id = %s", (course,))


def read_chunks(resource_id):
    with db.connect() as conn:
        return conn.execute(
            """
            SELECT chunk_id, resource_id, offering_id, chunk_index, content_type,
                   text, headings, page_numbers, source_refs, processing_status,
                   parent_chunk_id, subchunk_index, embedding, vector_dims(embedding)
            FROM public.document_chunks WHERE resource_id = %s ORDER BY chunk_index
            """,
            (resource_id,),
        ).fetchall()


@pytest.mark.skipif(
    not (os.getenv("ACADENCE_DATABASE_URL") and os.getenv("ACADENCE_TEST_DOCUMENT")),
    reason="Set ACADENCE_DATABASE_URL and ACADENCE_TEST_DOCUMENT for PostgreSQL testing",
)
def test_five_page_postgres_round_trip(development_resources):
    from docling_core.types.doc import DoclingDocument

    from acadence_rag.embeddings.encoder import EmbeddingService

    offering, resource, other_resource = development_resources
    path = Path(os.environ["ACADENCE_TEST_DOCUMENT"])
    document = (
        DoclingDocument.load_from_json(path)
        if path.suffix.lower() == ".json"
        else convert_pdf(path, max_pages=5)
    )
    assert len(document.pages) == 5
    records = build_chunk_records(document, resource, offering)
    assert len(records) == 29
    embedded = embed_chunk_records(records, EmbeddingService())
    assert len(embedded) == 28
    vectors = {item.record.chunk_id: item.vector for item in embedded}

    for run in (1, 2):
        replace_resource_chunks(resource, offering, records, embedded)
        rows = read_chunks(resource)
        dimensions = [row[-1] for row in rows]
        print(
            f"Run {run}: {len(rows)} rows, {dimensions.count(384)} vectors, "
            f"{dimensions.count(None)} NULL embeddings"
        )
        assert dimensions.count(384) == 28
        assert dimensions.count(None) == 1
        for record, row in zip(records, rows, strict=True):
            assert row[:-2] == astuple(record)
            vector, dimension = row[-2:]
            if record.chunk_id in vectors:
                assert dimension == 384
                if isinstance(vector, Vector):
                    vector = vector.to_numpy()
                np.testing.assert_array_equal(vector, vectors[record.chunk_id])
            else:
                assert vector is None
                assert record.content_type == "picture"
                assert record.processing_status == "needs_visual_description"

    (pending,) = (record for record in records if record.chunk_id not in vectors)
    other_pending = replace(
        pending,
        chunk_id=f"{other_resource}:picture",
        resource_id=other_resource,
        parent_chunk_id=None,
    )
    replace_resource_chunks(other_resource, offering, [other_pending], [])
    collision = replace(embedded[0].record, resource_id=other_resource)
    with pytest.raises(UniqueViolation):
        replace_resource_chunks(
            other_resource,
            offering,
            [collision],
            [EmbeddedChunk(collision, embedded[0].vector)],
        )
    assert read_chunks(other_resource)[0][:-2] == astuple(other_pending)
    assert len(read_chunks(resource)) == 29

    with pytest.raises(ForeignKeyViolation), db.connect() as conn:
        conn.execute(
            "UPDATE public.document_chunks SET offering_id = %s WHERE chunk_id = %s",
            (offering + 1, pending.chunk_id),
        )
    replace_resource_chunks(resource, offering, [pending], [])
    rows = read_chunks(resource)
    assert len(rows) == 1
    assert rows[0][:-2] == astuple(pending)
    print("Collision rolled back; smaller snapshot left 1 row.")
