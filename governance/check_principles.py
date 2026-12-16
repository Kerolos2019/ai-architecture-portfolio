"""CI guardrail: fail the build if architecture.json breaks principles P1, P3, P4, P5.

Run:  python governance/check_principles.py [path/to/architecture.json]
Exit 0 = passes, 1 = blocked.  P2 (agronomists in the loop) is checked via approved_only + escalation.
"""
import json, sys
from pathlib import Path


def check(arch):
    v = []
    for name, s in arch["services"].items():
        if s.get("gives_advice"):
            steps = s.get("steps", [])
            for need in ("retrieve", "rerank_threshold", "safeguard_out"):
                if need not in steps:
                    v.append(f"P1 Grounded or silent: {name} gives advice without '{need}'")
            if not s.get("escalation"):
                v.append(f"P2 Agronomists in the loop: {name} has no escalation path")
        if not s.get("traced"):
            v.append(f"P4 Measured: {name} emits no traces/cost")
    for f in arch["flows"]:
        tag = f"{f['from']} -> {f['to']}"
        if "pii" not in f:
            v.append(f"P3 Data protected: {tag} has no PII declaration")
        if f.get("in_country") is False and f.get("pii") != "none":
            v.append(f"P3 Data protected: {tag} leaves Egypt with pii={f.get('pii')}")
        if f["to"] == "qdrant" and f["from"] not in arch["knowledge_writers"]:
            v.append(f"P2 Agronomists in the loop: {f['from']} writes the knowledge store")
        if f["to"] == "qdrant" and not f.get("approved_only"):
            v.append(f"P2 Agronomists in the loop: {tag} writes unapproved content")
        if f["to"] in arch["billable_vendors"] and f["from"] == "query_service" and not f.get("via_adapter"):
            v.append(f"P5 Adapter: {tag} calls a vendor directly, not via an adapter")
        if f["to"] in ("llm_gateway", "erp_inventory") and not f.get("via_adapter"):
            v.append(f"P5 Adapter: {tag} bypasses the adapter")
    return v


def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("architecture.json")
    violations = check(json.loads(path.read_text(encoding="utf-8")))
    for x in violations:
        print("FAIL", x)
    if violations:
        print(f"BLOCKED: {len(violations)} violation(s) of principles P1-P5")
        sys.exit(1)
    print("PASS: architecture.json satisfies principles P1-P5")


if __name__ == "__main__":
    main()
