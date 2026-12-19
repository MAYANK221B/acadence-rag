import pytest
from fastapi.testclient import TestClient

from acadence_rag import api


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ACADENCE_RAG_TOKEN", "test-token")
    monkeypatch.setenv("ACADENCE_DATABASE_URL", "test")
    monkeypatch.setenv("ACADENCE_WORKER", "0")
    monkeypatch.setattr(api, "_encoder", lambda: None)
    with TestClient(api.app) as client:
        yield client


DATA = {"user_id": 5, "offering_id": 1, "question": "Explain BFS"}
AUTH = {"Authorization": "Bearer test-token"}


def test_access(client, monkeypatch):
    assert client.post("/internal/answer", json=DATA).status_code == 401
    monkeypatch.delenv("ACADENCE_RAG_TOKEN")
    assert client.post("/internal/answer", json=DATA, headers=AUTH).status_code == 503


def test_answer(client, monkeypatch):
    monkeypatch.setattr(api, "_check_sources", lambda request, context: None)
    calls = []
    monkeypatch.setattr(api, "search", lambda **kw: calls.append(kw) or [])
    monkeypatch.setattr(api, "build_context", lambda q, hits: (q, hits))
    result = {"answer": "Test [S1]", "citations": {"S1": {"pages": [1]}}}
    monkeypatch.setattr(api, "answer", lambda ctx: result)
    assert client.post("/internal/answer", json=DATA, headers=AUTH).json() == result
    assert calls == [dict(DATA, encoder=None)]


@pytest.mark.parametrize("bad", [{"user_id": 0}, {"question": " "}, {"role": "TA"}])
def test_validation(client, bad):
    assert (
        client.post("/internal/answer", json=DATA | bad, headers=AUTH).status_code
        == 422
    )


def test_revocation_during_generation(client, monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace

    context = SimpleNamespace(citations={"S1": object()})
    monkeypatch.setattr(api, "search", lambda **kwargs: [])
    monkeypatch.setattr(api, "build_context", lambda *args: context)
    monkeypatch.setattr(api.db, "connect", nullcontext)
    decisions = iter([True, False])
    monkeypatch.setattr(api, "still_readable", lambda *args: next(decisions))
    monkeypatch.setattr(api, "answer", lambda ctx: {"answer": "private text"})
    result = client.post("/internal/answer", json=DATA, headers=AUTH)
    assert result.status_code == 403
    assert "private text" not in result.text
