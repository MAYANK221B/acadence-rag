# Acadence | Technical project report

**A course-aware academic assistant with retrieval-augmented generation**

Implementation snapshot · 16 December 2026 · Technical reference for presentations, design reviews and Q&A

## 01. Executive summary

Acadence lets a student select a course offering, ask a question in ordinary language and see an answer with document titles and page references. Professors and teaching assistants upload PDFs and decide who may read them. An answer depends on both the question and the student's current access.

The core design decision is to apply the course's access rules **inside the database query that selects evidence**. Consider two students in the same section. If only one can read a restricted report, the report can contribute to that student's answer. The other student may get an answer from different permitted sources or an insufficient-evidence message. Searching first and hiding citations afterward would risk disclosing the restricted material in the answer itself.

### What has been built

- A responsive browser application for registration, sign-in, profile details, offering selection, course questions, citations, PDF uploads, status updates and failed-upload retry.
- A Spring Boot backend for identity, courses, enrollment, resource administration, access grants and authenticated question routing.
- A Python FastAPI service with a background ingestion worker, local embedding and reranking models, PostgreSQL vector retrieval and hosted language model generation.
- A shared PostgreSQL schema with Flyway migrations, pgvector embeddings, document provenance, processing leases and explicit read permissions.

### Measured local inventory

| Record type | Stored | With vectors | Interpretation |
|---|---:|---:|---|
| Text | 147 | 147 | Searchable when authorized |
| Table | 42 | 42 | Searchable as labeled text |
| Picture | 13 | 0 | Waiting for visual descriptions |
| **Total** | **202** | **189** | **93.6% of records have vectors** |

A read-only check found two resources, both restricted and ready. These are development data counts. The percentage describes indexing coverage by record count. It says nothing about answer accuracy, user access to those rows or the percentage of a PDF understood by the model.

**Evidence boundary.** This report draws on the local source trees, SQL migrations, aggregate database queries, development tests and a user-reported live answer. The system is a functioning local prototype. Production capacity, formal security assurance and statistically measured answer quality remain open.

---

## 02. Problem, scope and user journeys

### The problem

Course content is distributed across lecture files, reports and tables. The same course can run several times, with different students, staff and documents. A student asking “What is the proposed system flow?” needs the answer for the selected section, supported by material they can inspect. A general-purpose language model cannot infer those local permissions or the current contents of a professor's PDF.

### What retrieval-augmented generation means here

Retrieval-augmented generation (RAG) selects relevant evidence at question time and supplies it to a language model. Uploading a document changes the evidence available to future requests. The model's learned parameters stay unchanged. This makes routine updates and access revocation possible without retraining a language model.

### Who does what

| Actor | Main journey |
|---|---|
| New user | Register with name, email and password. Sign in automatically, inspect profile and wait for enrollment. |
| Platform administrator | Create a course and term-specific offering, assign a professor and manage authorized enrollment. |
| Professor | Add TAs or students, upload material and manage grants for restricted resources they own. |
| Teaching assistant | Add students, upload material and manage their own restricted resources. |
| Student | Select an enrolled offering, inspect visible materials, ask a question and follow the citations. |

A course role belongs to a membership. Someone can be a TA in one offering and a student in another. Registering creates an account. It does not enroll the user in a course or confer a platform role.

### What the browser currently supports

HTML, CSS and JavaScript are served by Spring Boot from its static resource directory. The dashboard retrieves the current profile and enrolled offerings, displays the current role and lists accessible resources. The interface hides uploads for students and archived offerings. Spring independently enforces upload policy.

The interface polls processing status about every four seconds while a resource is pending or processing. It clears earlier answers when the course changes and ignores stale responses. It renders generated text as text rather than injecting model-generated HTML. The bearer token is held in JavaScript memory, so refreshing the page can require another sign-in.

**Scope limit.** Course creation, staff assignment, enrollment and restricted grant management are available through backend APIs. A complete graphical administration console, persistent conversations, source highlighting and Canvas synchronization remain future work. Each question is an independent request.

---

## 03. Architecture and component boundaries

### Two paths share the same data

