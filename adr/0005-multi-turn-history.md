# ADR-0005: Multi-turn history — hybrid sliding window + compaction, with slots

- **Status:** Accepted · **Date:** 2026-12-12 · **Principles:** P1, P4

## Context
Agents ask follow-ups ("and for cucumber?"). Every history token costs ~0.19 MB of KV-cache per request
on our GPU (Section C), so history size is also a capacity decision.

## Options
| Option | Good | Bad |
|---|---|---|
| A. Sliding window (last N turns) | Simple, bounded | Forgets early facts ("crop = tomato") |
| B. Threshold summarisation | Keeps facts | Summarising short chats wastes tokens and distorts meaning |
| C. **Hybrid**: last 6 turns verbatim; older turns compacted (async) into a ≤ 300-token summary; key values kept as `slots` | Short chats untouched; long chats bounded (~2.1k tokens) | Small extra job |

## Decision
**C**, stored in PostgreSQL keyed by `conversation_id`. Follow-ups are rewritten into a standalone query
(embedded instead of the transcript); compound questions are split (≤ 3); unclear conflicts get a
clarification prompt, then the cross-encoder reranks against the clarified query.

## Consequences
Most calls (2–6 turns) are never summarised. KV-cache per request stays ≈ 1 GB.

## Revisit when
Average conversation length exceeds 10 turns, or failure analysis shows summaries losing facts.
