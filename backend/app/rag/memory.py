import logging
from collections.abc import Sequence

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

from app.models import Role

logger = logging.getLogger(__name__)

MAX_HISTORY_CHARS = 1500  # per message; keeps the condense and answer prompts small
MAX_QUERY_CHARS = 500

CONDENSE_SYSTEM_PROMPT = """Rewrite the user's latest message as a standalone question that can be \
understood without the conversation, using the conversation only to resolve references such as \
"it", "that one" or "what about Q3?".

- If the message is already standalone, return it unchanged.
- Do not answer the question and do not add information.
- Return only the rewritten question."""

CONDENSE_PROMPT = ChatPromptTemplate.from_messages(
    [
        ("system", CONDENSE_SYSTEM_PROMPT),
        MessagesPlaceholder("history"),
        ("human", "{question}"),
    ]
)


def to_history_messages(items: Sequence[tuple[Role, str]]) -> list[BaseMessage]:
    return [
        (HumanMessage if role == Role.USER else AIMessage)(content=text[:MAX_HISTORY_CHARS])
        for role, text in items
    ]


async def condense_question(
    chat_model: BaseChatModel, history: list[BaseMessage], question: str
) -> str:
    """Turn a follow-up into a standalone search query; fall back to the raw question."""
    if not history:
        return question
    try:
        reply = await (CONDENSE_PROMPT | chat_model | StrOutputParser()).ainvoke(
            {"history": history, "question": question}
        )
    except Exception:
        logger.warning("Condensing the question failed; using it unchanged", exc_info=True)
        return question
    standalone = reply.strip()[:MAX_QUERY_CHARS]
    return standalone or question
