"""Loopback-only FastAPI fixture launched by RagHttpContractTest."""

import os
import socket
import sys
from threading import Thread

import uvicorn

from acadence_rag import api
from acadence_rag.answers import answer
from acadence_rag.context import build_context
from acadence_rag.retrieval.models import SearchHit


def search(*, user_id, offering_id, question, encoder):
    assert (user_id, offering_id, question) == (5, 1, "Explain BFS")
    return [SearchHit("53:4", 53, 1, "Report", "text", "Evidence", [], [1], ["ref"], 0.5)]


if __name__ == "__main__":
    os.environ["ACADENCE_DATABASE_URL"] = "fixture"
    os.environ["ACADENCE_WORKER"] = "0"
    api._encoder = lambda: None
    api.search = search
    api._check_sources = lambda request, context: None
    api.build_context = lambda q, hits: build_context(q, hits, count_tokens=len)
    api.answer = lambda ctx: answer(ctx, lambda _: "Evidence [S1]")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(api.app, log_level="error"))
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        while thread.is_alive() and not server.started:
            thread.join(0.05)
        if not server.started:
            raise RuntimeError("FastAPI startup failed")
        print(sock.getsockname()[1], flush=True)
        sys.stdin.readline()
        server.should_exit = True
        thread.join(5)