```text
Browser  [HTML / CSS / JavaScript]
   |  JSON or multipart PDF + user JWT
   v
Spring Boot :8080  [identity, course policy, resource registration]
   |                              |
   |  POST /internal/answer       |  write original file + commit metadata
   |  service bearer token        v
   |                         Private PDF directory
   v                              |  read by generated storage key
FastAPI :8000                     v
   |-- question handler       Background ingestion worker
   |   local MiniLM           Docling -> chunks -> local MiniLM
   |   cross-encoder              |
   |         |                    |
   |         v                    v
   |    PostgreSQL :5432 + pgvector  <--- Spring Boot also reads/writes
   |    memberships, grants, resource states, chunks, vectors
   |
   +--> Groq Responses API  [question + selected evidence]
   <--- generated text
   |
   +--> verify citations and access -> Spring Boot -> browser
```

The upload path uses the shared file directory and committed PostgreSQL rows. Spring does not make a blocking PDF conversion request to FastAPI. The question path uses an authenticated HTTP call and waits for the answer.

### Why each component exists

| Component | Responsibility and trade-off |
|---|---|
| Java 21 / Spring Boot 4.1.1 | Owns public HTTP routing, JWT validation and business operations. Separating Python introduces a network boundary that must be authenticated. |
| Python / FastAPI / Uvicorn | Hosts model inference and ingestion in one local process. Shared model instances reduce reloads. Heavy parsing can still contend with interactive requests. |
| PostgreSQL 18 / pgvector | Keeps permissions, joins and vector scoring in one query. Search cost grows with the eligible corpus. |
| Private filesystem | Holds original PDFs outside the web root. Both processes need consistent file paths and permissions. |
| Hosted generation | Avoids running a large generative model on the local workstation. Adds provider availability, privacy and quota considerations. |

**Deployment assumption.** Services currently run on the same machine. Filesystem writes and database commits do not share a transaction. Cleanup handles ordinary failures, but an abrupt process exit can leave an orphan file. A multi-host deployment needs coordinated private storage, protected transport and operational monitoring.

---

## 04. Relational design and integrity

### Logical entity map

```text
users 1 ---- * user_platform_roles
users 1 ---- * course_memberships * ---- 1 course_offerings * ---- 1 courses
                                                |
                                                1
                                                |
                                                *
users (uploader) 1 ------------------------ * resources
                                                |     |
                                                |     +--- * document_chunks
                                                +--------- * resource_access
course_memberships (user_id, offering_id) 1 -------------- * resource_access
```

| Table | Purpose | Important rule |
|---|---|---|
| users | Identity, password hash, status, timestamps | Unique email. Disabled accounts are excluded from retrieval. |
| user_platform_roles | System-wide authority | Distinct from roles in an individual course. |
| courses | Catalog code, name, description | Unique code. A course can have multiple offerings. |
| course_offerings | Semester, year, section, status | Unique combination of course, semester, year and section. |
| course_memberships | User-to-offering association | One role per user and offering. Roles are professor, TA or student. |
| resources | Title, uploader, visibility, file key, hash, processing state and version | Duplicate byte content is scoped to offering and uploader. |
| resource_access | Explicit READ grants | Composite foreign keys link a resource and a member in the same offering. |
| document_chunks | Text, structure, source references, status and vector | Composite resource/offering link, unique chunk ID and unique position per resource. |

### Why course and offering are separate

The catalog entry CSCI 5511 may be taught in Fall section A and Spring section B. Reusing the catalog entry avoids duplicating descriptions. Placing enrollment and resources on the offering keeps the sections' permissions and material separate.

### Migration history

Flyway applies eight ordered migrations. V1 defines users. V2 creates courses and offerings. V3 adds memberships. V4 adds platform roles. V5 introduces resources. V6 creates document chunks and the resource/offering relationship. V7 adds registration metadata, resource grants, availability, ingestion version and lease fields. V8 finalizes the embedding state constraints.

V8 disallows the transient Python state `ready_for_embedding` in stored snapshots. A persisted row has an embedding exactly when its processing state is `embedded`. The vector column fixes dimensionality at 384. Python adds finite-value and completeness checks. These structural checks cannot establish whether the content was correctly extracted.

---

## 05. Identity, permissions and trust

### Three independent credentials

| Credential | Route | What it establishes |
|---|---|---|
| User access JWT | Browser → Spring | Identity of the signed-in account. Spring derives the actor ID from the validated subject. |
| Shared service token | Spring → FastAPI | The caller possesses the internal service secret. FastAPI trusts the actor ID supplied by that caller. |
| Provider API key | Python → Groq or OpenAI | Permission to call the configured model service. |

