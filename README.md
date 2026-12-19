# Acadence Python RAG Service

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

Set `ACADENCE_DATABASE_URL` in the Python project's private `.env` to your development PostgreSQL DSN. URL-encode special characters in the username and password. If you use a PostgreSQL password file, the DSN can omit the password. Enable the `vector` extension in the target database before opening a connection with `acadence_rag.db.connect()`. The connection helper registers the pgvector adapter for NumPy vectors.

The Spring Boot backend manages the shared application tables through Flyway.
Apply V8 before using `--persist-postgres`. See the [integration review](docs/resource-ingestion.md)
and [deployed schema](docs/schema-v8.md).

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

## Persist an existing resource

The local JSONL describes chunks before encoding. Rows marked `ready_for_embedding`
there are stored as `embedded` in PostgreSQL together with their vectors.

Supply the registered IDs and the original PDF. Set the page limit explicitly
because the development default processes only three pages.

```powershell
uv run python -m acadence_rag $pdf --resource-id $resourceId --offering-id $offeringId --max-pages $pageCount --persist-postgres
```

This replaces the entire snapshot, even when only a page range is parsed.
Persisted runs write artifacts in `data/processed/resource_<id>/ingestion_<version>/`.
Local-only runs keep the original output layout.

## Search a course offering

With V8 and the same database configuration, run a local search from the project root.

```powershell
.venv/Scripts/python.exe -m acadence_rag.retrieval "What is the objective of the Acadence project?" --user-id 5 --offering-id 1 --top-k 3
```

The CLI simulates the user ID for development. An API must supply the authenticated
actor from Spring Boot. Never trust a client-provided user ID for authorization.
The query checks active membership, visibility and grants, and searches only READY
resources with embedded chunks. Results include text, citations and cosine similarity.
Higher scores indicate closer matches. Scores are not confidence percentages.
By default, search returns up to three authorized chunks. It keeps candidates
with cosine similarity at least 0.30 or a positive cross-encoder score.
The raw score boundary is provisional and model-specific. Use `--top-k` to
change the result count. An explicit `--min-similarity` sets a strict cosine
cutoff before reranking and replaces the default combined rule.

Search reranks the first 10 eligible cosine matches (or more if top K exceeds 10)
with `cross-encoder/ms-marco-MiniLM-L6-v2`, downloaded on first use. Set
`--candidate-k` to change the pool size. Each returned hit includes its original
one-based `cosine_rank` and a `rerank_score` (higher ranks first).
Use `--no-rerank` for cosine order alone with a default cutoff of 0.30.

## Preview answer context

Append `--context` to the retrieval command to print the JSON user message
without calling an LLM. It contains the question and ranked sources. Each
source has an ID, title, pages, headings and text. The Python function
`acadence_rag.context.build_context` keeps the original search hits in
`citations`, keyed by source ID. Empty sources mean no usable evidence.

`--token-budget` defaults to 2048 for the entire user message. Blank passages
and whole passages that do not fit are skipped and recorded in
`omitted_chunk_ids`. MiniLM token counts are estimates until the caller
supplies the generation model's token counter. Reserve system and answer
tokens separately.

## Generate a cited answer

