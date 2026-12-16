"""Shared Embedding Service (Q4 / I3), behind a LangChain `Embeddings` interface.

Production: BGE-M3 v1 behind POST /v1/embed (in Egypt). PoC adapters:
  * OPENAI_API_KEY set  -> langchain_openai.OpenAIEmbeddings (text-embedding-3-small, 1536-d)
  * otherwise           -> HashEmbeddings: offline character n-gram hashing (2048-d)
What matters architecturally is kept: ONE pinned model id + dimension, used by both ingestion
and queries and returned with every call, so the Vector DB can refuse a mismatch.
"""
import hashlib
import math
import re
import unicodedata

from langchain_core.embeddings import Embeddings

from . import config

_AR_NORMALISE = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ـ": ""})
_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_AR_DIGITS).translate(_AR_NORMALISE)
    text = re.sub(r"[ً-ْ]", "", text)          # Arabic diacritics
    return re.sub(r"\s+", " ", text.lower()).strip()


class HashEmbeddings(Embeddings):
    """Offline stand-in: L2-normalised character 3-5-gram hashing. Deterministic, no network."""

    def __init__(self, dim: int = config.HASH_EMBEDDING_DIM):
        self.dim = dim

    def _one(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        t = f" {normalise(text)} "
        for n in (3, 4, 5):
            for i in range(len(t) - n + 1):
                h = int(hashlib.md5(t[i:i + n].encode()).hexdigest()[:8], 16)
                vec[h % self.dim] += 1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._one(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._one(text)


class EmbeddingService:
    """Picks the adapter once; every vector it returns is tagged with model_id + dim."""

    def __init__(self):
        if config.OPENAI_API_KEY:
            from langchain_openai import OpenAIEmbeddings
            self.lc: Embeddings = OpenAIEmbeddings(model=config.OPENAI_EMBED_MODEL, api_key=config.OPENAI_API_KEY)
            self.model_id, self.dim = f"openai:{config.OPENAI_EMBED_MODEL}", config.OPENAI_EMBED_DIM
        else:
            self.lc = HashEmbeddings()
            self.model_id, self.dim = config.HASH_EMBEDDING_ID, config.HASH_EMBEDDING_DIM

    @property
    def slug(self) -> str:                     # used to name the collection: new model -> new collection
        return re.sub(r"[^a-z0-9]+", "-", self.model_id.lower()).strip("-")

    def _tag(self, vec: list[float]) -> dict:
        return {"model_id": self.model_id, "dim": self.dim, "vector": vec}

    def embed(self, text: str) -> dict:                       # interactive pool: one query (Q4)
        return self._tag(self.lc.embed_query(normalise(text)))

    def embed_many(self, texts: list[str]) -> list[dict]:     # batch pool: ingestion (I3)
        return [self._tag(v) for v in self.lc.embed_documents([normalise(t) for t in texts])]


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))
