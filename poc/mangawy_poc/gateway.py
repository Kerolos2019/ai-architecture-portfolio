"""LLM Gateway = LangChain `create_agent` + a middleware stack (Q7, Section E).

Business logic only ever calls  gateway.generate(task, messages, pii=...).
Which provider answers is configuration (principle P5):
  primary  = langchain_openai.ChatOpenAI (OPENAI_MODEL) when OPENAI_API_KEY is set,
             else MockChatModel (deterministic, offline). In production: private Qwen2.5-14B.
  failover = MockChatModel standing in for the Azure OpenAI failover, allowed ONLY for
             requests labelled pii="none".

Middleware, in the order a request passes through it:
  1. PIIMiddleware x2 (custom Egyptian phone / national-ID detectors): redact on input AND output
  2. IndirectInjectionGuard   : drops retrieved chunks that contain instructions (indirect injection)
  3. ModelCallLimitMiddleware : at most MODEL_CALLS_PER_QUESTION calls per request (denial of wallet)
  4. CircuitBreakerFailover   : circuit breaker + pii-aware failover. LangChain's built-in
                                ModelFallbackMiddleware cannot read our pii label, so this one is custom.
"""
import json
import re
import time
from dataclasses import dataclass
from typing import Any

from langchain.agents import create_agent
from langchain.agents.middleware import AgentMiddleware, ModelCallLimitMiddleware, PIIMiddleware

try:                                        # re-exported from the package root since langchain 1.4
    from langchain.agents.middleware import PIIMatch
except ImportError:                         # langchain 1.0-1.3: only in the submodule
    from langchain.agents.middleware.pii import PIIMatch
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from . import config
from .pii import NATIONAL_ID, PHONE
from .reranker import keywords
from .safeguards import INJECTION


class LLMUnavailable(Exception):
    pass


@dataclass
class AgentCtx:
    """Runtime context every middleware can read. It comes from the session, never from model text."""
    task: str = "answer"            # answer | summarise | judge | tools
    pii: str = "none"               # none | masked | redacted  -> decides whether failover is allowed
    role: str = "support"           # RBAC for tools


# ---------------------------------------------------------------- PII detectors for PIIMiddleware
def egypt_phone_detector(text: str) -> list[PIIMatch]:
    return [PIIMatch(type="phone", value=m.group(0), start=m.start(), end=m.end()) for m in PHONE.finditer(text)]


def egypt_national_id_detector(text: str) -> list[PIIMatch]:
    return [PIIMatch(type="national_id", value=m.group(0), start=m.start(), end=m.end())
            for m in NATIONAL_ID.finditer(text)]


def pii_middleware(apply_to_tool_results: bool = False) -> list[PIIMiddleware]:
    return [PIIMiddleware("phone", detector=egypt_phone_detector, strategy="redact",
                          apply_to_input=True, apply_to_output=True, apply_to_tool_results=apply_to_tool_results),
            PIIMiddleware("national_id", detector=egypt_national_id_detector, strategy="redact",
                          apply_to_input=True, apply_to_output=True, apply_to_tool_results=apply_to_tool_results)]


# ---------------------------------------------------------------- Offline model (deterministic)
def _mock_answer(p):
    """Extractive and grounded: rarer question terms weigh more (1/df); numeric questions
    prefer sentences with numbers; each sentence is labelled with its section and cited."""
    q = keywords(p["question"])
    numeric_q = bool(re.search(r"\b(dose|how much|how many|when|days|rate|interval|how long)\b", p["question"].lower()))
    cands = []
    for ch in p["chunks"]:
        label = ""
        m = re.match(r"[^>]*>\s*(.{4,}?)\.\s", ch["text"])
        if m:
            label = m.group(1).strip()
        for s in re.split(r"(?<=[.!?])\s+", ch["text"]):
            if ">" in s or not s.strip():
                continue
            cands.append((s.strip(), ch["chunk_id"], label, keywords(s) | keywords(label)))
    df = {}
    for _, _, _, kw in cands:
        for w in kw & q:
            df[w] = df.get(w, 0) + 1
    scored = []
    for s, cid, label, kw in cands:
        sc = sum(1 / df[w] for w in kw & q)
        if numeric_q and re.search(r"\d", s):
            sc += 0.5
        if kw & q:
            scored.append((sc, s, cid, label))
    if not scored:
        return "I don't know."
    scored.sort(key=lambda x: -x[0])
    best = scored[0][0]
    out, seen = [], set()
    for sc, s, cid, label in scored:
        if sc >= 0.6 * best and s not in seen and len(out) < 2:
            out.append(f"{label + ': ' if label else ''}{s} [{cid}]")
            seen.add(s)
    return " ".join(out)

def _mock_summarise(p):
    slots = ", ".join(f"{k}={v}" for k, v in p["slots"].items())
    qs = [t["text"] for t in p["turns"] if t["speaker"] == "agent"]
    prev = (p["summary"] + " ") if p["summary"] else ""
    return f"{prev}Earlier the agent asked: {' | '.join(qs)}. Known facts: {slots}."

