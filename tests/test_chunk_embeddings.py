"""Check chunk filtering, formatting, and vector association."""

from unittest.mock import Mock

import numpy as np
import pytest

from acadence_rag.embeddings.chunks import embed_chunk_records
from acadence_rag.ingestion.models import ChunkRecord


def chunk(index, status, kind="text", *, headings=(), text="Example"):
    return ChunkRecord(
        chunk_id=f"10:{index:05d}",
        resource_id=10,
        offering_id=101,
        chunk_index=index,
        content_type=kind,
        text=text,
        headings=list(headings),
        page_numbers=[2],
        source_refs=["#/tables/0" if kind == "table" else "#/texts/0"],
        processing_status=status,
        parent_chunk_id="10:structural:00000",
        subchunk_index=index,
    )


def test_embed_ready_records_in_input_order():
    table = chunk(
        3,
        "ready_for_embedding",
        "table",
        headings=("Algorithms", "Comparison"),
        text="  Row 1\nMethod: BFS\n",
    )
    text = chunk(0, "ready_for_embedding", text="  An example. ")
    picture = chunk(1, "needs_visual_description", "picture")
    review = chunk(2, "needs_review")
    vectors = np.eye(2, 384, dtype=np.float32)
    service = Mock()
    service.encode.return_value = vectors

    result = embed_chunk_records(iter([picture, table, review, text]), service)

    service.encode.assert_called_once_with(
        ["Algorithms\nComparison\n  Row 1\nMethod: BFS\n", "  An example. "]
    )
    assert [item.record.chunk_id for item in result] == [table.chunk_id, text.chunk_id]
    assert result[0].record is table
    assert result[1].record is text
    np.testing.assert_array_equal(result[0].vector, vectors[0])
    np.testing.assert_array_equal(result[1].vector, vectors[1])


@pytest.mark.parametrize(
    "records", [[], [chunk(1, "needs_visual_description", "picture")]]
)
def test_no_eligible_records_skip_encoder(records):
    service = Mock()

    assert embed_chunk_records(records, service) == []
    service.encode.assert_not_called()
