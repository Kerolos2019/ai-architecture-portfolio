# Qamhawy Agent Assist — End-to-End RAG Chatbot Architecture

**Session 4 mini project · Scenario: Arabic Scanned-Document & Brochure Q&A Bot, applied
to Mahaseel · Kerolos Yacoub**

Mahaseel support and sales agents answer farmer and partner questions from digital crop
guides, **scanned Arabic contract-farming agreements** and **image-heavy supplier
brochures**. Sizing and assumptions are on the diagram:
[`04-qamhawy-rag-flows.drawio`](../diagrams/src/04-qamhawy-rag-flows.drawio)
([PNG](../diagrams/src/04-qamhawy-rag-flows.drawio.png)).

## Decision 1 — Parsing, chunking and sync

- **Chunking:** fixed 500-character windows vs paragraph/clause chunks. **Chosen: paragraph/clause** (≤600 tokens, 10% overlap; contracts split on clause numbers, one chunk per product panel). Same cost, and a clause or a dosage is never cut in half.
- **Sync:** nightly full rebuild vs ID-based delta. **Chosen: delta.** Each chunk carries `doc_id · version · page · source_type · acl · approval_status`; the registry holds the file hash. Changed hash → delete where `doc_id` → upsert the new version; deleted file → delete. No stale clauses, no full re-embed.
- **Hard formats:** open-source OCR vs Azure Document Intelligence vs vision LLM. **Chosen:** ask legal and suppliers for digital originals first; scans → Document Intelligence (Arabic); brochures → vision LLM. Pay per page once at ingestion — cheaper than wrong answers.
- **One human queue, two triggers:** OCR confidence under 0.85, **or** a version an agronomist has not approved. Only `approval_status = approved` is indexed — a cleanly scanned but unapproved leaflet must never become an answer about pesticide dosage.

## Decision 2 — Embedding compute and retrieval

- **Throughput:** 1 CPU worker ≈ 5 chunks/s → 120k chunks ≈ **6.7 h**; 8 workers fanned out by Airflow ≈ **50 min**; the weekly delta (~6k chunks) ≈ 2.5 min. A GPU would take minutes but adds cost we don't need. **Chosen: multi-worker CPU.**
- **Model:** embedding API vs self-hosted BGE-M3. **Chosen: self-hosted**, on cost and Arabic quality — not on residency, since retrieved chunks reach the LLM anyway. Residency is handled by running **the embedder and Azure OpenAI both in the Egypt region**, with only redacted text leaving the service (PDPL, Law 151/2020).
- **Consistency:** one pinned model and version for ingestion *and* queries, stored in the collection metadata; the query service refuses to start on a model or dimension mismatch. A model change means re-embedding into a new collection, then switching the alias.
- **Top-K:** K=3 without reranking vs K=20 + cross-encoder rerank → top 5. **Chosen: K=20 + rerank**, with the `acl` filter inside the vector query. Tuned on a 150-question golden set (recall@20 ≥ 0.9); costs ~150 ms, worth it.

## Decision 3 — Cost control and the AI harness

- **Intent gate:** everything to RAG vs gate first. **Chosen: rules + a small classifier.** Greetings and off-topic (~30%) get cached template replies, avoiding ~30% of vector and LLM calls.
- **Prompt-only rules vs bidirectional safeguards. Chosen: both.** *In:* injection detector, PII scan, scope check — and retrieved chunks are treated as **data, not instructions**, because brochure text can hide commands. *Out:* every claim cites a chunk; national IDs and phones are masked; doses not on an approved label are blocked; a failed check returns "I don't know" and escalates to an agronomist.
- **Tools and PDPL:** read-only, no write tools. Contract chunks go only to `role=contracts` through the `acl` filter, enforced in code rather than in the prompt; PII is redacted at ingestion and raw scans stay in Blob.

## Feasibility and over-engineering check

- **MVP scope: modular monolith** — one RAG service with the gate, safeguards, retrieval and generation as modules; ingestion shares the codebase but runs as a separate job. **Extract first: the OCR and embedding workers** (bursty, CPU and RAM heavy), once bulk uploads start slowing the chat. **Not now:** a microservice per step, a GPU cluster, a semantic cache, Kafka.
- **Pushback:** "answers in under 1 second". Budget: gate 10 + input 80 + embedding 60 + retrieval 60 + rerank 150 + LLM ≈ 2,000 + output 150 ≈ **2.5 s (P50)**. **Alternative:** stream sentence by sentence, each checked before it leaves — first sentence ≤ 1.5 s, full answer ≤ 4 s (P95); small talk under 100 ms from templates; the top-50 FAQs served from agronomist-approved precomputed answers. True sub-second generation would need dedicated GPUs and a smaller, less accurate model.

## Bonus — Admin guardrail config

```yaml
guardrails:
  tone: "polite Egyptian Arabic; short; always cite sources"
  grounding:
    answer_only_from_retrieved_chunks: true
    index_only_approved_versions: true
    min_rerank_score: 0.35                 # below -> fallback
    fallback_ar: "مش لاقي الإجابة - هحوّلها لمهندس زراعي"
  forbidden_topics: [doses not on an approved label, legal advice, prices not in docs, politics]
  pii_mask: [national_id, phone, bank_account]      # inbound and outbound
  tools:
    mode: read_only                        # no create / update / delete
    contracts_allowed_roles: [contracts_team]
    external_urls: blocked
```
