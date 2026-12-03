# AI Architecture Portfolio

Assignment solutions for the AI Architecture Design course. The system throughout is
**Qamhawy**, the bilingual AI assistant inside the Mahaseel farming platform.

## Session 1 — Governance pack

| Deliverable | Where |
| --- | --- |
| Governance pack | [docs/01-governance-pack.md](docs/01-governance-pack.md) — five design principles (P1–P5), the ARB review checklist, and the CI guardrail design |
| Architecture diagram | [diagrams/src/01-governance-architecture.drawio](diagrams/src/01-governance-architecture.drawio) ([PNG](diagrams/src/01-governance-architecture.drawio.png)) — the trust boundary and the PII each crossing flow carries |
| 4 decision records | [adr/](adr/) — LLM hosting, STT provider, knowledge sync, vector database |

## Session 2 — Use-case flow

| Deliverable | Where |
| --- | --- |
| Flow notes | [docs/02-use-case-flow.md](docs/02-use-case-flow.md) — the two options for step 11, the decision, the over-engineering check, the P95 budget |
| Flow diagram | [diagrams/src/02-order-nudge-flow.drawio](diagrams/src/02-order-nudge-flow.drawio) ([PNG](diagrams/src/02-order-nudge-flow.drawio.png)) — one column per system, real-time path kept apart from the batch path |

An incomplete order triggers one WhatsApp reminder two hours later with two in-stock
alternatives, fetched by a **real-time vector query** rather than a nightly precomputed
top-K: on an asynchronous path, freshness and cost bind, not latency.

## Session 4 — Mini project: end-to-end RAG chatbot

| Deliverable | Where |
| --- | --- |
| Architecture notes | [docs/04-rag-architecture.md](docs/04-rag-architecture.md) — three trade-off decisions sized from real volumes, the MVP and pushback checks, a YAML guardrail config |
| Architecture diagram | [diagrams/src/04-qamhawy-rag-flows.drawio](diagrams/src/04-qamhawy-rag-flows.drawio) ([PNG](diagrams/src/04-qamhawy-rag-flows.drawio.png)) — offline ingestion and online inference as two separated paths |

Qamhawy Agent Assist: Mahaseel support agents answer from digital crop guides, scanned
Arabic contracts, and image-heavy brochures. Only agronomist-approved versions are
indexed, and the two paths meet only at the vector database.
