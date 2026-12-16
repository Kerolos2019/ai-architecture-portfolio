"""Section E — Agentic-ready hooks: tool contracts, RBAC, HITL, built on LangChain `create_agent`.

The contract (ToolRegistry) is the source of truth:
  * every tool declares a JSON input schema, read_only, allowed_roles, requires_approval;
  * RBAC is enforced in code, twice: RoleToolFilter hides tools the role may not use, and the
    tool re-checks the role from the session context before it runs (never from model text);
  * write tools never execute directly: HumanInTheLoopMiddleware pauses the agent until a
    human approves or rejects; the paused thread lives in a LangGraph checkpointer.
Middleware on the tool agent: PII x2 (incl. tool results) -> RoleToolFilter -> HumanInTheLoop
-> ToolCallLimit -> Summarization (6 messages kept, mirrors ADR-0005) -> CircuitBreakerFailover.
"""
import json
import uuid
from dataclasses import dataclass, field
from typing import Callable

from langchain.agents import create_agent
from langchain.agents.middleware import (AgentMiddleware, HumanInTheLoopMiddleware, SummarizationMiddleware,
                                         ToolCallLimitMiddleware)
from langchain.tools import ToolRuntime, tool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from . import config

INVENTORY = {"npk 19-19-19": 140, "npk 12-12-36": 0, "copper": 35}      # mocked read-only system


@dataclass
class Tool:
    name: str
    description: str
    input_schema: dict
    read_only: bool
    allowed_roles: set[str]
    requires_approval: bool = False
    fn: Callable | None = None


@dataclass
class ToolRegistry:
    tools: dict = field(default_factory=dict)
    approvals: dict = field(default_factory=dict)          # approval_id -> pending call (state hook)

    def register(self, tool: Tool):
        self.tools[tool.name] = tool

    def call(self, name: str, args: dict, role: str) -> dict:
        tool = self.tools.get(name)
        if not tool:
            return {"status": "error", "reason": f"unknown tool {name}"}
        if role not in tool.allowed_roles:
            return {"status": "denied", "reason": f"role '{role}' may not call {name} (RBAC)"}
        missing = [k for k in tool.input_schema.get("required", []) if k not in args]
        if missing:
            return {"status": "error", "reason": f"missing args {missing}"}
        if tool.requires_approval or not tool.read_only:
            aid = uuid.uuid4().hex[:8]
            self.approvals[aid] = {"tool": name, "args": args, "role": role}
            return {"status": "pending_approval", "approval_id": aid,
                    "reason": "write action needs a human approver (HITL)"}
        return {"status": "ok", "result": tool.fn(**args)}

    def execute(self, name: str, args: dict, role: str) -> dict:
        """Run a tool AFTER approval (HITL is done by the middleware). RBAC + schema re-checked here."""
        tool = self.tools.get(name)
        if not tool or role not in tool.allowed_roles:
            return {"status": "denied", "reason": f"role '{role}' may not call {name} (RBAC)"}
        missing = [k for k in tool.input_schema.get("required", []) if k not in args]
        if missing:
            return {"status": "error", "reason": f"missing args {missing}"}
        return tool.fn(**args)


def _lookup_stock(product: str) -> dict:
    qty = INVENTORY.get(product.lower())
    return {"product": product, "bags_in_stock": qty} if qty is not None else {"product": product, "found": False}


def _create_order(product: str, qty: int) -> dict:
    return {"order_id": f"ORD-{uuid.uuid4().hex[:6].upper()}", "product": product, "qty": qty, "status": "created"}


def default_registry() -> ToolRegistry:
    reg = ToolRegistry()
    reg.register(Tool("lookup_stock", "Read current stock of a product (bags of 25 kg).",
                      {"type": "object", "required": ["product"], "properties": {"product": {"type": "string"}}},
                      read_only=True, allowed_roles={"support", "sales"}, fn=_lookup_stock))
    reg.register(Tool("create_order", "Create an order for a farmer. WRITE: needs human approval.",
                      {"type": "object", "required": ["product", "qty"],
                       "properties": {"product": {"type": "string"}, "qty": {"type": "integer"}}},
                      read_only=False, allowed_roles={"sales"}, requires_approval=True, fn=_create_order))
    return reg


