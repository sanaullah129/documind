# DocuMind — Product Requirements Document

Status: Draft v0.1 | Date: 2026-10-18

## 1. Overview
DocuMind is a RAG knowledge assistant. Users upload PDFs, then chat with them and receive streamed answers with citations pointing to the source document and page.

## 2. Goals
- G1: Deliver accurate, cited answers grounded only in the user's own documents.
- G2: Support multiple users with fully isolated documents and conversations.
- G3: Demonstrate production-style RAG: hybrid retrieval (dense + sparse), streaming, evaluation.
- G4: Serve as a portfolio piece and learning vehicle for FastAPI, Azure OpenAI, LangChain, and Qdrant.

### Non-Goals (MVP)
- File types other than PDF (DOCX, URLs, images).
- Deployment/hosting (local Docker Compose only).
- Agentic workflows (LangGraph), multi-modal understanding.
- Teams, sharing, or role-based permissions.
- Distributed task queue (Celery/ARQ).

## 3. Personas
| Persona | Description | Needs |
|---------|-------------|-------|
| Researcher (Riya) | Reads many long PDFs (papers, reports) | Quickly find and verify facts across documents |
| Professional (Sam) | Works with contracts, policies, manuals | Trustworthy answers with page-level citations |
| Developer/Reviewer | Evaluates the project as a portfolio piece | Clean API, docs, tests, eval metrics |

## 4. User Stories
### Auth
- US-1: As a user, I can register and log in so my data is private.
- US-2: As a user, I can only see and query my own documents.

### Documents
- US-3: As a user, I can upload a PDF and see its ingestion status (pending, processing, ready, failed).
- US-4: As a user, I can list and delete my documents; deletion removes its vectors too.

### Chat
- US-5: As a user, I can ask a question and see the answer stream in token by token.
- US-6: As a user, each answer shows citations (document name, page, snippet).
- US-7: As a user, I can restrict a question to selected documents.
- US-8: As a user, I can continue a conversation with follow-ups that use prior context.
- US-9: As a user, I can view and delete past conversations.
- US-10: As a user, if the documents lack the answer, the assistant says so instead of guessing.

### Quality
- US-11: As a developer, I can run an evaluation suite that reports retrieval and answer-quality metrics.

## 5. Functional Requirements
### FR-A Authentication
- FR-A1: Email + password registration and login; passwords hashed (argon2/bcrypt).
- FR-A2: JWT access tokens (short-lived) with refresh tokens.
- FR-A3: All document/chat endpoints require authentication.

### FR-B Ingestion
- FR-B1: Upload PDF via multipart endpoint; max size 20 MB (configurable); reject non-PDFs by content type and magic bytes.
- FR-B2: Ingestion runs via FastAPI `BackgroundTasks`; the upload returns immediately with status `pending`.
- FR-B3: Pipeline: parse (per page) -> chunk (RecursiveCharacterTextSplitter) -> dense embeddings (Azure OpenAI `text-embedding-3-small` deployment) + sparse vectors (BM25) -> upsert to Qdrant.
- FR-B4: Each chunk payload stores `user_id`, `document_id`, `filename`, `page`, `chunk_index`, `text`.
- FR-B5: Status transitions persisted in MongoDB; failures store an error message.
- FR-B6: Deleting a document removes its MongoDB record, stored file, and Qdrant points.

### FR-C Retrieval
- FR-C1: Hybrid search in Qdrant (dense + sparse) fused with RRF.
- FR-C2: Every query filters by `user_id` (mandatory) and optional `document_id` list.
- FR-C3: Top-k configurable (default 5 after fusion).
- FR-C4: Optional cross-encoder reranking of the top candidates (`RERANK_ENABLED`, off by default; see `backend/evaluation/reports/latest.md` for the measured trade-off).

### FR-D Chat
- FR-D1: LangChain LCEL chain: condense follow-up question -> retrieve -> answer with the Azure OpenAI chat deployment (`gpt-4o-mini`).
- FR-D2: Responses streamed over SSE; final event includes citations.
- FR-D3: Prompt instructs the model to answer only from context and to say when it cannot.
- FR-D4: Conversations and messages persisted; last N turns used as history.

