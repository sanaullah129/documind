import json
from dataclasses import dataclass
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"


@dataclass(frozen=True)
class CorpusDoc:
    name: str
    pages: list[str]


@dataclass(frozen=True)
class GoldenQuestion:
    id: str
    kind: str  # "lexical" (shares words with the passage) or "paraphrase" (does not)
    question: str
    doc: str  # the document that holds the answer
    evidence: str  # phrase that must appear in a retrieved chunk of that document
    reference: str  # the expected answer, used by the answer-correctness judge


def load_corpus(path: Path = DATA_DIR / "corpus.json") -> list[CorpusDoc]:
    return [CorpusDoc(d["name"], list(d["pages"])) for d in json.loads(path.read_text("utf-8"))]


def load_golden(
    corpus: list[CorpusDoc], path: Path = DATA_DIR / "golden_set.jsonl"
) -> list[GoldenQuestion]:
    known = {d.name for d in corpus}
    questions = [
        GoldenQuestion(**json.loads(line))
        for line in path.read_text("utf-8").splitlines()
        if line.strip()
    ]
    unknown = {q.doc for q in questions} - known
    if unknown:
        raise ValueError(f"Golden set references unknown documents: {sorted(unknown)}")
    if len({q.id for q in questions}) != len(questions):
        raise ValueError("Golden set question ids must be unique")
    return questions
