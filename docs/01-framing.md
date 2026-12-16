# 01 · Framing — Mangawy Agent Assist

**Domain:** Arabic Scanned-Document & Brochure Q&A (capstone track).
**One line:** a RAG assistant that lets Mahaseel's support and sales agents answer farmers' and partners'
questions, during the call, from crop guides, supplier brochures and (Phase 2) scanned Arabic
contracts, with a citation for every claim and no personal data leaving Egypt.

## Problem

Agents search scattered folders by hand. Many sources are scans or images that Ctrl+F cannot read.
Calls are put on hold, answers differ between agents, old brochures are quoted, and agronomists are
interrupted for routine questions. A wrong fertilizer dose can cost a farmer's crop.

## Stakeholders

| Stakeholder | Wants |
|---|---|
| Support & sales agents (~40) | A correct, cited answer while the farmer is on the line |
| Agronomists | Fewer routine interruptions; only approved content in the bot |
| Contracts team | Clause answers that only they can see |
| Data Engineering | One place where personal data is tokenised (PII zone) |
| Legal / compliance | Egypt PDPL (Law 151/2020): minimisation, in-country hosting, licensed transfers |
| Operations | Few moving parts, alerts that mean something, a known GPU bill |

## Business goals and KPIs

| # | Goal | KPI / target |
|---|---|---|
| G1 | Answer during the call | First sentence ≤ 1.5 s · P95 full answer ≤ 4 s · resolution rate ≥ 70% |
| G2 | Grounded, correct answers | Faithfulness ≥ 0.90 · recall@5 ≥ 0.85 · 0 invented doses on the safety set |
| G3 | Fewer agronomist interruptions | Handoff rate ≤ 20% · routine escalations −50% |
| G4 | No personal-data incidents | 0 PII leaks in answers, traces or vectors · in-country hosting |
| G5 | Predictable cost | ~30% of messages answered without an LLM · cost per conversation on a dashboard |

## Ranked non-functional requirements (quality attributes)

| Rank | NFR | Why this rank | Quality-attribute scenario (QAS) |
|---|---|---|---|
| 1 | **Correctness / groundedness** | A wrong dose harms a crop and trust | *When* an agent asks something not in the documents, *the system* answers "I don't know" and escalates, 100% of the time on the golden set |
| 2 | **Privacy & compliance (PDPL)** | Legal exposure; contracts hold IDs and phones | *When* a contract is ingested, no national ID or phone reaches object storage, vectors, traces or the LLM |
| 3 | **Availability** | Agents are mid-call | *When* the Vector DB is down, document questions get a token-free FAQ answer or a logged handoff within 30 s of detection; small talk keeps working |
| 4 | **Latency** | Silence on a call feels broken | *Under* ~20 concurrent questions, P95 ≤ 4 s and first streamed sentence ≤ 1.5 s |
| 5 | **Cost** | Fixed GPU budget | *Per month*, GPU + API spend stays within budget; small talk costs 0 tokens |
| 6 | **Evolvability** | Round 2 adds agents and tools | *When* we change LLM provider, only an adapter and config change |

## Assumptions (planning numbers, to be measured)

~3,000 documents → ~120,000 chunks · ~5% change per week · ~40 agents · ~2,000 questions/day ·
peak ~20 concurrent · ~30% small talk · MVP data = guides + brochures (no personal data); contracts in Phase 2.
