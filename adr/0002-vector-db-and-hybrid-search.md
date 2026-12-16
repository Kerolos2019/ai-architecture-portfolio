# ADR-0002: Vector DB — self-hosted Qdrant with hybrid (dense + BM25) search

- **Status:** Accepted · **Date:** 2026-12-12 · **Principles:** P3, P5

## Context
Session 4 used Pinecone (managed, outside Egypt). Session 5 requires in-country hosting. Exact tokens
(product codes "19-19-19", registration numbers, clause numbers) are often lost by dense embeddings.

## Options
| Option | Good | Bad |
|---|---|---|
| A. Keep Pinecone | Zero ops, team knows it | Hosted outside Egypt |
| B. pgvector in the existing Postgres | Ops already run it; one less system | Weaker hybrid search and scaling at > 1M vectors |
| C. Self-hosted Qdrant in Egypt, dense + sparse index, RRF merge | In-country, native hybrid search, filters (acl) in the query | A new system to operate |

## Decision
**C**, behind the VectorClient adapter, **after asking Ops first**: if an in-country vector store already
runs and meets the load, reuse it (B). Day 1: single node + nightly snapshot; rebuildable from Object storage.

## Consequences
The acl filter runs inside the search (never after). RRF needs no score calibration between dense and BM25.

## Revisit when
Contracts go live, > ~1M vectors, or vector downtime breaks the 99.5% monthly SLO → 3-node HA cluster.
