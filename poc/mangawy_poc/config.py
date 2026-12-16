"""Central configuration. Every threshold in the architecture document lives here,
so the PoC, the evals and the docs use the same numbers."""
import os

try:                                        # optional: read keys from poc/.env (never committed)
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# --- Providers (PoC). Each one is chosen by the presence of its key; MANGAWY_OFFLINE=1 forces
#     the offline stand-ins even when keys exist (deterministic evals / CI). Production stays
#     in Egypt: private Qwen2.5-14B + BGE-M3 + Qdrant (ADR-0001/0002). OpenAI and Pinecone are
#     PoC adapters only, used with fictional data. Swapping them is principle P5 in action.
OFFLINE = os.environ.get("MANGAWY_OFFLINE", "") == "1"
OPENAI_API_KEY = "" if OFFLINE else os.environ.get("OPENAI_API_KEY", "")
PINECONE_API_KEY = "" if OFFLINE else os.environ.get("PINECONE_API_KEY", "")
GROQ_API_KEY = "" if OFFLINE else os.environ.get("GROQ_API_KEY", "")

OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-6-luna")                # generator (primary); OpenAI's
#   recommended replacement for gpt-4o-mini / gpt-4.1-mini, which leave the API on 14 Jan 2027.
OPENAI_TEMPERATURE = os.environ.get("OPENAI_TEMPERATURE")                  # unset = model default (reasoning
#   models reject temperature=0); set "0" for older chat models such as gpt-4o-mini
OPENAI_EMBED_MODEL = os.environ.get("OPENAI_EMBED_MODEL", "text-embedding-3-small")
OPENAI_EMBED_DIM = 1536

# Which Vector DB adapter open_store() builds: auto | json | faiss | pinecone.
# 'auto' = Pinecone when its key is set, else the local JSON collection (the original rule).
# 'faiss' runs FAISS locally: no account, no network - useful where Pinecone is unreachable.
VECTOR_BACKEND = os.environ.get("MANGAWY_VECTOR_BACKEND", "auto").strip().lower()

PINECONE_INDEX = os.environ.get("PINECONE_INDEX", "mangawy-poc")
PINECONE_NAMESPACE = os.environ.get("PINECONE_NAMESPACE", "agent-assist")
PINECONE_CLOUD = os.environ.get("PINECONE_CLOUD", "aws")                   # free Starter plan: aws / us-east-1
PINECONE_REGION = os.environ.get("PINECONE_REGION", "us-east-1")

# --- Model pinning (Section C). Ingestion and queries MUST use the same id + dim. ---
#     With OPENAI_API_KEY: openai:text-embedding-3-small / 1536. Without: the offline hash embedder.
HASH_EMBEDDING_ID = "char-ngram-hash-v1"
HASH_EMBEDDING_DIM = 2048

# --- Chunking (Section C) ---
MAX_CHUNK_CHARS = 1200                      # ~300 tokens in the PoC (600 tokens in prod)

# --- Retrieval ---
TOP_K = 20                                  # vector search candidates
RERANK_TOP_N = 5                            # kept after the cross-encoder stand-in
MIN_RERANK_SCORE = float(os.environ.get("MIN_RERANK_SCORE", 0.40))                    # below -> "I don't know". Started at 0.35; tuned to 0.40 on the
                                            # golden set after the "mango" case slipped through (G07)

# --- Multi-turn history: hybrid sliding window + compaction (Section C) ---
WINDOW_TURNS = 6                            # last 6 turns verbatim
COMPACT_AFTER_TOKENS = 1800                 # or when history passes this many tokens
SUMMARY_MAX_TOKENS = 300
CLARIFY_CONFIDENCE = 0.8                    # below -> clarification prompt

# --- Intent gate ---
GATE_CONFIDENCE = 0.9                       # only short-circuit when this sure

# --- LLM Gateway = LangChain create_agent + middleware (Section E) ---
# The judge uses a DIFFERENT model family than the generator (OpenAI generates, Qwen judges)
# to limit self-preference bias. Any LangChain "provider:model" string works.
JUDGE_MODEL = os.environ.get("JUDGE_MODEL", "groq:qwen/qwen3.8-27b")   # qwen3-32b was retired by Groq
BREAKER_FAILS = 3                           # consecutive failures that open the circuit
BREAKER_COOLDOWN_S = 30                     # half-open test after this long
MODEL_CALLS_PER_QUESTION = 2                # ModelCallLimitMiddleware: denial-of-wallet guard
TOOL_CALLS_PER_TURN = 3                     # ToolCallLimitMiddleware

# --- Security ---
# HMAC key for hash-on-write. In production it lives in an in-country vault.
PII_HMAC_KEY = os.environ.get("PII_HMAC_KEY", "demo-key-not-for-production").encode()
