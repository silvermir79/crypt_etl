from __future__ import annotations

import argparse
import calendar
import hashlib
import json
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import feedparser
import requests

from common.config import load_settings, DEFAULT_RSS_SOURCES
from common.db import connect, init_db, exec_many, q_one, q_all

UTC = timezone.utc

def now_iso() -> str:
    return datetime.now(tz=UTC).isoformat(timespec="seconds")

def safe_get_text(x: Any) -> str:
    if x is None:
        return ""
    return str(x)

def fetch_feed(url: str, timeout_sec: int = 20) -> feedparser.FeedParserDict:
    # feedparser can fetch URLs directly, but requests gives better control over headers/timeouts.
    headers = {"User-Agent": "crypto-etl-event-radar/0.1 (+local)"}
    r = requests.get(url, headers=headers, timeout=timeout_sec)
    r.raise_for_status()
    return feedparser.parse(r.text)

def _norm_text(s: str) -> str:
    return " ".join((s or "").strip().lower().split())

def _event_hash(title: str, content: str) -> str:
    # Dedup baseline: cross-source dedup by (title+content)
    base = ("%s\n%s" % (_norm_text(title), _norm_text(content))).encode("utf-8", errors="ignore")
    return hashlib.sha256(base).hexdigest()

def _iso_from_entry(e: Any) -> str | None:
    # Prefer parsed time from feedparser for stability.
    try:
        st = e.get("published_parsed") or e.get("updated_parsed")
        if st:
            ts = calendar.timegm(st)
            return datetime.fromtimestamp(ts, tz=UTC).isoformat(timespec="seconds")
    except Exception:
        pass
    # Fallback: raw string (may be non-ISO)
    s = safe_get_text(e.get("published") or e.get("updated"))
    return s or None

def upsert_raw_items(conn, source: str, feed_url: str, entries: list, fetched_at: str) -> Dict[str, Any]:
    """Insert raw events (dedup by hash).

    Returns per-source stats.
    """
    fetched_count = len(entries or [])
    if fetched_count == 0:
        return {"fetched": 0, "inserted": 0, "deduped": 0, "hashes": []}

    rows: list[tuple] = []
    hashes: list[str] = []
    for e in entries:
        title = safe_get_text(e.get("title"))
        url = safe_get_text(e.get("link"))
        published_iso = _iso_from_entry(e)
        content = safe_get_text(e.get("summary") or e.get("description") or "")
        h = _event_hash(title, content)
        hashes.append(h)
        rows.append((source, title, url, published_iso, content, h, fetched_at))

    sql = """INSERT OR IGNORE INTO raw_events
(source, title, url, published_at, content, hash, fetched_at)
VALUES (?, ?, ?, ?, ?, ?, ?)
"""
    exec_many(conn, sql, rows)
    conn.commit()

    row = q_one(conn, "SELECT COUNT(*) AS c FROM raw_events WHERE source=? AND fetched_at=?", (source, fetched_at))
    inserted = int(row["c"]) if row else 0
    deduped = max(0, fetched_count - inserted)
    return {"fetched": fetched_count, "inserted": inserted, "deduped": deduped, "hashes": hashes}

def naive_structurize(entry_row: Dict[str, Any]) -> Dict[str, Any]:
    """No-LLM baseline structure.
    This keeps the pipeline running even without API keys.
    """
    title = (entry_row.get("title") or "").lower()
    content = (entry_row.get("content") or "").lower()

    text = f"{title}\n{content}"

    # Very naive category rules (placeholder)
    l1 = "general"
    l2 = None
    l3 = None

    if any(k in text for k in ["etf", "sec", "regulation", "lawsuit", "court"]):
        l1, l2 = "regulation", "policy"
    elif any(k in text for k in ["hack", "exploit", "breach", "security"]):
        l1, l2 = "security", "incident"
    elif any(k in text for k in ["exchange", "binance", "coinbase", "kraken"]):
        l1, l2 = "market", "exchange"
    elif any(k in text for k in ["fed", "cpi", "inflation", "rate cut", "rate hike"]):
        l1, l2 = "macro", "rates"

    # Coin hinting
    coins: list[str] = []
    for sym in ["btc", "eth", "sol", "xrp", "ada", "doge", "bnb"]:
        if sym in text:
            coins.append(sym.upper())
    coins = sorted(set(coins))

    # impact score: placeholder heuristic
    impact = 0.2
    if l1 in ("regulation", "security"):
        impact = 0.7
    elif l1 in ("macro",):
        impact = 0.5
    elif l1 in ("market",):
        impact = 0.4

    confidence = 0.4
    if l1 != "general":
        confidence = 0.7

    entities = {"coins": coins}
    return {
        "l1": l1,
        "l2": l2,
        "l3": l3,
        "entities_json": json.dumps(entities, ensure_ascii=False),
        "confidence": confidence,
    }

