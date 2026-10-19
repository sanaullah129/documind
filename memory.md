# DocuMind — Project Memory

Persistent context for the project. Update after every decision or milestone.

## Developer Profile
- FastAPI: basic | LangChain: some familiarity | Vector DBs: little/none
- Goal: portfolio-worthy project that deepens FastAPI, OpenAI, LangChain, vector DBs. Learn by building.

## Process
- [x] Step 1 — Decide project idea
- [x] Step 2 — Write PRD (`docs/PRD.md`) — approved
- [x] Step 3 — Define architecture (`docs/ARCHITECTURE.md`) — final v1.0
- [ ] Step 4 — Build iteratively, module by module

## Decisions
| # | Date | Decision | Rationale |
|---|------|----------|-----------|
| D1 | 2026-10-18 | Project: **DocuMind**, a RAG knowledge assistant (upload docs, chat with cited answers) | Best coverage of vector DBs + LangChain + FastAPI + OpenAI; extensible to agents |
| D2 | 2026-10-18 | Vector DB: **Qdrant** (self-hosted, Docker) | Production-grade, metadata filtering, hybrid search; teaches vector DB internals |
| D3 | 2026-10-18 | Frontend: **React/Next.js** (TypeScript) | Showcase-ready UI; streaming chat |
| D4 | 2026-10-18 | Backend: **FastAPI** (async, Pydantic v2) | Learning goal |
| D5 | 2026-10-18 | LLM/Embeddings: ~~OpenAI~~ superseded by D15 | Learning goal; cheap for dev |
| D6 | 2026-10-18 | Orchestration: **LangChain** (LCEL) | Learning goal; LangGraph deferred |
| D7 | 2026-10-18 | Multi-user auth (JWT) in MVP | User choice; teaches security and data isolation |
| D8 | 2026-10-18 | Ingestion via FastAPI `BackgroundTasks` | Simplest; revisit ARQ post-MVP |
| D9 | 2026-10-18 | Hybrid search (dense + sparse, RRF) in MVP | User choice; Qdrant strength |
| D10 | 2026-10-18 | Deployment skipped; local Docker Compose only | User choice |
| D11 | 2026-10-18 | PDF only in MVP | Keep scope tight |
| D12 | 2026-10-18 | Metadata DB: **MongoDB** (Beanie ODM) instead of PostgreSQL | User choice; document model suits conversations/messages |
| D13 | 2026-10-18 | Refresh token in httpOnly cookie; sparse vectors via FastEmbed BM25; reranker deferred to M6 | Resolves PRD open questions (see ARCHITECTURE A5-A7) |
| D14 | 2026-10-18 | Single Qdrant collection with named vectors `dense`+`sparse`, tenant filter on `user_id` | Simple multi-tenancy; avoids re-indexing when hybrid is added |
| D15 | 2026-10-18 | LLM/Embeddings: **Azure OpenAI (AI Foundry)** via `AzureChatOpenAI`/`AzureOpenAIEmbeddings`; deployment names from env; API-key auth first | User has Azure Foundry access (ARCHITECTURE A11-A13) |
md| D16 | 2026-10-18 | Tooling: backend **uv** (py3.12) + ruff, mypy strict, pytest/pytest-asyncio/pytest-cov (80% gate); frontend **pnpm** + Next.js 16, ESLint, Prettier, tsc, Vitest + Testing Library (80% gate), zod env validation; pre-commit, Makefile, GitHub Actions CI | User requirement: relevant tooling + mandatory tests |
| D17 | 2026-10-18 | Reranker: optional fastembed cross-encoder, off by default; hybrid stays default | First eval gave a small MRR gain for ~12x latency on a tiny corpus; not conclusive |
| D18 | 2026-10-18 | Evaluation: in-house retrieval metrics + LLM judge instead of RAGAS | Avoid heavy, fast-moving dependency; retrieval metrics are deterministic and testable offline |
| D19 | 2026-10-18 | Rate limiting: in-memory sliding window (no slowapi/Redis) | Fewer dependencies; per-process budgets are acceptable for a single instance |

