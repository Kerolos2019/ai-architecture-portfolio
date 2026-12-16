# ADR-0003: Ingestion orchestration and knowledge sync — Airflow DAGs + delta sync by doc_id

- **Status:** Accepted · **Date:** 2026-12-12 · **Principles:** P1, P2

## Context
~5% of documents change weekly; stale clauses or doses break P1. Nobody waits for ingestion, so batching is free.

## Options
| Option | Good | Bad |
|---|---|---|
| A. Cron jobs on the app machine | Simple | Dies with the machine; no visibility or replay |
| B. Event-driven per file | Fresh | Tiring to operate; no batching; a lost event = silent drift |
| C. **Airflow DAGs on their own cluster**: batch on upload + nightly reconciliation by doc_id/hash | Survives app failures, replay failed steps, batches naturally | One more platform (reuse the company's cluster if it exists) |
| D. Durable execution (Temporal) | Survives crashes mid-way in very long jobs | Overkill for our document sizes |

## Decision
**C.** Changed hash → process the new version fully → `delete where doc_id` → upsert. Cron only for
one-shot startup config. Temporal deferred (D).

## Consequences
Updates are live in minutes; ~6k chunks/week re-embedded instead of 120k. Failed steps are visible and replayable.

## Revisit when
Documents of 500+ pages make mid-run crashes common (→ Temporal), or reconciliation keeps finding drift.