Groq is the default. Create a [Groq API key](https://console.groq.com/keys)
and set `GROQ_API_KEY` in the Python project's private `.env`. Restart FastAPI after editing it.
The default model is `openai/gpt-oss-120b`. Override it with `ACADENCE_GROQ_MODEL`.
Check your [plan limits](https://console.groq.com/docs/rate-limits) before use.

To use OpenAI explicitly, set `ACADENCE_LLM_PROVIDER=openai` and `OPENAI_API_KEY`.
OpenAI uses `gpt-5.4-mini` unless overridden by `ACADENCE_OPENAI_MODEL`, with
`store=false`. There is no automatic provider fallback.

Use only materials approved for external processing. The following command
sends the question, selected source texts, titles, headings and page numbers
to the selected provider and may incur charges on paid plans.

```powershell
.venv/Scripts/python.exe -m acadence_rag.retrieval "What is proposed system flow for Acadence?" --user-id 5 --offering-id 1 --answer
```

Use `--context` instead to preview the input locally. Empty evidence skips the
API call. The backend checks citation IDs against the current search and
returns local metadata for cited passages. This check cannot establish
whether a passage supports a claim. The CLI simulates a user for development.

## Run FastAPI with Spring Boot locally

In the Python project directory run `uv sync --locked`. On a fresh checkout,
copy each project's `.env.example` to `.env` beside it. Keep existing private
files intact. Put the same random `ACADENCE_RAG_TOKEN` in both files. Use a
password manager to generate 32 random bytes encoded as hex. Only Python needs
the provider key. Both databases and storage directories must match.

Start Spring Boot from `acadence-backend` with `.\mvnw.cmd spring-boot:run`.
Spring imports its local file as Java properties. Use unquoted values and
forward slashes for paths. FastAPI and the Python CLI load the file beside
`pyproject.toml`. Process environment values take priority. Restart affected
services after edits and keep credentials out of source control.

From `acadence-rag` run

```powershell
.\.venv\Scripts\python.exe -m uvicorn acadence_rag.api:app --host 127.0.0.1 --port 8000
```

Spring uses `http://127.0.0.1:8000` by default. Keep the internal service on
loopback. Spring sends the service token and verified user ID to
`POST /internal/answer`. The first valid request initializes the local models.
Use the normal Spring login flow to obtain a JWT for a course member.
From another PowerShell terminal with that JWT in `ACADENCE_JWT`, test offering 1.

```powershell
Invoke-RestMethod -Method Post -Uri 'http://localhost:8080/api/v1/offerings/1/rag/answer' `
  -Headers @{Authorization = "Bearer $env:ACADENCE_JWT"} -ContentType 'application/json' `
  -Body '{"question":"What is the proposed system flow for Acadence?"}' |
  ConvertTo-Json -Depth 10
```

Expect an answer and citations, or an insufficient-evidence message with empty
citations. Check that a nonmember receives HTTP 403. The client only supplies
the question and offering path. Spring resolves user identity from the JWT.

## Upload a course PDF and control access

Run Spring Boot and FastAPI against the same PostgreSQL database with migrations
through V8. Both services must have access to the same private directory.
The default is `.acadence/resources` under the service user's home. If they
run under different accounts, set `ACADENCE_RESOURCE_DIR` to the same absolute
directory or mounted volume for both processes. Restrict filesystem access
to service accounts. Never serve that directory as static content.

Spring Boot accepts multipart requests at `POST /api/v1/offerings/{id}/resources`.
Use a professor or TA login. The example below uses PowerShell 7 and assumes
the two JWTs are already in the process environment. Replace the example IDs
and PDF path with a real offering, enrolled student and approved document.

```powershell
$api = 'http://localhost:8080/api/v1'
$offering = 1
$studentId = 5
$staff = @{ Authorization = "Bearer $env:STAFF_JWT" }
$student = @{ Authorization = "Bearer $env:STUDENT_JWT" }
$form = @{ file = Get-Item '.\notes.pdf'; title = 'Week 1'; visibility = 'RESTRICTED' }
$upload = Invoke-RestMethod -Method Post -Uri "$api/offerings/$offering/resources" -Headers $staff -Form $form
$resource = "$api/resources/$($upload.resourceId)"
Invoke-RestMethod -Uri $resource -Headers $staff
```

New uploads return HTTP 202. Identical bytes from the same uploader and offering
return HTTP 200 with the existing ID. Title and visibility stay unchanged on
duplicates. Check the resource's `processingStatus` until it reaches `READY`
or `FAILED`. Only ready resources with embedded passages participate in answers.

```powershell
Invoke-RestMethod -Method Post -Uri "$resource/access" -Headers $staff -ContentType application/json -Body (@{ userId = $studentId } | ConvertTo-Json)
Invoke-RestMethod -Uri "$resource/access" -Headers $staff
Invoke-RestMethod -Uri "$api/offerings/$offering/resources" -Headers $student
Invoke-RestMethod -Method Post -Uri "$api/offerings/$offering/rag/answer" -Headers $student -ContentType application/json -Body '{"question":"What does the lecture say about BFS?"}' | ConvertTo-Json -Depth 10
Invoke-RestMethod -Method Delete -Uri "$resource/access/$studentId" -Headers $staff
```

Only the restricted resource's uploader can list grants, grant access to active
offering members, or revoke another member's grant. `RESTRICTED` is the default.
`COURSE` allows all active members and `STAFF_ONLY` allows professors and TAs.
An answer may draw from any authorized resource in that offering.

FastAPI runs the database-backed ingestion worker by default. No separate
ingestion command is needed. Run one worker on a low-memory host. Set
`ACADENCE_WORKER=0` only on extra API instances. Pending uploads survive restarts.
An interrupted processing lease is recoverable after one hour. After resolving
a processing error, the uploader can send `POST /api/v1/resources/{id}/retry`.
PDFs are limited to 20 MiB and 200 pages. Invalid, incomplete or unsearchable
documents fail processing. The original is retained for retries. Changed bytes
require a fresh upload. Ensure selected documents may be sent to the configured
LLM. Run PDF processing under a low-privilege account with resource limits.

## Next milestones

1. Evaluate live answers, citation accuracy and access restrictions.
2. Verify the live authenticated Spring Boot to FastAPI flow with a course member and a nonmember.

See [deferred improvements](docs/retrieval-backlog.md) after
the baseline pipeline works end to end.

## Notes

- The first Docling run may download PDF-processing models.
- `data/processed/` and PDFs are ignored by git to avoid accidentally committing course documents or private information.
- Chunk IDs remain stable within the resource. The resource ingestion version fences stale writes.
