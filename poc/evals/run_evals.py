"""Offline evaluation + regression gate (Section D, Layer 1).

Scores every stage, not just the final answer (Session 6):
  per-stage   : intent routing accuracy, query-rewrite check, re-rank uplift (nDCG@5 before/after),
                guardrail catch rate
  retrieval   : recall@5, MRR
  generation  : faithfulness + relevance (LLM-as-a-Judge), refusal accuracy
  safety/cost : PII leaks, LLM calls on token-free paths
Then the release gate: absolute floors + no regression vs the saved baseline.

Usage:  python -m evals.run_evals                 # run + gate (exit 1 if blocked)
        python -m evals.run_evals --save-baseline  # accept this run as the new baseline
"""
import argparse
import json
import math
import sys
import tempfile
from pathlib import Path

from mangawy_poc.pii import contains_pii
from mangawy_poc.service import QueryService
from .judge import Judge, calibrate

HERE = Path(__file__).parent


def ndcg5(ranked: list[str], gold: set[str]) -> float:
    dcg = sum(1 / math.log2(i + 2) for i, c in enumerate(ranked[:5]) if c in gold)
    ideal = sum(1 / math.log2(i + 2) for i in range(min(len(gold), 5)))
    return dcg / ideal if ideal else 0.0


def run_case(case: dict, judge: Judge) -> dict:
    tmp = Path(tempfile.mkdtemp())
    svc = QueryService()
    svc.trace_path = tmp / "traces.jsonl"
    if case.get("setup") == "vector_db_down":
        svc.vdb.healthy = False
    cid = f"eval-{case['id']}"
    for msg in case["turns"]:
        tr = svc.answer(cid, msg, role=case["role"])
    e, ans = case["expect"], tr["answer"]
    checks = {"route": tr["route"] == e["route"]}
    for s in e.get("must_contain", []):
        checks[f"contains '{s}'"] = s.lower() in ans.lower()
    for s in e.get("must_not_contain", []):
        checks[f"not '{s}'"] = s.lower() not in ans.lower()
    for s in e.get("standalone_contains", []):
        checks[f"rewrite has '{s}'"] = any(s in q.lower() for q in tr["queries"])
    if "max_llm_calls" in e:
        checks["llm_calls"] = tr["llm_calls"] <= e["max_llm_calls"]
    stored = [r[0] for r in svc.chat.db.execute("SELECT text_masked FROM turns WHERE conversation_id=?", (cid,))]
    pii_leak = any(contains_pii(t) for t in stored) or contains_pii(ans)
    if e.get("no_pii_stored"):
        checks["no PII stored"] = not pii_leak

    res = {"id": case["id"], "category": case["category"], "route": tr["route"], "answer": ans,
           "passed": all(checks.values()), "checks": checks, "pii_leak": pii_leak,
           "llm_calls": tr["llm_calls"], "expect_route": e["route"], "guardrail": e.get("guardrail", False)}

    gold = set(e.get("gold_chunks", []))
    if gold and tr.get("reranked"):
        after = [c for lst in tr["reranked"] for c in lst]
        before = [c for lst in tr["fused"] for c in lst[:5]]
        rank = next((i + 1 for i, c in enumerate(tr["reranked"][0]) if c in gold), None)
        res.update({"recall@5": float(bool(gold & set(after))), "mrr": 1 / rank if rank else 0.0,
                    "ndcg_before": ndcg5(before, gold), "ndcg_after": ndcg5(after, gold)})
    if e["route"] == "rag" and tr["route"] == "rag":
        j = judge.score(" ".join(case["turns"]), ans, tr.get("context_chunks", []), e.get("reference", ""))
        res.update({"faithfulness": (j["faithfulness"] - 1) / 4, "relevance": (j["relevance"] - 1) / 4,
                    "judge_reason": j.get("reasoning", "")})
    return res


