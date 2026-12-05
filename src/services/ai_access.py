"""跨 worker 的 AI 配额、并发锁、缓存和短期限流。"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from src import db

SHANGHAI = timezone(timedelta(hours=8), name="Asia/Shanghai")


def anonymous_subject_id(client_ip: str) -> int:
    """把匿名访问者的 IP 映射成负数 subject。

    真实用户 id 恒为正数，负数因此不会与任何账号的额度冲突；同一 IP
    每天复用同一个 subject，额度、并发锁和限流都按 IP 生效。
    """
    digest = hashlib.sha256(f"ai-anon:{client_ip}".encode("utf-8")).digest()
    return -1 - int.from_bytes(digest[:4], "big") % (2**31)


@dataclass(frozen=True)
class QuotaState:
    allowed: bool
    user_id: int
    usage_date: str
    limit: int
    used: int
    reserved: int
    remaining: int
    reset_at: str
    token: str | None = None

    def to_dict(self) -> dict[str, int | str]:
        return {
            "daily_limit": self.limit,
            "used": self.used,
            "remaining": self.remaining,
            "reset_at": self.reset_at,
        }


class AIAccessStore:
    """使用 SQLite 事务保证多 Gunicorn worker 共享安全状态。"""

    @staticmethod
    def _local_now(now: datetime | None = None) -> datetime:
        if now is None:
            return datetime.now(SHANGHAI)
        if now.tzinfo is None:
            return now.replace(tzinfo=SHANGHAI)
        return now.astimezone(SHANGHAI)

    @classmethod
    def _quota_coordinates(cls, now: datetime | None) -> tuple[datetime, str, str]:
        local_now = cls._local_now(now)
        usage_date = local_now.date().isoformat()
        reset = (local_now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        return local_now, usage_date, reset.isoformat()

    def get_daily_quota(self, user_id: int, *, limit: int, now: datetime | None = None) -> QuotaState:
        _, usage_date, reset_at = self._quota_coordinates(now)
        conn = db.get_conn()
        row = conn.execute(
            "SELECT used_count, reserved_count FROM ai_daily_usage WHERE user_id = ? AND usage_date = ?",
            (user_id, usage_date),
        ).fetchone()
        conn.close()
        used = int(row["used_count"]) if row else 0
        reserved = int(row["reserved_count"]) if row else 0
        return QuotaState(
            allowed=used + reserved < limit,
            user_id=user_id,
            usage_date=usage_date,
            limit=limit,
            used=used,
            reserved=reserved,
            remaining=max(limit - used - reserved, 0),
            reset_at=reset_at,
        )

    def reserve_daily_quota(self, user_id: int, *, limit: int, now: datetime | None = None) -> QuotaState:
        local_now, usage_date, reset_at = self._quota_coordinates(now)
        conn = db.get_conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            stale_before = local_now.timestamp() - 120
            stale = conn.execute(
                """SELECT user_id, usage_date, COUNT(*) AS reservation_count
                   FROM ai_quota_reservations WHERE created_at < ?
                   GROUP BY user_id, usage_date""",
                (stale_before,),
            ).fetchall()
            for row in stale:
                conn.execute(
                    """UPDATE ai_daily_usage
                       SET reserved_count = MAX(reserved_count - ?, 0)
                       WHERE user_id = ? AND usage_date = ?""",
                    (row["reservation_count"], row["user_id"], row["usage_date"]),
                )
            conn.execute(
                "DELETE FROM ai_quota_reservations WHERE created_at < ?", (stale_before,)
            )
            conn.execute(
                "INSERT OR IGNORE INTO ai_daily_usage(user_id, usage_date) VALUES (?, ?)",
                (user_id, usage_date),
            )
            row = conn.execute(
                "SELECT used_count, reserved_count FROM ai_daily_usage WHERE user_id = ? AND usage_date = ?",
                (user_id, usage_date),
            ).fetchone()
            used = int(row["used_count"])
            reserved = int(row["reserved_count"])
            if used + reserved >= limit:
                conn.commit()
                return QuotaState(False, user_id, usage_date, limit, used, reserved, 0, reset_at)
            token = secrets.token_urlsafe(24)
            conn.execute(
                "UPDATE ai_daily_usage SET reserved_count = reserved_count + 1 WHERE user_id = ? AND usage_date = ?",
                (user_id, usage_date),
            )
            conn.execute(
                "INSERT INTO ai_quota_reservations(token, user_id, usage_date, created_at) VALUES (?, ?, ?, ?)",
                (token, user_id, usage_date, local_now.timestamp()),
            )
            conn.commit()
            return QuotaState(
                True, user_id, usage_date, limit, used, reserved + 1,
                max(limit - used - reserved - 1, 0), reset_at, token,
            )
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def finish_daily_quota(self, reservation: QuotaState, *, success: bool) -> None:
        if not reservation.token:
            return
        conn = db.get_conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT user_id, usage_date FROM ai_quota_reservations WHERE token = ?",
                (reservation.token,),
            ).fetchone()
            if row:
                conn.execute("DELETE FROM ai_quota_reservations WHERE token = ?", (reservation.token,))
                conn.execute(
                    """UPDATE ai_daily_usage
                       SET reserved_count = MAX(reserved_count - 1, 0),
                           used_count = used_count + ?
                       WHERE user_id = ? AND usage_date = ?""",
                    (1 if success else 0, row["user_id"], row["usage_date"]),
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def acquire_slot(
        self,
        user_id: int,
        *,
        global_limit: int,
        now: datetime | None = None,
        stale_seconds: int = 90,
    ) -> bool:
        timestamp = self._local_now(now).timestamp()
        conn = db.get_conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM ai_active_requests WHERE acquired_at < ?", (timestamp - stale_seconds,))
            if conn.execute("SELECT 1 FROM ai_active_requests WHERE user_id = ?", (user_id,)).fetchone():
                conn.commit()
                return False
            active = int(conn.execute("SELECT COUNT(*) FROM ai_active_requests").fetchone()[0])
            if active >= global_limit:
                conn.commit()
                return False
            conn.execute(
                "INSERT INTO ai_active_requests(user_id, acquired_at) VALUES (?, ?)",
                (user_id, timestamp),
            )
            conn.commit()
            return True
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def release_slot(user_id: int) -> None:
        conn = db.get_conn()
        conn.execute("DELETE FROM ai_active_requests WHERE user_id = ?", (user_id,))
        conn.commit()
        conn.close()

    def consume_rate_limit(
        self,
        rate_key: str,
        *,
        limit: int,
        window_seconds: int,
        now: datetime | None = None,
    ) -> bool:
        timestamp = self._local_now(now).timestamp()
        bucket = int(timestamp // window_seconds)
        conn = db.get_conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM security_rate_limits WHERE expires_at < ?", (timestamp,))
            row = conn.execute(
                "SELECT count FROM security_rate_limits WHERE rate_key = ? AND bucket = ?",
                (rate_key, bucket),
            ).fetchone()
            count = int(row["count"]) if row else 0
            if count >= limit:
                conn.commit()
                return False
            conn.execute(
                """INSERT INTO security_rate_limits(rate_key, bucket, count, expires_at)
                   VALUES (?, ?, 1, ?)
                   ON CONFLICT(rate_key, bucket) DO UPDATE SET count = count + 1""",
                (rate_key, bucket, (bucket + 1) * window_seconds),
            )
            conn.commit()
            return True
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def put_cached_report(
        cache_key: str,
        payload: dict[str, Any],
        *,
        ttl_seconds: int,
        now: datetime | None = None,
    ) -> None:
        local_now = AIAccessStore._local_now(now)
        conn = db.get_conn()
        conn.execute(
            """INSERT INTO ai_report_cache(cache_key, payload_json, expires_at)
               VALUES (?, ?, ?)
               ON CONFLICT(cache_key) DO UPDATE SET payload_json = excluded.payload_json,
                   expires_at = excluded.expires_at""",
            (cache_key, json.dumps(payload, ensure_ascii=False), local_now.timestamp() + ttl_seconds),
        )
        conn.commit()
        conn.close()

    @staticmethod
    def get_cached_report(cache_key: str, *, now: datetime | None = None) -> dict[str, Any] | None:
        timestamp = AIAccessStore._local_now(now).timestamp()
        conn = db.get_conn()
        row = conn.execute(
            "SELECT payload_json FROM ai_report_cache WHERE cache_key = ? AND expires_at > ?",
            (cache_key, timestamp),
        ).fetchone()
        conn.close()
        return json.loads(row["payload_json"]) if row else None

    @staticmethod
    def save_context(payload: dict[str, Any], *, ttl_seconds: int = 900) -> str:
        context_id = secrets.token_urlsafe(32)
        now = datetime.now(SHANGHAI).timestamp()
        conn = db.get_conn()
        conn.execute("DELETE FROM ai_analysis_contexts WHERE expires_at < ?", (now,))
        conn.execute(
            "INSERT INTO ai_analysis_contexts(context_id, payload_json, expires_at) VALUES (?, ?, ?)",
            (context_id, json.dumps(payload, ensure_ascii=False, default=str), now + ttl_seconds),
        )
        conn.commit()
        conn.close()
        return context_id

    @staticmethod
    def get_context(context_id: str) -> dict[str, Any] | None:
        now = datetime.now(SHANGHAI).timestamp()
        conn = db.get_conn()
        row = conn.execute(
            "SELECT payload_json FROM ai_analysis_contexts WHERE context_id = ? AND expires_at > ?",
            (context_id, now),
        ).fetchone()
        conn.close()
        return json.loads(row["payload_json"]) if row else None

    @staticmethod
    def save_captcha(answer_digest: str, *, ttl_seconds: int = 300) -> str:
        challenge_id = secrets.token_urlsafe(24)
        now = datetime.now(SHANGHAI).timestamp()
        conn = db.get_conn()
        conn.execute("DELETE FROM registration_captchas WHERE expires_at < ?", (now,))
        conn.execute(
            "INSERT INTO registration_captchas(challenge_id, answer_digest, expires_at) VALUES (?, ?, ?)",
            (challenge_id, answer_digest, now + ttl_seconds),
        )
        conn.commit()
        conn.close()
        return challenge_id

    @staticmethod
    def consume_captcha(challenge_id: str, answer_digest: str) -> bool:
        now = datetime.now(SHANGHAI).timestamp()
        conn = db.get_conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT answer_digest, expires_at FROM registration_captchas WHERE challenge_id = ?",
                (challenge_id,),
            ).fetchone()
            conn.execute("DELETE FROM registration_captchas WHERE challenge_id = ?", (challenge_id,))
            conn.commit()
            return bool(
                row
                and float(row["expires_at"]) >= now
                and hmac.compare_digest(str(row["answer_digest"]), answer_digest)
            )
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
