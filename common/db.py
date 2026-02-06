from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Iterable, Optional


SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;

/*
MVP-1 최소 스키마(필수)
 - raw_events
 - structured_events

운영/표시용 보조 테이블
 - jobs, job_sources

MVP-2(선택) 보조 테이블
 - prices_1h, impact_vol_lift
*/

CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    status TEXT NOT NULL,
    message TEXT,
    fetched_total INTEGER DEFAULT 0,
    raw_inserted INTEGER DEFAULT 0,
    deduped_total INTEGER DEFAULT 0,
    classified_total INTEGER DEFAULT 0,
    structured_inserted INTEGER DEFAULT 0,
    error_flag INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS job_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL,
    source TEXT NOT NULL,
    fetched_count INTEGER DEFAULT 0,
    inserted_count INTEGER DEFAULT 0,
    deduped_count INTEGER DEFAULT 0,
    error TEXT,
    FOREIGN KEY(job_id) REFERENCES jobs(id)
);

CREATE TABLE IF NOT EXISTS raw_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    title TEXT,
    url TEXT,
    published_at TEXT,
    content TEXT,
    hash TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    UNIQUE(hash)
);

CREATE INDEX IF NOT EXISTS idx_raw_fetched_at ON raw_events(fetched_at);
CREATE INDEX IF NOT EXISTS idx_raw_published_at ON raw_events(published_at);

CREATE TABLE IF NOT EXISTS structured_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    raw_id INTEGER NOT NULL,
    l1 TEXT,
    l2 TEXT,
    l3 TEXT,
    entities_json TEXT,
    confidence REAL,
    structured_at TEXT NOT NULL,
    UNIQUE(raw_id),
    FOREIGN KEY(raw_id) REFERENCES raw_events(id)
);

CREATE INDEX IF NOT EXISTS idx_struct_structured_at ON structured_events(structured_at);
CREATE INDEX IF NOT EXISTS idx_struct_l1 ON structured_events(l1);

/* MVP-2 support */
CREATE TABLE IF NOT EXISTS prices_1h (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    ts INTEGER NOT NULL, /* unix ms */
    open REAL,
    high REAL,
    low REAL,
    close REAL,
    volume REAL,
    UNIQUE(symbol, ts)
);

CREATE INDEX IF NOT EXISTS idx_prices_symbol_ts ON prices_1h(symbol, ts);

CREATE TABLE IF NOT EXISTS impact_vol_lift (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    label_l1 TEXT NOT NULL,
    coin TEXT NOT NULL,
    window_h INTEGER NOT NULL,
    event_vol REAL,
    base_vol REAL,
    lift REAL,
    n_events INTEGER,
    updated_at TEXT NOT NULL,
    UNIQUE(label_l1, coin, window_h)
);
"""


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_SQL)
    conn.commit()

def q_one(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> Optional[sqlite3.Row]:
    cur = conn.execute(sql, params)
    row = cur.fetchone()
    cur.close()
    return row

def q_all(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
    cur = conn.execute(sql, params)
    rows = cur.fetchall()
    cur.close()
    return rows

def exec_many(conn: sqlite3.Connection, sql: str, rows: Iterable[tuple]) -> int:
    cur = conn.executemany(sql, rows)
    n = cur.rowcount
    cur.close()
    return n
