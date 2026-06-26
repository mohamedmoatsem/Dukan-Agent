"""
SQLite database setup and connection management for DukanAgent memory.
Uses a single file-based database — no external service required.
"""

import sqlite3
from pathlib import Path
from typing import Generator
from contextlib import contextmanager

# Database file lives alongside this module
_DB_PATH = Path(__file__).parent / "dukan_memory.db"


def get_db_path() -> Path:
    """Return the path to the SQLite database file."""
    return _DB_PATH


def init_db() -> None:
    """
    Initialise the database schema (idempotent — safe to call on every startup).

    Creates tables:
        - conversations: full turn-by-turn history per user + session
        - user_preferences: key/value store per user (dialect, city, product, etc.)
        - product_interactions: per-user product view/inquiry/purchase history
    """
    with _connect() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS conversations (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id     TEXT    NOT NULL,
                session_id  TEXT    NOT NULL,
                role        TEXT    NOT NULL CHECK(role IN ('user','assistant')),
                content     TEXT    NOT NULL,
                dialect     TEXT,
                intent      TEXT,
                created_at  DATETIME DEFAULT CURRENT_TIMESTAMP
            );

            CREATE INDEX IF NOT EXISTS idx_conv_user
                ON conversations(user_id, created_at DESC);

            CREATE TABLE IF NOT EXISTS user_preferences (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id      TEXT    NOT NULL,
                pref_key     TEXT    NOT NULL,
                pref_value   TEXT    NOT NULL,
                updated_at   DATETIME DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(user_id, pref_key)
            );

            CREATE INDEX IF NOT EXISTS idx_pref_user
                ON user_preferences(user_id);

            CREATE TABLE IF NOT EXISTS product_interactions (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id         TEXT    NOT NULL,
                product_name_ar TEXT    NOT NULL,
                product_name_en TEXT,
                price_sar       REAL,
                city            TEXT,
                interaction     TEXT    NOT NULL CHECK(interaction IN ('inquiry','purchase_request','viewed')),
                dialect         TEXT,
                created_at      DATETIME DEFAULT CURRENT_TIMESTAMP
            );

            CREATE INDEX IF NOT EXISTS idx_prod_user
                ON product_interactions(user_id, created_at DESC);
        """)


def _connect() -> sqlite3.Connection:
    """Open a connection with row_factory for dict-like access."""
    conn = sqlite3.connect(_DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")  # better concurrent read performance
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def get_connection() -> Generator[sqlite3.Connection, None, None]:
    """
    Context manager that yields an open connection and commits on exit.

    Usage:
        with get_connection() as conn:
            conn.execute(...)
    """
    conn = _connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
