import json
import logging
import re
from typing import Literal

from langchain_core.language_models import BaseChatModel
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate

logger = logging.getLogger(__name__)

Metric = Literal["faithfulness", "answer_relevancy", "correctness"]

_SYSTEM = (
    "You are a strict evaluator of a question-answering system. "
    "Reply with JSON only, in the form "
    '{{"score": <number from 0 to 1>, "reason": "<one sentence>"}}.'
)

_RUBRICS: dict[Metric, str] = {
    "faithfulness": (
        "Score how well the ANSWER is supported by the CONTEXT. 1 means every claim in the answer "
        "is stated in the context, 0 means none is. Ignore citation markers like [1]. "
        "Do not reward claims that are true but absent from the context.\n\n"
        "CONTEXT:\n{context}\n\nANSWER:\n{answer}"
    ),
    "answer_relevancy": (
        "Score how directly the ANSWER addresses the QUESTION. 1 means it fully answers it, "
        "0 means it is off topic or evasive. Do not judge factual accuracy.\n\n"
        "QUESTION:\n{question}\n\nANSWER:\n{answer}"
    ),
    "correctness": (
        "Score whether the ANSWER agrees with the REFERENCE answer for the QUESTION. "
        "1 means same facts, 0 means contradicts or misses the key fact.\n\n"
        "QUESTION:\n{question}\n\nREFERENCE:\n{reference}\n\nANSWER:\n{answer}"
    ),
}

_JSON = re.compile(r"\{.*\}", re.DOTALL)


def parse_score(raw: str) -> float | None:
    match = _JSON.search(raw)
    if not match:
        return None
    try:
        score = float(json.loads(match.group(0))["score"])
    except (ValueError, KeyError, TypeError):
        return None
    return min(1.0, max(0.0, score))


async def judge(chat_model: BaseChatModel, metric: Metric, **fields: str) -> float | None:
    prompt = ChatPromptTemplate.from_messages([("system", _SYSTEM), ("human", _RUBRICS[metric])])
    try:
        raw = await (prompt | chat_model | StrOutputParser()).ainvoke(fields)
    except Exception:
        logger.warning("Judge call failed for %s", metric, exc_info=True)
        return None
    return parse_score(raw)
