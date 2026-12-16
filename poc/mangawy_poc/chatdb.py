"""Chatbot DB (relational SQL). PostgreSQL in production; SQLite here, same schema.

conversations: one row per conversation_id, holding the running summary and the slots.
turns:         one row per message, stored MASKED, with the standalone query and citations.
History strategy: hybrid sliding window (last WINDOW_TURNS verbatim) + compaction of older
turns into a summary capped at SUMMARY_MAX_TOKENS.
"""
import json
import sqlite3
from pathlib import Path

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
  conversation_id TEXT PRIMARY KEY,
  agent_id TEXT, role TEXT,
  summary TEXT DEFAULT '',
  summary_upto_turn INTEGER DEFAULT 0,
  slots TEXT DEFAULT '{}',
  pending_clarification TEXT DEFAULT NULL,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS turns (
  conversation_id TEXT, turn_no INTEGER, speaker TEXT,
  text_masked TEXT, standalone_query TEXT, cited_chunk_ids TEXT,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (conversation_id, turn_no));
"""


def tokens(text: str) -> int:
    return max(1, len(text) // 4)


class ChatDB:
    def __init__(self, path: Path | str = ":memory:"):
        # check_same_thread=False: a web front end (Streamlit, FastAPI) serves each request
        # from a different worker thread, while the service - and so this connection - is
        # built once. SQLite's own mutex still serialises the statements.
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.executescript(SCHEMA)

    def ensure(self, cid: str, agent_id: str, role: str):
        self.db.execute("INSERT OR IGNORE INTO conversations (conversation_id, agent_id, role) VALUES (?,?,?)",
                        (cid, agent_id, role))

    def conv(self, cid: str) -> dict:
        row = self.db.execute("SELECT summary, summary_upto_turn, slots, pending_clarification "
                              "FROM conversations WHERE conversation_id=?", (cid,)).fetchone()
        return {"summary": row[0], "summary_upto_turn": row[1], "slots": json.loads(row[2]),
                "pending": json.loads(row[3]) if row[3] else None}

    def set_slots(self, cid: str, slots: dict):
        self.db.execute("UPDATE conversations SET slots=? WHERE conversation_id=?", (json.dumps(slots), cid))

    def set_pending(self, cid: str, pending: dict | None):
        self.db.execute("UPDATE conversations SET pending_clarification=? WHERE conversation_id=?",
                        (json.dumps(pending) if pending else None, cid))

    def add_turn(self, cid: str, speaker: str, text_masked: str, standalone: str = "", cited=None) -> int:
        n = self.db.execute("SELECT COALESCE(MAX(turn_no),0)+1 FROM turns WHERE conversation_id=?", (cid,)).fetchone()[0]
        self.db.execute("INSERT INTO turns VALUES (?,?,?,?,?,?,CURRENT_TIMESTAMP)",
                        (cid, n, speaker, text_masked, standalone, json.dumps(cited or [])))
        return n

    def turns(self, cid: str, after: int = 0) -> list[dict]:
        rows = self.db.execute("SELECT turn_no, speaker, text_masked FROM turns WHERE conversation_id=? AND turn_no>? "
                               "ORDER BY turn_no", (cid, after)).fetchall()
        return [{"turn_no": r[0], "speaker": r[1], "text": r[2]} for r in rows]

    def history(self, cid: str) -> dict:
        """What the LLM sees: summary + the verbatim window (never more)."""
        c = self.conv(cid)
        window = self.turns(cid, after=c["summary_upto_turn"])
        return {"summary": c["summary"], "window": window[-config.WINDOW_TURNS:], "slots": c["slots"],
                "tokens": tokens(c["summary"]) + sum(tokens(t["text"]) for t in window[-config.WINDOW_TURNS:])}

    def maybe_compact(self, cid: str, summarise) -> bool:
        """Hybrid compaction: fold turns that fell out of the window into the running summary."""
        c = self.conv(cid)
        live = self.turns(cid, after=c["summary_upto_turn"])
        live_tokens = sum(tokens(t["text"]) for t in live)
        if len(live) <= config.WINDOW_TURNS and live_tokens <= config.COMPACT_AFTER_TOKENS:
            return False
        old = live[:-config.WINDOW_TURNS] if len(live) > config.WINDOW_TURNS else live[:2]
        summary = summarise(c["summary"], old, c["slots"])
        summary = summary[: config.SUMMARY_MAX_TOKENS * 4]
        self.db.execute("UPDATE conversations SET summary=?, summary_upto_turn=? WHERE conversation_id=?",
                        (summary, old[-1]["turn_no"], cid))
        return True
