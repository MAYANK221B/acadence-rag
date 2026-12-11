# Acadence Python RAG Service — Milestone 1

**Goal:** Convert course PDFs with Docling and produce token-validated text and table records with source references and course metadata.

## Windows setup (PowerShell)

Open a terminal in this folder:

```powershell
uv sync --python 3.14
uv run python -m acadence_rag --help
uv run pytest
```

The first dependency install can be large. `uv` creates a local `.venv` and a lockfile. You do **not** need to activate your old `.venv-docling` environment.

## PostgreSQL development connection

Set `ACADENCE_DATABASE_URL` in the process environment to your development PostgreSQL DSN. Keep credentials in your local secret configuration. If you use a PostgreSQL password file, the DSN can omit the password. Enable the `vector` extension in the target database before opening a connection with `acadence_rag.db.connect()`. The connection helper registers the pgvector adapter for NumPy vectors.

The Spring Boot backend manages the shared application tables through Flyway. The PDF ingestion CLI still writes its development JSON artifacts.

## Process the known AI midterm PDF

Place this project folder alongside your existing PDF inside `Acadence_RAG`:

```
Acadence_RAG/
├── AI_Midterm_Open_Book_Illustrated_Guide.pdf
├── 02_Docling_Extraction.ipynb
└── acadence-rag-starter/
```

Then, from the project folder, run:

```powershell
uv run python -m acadence_rag "..\AI_Midterm_Open_Book_Illustrated_Guide.pdf" --resource-id 10 --offering-id 101 --max-pages 3
```

The IDs are **development examples only**. Real IDs and authorization will come from Spring Boot.

Output:
- `data/processed/resource_10/docling_document.json` — complete Docling structure, including original table data and provenance.
- `data/processed/resource_10/structural_chunks.jsonl` — one JSON object per final record, with course and resource IDs, pages, headings, source references, processing status, and structural parent metadata.

To inspect the first three records in Jupyter:

```python
import json
from pathlib import Path

path = Path("data/processed/resource_10/structural_chunks.jsonl")
with path.open(encoding="utf-8") as file:
    first_three = [json.loads(next(file)) for _ in range(3)]

for record in first_three:
    print(record["content_type"], record["page_numbers"], record["text"][:250])
```

## How ingestion records are built

Each Docling structural chunk has a stable parent ID within an unchanged ingestion. Final records have sequential indexes and sibling indexes within their parent. Detected items Docling omitted from its structural output have source references and no parent ID.

Text and supported tables use the same 256-token MiniLM limit, including headings and special tokens. Text is split at paragraph, sentence, or token boundaries. Table chunks group rows where possible and split large cell values with their row and column labels. Validated records are marked `ready_for_embedding`. Unsupported layouts and content that cannot fit are marked `needs_review`. The complete source table is available in the Docling JSON. Pictures are listed as `needs_visual_description`.

## Next milestones

1. MiniLM embeddings and local semantic search.
2. Retrieval evaluation and reranking.
3. PostgreSQL/pgvector persistence and metadata filtering.
4. FastAPI, Spring Boot integration and LLM-based answers with citations.

## Notes

- The first Docling run may download PDF-processing models.
- `data/processed/` and PDFs are ignored by git to avoid accidentally committing course documents or private information.
- The current chunk IDs are demonstration IDs and should gain ingestion-version handling before production.
