"""Preserve Docling provenance while building validated ingestion records."""

from acadence_rag.embeddings.input import MAX_EMBEDDING_TOKENS, embedding_input
from acadence_rag.ingestion.models import ChunkRecord
from acadence_rag.ingestion.table_processor import (
    TableLayoutError,
    docling_table_rows,
    split_table_rows,
)
from acadence_rag.ingestion.text_splitter import SplitError, split_large_text


def _label(item) -> str:
    label = getattr(item, "label", "")
    return str(getattr(label, "value", label)).lower()


def build_chunk_records(
    doc,
    resource_id: int,
    offering_id: int,
    count_tokens=None,
    tokenizer=None,
    chunker=None,
) -> list[ChunkRecord]:
    if resource_id <= 0 or offering_id <= 0:
        raise ValueError("Resource ID and offering ID must be positive")

    if count_tokens is None or tokenizer is None:
        from acadence_rag.embeddings import tokenizer as minilm

        count_tokens = minilm.count_tokens if count_tokens is None else count_tokens
        tokenizer = minilm.tokenizer if tokenizer is None else tokenizer

    if chunker is None:
        from docling.chunking import HierarchicalChunker

        chunker = HierarchicalChunker()

    records = []
    represented_refs = set()

    def append_records(kind, original, parts, headings, items, parent, status=None):
        heading = "\n".join(headings)
        if status is None:
            if parts and all(
                part.strip()
                and count_tokens(embedding_input(heading, part)) <= MAX_EMBEDDING_TOKENS
                for part in parts
            ):
                status = "ready_for_embedding"
            else:
                parts, status = [original], "needs_review"

        pages = sorted(
            {
                prov.page_no
                for item in items
                for prov in (getattr(item, "prov", None) or [])
            }
        )
        refs = list(
            dict.fromkeys(
                item.self_ref for item in items if getattr(item, "self_ref", None)
            )
        )
        represented_refs.update(refs)
        for subchunk_index, text in enumerate(parts):
            index = len(records)
            records.append(
                ChunkRecord(
                    chunk_id=f"{resource_id}:{index:05d}",
                    resource_id=resource_id,
                    offering_id=offering_id,
                    chunk_index=index,
                    content_type=kind,
                    text=text,
                    headings=headings.copy(),
                    page_numbers=pages.copy(),
                    source_refs=refs.copy(),
                    processing_status=status,
                    parent_chunk_id=parent,
                    subchunk_index=subchunk_index,
                )
            )

    for structural_index, chunk in enumerate(chunker.chunk(doc)):
        parent = f"{resource_id}:structural:{structural_index:05d}"
        items = list(chunk.meta.doc_items or [])
        headings = list(chunk.meta.headings or [])
        text = chunk.text
        tables = {item.self_ref: item for item in items if _label(item) == "table"}
        pictures = [item for item in items if _label(item) == "picture"]
        kind = "table" if tables else "picture" if pictures else "text"
        parts = []
        status = None

        try:
            if tables:
                table = next(iter(tables.values()))
                data = getattr(table, "data", None)
                if len(tables) != 1 or data is None:
                    raise TableLayoutError(
                        "A structural chunk must identify one source table"
                    )
                captions = getattr(table, "captions", [])
                caption_refs = {caption.cref for caption in captions}
                if (
                    getattr(table, "footnotes", None)
                    or getattr(table, "children", None)
                    or any(
                        item.self_ref not in {*tables, *caption_refs} for item in items
                    )
                ):
                    raise TableLayoutError(
                        "Table contains additional structured content"
                    )
                rows = docling_table_rows(data)
                if captions:
                    caption = table.caption_text(doc)
                    if caption:
                        headings.append(caption)
                    items.extend(ref.resolve(doc) for ref in captions)
                parts = split_table_rows(
                    rows,
                    count_tokens,
                    "\n".join(headings),
                    tokenizer=tokenizer,
                )
            elif pictures:
                parts, status = [text], "needs_visual_description"
            elif text.strip():
                parts = split_large_text(
                    text, count_tokens, tokenizer, "\n".join(headings)
                )
        except (SplitError, TableLayoutError):
            parts = []

        # Review records point back to the complete table in Docling JSON.
        append_records(kind, text, parts, headings, items, parent, status)

    # The default image placeholder is empty, so Docling can omit pictures.
    for collection, kind, status in (
        ("tables", "table", "needs_review"),
        ("pictures", "picture", "needs_visual_description"),
    ):
        for item in getattr(doc, collection, []):
            if item.self_ref not in represented_refs:
                related = [ref.resolve(doc) for ref in getattr(item, "captions", [])]
                append_records(kind, "", [""], [], [item, *related], None, status)

    return records
