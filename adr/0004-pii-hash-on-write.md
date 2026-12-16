# ADR-0004: Personal data — upstream hash-on-write + runtime masking

- **Status:** Accepted · **Date:** 2026-12-12 · **Principles:** P3

## Context
Scanned contracts contain names, national IDs, phones and payment details. Agents also type PII in chat.

## Options
| Option | Good | Bad |
|---|---|---|
| A. Runtime masking only (in the RAG service) | One team owns it | Raw PII still flows through storage, chunks, vectors and logs; one bug leaks it |
| B. **Upstream hash-on-write** by Data Engineering in a PII zone (keyed HMAC tokens), RAG reads only the clean bucket | PII never enters the pipeline; consistent tokens allow authorised joins | Needs cross-team ownership |
| C. B for documents + A for live chat | Covers both sources of PII | Two mechanisms to test |

## Decision
**C.** Keyed HMAC (key in an in-country vault), not a plain hash: a 14-digit national ID is predictable
enough to brute-force from a plain hash. Ingestion blocks any chunk that still matches a PII pattern.

## Consequences
The Chatbot DB stores masked text; the eval gate requires `pii_leaks = 0`.

## Revisit when
A PII type appears that patterns miss (e.g. addresses) → add an NER model to the PII-zone job.
