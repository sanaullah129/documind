from fastembed.rerank.cross_encoder import TextCrossEncoder

from app.core.config import Settings


class FastEmbedReranker:
    """Cross-encoder that scores each (query, passage) pair jointly, unlike bi-encoder search."""

    def __init__(self, model_name: str) -> None:
        self._model = TextCrossEncoder(model_name=model_name)

    def score(self, query: str, texts: list[str]) -> list[float]:
        return [float(s) for s in self._model.rerank(query, texts)]


def build_reranker(settings: Settings) -> FastEmbedReranker:
    # Downloads the model on first use (~90 MB), so this is called at startup.
    return FastEmbedReranker(settings.reranker_model)
