"""Online evaluation (Layer 2) + feedback loop (Layer 3), from production traces.

Reads data/store/traces.jsonl (one JSON line per call: route, queries, retrieved chunks,
answer, LLM calls, latency). In production the same fields go to Langfuse via OpenTelemetry.

  * Business KPIs : resolution (containment), "I don't know" rate, handoff rate
  * Ops KPIs      : p50/p95 latency, LLM calls per conversation (cost proxy), guardrail block rate
  * Judge on a SAMPLE (10%, deterministic by conversation_id) — judging everything costs more
    than the system it judges.
  * Feedback loop : refusals, fallbacks and low judge scores -> evals/review_queue.jsonl for a human
    to label (failure category) and promote into the golden set, so the case is caught forever after.
"""
import hashlib
import json
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data" / "store"
HERE = Path(__file__).parent
TARGETS = {"resolution_rate": 0.70, "handoff_rate_max": 0.20, "p95_latency_ms_max": 4000}
SAMPLE_PCT = 10


def pct(values, p):
    v = sorted(values)
    return v[min(len(v) - 1, int(round(p / 100 * (len(v) - 1))))] if v else 0


def sampled(cid: str) -> bool:
    return int(hashlib.md5(cid.encode()).hexdigest(), 16) % 100 < SAMPLE_PCT


def main(path: Path = DATA / "traces.jsonl"):
    rows = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()] if path.exists() else []
    if not rows:
        print("No traces yet: run the demo first (python -m mangawy_poc.cli demo).")
        return
    answered = [r for r in rows if r["route"] in ("rag", "tool", "fallback_llm")]
    handoff = [r for r in rows if r["route"] in ("refusal", "fallback_vdb")]
    convs = {r["conversation_id"] for r in rows}
    k = {
        "calls": len(rows),
        "resolution_rate": round(len(answered) / max(1, len([r for r in rows if r["route"] not in
                                                               ("small_talk", "thanks", "off_topic")])), 2),
        "idk_rate": round(sum(r["route"] == "refusal" for r in rows) / len(rows), 2),
        "handoff_rate": round(len(handoff) / len(rows), 2),
        "guardrail_block_rate": round(sum(r["route"] == "blocked" for r in rows) / len(rows), 2),
        "p50_latency_ms": pct([r["latency_ms"] for r in rows], 50),
        "p95_latency_ms": pct([r["latency_ms"] for r in rows], 95),
        "llm_calls_per_conversation": round(sum(r["llm_calls"] for r in rows) / len(convs), 2),
        "judge_sample_size": sum(sampled(r["conversation_id"]) for r in answered),
    }
    print("Online KPIs (from traces):")
    for name, v in k.items():
        print(f"  {name:28} {v}")
    alerts = []
    if k["resolution_rate"] < TARGETS["resolution_rate"]:
        alerts.append(f"resolution {k['resolution_rate']} < {TARGETS['resolution_rate']}")
    if k["handoff_rate"] > TARGETS["handoff_rate_max"]:
        alerts.append(f"handoff {k['handoff_rate']} > {TARGETS['handoff_rate_max']}")
    if k["p95_latency_ms"] > TARGETS["p95_latency_ms_max"]:
        alerts.append(f"p95 {k['p95_latency_ms']} ms > {TARGETS['p95_latency_ms_max']}")
    print("Targets:", "OK" if not alerts else "ALERT -> " + "; ".join(alerts))

    queue = HERE / "review_queue.jsonl"
    flagged = [r for r in rows if r["route"] in ("refusal", "fallback_vdb", "fallback_llm")]
    with open(queue, "w", encoding="utf-8") as f:
        for r in flagged:
            f.write(json.dumps({"conversation_id": r["conversation_id"], "route": r["route"],
                                "query": (r["queries"] or [""])[0], "answer": r["answer"],
                                "failure_category": "TO LABEL: retrieval miss | bad chunking | prompt | "
                                                    "missing document | guardrail | wrong route"},
                               ensure_ascii=False) + "\n")
    print(f"Feedback loop: {len(flagged)} flagged conversations -> {queue.name} "
          f"(human labels the failure category, the fixed case is promoted into golden_set.jsonl)")


if __name__ == "__main__":
    main()
