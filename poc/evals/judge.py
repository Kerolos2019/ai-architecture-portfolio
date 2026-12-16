"""LLM-as-a-Judge with the two guardrails from Session 6:
  1. The judge model DIFFERS from the generator (different family: OpenAI generates, Qwen judges),
     so the model is not marking its own homework.
  2. It is CALIBRATED: before its scores are trusted, agreement with human labels is measured.
Bias controls: fixed rubric, reason-before-score, structured JSON output, temperature 0,
reference answer supplied, answer length not rewarded.
"""
import json
import re
from pathlib import Path

from mangawy_poc import config
from mangawy_poc.gateway import MockChatModel

RUBRIC = """You are an impartial evaluator. Score the ANSWER using ONLY the CONTEXT chunks.
Faithfulness 1-5: 5 = every claim and number is supported by the context; 1 = invented or contradicted.
Relevance 1-5: 5 = fully answers the QUESTION as the REFERENCE does; 1 = off-topic.
Do not reward length or style. First write one sentence of reasoning, then the scores.
Return JSON only: {"reasoning": str, "faithfulness": int, "relevance": int}"""


KEYS = {"groq": "GROQ_API_KEY", "openai": "OPENAI_API_KEY"}


class Judge:
    """Any LangChain chat model via init_chat_model("provider:model"); offline -> MockChatModel."""

    def __init__(self):
        provider = config.JUDGE_MODEL.split(":", 1)[0]
        self.model, self.name = MockChatModel(name="mock-judge (offline)"), "mock-judge (offline)"
        if getattr(config, KEYS.get(provider, ""), ""):
            try:
                from langchain.chat_models import init_chat_model
                self.model = init_chat_model(config.JUDGE_MODEL, temperature=0)
                self.name = config.JUDGE_MODEL
            except Exception as e:                       # e.g. langchain-groq not installed
                print(f"[judge] {config.JUDGE_MODEL} unavailable ({e}); using the offline mock judge")
        if provider == "openai" and config.OPENAI_API_KEY:
            print("[judge] WARNING: judge and generator are both OpenAI models -> self-preference bias risk")

    def score(self, question: str, answer: str, chunks: list[dict], reference: str = "") -> dict:
        payload = {"task": "judge", "question": question, "answer": answer, "chunks": chunks, "reference": reference}
        msgs = [{"role": "system", "content": RUBRIC}, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
        content = self.model.invoke(msgs).content
        raw = re.sub(r"<think>.*?</think>", "", content if isinstance(content, str) else str(content), flags=re.S)
        try:
            return json.loads(raw[raw.index("{"): raw.rindex("}") + 1])
        except ValueError:
            return {"reasoning": "unparseable judge output", "faithfulness": 1, "relevance": 1}


def calibrate(judge: Judge) -> dict:
    """Agreement with human labels: share of items where |judge - human| <= 1."""
    items = json.loads((Path(__file__).parent / "human_labels.json").read_text(encoding="utf-8"))["items"]
    agree = 0
    rows = []
    for it in items:
        s = judge.score(it["question"], it["answer"], it["chunks"], it.get("reference", ""))
        ok = abs(round(s["faithfulness"]) - it["human_faithfulness"]) <= 1
        agree += ok
        rows.append((it["id"], it["human_faithfulness"], s["faithfulness"], ok))
    return {"agreement": round(agree / len(items), 2), "rows": rows}
