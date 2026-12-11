"""Local JSONL output for development and manual inspection."""

import json
from dataclasses import asdict
from pathlib import Path

from acadence_rag.ingestion.models import ChunkRecord


def write_chunk_records(records: list[ChunkRecord], destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8") as output:
        for record in records:
            output.write(json.dumps(asdict(record), ensure_ascii=False) + "\n")
