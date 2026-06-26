"""
Two-tier dialect response cache for DukanAgent.

Tier 1 — In-memory LRU dict (ultra-fast, cleared on restart).
Tier 2 — SQLite persistent cache (survives restarts, shared across sessions).

What is cached:
  The LLM intent-extraction result for a given (normalised_text, dialect) pair.
  This is the most expensive call (one Gemini API round-trip per user message).
  Dynamic responses (final formatted text) are NOT cached — they depend on
  live stock and shipping data.

Cache key:
  SHA-256( strip(lower(text)) + "|" + dialect )

TTL:
  Default 3600 s (1 hour).  Greeting / dialect-switch keys use a longer TTL
  because their extracted JSON never changes.

Usage:
    from dukan_agent.cache.response_cache import ExtractionCache
    cache = ExtractionCache()           # one instance per process is enough
    hit = cache.get("مرحبا", "saudi")
    if hit is None:
        result = call_gemini(...)
        cache.set("مرحبا", "saudi", result)
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

# Reuse the same DB directory as the memory module
_CACHE_DB_PATH = Path(__file__).parent.parent / "memory" / "dukan_memory.db"

# In-memory LRU parameters
_MAX_MEMORY_ENTRIES = 256

# Default TTL values (seconds)
TTL_SHORT   = 600    # 10 min  — product prices (could change)
TTL_DEFAULT = 3_600  # 1 hour  — most intents
TTL_LONG    = 86_400 # 24 hrs  — greetings, dialect-switch acks (static)

# Intents that never change and can be cached for a full day
_STATIC_INTENTS = {"greeting", "dialect_switch", "unknown"}


def _cache_key(text: str, dialect: str) -> str:
    """Return a stable SHA-256 hex digest for the (text, dialect) pair."""
    normalised = text.strip().lower()
    raw = f"{normalised}|{dialect}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _ttl_for(extracted: dict[str, Any]) -> int:
    """Choose TTL based on the extracted intent."""
    intent = (extracted or {}).get("intent", "unknown")
    if intent in _STATIC_INTENTS:
        return TTL_LONG
    return TTL_DEFAULT


# ── SQLite persistence ────────────────────────────────────────────────────────

def _init_cache_table(conn: sqlite3.Connection) -> None:
    """Create the extraction_cache table if absent (idempotent)."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS extraction_cache (
            cache_key   TEXT PRIMARY KEY,
            payload     TEXT NOT NULL,
            expires_at  INTEGER NOT NULL
        )
        """
    )
    conn.commit()


def _db_get(conn: sqlite3.Connection, key: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT payload, expires_at FROM extraction_cache WHERE cache_key = ?",
        (key,),
    ).fetchone()
    if row is None:
        return None
    payload, expires_at = row
    if time.time() > expires_at:
        conn.execute("DELETE FROM extraction_cache WHERE cache_key = ?", (key,))
        conn.commit()
        return None
    return json.loads(payload)


def _db_set(
    conn: sqlite3.Connection,
    key: str,
    value: dict[str, Any],
    ttl: int,
) -> None:
    conn.execute(
        """
        INSERT OR REPLACE INTO extraction_cache (cache_key, payload, expires_at)
        VALUES (?, ?, ?)
        """,
        (key, json.dumps(value, ensure_ascii=False), int(time.time()) + ttl),
    )
    conn.commit()


def _db_purge_expired(conn: sqlite3.Connection) -> int:
    """Delete all expired rows. Returns count deleted."""
    cur = conn.execute(
        "DELETE FROM extraction_cache WHERE expires_at <= ?",
        (int(time.time()),),
    )
    conn.commit()
    return cur.rowcount


# ── ExtractionCache ───────────────────────────────────────────────────────────

class ExtractionCache:
    """
    Thread-safe two-tier extraction cache.

    The in-memory tier uses a simple ordered dict as an LRU store.
    The SQLite tier persists across process restarts.
    """

    def __init__(
        self,
        db_path: Path | str = _CACHE_DB_PATH,
        max_memory: int = _MAX_MEMORY_ENTRIES,
    ) -> None:
        self._db_path = Path(db_path)
        self._max_memory = max_memory
        self._lock = threading.Lock()

        # In-memory LRU: {key: (value, expires_at)}
        # Oldest entries are at the front (insertion order, Python 3.7+).
        self._memory: dict[str, tuple[dict[str, Any], float]] = {}

        self._stats = {"hits_memory": 0, "hits_db": 0, "misses": 0, "sets": 0}

        # Init DB table
        with self._open_db() as conn:
            _init_cache_table(conn)

    def _open_db(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    # ── Public API ────────────────────────────────────────────────────────

    def get(self, text: str, dialect: str) -> dict[str, Any] | None:
        """
        Look up a cached extraction result.

        Checks memory tier first, then SQLite. Returns None on miss.

        Args:
            text: The raw user message text.
            dialect: Current dialect ("saudi" | "egyptian" | "emirati").

        Returns:
            Cached extraction dict or None.
        """
        key = _cache_key(text, dialect)
        now = time.time()

        with self._lock:
            # Tier 1: memory
            mem_entry = self._memory.get(key)
            if mem_entry is not None:
                value, expires_at = mem_entry
                if now <= expires_at:
                    self._stats["hits_memory"] += 1
                    # Refresh position (LRU)
                    self._memory.pop(key)
                    self._memory[key] = (value, expires_at)
                    return value
                # Expired
                del self._memory[key]

            # Tier 2: SQLite
            with self._open_db() as conn:
                db_value = _db_get(conn, key)
            if db_value is not None:
                self._stats["hits_db"] += 1
                # Promote to memory
                ttl = _ttl_for(db_value)
                self._memory[key] = (db_value, now + ttl)
                self._evict_if_full()
                return db_value

            self._stats["misses"] += 1
            return None

    def set(self, text: str, dialect: str, value: dict[str, Any]) -> None:
        """
        Store an extraction result in both cache tiers.

        Args:
            text: The raw user message text.
            dialect: Dialect used during extraction.
            value: The extraction dict to cache.
        """
        key = _cache_key(text, dialect)
        ttl = _ttl_for(value)
        now = time.time()

        with self._lock:
            self._stats["sets"] += 1

            # Tier 1: memory
            self._memory[key] = (value, now + ttl)
            self._evict_if_full()

            # Tier 2: SQLite
            with self._open_db() as conn:
                _db_set(conn, key, value, ttl)

    def invalidate(self, text: str, dialect: str) -> None:
        """
        Remove a specific entry from both tiers.

        Useful when inventory changes and a cached price would be stale.
        """
        key = _cache_key(text, dialect)
        with self._lock:
            self._memory.pop(key, None)
            with self._open_db() as conn:
                conn.execute(
                    "DELETE FROM extraction_cache WHERE cache_key = ?", (key,)
                )
                conn.commit()

    def purge_expired(self) -> int:
        """
        Evict all expired entries from the SQLite tier.

        Returns:
            Number of rows deleted.
        """
        # Clean memory tier
        now = time.time()
        with self._lock:
            expired = [k for k, (_, exp) in self._memory.items() if now > exp]
            for k in expired:
                del self._memory[k]

            # Clean DB tier
            with self._open_db() as conn:
                return _db_purge_expired(conn)

    @property
    def stats(self) -> dict[str, int]:
        """Return cache hit/miss statistics (copy)."""
        with self._lock:
            return dict(self._stats)

    @property
    def memory_size(self) -> int:
        """Return the number of entries currently in the in-memory tier."""
        with self._lock:
            return len(self._memory)

    # ── Internals ─────────────────────────────────────────────────────────

    def _evict_if_full(self) -> None:
        """Evict the oldest entry when the memory LRU is full."""
        while len(self._memory) > self._max_memory:
            oldest_key = next(iter(self._memory))
            del self._memory[oldest_key]


# ── Module-level singleton ────────────────────────────────────────────────────

# Shared across all GatekeeperAgent instances in the same process.
_global_cache: ExtractionCache | None = None
_global_cache_lock = threading.Lock()


def get_global_cache() -> ExtractionCache:
    """
    Return the process-wide ExtractionCache singleton.

    Thread-safe double-checked locking.
    """
    global _global_cache
    if _global_cache is None:
        with _global_cache_lock:
            if _global_cache is None:
                _global_cache = ExtractionCache()
    return _global_cache
