from __future__ import annotations

import json
import math
import time
from datetime import datetime, timedelta, timezone

import requests
from fastapi import FastAPI
from pydantic import BaseModel

from common.config import load_settings
from common.db import connect, init_db, q_one, q_all, exec_many
from worker_auto.worker import run_cycle

app = FastAPI(title="Crypto Event Radar API", version="0.1.0")

class HealthResp(BaseModel):
    ok: bool
    db_path: str

class StatusResp(BaseModel):
    last_job: dict | None
    raw_cnt: int
    struct_cnt: int
    sources_last: list[dict]

class RunOnceResp(BaseModel):
    status: str
    job_id: int | None
    fetched: int
    classified: int
    raw_inserted: int
    structured_inserted: int
    error: str | None = None

@app.get("/health", response_model=HealthResp)
def health():
    s = load_settings()
    return HealthResp(ok=True, db_path=str(s.db_path))

@app.get("/status", response_model=StatusResp)
def status():
    s = load_settings()
    conn = connect(s.db_path)
    init_db(conn)
    last = q_one(conn, "SELECT * FROM jobs ORDER BY id DESC LIMIT 1")
    raw_cnt = q_one(conn, "SELECT COUNT(*) AS c FROM raw_events")
    struct_cnt = q_one(conn, "SELECT COUNT(*) AS c FROM structured_events")
    sources_last: list[dict] = []
    if last:
        rows = q_all(conn, "SELECT source, fetched_count, inserted_count, deduped_count, error FROM job_sources WHERE job_id=? ORDER BY source", (int(last["id"]),))
        sources_last = [dict(r) for r in rows]
    conn.close()
    return StatusResp(
        last_job=dict(last) if last else None,
        raw_cnt=int(raw_cnt["c"]) if raw_cnt else 0,
        struct_cnt=int(struct_cnt["c"]) if struct_cnt else 0,
        sources_last=sources_last,
    )


@app.post("/run_once", response_model=RunOnceResp)
def run_once():
    """MVP-1 버튼1 트리거: 자동 수집 → 중복 제거 → 자동 분류"""
    s = load_settings()
    res = run_cycle(db_path=str(s.db_path), rss_max_items=s.rss_max_items, struct_limit=s.struct_limit)
    return RunOnceResp(
        status=str(res.get("status")),
        job_id=res.get("job_id"),
        fetched=int(res.get("fetched") or 0),
        classified=int(res.get("classified") or 0),
        raw_inserted=int(res.get("raw_inserted") or 0),
        structured_inserted=int(res.get("structured_inserted") or 0),
        error=res.get("error"),
    )


@app.get("/tree")
def tree():
    """분류 트리(대/중/소) 집계"""
    s = load_settings()
    conn = connect(s.db_path)
    init_db(conn)
    rows = q_all(conn, """SELECT
  COALESCE(l1,'(미지정)') AS l1,
  COALESCE(l2,'(미지정)') AS l2,
  COALESCE(l3,'(미지정)') AS l3,
  COUNT(*) AS c
FROM structured_events
GROUP BY 1,2,3
ORDER BY c DESC, l1, l2, l3
""")
    conn.close()
    return {"rows": [dict(r) for r in rows]}


@app.get("/events")
def events(l1: str | None = None, l2: str | None = None, l3: str | None = None, limit: int = 200):
    """선택 라벨(l1/l2/l3)에 해당하는 이벤트 리스트"""
    s = load_settings()
    conn = connect(s.db_path)
    init_db(conn)

    wh = []
    ps: list = []
    if l1 and l1 != "(미지정)":
        wh.append("e.l1 = ?")
        ps.append(l1)
    if l2 and l2 != "(미지정)":
        wh.append("e.l2 = ?")
        ps.append(l2)
    if l3 and l3 != "(미지정)":
        wh.append("e.l3 = ?")
        ps.append(l3)
    where_sql = ("WHERE " + " AND ".join(wh)) if wh else ""

    rows = q_all(
        conn,
        f"""SELECT
  r.id AS raw_id,
  r.source,
  r.title,
  r.url,
  r.published_at,
  r.content,
  e.l1, e.l2, e.l3,
  e.confidence,
  e.structured_at
FROM structured_events e
JOIN raw_events r ON r.id = e.raw_id
{where_sql}
ORDER BY e.structured_at DESC, e.id DESC
LIMIT ?
""",
        tuple(ps + [limit]),
    )
    conn.close()
    return {"rows": [dict(r) for r in rows]}


