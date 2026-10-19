# DocuMind — Architecture

Status: Final v1.0 | Date: 2026-10-18 | Implements: `docs/PRD.md` | Decisions: `memory.md` (D1-D12)

## 1. System Context

```mermaid
flowchart LR
    U[User] --> W[Next.js Web]
    W -- REST + SSE --> A[FastAPI API]
    A --> M[(MongoDB)]
    A --> Q[(Qdrant)]
    A --> F[(File storage volume)]
    A --> O[Azure OpenAI / AI Foundry]
```

| Component | Responsibility |
|-----------|----------------|
| Web (Next.js) | Auth pages, document library, streaming chat UI |
| API (FastAPI) | Auth, document management, ingestion, retrieval, chat, SSE |
| MongoDB | Users, documents, conversations, messages |
| Qdrant | Chunk vectors (dense + sparse) with payload for filtering |
| File storage | Original PDFs on a Docker volume (local disk; swappable later) |
| Azure OpenAI (AI Foundry) | Embedding deployment (`text-embedding-3-small`) and chat deployment (`gpt-4o-mini`), addressed by deployment name |

## 2. Key Technical Decisions

| # | Decision | Rationale |
|---|----------|-----------|
| A1 | Layered backend: routers -> services -> repositories/clients | Testable, keeps FastAPI thin |
| A2 | Beanie ODM on MongoDB async driver | Async, Pydantic v2 models |
| A3 | One Qdrant collection (`documind_chunks`), tenant isolation via `user_id` payload filter + payload index | Simpler than a collection per user; standard multi-tenancy pattern |
| A4 | Qdrant named vectors: `dense` (1536, cosine) and `sparse` (BM25, IDF modifier); hybrid via `langchain-qdrant` `RetrievalMode.HYBRID` (RRF fusion) | Closes PRD hybrid-search requirement |
| A5 | Sparse vectors via FastEmbed BM25 (`Qdrant/bm25`) | Resolves PRD open question; no custom encoder |
| A6 | Refresh token in httpOnly, Secure, SameSite=Lax cookie; access token in memory on the client | Resolves PRD open question; limits XSS exposure |
| A7 | Optional cross-encoder reranker (fastembed `Xenova/ms-marco-MiniLM-L-6-v2`) over the top `RERANK_CANDIDATES`; off by default | First eval run (local embeddings, 20 questions): MRR 0.877 -> 0.917 for ~12x retrieval latency; too small a sample to justify the extra model and latency by default |
| A8 | Ingestion with `BackgroundTasks`; status persisted in MongoDB; startup sweep marks stale `processing` documents as `failed` | Survives restarts without a queue |
| A9 | SSE for streaming (`text/event-stream`) | One-way token stream; simpler than WebSockets |
| A10 | Config through Pydantic Settings, secrets via env | 12-factor |
| A11 | LLM and embeddings via Azure OpenAI using `langchain-openai` (`AzureChatOpenAI`, `AzureOpenAIEmbeddings`), built only in `rag/llm.py` and `rag/embeddings.py` | Org has Azure AI Foundry access; single factory keeps provider swappable |
| A12 | Azure calls use deployment names (not model names) plus endpoint and API version from env; API-key auth in MVP, Entra ID (`DefaultAzureCredential` token provider) as optional upgrade | Matches Azure OpenAI addressing; keys are simplest to start |
| A13 | Qdrant dense vector size comes from `EMBEDDING_DIMENSIONS`; it must match the Azure embedding deployment and is fixed at collection creation | Changing the embedding model requires re-indexing |
| A14 | Package managers: `uv` (backend, Python 3.12, `uv.lock`) and `pnpm` (web); lint/format: ruff, ESLint + Prettier; types: mypy strict, tsc; tests: pytest + Vitest with 80% coverage gates | Reproducible installs, enforced quality |

## 3. Repository Layout

```
documind/
  docs/                    PRD.md, ARCHITECTURE.md
  backend/
    app/
      main.py              app factory, lifespan (Mongo/Beanie init, Qdrant init)
      core/                config.py, security.py (JWT, hashing), logging.py, deps.py
      api/v1/              auth.py, documents.py, conversations.py, chat.py, health.py
      models/              Beanie documents: user.py, document.py, conversation.py, message.py
      schemas/             Pydantic request/response models
      services/            auth_service.py, document_service.py, ingestion_service.py,
                           retrieval_service.py, chat_service.py
      rag/                 loaders.py, splitter.py, embeddings.py, llm.py, vectorstore.py,
                           chains.py, prompts.py
      storage/             file_store.py
    tests/                 unit/, integration/
    eval/                  golden_set.jsonl, run_eval.py
    pyproject.toml, Dockerfile
  web/                     Next.js app (TypeScript, Tailwind)
  docker-compose.yml
  .env.example
  README.md
  memory.md
```

