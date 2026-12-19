import json
from dataclasses import replace

import pytest

from acadence_rag.context import build_context
from acadence_rag.retrieval.models import SearchHit

HIT = SearchHit(
    "53:4", 53, 1, "Project", "text", 'A "quote"\n→ B', ["Flow"], [1, 2], ["ref"], 0.3
)


def test_rank_and_citation_lookup():
    second = replace(HIT, chunk_id="53:3", title=None, page_numbers=[], similarity=0.8)
    ctx = build_context(" q ", [HIT, second], count_tokens=len)
    data = json.loads(ctx.content)
    assert data["question"] == "q"
    assert data["sources"][0] == {
        "id": "S1",
        "title": "Project",
        "pages": [1, 2],
        "headings": ["Flow"],
        "text": HIT.text,
    }
    assert data["sources"][1]["id"] == "S2"
    assert ctx.citations == {"S1": HIT, "S2": second}
    assert ctx.citations["S1"].source_refs == ["ref"]


def test_budget_includes_json_and_skips_whole_passages():
    exact = build_context("q", [HIT], count_tokens=len)
    large = replace(HIT, chunk_id="big", text="x" * 500)
    blank = replace(HIT, chunk_id="blank", text=" ")
    ctx = build_context(
        "q", [large, blank, HIT], count_tokens=len, token_budget=len(exact.content)
    )
    assert ctx.content == exact.content
    assert ctx.token_count == len(ctx.content)
    assert ctx.omitted_chunk_ids == ("big", "blank")
    assert ctx.citations == {"S1": HIT}
    short = build_context(
        "q", [HIT], count_tokens=len, token_budget=ctx.token_count - 1
    )
    assert short.content == build_context("q", [], count_tokens=len).content
    assert json.loads(short.content)["sources"] == []
    assert not short.citations


@pytest.mark.parametrize(("question", "budget"), [(" ", 100), ("q", 0), ("q", 1)])
def test_invalid_input(question, budget):
    with pytest.raises(ValueError):
        build_context(question, [], count_tokens=len, token_budget=budget)
