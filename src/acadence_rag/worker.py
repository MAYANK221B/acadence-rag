"""Consume only committed API uploads. PostgreSQL owns the durable job state."""

import hashlib
import logging
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from . import db
from .chunk_repository import IngestionConflict, ingestion, replace_resource_chunks
from .embeddings.chunks import embed_chunk_records
from .ingestion.parser import convert_pdf

log = logging.getLogger(__name__)
MAX_BYTES = 20 * 1024 * 1024


def pending(*, offering_id=None):
    with db.connect() as conn:
        return conn.execute(
            """
            SELECT resource_id, offering_id, storage_key FROM public.resources
            WHERE storage_key LIKE 'api-%%' AND sha256 IS NOT NULL
              AND (%s::bigint IS NULL OR offering_id=%s)
              AND (processing_status = 'PENDING' OR
                  (processing_status = 'PROCESSING' AND lease_until <= now()))
            ORDER BY updated_at, resource_id LIMIT 1
        """,
            (offering_id, offering_id),
        ).fetchone()


def snapshot(root: Path, key: str, digest: str, target: Path):
    if not re.fullmatch(r"api-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\.pdf", key):
        raise ValueError("Invalid storage key")
    path = root / key
    if (
        path.is_symlink()
        or not path.is_file()
        or path.resolve().parent != root.resolve()
    ):
        raise ValueError("Invalid resource path")
    with path.open("rb") as source:
        data = source.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES or not data.startswith(b"%PDF-"):
        raise ValueError("Invalid PDF")
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Resource digest mismatch")
    target.write_bytes(data)


def process(job, encoder, model_lock):
    from .ingestion.chunking import build_chunk_records

    resource, offering, key = job
    root = Path(
        os.environ.get("ACADENCE_RESOURCE_DIR", Path.home() / ".acadence/resources")
    )
    with (
        ingestion(resource, offering, storage_key=key) as claim,
        TemporaryDirectory() as temp,
    ):
        pdf = Path(temp) / "resource.pdf"
        snapshot(root, key, claim.sha256, pdf)
        document = convert_pdf(pdf, page_limit=200)
        records = build_chunk_records(document, resource, offering)
        with model_lock:
            embedded = embed_chunk_records(records, encoder())
        if not embedded:
            raise ValueError("No searchable content")
        replace_resource_chunks(claim, records, embedded)


def run(stop, encoder, model_lock):
    while not stop.is_set():
        job = None
        try:
            job = pending()
            if job:
                process(job, encoder, model_lock)
                continue
        except IngestionConflict:
            pass
        except Exception as exc:  # noqa: BLE001 - isolate each queued document
            # Never log uploaded text, DB connection strings or provider responses.
            log.error(
                "Ingestion failure for resource %s (%s)",
                job[0] if job else None,
                type(exc).__name__,
            )
        stop.wait(3)