## Proposed Stack (pending PRD confirmation)
- Backend: FastAPI, Uvicorn, Pydantic Settings, Beanie ODM (async, Pydantic v2)
- Metadata DB: MongoDB (users, documents, conversations, messages)
- AI: Azure OpenAI (AI Foundry) via `langchain-openai`, LangChain, `langchain-qdrant`
- Vector DB: Qdrant
- Ingestion: pypdf / unstructured, RecursiveCharacterTextSplitter; background tasks (upgrade to Celery/ARQ + Redis if needed)
- Auth: JWT
- Quality: pytest, RAGAS (eval), LangSmith (tracing, optional)
- Infra: Docker Compose (api, mongodb, qdrant, web)
- Frontend: Next.js, Tailwind, SSE streaming

## Candidate Feature Roadmap (to be formalised in PRD)
1. Document upload + ingestion (parse, chunk, embed, store in Qdrant)
2. RAG chat with streaming + source citations
3. Conversation memory / history
4. Metadata filtering, per-user workspaces
5. Hybrid search + reranking
6. Evaluation harness (RAGAS)
7. Auth, rate limiting, observability
8. (Stretch) Agentic mode with LangGraph, multi-modal docs

## Progress
- Project folder created. No code yet.
- PRD approved. Architecture finalized at `docs/ARCHITECTURE.md`.
- M0 Foundation done (except Docker verification: docker not installed locally): `backend/` (FastAPI app factory, Settings incl. Azure vars, JSON logging + request-id, `/api/v1/health`, 14 tests, 100% cov), `web/` (Next.js + ApiStatus widget, env zod, 12 tests, ~96% cov), root `docker-compose.yml`, `Makefile`, `.pre-commit-config.yaml`, CI workflow, README.
- M1 Auth done (backend only): Beanie `User`/`RefreshToken`, argon2 hashing, JWT access (15 min) + rotating hashed refresh token in httpOnly cookie with reuse detection, uniform error shape, `/auth/{register,login,refresh,logout,me}`. 53 backend tests, 100% cov. Tests use TEST_MONGODB_URI or spawn a local `mongod` (installed via brew); CI uses a mongo:7 service. Auth UI comes in M7.
- M2 Ingestion done (backend): `Document` model (pending/processing/ready/failed), `/documents` upload (202, PDF magic+size+content-type checks, server-named files), BackgroundTasks pipeline (pypdf -> RecursiveCharacterTextSplitter -> Azure embeddings -> Qdrant via `langchain-qdrant` dense mode), retry/delete/list/get scoped to owner (404 otherwise), startup sweep marks interrupted docs failed. Qdrant collection `documind_chunks` has `dense` + declared `sparse` vectors; payload `{page_content, metadata{user_id, document_id, filename, page, chunk_index}}`; point ids are uuid5(document_id:chunk_index). `QDRANT_URL=:memory:` runs Qdrant in-process (used by tests). 96 backend tests, 100% cov.
- M3 RAG chat done (backend): `Conversation`/`Message` models (+ `Citation`, `Usage`), `/conversations` CRUD (optional `document_ids` filter, owner-scoped 404s), `POST /conversations/{id}/messages` streams SSE (`token*`, `citations`, `done`, or one `error` frame: rate_limited / content_filtered / generation_failed). Dense retrieval filtered by mandatory `metadata.user_id` (+ optional document ids), top_k=5; no hits -> canned answer without calling the LLM; context is HTML-escaped and wrapped in `<context>` as untrusted; `AzureChatOpenAI` (temp 0, max_retries=3, stream_usage). Prior messages are persisted but NOT yet used as history (M5: condense follow-ups). 122 backend tests, 99% cov. Tests use `tests/fakes.py` (FakeChatModel, FailingEmbeddings) and `tests/helpers.py`. Note openai errors use `httpx2`.
- M4 Hybrid search done (backend): `FastEmbedSparse("Qdrant/bm25")` built at startup (`app.state.sparse`, model downloads on first run; `SPARSE_MODEL`), ingestion always writes dense+sparse vectors, retrieval uses `SEARCH_MODE=hybrid|dense` (default hybrid, RRF fusion via langchain-qdrant `RetrievalMode.HYBRID`); user_id/document filters apply to both. Documents ingested before M4 have no sparse vectors: delete and re-upload. Tests use `FakeSparse` (hashed term counts) so they run offline, plus one real-BM25 test that skips without network. 130 backend tests, 99% cov.
- `make install` fails at the pre-commit step until `git init` is run (repo is not a git repo yet).
- M5 Conversation memory done (backend): last `CHAT_HISTORY_TURNS` (default 3, 0 disables) exchanges are loaded before the new message is saved; follow-ups are rewritten into a standalone query by the chat model (`rag/memory.py`, skipped on first message, falls back to the raw question on error/blank) and used only for retrieval; the answer prompt gets the history plus the original question. 143 backend tests, 99% cov.
- M7 Frontend done: Next.js pages `/login`, `/register`, `/documents`, `/chat` (`/` redirects to `/documents`); auth via `AuthProvider` (`lib/auth-context.tsx`) with in-memory access token + httpOnly refresh cookie, single-flight refresh in `lib/session.ts` (needed because refresh tokens rotate and StrictMode double-mounts), `createApiClient` in `lib/api.ts` retries once after a 401, typed endpoints + SSE chat stream in `lib/endpoints.ts`/`lib/sse.ts`, zod schemas in `lib/schemas.ts`. Documents page polls while pending/processing; chat page has conversation sidebar, optional document scope for new chats, streaming answers with `[n]` citation badges and expandable sources. No dynamic routes (conversation selection is state) to avoid cacheComponents Suspense requirements. Tests: Vitest + Testing Library, shared helpers in `src/test/utils.tsx`, `vi.mock("@/lib/endpoints")` for views. 105 frontend tests, 99% cov, `pnpm build` OK. Smoke-tested API CORS (allows only http://localhost:3000 with credentials) and cookie login/refresh with curl; not yet verified in a real browser.
- Notes: Next 16.4 has `cacheComponents`; `web/AGENTS.md` says read `node_modules/next/dist/docs/` before writing Next code. Python 3.12 via uv (system python is 3.9).
- M8 Hardening done: in-memory sliding-window rate limits (`app/api/rate_limit.py`; auth per IP, chat/upload per user, 429 + Retry-After; per process only), security headers on API and Next, CORS restricted to GET/POST/DELETE + Authorization/Content-Type/X-Request-ID, JSON logs now include `extra=` fields, per-request and per-answer timing logs, generic 500 handler, `/api/v1/health/ready` (Mongo + Qdrant) used by the compose healthcheck, README rewritten.
- M6 Evaluation + reranking done: optional fastembed cross-encoder reranker (`RERANK_ENABLED`, default off, `rag/rerank.py`, `retrieve_chunks(reranker=, candidates=)`); `backend/evaluation/` package (`python -m evaluation` / `make eval`): bundled 5-doc corpus + 20-question golden set, modes dense / hybrid / hybrid+rerank, hit@1/3/5 + MRR + latency, optional `--judge` LLM-judged faithfulness/relevancy/correctness (in-house judge, RAGAS not used), `--embeddings local|azure`, writes `evaluation/reports/latest.{md,json}`. First real run (local bge-small): hit@5 100% in all modes; MRR dense 0.892, hybrid 0.877, hybrid+rerank 0.917 (62 ms vs ~5 ms); hybrid did NOT beat dense (PRD target FAIL) on this tiny easy corpus. Judge/Azure path is only tested with fakes. 207 backend tests (99.6% cov), 106 frontend tests.

## Next Steps
1. `git init`, copy `.env` files, fill Azure values, run backend + web together and click through in a browser (login, upload, chat); verify `docker compose up` where Docker is available.
2. Run `python -m evaluation --embeddings azure --judge` on a real corpus (needs Azure) and revisit `SEARCH_MODE` / `RERANK_ENABLED` defaults; grow the golden set with harder, longer documents.
3. Optional: shared rate-limit store (Redis) if running multiple workers; reindex endpoint for documents ingested before hybrid search.

## Open Questions / Deferred Decisions
- Multi-user auth in MVP, or single user first?
    - Multi user auth
- Background ingestion: FastAPI BackgroundTasks vs Celery/ARQ?
 - FastAPI BackgroundTasks
- Hybrid search (BM25 sparse + dense) in MVP or later?
    - in MVP
- Deployment target (Render / Fly.io / AWS)?
    - Skip
- File types in MVP (PDF only vs PDF + DOCX + URLs)?
 - pdf only
