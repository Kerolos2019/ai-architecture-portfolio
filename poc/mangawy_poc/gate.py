"""Q1 — Query parsing + intent gate.

Rules first (free), then a tiny keyword classifier. It only short-circuits when it is
at least GATE_CONFIDENCE sure; when unsure it sends the message to RAG, because
answering a real question with "good morning" is the costly mistake.
Routes: small_talk | off_topic | tool (read-only lookup) | rag
"""
import re

from . import config
from .embedding import normalise

GREETINGS = {"hi", "hello", "good morning", "good evening", "صباح الخير", "مساء الخير", "السلام عليكم", "اهلا"}
THANKS = {"thanks", "thank you", "شكرا", "تمام", "ok", "okay"}
OFF_TOPIC = {"match", "football", "weather", "movie", "ماتش", "الكورة"}
DOMAIN = {"npk", "dose", "fertil", "tomato", "cucumber", "spray", "fungicide", "copper", "harvest", "irrigat",
          "clause", "contract", "payment", "cancel", "seed", "blight", "whitefly", "feddan", "greenhouse",
          "open-field", "planting", "سماد", "جرعة", "طماطم", "عقد"}
TOOL = re.compile(r"\b(in stock|stock of|stock level|availability of|(create|place) (an |a )?order)\b")

TEMPLATES = {
    "small_talk": "Good morning! Ask me about any crop guide, product brochure or contract clause.",
    "thanks": "You're welcome — I'm here if you have another question.",
    "off_topic": "I can only help with Mahaseel documents: crop guides, product brochures and contracts.",
}


def classify(message: str) -> tuple[str, float]:
    t = normalise(message).strip(" ?!.")
    if t in GREETINGS:
        return "small_talk", 0.99
    if t in THANKS:
        return "thanks", 0.99
    if TOOL.search(t):
        return "tool", 0.95
    has_domain = any(d in t for d in DOMAIN)
    if any(w in t for w in OFF_TOPIC) and not has_domain:
        return "off_topic", 0.93
    if has_domain or len(t.split()) > 3:
        return "rag", 0.9
    return "rag", 0.6          # unsure -> answer properly, never short-circuit


def route(message: str) -> tuple[str, float, str | None]:
    intent, conf = classify(message)
    if intent in TEMPLATES and conf >= config.GATE_CONFIDENCE:
        return intent, conf, TEMPLATES[intent]
    return intent, conf, None
