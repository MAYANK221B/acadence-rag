# Acadence resource and ingestion review

The [database catalog](schema-v8.md) lists all deployed columns, defaults, keys, checks and indexes in public. Flyway owns the schema. PostgreSQL 18.6 and pgvector 0.8.7 were already installed.

| Area | Before V7 | After V7 |
|---|---|---|
| Users and platform roles | Implemented | Unique email, status checks and separate admin role retained |
| Courses | Implemented | course_name supplies the title |
| Offerings | Partial | Existing semester/year/section uniqueness retained. ACTIVE by default, ARCHIVED blocks registration. No status management endpoint |
| Memberships | Implemented | One role per user and offering. Removing membership also removes individual grants |
| Resources | Partial | Registration metadata, SHA-256, visibility, timestamps and processing state added. No HTTP upload or file storage integration |
| Resource access | Missing | READ grants constrained by both resource and membership. Java checks access at service level |
| Chunks | Implemented | V6 unchanged. Global chunk ID, resource/index uniqueness and composite resource/offering FK retained |
| Ingestion coordination | Partial | Versioned lease spans parsing through persistence. CLI uses fenced writes |
| Upload deduplication | Missing | Atomic at registration. Scheduling remains unconnected |
| Retrieval and inference cache | Deferred | No shared vectors, ANN index or retrieval implementation |

## Registration contract

Spring's ResourceService.register expects the authenticated actor ID from a trusted caller, validated metadata, a unique immutable storage key and the byte stream for that key. The caller closes the stream. No upload controller existed. Before exposing this service, enforce the product's upload policy at the boundary, validate files and size limits, and arrange cleanup of unused staged files on rollback or conflict. Never overwrite a file by its submitted filename.

Policy choices pending product confirmation:

- Active offering members may register, with STAFF_ONLY registration limited to professors and TAs. Only active accounts with current membership can read. Archived offerings permit reads.
- COURSE and STAFF_ONLY use membership and role directly. RESTRICTED requires an explicit grant, including for the uploader. Registration creates an initial uploader READ row. Only a still-authorized uploader can grant READ to other active members. Service methods do not grant a global administrator bypass.
- Resource 7 has a preexisting snapshot. Its owner, original timestamps, file metadata and digest remain unknown. It has no grants and stays restricted until ownership and permissions are established from trusted evidence. Nullable metadata preserves legacy inserts. Use registration for all new application uploads.

PostgreSQL arbitrates concurrent inserts using (offering_id, uploaded_by_id, sha256). Only the winning registration creates a PENDING row. After commit, dispatch only when created is true. A durable dispatcher or pending-row poller still needs integration. Identical bytes return an authorized existing ID without changing metadata, access or state. Different bytes create a separate resource. The filenameConflict hint covers visible, previously committed same-name files and is advisory under concurrency. Content replacement needs a separate authorized operation that updates the digest and invalidates prior claims atomically. Reprocessing retains the existing resource identity and bytes.

## Worker contract

Use ingestion(resource_id, offering_id) as a context manager before parsing. Pass the returned claim to replace_resource_chunks(claim, records, embedded). All workers must upgrade together. Retire any older worker that can write directly without a claim.

The CLI hashes a private copy of registered input and processes that same copy. Unregistered legacy bytes cannot be verified. Each claim increments ingestion_version. A live claim rejects competing workers immediately after the short claim transaction. Different resource rows remain independent. A crashed worker can be retried after one hour. No automatic renewal or scheduler exists. A job that cannot reach the write transaction within one hour must retry. For longer documents add conditional renewal by resource and version.

The final conditional update checks the offering, hash, version, status and lease under a row lock. The READY state, deletion and complete insertion commit together. Empty and smaller snapshots remove stale rows. A collision rolls back all changes. On failure the context marks only its own still-processing attempt FAILED, leaving prior chunks intact. Consumers must decide how to handle such previous snapshots. The CLI page limit applies to the entire replacement.

V8 migrates existing vector rows to `embedded`. The database requires a vector exactly for that status and rejects the transient `ready_for_embedding` status used in Python and local JSONL. Pending pictures retain their original status and NULL vectors. Deploy the updated writer with V8 before resuming ingestion.

## Later optimization

The encoder currently receives every eligible record, including repeated inputs. Measure repeats before adding a cache. Hash the exact UTF-8 embedding_input output including headings, together with a versioned model revision, preprocessing, token limit and normalization configuration. Reuse inference results while retaining each resource's independent records and citations. Start with exact cosine distance. Filter authorized resources before ranking or grouping duplicate passages. Preserve every authorized citation including offering, resource, chunk, page, heading and source reference.

## Verification commands

Run only against the local development configuration. The Java suite starts Spring Boot with Flyway, validates the public migrations and runs legacy checks in randomly named temporary schemas. Resource tests and the Python suite commit isolated fixtures and clean them up. Identity sequences can advance.

From the backend in PowerShell, the test invocation used these settings. Keep secrets out of logs.

```powershell
$env:ACADENCE_RESOURCE_TEST='true'
# Set JAVA_HOME to your local JDK 21 installation.
$env:MAVEN_USER_HOME="$PWD\.maven-user-home"
$props=@{}
Get-Content .env | Where-Object {$_ -match '^DB_(URL|USERNAME|PASSWORD)='} | ForEach-Object { $key,$value=$_ -split '=',2; $props[$key]=$value }
$env:ACADENCE_TEST_DATABASE_URL=$props['DB_URL']
$env:ACADENCE_TEST_DATABASE_USERNAME=$props['DB_USERNAME']
$env:ACADENCE_TEST_DATABASE_PASSWORD=$props['DB_PASSWORD']
if (!$env:ACADENCE_TEST_DATABASE_URL -or !$env:ACADENCE_TEST_DATABASE_USERNAME -or !$env:ACADENCE_TEST_DATABASE_PASSWORD) {throw 'Missing datasource configuration'}
.\mvnw.cmd "-Dmaven.repo.local=$HOME\.m2\repository" test *> target/alignment-test.log
```

From the RAG root, set ACADENCE_DATABASE_URL from the same local datasource through process configuration. The run used the cached five-page JSON, the local Hugging Face cache and offline model loading.

```powershell
$env:HF_HUB_OFFLINE='1'
$env:HF_HOME="$HOME/.cache/huggingface"
$env:ACADENCE_TEST_DOCUMENT='data/processed/resource_10/docling_document.json'
.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider --tb=short
.venv/Scripts/ruff.exe check --no-cache .
.venv/Scripts/ruff.exe format --check --no-cache .
```

The five-page round trip verifies 29 rows with 28 real MiniLM vectors and one pending picture. The CLI retry test uses a stubbed parser and a real database and encoder. Parsing a new PDF through an HTTP upload was outside this review.