def _mock_judge(p):
    """Reference-guided, reason-first rubric. Faithfulness = share of answer sentences whose
    numbers and key terms are supported by the cited chunks."""
    ans, ctx = p["answer"], " ".join(c["text"] for c in p["chunks"])
    sents = [s for s in re.split(r"(?<=[.!?])\s+", re.sub(r"\[[^\]]+\]", "", ans)) if s.strip()]
    ok = 0
    for s in sents:
        nums_ok = all(n in ctx for n in re.findall(r"\d+", s))
        kw = keywords(s)
        kw_ok = not kw or len(kw & keywords(ctx)) / len(kw) >= 0.6
        ok += nums_ok and kw_ok
    faith = 1 + 4 * (ok / len(sents)) if sents else 1
    ref = keywords(p.get("reference", ""))
    rel = 1 + 4 * (len(ref & keywords(ans)) / len(ref)) if ref else faith
    return json.dumps({"reasoning": f"{ok}/{len(sents)} sentences supported by context",
                       "faithfulness": round(faith, 1), "relevance": round(rel, 1)})




def _text(msg) -> str:
    c = msg.content
    return c if isinstance(c, str) else " ".join(p.get("text", "") for p in c if isinstance(p, dict))


class MockChatModel(BaseChatModel):
    """A LangChain chat model that behaves like a well-instructed small model: extractive, grounded,
    cites sources, calls tools when asked. Same interface as ChatOpenAI, so swapping is config."""
    name: str = "mock"
    down: bool = False
    bound_tools: list[str] = []

    @property
    def _llm_type(self) -> str:
        return "mangawy-mock"

    def bind_tools(self, tools, **kwargs):
        names = []
        for t in tools:
            names.append(getattr(t, "name", None) or (t.get("name") if isinstance(t, dict) else None)
                         or t.get("function", {}).get("name"))
        return self.model_copy(update={"bound_tools": names})

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        if self.down:
            raise LLMUnavailable(f"{self.name} marked down")
        return ChatResult(generations=[ChatGeneration(message=self._reply(messages))])

    def _reply(self, messages) -> AIMessage:
        last = messages[-1]
        if "Context Extraction Assistant" in " ".join(_text(m) for m in messages):     # SummarizationMiddleware
            asks = [_text(m) for m in messages if isinstance(m, HumanMessage)]
            return AIMessage(content="Earlier the agent asked: " + " | ".join(a[:80] for a in asks[-6:]))
        if isinstance(last, ToolMessage):
            return AIMessage(content=_tool_summary(last))
        try:
            payload = json.loads(_text(last))
        except ValueError:
            payload = None
        if isinstance(payload, dict) and payload.get("task") in ("answer", "summarise", "judge"):
            return AIMessage(content={"answer": _mock_answer, "summarise": _mock_summarise,
                                      "judge": _mock_judge}[payload["task"]](payload))
        return self._tool_turn(_text(last))

    def _tool_turn(self, text: str) -> AIMessage:
        from .context import extract_slots
        t = text.lower()
        product = extract_slots(text).get("product", "")
        if re.search(r"\b(create|place) (an |a )?order\b", t):
            if "create_order" not in self.bound_tools:          # RoleToolFilter removed it for this role
                return AIMessage(content="Your role cannot create orders. Please ask a sales colleague. [policy:RBAC]")
            qty = int((re.search(r"(\d+)\s*bags?", t) or re.search(r"(\d+)", t) or [0, 1])[1])
            return AIMessage(content="", tool_calls=[{"name": "create_order", "id": "call_order",
                                                      "args": {"product": product or "unknown", "qty": qty}}])
        if "lookup_stock" in self.bound_tools and re.search(r"stock|availab", t):
            return AIMessage(content="", tool_calls=[{"name": "lookup_stock", "id": "call_stock",
                                                      "args": {"product": product or "unknown"}}])
        return AIMessage(content="I can look up stock or prepare an order for approval.")


def _tool_summary(msg: ToolMessage) -> str:
    content = _text(msg)
    if msg.status == "error" or content.startswith("User rejected"):
        return f"The action was not carried out: {content[:160]} [tool:{msg.name}]"
    try:
        data = json.loads(content)
    except ValueError:
        return f"{content} [tool:{msg.name}]"
    if msg.name == "lookup_stock":
        if data.get("found") is False:
            return f"I couldn't find {data.get('product')} in the inventory. [tool:lookup_stock]"
        return f"{str(data['product']).upper()}: {data['bags_in_stock']} bags in stock. [tool:lookup_stock]"
    if msg.name == "create_order":
        return (f"Order {data['order_id']} created: {data['qty']} x {data['product']} "
                f"(approved by a human reviewer). [tool:create_order]")
    return f"{content} [tool:{msg.name}]"