Passwords are hashed with BCrypt. Spring signs access tokens using RS256. Its decoder checks the signature, issuer, audience and time claims. The configured access-token lifetime is 15 minutes. A Spring endpoint receiving a question resolves the user from the token, takes the offering from the route and checks membership before calling Python.

FastAPI compares the bearer credential using a constant-time comparison. The internal question model requires positive IDs and a trimmed, nonempty question up to 2,000 characters. It rejects unexpected fields. The shared secret is powerful because possession allows supplying a user ID. Keep the service private and rotate both copies together.

### Resource visibility matrix

Every read below assumes an active user with membership in the selected offering.

| Policy | Student | TA | Professor |
|---|---|---|---|
| COURSE | Yes | Yes | Yes |
| STAFF_ONLY | No | Yes | Yes |
| RESTRICTED | READ grant | READ grant | READ grant |

The uploader automatically gets a READ grant for a new restricted resource. Even teaching staff need a grant to read a different owner's restricted resource. A platform administration role alone does not grant access through the question endpoint. Only the eligible owner can manage restricted grants, and the owner cannot revoke their own grant using the API.

### When authorization runs

1. Spring authenticates the user and checks offering membership.
2. The SQL retrieval query checks active account, offering, membership, visibility, grants and resource readiness before ranking.
3. Python checks all passages included in the context immediately before generation and again before returning the result. It compares IDs, text, titles, pages, references and headings against current readable rows.

Revocation during generation can suppress the returned answer. It cannot recall evidence already sent to the provider. The checks also cannot erase previously displayed text. Current upload checks require an active offering. The retrieval SQL does not separately filter archived offerings, so archive-read policy should be confirmed before deployment.

---

## 06. Upload, storage and automatic ingestion

### From multipart request to searchable material

1. A professor or TA submits a title, PDF and visibility. The default is `RESTRICTED`. Spring checks membership, staff role and metadata. Registration also checks active account and offering.
2. The upload controller checks the filename, PDF extension, nonempty content, signature and 20 MiB file limit. The multipart request limit is 21 MB. It writes a generated UUID-based filename into private storage.
3. The service hashes the stored bytes using SHA-256. A unique key across offering, uploader and digest prevents duplicate registrations in that scope, including concurrent attempts.
4. Spring returns HTTP 202 for a new pending resource or 200 for an existing readable duplicate. The duplicate keeps its original title and visibility. A changed file with the same name may produce a filename warning. Staged duplicate files are removed.
5. A worker started by FastAPI looks for committed API uploads. It waits about three seconds between idle polls. It can claim a pending row or recover a processing row whose one-hour lease expired.
6. The worker validates the generated key and file location, checks size and header, verifies the digest and processes a temporary copy. It asks Docling to accept documents of at most 200 pages and rejects incomplete conversion.
7. The worker builds records and embeddings. It requires at least one embedded record. A successful transaction publishes a complete snapshot. Failed processing leaves the item unavailable for retrieval.

### Resource state transitions

```text
PENDING -- claim and increment version --> PROCESSING -- commit --> READY
   ^                                           |
   |                                           | error
   +------------- owner requests retry ------ FAILED
PROCESSING -- lease expires --> eligible for a fresh claim
```

**Reading the states:** successful processing produces `READY`. Errors produce `FAILED`. An expired lease allows a new worker to claim the job. A retry returns a failed API resource to `PENDING`.

### Preventing stale writes

A claim carries the resource ID, offering ID, ingestion version and digest. The commit checks the same values, processing state and lease validity. It changes status and replaces all chunk rows in one transaction. A stale worker cannot overwrite a newer snapshot. If insertion fails, PostgreSQL rolls back the replacement. A failed or processing resource is excluded from retrieval even if earlier rows still exist.

A one-hour lease is a recovery mechanism. Long jobs can outlive it. Large deployments should consider lease renewal, explicit backpressure and isolated worker processes.

---

## 07. Document understanding and chunking strategy

### Structure first, token limits second

The exploratory notebooks cover PDF text extraction, Docling conversion and chunking. The working service uses Docling to reconstruct a structured document. Its hierarchical chunker groups content using document structure and attaches headings and source items. The remaining Python logic adapts those structural groups to the embedding model's input budget.

