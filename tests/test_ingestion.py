"""Integration checks with cached MiniLM and model-only Docling documents."""

import json
import sys
from types import SimpleNamespace

import pytest
from docling_core.types.doc import DoclingDocument, TableCell, TableData

from acadence_rag import cli
from acadence_rag.embeddings.input import MAX_EMBEDDING_TOKENS, embedding_input
from acadence_rag.ingestion.chunking import build_chunk_records
from acadence_rag.ingestion.table_processor import docling_table_rows, split_table_rows
from acadence_rag.ingestion.text_splitter import split_large_text


@pytest.fixture(scope="module")
def minilm():
    from acadence_rag.embeddings import tokenizer

    return tokenizer


def assert_ready(records, minilm):
    for record in records:
        assert record.processing_status == "ready_for_embedding"
        assert (
            minilm.count_tokens(
                embedding_input("\n".join(record.headings), record.text)
            )
            <= MAX_EMBEDDING_TOKENS
        )


@pytest.mark.parametrize(
    "text",
    [
        "  " + "word " * 253,
        "  café! " * 150 + "\r\n\t\r\n" + "漢字。 " * 90,
        " alpha beta. " * 100,
        "  café 漢字 emoji🙂 " * 100 + "\t ",
    ],
    ids=["exact", "paragraphs", "long-paragraph", "long-sentence"],
)
def test_real_tokenizer_lossless(text, minilm):
    parts = split_large_text(text, minilm.count_tokens, minilm.tokenizer, "Heading")
    assert "".join(parts) == text
    assert all(minilm.count_tokens(embedding_input("Heading", p)) <= 256 for p in parts)
    if minilm.count_tokens(embedding_input("Heading", text)) == 256:
        assert parts == [text]
    else:
        assert len(parts) > 1


def test_siblings_and_heading_budget(minilm):
    text = "  word " * 254
    item = SimpleNamespace(
        label="text", self_ref="#/texts/0", prov=[SimpleNamespace(page_no=2)]
    )
    meta = SimpleNamespace(headings=["Heading"], doc_items=[item])
    chunker = SimpleNamespace(chunk=lambda doc: [SimpleNamespace(text=text, meta=meta)])
    records = build_chunk_records(None, 10, 101, chunker=chunker)
    assert records == build_chunk_records(None, 10, 101, chunker=chunker)
    assert len(records) == 2
    assert_ready(records, minilm)
    assert "".join(r.text for r in records) == text
    for index, record in enumerate(records):
        assert record.chunk_id == f"10:{index:05d}"
        assert record.parent_chunk_id == "10:structural:00000"
        assert record.subchunk_index == record.chunk_index == index
        assert (record.resource_id, record.offering_id) == (10, 101)
        assert record.source_refs == ["#/texts/0"]
        assert record.page_numbers == [2]
        assert record.headings == ["Heading"]

    meta.headings = ["heading " * 254]
    (review,) = build_chunk_records(None, 10, 101, chunker=chunker)
    assert review.processing_status == "needs_review"
    assert review.text == text


def cell(row, col, text, *, header=False, span=1):
    return TableCell(
        text=text,
        column_header=header,
        col_span=span,
        start_row_offset_idx=row,
        end_row_offset_idx=row + 1,
        start_col_offset_idx=col,
        end_col_offset_idx=col + span,
    )


def test_tables_through_docling(minilm):
    doc = DoclingDocument(name="tables")
    doc.add_title(text="Algorithms")
    long_value = "  café sentence. " * 140 + "\n\n" + "汉字 " * 150 + " "
    table = doc.add_table(
        data=TableData(
            num_rows=4,
            num_cols=2,
            table_cells=[
                cell(0, 0, "Algorithm", header=True),
                cell(0, 1, "Description", header=True),
                cell(1, 0, "BFS"),
                cell(2, 0, "DFS"),
                cell(2, 1, "Stack"),
                cell(3, 0, "A*"),
                cell(3, 1, long_value),
            ],
        )
    )
    rows = docling_table_rows(table.data)
    assert rows[1] == ["BFS", ""]
    records = build_chunk_records(doc, 10, 101)
    assert_ready(records, minilm)
    first, *fragments = [r.text for r in records]
    assert (
        first
        == "Row 1\nAlgorithm: BFS\nDescription: \n\nRow 2\nAlgorithm: DFS\nDescription: Stack"
    )
    assert fragments.pop(0) == "Row 3\nAlgorithm: A*"
    prefix = "Row 3\nDescription: "
    assert len(fragments) > 1 and all(part.startswith(prefix) for part in fragments)
    assert "".join(part[len(prefix) :] for part in fragments) == long_value
    assert {r.parent_chunk_id for r in records} == {"10:structural:00000"}
    assert all(
        r.source_refs == [table.self_ref] and r.headings == ["Algorithms"]
        for r in records
    )


def test_merged_cells_for_review(minilm):
    doc = DoclingDocument(name="merged")
    table = doc.add_table(
        data=TableData(
            num_rows=1,
            num_cols=2,
            table_cells=[
                cell(0, 0, "Merged cell", span=2),
            ],
        )
    )
    (record,) = build_chunk_records(doc, 10, 101)
    assert record.processing_status == "needs_review"
    assert record.source_refs == [table.self_ref]
    assert table.data.table_cells[0].text == "Merged cell"


def test_header_only_table(minilm):
    assert split_table_rows([["Topic", "Description"]], minilm.count_tokens) == [
        "Topic\nDescription"
    ]


def test_cli_reports_and_persists(monkeypatch, tmp_path, capsys, minilm):
    doc = DoclingDocument(name="cli")
    doc.add_text(label="text", text="word " * 254)
    doc.add_text(label="text", text="word " * 500)
    doc.add_picture()
    doc.add_table(
        data=TableData(
            num_rows=1,
            num_cols=2,
            table_cells=[
                cell(0, 0, "Merged cell", span=2),
            ],
        )
    )
    monkeypatch.setattr(cli, "convert_pdf", lambda pdf, max_pages: doc)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "acadence-rag",
            "example.pdf",
            "--resource-id",
            "10",
            "--offering-id",
            "101",
            "--output-dir",
            str(tmp_path),
        ],
    )
    cli.main()
    output = capsys.readouterr().out
    assert "Original Docling structural chunks: 3" in output
    assert "Final chunk records: 5" in output
    assert "Text chunks: 3" in output
    assert "Table chunks: 1" in output
    assert "Picture chunks: 1" in output
    assert "Validated chunks: 3" in output
    assert "Pending chunks: 1" in output
    assert "Chunks requiring review: 1" in output
    directory = tmp_path / "resource_10"
    assert (directory / "docling_document.json").is_file()
    records = [
        json.loads(line)
        for line in (directory / "structural_chunks.jsonl")
        .read_text(
            encoding="utf-8",
        )
        .splitlines()
    ]
    (picture,) = [r for r in records if r["content_type"] == "picture"]
    assert picture["parent_chunk_id"] is None
    assert picture["source_refs"] == ["#/pictures/0"]
