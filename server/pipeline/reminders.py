"""Reminder storage (SQLite). The ESP32 downloads this list and keeps its own copy,
so reminders still fire from the DS3231 RTC when Wi-Fi or the PC is down."""
import sqlite3
import threading
from datetime import datetime

import config

_lock = threading.Lock()


def _conn():
    c = sqlite3.connect(config.DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


def init():
    with _lock, _conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS reminders(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL CHECK(kind IN ('water','medicine','custom')),
            label TEXT NOT NULL DEFAULT '',
            time TEXT NOT NULL,            -- HH:MM local
            repeat TEXT NOT NULL DEFAULT 'daily' CHECK(repeat IN ('once','daily')),
            date TEXT,                     -- YYYY-MM-DD for 'once'
            enabled INTEGER NOT NULL DEFAULT 1,
            created TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS reminder_log(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            reminder_id INTEGER, kind TEXT, status TEXT, ts TEXT
        );
        CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
        """)


def _bump_version(c):
    v = int((c.execute("SELECT v FROM meta WHERE k='ver'").fetchone() or [0])[0]) + 1
    c.execute("INSERT OR REPLACE INTO meta(k,v) VALUES('ver',?)", (str(v),))


def version() -> int:
    with _lock, _conn() as c:
        r = c.execute("SELECT v FROM meta WHERE k='ver'").fetchone()
        return int(r[0]) if r else 0


def add(kind: str, time: str, label: str = "", repeat: str = "daily", date: str | None = None) -> dict:
    hh, mm = time.split(":")
    time = f"{int(hh):02d}:{int(mm):02d}"
    with _lock, _conn() as c:
        cur = c.execute("INSERT INTO reminders(kind,label,time,repeat,date,created) VALUES(?,?,?,?,?,?)",
                        (kind, label or kind, time, repeat, date, datetime.now().isoformat(timespec="seconds")))
        _bump_version(c)
        rid = cur.lastrowid
    return get(rid)


def get(rid: int) -> dict | None:
    with _lock, _conn() as c:
        r = c.execute("SELECT * FROM reminders WHERE id=?", (rid,)).fetchone()
        return dict(r) if r else None


def list_all() -> list[dict]:
    with _lock, _conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM reminders ORDER BY time")]


def delete(rid: int):
    with _lock, _conn() as c:
        c.execute("DELETE FROM reminders WHERE id=?", (rid,))
        _bump_version(c)


def set_enabled(rid: int, enabled: bool):
    with _lock, _conn() as c:
        c.execute("UPDATE reminders SET enabled=? WHERE id=?", (1 if enabled else 0, rid))
        _bump_version(c)


def log(rid: int, status: str, ts: str | None = None):
    r = get(rid)
    with _lock, _conn() as c:
        c.execute("INSERT INTO reminder_log(reminder_id,kind,status,ts) VALUES(?,?,?,?)",
                  (rid, r["kind"] if r else "?", status, ts or datetime.now().isoformat(timespec="seconds")))
        if r and r["repeat"] == "once" and status in ("done", "missed"):
            c.execute("UPDATE reminders SET enabled=0 WHERE id=?", (rid,))
            _bump_version(c)


def history(limit: int = 50) -> list[dict]:
    with _lock, _conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM reminder_log ORDER BY id DESC LIMIT ?", (limit,))]


def due(now: datetime) -> list[dict]:
    """Used by the PC simulator (the ESP32 does this check itself from its RTC)."""
    hm, d = now.strftime("%H:%M"), now.strftime("%Y-%m-%d")
    return [r for r in list_all() if r["enabled"] and r["time"] == hm and (r["repeat"] == "daily" or r["date"] in (None, d))]
