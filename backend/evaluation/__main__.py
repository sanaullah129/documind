"""Command line entry point: `uv run python -m evaluation --help`."""

import argparse
import asyncio
import json
import logging
from pathlib import Path
from typing import Any

from langchain_core.embeddings import Embeddings

from app.core.config import Settings, get_settings
from app.rag.embeddings import build_embeddings
from app.rag.llm import build_chat_model
from app.rag.rerank import build_reranker
from app.rag.sparse import build_sparse_embeddings
from evaluation.dataset import DATA_DIR, load_corpus, load_golden
from evaluation.embeddings import LocalEmbeddings
from evaluation.report import build_report, render_markdown
from evaluation.runner import ALL_MODES, Components, add_judgements, build_index, run_retrieval

REPORT_DIR = Path(__file__).parent / "reports"


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="evaluation", description="Evaluate DocuMind retrieval.")
    p.add_argument("--embeddings", choices=["local", "azure"], default="local")
    p.add_argument(
        "--modes", default=",".join(ALL_MODES), help="comma separated: " + ", ".join(ALL_MODES)
    )
    p.add_argument("--corpus", type=Path, default=DATA_DIR / "corpus.json")
    p.add_argument("--golden", type=Path, default=DATA_DIR / "golden_set.jsonl")
    p.add_argument("--chunk-size", type=int, default=250)
    p.add_argument("--chunk-overlap", type=int, default=50)
    p.add_argument("--judge", action="store_true", help="grade answers with the Azure chat model")
    p.add_argument("--out", type=Path, default=REPORT_DIR)
    return p.parse_args()


def main() -> None:
    args = parse_args()
    logging.basicConfig(level=logging.WARNING)
    modes = [ALL_MODES[name.strip()] for name in args.modes.split(",")]

    base = get_settings()
    needs_azure = args.embeddings == "azure" or args.judge
    if needs_azure and not base.azure_configured:
        raise SystemExit("Azure OpenAI is not configured; set the AZURE_OPENAI_* variables.")

    embeddings: Embeddings
    if args.embeddings == "local":
        local = LocalEmbeddings()
        embeddings = local
        dims = local.dimensions
        embedding_label = f"local ({local.model_name})"
    else:
        embeddings = build_embeddings(base)
        dims = base.embedding_dimensions
        embedding_label = f"azure ({base.azure_openai_embedding_deployment})"

    settings: Settings = base.model_copy(
        update={
            "embedding_dimensions": dims,
            "qdrant_collection": "eval_chunks",
            "chunk_size": args.chunk_size,
            "chunk_overlap": args.chunk_overlap,
        }
    )
    comps = Components(
        embeddings=embeddings,
        sparse=build_sparse_embeddings(settings),
        reranker=build_reranker(settings) if any(m.rerank for m in modes) else None,
        chat_model=build_chat_model(settings) if args.judge else None,
    )

    corpus = load_corpus(args.corpus)
    questions = load_golden(corpus, args.golden)
    qdrant = build_index(corpus, comps, settings)
    results = run_retrieval(qdrant, comps, settings, questions, modes)
    if comps.chat_model is not None:
        asyncio.run(add_judgements(results, questions, comps.chat_model))

    meta: dict[str, Any] = {
        "dense embeddings": embedding_label,
        "sparse model": settings.sparse_model,
        "reranker": settings.reranker_model if comps.reranker else "none",
        "chunk size / overlap": f"{args.chunk_size} / {args.chunk_overlap}",
        "documents": len(corpus),
        "questions": len(questions),
        "answer judging": "enabled" if args.judge else "disabled",
    }
    report = build_report(results, meta, [m.name for m in modes])

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "latest.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    markdown = render_markdown(report)
    (args.out / "latest.md").write_text(markdown, encoding="utf-8")
    print(markdown)


if __name__ == "__main__":
    main()
