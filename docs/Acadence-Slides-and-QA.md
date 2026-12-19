# Acadence | GPT presentation and Q&A kit

Upload **Acadence-Technical-Report.md** or its PDF to GPT. Choose a prompt below. For a presentation, include the slide plan and diagram descriptions from this file. The report is the factual source. The prompts describe how to present it.

## Prompt 1 — Produce a slide deck

> Build an editable 12-slide presentation for a 10-minute graduate computer science project defense. Use the attached Acadence report as your source. Explain the engineering problem, design choices, internals, evidence and limitations. Open with two students asking the same question about a restricted PDF. Revisit that scenario after explaining the architecture. Use the slide plan below. Write a takeaway headline for each slide, include one meaningful visual, and limit displayed prose to about 35 words per slide. Provide 60–95 words of speaker notes per slide, with report section numbers and a transition. Use editable diagrams and a consistent dark green, ivory and amber palette. If file creation is available, deliver a .pptx. Otherwise return a complete slide-by-slide script and diagram instructions.
>
> Keep measured results, simulated results and proposed work separate. Never invent names, latency, accuracy, savings, adoption or user counts. The local snapshot contains 202 stored chunks, 189 vectors and 13 pictures pending description. No metric of generation accuracy has been established. The integrated grant/revoke test simulated the final LLM text. Mark all example scores as hypothetical. Do not imply Canvas synchronization, hybrid retrieval, highlighted PDFs or persistent chat are implemented. Include no credentials, personal identifiers or private file paths.

## Slide plan

| # | Takeaway headline | Visual and speaker cue | Report |
|---|---|---|---|
| 1 | One question can have two legitimate answers | Two students, one restricted PDF, one grant. Ask what happens when the grant is revoked. | 01–02 |
| 2 | A course offering determines the workspace | Show a single catalog course branching into two term sections. Explain membership and role. | 02, 04 |
| 3 | Upload and question answering follow different paths | Draw the system diagram below. Trace upload in amber and questioning in green. | 03 |
| 4 | The database links every passage to an offering | Show the eight entities, then highlight the two composite foreign keys on access grants. | 04–05 |
| 5 | A PDF becomes searchable after an atomic commit | Show pending, processing, ready, failed and retry. Explain SHA-256, the lease and the version check. | 06 |
| 6 | Chunking preserves context within 256 tokens | Show a heading, paragraph and table row becoming labeled chunks. Show how pictures are handled. | 07 |
| 7 | Local embeddings narrow the search | Show a question and passage becoming 384-dimensional vectors. Explain cosine distance and the 0.30 cutoff. | 08 |
| 8 | Reranking chooses the evidence for the prompt | Draw up to 10 candidates → up to 3 ranked passages → 2,048 estimated input tokens. Explain a cutoff miss. | 09 |
| 9 | The model writes the answer and the backend resolves citations | Show a sentence with [S1] and [S2] mapped to two passages in one PDF. Explain the validation limit. | 10–11 |
| 10 | Revoking a grant changes the next answer | Show before grant, after grant and after revoke. Identify the real services and simulated generation in the test. | 05, 13 |
| 11 | 189 of 202 stored records have embeddings | Stacked bar with 147 text, 42 table and 13 pending picture records. Explain the difference between coverage and accuracy. | 01, 13 |
| 12 | The next milestone is measurable answer quality | Show recall, supported citations, correct abstention, access leaks and latency. Close with the opening question. | 15–16 |

For a shorter talk, merge slides 2 and 4, 5 and 6, 7 and 8, and 10 and 11. For a database course, expand the schema, transaction and lease slides. For an AI course, expand the candidate-ranking example and evaluation protocol.

## Architecture diagram for GPT to redraw

```mermaid
flowchart LR
  U[Browser] -->|User JWT| S[Spring Boot]
  S -->|Registration and membership checks| DB[(PostgreSQL + pgvector)]
  S -->|Original PDF| F[Private storage]
  DB -->|Pending resource and lease| W[FastAPI ingestion worker]
  F -->|Verified PDF copy| W
  W -->|Docling and MiniLM embeddings| DB
  S -->|Question and service token| Q[FastAPI question handler]
  Q <-->|Authorized search and rechecks| DB
  Q -->|Ranked and budgeted evidence| G[Hosted Groq model]
  G -->|Generated answer| Q
  Q -->|Validated citation IDs and metadata| S
  S -->|Answer and sources| U
```

The worker and question handler are parts of one running FastAPI application. The database arrow to the worker represents polling. The browser communicates with Spring Boot. Never draw a direct browser-to-database or browser-to-Groq connection.

## Prompt 2 — Ask questions grounded in the implementation

> Act as a project tutor. Use the uploaded report as the source of truth about Acadence. Answer my question first in plain English, then trace the actual code path or database operation. Include a short example and cite relevant report section numbers. Mark design inferences and proposed improvements explicitly. If a detail is absent, say what implementation evidence would settle it. Treat illustrative rows and example scores as examples. My question is [insert question].

## Prompt 3 — Practice an oral defense

> Act as a demanding graduate project examiner. Ask one question at a time and wait for my reply. Begin with user access, then cover schema constraints, document processing, vector math, cross-encoder ranking, citation validation, failure handling and evaluation. After each answer, give a score out of 5, correct one misconception, cite a report section and ask one follow-up. After ten questions, summarize the three areas I need to revise. Reward honest limitations and penalize invented performance claims.

## Oral defense question bank

| Question | What a strong answer should mention |
|---|---|
| Why can two students see different answers? | Offering membership, READ grants, SQL filtering and permission rechecks. |
| What prevents access across semesters? | Offering IDs on memberships, resources, grants and chunk associations. |
| Why keep the original PDF and a vector? | Reprocessing and source verification versus fast relevance scoring. |
| What if two workers claim the same file? | Conditional claim, version, lease and transactional replacement. |
| What if the uploader submits the same file under a new name? | Digest scoped to uploader and offering, existing ID and unchanged policy. |
| What happens when a heading is too long? | Count the full embedding input. Preserve unsafe-to-split content for review. |
| Why can the reranker miss a perfect passage? | The initial cutoff or candidate limit may already have removed it. |
| Why can an answer with valid citations still be wrong? | Source existence is checked separately from semantic entailment. |
| Does the model learn from uploads? | Retrieval changes at runtime. Model weights are unchanged. |
| How would you test for leaks? | Synthetic exclusive fact, two users, grant/revoke, inspect candidates, prompt and answer. |
| Why might a query be slow on first use? | Cold imports, model loading, local CPU work, database query and hosted generation. |
| What can you actually claim from the tests? | Scoped functional correctness, separate live observations and unmeasured quality or scale. |

## Prompt 4 — Review a draft deck

> Audit every slide against the report. Make a table of slide number, claim, supporting report section, confidence and a corrected sentence if needed. Flag unsupported claims about security, accuracy, performance, costs or scale. Verify that the slide deck distinguishes SQL visibility from UI controls, exact retrieval from approximate indexing, source labels from permanent IDs, and automated tests from the user-reported live answer. End with five likely audience questions.
