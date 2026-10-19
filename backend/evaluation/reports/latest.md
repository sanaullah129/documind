# DocuMind evaluation report

Generated 2026-10-18T18:22:05+00:00.

## Setup

- dense embeddings: local (BAAI/bge-small-en-v1.5)
- sparse model: Qdrant/bm25
- reranker: Xenova/ms-marco-MiniLM-L-6-v2
- chunk size / overlap: 250 / 50
- documents: 5
- questions: 20
- answer judging: disabled

## Retrieval quality

| Mode | hit@1 | hit@3 | hit@5 | MRR | avg latency (ms) |
| --- | --- | --- | --- | --- | --- |
| dense | 80% | 100% | 100% | 0.892 | 4.2 |
| hybrid | 80% | 95% | 100% | 0.877 | 5.1 |
| hybrid+rerank | 85% | 100% | 100% | 0.917 | 62.1 |

### By question type

| Mode | Type | n | hit@5 | MRR |
| --- | --- | --- | --- | --- |
| dense | lexical | 10 | 100% | 1.000 |
| dense | paraphrase | 10 | 100% | 0.783 |
| hybrid | lexical | 10 | 100% | 1.000 |
| hybrid | paraphrase | 10 | 100% | 0.753 |
| hybrid+rerank | lexical | 10 | 100% | 1.000 |
| hybrid+rerank | paraphrase | 10 | 100% | 0.833 |

## Success targets

- hit@5 >= 85% (dense): PASS
- hit@5 >= 85% (hybrid): PASS
- hit@5 >= 85% (hybrid+rerank): PASS
- hybrid MRR beats dense MRR: FAIL
