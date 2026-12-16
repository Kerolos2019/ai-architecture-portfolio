"""Vector DB behind one VectorClient interface (principle P5).

Production: Qdrant in Egypt (ADR-0002). PoC adapters, chosen by open_store():
  * PINECONE_API_KEY set -> PineconeVectorDB (serverless index, LangChain PineconeVectorStore
                            for search) + a local mirror that feeds BM25 and the FAQ fallback
  * otherwise            -> VectorDB: a local JSON collection
Both filter by acl INSIDE the search, delete a document's old chunks before inserting the
new version, and record the embedding model id so a mismatched query embedder is refused.
"""
import json
import time
from pathlib import Path

from . import config

from .embedding import cosine


class VectorDBUnavailable(Exception):
    pass


class VectorDB:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.healthy = True                      # flip to False to simulate an outage
        self.meta = {"model_id": None, "dim": None}
        self.points: list[dict] = []
        if self.path.exists():
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.meta, self.points = data["meta"], data["points"]

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"meta": self.meta, "points": self.points}), encoding="utf-8")

    def health(self) -> bool:
        return self.healthy

    def _check(self):
        if not self.healthy:
            raise VectorDBUnavailable("vector DB health check failed")

    def check_model(self, model_id: str, dim: int):
        """Model pinning: refuse to serve queries from a different embedder."""
        if self.meta["model_id"] and (self.meta["model_id"], self.meta["dim"]) != (model_id, dim):
            raise RuntimeError(f"embedding mismatch: collection={self.meta}, query={model_id}/{dim}")

    def delete_doc(self, doc_id: str, chunk_ids: list[str] | None = None) -> int:
        before = len(self.points)
        self.points = [p for p in self.points if p["doc_id"] != doc_id]
        return before - len(self.points)

    def upsert(self, emb: dict, payload: dict):
        self._check()
        if self.meta["model_id"] is None:
            self.meta = {"model_id": emb["model_id"], "dim": emb["dim"]}
        self.check_model(emb["model_id"], emb["dim"])
        self.points = [p for p in self.points if p["chunk_id"] != payload["chunk_id"]]
        self.points.append({**payload, "vector": emb["vector"]})

    def search(self, emb: dict, top_k: int, allowed_acl: set[str]) -> list[dict]:
        self._check()
        self.check_model(emb["model_id"], emb["dim"])
        hits = [p for p in self.points if p["acl"] in allowed_acl]          # acl filter in the query
        scored = [{**{k: v for k, v in p.items() if k != "vector"},
                   "score": cosine(emb["vector"], p["vector"])} for p in hits]
        return sorted(scored, key=lambda r: r["score"], reverse=True)[:top_k]

    def upsert_many(self, items: list[tuple[dict, dict]]):
        for emb, payload in items:
            self.upsert(emb, payload)

    def flush(self, expected: int | None = None):
        self.save()

    @property
    def backend(self) -> str:
        return "local JSON collection"


