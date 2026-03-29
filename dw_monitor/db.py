import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

@dataclass
class Track:
    id: int
    exchange: str
    asset_input: str
    asset_norm: str
    network: Optional[str]
    interval_sec: int
    enabled: bool
    created_at: str

def _connect(path: str) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON;")
    return con

def init_db(path: str):
    con = _connect(path)
    cur = con.cursor()
    cur.executescript("""
    PRAGMA journal_mode=WAL;

    CREATE TABLE IF NOT EXISTS users (
      chat_id INTEGER PRIMARY KEY,
      started_at TEXT NOT NULL,
      muted INTEGER NOT NULL DEFAULT 0,
      filters_json TEXT NOT NULL DEFAULT '{}'
    );

    CREATE TABLE IF NOT EXISTS tracks (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      exchange TEXT NOT NULL,
      asset_input TEXT NOT NULL,
      asset_norm TEXT NOT NULL,
      network TEXT,
      interval_sec INTEGER NOT NULL,
      enabled INTEGER NOT NULL DEFAULT 1,
      created_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS snapshots (
      track_id INTEGER PRIMARY KEY,
      snapshot_json TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      FOREIGN KEY(track_id) REFERENCES tracks(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS events (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      track_id INTEGER NOT NULL,
      event_type TEXT NOT NULL,
      old_json TEXT NOT NULL,
      new_json TEXT NOT NULL,
      source TEXT,
      created_at TEXT NOT NULL,
      FOREIGN KEY(track_id) REFERENCES tracks(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS dispatch_log (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      event_id INTEGER NOT NULL,
      chat_id INTEGER NOT NULL,
      sent_at TEXT NOT NULL,
      status TEXT NOT NULL,
      error_text TEXT,
      FOREIGN KEY(event_id) REFERENCES events(id) ON DELETE CASCADE
    );
    """)
    con.close()

def add_user(db_path: str, chat_id: int):
    con = _connect(db_path)
    con.execute("INSERT OR IGNORE INTO users(chat_id, started_at) VALUES(?,?)",
                (chat_id, datetime.now(timezone.utc).isoformat()))
    con.close()

def list_users(db_path: str, only_active: bool = True) -> List[int]:
    con = _connect(db_path)
    rows = con.execute("SELECT chat_id FROM users" + (" WHERE muted=0" if only_active else "")).fetchall()
    con.close()
    return [r["chat_id"] for r in rows]

def set_user_mute(db_path: str, chat_id: int, muted: bool):
    con = _connect(db_path)
    con.execute("UPDATE users SET muted=? WHERE chat_id=?", (1 if muted else 0, chat_id))
    con.close()

def add_track(db_path: str, exchange: str, asset_input: str, asset_norm: str,
              network: Optional[str], interval_sec: int) -> int:
    con = _connect(db_path)
    cur = con.cursor()
    cur.execute("""INSERT INTO tracks(exchange, asset_input, asset_norm, network, interval_sec, enabled, created_at)
                   VALUES(?,?,?,?,?,1,?)""",
                (exchange, asset_input, asset_norm, network, interval_sec, datetime.now(timezone.utc).isoformat()))
    track_id = cur.lastrowid
    con.close()
    return track_id

def list_tracks(db_path: str, only_enabled: bool = True) -> List[Track]:
    con = _connect(db_path)
    sql = "SELECT * FROM tracks" + (" WHERE enabled=1" if only_enabled else "")
    rows = con.execute(sql).fetchall()
    con.close()
    return [Track(**dict(r)) for r in rows]

def get_track(db_path: str, track_id: int) -> Optional[Track]:
    con = _connect(db_path)
    row = con.execute("SELECT * FROM tracks WHERE id=?", (track_id,)).fetchone()
    con.close()
    return Track(**dict(row)) if row else None

def enable_track(db_path: str, track_id: int, enabled: bool):
    con = _connect(db_path)
    con.execute("UPDATE tracks SET enabled=? WHERE id=?", (1 if enabled else 0, track_id))
    con.close()

def set_track_interval(db_path: str, track_id: int, interval_sec: int):
    con = _connect(db_path)
    con.execute("UPDATE tracks SET interval_sec=? WHERE id=?", (interval_sec, track_id))
    con.close()

def delete_track(db_path: str, track_id: int):
    """
    Безопасное удаление трека и всех связей — независимо от того, как была создана БД.
    Порядок: dispatch_log -> events -> snapshots -> tracks.
    """
    con = _connect(db_path)
    cur = con.cursor()
    cur.execute("DELETE FROM dispatch_log WHERE event_id IN (SELECT id FROM events WHERE track_id=?)", (track_id,))
    cur.execute("DELETE FROM events WHERE track_id=?", (track_id,))
    cur.execute("DELETE FROM snapshots WHERE track_id=?", (track_id,))
    cur.execute("DELETE FROM tracks WHERE id=?", (track_id,))
    con.close()

def get_snapshot(db_path: str, track_id: int) -> Optional[Dict[str, Any]]:
    con = _connect(db_path)
    row = con.execute("SELECT snapshot_json FROM snapshots WHERE track_id=?", (track_id,)).fetchone()
    con.close()
    return json.loads(row["snapshot_json"]) if row else None

def set_snapshot(db_path: str, track_id: int, snapshot: Dict[str, Any]):
    con = _connect(db_path)
    payload = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))
    now = datetime.now(timezone.utc).isoformat()
    con.execute("""INSERT INTO snapshots(track_id, snapshot_json, updated_at)
                   VALUES(?,?,?)
                   ON CONFLICT(track_id) DO UPDATE SET snapshot_json=excluded.snapshot_json, updated_at=excluded.updated_at
                """, (track_id, payload, now))
    con.close()

def add_event(db_path: str, track_id: int, event_type: str, old_json: Dict[str, Any],
              new_json: Dict[str, Any], source: str) -> int:
    con = _connect(db_path)
    cur = con.cursor()
    cur.execute("""INSERT INTO events(track_id, event_type, old_json, new_json, source, created_at)
                   VALUES(?,?,?,?,?,?)""",
                (track_id, event_type,
                 json.dumps(old_json, ensure_ascii=False, separators=(",", ":")),
                 json.dumps(new_json, ensure_ascii=False, separators=(",", ":")),
                 source, datetime.now(timezone.utc).isoformat()))
    event_id = cur.lastrowid
    con.close()
    return event_id

def log_dispatch(db_path: str, event_id: int, chat_id: int, status: str, error_text: Optional[str] = None):
    con = _connect(db_path)
    con.execute("""INSERT INTO dispatch_log(event_id, chat_id, sent_at, status, error_text)
                   VALUES(?,?,?,?,?)""",
                (event_id, chat_id, datetime.now(timezone.utc).isoformat(), status, error_text))
    con.close()
