"""Sparse retrieval (BM25) and Reciprocal Rank Fusion.

Hybrid search (Session 6): dense vectors catch meaning, sparse BM25 catches exact
tokens such as a product code ("19-19-19"), a registration number or a clause number,
which dense embeddings often lose. The two ranked lists have no common score scale,
so they are merged with RRF.
"""
import math
from collections import Counter

from .reranker import keywords


class BM25:
    def __init__(self, docs: list[dict], k1: float = 1.5, b: float = 0.75):
        self.docs = docs
        self.toks = [list(keywords(d["text"])) for d in docs]
        self.k1, self.b = k1, b
        self.avg = sum(len(t) for t in self.toks) / max(len(self.toks), 1)
        df = Counter(w for t in self.toks for w in set(t))
        n = len(docs)
        self.idf = {w: math.log(1 + (n - f + 0.5) / (f + 0.5)) for w, f in df.items()}

    def search(self, query: str, top_k: int) -> list[dict]:
        q = keywords(query)
        out = []
        for d, t in zip(self.docs, self.toks):
            tf = Counter(t)
            s = sum(self.idf.get(w, 0) * tf[w] * (self.k1 + 1) /
                    (tf[w] + self.k1 * (1 - self.b + self.b * len(t) / self.avg)) for w in q if w in tf)
            if s > 0:
                out.append({**d, "bm25": round(s, 3)})
        return sorted(out, key=lambda r: r["bm25"], reverse=True)[:top_k]


def rrf(*ranked_lists: list[dict], k: int = 60) -> list[dict]:
    """Reciprocal Rank Fusion + dedup by chunk_id."""
    scores, items = {}, {}
    for lst in ranked_lists:
        for rank, item in enumerate(lst, start=1):
            cid = item["chunk_id"]
            scores[cid] = scores.get(cid, 0) + 1 / (k + rank)
            items.setdefault(cid, item)
    merged = []
    for cid in sorted(scores, key=scores.get, reverse=True):
        it = dict(items[cid])
        it["rrf"] = round(scores[cid], 5)
        it.setdefault("score", 0.0)
        merged.append(it)
    return merged