## 4. Data Model

### MongoDB collections

| Collection | Fields | Indexes |
|------------|--------|---------|
| `users` | `_id`, `email`, `password_hash`, `created_at` | unique `email` |
| `documents` | `_id`, `user_id`, `filename`, `size_bytes`, `page_count`, `storage_path`, `status` (`pending`/`processing`/`ready`/`failed`), `error`, `chunk_count`, `created_at`, `updated_at` | `(user_id, created_at desc)` |
| `conversations` | `_id`, `user_id`, `title`, `document_ids` (optional filter), `created_at`, `updated_at` | `(user_id, updated_at desc)` |
| `messages` | `_id`, `conversation_id`, `user_id`, `role` (`user`/`assistant`), `content`, `citations[]` (`document_id`, `filename`, `page`, `snippet`), `usage` (tokens), `created_at` | `(conversation_id, created_at)` |
| `refresh_tokens` | `_id`, `user_id`, `token_hash`, `expires_at`, `revoked` | TTL on `expires_at`, index `token_hash` |

### Qdrant collection `documind_chunks`

- Vectors: `dense` (size 1536, cosine), `sparse` (BM25, IDF modifier).
- Payload (LangChain stores under `metadata`): `user_id`, `document_id`, `filename`, `page`, `chunk_index`; chunk text in `page_content`.
- Payload indexes (keyword): `metadata.user_id`, `metadata.document_id`.
- Point ID: deterministic UUID5 from `document_id` + `chunk_index`, so re-ingestion is idempotent.

## 5. Core Flows

### 5.1 Ingestion

```mermaid
sequenceDiagram
    participant C as Client
    participant API as FastAPI
    participant FS as File store
    participant DB as MongoDB
    participant BG as BackgroundTask
    participant OAI as Azure OpenAI
    participant Q as Qdrant
    C->>API: POST /documents (PDF)
    API->>API: validate type, magic bytes, size
    API->>FS: save file
    API->>DB: create document (pending)
    API-->>C: 202 {id, status: pending}
    API->>BG: schedule ingest(document_id)
    BG->>DB: status = processing
    BG->>BG: parse pages, split chunks
    BG->>OAI: embed chunks (batched)
    BG->>Q: upsert dense + sparse vectors
    BG->>DB: status = ready, chunk_count
```

Errors set `status = failed` with `error`. `POST /documents/{id}/retry` re-runs ingestion. Parsing and the sparse encoder run in a thread pool (`run_in_threadpool`) to avoid blocking the event loop.

### 5.2 Chat (RAG)

```mermaid
sequenceDiagram
    participant C as Client
    participant API as FastAPI
    participant DB as MongoDB
    participant Q as Qdrant
    participant LLM as Azure OpenAI
    C->>API: POST /conversations/{id}/messages
    API->>DB: save user message, load last N turns
    API->>LLM: condense follow-up to standalone question
    API->>Q: hybrid search (filter user_id, optional document_ids)
    Q-->>API: top-k chunks
    API->>LLM: answer with context (stream)
    API-->>C: SSE token events
    API->>DB: save assistant message + citations
    API-->>C: SSE final event (citations, usage)
```

LCEL chain: `condense_question | retriever | format_context | answer_prompt | llm | parser`. If retrieval returns nothing relevant, the prompt instructs the model to state the documents do not contain the answer.

SSE events: `token` (text delta), `citations` (array), `done`, `error`.

