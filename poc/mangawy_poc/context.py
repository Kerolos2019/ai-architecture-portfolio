"""Q3 — Context builder: slots, standalone-query synthesis, compound split, conflict handling.

Production calls a small LLM through the Gateway for the rewrite (~300 ms, skipped when the
message is already self-contained). The PoC uses deterministic rules with the same contract:
    build(message, history, pending) -> {"action": "answer"|"clarify", "queries": [...], ...}
"""
import re

from . import config
from .embedding import normalise

SLOT_VALUES = {
    "crop": ["tomato", "cucumber"],
    "system": ["greenhouse", "open-field"],
    "product": ["npk 19-19-19", "npk 12-12-36", "copper"],
}
CORRECTION = re.compile(r"\b(no,? i meant|actually|instead|not .* but)\b|لا قصدي")
COMPARE = re.compile(r"\b(compare|difference|versus|vs\.?|both)\b")
FOLLOW_UP = re.compile(r"^(and|what about|how about)\s+(for\s+)?")
SPLIT = re.compile(r"\s+and\s+(?=(how|when|what|which|is|does|can|should)\b)")


def extract_slots(text: str) -> dict:
    t = normalise(text)
    found = {}
    for slot, values in SLOT_VALUES.items():
        for v in values:
            if v in t or v.replace("-", " ") in t:
                found.setdefault(slot, v)
    return found


def _fill(query: str, slots: dict) -> str:
    """Prefix missing slot values so the query stands alone."""
    t = normalise(query)
    missing = [slots[s] for s in ("system", "crop", "product") if s in slots and slots[s] not in t]
    return f"{' '.join(missing)}: {query}" if missing else query


def build(message: str, history: dict, pending: dict | None, last_query: str | None) -> dict:
    slots = dict(history.get("slots", {}))
    t = normalise(message).strip(" ?.!")
    new = extract_slots(message)

    # 1. The agent is answering our clarification question.
    if pending:
        for v in pending["options"]:
            if v in t:
                slots[pending["slot"]] = v
                q = re.sub("|".join(map(re.escape, pending["options"])), v, normalise(pending["question"]))
                q = FOLLOW_UP.sub("", q).strip(" ,")
                return {"action": "answer", "queries": [_fill(q, slots)], "slots": slots,
                        "relation": "clarified", "confidence": 1.0, "rewritten": True}

    changed = {s: v for s, v in new.items() if s in slots and slots[s] != v}

    # 2. Explicit comparison -> compound query, one sub-query per value.
    if COMPARE.search(t) and len([v for v in SLOT_VALUES["system"] + SLOT_VALUES["crop"] if v in t]) >= 2:
        slot = "system" if sum(v in t for v in SLOT_VALUES["system"]) >= 2 else "crop"
        vals = [v for v in SLOT_VALUES[slot] if v in t]
        base = {k: v for k, v in slots.items() if k != slot}
        return {"action": "answer", "queries": [_fill(f"{v} {slots.get('crop', '')} fertilization".strip(), base)
                                                for v in vals],
                "slots": slots, "relation": "compare", "confidence": 0.92, "rewritten": True}

    # 3. Explicit correction -> latest wins.
    if changed and CORRECTION.search(t):
        slots.update(new)
        base = last_query or message
        for s, v in changed.items():
            base = re.sub(re.escape(history["slots"][s]), v, normalise(base))
        return {"action": "answer", "queries": [_fill(base, slots)], "slots": slots,
                "relation": "switch", "confidence": 0.95, "rewritten": True}

    if changed:
        rest = FOLLOW_UP.sub("", t)
        for v in changed.values():
            rest = rest.replace(v, "")
        rest = rest.strip(" ,?.")
        # 4a. Elliptical follow-up ("and for cucumber?") -> same question, new value.
        if FOLLOW_UP.match(t) and not rest and last_query:
            slots.update(new)
            q = normalise(last_query)
            for s, v in changed.items():
                q = q.replace(history["slots"][s], v)
            # A farming system ("open-field", "greenhouse") belongs to the OLD crop's guide section.
            # Carrying it over ("open-field cucumber") pulls the old crop's chunk to the top, so drop it.
            if "crop" in changed and "system" not in new and slots.get("system"):
                q = re.sub(r"\s*\b" + re.escape(slots.pop("system")) + r"\b", "", q)
            return {"action": "answer", "queries": [q], "slots": slots,
                    "relation": "switch", "confidence": 0.9, "rewritten": True}
        # 4b. A continuation ("And for open-field, how many doses?") that silently changes a slot
        #     -> ambiguous -> ask, don't guess. A complete new question that names its own value
        #     ("Is copper fungicide safe for mango trees?") is simply a new topic: no question back.
        conf = 0.55
        if FOLLOW_UP.match(t) and conf < config.CLARIFY_CONFIDENCE:
            s, v = next(iter(changed.items()))
            old = slots[s]
            noun = slots.get("crop", "")
            return {"action": "clarify", "slot": s, "options": [old, v], "question": message,
                    "prompt": f"Do you mean {old} or {v} {noun}?".replace("  ", " "),
                    "slots": slots, "relation": "ambiguous", "confidence": conf}

    slots.update(new)

    # 5. Compound question -> split into <= 3 sub-queries that inherit the slots.
    parts = [p for p in SPLIT.split(message) if p and not re.fullmatch(r"how|when|what|which|is|does|can|should", p)]
    if len(parts) > 1:
        subs = [parts[0]] + [_fill(p, slots) for p in parts[1:3]]
        return {"action": "answer", "queries": subs, "slots": slots,
                "relation": "compound", "confidence": 0.9, "rewritten": True}

    # 6. Self-contained -> no rewrite needed (saves the ~300 ms LLM call). Otherwise fill slots.
    self_contained = bool(new) or len(t.split()) > 6 or not slots
    q = message if self_contained else _fill(message, slots)
    return {"action": "answer", "queries": [q], "slots": slots, "relation": "same",
            "confidence": 0.95, "rewritten": not self_contained}
