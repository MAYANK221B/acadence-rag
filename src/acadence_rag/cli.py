"""Local command-line entry point. An API adapter will be added later."""

import argparse
import hashlib
import shutil
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from acadence_rag.config import load_local_config
from acadence_rag.embeddings.input import MAX_EMBEDDING_TOKENS
from acadence_rag.ingestion.chunking import build_chunk_records
from acadence_rag.ingestion.parser import convert_pdf
from acadence_rag.ingestion.storage import write_chunk_records


def main() -> None:
    load_local_config()
    parser = argparse.ArgumentParser(prog="acadence-rag")

    parser.add_argument(
        "pdf",
        type=Path,
        help="Local PDF resource to process",
    )
    parser.add_argument("--resource-id", type=int, required=True)
    parser.add_argument("--offering-id", type=int, required=True)
    parser.add_argument("--max-pages", type=int, default=3)
    parser.add_argument(
        "--persist-postgres",
        action="store_true",
        help="Embed chunks and replace the resource's PostgreSQL chunk snapshot",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data/processed"),
    )

    args = parser.parse_args()
    if not args.persist_postgres:
        process(args, args.pdf)
        return

    from acadence_rag.chunk_repository import ingestion

    with ingestion(args.resource_id, args.offering_id) as claim:
        if claim.sha256 is None:  # Legacy resources have no registered digest.
            process(args, args.pdf, claim)
            return
        with TemporaryDirectory() as directory:
            pdf = Path(directory) / args.pdf.name
            shutil.copyfile(args.pdf, pdf)
            with pdf.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != claim.sha256:
                    raise ValueError("PDF differs from the registered resource")
            process(args, pdf, claim)


def process(args, pdf: Path, claim=None) -> None:
    # Later, IDs and permissions will come from our Spring Boot backend.
    doc = convert_pdf(pdf, max_pages=args.max_pages)

    # Convert Docling structural chunks into final chunk records.
    # Oversized text is split automatically and validated.
    records = build_chunk_records(
        doc=doc,
        resource_id=args.resource_id,
        offering_id=args.offering_id,
    )

    # Save the structured document and chunk records.
    output_dir = args.output_dir / f"resource_{args.resource_id}"
    if claim is not None:
        output_dir /= f"ingestion_{claim.version}"
    output_dir.mkdir(parents=True, exist_ok=True)

    doc.save_as_json(output_dir / "docling_document.json")

    write_chunk_records(
        records,
        output_dir / "structural_chunks.jsonl",
    )

    if claim is not None:
        from acadence_rag.chunk_repository import replace_resource_chunks
        from acadence_rag.embeddings.chunks import embed_chunk_records
        from acadence_rag.embeddings.encoder import EmbeddingService

        embedded = embed_chunk_records(records, EmbeddingService())
        replace_resource_chunks(claim, records, embedded)
        print(f"Persisted {len(records)} chunks to PostgreSQL.")

    content_types = Counter(record.content_type for record in records)
    statuses = Counter(record.processing_status for record in records)
    parents = {record.parent_chunk_id for record in records if record.parent_chunk_id}

    print(f"\nPages converted: {len(doc.pages)}")
    print(f"Tables detected: {len(doc.tables)}")
    print(f"Pictures detected: {len(doc.pictures)}")
    print(f"Original Docling structural chunks: {len(parents)}")
    print(f"Final chunk records: {len(records)}")
    for kind in ("text", "table", "picture"):
        print(f"{kind.capitalize()} chunks: {content_types[kind]}")
    print(f"Validated chunks: {statuses['ready_for_embedding']}")
    print(f"Pending chunks: {statuses['needs_visual_description']}")
    print(f"Chunks requiring review: {statuses['needs_review']}")
    print(f"Embedding token limit: {MAX_EMBEDDING_TOKENS}")
    print(f"Output: {output_dir.resolve()}")


if __name__ == "__main__":
    main()