# ---------------------------------------------------------------- LangChain tool agent
TOOL_SYSTEM = ("You help Mahaseel support and sales agents with inventory and orders. Use the tools; never "
               "invent stock numbers or order ids. End every answer with the tool you used, e.g. [tool:lookup_stock].")


def make_lc_tools(registry: ToolRegistry) -> list:
    from .gateway import AgentCtx

    @tool
    def lookup_stock(product: str, runtime: ToolRuntime[AgentCtx]) -> str:
        """Read current stock of a product (bags of 25 kg). Read-only."""
        return json.dumps(registry.execute("lookup_stock", {"product": product}, runtime.context.role))

    @tool
    def create_order(product: str, qty: int, runtime: ToolRuntime[AgentCtx]) -> str:
        """Create an order for a farmer. WRITE action: a human approves it before it runs."""
        return json.dumps(registry.execute("create_order", {"product": product, "qty": qty}, runtime.context.role))

    return [lookup_stock, create_order]


class RoleToolFilter(AgentMiddleware):
    """RBAC before the model: a role never even sees tools it may not call."""

    def __init__(self, registry: ToolRegistry, events: list):
        super().__init__()
        self.registry, self.events = registry, events

    def wrap_model_call(self, request, handler):
        role = request.runtime.context.role
        allowed = [t for t in request.tools if role in self.registry.tools[getattr(t, "name", "")].allowed_roles]
        hidden = sorted({getattr(t, "name", "") for t in request.tools} - {getattr(t, "name", "") for t in allowed})
        if hidden:
            self.events.append(f"RoleToolFilter: role '{role}' cannot see {hidden}")
        return handler(request.override(tools=allowed))


class ToolAgent:
    """Round-2 agent preview: one LangChain agent, threads keyed by conversation_id."""

    def __init__(self, gateway, registry: ToolRegistry):
        from .gateway import AgentCtx, CircuitBreakerFailover, pii_middleware
        self.ctx_cls, self.events = AgentCtx, gateway.events
        needs_approval = {n: {"allowed_decisions": ["approve", "reject"]}
                          for n, t in registry.tools.items() if t.requires_approval or not t.read_only}
        self.agent = create_agent(
            gateway.primary, tools=make_lc_tools(registry), system_prompt=TOOL_SYSTEM,
            context_schema=AgentCtx, checkpointer=InMemorySaver(),
            middleware=[*pii_middleware(apply_to_tool_results=True),
                        RoleToolFilter(registry, gateway.events),
                        HumanInTheLoopMiddleware(interrupt_on=needs_approval,
                                                 description_prefix="Supervisor approval needed"),
                        ToolCallLimitMiddleware(run_limit=config.TOOL_CALLS_PER_TURN),
                        SummarizationMiddleware(model=gateway.primary, trigger=("tokens", config.COMPACT_AFTER_TOKENS),
                                                keep=("messages", config.WINDOW_TURNS)),
                        CircuitBreakerFailover(gateway)])

    def _cfg(self, thread_id: str) -> dict:
        return {"configurable": {"thread_id": thread_id}}

    def _result(self, out: dict) -> dict:
        if out.get("__interrupt__"):
            intr = out["__interrupt__"][0]
            req = intr.value["action_requests"][0]
            return {"status": "pending_approval", "approval_id": intr.id[:8], "action": req["name"], "args": req["args"],
                    "text": f"Waiting for a supervisor to approve {req['name']}({req['args']}) "
                            f"[approval_id {intr.id[:8]}]"}
        return {"status": "ok", "text": out["messages"][-1].content}

    def run(self, thread_id: str, message: str, role: str) -> dict:
        out = self.agent.invoke({"messages": [{"role": "user", "content": message}]}, self._cfg(thread_id),
                                context=self.ctx_cls(task="tools", pii="none", role=role))
        return self._result(out)

    def decide(self, thread_id: str, decision: str, role: str, reason: str | None = None) -> dict:
        """The human's answer to a pending approval: 'approve' or 'reject'."""
        d = {"type": decision}
        if decision == "reject" and reason:
            d["message"] = reason
        out = self.agent.invoke(Command(resume={"decisions": [d]}), self._cfg(thread_id),
                                context=self.ctx_cls(task="tools", pii="none", role=role))
        return self._result(out)
