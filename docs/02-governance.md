# 02 · Governance — principles, ARB checklist, PDPL compliance

Evolved from the Session 1–2 governance pack (P1–P4) and the P5 adapter principle, re-aimed at
Mangawy Agent Assist. Each principle names the goal it serves and what it forces in the design.
`governance/check_principles.py` checks P1–P5 against `governance/architecture.json` on every PR.

## Architecture principles

| # | Principle | Goal | Forces in the design |
|---|---|---|---|
| **P1** | **Grounded or silent.** No answer without a retrieved, cited source; otherwise "I don't know" + escalate. | G2 | Output safeguard checks citations and numbers; rerank threshold 0.40; refusal path |
| **P2** | **Agronomists stay in the loop.** Only approved content is ingested; low-confidence pages and refusals go to people. | G2, G3 | `approved` flag in the upload record; OCR review queue (< 0.85); feedback review queue |
| **P3** | **Personal data never enters the RAG pipeline (PDPL).** Every flow declares `pii: none / tokenised / masked`; everything runs in Egypt. | G4 | Hash-on-write in the PII zone; runtime masking; acl filter in the query; failover only for `pii:none` |
| **P4** | **Every turn is measured.** Traced, costed and evaluable; no release without the golden-set gate. | G2, G5 | Trace per call (Langfuse/OTel); judge on a 10% sample; regression gate in CI |
| **P5** | **Every vendor behind an adapter.** Business logic never names a provider. | Evolvability | LLM Gateway adapters, VectorClient, versioned `/v1/embed`, tool contracts |

## ARB checklist (Yes / No / N/A + evidence; a "No" needs an owner and a date)

| Area | Check | Status · evidence |
|---|---|---|
| Security | Threat model covers direct and indirect prompt injection (documents) | Yes · architecture doc §D, golden G04 |
| Security | Input **and** output safeguards in code, not only in the prompt | Yes · `poc/mangawy_poc/safeguards.py` |
| Security | Tools least-privilege: read-only, RBAC in code, writes need HITL approval | Yes · `tools.py`, tests |
| Security | Secrets in an in-country vault (HMAC key, API keys); egress allow-list | Yes (design) · C2 |
| Privacy | Data classified: guides/brochures = none; contracts = personal + financial | Yes · framing |
| Privacy | PII tokenised before ingestion (HMAC, not plain hash) | Yes · `pii.py`, test |
| Privacy | Chat turns stored masked; 90-day retention | Yes · Chatbot DB schema |
| Privacy | No PII in traces or eval datasets (scan in CI) | Yes · `pii_leaks = 0` gate |
| Privacy | PDPL cross-border: failover only for `pii:none`, under DPA/licence | Pending legal · owner: Legal, before Phase 2 |
| Evals | Golden set ≥ 50 cases before go-live (PoC: 12), Arabic + English, multi-hop | Partial · grows via feedback loop |
| Evals | Judge ≠ generator model family; calibrated vs human labels (≥ 0.8 agreement) | Yes · `judge.py`, `human_labels.json` |
| Evals | Release gate: absolute floors + no regression vs baseline | Yes · `gates.json`, `baseline.json` |
| Availability | Vector DB / LLM outage fallbacks are token-free and tested | Yes · golden G08, demo |
| Cost | Cost per conversation and GPU utilisation on a dashboard | Yes (design) · monitor KPIs |
| Human oversight | Named agronomist owner per crop group; audit log of content changes | Pending · owner: Agronomy lead |

## PDPL compliance checklist (Egypt, Law 151/2020 + executive regulations)

- [x] **Minimisation:** MVP ingests only documents without personal data; contracts wait for Phase 2.
- [x] **Purpose limitation:** contract chunks visible only to `contracts_team` (acl filter in the query).
- [x] **Security of processing:** HMAC tokens, encryption at rest/in transit, RBAC, audit logs.
- [x] **In-country hosting:** all services, stores, GPUs and backups in an Egyptian data centre.
- [ ] **Cross-border transfer licence** for the failover provider, or replace failover with a second in-country GPU. *Owner: Legal.*
- [x] **Retention:** chat turns 90 days; raw scans only in the restricted PII-zone bucket.
- [ ] **Data-subject requests:** delete-by-token procedure across Chatbot DB and Vector DB. *Owner: Data Engineering, Phase 2.*

*Not legal advice: Mahaseel's legal team confirms the PDPL interpretation.*
