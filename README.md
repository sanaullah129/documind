# DocuMind

RAG knowledge assistant: upload PDFs, chat with them, get cited answers. See `docs/APPLICATION_GUIDE.md` for a full walkthrough of the functionality and the technical design, and `docs/PRD.md` and `docs/ARCHITECTURE.md` for the original plans.

## Features

- Email/password accounts (argon2, short-lived JWT access token plus rotating httpOnly refresh cookie)
- PDF upload with background ingestion: parse, chunk, embed (Azure OpenAI), index in Qdrant (dense + BM25)
- Hybrid search (reciprocal rank fusion) scoped to the signed-in user, optional cross-encoder reranking
- Streaming chat over SSE with `[n]` citations, per-conversation document scope and follow-up questions that use earlier messages
- LangGraph chat workflow: relevance grading, query rewrite and retry, groundedness check, follow-up suggestions, live step status
- Rate limiting, security headers, structured logs, readiness probe
- Evaluation harness comparing dense, hybrid and hybrid+rerank retrieval

## Stack

- Backend: FastAPI, managed with [uv](https://docs.astral.sh/uv/) (`backend/`)
- Frontend: Next.js, managed with pnpm (`web/`)
- Data: MongoDB, Qdrant; LLM via Azure OpenAI (AI Foundry)

## Setup

```bash
git init                                # once; pre-commit hooks need a git repository
cp backend/.env.example backend/.env    # fill in the AZURE_OPENAI_* values
cp web/.env.example web/.env.local
make install
```

You need MongoDB and Qdrant running locally for `make dev-api` (or use `make up` for everything in containers, see [Containers](#containers-docker-or-podman)).
To run only the dependencies in containers: `docker compose up -d mongodb qdrant` (Podman: `podman-compose up -d mongodb qdrant`).
For a quick look without Qdrant, set `QDRANT_URL=:memory:` (data is lost on restart).
The first start downloads the BM25 model (about 25 kB); enabling the reranker downloads about 90 MB.

## Run

```bash
make dev-api    # http://localhost:8000/docs
make dev-web    # http://localhost:3000
```

Or the full stack in containers: `make up`.

Upload and chat return `503 ai_not_configured` until the Azure variables are set.

### Containers (Docker or Podman)

`make up` and `make down` run `$(COMPOSE)`, which defaults to `docker compose`.

Podman on macOS:

```bash
brew install podman podman-compose
podman machine init --cpus 4 --memory 6144 --disk-size 40   # once
podman machine start                                         # after every reboot
make up COMPOSE=podman-compose
make down COMPOSE=podman-compose
```

To avoid repeating the variable, add `export COMPOSE=podman-compose` to your shell profile.

- Run detached with `podman-compose up -d --build` (or `docker compose up -d --build`); follow logs with `podman-compose logs -f api`.
- Host ports 27017 (MongoDB), 6333/6334 (Qdrant), 8000 (API) and 3000 (web) must be free. A local `mongod` (for example Homebrew's `mongodb-community`) already on 27017 makes the `mongodb` container fail to start; stop it or change the host port in `docker-compose.yml`.
- `backend/.env` must exist before `make up`.
- If the web build is killed for lack of memory, raise it: `podman machine stop && podman machine set --memory 8192 && podman machine start`.

## Quality

| Command          | What it does                                      |
| ---------------- | ------------------------------------------------- |
| `make lint`      | ruff (backend), ESLint (web)                      |
| `make format`    | ruff format, Prettier                             |
| `make typecheck` | mypy (strict), tsc                                |
| `make test`      | pytest and Vitest, both with an 80% coverage gate |
| `make check`     | everything CI runs                                |
| `make eval`      | retrieval evaluation, writes `backend/evaluation/reports/latest.md` |

Backend tests start a throwaway local `mongod` (or use `TEST_MONGODB_URI`). Pre-commit hooks are installed by `make install`.

## Evaluation

`make eval` indexes a small bundled corpus (`backend/evaluation/data`), asks 20 golden questions in three retrieval modes and reports hit rate@1/3/5, MRR and latency. It uses local embeddings by default so it needs no credentials.

```bash
cd backend
uv run python -m evaluation --embeddings azure --judge   # real embeddings + LLM-judged answers
uv run python -m evaluation --corpus my.json --golden my.jsonl
```

Latest sample result (local `bge-small` embeddings, 20 questions):

| Mode | hit@5 | MRR | avg latency |
| --- | --- | --- | --- |
| dense | 100% | 0.892 | 4 ms |
| hybrid | 100% | 0.877 | 5 ms |
| hybrid + rerank | 100% | 0.917 | 62 ms |

Read this carefully: the corpus is tiny and every mode already finds the evidence in the top 5, so the differences come down to one or two questions. It does not show hybrid beating dense, and it does not prove the reranker is worth its latency. Re-run with `--embeddings azure` and your own documents before changing the defaults (`SEARCH_MODE`, `RERANK_ENABLED`).

## Chat workflow

Each question runs through a LangGraph graph (`backend/app/rag/graph.py`); LangChain supplies the prompts, parsers and model clients.

```mermaid
flowchart LR
    condense --> retrieve --> grade --> generate --> verify --> suggest
    grade -- nothing relevant --> rewrite --> retrieve
    retrieve -- no results --> no_answer
    grade -- retries used up --> no_answer
```

| Variable | Default | Effect |
| --- | --- | --- |
| `AGENT_GRADING` | `true` | Drop passages the model judges irrelevant |
| `AGENT_MAX_REWRITES` | `1` | Retries with a rewritten query (0 to 3; needs grading) |
| `AGENT_VERIFY` | `true` | Flag answers the sources do not support |
| `AGENT_FOLLOWUPS` | `true` | Suggest follow-up questions |

With the defaults, a first question makes four model calls instead of one, plus two for each rewrite, which adds latency and cost. The extra calls are not counted in the reported token usage. A failed optional step is skipped, and the answer is still delivered.

## Operating notes

- Rate limits are in memory per process (`RATE_LIMIT_*`); behind several workers use a shared store instead.
- A refresh token is single use. Two browser tabs refreshing at the same moment can log one another out.
- Background ingestion does not survive a restart: unfinished documents are marked failed on startup and can be retried.
- `GET /api/v1/health/ready` checks MongoDB and Qdrant (used by the container healthcheck).
