"""The Pinecone adapter, end to end, against an in-memory fake of the Pinecone client.

No network: this checks OUR code paths (index creation, dimension pinning, metadata, acl filter
inside the query, delete-by-id on re-ingestion, eventual-consistency wait). A real run only needs
PINECONE_API_KEY.
"""
import math
from types import SimpleNamespace

import pytest

from mangawy_poc import config


class FakeIndex:
    def __init__(self, dim):
        self.dim, self.ns = dim, {}
        self.config = SimpleNamespace(host="fake-index-host", api_key="test-key")   # LangChain reads these

    def upsert(self, vectors, namespace):
        for v in vectors:
            assert len(v["values"]) == self.dim
            for val in v["metadata"].values():          # Pinecone's metadata rules
                assert isinstance(val, (str, int, float, bool)) or (isinstance(val, list) and all(isinstance(x, str) for x in val))
            self.ns.setdefault(namespace, {})[v["id"]] = v

    def delete(self, ids, namespace):
        for i in ids:
            self.ns.get(namespace, {}).pop(i, None)

    def describe_index_stats(self):
        return {"namespaces": {k: {"vector_count": len(v)} for k, v in self.ns.items()}}

    def _match(self, md, flt):
        for key, cond in (flt or {}).items():
            if "$in" in cond and md.get(key) not in cond["$in"]:
                return False
            if "$eq" in cond and md.get(key) != cond["$eq"]:
                return False
        return True

    def query(self, vector, top_k, include_metadata, namespace, filter=None):
        rows = []
        for v in self.ns.get(namespace, {}).values():
            if self._match(v["metadata"], filter):
                score = sum(a * b for a, b in zip(vector, v["values"]))
                rows.append({"id": v["id"], "score": score, "metadata": dict(v["metadata"])})
        rows.sort(key=lambda r: -r["score"])
        return {"matches": rows[:top_k]}


class FakePinecone:
    indexes = {}

    def __init__(self, api_key):
        assert api_key

    def has_index(self, name):
        return name in self.indexes

    def create_index(self, name, dimension, metric, spec):
        assert metric == "cosine"
        self.indexes[name] = FakeIndex(dimension)

    def describe_index(self, name):
        return SimpleNamespace(dimension=self.indexes[name].dim, status={"ready": True})

    def Index(self, name):
        return self.indexes[name]


@pytest.fixture
def fake_pinecone(monkeypatch, tmp_path):
    import pinecone
    FakePinecone.indexes = {}
    monkeypatch.setattr(pinecone, "Pinecone", FakePinecone)
    monkeypatch.setattr(config, "PINECONE_API_KEY", "test-key")
    # Pin the backend too, so this test exercises the Pinecone adapter whatever
    # MANGAWY_VECTOR_BACKEND happens to be set to in the developer's shell or .env.
    monkeypatch.setattr(config, "VECTOR_BACKEND", "auto")
    return tmp_path


def test_pinecone_ingest_query_acl_and_resync(fake_pinecone):
    from mangawy_poc import ingest
    from mangawy_poc.service import QueryService

    out = ingest.run(fake_pinecone)
    assert out["stats"]["chunks"] == 12 and "Pinecone" in out["backend"]
    idx = FakePinecone.indexes[config.PINECONE_INDEX]
    assert len(idx.ns[config.PINECONE_NAMESPACE]) == 12

    svc = QueryService(store_dir=fake_pinecone)
    r = svc.answer("p1", "What is the NPK 19-19-19 dose for cucumber?")
    assert r["route"] == "rag" and "40 kg" in r["answer"]
    # acl filter inside the Pinecone query: support never gets contract chunks
    hits = svc.vdb.search(svc.emb.embed("cancel the contract"), 20, {"public"})
    assert hits and all(h["acl"] == "public" for h in hits)
    hits = svc.vdb.search(svc.emb.embed("cancel the contract"), 20, {"public", "contracts_team"})
    assert any(h["acl"] == "contracts_team" for h in hits)

    # second run: nothing changed -> no upserts, still 12 vectors
    assert ingest.run(fake_pinecone)["stats"]["unchanged"] == 4
    assert len(idx.ns[config.PINECONE_NAMESPACE]) == 12


def test_pinecone_refuses_a_different_embedding_dimension(fake_pinecone):
    from mangawy_poc.embedding import EmbeddingService
    from mangawy_poc.vectorstore import PineconeVectorDB

    emb = EmbeddingService()
    FakePinecone.indexes[config.PINECONE_INDEX] = FakeIndex(1536)      # index built for OpenAI embeddings
    with pytest.raises(RuntimeError, match="embedding mismatch"):
        PineconeVectorDB(fake_pinecone / "m.json", emb.model_id, emb.dim, emb.lc)