def structurize_items_by_hashes(conn, hashes: list[str], structured_at: str) -> Dict[str, int]:
    """Structurize items for given hashes.

    - classified_total: number of raw rows found for hashes
    - inserted_structured: number of newly inserted structured rows
    """
    if not hashes:
        return {"classified_total": 0, "inserted_structured": 0}

    # Fetch raw rows for these hashes
    placeholders = ",".join(["?"] * len(hashes))
    rows = q_all(conn, f"SELECT * FROM raw_events WHERE hash IN ({placeholders})", tuple(hashes))
    if not rows:
        return {"classified_total": 0, "inserted_structured": 0}

    before = q_one(conn, "SELECT COUNT(*) AS c FROM structured_events")
    before_c = int(before["c"]) if before else 0

    out_rows: list[tuple] = []
    for r in rows:
        d = dict(r)
        s = naive_structurize(d)
        out_rows.append((
            int(d["id"]),
            s.get("l1"),
            s.get("l2"),
            s.get("l3"),
            s.get("entities_json"),
            float(s.get("confidence") or 0.0),
            structured_at,
        ))

    # Upsert to keep reruns stable without duplicates
    sql = """INSERT INTO structured_events
(raw_id, l1, l2, l3, entities_json, confidence, structured_at)
VALUES (?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(raw_id) DO UPDATE SET
  l1=excluded.l1,
  l2=excluded.l2,
  l3=excluded.l3,
  entities_json=excluded.entities_json,
  confidence=excluded.confidence,
  structured_at=excluded.structured_at
"""
    exec_many(conn, sql, out_rows)
    conn.commit()

    after = q_one(conn, "SELECT COUNT(*) AS c FROM structured_events")
    after_c = int(after["c"]) if after else before_c
    inserted_structured = max(0, after_c - before_c)
    return {"classified_total": len(rows), "inserted_structured": inserted_structured}

def run_cycle(db_path: str, rss_max_items: int, struct_limit: int) -> Dict[str, Any]:
    settings = load_settings()
    conn = connect(settings.db_path if db_path is None else __import__("pathlib").Path(db_path))
    init_db(conn)

    started_at = now_iso()
    job_id = None
    try:
        cur = conn.execute(
            "INSERT INTO jobs(started_at, status, message) VALUES (?, ?, ?)",
            (started_at, "running", None),
        )
        job_id = cur.lastrowid
        conn.commit()

        fetched_at = now_iso()
        total_fetched = 0
        total_inserted = 0
        total_deduped = 0
        all_hashes: list[str] = []

        for src in DEFAULT_RSS_SOURCES:
            name = src["name"]
            url = src["url"]
            try:
                fp = fetch_feed(url)
                entries = list(fp.entries or [])[:rss_max_items]
                st = upsert_raw_items(conn, name, url, entries, fetched_at)
                total_fetched += int(st.get("fetched") or 0)
                total_inserted += int(st.get("inserted") or 0)
                total_deduped += int(st.get("deduped") or 0)
                all_hashes.extend(list(st.get("hashes") or []))
                conn.execute(
                    "INSERT INTO job_sources(job_id, source, fetched_count, inserted_count, deduped_count, error) VALUES (?,?,?,?,?,?)",
                    (job_id, name, int(st.get("fetched") or 0), int(st.get("inserted") or 0), int(st.get("deduped") or 0), None),
                )
                conn.commit()
            except Exception as e:
                # Don't crash whole run on one bad feed
                conn.execute(
                    "UPDATE jobs SET message=COALESCE(message,'') || ? , error_flag=1 WHERE id=?",
                    (f"\nfeed_failed[{name}]: {e}", job_id),
                )
                conn.execute(
                    "INSERT INTO job_sources(job_id, source, fetched_count, inserted_count, deduped_count, error) VALUES (?,?,?,?,?,?)",
                    (job_id, name, 0, 0, 0, str(e)),
                )
                conn.commit()

        # Dedup hashes list for classification
        uniq_hashes = sorted(set(all_hashes))[: max(1, int(struct_limit))]
        structured_at = now_iso()
        st2 = structurize_items_by_hashes(conn, hashes=uniq_hashes, structured_at=structured_at)
        classified_total = int(st2.get("classified_total") or 0)
        inserted_structured = int(st2.get("inserted_structured") or 0)

        ended_at = now_iso()
        msg = f"fetched={total_fetched}, raw_inserted={total_inserted}, deduped={total_deduped}, classified={classified_total}, struct_inserted={inserted_structured}"
        conn.execute(
            """UPDATE jobs
SET ended_at=?, status=?, message=?, fetched_total=?, raw_inserted=?, deduped_total=?, classified_total=?, structured_inserted=?, error_flag=COALESCE(error_flag,0)
WHERE id=?""",
            (ended_at, "ok", msg, total_fetched, total_inserted, total_deduped, classified_total, inserted_structured, job_id),
        )
        conn.commit()

        return {
            "status": "ok",
            "job_id": job_id,
            "fetched": total_fetched,
            "raw_inserted": total_inserted,
            "deduped": total_deduped,
            "classified": classified_total,
            "structured_inserted": inserted_structured,
        }
    except Exception as e:
        ended_at = now_iso()
        if job_id is not None:
            conn.execute(
                "UPDATE jobs SET ended_at=?, status=?, message=?, error_flag=1 WHERE id=?",
                (ended_at, "failed", str(e), job_id),
            )
            conn.commit()
        return {"status": "failed", "error": str(e), "job_id": job_id}
    finally:
        try:
            conn.close()
        except Exception:
            pass

def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--db", default=None, help="DB path. default: ./out/crypto_live.db")
    p.add_argument("--once", action="store_true", help="Run one cycle then exit")
    p.add_argument("--rss-max-items", type=int, default=None)
    p.add_argument("--struct-limit", type=int, default=None)
    args = p.parse_args(argv)

    settings = load_settings()
    rss_max = int(args.rss_max_items if args.rss_max_items is not None else settings.rss_max_items)
    struct_limit = int(args.struct_limit if args.struct_limit is not None else settings.struct_limit)

    if args.once:
        res = run_cycle(args.db, rss_max_items=rss_max, struct_limit=struct_limit)
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res.get("status") == "ok" else 2

    # For future: daemon/scheduler mode
    print("Run with --once for now.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
