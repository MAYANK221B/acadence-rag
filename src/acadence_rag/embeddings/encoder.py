"""Generate MiniLM embeddings for Acadence RAG."""

import numpy as np
from numpy.typing import NDArray
from sentence_transformers import SentenceTransformer

from acadence_rag.embeddings.input import MAX_EMBEDDING_TOKENS
from acadence_rag.embeddings.tokenizer import MODEL_NAME, count_tokens


class EmbeddingService:
    """Encode preformatted MiniLM inputs as normalized vectors."""

    def __init__(self) -> None:
        self.model = SentenceTransformer(MODEL_NAME)
        self.model.max_seq_length = MAX_EMBEDDING_TOKENS
        dimension = self.model.get_embedding_dimension()
        if dimension is None:
            raise RuntimeError(f"Embedding dimension is unavailable for {MODEL_NAME}")
        self.dimension = dimension

    def encode(self, texts: list[str]) -> NDArray[np.float32]:
        if not texts:
            return np.empty((0, self.dimension), dtype=np.float32)

        for index, text in enumerate(texts):
            tokens = count_tokens(text)
            if tokens > MAX_EMBEDDING_TOKENS:
                raise ValueError(
                    f"Embedding input at index {index} has {tokens} tokens, "
                    f"exceeding the {MAX_EMBEDDING_TOKENS}-token limit"
                )

        return self.model.encode(
            texts,
            batch_size=32,
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        )


if __name__ == "__main__":
    from acadence_rag.embeddings.input import embedding_input

    service = EmbeddingService()

    # Two sample chunks from academic material
    texts = [
        embedding_input(
            "Graph Algorithms", "BFS explores nodes level by level using a FIFO queue."
        ),
        embedding_input(
            "Graph Algorithms", "DFS explores nodes deeply before backtracking."
        ),
    ]

    embeddings = service.encode(texts)

    print("Embedding shape:", embeddings.shape)
    print("First embedding dimensions:", embeddings[0][:5])