The maximum input for a passage is **256 MiniLM tokens**, including its headings, separators and special tokens. The tokenizer measures the complete embedding string with truncation disabled. A heading makes a short passage more informative, but leaves less space for the body.

| Material | Processing strategy | Failure handling |
|---|---|---|
| Prose | Keep a structural group intact when it fits. Otherwise group paragraphs, then sentences. Use tokenizer offsets to split an oversized sentence. | Preserve unsplittable material for review. |
| Simple tables | Extract rows and headers. Include captions when supported. Serialize values with row and column labels. Pack rows within the token budget. | Split oversized values with the row and column prefix repeated. |
| Complex tables | Check source layout, headers and attached content. | Flag unsupported or ambiguous structures for review. |
| Figures | Preserve references and page information, including pictures omitted by the structural chunker. | Mark as needing visual description. No picture vector is created. |

### Example of a searchable table fragment

```text
Heading: Development plan
Row 2
Milestone: Membership and integrity
Deliverable: Validate student and TA enrollment
```

This illustrative fragment keeps the meaning of each value when the rest of the table is absent. Column labels cost tokens, but make an isolated row easier to interpret.

### How a chunk stays traceable

Each record stores a resource and offering ID, position, content type, headings, text, page numbers, Docling references, parent structural ID, subchunk index and processing state. An ID such as `53:00004` identifies position four in resource 53. It can recur after reprocessing. It is not a permanent proof of identical text across document versions.

The parent and subchunk fields let the team trace a split back to the original structural group. The current retriever does not automatically include neighboring or parent chunks. Page numbers are inherited from source items and can cover several pages. A citation therefore locates a passage but does not identify an exact highlighted sentence.

---

## 08. Embeddings, vector storage and search

### The first model represents meaning

The local bi-encoder is `sentence-transformers/all-MiniLM-L6-v2`. A bi-encoder independently maps the question and each passage to vectors in a shared space. Passage vectors are calculated when a resource is ingested. Each question needs one new query embedding.

| Parameter | Current implementation |
|---|---|
| Embedding input | Headings joined with the body using line breaks |
| Output | Normalized 384-dimensional NumPy vector |
| Batch size | 32 for the encoder |
| Stored type | PostgreSQL pgvector `vector(384)` |
| Query cutoff | Cosine similarity at least 0.30 |
| Candidate pool | Up to 10 by default |
| Final ranked passages | Up to 3 before context budgeting |

Each eligible record must have exactly one embedding. Python validates the association between the record and vector, checks the dimensions and rejects nonfinite values. The retrieval query also excludes null and zero-norm vectors.

### How scoring works

For question vector **q** and document vector **d**, cosine similarity is the dot product divided by the product of their lengths. For unit vectors, this equals the dot product. pgvector's `<=>` operator returns cosine distance, so the application computes the following expression.

```sql
1 - (d.embedding <=> query_vector) AS similarity
```

A distance of 0.18 gives similarity 0.82. A distance of 0.73 gives 0.27, which falls below the current threshold. These are illustrative numbers. Similarity is a ranking signal, not a probability that the answer is correct.

### What PostgreSQL actually ranks

The query joins chunks, resources, course memberships and users. It checks the requested offering, active user, membership and resource visibility, including an explicit grant when required. Only READY resources and embedded chunks qualify. It sorts by decreasing similarity, then resource ID and chunk position for deterministic ties.

A read-only inspection found no HNSW or IVFFlat index on the local chunk table. The baseline uses exact distance ordering over qualifying rows. This is straightforward at the observed scale. Before adding an approximate index, measure filtered recall and latency across courses with very different sizes and access patterns.

**Known trade-off.** A high cutoff may reduce irrelevant results, but it can discard useful passages before the second model sees them. The project's retrieval backlog records examples of this failure.

---

## 09. Reranking and context construction

### Why two retrieval models?

The first stage can reuse stored passage vectors. The second model reads a question and passage together, which allows a more detailed relevance judgment at a higher cost per pair. Acadence pays that cost only for the small candidate set.

The cross-encoder is `cross-encoder/ms-marco-MiniLM-L6-v2`. It scores a pair consisting of the question and heading-enriched passage. The service sorts candidates by descending reranker score. Equal scores retain the earlier cosine order. It records original rank and reranker score internally. The current defaults do not impose a separate reranker confidence threshold.

