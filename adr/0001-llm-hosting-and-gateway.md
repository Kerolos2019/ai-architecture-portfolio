# ADR-0001: LLM hosting — private in-country cluster behind an LLM Gateway

- **Status:** Accepted · **Date:** 2026-12-12 · **Principles:** P3, P4, P5

## Context
Answers must stay grounded (NFR 1), data must stay in Egypt (NFR 2), and agents are mid-call (NFR 3–4).
Azure has no Egypt region, so an external API is a cross-border transfer under the PDPL.

## Options
| Option | Good | Bad |
|---|---|---|
| A. External API only (Azure OpenAI / Groq) | Strong Arabic, no GPU ops | Every request crosses the border; one provider = single point of failure |
| B. Self-hosted open model only (Qwen2.5-14B on vLLM, in Egypt) | Data stays in-country; flat cost | GPU ops; no fallback if the cluster fails |
| C. B as primary + A as failover, both behind an **LLM Gateway** (adapters, health checks, circuit breaker); failover only for `pii:none` | In-country by default, survives outages, provider swappable | More moving parts; failover needs legal approval |

## Decision
**C.** The Gateway is a module inside the Query Service on Day 1 (2 adapters + circuit breaker:
3 failures / >20% errors in 1 min / P95 > 8 s → open; half-open test after 30 s; alert on every switch).
Requests touching contract chunks (`pii: tokenised`) never fail over; they get extractive excerpts instead.

## Consequences
Business logic calls only `gateway.generate()`. GPU sizing (Section C) becomes our responsibility.
Qwen2.5-14B must match the current model on the golden set before go-live.

## Revisit when
Legal refuses the failover licence (→ second in-country GPU or smaller model), or a second AI app needs
the LLM (→ extract the Gateway as its own service), or an open model beats ours by ≥ 5 points on the golden set.
