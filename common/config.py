from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os

# Default RSS sources (can be overridden in UI later)
DEFAULT_RSS_SOURCES = [
    # General crypto
    {"name": "CoinDesk", "url": "https://www.coindesk.com/arc/outboundfeeds/rss/"},
    {"name": "Cointelegraph", "url": "https://cointelegraph.com/rss"},
    {"name": "Decrypt", "url": "https://decrypt.co/feed"},
    # Markets / macro
    {"name": "Reuters Markets (RSSHub)", "url": "https://rsshub.app/reuters/business/markets"},
]

@dataclass(frozen=True)
class Settings:
    project_root: Path
    db_path: Path
    out_dir: Path
    logs_dir: Path
    api_port: int
    ui_port: int
    rss_max_items: int = 200
    struct_limit: int = 500

def _int_env(name: str, default: int) -> int:
    v = os.getenv(name, "").strip()
    if not v:
        return default
    try:
        return int(v)
    except ValueError:
        return default

def load_settings(project_root: Path | None = None) -> Settings:
    root = Path(project_root or Path(__file__).resolve().parents[1]).resolve()

    out_dir = root / "out"
    logs_dir = out_dir / "logs"
    out_dir.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)

    db_path_env = os.getenv("CRYPTO_DB_PATH", "").strip()
    db_path = Path(db_path_env).expanduser().resolve() if db_path_env else (out_dir / "crypto_live.db")

    api_port = _int_env("CRYPTO_API_PORT", 8000)
    ui_port = _int_env("CRYPTO_UI_PORT", 8501)

    rss_max_items = _int_env("CRYPTO_RSS_MAX_ITEMS", 200)
    struct_limit = _int_env("CRYPTO_STRUCT_LIMIT", 500)

    return Settings(
        project_root=root,
        db_path=db_path,
        out_dir=out_dir,
        logs_dir=logs_dir,
        api_port=api_port,
        ui_port=ui_port,
        rss_max_items=rss_max_items,
        struct_limit=struct_limit,
    )