### Worked example with hypothetical scores

Question: **Why does Acadence use PostgreSQL?**

| Candidate | Similarity | Initial position | Reranker score | Outcome |
|---|---:|---:|---:|---|
| Database workflow | 0.76 | 1 | 5.8 | Second |
| Relational integrity and Flyway | 0.72 | 2 | 8.1 | First |
| Canvas resource metadata | 0.58 | 3 | 3.4 | Third |
| Project timeline | 0.38 | 4 | −1.5 | Outside top three |
| Relevant but weak paraphrase | 0.27 | — | — | Cut off before reranking |

The example illustrates how a passage initially ranked second can become the first source. The scores are invented for teaching. They were not captured from a live answer.

### Building the model input

1. Create a JSON object containing the question and an empty list of sources.
2. Count the whole serialized message with the MiniLM tokenizer. The default budget is 2,048 estimated tokens. Reject a question that already exceeds it.
3. Consider ranked passages in order. Skip blank text. Add the proposed source's ID, title, pages, headings and body.
4. Recount the message, including the JSON overhead. If it no longer fits, remove that source and try later passages.
5. Retain a local mapping from each included source label to its retrieval record. Keep omitted chunk IDs for diagnostics.

The budget estimates input size with a different tokenizer from the hosted model. It excludes separate system instructions and generated output. The 256-token passage limit, 2,048-token context estimate and 1,500-token output cap govern different parts of the system.

---

## 10. Generation, citations and abstention

### What the hosted model receives

The default provider is Groq using `openai/gpt-oss-120b` through its Responses API. The optional OpenAI configuration selects `gpt-5.4-mini` by default. Provider and model are configurable. There is no automatic switch to a second provider on failure.

The request includes instructions and a JSON message like the following simplified example.

```json
{
  "question": "Why does Acadence use PostgreSQL?",
  "sources": [
    {"id":"S1","title":"Project report","pages":[1],
     "headings":["Database design"],"text":"SQL constraints enforce integrity."},
    {"id":"S2","title":"Project report","pages":[3],
     "headings":["Progress"],"text":"The schema supports course creation."}
  ]
}
```

The application sends selected text and metadata. Its question handler does not upload the entire PDF, vector arrays, student credentials or the local citation lookup. Source text itself may contain personal or confidential information, so external processing approval still matters.

### What S1, S2 and S3 mean

An answer could say “PostgreSQL enforces integrity constraints [S1] and supports course creation [S2].” The model synthesized a sentence from two passages. Both sources can come from one file. Labels restart with each question and refer to the evidence included in that particular request.

The backend looks up cited labels locally. For each, it returns the chunk ID, resource ID, title, pages and source references. The browser shows the answer and source titles with page numbers. A label such as S1 is neither a database primary key nor a page number.

### Safeguards and failure behavior

- Instructions require evidence-only answers, treat source content as untrusted and tell the model to ignore instructions in documents. These precautions reduce prompt-injection risk but cannot eliminate it.
- An empty source set skips the provider call. If the model returns exactly `INSUFFICIENT`, the application also returns an empty citation map and the standard insufficient-evidence message.
- Other output must have meaningful text and at least one valid source label. Unknown source IDs, malformed brackets and citation-only output fail validation. An invalid answer is rejected.
- The provider request sets a 1,500-token output cap and a 60-second HTTP timeout. Provider and validation failures can yield HTTP 502.

**Critical limitation.** The validator checks the citation references. It does not prove that every statement is supported, that all claims are cited or that the cited evidence is complete. Those require claim-level evaluation.

---

## 11. One question from browser to answer

### Request sequence

```text
Student       Spring Boot          FastAPI          PostgreSQL          Groq
   | question + JWT |                 |                  |              |
   |--------------->| verify identity |                  |              |
   |                | check membership ----------------->|              |
   |                | question, actor, offering          |              |
   |                |---------------->| validate service |              |
   |                |                 | encode question  |              |
   |                |                 |-- filtered query>|              |
   |                |                 |<---- candidates -|              |
   |                |                 | rerank, budget   |              |
   |                |                 |-- recheck ------>|              |
   |                |                 |------ selected evidence ------->|
   |                |                 |<----- generated text -----------|
   |                |                 | validate labels  |              |
   |                |                 |-- recheck ------>|              |
   |                |<-- answer + refs|                  |              |
   |<---------------|                 |                  |              |
```

