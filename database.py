import os
import sqlite3
from datetime import datetime, timezone


def _resolve_db_path() -> str:
    """Translate DATABASE_URL into a sqlite filesystem path.

    Accepts either a bare path ('ghost_trader.db') or a SQLAlchemy-style
    sqlite URL ('sqlite:///ghost_trader.db', 'sqlite:////abs/path.db').
    """
    raw = os.getenv("DATABASE_URL", "sqlite:///ghost_trader.db").strip()
    if raw.startswith("sqlite:////"):       # absolute path
        return "/" + raw[len("sqlite:////"):]
    if raw.startswith("sqlite:///"):        # relative path
        return raw[len("sqlite:///"):]
    if raw.startswith("sqlite://"):
        return raw[len("sqlite://"):]
    return raw


DB_PATH = _resolve_db_path()

def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                category TEXT NOT NULL,
                market_research TEXT NOT NULL,
                product TEXT NOT NULL,
                listing TEXT NOT NULL,
                report TEXT NOT NULL,
                quality_evaluation TEXT,
                pricing_strategy TEXT
            )
        """)
        # Add columns to existing table if they don't exist yet
        for col in ("quality_evaluation", "pricing_strategy"):
            try:
                conn.execute(f"ALTER TABLE runs ADD COLUMN {col} TEXT")
            except sqlite3.OperationalError:
                pass  # column already exists
        conn.commit()

def save_run(
    category: str,
    market_research: str,
    product: str,
    listing: str,
    report: str,
    quality_evaluation: str = "",
    pricing_strategy: str = "",
) -> int:
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.execute(
            """INSERT INTO runs
               (created_at, category, market_research, product, listing, report, quality_evaluation, pricing_strategy)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (datetime.now(timezone.utc).isoformat(), category, market_research,
             product, listing, report, quality_evaluation, pricing_strategy)
        )
        conn.commit()
        return cursor.lastrowid

def get_recent_runs(limit: int = 10) -> list[dict]:
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM runs ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(row) for row in rows]
