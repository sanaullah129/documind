import asyncio
import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.rate_limit import SlidingWindowLimiter
from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.database import create_client, init_db
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging, request_id_ctx
from app.rag.embeddings import build_embeddings
from app.rag.llm import build_chat_model
from app.rag.rerank import build_reranker
from app.rag.sparse import build_sparse_embeddings
from app.rag.vectorstore import create_qdrant_client, ensure_collection
from app.services.ingestion_service import fail_interrupted_documents

logger = logging.getLogger(__name__)

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        client = create_client(settings.mongodb_uri)
        await init_db(client, settings.mongodb_db)
        await fail_interrupted_documents()

        qdrant = create_qdrant_client(settings)
        await asyncio.to_thread(ensure_collection, qdrant, settings)
        app.state.qdrant = qdrant
        app.state.sparse = await asyncio.to_thread(build_sparse_embeddings, settings)
        if settings.rerank_enabled:
            app.state.reranker = await asyncio.to_thread(build_reranker, settings)
        if settings.azure_configured:
            app.state.embeddings = build_embeddings(settings)
            app.state.chat_model = build_chat_model(settings)
        else:
            logger.warning("Azure OpenAI is not configured; uploads will be rejected")
        try:
            yield
        finally:
            qdrant.close()
            await client.close()

    app = FastAPI(title=settings.app_name, lifespan=lifespan)
    # Set by the lifespan; tests assign fakes directly.
    app.state.qdrant = None
    app.state.embeddings = None
    app.state.sparse = None
    app.state.chat_model = None
    app.state.reranker = None
    app.state.rate_limiter = SlidingWindowLimiter()
    app.dependency_overrides[get_settings] = lambda: settings
    register_exception_handlers(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID", "Retry-After"],
    )

    @app.middleware("http")
    async def request_middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
        token = request_id_ctx.set(request_id)
        started = time.perf_counter()
        try:
            response = await call_next(request)
            logger.info(
                "request completed",
                extra={
                    "http_method": request.method,
                    "http_path": request.url.path,
                    "http_status": response.status_code,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                },
            )
        finally:
            request_id_ctx.reset(token)
        response.headers["x-request-id"] = request_id
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        return response

    app.include_router(api_router)
    return app


app = create_app()
