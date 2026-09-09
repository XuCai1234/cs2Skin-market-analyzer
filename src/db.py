"""
数据库模块 — SQLite 初始化 + 表操作
"""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime

_DB_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "app.db")


def _ensure_dir() -> None:
    d = os.path.dirname(_DB_PATH)
    os.makedirs(d, exist_ok=True)


def get_conn() -> sqlite3.Connection:
    _ensure_dir()
    conn = sqlite3.connect(_DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=10000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db() -> None:
    conn = get_conn()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            is_admin INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS search_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            keyword TEXT NOT NULL,
            result_json TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS favorites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            template_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            current_price REAL,
            steam_price REAL,
            added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id),
            UNIQUE(user_id, template_id)
        );
        CREATE TABLE IF NOT EXISTS price_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            template_id INTEGER NOT NULL,
            price REAL NOT NULL,
            captured_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_history_user ON search_history(user_id, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_fav_user ON favorites(user_id);
        CREATE INDEX IF NOT EXISTS idx_snap_template ON price_snapshots(template_id, captured_at DESC);
    """)
    conn.commit()
    conn.close()


# ── User CRUD ──────────────────────────────────────────────────────


def create_user(username: str, password_hash: str) -> dict | None:
    conn: sqlite3.Connection | None = None
    try:
        conn = get_conn()
        cur = conn.execute(
            "INSERT INTO users (username, password_hash) VALUES (?, ?)",
            (username, password_hash),
        )
        conn.commit()
        uid = cur.lastrowid
        return {"id": uid, "username": username}
    except sqlite3.IntegrityError:
        return None
    finally:
        if conn is not None:
            conn.close()


def get_user_by_username(username: str) -> dict | None:
    conn = get_conn()
    row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_user_by_id(user_id: int) -> dict | None:
    conn = get_conn()
    row = conn.execute("SELECT id, username, is_admin, created_at FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


# ── Search History ──────────────────────────────────────────────────


def add_history(user_id: int, keyword: str, result_json: str = "") -> None:
    conn = get_conn()
    # 删除同一个用户对同一关键词的旧记录，保证每个关键词只保留最新一条
    conn.execute(
        "DELETE FROM search_history WHERE user_id = ? AND keyword = ?",
        (user_id, keyword),
    )
    conn.execute(
        "INSERT INTO search_history (user_id, keyword, result_json) VALUES (?, ?, ?)",
        (user_id, keyword, result_json),
    )
    conn.commit()
    conn.close()


def get_history(user_id: int, limit: int = 50) -> list[dict]:
    conn = get_conn()
    rows = conn.execute(
        "SELECT id, keyword, created_at FROM search_history WHERE user_id = ? ORDER BY created_at DESC LIMIT ?",
        (user_id, limit),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ── Favorites ───────────────────────────────────────────────────────


def add_favorite(user_id: int, template_id: int, name: str, current_price: float = 0, steam_price: float = 0) -> bool:
    conn: sqlite3.Connection | None = None
    try:
        conn = get_conn()
        conn.execute(
            "INSERT INTO favorites (user_id, template_id, name, current_price, steam_price) VALUES (?, ?, ?, ?, ?)",
            (user_id, template_id, name, current_price, steam_price),
        )
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        return False
    finally:
        if conn is not None:
            conn.close()


def remove_favorite(user_id: int, template_id: int) -> None:
    conn = get_conn()
    conn.execute("DELETE FROM favorites WHERE user_id = ? AND template_id = ?", (user_id, template_id))
    conn.commit()
    conn.close()


def is_favorited(user_id: int, template_id: int) -> bool:
    conn = get_conn()
    row = conn.execute(
        "SELECT 1 FROM favorites WHERE user_id = ? AND template_id = ?", (user_id, template_id)
    ).fetchone()
    conn.close()
    return row is not None


def get_favorites(user_id: int) -> list[dict]:
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM favorites WHERE user_id = ? ORDER BY added_at DESC", (user_id,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ── Price Snapshots ──────────────────────────────────────────────────


def add_snapshot(template_id: int, price: float) -> None:
    conn = get_conn()
    conn.execute("INSERT INTO price_snapshots (template_id, price) VALUES (?, ?)", (template_id, price))
    conn.commit()
    conn.close()


def get_snapshots(template_ids: list[int], hours: int = 168) -> list[dict]:
    """获取最近 N 小时的快照"""
    if not template_ids:
        return []
    conn = get_conn()
    placeholders = ",".join("?" for _ in template_ids)
    rows = conn.execute(
        f"SELECT template_id, price, captured_at FROM price_snapshots "
        f"WHERE template_id IN ({placeholders}) "
        f"AND captured_at >= datetime('now', '-{hours} hours') "
        f"ORDER BY captured_at ASC",
        template_ids,
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]
