"""
atel – local agent telemetry.

Paired started/finished events, queryable by action name or free-text search.
Database lives at .atel/events.sqlite (gitignored).
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional

# Default location relative to process cwd
DEFAULT_DB = Path(".atel") / "events.sqlite"


def _db_path(path: Optional[os.PathLike] = None) -> Path:
    p = Path(path) if path is not None else DEFAULT_DB
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def init_db(path: Optional[os.PathLike] = None) -> Path:
    """Create the events table if it does not exist. Returns db path."""
    db = _db_path(path)
    with sqlite3.connect(db) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS events (
                id          TEXT PRIMARY KEY,
                ts          REAL NOT NULL,
                kind        TEXT NOT NULL,          -- 'started' | 'finished' | 'info'
                action      TEXT,
                parent_id   TEXT,
                payload     TEXT,                   -- JSON
                status      TEXT,                   -- 'ok' | 'error' | null
                duration_ms REAL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_events_action ON events(action)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts)"
        )
        conn.commit()
    return db


def record_event(
    kind: str,
    action: Optional[str] = None,
    parent_id: Optional[str] = None,
    payload: Optional[Dict[str, Any]] = None,
    status: Optional[str] = None,
    duration_ms: Optional[float] = None,
    path: Optional[os.PathLike] = None,
) -> str:
    """
    Insert a single event. Returns the event id.
    kind must be one of: started, finished, info.
    """
    if kind not in ("started", "finished", "info"):
        raise ValueError(f"invalid kind: {kind}")
    db = _db_path(path)
    init_db(db)  # idempotent
    eid = str(uuid.uuid4())
    ts = time.time()
    with sqlite3.connect(db) as conn:
        conn.execute(
            """
            INSERT INTO events (id, ts, kind, action, parent_id, payload, status, duration_ms)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                eid,
                ts,
                kind,
                action,
                parent_id,
                json.dumps(payload) if payload is not None else None,
                status,
                duration_ms,
            ),
        )
        conn.commit()
    return eid


@contextmanager
def actions(
    action: str,
    payload: Optional[Dict[str, Any]] = None,
    path: Optional[os.PathLike] = None,
) -> Generator[Dict[str, Any], None, None]:
    """
    Context manager that emits a started event on enter and a finished
    event on exit (with duration and status).

    Usage:
        with actions("solve_equation", {"eq": "x**2=4"}) as ctx:
            ... do work ...
            ctx["result"] = ...
    """
    start = time.time()
    start_id = record_event(
        kind="started",
        action=action,
        payload=payload,
        path=path,
    )
    ctx: Dict[str, Any] = {"start_id": start_id, "action": action}
    status = "ok"
    try:
        yield ctx
    except Exception:
        status = "error"
        raise
    finally:
        duration_ms = (time.time() - start) * 1000.0
        record_event(
            kind="finished",
            action=action,
            parent_id=start_id,
            payload={k: v for k, v in ctx.items() if k not in ("start_id", "action")},
            status=status,
            duration_ms=duration_ms,
            path=path,
        )


def query_events(
    action: Optional[str] = None,
    search: Optional[str] = None,
    limit: int = 50,
    path: Optional[os.PathLike] = None,
) -> List[Dict[str, Any]]:
    """
    Query events.  --search matches against action name or payload JSON text.
    Never returns secrets in a form intended for model context; caller must
    treat the result as sensitive.
    """
    db = _db_path(path)
    if not db.exists():
        return []
    clauses = []
    params: List[Any] = []
    if action:
        clauses.append("action = ?")
        params.append(action)
    if search:
        clauses.append("(action LIKE ? OR payload LIKE ?)")
        params.extend([f"%{search}%", f"%{search}%"])
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    sql = f"SELECT id, ts, kind, action, parent_id, payload, status, duration_ms FROM events{where} ORDER BY ts DESC LIMIT ?"
    params.append(limit)
    with sqlite3.connect(db) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(sql, params).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        if d["payload"]:
            try:
                d["payload"] = json.loads(d["payload"])
            except Exception:
                pass
        out.append(d)
    return out


def timeline(
    action: Optional[str] = None,
    limit: int = 20,
    path: Optional[os.PathLike] = None,
) -> List[Dict[str, Any]]:
    """
    Return paired started/finished events as a compact timeline.
    """
    events = query_events(action=action, limit=limit * 3, path=path)
    # Build parent -> finished map
    finished_by_parent = {
        e["parent_id"]: e for e in events if e["kind"] == "finished" and e.get("parent_id")
    }
    pairs = []
    for e in events:
        if e["kind"] != "started":
            continue
        fin = finished_by_parent.get(e["id"])
        pairs.append(
            {
                "action": e["action"],
                "started_ts": e["ts"],
                "finished_ts": fin["ts"] if fin else None,
                "duration_ms": fin["duration_ms"] if fin else None,
                "status": fin["status"] if fin else "running",
                "start_payload": e.get("payload"),
                "finish_payload": fin.get("payload") if fin else None,
            }
        )
        if len(pairs) >= limit:
            break
    return pairs
