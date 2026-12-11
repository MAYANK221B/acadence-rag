"""Verify the embedding service with the real MiniLM model."""

import numpy as np
import pytest

from acadence_rag.embeddings.encoder import EmbeddingService
from acadence_rag.embeddings.input import MAX_EMBEDDING_TOKENS, embedding_input


@pytest.fixture(scope="module")
def service():
    return EmbeddingService()


def test_encode_batch(service):
    texts = [
        embedding_input("Algorithms", "word " * (MAX_EMBEDDING_TOKENS - 3)),
        embedding_input("Algorithms", "DFS explores deeply before backtracking."),
    ]
    vectors = service.encode(texts)

    assert vectors.shape == (2, 384)
    assert vectors.dtype == np.float32
    assert np.isfinite(vectors).all()
    np.testing.assert_allclose(np.linalg.norm(vectors, axis=1), 1.0, atol=1e-6)


def test_empty_batch(service):
    vectors = service.encode([])

    assert vectors.shape == (0, 384)
    assert vectors.dtype == np.float32


def test_oversized_input_rejected_before_inference(service, monkeypatch):
    def unexpected_encode(*args, **kwargs):
        pytest.fail("Inference ran before the entire batch was validated")

    monkeypatch.setattr(service.model, "encode", unexpected_encode)
    oversized = embedding_input("Algorithms", "word " * (MAX_EMBEDDING_TOKENS - 2))

    with pytest.raises(ValueError, match=r"index 1 has 257 tokens"):
        service.encode(["A valid input", oversized])
