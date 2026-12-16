"""Reranker (stand-in for a cross-encoder such as bge-reranker-v2-m3).

A real cross-encoder reads the question and each chunk TOGETHER and returns a
relevance score. The stand-in combines keyword coverage with the vector score, which
is enough to show the architectural role: re-order Top-K 20 and keep the best 5.
"""
import re

from .embedding import normalise

STOP = set("""a an the is are was what how much many for of to in on at and or with by do does i we
my our it this that be should can per when which who from as into about tell me please""".split())


def keywords(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9؀-ۿ\-]+", normalise(text))
    out = {w for w in words if w not in STOP and len(w) > 1}
    for w in list(out):                         # "contract-farming" also counts as "contract"
        if "-" in w:
            out |= {p for p in w.split("-") if p not in STOP and len(p) > 1}
    return out


def score(question: str, chunk_text: str, vector_score: float) -> float:
    q = keywords(question)
    if not q:
        return 0.0
    c = keywords(chunk_text)
    coverage = len(q & c) / len(q)
    return round(0.75 * coverage + 0.25 * max(vector_score, 0.0), 3)


def rerank(question: str, candidates: list[dict], top_n: int) -> list[dict]:
    for c in candidates:
        c["rerank"] = score(question, c["text"], c["score"])
    return sorted(candidates, key=lambda c: c["rerank"], reverse=True)[:top_n]
