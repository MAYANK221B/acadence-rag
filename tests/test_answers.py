import json
import sys

import httpx
import pytest

from acadence_rag.answers import INSUFFICIENT, AnswerError, answer
from acadence_rag.context import build_context
from acadence_rag.retrieval import __main__ as cli
from acadence_rag.retrieval.models import SearchHit

HIT = SearchHit("53:4", 53, 1, "Report", "text", "Evidence", [], [1], ["ref"], 0.5)
CTX = build_context("Question?", [HIT], count_tokens=len)


@pytest.mark.parametrize("provider", ["groq", "openai"])
def test_answer_cli(monkeypatch, capsys, provider):
    def post(url, *, headers, json, timeout):
        if provider == "groq":
            assert url == "https://api.groq.com/openai/v1/responses"
            assert json["model"] == "openai/gpt-oss-120b"
            assert "store" not in json
        else:
            assert url == "https://api.openai.com/v1/responses"
            assert json["store"] is False
            assert json["model"] == "sample"
        assert headers["Authorization"] == "Bearer test"
        assert json["input"] == CTX.content
        part = {"type": "output_text", "text": "Evidence [S1]"}
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={
                "status": "completed",
                "output": [
                    {"type": "reasoning"},
                    {"type": "message", "content": [part]},
                ],
            },
        )

    monkeypatch.setenv("ACADENCE_LLM_PROVIDER", provider)
    monkeypatch.delenv("ACADENCE_GROQ_MODEL", raising=False)
    monkeypatch.setenv(f"{provider.upper()}_API_KEY", "test")
    monkeypatch.setenv("ACADENCE_OPENAI_MODEL", "sample")
    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setattr(cli, "search", lambda **kw: [HIT])
    monkeypatch.setattr(cli, "build_context", lambda *a, **kw: CTX)
    monkeypatch.setattr(
        sys,
        "argv",
        ["retrieval", "Question?", "--user-id", "5", "--offering-id", "1", "--answer"],
    )
    cli.main()
    result = json.loads(capsys.readouterr().out)
    assert result["answer"] == "Evidence [S1]"
    assert result["citations"]["S1"]["chunk_id"] == "53:4"


def test_insufficient_and_no_key(monkeypatch):
    monkeypatch.delenv("ACADENCE_LLM_PROVIDER", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "unused")
    empty = build_context("q", [], count_tokens=len)
    assert (
        answer(empty)
        == answer(CTX, lambda _: "INSUFFICIENT")
        == {"answer": INSUFFICIENT, "citations": {}}
    )
    with pytest.raises(AnswerError, match="GROQ_API_KEY"):
        answer(CTX)


@pytest.mark.parametrize("text", ["Uncited", "Wrong [S2]", "Mixed [S1] [S0]", "[S1]"])
def test_invalid_citations(text):
    with pytest.raises(AnswerError, match="citations"):
        answer(CTX, lambda _: text)
