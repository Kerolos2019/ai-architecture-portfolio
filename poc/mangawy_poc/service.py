"""Query (RAG) Service — Path B, steps Q1..Q8 (same names as the C2/C3 diagrams).

Q1 intent gate -> Q2 input safeguard -> Q3 context builder -> Q4 query embedding
-> Q5 hybrid retrieval (dense + BM25, RRF, acl filter) -> Q6 reranker
-> Q7 LLM Gateway -> Q8 output safeguard -> save turn + trace.
Fallbacks: Vector DB down -> token-free FAQ; LLM down -> extractive excerpts.
"""
import json
import time
from pathlib import Path

from . import config, gate, safeguards
from .chatdb import ChatDB, tokens
from .context import build
from .embedding import EmbeddingService, normalise
from .gateway import Gateway, LLMUnavailable
from .reranker import rerank
from .sparse import BM25, rrf
from .tools import ToolAgent, default_registry
from .vectorstore import VectorDBUnavailable, open_store

DATA = Path(__file__).resolve().parent.parent / "data"
ROLE_ACL = {"support": {"public"}, "sales": {"public"}, "contracts_team": {"public", "contracts_team"}}


class QueryService:
    def __init__(self, store_dir: Path = DATA / "store", chat_db: str = ":memory:", gateway: Gateway | None = None):
        self.emb = EmbeddingService()
        if not (store_dir / f"vectors-{self.emb.slug}.json").exists():  # first run: build the index
            from . import ingest
            ingest.run(store_dir)
        self.vdb = open_store(store_dir, self.emb)                      # local JSON or Pinecone
        self.vdb.check_model(self.emb.model_id, self.emb.dim)        # refuse to start on a mismatch
        self.bm25 = BM25([{k: v for k, v in p.items() if k != "vector"} for p in self.vdb.points])
        self.chat = ChatDB(chat_db)
        self.gw = gateway or Gateway.from_config()
        self.tools = default_registry()
        self.tool_agent = ToolAgent(self.gw, self.tools)                 # LangChain agent: RBAC + HITL
        self.faq = json.loads((DATA / "faq.json").read_text(encoding="utf-8"))["faqs"]
        self.trace_path = store_dir / "traces.jsonl"

    # ------------------------------------------------------------------ helpers
    def _retrieve(self, query: str, role: str) -> list[dict]:
        acl = ROLE_ACL.get(role, {"public"})
        dense = self.vdb.search(self.emb.embed(query), config.TOP_K, acl)              # Q4 + Q5 dense
        sparse = [d for d in self.bm25.search(query, config.TOP_K) if d["acl"] in acl]   # Q5 sparse
        dense_score = {d["chunk_id"]: d["score"] for d in dense}
        fused = rrf(dense, sparse)[: config.TOP_K]
        for f in fused:
            f["score"] = dense_score.get(f["chunk_id"], 0.0)
        self._last_fused = [f["chunk_id"] for f in fused]                                # for rerank-uplift evals
        return rerank(query, fused, config.RERANK_TOP_N)                                 # Q6

    def _faq(self, query: str) -> str | None:
        t = normalise(query)
        for f in self.faq:
            if all(k in t for k in f["keywords"]):
                return f["answer"]
        return None

    def _summarise(self, summary, old_turns, slots):
        msg = [{"role": "user", "content": json.dumps({"summary": summary, "turns": old_turns, "slots": slots})}]
        try:
            return self.gw.generate("summarise", msg, pii="none")
        except LLMUnavailable:
            return summary

    # ------------------------------------------------------------------ main entry
    def answer(self, conversation_id: str, message: str, role: str = "support", agent_id: str = "agent-1") -> dict:
        t0, calls0 = time.time(), self.gw.calls
        tr = {"conversation_id": conversation_id, "role": role, "steps": []}
        step = tr["steps"].append
        self.chat.ensure(conversation_id, agent_id, role)

        # Q1 intent gate
        intent, conf, template = gate.route(message)
        step(f"Q1 gate: intent={intent} conf={conf}")
        # Q2 input safeguard (runs before anything is stored or sent to an LLM)
        sg = safeguards.check_input(message)
        step(f"Q2 input safeguard: allowed={sg['allowed']} pii_masked={sg['pii']}")
        self.chat.add_turn(conversation_id, "agent", sg["masked"])
        if not sg["allowed"]:
            return self._finish(tr, conversation_id, "blocked", "I can't help with that request.", [], t0, calls0,
                                reason=sg["reason"])
        if template:
            return self._finish(tr, conversation_id, intent, template, [], t0, calls0)

        # Tool route (Section E): LangChain agent with RoleToolFilter + HumanInTheLoop middleware
        if intent == "tool":
            res = self.tool_agent.run(conversation_id, sg["masked"], role)
            step(f"tool agent (LangChain create_agent): status={res['status']}")
            for e in self.gw.events:
                step(e)
            self.gw.events.clear()
            route = "pending_approval" if res["status"] == "pending_approval" else "tool"
            return self._finish(tr, conversation_id, route, res["text"], [], t0, calls0)

        # Q3 context builder
        hist = self.chat.history(conversation_id)
        conv = self.chat.conv(conversation_id)
        last = self.chat.db.execute("SELECT standalone_query FROM turns WHERE conversation_id=? AND speaker='bot' "
                                    "AND standalone_query!='' ORDER BY turn_no DESC LIMIT 1", (conversation_id,)).fetchone()
        ctx = build(sg["masked"], hist, conv["pending"], last[0] if last else None)
        self.chat.set_slots(conversation_id, ctx["slots"])
        step(f"Q3 context: relation={ctx['relation']} conf={ctx['confidence']} history_tokens={hist['tokens']}")
        if ctx["action"] == "clarify":
            self.chat.set_pending(conversation_id, {k: ctx[k] for k in ("slot", "options", "question")})
            return self._finish(tr, conversation_id, "clarify", ctx["prompt"], [], t0, calls0)
        self.chat.set_pending(conversation_id, None)
        queries = ctx["queries"]
        step(f"Q3 standalone queries: {queries}")

        # Vector DB health check -> token-free rule-based fallback
        if not self.vdb.health():
            faq = self._faq(" ".join(queries))
            step("Vector DB DOWN -> rule-based fallback (0 LLM tokens)")
            text = faq or "Knowledge search is temporarily down — your question is logged and an agronomist will reply."
            return self._finish(tr, conversation_id, "fallback_vdb", text, [], t0, calls0, queries=queries)

        # Q4-Q6 retrieval per (sub-)query
        per_query, chunks, fused_lists = [], [], []
        for q in queries:
            top = self._retrieve(q, role)
            fused_lists.append(self._last_fused)
            per_query.append((q, top))
            for c in top:
                if c["chunk_id"] not in {x["chunk_id"] for x in chunks}:
                    chunks.append(c)
            step(f"Q5-Q6 '{q}': top={[(c['chunk_id'], c['rerank']) for c in top[:3]]}")
        best = max((c["rerank"] for c in chunks), default=0.0)
        if best < config.MIN_RERANK_SCORE:
            step(f"best rerank {best} < {config.MIN_RERANK_SCORE} -> I don't know")
            return self._finish(tr, conversation_id, "refusal", safeguards.FALLBACK, [], t0, calls0, queries=queries)

        # Q7 LLM generation through the Gateway (one call per sub-query for compound questions)
        pii = "redacted" if any(c.get("contains_pii") == "redacted" for c in chunks) else "none"
        parts, used = [], []
        for i, (q, top) in enumerate(per_query, start=1):
            top = [c for c in top if c["rerank"] >= config.MIN_RERANK_SCORE] or top[:1]
            msgs = [{"role": "system", "content": "Answer ONLY from the reference chunks. Cite every claim as "
                                                  "[chunk_id]. If the chunks do not answer, say \"I don't know\"."},
                    {"role": "user", "content": json.dumps({"question": q, "chunks": [
                        {"chunk_id": c["chunk_id"], "text": c["text"]} for c in top],
                        "wrapped": safeguards.wrap_chunks(top)})}]
            try:
                out = self.gw.generate("answer", msgs, pii=pii)
                route = "rag"
            except LLMUnavailable:
                out = " ".join(f"{c['text'][:220]} [{c['chunk_id']}]" for c in top[:3])   # extractive fallback
                route = "fallback_llm"
                step("LLM unavailable and failover not allowed -> extractive excerpts (0 tokens)")
            parts.append(f"{i}) {out}" if len(per_query) > 1 else out)
            used += top
        for e in self.gw.events:
            step(e)
        self.gw.events.clear()
        answer = " ".join(parts)

        # Q8 output safeguard
        if route == "rag":
            chk = safeguards.check_output(answer, used)
            step(f"Q8 output safeguard: ok={chk['ok']} {chk['reason'] or ''}".strip())
            answer, cited = chk["answer"], chk["cited"]
            if not chk["ok"]:
                route = "refusal"
        else:
            cited = [c["chunk_id"] for c in used[:3]]
        tr["fused"] = fused_lists
        tr["reranked"] = [[c["chunk_id"] for c in top] for _, top in per_query]
        tr["context_chunks"] = [{"chunk_id": c["chunk_id"], "text": c["text"]} for c in used]
        return self._finish(tr, conversation_id, route, answer, cited, t0, calls0, queries=queries,
                            retrieved=[c["chunk_id"] for c in chunks])

    def decide(self, conversation_id: str, decision: str, role: str = "sales", reason: str | None = None) -> dict:
        """A supervisor approves or rejects the pending tool call of this conversation (HITL resume)."""
        t0, calls0 = time.time(), self.gw.calls
        tr = {"conversation_id": conversation_id, "role": role,
              "steps": [f"HITL decision: {decision} -> agent resumes from the checkpoint"]}
        res = self.tool_agent.decide(conversation_id, decision, role, reason)
        return self._finish(tr, conversation_id, "tool", res["text"], [], t0, calls0)

    def _finish(self, tr, cid, route, text, cited, t0, calls0, queries=None, retrieved=None, reason=None):
        self.chat.add_turn(cid, "bot", text, (queries or [""])[0], cited)
        compacted = self.chat.maybe_compact(cid, self._summarise)
        if compacted:
            tr["steps"].append("history compacted into running summary (async in production)")
        tr.update({"route": route, "answer": text, "citations": cited, "queries": queries or [],
                   "retrieved": retrieved or [], "llm_calls": self.gw.calls - calls0,
                   "latency_ms": round((time.time() - t0) * 1000, 1), "reason": reason,
                   "answer_tokens": tokens(text)})
        try:
            self.trace_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.trace_path, "a", encoding="utf-8") as f:
                f.write(json.dumps({k: tr[k] for k in tr if k not in ("steps", "context_chunks")}) + "\n")
        except OSError:
            pass
        return tr
