"""MiniLM embedding input shared by ingestion and token counting."""

MAX_EMBEDDING_TOKENS = 256


def embedding_input(heading: str, text: str) -> str:
    return "\n".join(part for part in (heading, text) if part)
