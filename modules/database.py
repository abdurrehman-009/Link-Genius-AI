"""SQLite storage for analysis history, AI tool outputs and per-link chat.

Every row belongs to an anonymous ``owner`` id so visitors of a shared deployment
only ever see their own history.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

DB_PATH = Path(os.environ.get("LINKGENIUS_DB") or Path(__file__).resolve().parent.parent / "data" / "linkgenius.db")
_LOCK = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS analyses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner TEXT NOT NULL,
    url TEXT NOT NULL,
    final_url TEXT,
    title TEXT,
    site_name TEXT,
    category TEXT,
    link_type TEXT,
    status TEXT,
    model TEXT,
    content_json TEXT NOT NULL,
    analysis_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_analyses_owner ON analyses(owner, id DESC);
CREATE TABLE IF NOT EXISTS tool_outputs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_id INTEGER NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
    tool TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT '',
    output TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(analysis_id, tool, language)
);
CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_id INTEGER NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_analysis ON chat_messages(analysis_id, id);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def _db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        conn = sqlite3.connect(str(DB_PATH), timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def init_db() -> None:
    with _db() as c:
        c.executescript(SCHEMA)


def _owns(conn, owner: str, analysis_id: int) -> bool:
    row = conn.execute("SELECT 1 FROM analyses WHERE id=? AND owner=?", (analysis_id, owner)).fetchone()
    return row is not None


def save_analysis(owner: str, content: dict, analysis: dict, model: str) -> int:
    with _db() as c:
        cur = c.execute(
            "INSERT INTO analyses (owner,url,final_url,title,site_name,category,link_type,status,model,"
            "content_json,analysis_json,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (owner, content.get("url", ""), content.get("final_url", ""), content.get("title", ""),
             content.get("site_name", ""), analysis.get("content_category") or content.get("category", ""),
             content.get("link_type", ""), content.get("status", ""), model,
             json.dumps(content, ensure_ascii=False), json.dumps(analysis, ensure_ascii=False), _now()))
        return int(cur.lastrowid)


def list_analyses(owner: str, search: str = "", limit: int = 200) -> list[dict]:
    sql = ("SELECT id,url,title,site_name,category,link_type,status,created_at FROM analyses WHERE owner=?")
    params: list = [owner]
    if search.strip():
        like = f"%{search.strip()}%"
        sql += " AND (title LIKE ? OR url LIKE ? OR site_name LIKE ? OR category LIKE ?)"
        params += [like, like, like, like]
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(limit)
    with _db() as c:
        return [dict(r) for r in c.execute(sql, params).fetchall()]


def get_analysis(owner: str, analysis_id: int) -> dict | None:
    with _db() as c:
        row = c.execute("SELECT * FROM analyses WHERE id=? AND owner=?", (analysis_id, owner)).fetchone()
    if not row:
        return None
    rec = dict(row)
    rec["content"] = json.loads(rec.pop("content_json"))
    rec["analysis"] = json.loads(rec.pop("analysis_json"))
    return rec


def delete_analysis(owner: str, analysis_id: int) -> bool:
    with _db() as c:
        return c.execute("DELETE FROM analyses WHERE id=? AND owner=?", (analysis_id, owner)).rowcount > 0


def delete_all(owner: str) -> int:
    with _db() as c:
        return c.execute("DELETE FROM analyses WHERE owner=?", (owner,)).rowcount


def count_recent(owner: str, seconds: int = 3600) -> int:
    cutoff = (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat(timespec="seconds")
    with _db() as c:
        return int(c.execute("SELECT COUNT(*) FROM analyses WHERE owner=? AND created_at>=?", (owner, cutoff)).fetchone()[0])


# ----------------------------------------------------------------------------- tool outputs
def save_tool_output(owner: str, analysis_id: int, tool: str, language: str, output: str) -> None:
    with _db() as c:
        if not _owns(c, owner, analysis_id):
            return
        c.execute(
            "INSERT INTO tool_outputs (analysis_id,tool,language,output,created_at) VALUES (?,?,?,?,?) "
            "ON CONFLICT(analysis_id,tool,language) DO UPDATE SET output=excluded.output, created_at=excluded.created_at",
            (analysis_id, tool, language or "", output, _now()))


def get_tool_outputs(owner: str, analysis_id: int) -> list[dict]:
    with _db() as c:
        if not _owns(c, owner, analysis_id):
            return []
        rows = c.execute("SELECT tool,language,output,created_at FROM tool_outputs WHERE analysis_id=? ORDER BY id",
                         (analysis_id,)).fetchall()
    return [dict(r) for r in rows]


# ----------------------------------------------------------------------------- chat
def add_chat(owner: str, analysis_id: int, role: str, content: str) -> None:
    with _db() as c:
        if _owns(c, owner, analysis_id):
            c.execute("INSERT INTO chat_messages (analysis_id,role,content,created_at) VALUES (?,?,?,?)",
                      (analysis_id, role, content, _now()))


def get_chat(owner: str, analysis_id: int) -> list[dict]:
    with _db() as c:
        if not _owns(c, owner, analysis_id):
            return []
        rows = c.execute("SELECT role,content,created_at FROM chat_messages WHERE analysis_id=? ORDER BY id",
                         (analysis_id,)).fetchall()
    return [dict(r) for r in rows]


def clear_chat(owner: str, analysis_id: int) -> None:
    with _db() as c:
        if _owns(c, owner, analysis_id):
            c.execute("DELETE FROM chat_messages WHERE analysis_id=?", (analysis_id,))
