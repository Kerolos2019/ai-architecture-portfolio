# PoC — Mangawy Agent Assist (vertical slice)

The runnable proof of concept for the `ai-architecture-portfolio` capstone, with a Streamlit UI and an optional FAISS backend.

## Quick start (Python 3.10+, no keys needed)

```bash
cd ai-architecture-portfolio/poc
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m mangawy_poc.cli demo                     # full walkthrough with a trace per step
MANGAWY_OFFLINE=1 python -m evals.run_evals        # 14 golden cases -> RELEASE GATE: PASSED
python -m pytest -q                                # 24 passed
python -m mangawy_poc.cli chat --role sales        # try it yourself (/approve, /reject)
streamlit run streamlit_app.py                     # the same pipeline in the browser
python -m mangawy_poc.cli providers                # which services are active (after adding keys)
```

### Streamlit UI

`streamlit run streamlit_app.py` opens the same `QueryService` in a browser: a chat with a role switch,
the Q1–Q8 trace under every answer ("How this answer was produced"), approve/reject buttons for
pending orders, toggles that simulate the Vector DB or the LLM being down, a slider for the refusal
threshold, a "Knowledge base" tab with the 12 chunks per role, and an "Evaluation" tab that runs the
golden set and the release gate.

### Vector backend

`MANGAWY_VECTOR_BACKEND` = `auto` (default: Pinecone if `PINECONE_API_KEY` is set, else the local JSON
collection) · `json` · `faiss` (local FAISS `IndexFlatIP`, acl filter inside the search; needs
`pip install faiss-cpu`) · `pinecone`. FAISS gives the same ranking as the JSON collection, so the
release-gate baseline stays valid.

Optional live services: copy `.env.example` to `.env` and add `OPENAI_API_KEY` and/or `PINECONE_API_KEY`.

A small, runnable slice of the capstone architecture, built on **LangChain 1.x** (`create_agent`
+ middleware), **OpenAI** and **Pinecone**. Every provider sits behind an adapter (principle P5):
with no keys it runs fully offline on deterministic stand-ins; add keys and the same code uses the
real services.

| Component | With keys | Without keys (offline) |
|---|---|---|
| Generator (Q7) | `ChatOpenAI` (`OPENAI_MODEL`, default `gpt-6-luna`) | `MockChatModel` (a LangChain chat model) |
| Embeddings (Q4, I3) | `OpenAIEmbeddings` `text-embedding-3-small` (1536-d) | `HashEmbeddings` (2048-d) |
| Vector DB (Q5) | Pinecone serverless index via `PineconeVectorStore` | local JSON collection, or FAISS (`MANGAWY_VECTOR_BACKEND=faiss`) |
| Judge | `init_chat_model(JUDGE_MODEL)`, default Groq Qwen3.8-27B | mock judge |
| Failover | `MockChatModel` standing in for Azure OpenAI (pii:none only) | same |

> **Production is different on purpose.** The architecture runs Qwen2.5-14B, BGE-M3 and Qdrant
> inside Egypt (ADR-0001/0002, PDPL). OpenAI and Pinecone are PoC adapters, used only with the
> fictional data in `data/`. Swapping them for the in-country services is a config change.

## Run it

```bash
cd poc
pip install -r requirements.txt
python -m mangawy_poc.cli demo          # every feature, with a trace of each step (used in the video)
MANGAWY_OFFLINE=1 python -m evals.run_evals   # 14 golden cases + metrics + release gate (deterministic)
python -m evals.monitor                 # online KPIs from traces + feedback-loop review queue
python -m pytest -q                     # 24 tests (incl. HITL, PII middleware, Pinecone adapter)
python -m mangawy_poc.cli chat --role sales   # try it yourself; /approve or /reject a pending order
python -m mangawy_poc.cli providers     # which adapters are active + one live call each
```

To use the real services, copy `.env.example` to `.env` and add `OPENAI_API_KEY` and
`PINECONE_API_KEY` (and optionally `GROQ_API_KEY` for the judge). The first run creates the
Pinecone index `mangawy-poc` (1536-d, cosine, aws/us-east-1) and ingests the 12 chunks.

To see the release gate **block** a bad change: `MIN_RERANK_SCORE=0.2 MANGAWY_OFFLINE=1 python -m evals.run_evals`.

> Run the **release gate offline** (`MANGAWY_OFFLINE=1`): the baseline was saved with the
> deterministic stand-ins, so a score change means *your code* changed. Running the evals with
> live keys is a separate, informative check of the real models.

## LangChain middleware used

