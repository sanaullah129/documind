from collections import Counter
from collections.abc import Callable, Iterator
from typing import Any
from zlib import crc32

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.messages.ai import UsageMetadata
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_qdrant import SparseEmbeddings, SparseVector
from pydantic import Field


class FakeSparse(SparseEmbeddings):
    """Term-frequency vectors over hashed words: enough to test lexical matching offline."""

    def _vector(self, text: str) -> SparseVector:
        counts = Counter(crc32(w.encode()) for w in text.lower().split())
        indices = sorted(counts)
        return SparseVector(indices=indices, values=[float(counts[i]) for i in indices])

    def embed_documents(self, texts: list[str]) -> list[SparseVector]:
        return [self._vector(t) for t in texts]

    def embed_query(self, text: str) -> SparseVector:
        return self._vector(text)


class FailingEmbeddings(Embeddings):
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        raise RuntimeError("azure exploded: secret internal detail")

    def embed_query(self, text: str) -> list[float]:
        raise RuntimeError("azure exploded")


class FakeChatModel(BaseChatModel):
    """Streams scripted tokens, records the prompts it receives, and can fail on demand."""

    tokens: list[str] = Field(default_factory=lambda: ["Revenue ", "grew ", "[1]."])
    usage: UsageMetadata | None = Field(
        default_factory=lambda: UsageMetadata(input_tokens=10, output_tokens=3, total_tokens=13)
    )
    fail_after: int | None = None  # raise once this many tokens were streamed
    error_factory: Callable[[], Exception] | None = None
    condense_reply: str = "standalone version"
    condense_error: bool = False
    fail_generate: bool = False
    # Replies for the optional graph steps. A list is consumed one reply per call.
    grade_replies: list[str] = Field(default_factory=lambda: ["1"])
    rewrite_reply: str = "rewritten query"
    verify_reply: str = "yes"
    followup_reply: str = "What drove growth?\nWhich region led?"
    agent_error: bool = False
    seen: list[list[BaseMessage]] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "fake"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.seen.append(messages)
        if self.fail_generate:
            raise RuntimeError("generate failed")
        system = str(messages[0].content)
        for marker, reply in (
            ("relevance grader", None),
            ("query rewriter", self.rewrite_reply),
            ("fact checker", self.verify_reply),
            ("follow-up questions", self.followup_reply),
        ):
            if marker in system:
                if self.agent_error:
                    raise RuntimeError("agent step failed")
                if reply is None:
                    replies = self.grade_replies
                    reply = replies.pop(0) if len(replies) > 1 else replies[0]
                return ChatResult(generations=[ChatGeneration(message=AIMessage(reply))])
        if "standalone question" in system:
            if self.condense_error:
                raise RuntimeError("condense failed")
            return ChatResult(generations=[ChatGeneration(message=AIMessage(self.condense_reply))])
        return ChatResult(generations=[ChatGeneration(message=AIMessage("".join(self.tokens)))])

    def _stream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> Iterator[ChatGenerationChunk]:
        self.seen.append(messages)
        for i, token in enumerate(self.tokens):
            if self.error_factory is not None and (self.fail_after or 0) <= i:
                raise self.error_factory()
            yield ChatGenerationChunk(message=AIMessageChunk(content=token))
        if self.error_factory is not None and self.fail_after is not None:
            raise self.error_factory()
        if self.usage is not None:
            yield ChatGenerationChunk(message=AIMessageChunk(content="", usage_metadata=self.usage))


class FakeReranker:
    """Scores passages by how many of the given marker words they contain."""

    def __init__(self, *markers: str) -> None:
        self.markers = markers
        self.calls: list[tuple[str, int]] = []

    def score(self, query: str, texts: list[str]) -> list[float]:
        self.calls.append((query, len(texts)))
        return [float(sum(m in t for m in self.markers)) for t in texts]