## 6. API Surface (`/api/v1`)

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/auth/register` | Create user |
| POST | `/auth/login` | Return access token, set refresh cookie |
| POST | `/auth/refresh` | Rotate refresh token, return new access token |
| POST | `/auth/logout` | Revoke refresh token |
| GET | `/auth/me` | Current user |
| POST | `/documents` | Upload PDF (202) |
| GET | `/documents` | List own documents |
| GET | `/documents/{id}` | Status/details |
| POST | `/documents/{id}/retry` | Retry failed ingestion |
| DELETE | `/documents/{id}` | Delete record, file, vectors |
| POST | `/conversations` | Create (optional `document_ids`) |
| GET | `/conversations` | List own |
| GET | `/conversations/{id}` | Messages |
| DELETE | `/conversations/{id}` | Delete with messages |
| POST | `/conversations/{id}/messages` | Ask a question; SSE response |
| GET | `/health` | Liveness and config summary |
| GET | `/health/ready` | Readiness: pings MongoDB and Qdrant, 503 if either is down |

Errors use a uniform JSON shape: `{"error": {"code": "...", "message": "..."}}`.

## 7. Security

- Passwords hashed with argon2; JWT access tokens 15 min, refresh tokens 7 days, hashed at rest and rotated.
- Every repository query and every Qdrant search includes `user_id` taken from the token, never from the request body. Document/conversation access checks return 404 for other users' resources.
- Uploads: allowlist `application/pdf`, verify `%PDF` magic bytes, size cap, server-generated storage filenames (no user-controlled paths).
- Rate limiting on `/auth/{register,login,refresh}` (per client IP), chat messages and uploads (per user): in-memory sliding window, so budgets are per process; use a shared store (e.g. Redis) if running several workers. Exceeding it returns 429 `rate_limited` with `Retry-After`.
- Every API response carries `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy` and `Cache-Control: no-store`; CORS allows only the configured origins, `GET/POST/DELETE`, and the `Authorization`, `Content-Type` and `X-Request-ID` headers. The Next.js app sets its own security headers.
- CORS restricted to the web origin; secrets only via env; no secrets in logs.
- Prompt injection: retrieved text is delimited as untrusted context in the prompt; the model has no tools in the MVP.
- Azure credentials live only in env/secret store; Azure content filter rejections (HTTP 400 `content_filter`) are mapped to a user-facing error, and 429s are retried with backoff.

## 8. Configuration (env)

`AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_API_VERSION`, `AZURE_OPENAI_CHAT_DEPLOYMENT`, `AZURE_OPENAI_EMBEDDING_DEPLOYMENT`, `EMBEDDING_DIMENSIONS` (default 1536), `MONGODB_URI`, `MONGODB_DB`, `QDRANT_URL`, `QDRANT_COLLECTION`, `JWT_SECRET`, `ACCESS_TOKEN_TTL_MIN`, `REFRESH_TOKEN_TTL_DAYS`, `MAX_UPLOAD_MB`, `CHUNK_SIZE` (default 1000), `CHUNK_OVERLAP` (default 150), `RETRIEVAL_TOP_K` (default 5), `CHAT_HISTORY_TURNS` (default 3), `SEARCH_MODE` (`hybrid`|`dense`), `SPARSE_MODEL`, `RERANK_ENABLED`, `RERANKER_MODEL`, `RERANK_CANDIDATES`, `RATE_LIMIT_ENABLED`, `RATE_LIMIT_{AUTH,CHAT,UPLOAD}_PER_MINUTE`, `CORS_ORIGINS`, optional `LANGSMITH_*`.

## 9. Infrastructure (Docker Compose)

| Service | Image/Build | Notes |
|---------|-------------|-------|
| `api` | `backend/Dockerfile` | Uvicorn; depends on mongodb, qdrant; mounts `uploads` volume; healthcheck on `/api/v1/health/ready` |
| `mongodb` | `mongo:7` | Volume `mongo_data` |
| `qdrant` | `qdrant/qdrant` | Volume `qdrant_data`; ports 6333/6334 |
| `web` | `web/Dockerfile` | Next.js; `NEXT_PUBLIC_API_URL` |

## 10. Testing and Quality

- Unit: services and RAG helpers with mocked Azure OpenAI/Qdrant (target >= 80% on core modules).
- Integration: API tests with `httpx.AsyncClient` against ephemeral MongoDB and Qdrant (Docker/testcontainers), including a cross-user isolation suite.
- Evaluation: `make eval` (`python -m evaluation`) indexes a bundled sample corpus, runs a golden set through dense, hybrid and hybrid+rerank retrieval, and writes `backend/evaluation/reports/latest.{md,json}` with hit rate@k, MRR, latency and (with `--judge`) LLM-judged answer quality.
- Tooling: ruff, mypy, pytest, pre-commit; CI runs lint, types, tests.

## 11. Observability

Structured JSON logs: every line has a timestamp, level, logger and `request_id` (taken from `X-Request-ID` or generated, echoed in the response), and anything logged with `extra=` becomes a top-level field. Each request logs method, path, status and `duration_ms`; each answer logs conversation id, chunk count, search mode, whether it was reranked, `retrieval_ms`, `total_ms` and token counts (also stored on the assistant message). Unhandled exceptions return a generic 500 and are logged with the stack trace. LangSmith tracing is switched on purely through `LANGSMITH_*` environment variables.

## 12. Implementation Order

Follows PRD milestones: M0 Foundation -> M1 Auth -> M2 Ingestion -> M3 RAG chat -> M4 Hybrid search -> M5 Conversations -> M7 Frontend -> M6 Evaluation/reranking -> M8 Hardening.

Note: the PRD hybrid requirement is MVP, but M3 ships dense retrieval first so each concept is learned in isolation; M4 adds sparse vectors and RRF to the same collection schema (the collection is created with both named vectors from M2 to avoid re-indexing).
