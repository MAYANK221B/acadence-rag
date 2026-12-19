"""Internal API for the authenticated Acadence backend."""

import os
import secrets
from contextlib import asynccontextmanager
from functools import cache
from threading import Event, Lock, Thread

import psycopg
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from . import db
from .answers import AnswerError, answer
from .config import load_local_config
from .context import build_context
from .retrieval.repository import still_readable
from .retrieval.service import search


@asynccontextmanager
async def lifespan(app):
    load_local_config()
    if (
        not os.getenv("ACADENCE_DATABASE_URL")
        or os.getenv("ACADENCE_WORKER", "1") == "0"
    ):
        yield
        return
    from .worker import run

    stop = Event()
    worker = Thread(target=run, args=(stop, _encoder, _model_lock), daemon=True)
    worker.start()
    try:
        yield
    finally:
        stop.set()
        worker.join(timeout=5)


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
_model_lock = Lock()


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)
    user_id: int = Field(gt=0)
    offering_id: int = Field(gt=0)
    question: str = Field(min_length=1, max_length=2000)


@cache
def _encoder():
    from .embeddings.encoder import EmbeddingService

    return EmbeddingService()


def _check_sources(request, context):
    if context.citations:
        with db.connect() as conn:
            if not still_readable(
                conn,
                request.user_id,
                request.offering_id,
                list(context.citations.values()),
            ):
                raise HTTPException(403, "Source access changed")


@app.post("/internal/answer")
def generate(request: Question, authorization: str = Header(default="")):
    token = os.getenv("ACADENCE_RAG_TOKEN", "").strip()
    if not token or not os.getenv("ACADENCE_DATABASE_URL", "").strip():
        raise HTTPException(503, "RAG service is not configured")
    if not secrets.compare_digest(authorization.encode(), f"Bearer {token}".encode()):
        raise HTTPException(401, "Invalid service credentials")
    try:
        # Serialize local inference on this workstation, leaving HTTP calls concurrent.
        with _model_lock:
            hits = search(**request.model_dump(), encoder=_encoder())
            context = build_context(request.question, hits)
        _check_sources(request, context)
        result = answer(context)
        _check_sources(request, context)
        return result
    except psycopg.Error:
        raise HTTPException(503, "Course data unavailable") from None
    except AnswerError:
        raise HTTPException(502, "Answer generation failed") from None
    except ValueError:
        raise HTTPException(422, "Invalid question") from None