### Example API exchange

The JWT travels in the Authorization header. The selected offering is part of the URL. The public question body contains only the question.

```http
POST /api/v1/offerings/1/rag/answer
Content-Type: application/json

{"question":"What is the proposed system flow for Acadence?"}
```

Illustrative response, shortened for presentation.

```json
{
  "answer": "Course materials are stored, retrieved and used to answer questions [S1].",
  "citations": {
    "S1": {"chunk_id":"53:00004","resource_id":53,"title":"Project report",
           "pages":[1],"source_refs":["#/texts/9"]}
  }
}
```

### How the same question can yield different results

- **Authorized member:** permitted material may support an answer with citations.
- **Member without a grant:** the restricted resource contributes no passages. Other permitted material remains eligible.
- **Nonmember:** Spring rejects the request before Python retrieval.
- **Access changes during generation:** a failed second readability check prevents delivery.

A user-reported live answer about PostgreSQL combined evidence on constraints, migrations, course workflows and metadata. Its references illustrate synthesis. The project report described Canvas as planned work, so citing it does not establish that Canvas synchronization is deployed.

---

## 12. API inventory and application contracts

All paths in the table are relative to `/api/v1`, except the health route shown below. The code uses different variable names for different IDs. In each row, the path identifies whether an ID is a course, offering or resource.

| Method | Path | Purpose or policy |
|---|---|---|
| POST | /users/register | Create student account |
| POST | /auth/login | Authenticate and issue access token |
| GET | /users/me | Signed-in user's profile |
| GET | /users/me/offerings | Active user's memberships with role and offering status |
| POST | /courses | Administrator creates catalog entry |
| GET | /courses | Authenticated catalog listing |
| GET | /courses/{id} | Read catalog entry |
| POST | /courses/{id}/offerings | Administrator creates offering |
| GET | /courses/{id}/offerings | List offerings for course |
| GET | /offerings/{id} | Read offering details |
| POST | /admin/offerings/{id}/professors | Administrator assigns professor |
| POST | /offerings/{id}/members | Add TA or student under role policy |
| POST | /offerings/{id}/resources | Staff upload PDF as multipart form data |
| GET | /offerings/{id}/resources | List readable resources |
| GET | /resources/{id} | Inspect readable metadata and status |
| POST | /resources/{id}/access | Owner grants READ to an eligible user |
| GET | /resources/{id}/access | Owner lists grant recipient IDs |
| DELETE | /resources/{id}/access/{userId} | Owner revokes another user's grant |
| POST | /resources/{id}/retry | Owner requeues failed API upload |
| POST | /offerings/{id}/rag/answer | Ask within an offering |

**Additional routes.** Spring exposes `GET /api/health`. Python exposes `POST /internal/answer` for the authenticated service. That gives 21 Spring API method/path combinations and one internal Python endpoint, excluding static assets.

**Upload contract.** Send multipart fields `file`, `title` and optionally `visibility`. The registration response contains `resourceId`, `created` and `filenameConflict`. Poll the resource details using the returned ID. Send a grant body such as `{"userId":42}` only for an eligible member of the same offering.

**Error interpretation.** HTTP 401 means authentication failed. HTTP 403 usually indicates denied access. HTTP 409 can indicate an invalid retry. HTTP 413 and 415 concern file size and media checks. An empty evidence set is a normal answer outcome. An unavailable provider or invalid model response is an operational failure.

---

## 13. Verification and evidence

### What was exercised during development

| Evidence | Observed result | What remains unproven |
|---|---|---|
| Python suite with local PostgreSQL and model fixtures | 50 tests passed in a recorded run | Accuracy across unseen academic material |
| Focused Spring resource and RAG tests | 7 tests passed in a recorded run | Multi-host deployment and heavy load |
| Frontend-related Spring tests | 26 passed, including account creation, login and profile retrieval | Every UI and browser combination |
| Headless Chrome checks | Desktop and mobile flows passed with simulated API responses | Full live browser regression coverage |
| Signed JWT and real HTTP integration | Upload, ingestion, 384-dimensional vector, grant, cited result and revoke succeeded with simulated final LLM text | Provider behavior under variable prompts and load |
| Local configuration check | Authenticated Spring request to running FastAPI returned insufficient evidence for an empty offering | Quality of any generated claim |
| Live use | A user supplied a generated answer with three citations after configuring Groq | Independent verification of each claim against its sources |