class FaissVectorDB(VectorDB):
    """FAISS, running locally and needing no account (principle P5, same as the others).

    The collection on disk stays the JSON file, so BM25, the FAQ fallback and the delta
    sync are unchanged; FAISS only takes over the similarity search. `IndexFlatIP` is an
    exact (brute-force) index, and both embedders return L2-normalised vectors, so inner
    product IS cosine and the ranking matches `VectorDB` - which is what keeps the saved
    release-gate baseline valid when you switch backend.

    The acl filter runs INSIDE the search through an IDSelector, not as a post-filter,
    exactly as the Pinecone adapter filters inside its query.

    The index is rebuilt from the collection whenever it is stale. At this corpus size
    that is instantaneous; a production deployment would persist it with
    `faiss.write_index` and reload it instead.
    """

    def __init__(self, path: Path):
        try:
            import faiss  # noqa: F401
        except ImportError as e:
            raise RuntimeError("MANGAWY_VECTOR_BACKEND=faiss needs faiss: pip install faiss-cpu") from e
        super().__init__(path)
        self._index = None
        self._rows: list[str] = []

    @property
    def backend(self) -> str:
        return "FAISS IndexFlatIP (local, exact)"

    # --- keeping the index in step with the collection -------------------------------
    def _stale(self) -> bool:
        return self._index is None or self._rows != [p["chunk_id"] for p in self.points]

    def _build(self):
        import faiss
        import numpy as np
        dim = self.meta["dim"] or len(self.points[0]["vector"])
        index = faiss.IndexFlatIP(dim)
        index.add(np.asarray([p["vector"] for p in self.points], dtype="float32"))
        self._index, self._rows = index, [p["chunk_id"] for p in self.points]

    def upsert(self, emb: dict, payload: dict):
        super().upsert(emb, payload)
        self._index = None

    def delete_doc(self, doc_id: str, chunk_ids: list[str] | None = None) -> int:
        removed = super().delete_doc(doc_id, chunk_ids)
        self._index = None
        return removed

    # --- search ----------------------------------------------------------------------
    def search(self, emb: dict, top_k: int, allowed_acl: set[str]) -> list[dict]:
        import faiss
        import numpy as np
        self._check()
        self.check_model(emb["model_id"], emb["dim"])
        if not self.points:
            return []
        if self._stale():
            self._build()
        rows = np.array([i for i, p in enumerate(self.points) if p["acl"] in allowed_acl], dtype="int64")
        if rows.size == 0:                       # this role may read nothing in this collection
            return []
        params = faiss.SearchParameters(sel=faiss.IDSelectorBatch(rows))   # acl filter IN the query
        scores, ids = self._index.search(np.asarray([emb["vector"]], dtype="float32"),
                                         min(top_k, rows.size), params=params)
        hits = []
        for score, row in zip(scores[0], ids[0]):
            if row < 0:                          # FAISS pads with -1 when fewer than k match
                continue
            p = self.points[row]
            hits.append({**{k: v for k, v in p.items() if k != "vector"}, "score": float(score)})
        return hits


def _field(obj, name):
    """Read a field from a Pinecone response whether it behaves like an object or a dict."""
    if isinstance(obj, dict):
        return obj.get(name)
    try:
        return getattr(obj, name)
    except AttributeError:
        try:
            return obj[name]
        except Exception:
            return None


def _pinecone_metadata(payload: dict, model_id: str) -> dict:
    """Pinecone metadata accepts str / number / bool / list[str]; anything else becomes JSON text."""
    md = {"embedding_model": model_id}
    for k, v in payload.items():
        if v is None:
            continue
        if isinstance(v, (str, int, float, bool)) or (isinstance(v, list) and all(isinstance(x, str) for x in v)):
            md[k] = v
        else:
            md[k] = json.dumps(v, ensure_ascii=False)
    return md


