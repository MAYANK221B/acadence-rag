"""Untruncated token counting for the MiniLM embedding model."""

from transformers import AutoTokenizer

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"

tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME, use_fast=True)


def count_tokens(text: str) -> int:
    return len(tokenizer.encode(text, add_special_tokens=True, truncation=False))