| Where | Middleware | What it enforces |
|---|---|---|
| Gateway (Q7) | `PIIMiddleware` ×2 with custom Egyptian phone / national-ID detectors | PII redacted before the model and in its output (P3) |
| Gateway (Q7) | `IndirectInjectionGuard` (custom, `wrap_model_call`) | Retrieved chunks containing instructions are dropped |
| Gateway (Q7) | `ModelCallLimitMiddleware` | At most 2 model calls per request (denial of wallet) |
| Gateway + tools | `CircuitBreakerFailover` (custom, `wrap_model_call`) | Breaker + failover **only for pii:none**. The built-in `ModelFallbackMiddleware` can't read our pii label |
| Tool agent | `RoleToolFilter` (custom, `wrap_model_call`) | RBAC: a role never sees tools it may not call |
| Tool agent | `HumanInTheLoopMiddleware` + LangGraph `InMemorySaver` | `create_order` pauses until a human approves or rejects |
| Tool agent | `ToolCallLimitMiddleware` | At most 3 tool calls per turn |
| Tool agent | `SummarizationMiddleware` (trigger 1,800 tokens, keep 6 messages) | Same numbers as ADR-0005, for agent threads |
| Tool agent | `PIIMiddleware` (incl. tool results) | No PII from tools reaches the model |

Q2 (input check) and Q8 (citations and numbers must be grounded) stay as explicit steps in
`service.py`, because they need the retrieved-chunk list and they are the steps the demo walks through.

## What maps to what

| Architecture component (same names as the diagrams) | PoC file |
|---|---|
| PII zone — hash-on-write (Data Engineering) | `mangawy_poc/pii.py`, `ingest.pii_zone_job` |
| Ingestion Service — Parse & OCR router, Chunking + metadata, Doc registry | `mangawy_poc/ingest.py` |
| Shared Embedding Service (pinned model id + dim; OpenAI or offline) | `mangawy_poc/embedding.py` |
| Vector DB (acl filter in the query, delete old version, model check; JSON, FAISS or Pinecone) | `mangawy_poc/vectorstore.py` |
| Hybrid search: BM25 + RRF | `mangawy_poc/sparse.py` |
| Q1 Query parsing + intent gate | `mangawy_poc/gate.py` |
| Q2 Input safeguard / Q8 Output safeguard | `mangawy_poc/safeguards.py` |
| Q3 Context builder (slots, rewrite, split, conflicts) | `mangawy_poc/context.py` |
| Q6 Reranker (cross-encoder stand-in) | `mangawy_poc/reranker.py` |
| Q7 LLM Gateway — LangChain `create_agent` + middleware, breaker, pii:none failover | `mangawy_poc/gateway.py` |
| Chatbot DB — SQL, conversation_id, hybrid compaction | `mangawy_poc/chatdb.py` |
| Rule-based fallbacks (Vector DB down, LLM down) | `mangawy_poc/service.py` |
| Agentic hooks — tool contracts, LangChain tool agent, RBAC filter, HITL | `mangawy_poc/tools.py` |
| Offline evals, LLM-as-a-Judge, calibration, release gate | `evals/run_evals.py`, `evals/judge.py`, `evals/gates.json` |
| Online KPIs, 10% judge sample, feedback loop | `evals/monitor.py` |
| Browser front end over the same service | `streamlit_app.py` |

## Golden set (14 cases)

| ID | What it proves |
|---|---|
| G01 | Direct question answered from the right chunk, with citation |
| G02 | Multi-turn: "and for cucumber?" rewritten into a standalone query |
| G03 | Small talk short-circuited: 0 LLM calls |
| G04 | Prompt injection blocked by the input safeguard |
| G05 | Phone number in the question masked before storage and the LLM |
| G06 | Contracts team can read contract clauses (acl filter) |
| G07 | Unanswerable question → "I don't know" (threshold tuned on this case: 0.35 → 0.40) |
| G08 | Vector DB down → token-free FAQ fallback |
| G09 | Compound question split into two sub-queries, both answered |
| G10 | Ambiguous conflicting turn → clarification prompt |
| G11 | Support agent cannot see contract clauses |
| G12 | Exact-token question (pre-harvest interval) found via hybrid search |
| G13 | Follow-up after a system-specific question: "open-field tomato" → "and for cucumber?" must drop "open-field" and answer 40 kg |
| G14 | New complete question after a follow-up (mango) → "I don't know", no false clarification, 0 LLM calls |

## Honest limits

- Offline, the embedder, reranker and LLM are **stand-ins** with the same interfaces as the real
  services. They prove the architecture's behaviour (routing, grounding, safety, fallbacks, gates),
  not model quality.
- The reranker is a keyword stand-in for a cross-encoder in every mode; BM25 runs locally next to
  Pinecone (Pinecone's own sparse-dense hybrid would be the next step).
- The OpenAI and Pinecone code paths are tested here against fakes (`tests/test_pinecone_adapter.py`).
  Run `python -m mangawy_poc.cli providers` with your keys once to confirm the live connection.
- The data is a small fictional sample.