The suites overlap and were run at different milestones. Do not add their counts to claim a single total of distinct tests on the final revision. This report did not rerun all suites. Its corpus statistics were checked separately.

### Reproducible demonstration

1. Use a test offering with a professor and one enrolled student. Use a synthetic PDF containing a unique fact, such as “The lab meets in Pine Hall 214.” Keep other evidence for the question absent.
2. Try uploading as the student. Expect denial. Upload as the professor using restricted visibility. Record the resource ID.
3. Watch the status advance from pending to processing to ready. A short job can finish between polls. Verify that the student cannot see the resource.
4. Ask “Where does the lab meet?” as the student. Expect no answer from the restricted file.
5. Grant READ through the access API, refresh and repeat. Check that the answer includes the room, source title and correct page. Inspect the original text.
6. Revoke the student's grant and ask again. Expect the resource to disappear from retrieval. Demonstrate a nonmember receiving HTTP 403 separately.

### Development finding worth presenting

A five-page ingestion fixture produced 29 records, 28 real MiniLM vectors and one pending picture. That fixture is a separate observation from the 202-row local inventory. Both illustrate the distinction between preserving a source record and making it searchable.

---

## 14. Operations, configuration and troubleshooting

### Two private configuration files

| Python project root | Spring Boot project root |
|---|---|
| `.env` beside pyproject.toml | `.env` beside pom.xml |
| Database DSN and provider configuration | JDBC URL, database credentials and JWT key paths |
| Provider API key and model selection | Internal RAG service URL |
| Shared service token and resource directory | Same service token and resource directory |
| Worker, offline model and CPU thread settings | Server address and port |

The current local setup reads separate files and has removed the former persistent Windows token. Spring imports its file as Java properties. The Python API and CLI load the source project's file with python-dotenv. Process variables can override file settings. Restart the affected process after edits. Keep private files, credentials, private keys, user data and actual course PDFs out of presentations, GPT uploads and version control.

### Running the local system

- Start PostgreSQL with the correct database and pgvector extension. Spring manages the schema with Flyway. Apply the expected migrations before processing uploads.
- Start Spring Boot from the backend project root using the Maven wrapper or the IDE configuration. Open the browser at `http://localhost:8080/`.
- Start the Python service from its project root using the project environment and Uvicorn on loopback port 8000. Both services need the same database and shared directory. The local worker defaults to enabled.
- Keep model downloads enabled until the required models are cached. Offline mode can reduce network checks for local models. Hosted generation still requires network access.

### Failure guide

| Symptom | First diagnostic step |
|---|---|
| User sees no offering | Check enrollment and account status. Registration alone does not enroll anyone. |
| No upload button | Check the selected role and offering status. |
| PENDING persists | Check FastAPI is running with its worker enabled against the same database. |
| FAILED | Check file readability, digest, PDF limits, Docling conversion, model cache and presence of embeddable content. |
| No evidence | Inspect grants, offering, ready states, cosine cutoff and context omissions. |
| HTTP 502 | Check provider key availability, quota, network, timeout, model completion and citation validation. |
| First question is slow | Separate import and model startup time from database, reranking and provider latency. |

The Spring client sets a three-second connect timeout and a 180-second read timeout. FastAPI serializes local model operations with a process-local lock. The provider call happens outside that lock. Multiple server processes can each consume model memory and start workers.

---

## 15. Evaluation plan and engineering priorities

### Known limitation and experiment

Project notes record a broad question, “What is Acadence about?”, and a misspelled version that returned no results at the 0.30 cutoff. Removing the cutoff allowed the reranker to put the project goal first. If the best passage never reaches the reranker, a stronger generation model cannot recover it from the prompt.

Use a labeled query set with authorized resource IDs, relevant chunk or passage IDs, expected answer facts and expected abstentions. Include paraphrases, typos, table lookups, multi-part questions, exact course codes, contradictory documents, inaccessible facts and malicious instructions inside synthetic source text. Keep development queries separate from final evaluation.

