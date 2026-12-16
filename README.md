# ai-architecture-portfolio — Mangawy Agent Assist

Capstone for **AI Architecture Design** (MLOps MENA Academy). It unifies Sessions 1–6 into one production-minded
enterprise AI architecture, an in-call RAG assistant for Mahaseel's support and sales agents. The assistant
answers from crop guides, supplier brochures and (Phase 2) scanned Arabic contracts. Every claim is cited. When the
sources are silent it says "I don't know" and escalates. All personal data stays in Egypt.

🎥 **Demo video (3–5 min):** [watch on Google Drive](https://drive.google.com/drive/folders/1jLeBikWyAcPEnhXUbCiOe6ZVJmgxKv8T?usp=sharing)

## Deliverables

| Item | Path |
|---|---|
| Architecture document (7 pages, Sections A–E) | [`capstone/architecture-document.pdf`](capstone/architecture-document.pdf) |
| Walkthrough slides (10) | [`capstone/walkthrough-slides.pdf`](capstone/walkthrough-slides.pdf) |
| C1 context · C2 deployment · C3 dual path | [`diagrams/`](diagrams/) — `.drawio` + `.png` + `.svg`, same names |
| ADRs 0001–0005 + template | [`adr/`](adr/) |
| Framing (goals, ranked NFRs) · governance (principles, ARB, PDPL) | [`docs/01-framing.md`](docs/01-framing.md) · [`docs/02-governance.md`](docs/02-governance.md) |
| Principles-as-code CI check | [`governance/check_principles.py`](governance/check_principles.py) |
| Runnable PoC (LangChain + OpenAI + Pinecone adapters) + 14 golden eval cases + release gate | [`poc/`](poc/) |
| Demo recording script | [`docs/demo-script.md`](docs/demo-script.md) |

## Run it (Python 3.10+)

The PoC is built on **LangChain 1.x** (`create_agent` + middleware), **OpenAI** and **Pinecone**. Each one sits
behind an adapter, so with no keys everything runs offline on deterministic stand-ins.

```bash
cd poc
pip install -r requirements.txt
python -m mangawy_poc.cli demo        # Path A + Path B + LangChain HITL + 2 outages + compaction, traced per step
MANGAWY_OFFLINE=1 python -m evals.run_evals                        # 14 golden cases → metrics → release gate
MIN_RERANK_SCORE=0.2 MANGAWY_OFFLINE=1 python -m evals.run_evals   # watch the gate BLOCK a bad change
python -m evals.monitor               # online KPIs + review queue from traces
python -m pytest -q                   # 24 tests
python -m mangawy_poc.cli chat --role sales      # interactive: support | sales | contracts_team (/approve, /reject)
python -m mangawy_poc.cli providers   # which adapters are active + one live call each
python ../governance/check_principles.py ../governance/bad_pr_example.json   # principles gate blocks a bad PR
```

To use the real services, copy `poc/.env.example` to `poc/.env` and add `OPENAI_API_KEY` and `PINECONE_API_KEY`
(plus `GROQ_API_KEY` if you want the Qwen judge, a different model family from the OpenAI generator).
Never commit the keys: `.env` is gitignored. OpenAI and Pinecone are **PoC adapters only**. The production design
keeps Qwen2.5-14B, BGE-M3 and Qdrant inside Egypt (ADR-0001/0002).

## Structure

```
adr/            0000-template, 0001 LLM hosting + gateway, 0002 Qdrant hybrid, 0003 Airflow sync, 0004 PII, 0005 history
capstone/       architecture-document.pdf, walkthrough-slides.pdf, src/ (HTML sources + build_pdf.py)
diagrams/       c1-context, c2-deployment, c3-dual-path (.drawio/.png/.svg), src/ (generators)
docs/           01-framing.md, 02-governance.md, demo-script.md
governance/     architecture.json, check_principles.py, bad_pr_example.json
poc/            mangawy_poc/ (service Q1–Q8, ingest I1–I4, gateway = LangChain agent + middleware, tools = HITL agent,
                embedding/vectorstore = OpenAI/Pinecone or offline), evals/, tests/, data/, .env.example
```

## How the sessions map

| Session | Where it lives now |
|---|---|
| 1–2 Framing & governance | Section A, `docs/`, `adr/`, `governance/` (principles P1–P5 evolved from the W1 governance pack) |
| 3–4 RAG data path | C3 Path A/B, Section C chunking + metadata, `poc/mangawy_poc/ingest.py`, `service.py` |
| 5 Deployment & multi-turn | C2, ADR-0001/0002/0005, Section C history + fallbacks, `gateway.py`, `chatdb.py`, `context.py` |
| 6 Orchestration, evals, GPU sizing | ADR-0003, Section C six-step sizing, Section D, `poc/evals/` |

## Honest limits of the PoC

The PoC proves the architecture's behaviour, not its production quality. OpenAI and Pinecone stand in for the
in-country Qwen cluster and Qdrant; offline, hash embeddings and a mock LangChain model stand in for both. A keyword
reranker stands in for a cross-encoder, and SQLite stands in for PostgreSQL. The live OpenAI/Pinecone paths are tested
here against fakes: run `cli providers` with your keys to confirm the live connection. The 14 golden cases are a seed,
with ≥ 50 targeted for go-live. Capacity figures are planning numbers to validate in a load test. All personal data in
`poc/data/` is fictional.
