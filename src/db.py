"""
数据库模块 — SQLite 初始化 + 表操作
"""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone

def _resolve_db_path() -> str:
    """解析 SQLite DATABASE_URL；未配置时保持旧数据库位置不变。"""
    database_url = os.environ.get("DATABASE_URL", "")
    if database_url.startswith("sqlite:///"):
        path = database_url.removeprefix("sqlite:///")
        if os.path.isabs(path):
            return path
        return os.path.abspath(os.path.join(os.path.dirname(__file__), "..", path))
    return os.path.join(os.path.dirname(__file__), "..", "data", "app.db")


_DB_PATH = _resolve_db_path()


def _ensure_dir() -> None:
    d = os.path.dirname(_DB_PATH)
    os.makedirs(d, exist_ok=True)


def get_conn() -> sqlite3.Connection:
    _ensure_dir()
    conn = sqlite3.connect(_DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=10000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db() -> None:
    conn = get_conn()
    # journal_mode 是数据库持久属性，只需初始化时设置；逐连接设置可能争用写锁。
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            is_admin INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS admin_audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            admin_user_id INTEGER,
            admin_username TEXT NOT NULL,
            action TEXT NOT NULL,
            target_user_id INTEGER,
            target_username TEXT,
            details_json TEXT NOT NULL DEFAULT '{}',
            ip_address TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS service_heartbeats (
            service_name TEXT PRIMARY KEY,
            status TEXT NOT NULL,
            last_seen_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_success_at TIMESTAMP,
            last_error TEXT,
            metadata_json TEXT NOT NULL DEFAULT '{}'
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
        CREATE TABLE IF NOT EXISTS tracked_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            item_name TEXT NOT NULL,
            market_hash_name TEXT NOT NULL UNIQUE,
            template_id INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_updated_at TIMESTAMP,
            enabled INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS price_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            item_name TEXT NOT NULL,
            market_hash_name TEXT NOT NULL,
            price REAL NOT NULL,
            lowest_price REAL,
            listing_count INTEGER,
            volume REAL,
            source TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(market_hash_name, created_at)
        );
        CREATE TABLE IF NOT EXISTS price_history_hourly (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            item_name TEXT NOT NULL,
            market_hash_name TEXT NOT NULL,
            price REAL NOT NULL,
            listing_count INTEGER,
            transaction_amount REAL,
            transaction_count INTEGER,
            source TEXT NOT NULL,
            created_at TIMESTAMP NOT NULL,
            UNIQUE(market_hash_name, created_at)
        );
        CREATE TABLE IF NOT EXISTS history_backfill_jobs (
            market_hash_name TEXT PRIMARY KEY,
            item_name TEXT NOT NULL,
            status TEXT NOT NULL,
            available_days INTEGER NOT NULL DEFAULT 0,
            expected_points INTEGER,
            inserted_points INTEGER NOT NULL DEFAULT 0,
            error_message TEXT,
            requested_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            started_at TIMESTAMP,
            finished_at TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            sync_version INTEGER NOT NULL DEFAULT 0,
            attempts INTEGER NOT NULL DEFAULT 0,
            source TEXT,
            degraded_reason TEXT
        );
        CREATE TABLE IF NOT EXISTS opportunity_snapshots (
            market_hash_name TEXT PRIMARY KEY,
            item_name TEXT NOT NULL,
            template_id INTEGER NOT NULL DEFAULT 0,
            payload_json TEXT NOT NULL,
            score INTEGER NOT NULL DEFAULT 0,
            confidence INTEGER NOT NULL DEFAULT 0,
            eligible INTEGER NOT NULL DEFAULT 0,
            category TEXT NOT NULL DEFAULT 'overall',
            current_price REAL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS ai_daily_usage (
            user_id INTEGER NOT NULL,
            usage_date TEXT NOT NULL,
            used_count INTEGER NOT NULL DEFAULT 0,
            reserved_count INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (user_id, usage_date)
        );
        CREATE TABLE IF NOT EXISTS ai_quota_reservations (
            token TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            usage_date TEXT NOT NULL,
            created_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS ai_report_cache (
            cache_key TEXT PRIMARY KEY,
            payload_json TEXT NOT NULL,
            expires_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS ai_active_requests (
            user_id INTEGER PRIMARY KEY,
            acquired_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS security_rate_limits (
            rate_key TEXT NOT NULL,
            bucket INTEGER NOT NULL,
            count INTEGER NOT NULL DEFAULT 0,
            expires_at REAL NOT NULL,
            PRIMARY KEY (rate_key, bucket)
        );
        CREATE TABLE IF NOT EXISTS ai_analysis_contexts (
            context_id TEXT PRIMARY KEY,
            payload_json TEXT NOT NULL,
            expires_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS registration_captchas (
            challenge_id TEXT PRIMARY KEY,
            answer_digest TEXT NOT NULL,
            expires_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS valve_updates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL,
            external_id TEXT NOT NULL,
            title TEXT NOT NULL,
            url TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            summary TEXT NOT NULL DEFAULT '',
            ai_analysis TEXT,
            impact_level TEXT,
            score INTEGER,
            tags_json TEXT NOT NULL DEFAULT '[]',
            published_at TIMESTAMP,
            fetched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            notified INTEGER NOT NULL DEFAULT 0,
            UNIQUE(source, external_id)
        );
        CREATE INDEX IF NOT EXISTS idx_history_user ON search_history(user_id, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_fav_user ON favorites(user_id);
        CREATE INDEX IF NOT EXISTS idx_snap_template ON price_snapshots(template_id, captured_at DESC);
        CREATE INDEX IF NOT EXISTS idx_tracked_enabled ON tracked_items(enabled, last_updated_at);
        CREATE INDEX IF NOT EXISTS idx_price_history_market_created
            ON price_history(market_hash_name, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_price_history_hourly_market_created
            ON price_history_hourly(market_hash_name, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_opportunity_rank
            ON opportunity_snapshots(eligible DESC, score DESC, confidence DESC);
        CREATE INDEX IF NOT EXISTS idx_ai_context_expiry
            ON ai_analysis_contexts(expires_at);
        CREATE INDEX IF NOT EXISTS idx_admin_audit_created
            ON admin_audit_log(created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_valve_updates_fetched
            ON valve_updates(fetched_at DESC);
        CREATE INDEX IF NOT EXISTS idx_valve_updates_notified
            ON valve_updates(notified, impact_level);
    """)
    favorite_columns = {
        row["name"] for row in conn.execute("PRAGMA table_info(favorites)").fetchall()
    }
    if "market_hash_name" not in favorite_columns:
        conn.execute("ALTER TABLE favorites ADD COLUMN market_hash_name TEXT")
    user_columns = {
        row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()
    }
    for column, definition in (
        ("status", "TEXT NOT NULL DEFAULT 'active'"),
        ("suspension_reason", "TEXT"),
        ("suspended_at", "TIMESTAMP"),
        ("last_login_at", "TIMESTAMP"),
        ("must_change_password", "INTEGER NOT NULL DEFAULT 0"),
    ):
        if column not in user_columns:
            conn.execute(f"ALTER TABLE users ADD COLUMN {column} {definition}")
    tracked_columns = {
        row["name"] for row in conn.execute("PRAGMA table_info(tracked_items)").fetchall()
    }
    if "canonical_platform" not in tracked_columns:
        conn.execute("ALTER TABLE tracked_items ADD COLUMN canonical_platform TEXT")
    if "template_id" not in tracked_columns:
        conn.execute("ALTER TABLE tracked_items ADD COLUMN template_id INTEGER NOT NULL DEFAULT 0")
    history_job_columns = {
        row["name"] for row in conn.execute("PRAGMA table_info(history_backfill_jobs)").fetchall()
    }
    if "sync_version" not in history_job_columns:
        conn.execute(
            "ALTER TABLE history_backfill_jobs ADD COLUMN sync_version INTEGER NOT NULL DEFAULT 0"
        )
    # source / degraded_reason 记录「这次同步真正落盘的是哪种口径」，
    # 读取侧不再用「数据新不新」反推退化。
    for column in ("source", "degraded_reason"):
        if column not in history_job_columns:
            conn.execute(f"ALTER TABLE history_backfill_jobs ADD COLUMN {column} TEXT")
    if "attempts" not in history_job_columns:
        conn.execute(
            "ALTER TABLE history_backfill_jobs ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0"
        )
    hourly_columns = {
        row["name"] for row in conn.execute("PRAGMA table_info(price_history_hourly)").fetchall()
    }
    if "transaction_amount" not in hourly_columns:
        conn.execute("ALTER TABLE price_history_hourly ADD COLUMN transaction_amount REAL")
    if "transaction_count" not in hourly_columns:
        conn.execute("ALTER TABLE price_history_hourly ADD COLUMN transaction_count INTEGER")
    conn.commit()
    conn.close()


def update_service_heartbeat(
    service_name: str,
    *,
    status: str,
    succeeded: bool = False,
    error: str | None = None,
    metadata: dict | None = None,
) -> None:
    """Persist a collector heartbeat without storing credentials or tracebacks."""
    safe_error = (error or "")[:500] or None
    conn = get_conn()
    conn.execute(
        """INSERT INTO service_heartbeats(
               service_name, status, last_seen_at, last_success_at, last_error, metadata_json
           ) VALUES (?, ?, CURRENT_TIMESTAMP,
                     CASE WHEN ? THEN CURRENT_TIMESTAMP ELSE NULL END, ?, ?)
           ON CONFLICT(service_name) DO UPDATE SET
               status = excluded.status,
               last_seen_at = CURRENT_TIMESTAMP,
               last_success_at = CASE WHEN ? THEN CURRENT_TIMESTAMP ELSE service_heartbeats.last_success_at END,
               last_error = excluded.last_error,
               metadata_json = excluded.metadata_json""",
        (
            service_name,
            status,
            int(succeeded),
            safe_error,
            json.dumps(metadata or {}, ensure_ascii=False),
            int(succeeded),
        ),
    )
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
    row = conn.execute(
        """SELECT id, username, is_admin, status, created_at, last_login_at,
                  must_change_password
           FROM users WHERE id = ?""",
        (user_id,),
    ).fetchone()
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
        "SELECT id, keyword, result_json, created_at FROM search_history WHERE user_id = ? ORDER BY created_at DESC LIMIT ?",
        (user_id, limit),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def clear_history(user_id: int) -> int:
    conn = get_conn()
    cursor = conn.execute("DELETE FROM search_history WHERE user_id = ?", (user_id,))
    conn.commit()
    deleted = cursor.rowcount
    conn.close()
    return deleted


# ── Favorites ───────────────────────────────────────────────────────


def add_favorite(
    user_id: int,
    template_id: int,
    name: str,
    current_price: float = 0,
    steam_price: float = 0,
    market_hash_name: str | None = None,
) -> bool:
    conn: sqlite3.Connection | None = None
    try:
        conn = get_conn()
        conn.execute(
            "INSERT INTO favorites (user_id, template_id, name, current_price, steam_price, market_hash_name) VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, template_id, name, current_price, steam_price, market_hash_name),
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


# ── V5 Market History ──────────────────────────────────────────────


def track_item(
    item_name: str,
    market_hash_name: str,
    canonical_platform: str | None = None,
    template_id: int = 0,
) -> dict:
    """创建或读取监控商品；同一市场名只会保留一条记录。"""
    conn = get_conn()
    conn.execute(
        """
        INSERT INTO tracked_items (item_name, market_hash_name, canonical_platform, template_id)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(market_hash_name) DO UPDATE SET
            item_name = excluded.item_name,
            canonical_platform = COALESCE(tracked_items.canonical_platform, excluded.canonical_platform),
            template_id = CASE WHEN excluded.template_id > 0 THEN excluded.template_id ELSE tracked_items.template_id END
        """,
        (item_name, market_hash_name, canonical_platform, template_id),
    )
    conn.commit()
    row = conn.execute(
        "SELECT * FROM tracked_items WHERE market_hash_name = ?", (market_hash_name,)
    ).fetchone()
    conn.close()
    return dict(row)


def get_tracked_item(market_hash_name: str) -> dict | None:
    conn = get_conn()
    row = conn.execute(
        "SELECT * FROM tracked_items WHERE market_hash_name = ?", (market_hash_name,)
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def get_tracked_items(enabled_only: bool = True) -> list[dict]:
    conn = get_conn()
    query = "SELECT * FROM tracked_items"
    if enabled_only:
        query += " WHERE enabled = 1"
    query += " ORDER BY last_updated_at IS NULL DESC, last_updated_at ASC"
    rows = conn.execute(query).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def add_price_history(
    item_name: str,
    market_hash_name: str,
    price: float,
    *,
    lowest_price: float | None = None,
    listing_count: int | None = None,
    volume: float | None = None,
    source: str = "steamdt",
    created_at: str | None = None,
) -> bool:
    """写入行情快照；相同商品与时间戳的记录会被忽略。"""
    conn = get_conn()
    if created_at is None:
        cursor = conn.execute(
            """
            INSERT OR IGNORE INTO price_history
                (item_name, market_hash_name, price, lowest_price, listing_count, volume, source)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (item_name, market_hash_name, price, lowest_price, listing_count, volume, source),
        )
    else:
        cursor = conn.execute(
            """
            INSERT OR IGNORE INTO price_history
                (item_name, market_hash_name, price, lowest_price, listing_count, volume, source, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (item_name, market_hash_name, price, lowest_price, listing_count, volume, source, created_at),
        )
    conn.commit()
    conn.close()
    return cursor.rowcount > 0


def get_price_history(market_hash_name: str, days: int = 30) -> list[dict]:
    """按时间正序返回指定商品的本地行情历史。"""
    conn = get_conn()
    rows = conn.execute(
        """
        SELECT item_name, market_hash_name, price, lowest_price, listing_count, volume, source, created_at
        FROM price_history
        WHERE market_hash_name = ?
          AND created_at >= datetime('now', ?)
        ORDER BY created_at ASC
        """,
        (market_hash_name, f"-{max(days, 1)} days"),
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def add_hourly_price_history_batch(
    item_name: str,
    market_hash_name: str,
    points: list[tuple[str, float, int, float | None, int | None]],
    *,
    source: str = "steamdt_web_trend:all:hourly",
) -> int:
    """在单个事务中写入小时走势，返回新增行数。"""
    if not points:
        return 0
    conn = get_conn()
    before = conn.total_changes
    conn.executemany(
        """
        INSERT INTO price_history_hourly
            (item_name, market_hash_name, price, listing_count,
             transaction_amount, transaction_count, source, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(market_hash_name, created_at) DO UPDATE SET
            item_name = excluded.item_name,
            price = excluded.price,
            listing_count = excluded.listing_count,
            transaction_amount = excluded.transaction_amount,
            transaction_count = excluded.transaction_count,
            source = excluded.source
        """,
        [
            (item_name, market_hash_name, price, listing_count,
             transaction_amount, transaction_count, source, created_at)
            for created_at, price, listing_count, transaction_amount, transaction_count in points
        ],
    )
    conn.commit()
    inserted = conn.total_changes - before
    conn.close()
    return inserted


def upsert_synchronized_price_history_batch(
    item_name: str,
    market_hash_name: str,
    points: list[tuple[str, float, int]],
    *,
    source: str = "steamdt_web_trend:all",
) -> int:
    """批量写入日走势；同日旧 K 线存在时补齐价格与在售数量。"""
    if not points:
        return 0
    conn = get_conn()
    before = conn.total_changes
    conn.executemany(
        """
        INSERT INTO price_history
            (item_name, market_hash_name, price, listing_count, source, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(market_hash_name, created_at) DO UPDATE SET
            item_name = excluded.item_name,
            price = excluded.price,
            listing_count = excluded.listing_count,
            source = excluded.source
        """,
        [
            (item_name, market_hash_name, price, listing_count, source, created_at)
            for created_at, price, listing_count in points
        ],
    )
    conn.commit()
    changed = conn.total_changes - before
    conn.close()
    return changed


def get_hourly_price_history(market_hash_name: str, days: int = 90) -> list[dict]:
    """按时间正序返回小时走势，最多用于近 90 日图。"""
    conn = get_conn()
    rows = conn.execute(
        """
        SELECT item_name, market_hash_name, price, listing_count,
               transaction_amount, transaction_count, source, created_at
        FROM price_history_hourly
        WHERE market_hash_name = ?
          AND created_at >= datetime('now', ?)
          AND created_at <= datetime('now', '+5 minutes')
        ORDER BY created_at ASC
        """,
        (market_hash_name, f"-{min(max(days, 1), 90)} days"),
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def get_hourly_transaction_summary(market_hash_name: str, hours: int = 24) -> dict | None:
    """汇总 SteamDT 小时趋势中的推算成交数据；无有效点时返回 None。"""
    conn = get_conn()
    row = conn.execute(
        """
        SELECT SUM(transaction_amount) AS transaction_amount,
               SUM(transaction_count) AS transaction_count,
               COUNT(transaction_count) AS observed_hours,
               MAX(created_at) AS as_of
        FROM price_history_hourly
        WHERE market_hash_name = ?
          AND created_at >= datetime('now', ?)
          AND created_at <= datetime('now', '+5 minutes')
        """,
        (market_hash_name, f"-{max(hours, 1)} hours"),
    ).fetchone()
    conn.close()
    if not row or int(row["observed_hours"] or 0) == 0:
        return None
    return dict(row)


def get_hourly_price_history_count(market_hash_name: str, days: int = 90) -> int:
    """返回近期唯一小时快照数，用于检测不完整的同步任务。"""
    conn = get_conn()
    row = conn.execute(
        """
        SELECT COUNT(DISTINCT strftime('%Y-%m-%d %H', created_at))
        FROM price_history_hourly
        WHERE market_hash_name = ?
          AND created_at >= datetime('now', ?)
        """,
        (market_hash_name, f"-{min(max(days, 1), 90)} days"),
    ).fetchone()
    conn.close()
    return int(row[0] or 0)


def get_price_history_day_count(market_hash_name: str, days: int = 365) -> int:
    conn = get_conn()
    row = conn.execute(
        """SELECT COUNT(DISTINCT date(created_at)) FROM price_history
           WHERE market_hash_name = ? AND created_at >= datetime('now', ?)""",
        (market_hash_name, f"-{max(days, 1)} days"),
    ).fetchone()
    conn.close()
    return min(int(row[0] or 0), max(days, 1))


def get_listing_history_day_count(market_hash_name: str, days: int = 365) -> int:
    """返回同时具备真实在售数量的历史天数。"""
    conn = get_conn()
    row = conn.execute(
        """SELECT COUNT(DISTINCT date(created_at)) FROM price_history
           WHERE market_hash_name = ? AND listing_count IS NOT NULL
             AND created_at >= datetime('now', ?)""",
        (market_hash_name, f"-{max(days, 1)} days"),
    ).fetchone()
    conn.close()
    return min(int(row[0] or 0), max(days, 1))


def get_latest_synchronized_history_at(market_hash_name: str) -> str | None:
    """返回同步历史（SteamDT 网站趋势口径）最新一个数据点的时间。

    与 ``history_backfill_jobs`` 的 ``finished_at`` 不同，这里看的是真正落盘的
    数据尾部：任务即使「完成」，也可能退化成单平台价格 K 线而没有同步点。
    """
    conn = get_conn()
    row = conn.execute(
        """SELECT MAX(created_at) FROM price_history
           WHERE market_hash_name = ? AND source LIKE 'steamdt_web_trend%'""",
        (market_hash_name,),
    ).fetchone()
    conn.close()
    return str(row[0]) if row and row[0] else None


def get_latest_snapshot_listing_at(market_hash_name: str) -> str | None:
    """返回本机快照（``steamdt:<平台>``，值已是全平台合计）里最新的在售数量时间。

    ``steamdt_web_trend`` / ``steamdt_kline`` 不以 ``steamdt:`` 开头，天然被排除：
    这里要的是「每次分析/采集写入的那条快照」，不是同步历史或 K 线。
    """
    conn = get_conn()
    row = conn.execute(
        """SELECT MAX(created_at) FROM price_history
           WHERE market_hash_name = ? AND source LIKE 'steamdt:%'
             AND listing_count IS NOT NULL"""
        , (market_hash_name,),
    ).fetchone()
    conn.close()
    return str(row[0]) if row and row[0] else None


def get_history_backfill_job(market_hash_name: str) -> dict | None:
    conn = get_conn()
    row = conn.execute(
        "SELECT * FROM history_backfill_jobs WHERE market_hash_name = ?", (market_hash_name,)
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def queue_history_backfill(
    item_name: str, market_hash_name: str, available_days: int,
    *, retry: bool = False, reset_attempts: bool = False,
) -> dict:
    conn = get_conn()
    row = conn.execute(
        "SELECT * FROM history_backfill_jobs WHERE market_hash_name = ?", (market_hash_name,)
    ).fetchone()
    if row is None:
        conn.execute(
            "INSERT OR IGNORE INTO history_backfill_jobs (market_hash_name, item_name, status, available_days) VALUES (?, ?, 'queued', ?)",
            (market_hash_name, item_name, available_days),
        )
    # 旧版固定请求 Steam K 线，某些饰品会被错误标记为“完成 0 条”。
    # 对这类空任务自动重新排队；新逻辑会尝试当前有效报价平台。
    auto_retry_empty = (
        row is not None
        and row["status"] == "completed"
        and int(row["sync_version"] or 0) == 0
        and int(row["expected_points"] or 0) == 0
        and available_days <= 1
    )
    stale_running = False
    if row is not None and row["status"] == "running":
        try:
            stale_running = datetime.fromisoformat(row["started_at"]).replace(tzinfo=timezone.utc) < datetime.now(timezone.utc) - timedelta(hours=1)
        except (TypeError, ValueError):
            stale_running = True
    if row is not None and (retry or auto_retry_empty or stale_running) and (row["status"] != "running" or stale_running):
        conn.execute(
            """UPDATE history_backfill_jobs SET item_name = ?, status = 'queued', available_days = ?,
               expected_points = NULL, inserted_points = 0, error_message = NULL,
               source = NULL, degraded_reason = NULL,
               requested_at = CURRENT_TIMESTAMP, started_at = NULL, finished_at = NULL,
               updated_at = CURRENT_TIMESTAMP WHERE market_hash_name = ? AND status = ?""",
            (item_name, available_days, market_hash_name, row["status"]),
        )
        if reset_attempts:
            # 人工「重试同步」重新给满重试预算，不受自动退避上限影响。
            conn.execute(
                "UPDATE history_backfill_jobs SET attempts = 0 WHERE market_hash_name = ?",
                (market_hash_name,),
            )
    conn.commit()
    result = conn.execute(
        "SELECT * FROM history_backfill_jobs WHERE market_hash_name = ?", (market_hash_name,)
    ).fetchone()
    conn.close()
    return dict(result)


def claim_history_backfill(market_hash_name: str) -> dict | None:
    conn = get_conn()
    cursor = conn.execute(
        """UPDATE history_backfill_jobs SET status = 'running', started_at = CURRENT_TIMESTAMP,
           finished_at = NULL, error_message = NULL, updated_at = CURRENT_TIMESTAMP
           WHERE market_hash_name = ? AND status = 'queued'""",
        (market_hash_name,),
    )
    conn.commit()
    row = conn.execute(
        "SELECT * FROM history_backfill_jobs WHERE market_hash_name = ?", (market_hash_name,)
    ).fetchone()
    conn.close()
    return dict(row) if cursor.rowcount and row else None


def release_history_backfill(market_hash_name: str) -> None:
    """把尚未真正执行的认领退回 queued（队列满或熔断时用）。"""
    conn = get_conn()
    conn.execute(
        """UPDATE history_backfill_jobs SET status = 'queued', started_at = NULL,
           updated_at = CURRENT_TIMESTAMP
           WHERE market_hash_name = ? AND status = 'running'""",
        (market_hash_name,),
    )
    conn.commit()
    conn.close()


def release_stale_claims(minutes: int = 30) -> int:
    """把进程崩溃留下的 running 任务退回 queued（默认超过 30 分钟）。"""
    conn = get_conn()
    cursor = conn.execute(
        """UPDATE history_backfill_jobs SET status = 'queued', started_at = NULL,
           updated_at = CURRENT_TIMESTAMP
           WHERE status = 'running' AND started_at IS NOT NULL
             AND started_at <= datetime('now', ?)""",
        (f"-{max(int(minutes), 1)} minutes",),
    )
    # 先取 rowcount 再 commit：sqlite3 在 commit 后会重置 cursor 的计数。
    changed = cursor.rowcount
    conn.commit()
    conn.close()
    return changed


def update_history_backfill_job(
    market_hash_name: str, *, status: str | None = None, available_days: int | None = None,
    expected_points: int | None = None, inserted_points: int | None = None,
    error_message: str | None = None, sync_version: int | None = None,
    source: str | None = None, degraded_reason: str | None = None,
    attempts: int | None = None,
    finished: bool = False,
) -> None:
    """更新同步任务；``source`` 传 ``sync``/``kline`` 表示本次落盘口径。"""
    fields = ["updated_at = CURRENT_TIMESTAMP"]
    values: list[object] = []
    for column, value in (("status", status), ("available_days", available_days),
                          ("expected_points", expected_points), ("inserted_points", inserted_points),
                          ("error_message", error_message), ("sync_version", sync_version),
                          ("source", source), ("degraded_reason", degraded_reason),
                          ("attempts", attempts)):
        if value is not None:
            fields.append(f"{column} = ?")
            values.append(value)
    if finished:
        fields.append("finished_at = CURRENT_TIMESTAMP")
    values.append(market_hash_name)
    conn = get_conn()
    conn.execute(f"UPDATE history_backfill_jobs SET {', '.join(fields)} WHERE market_hash_name = ?", values)
    conn.commit()
    conn.close()


def mark_tracked_item_updated(market_hash_name: str) -> None:
    conn = get_conn()
    conn.execute(
        "UPDATE tracked_items SET last_updated_at = CURRENT_TIMESTAMP WHERE market_hash_name = ?",
        (market_hash_name,),
    )
    conn.commit()
    conn.close()


# ── Long-term opportunities ───────────────────────────────────────


def upsert_opportunity_snapshot(
    item_name: str,
    market_hash_name: str,
    payload: dict,
    *,
    template_id: int = 0,
) -> None:
    conn = get_conn()
    conn.execute(
        """
        INSERT INTO opportunity_snapshots
            (market_hash_name, item_name, template_id, payload_json, score,
             confidence, eligible, category, current_price, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(market_hash_name) DO UPDATE SET
            item_name = excluded.item_name,
            template_id = CASE WHEN excluded.template_id > 0 THEN excluded.template_id ELSE opportunity_snapshots.template_id END,
            payload_json = excluded.payload_json,
            score = excluded.score,
            confidence = excluded.confidence,
            eligible = excluded.eligible,
            category = excluded.category,
            current_price = excluded.current_price,
            updated_at = CURRENT_TIMESTAMP
        """,
        (
            market_hash_name,
            item_name,
            template_id,
            json.dumps(payload, ensure_ascii=False),
            int(payload.get("score") or 0),
            int(payload.get("confidence") or 0),
            1 if payload.get("eligible") else 0,
            str(payload.get("category") or "overall"),
            payload.get("current_price"),
        ),
    )
    conn.commit()
    conn.close()


def get_opportunity_snapshots() -> list[dict]:
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM opportunity_snapshots ORDER BY eligible DESC, score DESC, confidence DESC"
    ).fetchall()
    conn.close()
    results = []
    for row in rows:
        item = dict(row)
        try:
            payload = json.loads(item.pop("payload_json"))
        except (TypeError, json.JSONDecodeError):
            continue
        payload.update({
            "name": item["item_name"],
            "market_hash_name": item["market_hash_name"],
            "template_id": item["template_id"],
            "updated_at": item["updated_at"],
        })
        results.append(payload)
    return results


# ── Valve updates (Valve 动向监控) ─────────────────────────────────

# 影响级别优先级：high > medium > low > none
VALVE_IMPACT_RANK: dict[str, int] = {"high": 3, "medium": 2, "low": 1, "none": 0}


def _valve_impact_rank(impact_level: str | None, *, default: int = 2) -> int:
    """把影响级别映射为可比较的优先级；未知值退化为 medium。"""
    return VALVE_IMPACT_RANK.get(str(impact_level or "").strip().lower(), default)


def _valve_update_row_to_dict(row: sqlite3.Row) -> dict:
    """把 valve_updates 行转成 dict，并把 tags_json 解成 tags 列表。"""
    item = dict(row)
    raw_tags = item.pop("tags_json", None)
    try:
        tags = json.loads(raw_tags) if raw_tags else []
    except (TypeError, json.JSONDecodeError):
        tags = []
    if not isinstance(tags, list):
        tags = []
    item["tags"] = [str(tag) for tag in tags]
    return item


def insert_valve_update(
    *,
    source: str,
    external_id: str,
    title: str,
    url: str,
    content_hash: str,
    summary: str = "",
    published_at: str | None = None,
    tags: list[str] | None = None,
) -> int | None:
    """按 (source, external_id) 去重写入一条 Valve 动向；已存在返回 None。"""
    conn: sqlite3.Connection | None = None
    try:
        conn = get_conn()
        cursor = conn.execute(
            """
            INSERT INTO valve_updates
                (source, external_id, title, url, content_hash, summary,
                 tags_json, published_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                source,
                external_id,
                title,
                url,
                content_hash,
                summary or "",
                json.dumps(list(tags or []), ensure_ascii=False),
                published_at,
            ),
        )
        conn.commit()
        return int(cursor.lastrowid)
    except sqlite3.IntegrityError:
        return None
    finally:
        if conn is not None:
            conn.close()


def update_valve_analysis(
    update_id: int,
    *,
    ai_analysis: str,
    impact_level: str,
    score: int,
    tags: list[str] | None = None,
) -> None:
    """写回 AI 研判结果；tags 为 None 时保留原有 tags_json。"""
    conn = get_conn()
    fields = ["ai_analysis = ?", "impact_level = ?", "score = ?"]
    values: list[object] = [ai_analysis, impact_level, int(score)]
    if tags is not None:
        fields.append("tags_json = ?")
        values.append(json.dumps(list(tags), ensure_ascii=False))
    values.append(update_id)
    conn.execute(f"UPDATE valve_updates SET {', '.join(fields)} WHERE id = ?", values)
    conn.commit()
    conn.close()


def list_valve_updates(
    *,
    limit: int = 50,
    offset: int = 0,
    source: str | None = None,
    impact_level: str | None = None,
) -> list[dict]:
    """按 fetched_at DESC 分页返回 Valve 动向，tags_json 解成 tags 列表。"""
    conditions: list[str] = []
    values: list[object] = []
    if source:
        conditions.append("source = ?")
        values.append(source)
    if impact_level:
        conditions.append("impact_level = ?")
        values.append(impact_level)
    query = "SELECT * FROM valve_updates"
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
    query += " ORDER BY fetched_at DESC, id DESC LIMIT ? OFFSET ?"
    values.extend([max(int(limit), 0), max(int(offset), 0)])
    conn = get_conn()
    rows = conn.execute(query, values).fetchall()
    conn.close()
    return [_valve_update_row_to_dict(row) for row in rows]


def get_valve_updates_pending_notify(*, min_impact: str = "medium") -> list[dict]:
    """返回未推送且影响级别不低于 min_impact 的动向，按 fetched_at ASC。"""
    rank = _valve_impact_rank(min_impact)
    conn = get_conn()
    rows = conn.execute(
        """
        SELECT * FROM valve_updates
        WHERE notified = 0
          AND CASE lower(COALESCE(impact_level, ''))
                  WHEN 'high' THEN 3
                  WHEN 'medium' THEN 2
                  WHEN 'low' THEN 1
                  WHEN 'none' THEN 0
                  ELSE -1
              END >= ?
        ORDER BY fetched_at ASC, id ASC
        """,
        (rank,),
    ).fetchall()
    conn.close()
    return [_valve_update_row_to_dict(row) for row in rows]


def mark_valve_updates_notified(ids: list[int]) -> None:
    """把给定 id 标记为已推送；空列表为无副作用操作。"""
    if not ids:
        return
    conn = get_conn()
    conn.executemany(
        "UPDATE valve_updates SET notified = 1 WHERE id = ?",
        [(int(update_id),) for update_id in ids],
    )
    conn.commit()
    conn.close()