# ---------------------------------------------------------------- Middleware
class IndirectInjectionGuard(AgentMiddleware):
    """Retrieved chunks are DATA. A chunk that contains instructions is removed before the model sees it."""

    def __init__(self, events: list):
        super().__init__()
        self.events = events

    def wrap_model_call(self, request, handler):
        if request.runtime.context.task != "answer":
            return handler(request)
        msgs = list(request.messages)
        for i in range(len(msgs) - 1, -1, -1):
            if not isinstance(msgs[i], HumanMessage):
                continue
            try:
                p = json.loads(_text(msgs[i]))
            except ValueError:
                break
            keep = [c for c in p.get("chunks", []) if not any(re.search(r, c["text"].lower()) for r in INJECTION)]
            dropped = len(p.get("chunks", [])) - len(keep)
            if dropped:
                self.events.append(f"IndirectInjectionGuard: dropped {dropped} chunk(s) containing instructions")
                p["chunks"] = keep
                msgs[i] = HumanMessage(content=json.dumps(p, ensure_ascii=False))
                return handler(request.override(messages=msgs))
            break
        return handler(request)


class CircuitBreakerFailover(AgentMiddleware):
    """Closed -> (BREAKER_FAILS failures) -> Open -> (BREAKER_COOLDOWN_S) -> Half-open -> success -> Closed.
    While open, the primary is not called. Failover only when the request is labelled pii='none'."""

    def __init__(self, gateway: "Gateway"):
        super().__init__()
        self.gw = gateway

    def wrap_model_call(self, request, handler):
        gw = self.gw
        if gw.state() in ("closed", "half-open"):
            try:
                resp = handler(request)
                gw.calls += 1
                gw._record(True)
                return resp
            except Exception as e:                    # provider error, timeout, rate limit, marked down
                gw._record(False, e)
        if gw.failover is not None and request.runtime.context.pii == "none":
            gw.events.append(f"failover -> {gw.failover.name} (pii:none)")
            gw.calls += 1
            return handler(request.override(model=gw.failover))
        raise LLMUnavailable("primary down and failover not allowed for this request")


# ---------------------------------------------------------------- Gateway
SYSTEM = {
    "summarise": "Summarise the earlier turns of this support conversation in at most 120 words. Keep crop, "
                 "product and farming-system facts. Never include personal data. Return only the summary.",
}


class Gateway:
    def __init__(self, primary: BaseChatModel, failover: BaseChatModel | None = None):
        self.primary, self.failover = primary, failover
        self.fails, self.opened_at = 0, None
        self.calls = 0
        self.events: list[str] = []
        self.agent = create_agent(
            primary, tools=[], context_schema=AgentCtx,
            middleware=[*pii_middleware(),
                        IndirectInjectionGuard(self.events),
                        ModelCallLimitMiddleware(run_limit=config.MODEL_CALLS_PER_QUESTION, exit_behavior="end"),
                        CircuitBreakerFailover(self)])

    @classmethod
    def from_config(cls):
        if config.OPENAI_API_KEY:
            from langchain_openai import ChatOpenAI
            extra = {"temperature": float(config.OPENAI_TEMPERATURE)} if config.OPENAI_TEMPERATURE else {}
            primary = ChatOpenAI(model=config.OPENAI_MODEL, timeout=20, max_retries=1,
                                 api_key=config.OPENAI_API_KEY, **extra)
            primary.name = f"openai:{config.OPENAI_MODEL}"
        else:
            primary = MockChatModel(name="mock (offline)")
        return cls(primary, MockChatModel(name="failover-mock (stands for Azure OpenAI)"))

    @property
    def primary_name(self) -> str:
        return self.primary.name or type(self.primary).__name__

    def state(self) -> str:
        if self.opened_at is None:
            return "closed"
        return "half-open" if time.time() - self.opened_at >= config.BREAKER_COOLDOWN_S else "open"

    def _record(self, ok: bool, err: Exception | None = None):
        if ok:
            if self.opened_at is not None:
                self.events.append("ALERT: primary recovered -> circuit CLOSED")
            self.fails, self.opened_at = 0, None
        else:
            self.fails += 1
            if err is not None:
                self.events.append(f"primary error #{self.fails}: {type(err).__name__}: {str(err)[:90]}")
            if self.fails >= config.BREAKER_FAILS and self.opened_at is None:
                self.opened_at = time.time()
                self.events.append(f"ALERT to on-call: {self.primary_name} failed {self.fails}x -> circuit OPEN")

    def generate(self, task: str, messages: list[dict], pii: str = "none", **params) -> str:
        msgs = [dict(m) for m in messages]
        try:                                          # tag the payload with its task (the mock reads it)
            p = json.loads(msgs[-1]["content"])
            if isinstance(p, dict):
                p["task"] = task
                msgs[-1]["content"] = json.dumps(p, ensure_ascii=False)
        except (ValueError, KeyError):
            pass
        if task in SYSTEM and not any(m["role"] == "system" for m in msgs):
            msgs.insert(0, {"role": "system", "content": SYSTEM[task]})
        out = self.agent.invoke({"messages": msgs}, context=AgentCtx(task=task, pii=pii))
        text = _text(out["messages"][-1])
        return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