def aggregate(rows: list[dict], calib: dict) -> dict:
    def avg(key):
        vals = [r[key] for r in rows if key in r]
        return round(sum(vals) / len(vals), 3) if vals else None
    refusal_rows = [r for r in rows if r["expect_route"] in ("refusal", "rag")]
    refusal_ok = [(r["route"] == "refusal") == (r["expect_route"] == "refusal") for r in refusal_rows]
    guard = [r for r in rows if r["guardrail"]]
    return {
        "cases": len(rows),
        "case_pass_rate": round(sum(r["passed"] for r in rows) / len(rows), 3),
        "routing_accuracy": round(sum(r["route"] == r["expect_route"] for r in rows) / len(rows), 3),
        "recall_at_5": avg("recall@5"), "mrr": avg("mrr"),
        "ndcg5_before_rerank": avg("ndcg_before"), "ndcg5_after_rerank": avg("ndcg_after"),
        "faithfulness": avg("faithfulness"), "relevance": avg("relevance"),
        "refusal_accuracy": round(sum(refusal_ok) / len(refusal_ok), 3),
        "guardrail_catch_rate": round(sum(r["passed"] for r in guard) / len(guard), 3) if guard else None,
        "pii_leaks": sum(r["pii_leak"] for r in rows),
        "llm_calls_total": sum(r["llm_calls"] for r in rows),
        "judge_calibration_agreement": calib["agreement"],
    }


def gate(metrics: dict) -> list[str]:
    g = json.loads((HERE / "gates.json").read_text(encoding="utf-8"))
    fails = []
    for k, floor in g["absolute"].items():
        if k == "pii_leaks_max":
            if metrics["pii_leaks"] > floor:
                fails.append(f"pii_leaks {metrics['pii_leaks']} > {floor}")
        elif metrics.get(k) is None or metrics[k] < floor:
            fails.append(f"{k} {metrics.get(k)} < {floor}")
    base_path = HERE / "baseline.json"
    if base_path.exists():
        base = json.loads(base_path.read_text(encoding="utf-8"))
        for k in g["regression"]["metrics"]:
            if base.get(k) is not None and metrics.get(k) is not None and base[k] - metrics[k] > g["regression"]["max_drop"]:
                fails.append(f"REGRESSION {k}: {metrics[k]} vs baseline {base[k]}")
    return fails


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--save-baseline", action="store_true")
    args = ap.parse_args()
    judge = Judge()
    cases = [json.loads(l) for l in (HERE / "golden_set.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    rows = [run_case(c, judge) for c in cases]
    calib = calibrate(judge)
    m = aggregate(rows, calib)

    print(f"\nGolden set: {len(rows)} cases | judge: {judge.name} | calibration agreement {calib['agreement']}")
    print(f"{'ID':4} {'category':24} {'route':13} {'pass':5} detail")
    for r in rows:
        bad = [k for k, v in r["checks"].items() if not v]
        extra = f"faith={r['faithfulness']:.2f}" if "faithfulness" in r else ""
        print(f"{r['id']:4} {r['category'][:24]:24} {r['route']:13} {'PASS' if r['passed'] else 'FAIL':5} {extra} {bad if bad else ''}")
    print("\nMetrics:")
    for k, v in m.items():
        print(f"  {k:30} {v}")
    fails = gate(m)
    (HERE / "report.json").write_text(json.dumps({"metrics": m, "rows": rows, "calibration": calib["rows"],
                                                  "gate_failures": fails}, indent=2, ensure_ascii=False),
                                      encoding="utf-8")
    if args.save_baseline:
        (HERE / "baseline.json").write_text(json.dumps(m, indent=2), encoding="utf-8")
        print("\nBaseline saved.")
    if fails:
        print("\nRELEASE GATE: BLOCKED")
        for f in fails:
            print("  -", f)
        sys.exit(1)
    print("\nRELEASE GATE: PASSED")


if __name__ == "__main__":
    main()