class PineconeVectorDB:
    """Pinecone serverless index + a local mirror. Same methods as VectorDB."""

    def __init__(self, mirror_path: Path, model_id: str, dim: int, lc_embeddings):
        from langchain_pinecone import PineconeVectorStore
        from pinecone import Pinecone, ServerlessSpec

        self.mirror = VectorDB(mirror_path)           # source for BM25 + FAQ; also the offline copy
        self.model_id, self.dim = model_id, dim
        self.healthy = True
        self.ns = config.PINECONE_NAMESPACE
        pc = Pinecone(api_key=config.PINECONE_API_KEY)
        name = config.PINECONE_INDEX
        if not pc.has_index(name):
            pc.create_index(name=name, dimension=dim, metric="cosine",
                            spec=ServerlessSpec(cloud=config.PINECONE_CLOUD, region=config.PINECONE_REGION))
            for _ in range(60):                       # wait until the new index is ready
                if _field(pc.describe_index(name).status, "ready"):
                    break
                time.sleep(1)
        index_dim = pc.describe_index(name).dimension
        if index_dim != dim:                          # model pinning at the index level
            raise RuntimeError(f"embedding mismatch: Pinecone index '{name}' is {index_dim}-d, "
                               f"query model {model_id} is {dim}-d. Use a new index for a new model.")
        self.index = pc.Index(name)
        self.store = PineconeVectorStore(index=self.index, embedding=lc_embeddings,
                                         namespace=self.ns, text_key="text")

    # --- same interface as VectorDB -------------------------------------------------
    @property
    def points(self):
        return self.mirror.points

    @property
    def meta(self):
        return self.mirror.meta

    @property
    def backend(self) -> str:
        return f"Pinecone index '{config.PINECONE_INDEX}' (namespace '{self.ns}')"

    def health(self) -> bool:
        if not self.healthy:
            return False
        try:
            self.index.describe_index_stats()
            return True
        except Exception:
            return False

    def check_model(self, model_id: str, dim: int):
        self.mirror.check_model(model_id, dim)
        if (model_id, dim) != (self.model_id, self.dim):
            raise RuntimeError(f"embedding mismatch: index={self.model_id}/{self.dim}, query={model_id}/{dim}")

    def delete_doc(self, doc_id: str, chunk_ids: list[str] | None = None) -> int:
        if chunk_ids:                                 # delete by id: works on every serverless index
            self.index.delete(ids=list(chunk_ids), namespace=self.ns)
        return self.mirror.delete_doc(doc_id)

    def upsert_many(self, items: list[tuple[dict, dict]]):
        if not self.healthy:
            raise VectorDBUnavailable("vector DB health check failed")
        vectors = []
        for emb, payload in items:
            self.check_model(emb["model_id"], emb["dim"])
            vectors.append({"id": payload["chunk_id"], "values": emb["vector"],
                            "metadata": _pinecone_metadata(payload, emb["model_id"])})
            self.mirror.upsert(emb, payload)
        for i in range(0, len(vectors), 100):
            self.index.upsert(vectors=vectors[i:i + 100], namespace=self.ns)

    def flush(self, expected: int | None = None):
        """Pinecone is eventually consistent: wait (max ~30 s) until the namespace holds `expected`."""
        self.mirror.save()
        if expected is None:
            return
        for _ in range(30):
            namespaces = _field(self.index.describe_index_stats(), "namespaces") or {}
            ns = namespaces.get(self.ns) if hasattr(namespaces, "get") else None
            if ns is not None and (_field(ns, "vector_count") or 0) >= expected:
                return
            time.sleep(1)

    def search(self, emb: dict, top_k: int, allowed_acl: set[str]) -> list[dict]:
        if not self.healthy:
            raise VectorDBUnavailable("vector DB health check failed")
        self.check_model(emb["model_id"], emb["dim"])
        flt = {"acl": {"$in": sorted(allowed_acl)}, "embedding_model": {"$eq": self.model_id}}   # acl IN the query
        hits = self.store.similarity_search_by_vector_with_score(emb["vector"], k=top_k, filter=flt)
        return [{**{k: v for k, v in d.metadata.items() if k != "embedding_model"},
                 "text": d.page_content, "score": float(score)} for d, score in hits]


def open_store(store_dir: Path, emb) -> "VectorDB | FaissVectorDB | PineconeVectorDB":
    """Factory: one collection per embedding model (a new embedder never mixes with old vectors).

    MANGAWY_VECTOR_BACKEND picks the adapter: auto (default) | json | faiss | pinecone.
    'auto' keeps the original rule - Pinecone when its key is set, otherwise the JSON
    collection - so the release-gate baseline is unaffected unless you ask for a change.
    """
    path = Path(store_dir) / f"vectors-{emb.slug}.json"
    backend = config.VECTOR_BACKEND
    if backend == "pinecone" or (backend == "auto" and config.PINECONE_API_KEY):
        if not config.PINECONE_API_KEY:
            raise RuntimeError("MANGAWY_VECTOR_BACKEND=pinecone but PINECONE_API_KEY is not set")
        return PineconeVectorDB(path, emb.model_id, emb.dim, emb.lc)
    if backend == "faiss":
        return FaissVectorDB(path)
    if backend not in ("auto", "json"):
        raise RuntimeError(f"unknown MANGAWY_VECTOR_BACKEND={backend!r}; use auto, json, faiss or pinecone")
    return VectorDB(path)