# ----------------------
# MVP-2 (Volatility Lift)
# ----------------------

UTC = timezone.utc

def _parse_iso_to_ms(s: str) -> int | None:
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return int(dt.timestamp() * 1000)
    except Exception:
        return None

def _binance_symbol(coin: str) -> str:
    # UI 표시는 coin을 BTC/ETH/SOL로, Binance는 BTCUSDT 등
    c = coin.upper().strip()
    if c.endswith("USDT"):
        return c
    return f"{c}USDT"

def _fetch_binance_1h_klines(symbol: str, start_ms: int, end_ms: int) -> list[list]:
    # Binance limit=1000. Loop paging.
    out: list[list] = []
    cur = start_ms
    while cur < end_ms:
        params = {
            "symbol": symbol,
            "interval": "1h",
            "startTime": cur,
            "endTime": end_ms,
            "limit": 1000,
        }
        r = requests.get("https://api.binance.com/api/v3/klines", params=params, timeout=20)
        r.raise_for_status()
        data = r.json() or []
        if not data:
            break
        out.extend(data)
        last_open = int(data[-1][0])
        # next page
        cur = last_open + 60 * 60 * 1000
        if len(data) < 1000:
            break
        time.sleep(0.05)
    return out

def _ensure_prices(conn, coin: str, days: int = 60) -> None:
    symbol = _binance_symbol(coin)
    now_ms = int(datetime.now(tz=UTC).timestamp() * 1000)
    start_ms = now_ms - days * 24 * 60 * 60 * 1000

    # fetch only missing tail roughly (simple)
    klines = _fetch_binance_1h_klines(symbol, start_ms, now_ms)
    if not klines:
        return

    rows = []
    for k in klines:
        ts = int(k[0])
        rows.append((symbol, ts, float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[5])))
    sql = """INSERT OR IGNORE INTO prices_1h(symbol, ts, open, high, low, close, volume)
VALUES (?, ?, ?, ?, ?, ?, ?)
"""
    exec_many(conn, sql, rows)
    conn.commit()

def _load_closes(conn, coin: str, start_ms: int, end_ms: int) -> list[tuple[int, float]]:
    symbol = _binance_symbol(coin)
    rows = q_all(conn, "SELECT ts, close FROM prices_1h WHERE symbol=? AND ts>=? AND ts<=? ORDER BY ts ASC", (symbol, start_ms, end_ms))
    return [(int(r["ts"]), float(r["close"])) for r in rows]

def _realized_vol_24h_from_closes(closes: list[float]) -> float | None:
    # needs 25 closes -> 24 log returns
    if len(closes) < 25:
        return None
    rets = []
    for i in range(1, 25):
        c0 = closes[i - 1]
        c1 = closes[i]
        if c0 <= 0 or c1 <= 0:
            return None
        rets.append(math.log(c1 / c0))
    if not rets:
        return None
    m = sum(rets) / len(rets)
    var = sum((x - m) ** 2 for x in rets) / max(1, (len(rets) - 1))
    return math.sqrt(var) * math.sqrt(len(rets))