| Metric | How to measure it |
|---|---|
| Candidate recall@10 | Relevant permitted passages in the first ten divided by all relevant permitted passages. Report separately for answerable queries. |
| Final ranking | Record the rank of the first relevant result and average its reciprocal across questions. Count a miss as zero. |
| Context coverage | Fraction of required answer facts supported by the included prompt sources. |
| Citation precision | Supported claim–citation pairs divided by the pairs reviewed against the original pages. |
| Citation completeness | Verifiable factual claims with a supporting citation divided by all verifiable claims. |
| Correct abstention | Fraction of unanswerable questions that return insufficient evidence. Also measure false refusals on answerable questions. |
| Access failures | Count forbidden source IDs or forbidden facts reaching candidates, model input or responses. Target zero. |
| Performance and cost | Measure cold and warm p50/p95 latency by stage, queue delays, throughput, memory and provider token usage. |

### Prioritized next steps

1. **Measure the baseline.** Add request IDs, stage timings and sanitized failure categories. Keep prompts and secrets out of ordinary logs. Establish repeatable access regression tests.
2. **Tune retrieval.** Compare cutoff changes, larger candidate sets and a calibrated reranker threshold. Evaluate BM25 plus vector retrieval with reciprocal rank fusion. Apply the same permissions to every retrieval path.
3. **Improve evidence.** Test dynamic context selection, duplicate removal, neighboring chunks, verified visual descriptions and authorized source links. Re-embed when changing the embedding model.
4. **Harden deployment.** Evaluate isolated PDF workers, malware scanning, resource quotas, secure transport, centralized secret management, audit records, retention and recovery procedures.
5. **Extend the product.** Add grant management in the browser, Canvas synchronization, source navigation and conversation history with per-turn permission checks.

These are proposed experiments and engineering priorities. No benchmark result or delivery date is implied.

---

## 16. Design review and source map

### Questions an examiner may ask

**Why use PostgreSQL for vectors?** Permissions and document metadata already live there. pgvector allows authorized cosine search in the same query. A separate vector service would require a reliable way to synchronize policy and document versions.

**Why use two MiniLM models?** One independently embeds reusable passages and the question. The other jointly scores question–passage pairs. The first reduces the search space and the second improves ordering within it. The benefit should be measured against the extra latency.

**Why does a ready resource still have missing evidence?** A ready upload has a committed searchable snapshot with at least one vector. Individual pictures and unsupported tables may remain unembedded. Relevant passages can also be eliminated by access rules, the similarity cutoff, ranking or token budgeting.

**What is the strongest correctness claim?** The exercised paths enforce resource visibility during retrieval and check that citations resolve to supplied sources. Factual support and the sufficiency of retrieved evidence require separate evaluation.

**What does the system do if Groq is unavailable?** Provider errors are surfaced through the service layer. There is no automatic provider fallback. Existing indexed data and the local retrieval tools remain available.

### Where to check implementation claims

Paths below are relative to their respective repository roots. This index is for engineering traceability. The report itself is self-contained.

| Claim | Primary implementation evidence |
|---|---|
| Web experience | Spring `src/main/resources/static/` with index.html, acadence.css and acadence.js |
| Routes, user identity and roles | Spring `src/main/java/com/acadence/` under controller, security and service |
| Resource registration and grants | ResourceController, ResourceServiceImpl and CourseAuthorizationService |
| Relational constraints | Spring `src/main/resources/db/migration/` V1–V8 |
| Worker and snapshot integrity | Python `src/acadence_rag/` under worker.py and chunk_repository.py |
| PDF processing | ingestion/parser.py, chunking.py, text_splitter.py and table_processor.py |
| Models and retrieval | embeddings/encoder.py, tokenizer.py, input.py, chunks.py and retrieval/repository.py, service.py |
| Context, citations and provider | context.py, answers.py, api.py and config.py |
| Tests | Python tests/ including resource_flow.py and test_postgres_round_trip.py. Spring ResourcePostgresTest, RagControllerTest and RagHttpContractTest |
| Open investigation | Python docs/retrieval-backlog.md |

**Presentation takeaway.** Acadence connects a permission-aware academic database to a document retrieval and generation pipeline. The most informative demonstration is to keep the question and document fixed, change one access grant and observe what evidence the system can use.
