"""Opt-in integration test against acadence_db with the five-page fixture."""

import hashlib
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import astuple, replace
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import numpy as np
import pytest
from pgvector import Vector
from psycopg.errors import CheckViolation, ForeignKeyViolation, UniqueViolation

from acadence_rag import cli, db
from acadence_rag.chunk_repository import (
    IngestionConflict,
    ingestion,
    replace_resource_chunks,
)
from acadence_rag.embeddings.chunks import EmbeddedChunk, embed_chunk_records
from acadence_rag.ingestion.chunking import build_chunk_records
from acadence_rag.ingestion.models import ChunkRecord
from acadence_rag.ingestion.parser import convert_pdf


@pytest.fixture
def development_resources():
    if not os.getenv("ACADENCE_DATABASE_URL"):
        pytest.skip("Set ACADENCE_DATABASE_URL for PostgreSQL testing")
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
            conn.execute(
                "DELETE FROM public.document_chunks WHERE resource_id IN (%s, %s)",
                (first, second),
            )
            conn.execute(
                "DELETE FROM public.resources WHERE resource_id IN (%s, %s)",
                (first, second),
            )
            conn.execute(
                "DELETE FROM public.course_offerings WHERE offering_id = %s",
                (offering,),
            )
            conn.execute("DELETE FROM public.courses WHERE course_id = %s", (course,))


def persist(resource, offering, records, embedded):
    with ingestion(resource, offering) as claim:
        replace_resource_chunks(claim, records, embedded)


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
        persist(resource, offering, records, embedded)
        rows = read_chunks(resource)
        dimensions = [row[-1] for row in rows]
        print(
            f"Run {run}: {len(rows)} rows, {dimensions.count(384)} vectors, "
            f"{dimensions.count(None)} NULL embeddings"
        )
        assert dimensions.count(384) == 28
        assert dimensions.count(None) == 1
        for record, row in zip(records, rows, strict=True):
            expected = (
                replace(record, processing_status="embedded")
                if record.chunk_id in vectors
                else record
            )
            assert row[:-2] == astuple(expected)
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
    for chunk_id, invalid_status in [
        (pending.chunk_id, "embedded"),
        (pending.chunk_id, "ready_for_embedding"),
        (embedded[0].record.chunk_id, "needs_review"),
        (embedded[0].record.chunk_id, "ready_for_embedding"),
    ]:
        with pytest.raises(CheckViolation), db.connect() as conn:
            conn.execute(
                "UPDATE public.document_chunks SET processing_status=%s WHERE chunk_id=%s",
                (invalid_status, chunk_id),
            )
    other_pending = replace(
        pending,
        chunk_id=f"{other_resource}:picture",
        resource_id=other_resource,
        parent_chunk_id=None,
    )
    persist(other_resource, offering, [other_pending], [])
    collision = replace(embedded[0].record, resource_id=other_resource)
    with pytest.raises(UniqueViolation):
        persist(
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
    persist(resource, offering, [pending], [])
    rows = read_chunks(resource)
    assert len(rows) == 1
    assert rows[0][:-2] == astuple(pending)
    print("Collision rolled back; smaller snapshot left 1 row.")


def test_concurrent_claims(development_resources):
    offering, first, second = development_resources
    gate = Barrier(2, timeout=15)

    def worker(resource):
        with ingestion(resource, offering) as claim:
            gate.wait()
            with pytest.raises(IngestionConflict), ingestion(resource, offering):
                pytest.fail("Active lease was stolen")
            gate.wait()
            replace_resource_chunks(claim, [], [])

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(worker, [first, second]))


def test_registered_cli_retry(development_resources, tmp_path, monkeypatch):
    from docling_core.types.doc import DoclingDocument

    offering, first, _ = development_resources
    pdf = tmp_path / "fixture.pdf"
    pdf.write_bytes(b"wrong bytes")
    content = b"%PDF-fixture"
    with db.connect() as conn:
        user = conn.execute(
            """INSERT INTO public.users
               (full_name,email,password_hash,account_status,created_at,updated_at)
               VALUES ('test',%s,'unused','ACTIVE',now(),now()) RETURNING user_id""",
            (f"{uuid4()}@example.test",),
        ).fetchone()[0]
        conn.execute(
            """UPDATE public.resources SET uploaded_by_id=%s, sha256=%s, title='fixture',
               resource_type='PDF', original_filename='fixture.pdf',
               mime_type='application/pdf', storage_key='fixture' WHERE resource_id=%s""",
            (user, hashlib.sha256(content).hexdigest(), first),
        )
    try:
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "acadence-rag",
                str(pdf),
                "--resource-id",
                str(first),
                "--offering-id",
                str(offering),
                "--output-dir",
                str(tmp_path),
                "--persist-postgres",
            ],
        )
        with pytest.raises(ValueError, match="differs"):
            cli.main()
        with db.connect() as conn:
            assert conn.execute(
                "SELECT processing_status FROM public.resources WHERE resource_id=%s",
                (first,),
            ).fetchone() == ("FAILED",)
        pdf.write_bytes(content)
        doc = DoclingDocument(name="fixture")
        doc.add_text(label="text", text="Retry succeeded.")
        monkeypatch.setattr(cli, "convert_pdf", lambda pdf, max_pages: doc)
        cli.main()
        rows = read_chunks(first)
        assert len(rows) == 1 and rows[0][-1] == 384
        assert rows[0][9] == "embedded"
    finally:
        with db.connect() as conn:
            conn.execute(
                "UPDATE public.resources SET uploaded_by_id=NULL, sha256=NULL WHERE resource_id=%s",
                (first,),
            )
            conn.execute("DELETE FROM public.users WHERE user_id=%s", (user,))


def test_expired_worker_cannot_overwrite_retry(development_resources):
    offering, first, _ = development_resources
    with pytest.raises(IngestionConflict), ingestion(first, offering + 1):
        pytest.fail("Incorrect offering accepted")
    with ingestion(first, offering) as old:
        with db.connect() as conn:
            assert conn.execute(
                "UPDATE public.resources SET lease_until = now() WHERE resource_id = %s "
                "RETURNING visibility",
                (first,),
            ).fetchone() == ("RESTRICTED",)
        with pytest.raises(IngestionConflict):
            replace_resource_chunks(old, [], [])
        picture = ChunkRecord(
            f"{first}:pic",
            first,
            offering,
            0,
            "picture",
            "",
            ["Heading"],
            [1],
            ["#/pictures/0"],
            "needs_visual_description",
        )
        persist(first, offering, [picture], [])
        with pytest.raises(IngestionConflict):
            replace_resource_chunks(old, [], [])
    assert read_chunks(first)[0][:-2] == astuple(picture)
    with db.connect() as conn:
        assert conn.execute(
            "SELECT processing_status, lease_until FROM public.resources WHERE resource_id=%s",
            (first,),
        ).fetchone() == ("READY", None)
