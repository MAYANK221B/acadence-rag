"""Fast tests using small fake Docling-like objects; no PDF models needed."""

from types import SimpleNamespace as Obj

import pytest

from acadence_rag.ingestion.chunking import build_chunk_records


class FakeChunker:
    def chunk(self, doc):
        yield Obj(
            text="BFS explores nodes level by level.",
            meta=Obj(
                headings=["Search Algorithms"],
                doc_items=[
                    Obj(label="text", self_ref="#/texts/2", prov=[Obj(page_no=3)])
                ],
            ),
        )
        yield Obj(
            text="| Algorithm | Frontier |\n| BFS | FIFO |",
            meta=Obj(
                headings=["Comparison"],
                doc_items=[
                    Obj(label="table", self_ref="#/tables/0", prov=[Obj(page_no=4)])
                ],
            ),
        )
        yield Obj(
            text="",
            meta=Obj(
                headings=["Search Tree"],
                doc_items=[
                    Obj(label="picture", self_ref="#/pictures/0", prov=[Obj(page_no=5)])
                ],
            ),
        )


def test_record_types_and_source_metadata():
    records = build_chunk_records(
        None,
        resource_id=10,
        offering_id=101,
        count_tokens=lambda text: len(text.split()) + 2,
        tokenizer=object(),
        chunker=FakeChunker(),
    )
    assert len(records) == 3
    assert [r.content_type for r in records] == ["text", "table", "picture"]
    assert [r.page_numbers for r in records] == [[3], [4], [5]]
    assert records[1].source_refs == ["#/tables/0"]
    assert records[0].processing_status == "ready_for_embedding"
    assert records[1].processing_status == "needs_review"
    assert records[2].processing_status == "needs_visual_description"
    assert records[0].chunk_id == "10:00000"


def test_invalid_ids_rejected():
    with pytest.raises(ValueError):
        build_chunk_records(
            None,
            resource_id=0,
            offering_id=101,
            count_tokens=lambda text: len(text.split()) + 2,
            tokenizer=object(),
            chunker=FakeChunker(),
        )


@pytest.mark.parametrize("text", ["", "  \n\t", "  café! \n"])
def test_empty_or_short_text(text):
    chunks = [Obj(text=text, meta=Obj(headings=[], doc_items=[]))]
    records = build_chunk_records(
        None,
        10,
        101,
        lambda value: len(value.split()) + 2,
        object(),
        Obj(chunk=lambda doc: chunks),
    )
    assert [record.text for record in records] == [text]
    assert records[0].processing_status == (
        "ready_for_embedding" if text.strip() else "needs_review"
    )


def test_final_validation_rejects_oversized_splitter_output(monkeypatch):
    from acadence_rag.ingestion import chunking

    original = "original content"
    chunk = Obj(text=original, meta=Obj(headings=["Heading"], doc_items=[]))
    monkeypatch.setattr(chunking, "split_large_text", lambda *args: ["word " * 256])
    (record,) = build_chunk_records(
        None,
        10,
        101,
        lambda value: len(value.split()) + 2,
        object(),
        Obj(chunk=lambda doc: [chunk]),
    )
    assert record.processing_status == "needs_review"
    assert record.text == original