### FR-E Evaluation
- FR-E1: Golden dataset of questions/answers over sample PDFs.
- FR-E2: Retrieval metrics (hit rate@1/3/5, MRR) computed deterministically from labelled evidence, plus optional LLM-judged faithfulness, answer relevancy and correctness (a lightweight in-house judge; RAGAS was not adopted to avoid a heavy, fast-moving dependency).
- FR-E3: Runnable via a single CLI command; results saved to a report.

### FR-F Frontend (Next.js)
- FR-F1: Login/register pages.
- FR-F2: Document library: upload, status, delete.
- FR-F3: Chat view: streaming answer, citation chips linking to snippet, document filter, conversation list.

## 6. Non-Functional Requirements
| Area | Requirement |
|------|-------------|
| Performance | First token under 3 s (p50) on a typical query; ingestion of a 50-page PDF under 60 s |
| Security | Per-user data isolation enforced server-side; secrets via env vars; upload validation; rate limiting on auth and chat endpoints; OWASP Top 10 aware |
| Reliability | Ingestion failures are visible and retryable; idempotent re-ingestion by `document_id` |
| Observability | Structured logging; request IDs; optional LangSmith tracing |
| Cost | Dev-friendly models; per-request token usage logged |
| Quality | pytest unit and integration tests (>= 80% on core modules); linting (ruff), typing (mypy) |
| Portability | `docker compose up` runs api, mongodb, qdrant, web |

## 7. System Constraints and Stack
Per decisions D1-D15 in `memory.md`: FastAPI, MongoDB (Beanie ODM), Qdrant, Azure OpenAI (AI Foundry), LangChain (LCEL), Next.js + Tailwind, Docker Compose.

## 8. Scope and Milestones
| Milestone | Scope | Learning focus |
|-----------|-------|----------------|
| M0 Foundation | Repo layout, Docker Compose (api, mongodb, qdrant), config, health endpoint, CI lint/test | FastAPI structure, settings, async |
| M1 Auth | Register/login, JWT, user model, unique indexes | Dependencies, security, MongoDB/Beanie |
| M2 Ingestion | PDF upload, background ingestion, dense embeddings into Qdrant, status API | Embeddings, chunking, Qdrant basics |
| M3 RAG chat | Dense retrieval + LCEL chain, SSE streaming, citations | LangChain, streaming |
| M4 Hybrid search | Sparse vectors (BM25), RRF fusion, metadata filters | Qdrant hybrid, payload filtering |
| M5 Conversations | Persisted history, follow-up question condensing | Memory patterns |
| M6 Evaluation and reranking | RAGAS harness, golden set, reranker comparison | Measuring RAG quality |
| M7 Frontend | Next.js UI for auth, library, chat | SSE client, UX |
| M8 Hardening | Rate limiting, logging, tracing, docs, demo | Production readiness |

MVP = M0-M5 and M7 (backend and UI working end to end). M6 and M8 complete the portfolio polish.

## 9. Success Metrics
- Retrieval hit rate@5 >= 0.85 on the golden set.
- Judge-scored faithfulness >= 0.85; answer relevancy >= 0.80 (requires `--judge` with Azure).
- Hybrid retrieval beats dense-only on the golden set (documented comparison).
- Zero cross-user data leakage in isolation tests.
- Setup from clean clone to working app in under 10 minutes via README.

## 10. Risks and Mitigations
| Risk | Mitigation |
|------|------------|
| Poor PDF parsing (scanned/complex layouts) | Document limitation; test with text PDFs; consider `unstructured` later |
| BackgroundTasks lost on server restart | Persist status; add a retry endpoint; revisit ARQ post-MVP |
| Hallucinations | Strict grounding prompt, "I don't know" behavior, faithfulness metric |
| Azure OpenAI cost/rate limits and content filters | Cheap models, batching, retry with backoff on 429, map content-filter errors to clear messages, usage logging |
| Scope creep | Hold to milestones; stretch items stay out of MVP |

## 11. Assumptions
- English-language, text-based PDFs.
- Single Azure OpenAI resource (endpoint + key) with chat and embedding deployments, held by the server.
- Local development and demo only; no production hosting.

## 12. Open Questions
- Refresh-token storage: httpOnly cookie (resolved, see ARCHITECTURE A6).
- Sparse vector method: Qdrant FastEmbed BM25 (resolved, see ARCHITECTURE A5).
- Reranker choice for M6: cross-encoder (`Xenova/ms-marco-MiniLM-L-6-v2`), optional, off by default (decided; see ARCHITECTURE A7).