def _baseline_vol(conn, coin: str, days: int = 30) -> float | None:
    now_ms = int(datetime.now(tz=UTC).timestamp() * 1000)
    start_ms = now_ms - days * 24 * 60 * 60 * 1000
    closes = _load_closes(conn, coin, start_ms, now_ms)
    if len(closes) < 25 + 24:
        return None
    # rolling 24h over last N days (step 1h)
    vols: list[float] = []
    close_vals = [c for _, c in closes]
    for i in range(0, len(close_vals) - 25 + 1):
        v = _realized_vol_24h_from_closes(close_vals[i : i + 25])
        if v is not None and v > 0:
            vols.append(v)
    if not vols:
        return None
    return sum(vols) / len(vols)

def _event_vols(conn, coin: str, event_times_ms: list[int]) -> tuple[float | None, int]:
    if not event_times_ms:
        return None, 0
    vols: list[float] = []
    for t in event_times_ms:
        # use hour-floor
        t0 = (t // (60 * 60 * 1000)) * (60 * 60 * 1000)
        closes = _load_closes(conn, coin, t0, t0 + 24 * 60 * 60 * 1000)
        close_vals = [c for _, c in closes]
        v = _realized_vol_24h_from_closes(close_vals)
        if v is not None and v > 0:
            vols.append(v)
    if not vols:
        return None, 0
    return (sum(vols) / len(vols)), len(vols)


@app.post("/compute_impact")
def compute_impact():
    """라벨×코인 Volatility Lift 계산(최소)"""
    s = load_settings()
    conn = connect(s.db_path)
    init_db(conn)

    # labels
    label_rows = q_all(conn, "SELECT DISTINCT COALESCE(l1,'(미지정)') AS l1 FROM structured_events")
    labels = [str(r["l1"]) for r in label_rows if r.get("l1")]
    labels = [x for x in labels if x != "(미지정)" and x.strip()]

    coins = ["BTC", "ETH", "SOL"]

    # ensure prices
    for c in coins:
        try:
            _ensure_prices(conn, c, days=90)
        except Exception:
            # ignore price fetch errors; will result in None scores
            pass

    # only use events older than 48h for stable 24h window
    cutoff_ms = int((datetime.now(tz=UTC) - timedelta(hours=48)).timestamp() * 1000)

    out_rows: list[tuple] = []
    updated_at = datetime.now(tz=UTC).isoformat(timespec="seconds")
    for lb in labels:
        # event times by label
        ev = q_all(
            conn,
            """SELECT r.published_at
FROM structured_events e
JOIN raw_events r ON r.id = e.raw_id
WHERE e.l1 = ?
ORDER BY r.published_at DESC
LIMIT 500
""",
            (lb,),
        )
        ev_times: list[int] = []
        for r in ev:
            ms = _parse_iso_to_ms(str(r["published_at"] or ""))
            if ms is not None and ms <= cutoff_ms:
                ev_times.append(ms)

        for c in coins:
            base = _baseline_vol(conn, c, days=30)
            e_mean, n_used = _event_vols(conn, c, ev_times[:200])
            if base is None or e_mean is None or base <= 0:
                continue
            lift = e_mean / base
            out_rows.append((lb, c, 24, float(e_mean), float(base), float(lift), int(n_used), updated_at))

    if out_rows:
        sql = """INSERT INTO impact_vol_lift(label_l1, coin, window_h, event_vol, base_vol, lift, n_events, updated_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(label_l1, coin, window_h) DO UPDATE SET
  event_vol=excluded.event_vol,
  base_vol=excluded.base_vol,
  lift=excluded.lift,
  n_events=excluded.n_events,
  updated_at=excluded.updated_at
"""
        exec_many(conn, sql, out_rows)
        conn.commit()

    conn.close()
    return {"rows_upserted": len(out_rows)}


@app.get("/impact")
def impact(window_h: int = 24):
    s = load_settings()
    conn = connect(s.db_path)
    init_db(conn)
    rows = q_all(conn, "SELECT label_l1, coin, window_h, lift, n_events, updated_at FROM impact_vol_lift WHERE window_h=? ORDER BY lift DESC", (window_h,))
    conn.close()
    return {"rows": [dict(r) for r in rows]}
