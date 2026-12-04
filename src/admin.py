"""Administrator API and React entry point."""
from __future__ import annotations

import functools
import json
import logging
import os
import secrets
import time
from datetime import datetime, timedelta
from threading import Lock, Thread

from flask import Blueprint, jsonify, request, send_file, session
from werkzeug.security import check_password_hash, generate_password_hash

from src.db import get_conn, get_user_by_id, get_user_by_username
from src.services import history_sync
from src.services.ai_access import SHANGHAI

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")
logger = logging.getLogger(__name__)
_PROJECT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
_BUILT_INDEX = os.path.join(_PROJECT_DIR, "frontend", "dist", "index.html")
_LEGACY_ADMIN = os.path.join(os.path.dirname(__file__), "web", "admin.html")


def _admin_user() -> dict | None:
    uid = session.get("user_id")
    user = get_user_by_id(uid) if uid else None
    return user if user and user.get("is_admin") and user.get("status") == "active" else None


def require_admin(func):
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            return jsonify({"success": False, "error": "请先登录"}), 401
        if not _admin_user():
            return jsonify({"success": False, "error": "无管理员权限"}), 403
        return func(*args, **kwargs)
    return wrapper


def require_admin_write(func):
    @require_admin
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        expected = session.get("admin_csrf_token")
        supplied = request.headers.get("X-CSRF-Token", "")
        if not expected or not supplied or not secrets.compare_digest(str(expected), supplied):
            return jsonify({"success": False, "error": "安全令牌无效，请刷新后台后重试"}), 403
        return func(*args, **kwargs)
    return wrapper


def _confirmed_admin(body: dict) -> dict | None:
    user = _admin_user()
    if not user:
        return None
    full_user = get_user_by_username(user["username"])
    password = str(body.get("admin_password") or "")
    if not full_user or not check_password_hash(full_user["password_hash"], password):
        return None
    return user


def _audit(conn, admin: dict, action: str, *, target_user_id: int | None = None,
           target_username: str | None = None, details: dict | None = None) -> None:
    conn.execute(
        """INSERT INTO admin_audit_log(
               admin_user_id, admin_username, action, target_user_id,
               target_username, details_json, ip_address
           ) VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (admin["id"], admin["username"], action, target_user_id, target_username,
         json.dumps(details or {}, ensure_ascii=False), request.remote_addr or "unknown"),
    )


_valve_refresh_lock = Lock()
_valve_refresh_last_started = 0.0
_valve_refresh_running = False


@admin_bp.route("/api/valve/refresh", methods=["POST"])
@require_admin_write
def trigger_valve_refresh():
    """手动触发一轮 V社动向采集；异步执行，结果写入采集心跳。"""
    global _valve_refresh_running, _valve_refresh_last_started
    now = time.time()
    with _valve_refresh_lock:
        if _valve_refresh_running:
            return jsonify({"success": False, "error": "采集正在进行中，请稍后再试", "error_code": "valve_refresh_busy"}), 409
        remaining = 120 - (now - _valve_refresh_last_started)
        if remaining > 0:
            return jsonify({
                "success": False,
                "error": f"距上次触发不足 2 分钟，请 {int(remaining) + 1} 秒后再试",
                "error_code": "valve_refresh_cooldown",
            }), 429
        _valve_refresh_running = True
        _valve_refresh_last_started = now

    admin = _admin_user()
    try:
        conn = get_conn()
        _audit(conn, admin, "valve_refresh", details={"source": "admin_dashboard"})
        conn.commit()
        conn.close()
    except Exception:
        logger.exception("Failed to audit valve refresh trigger")

    def run() -> None:
        global _valve_refresh_running
        try:
            from src.db import update_service_heartbeat
            from src.services.valve_monitor_service import check_updates

            result = check_updates()
            errors = [str(item) for item in result.get("errors", [])]
            ai_degraded = int(result.get("ai_degraded", 0) or 0)
            if ai_degraded:
                errors.append(f"{ai_degraded} 条未经过 AI 研判（DeepSeek 不可用或 Key 失效）")
            update_service_heartbeat(
                "valve_monitor",
                status="degraded" if errors else "ok",
                succeeded=not errors,
                error="; ".join(errors)[:500] or None,
                metadata={
                    "interval_minutes": int(os.environ.get("VALVE_MONITOR_INTERVAL_MINUTES", "60") or 60),
                    "manual": True,
                    "fetched": result.get("fetched", 0),
                    "inserted": result.get("inserted", 0),
                    "analyzed": result.get("analyzed", 0),
                    "ai_used": result.get("ai_used", 0),
                    "ai_degraded": ai_degraded,
                    "pending_notify": result.get("pending_notify", 0),
                    "email_sent": bool(result.get("email_sent")),
                    "email_configured": bool(result.get("email_configured")),
                },
            )
        except Exception as exc:
            logger.exception("Manual valve refresh failed")
            try:
                from src.db import update_service_heartbeat

                update_service_heartbeat(
                    "valve_monitor", status="degraded", succeeded=False,
                    error=f"{type(exc).__name__}: {exc}"[:500], metadata={"manual": True},
                )
            except Exception:
                pass
        finally:
            with _valve_refresh_lock:
                _valve_refresh_running = False

    Thread(target=run, name="valve-refresh", daemon=True).start()
    return jsonify({"success": True, "data": {"status": "queued"}}), 202


@admin_bp.route("/", methods=["GET"])
def admin_page():
    return send_file(_BUILT_INDEX if os.path.isfile(_BUILT_INDEX) else _LEGACY_ADMIN)


@admin_bp.route("/api/session", methods=["GET"])
def admin_session():
    if not session.get("user_id"):
        return jsonify({"success": False, "error": "请先登录"}), 401
    user = _admin_user()
    if not user:
        return jsonify({"success": False, "error": "无管理员权限"}), 403
    token = session.get("admin_csrf_token") or secrets.token_urlsafe(32)
    session["admin_csrf_token"] = token
    return jsonify({"success": True, "data": {"user": user, "csrf_token": token}})


@admin_bp.route("/api/users", methods=["GET"])
@require_admin
def list_users():
    try:
        page = max(int(request.args.get("page", 1)), 1)
        page_size = min(max(int(request.args.get("page_size", 20)), 1), 100)
    except ValueError:
        return jsonify({"success": False, "error": "分页参数无效"}), 400
    query = request.args.get("q", "").strip()[:100]
    status = request.args.get("status", "").strip()
    if status not in {"", "active", "suspended"}:
        return jsonify({"success": False, "error": "用户状态无效"}), 400
    where, params = [], []
    if query:
        where.append("u.username LIKE ? ESCAPE '\\'")
        escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        params.append(f"%{escaped}%")
    if status:
        where.append("u.status = ?")
        params.append(status)
    clause = f"WHERE {' AND '.join(where)}" if where else ""
    conn = get_conn()
    total = conn.execute(f"SELECT COUNT(*) FROM users u {clause}", params).fetchone()[0]
    rows = conn.execute(
        f"""SELECT u.id, u.username, u.created_at, u.last_login_at, u.is_admin,
                   u.status, u.suspension_reason, u.suspended_at, u.must_change_password,
                   (SELECT COUNT(*) FROM search_history WHERE user_id = u.id) AS search_count,
                   (SELECT COUNT(*) FROM favorites WHERE user_id = u.id) AS fav_count,
                   (SELECT COALESCE(SUM(used_count), 0) FROM ai_daily_usage WHERE user_id = u.id) AS ai_count
            FROM users u {clause}
            ORDER BY u.created_at DESC LIMIT ? OFFSET ?""",
        [*params, page_size, (page - 1) * page_size],
    ).fetchall()
    conn.close()
    return jsonify({"success": True, "data": {
        "items": [dict(row) for row in rows], "page": page,
        "page_size": page_size, "total": total,
    }})


@admin_bp.route("/api/users/<int:uid>/status", methods=["PATCH"])
@require_admin_write
def update_user_status(uid: int):
    body = request.get_json(silent=True) or {}
    admin = _confirmed_admin(body)
    if not admin:
        return jsonify({"success": False, "error": "管理员密码错误"}), 403
    status = str(body.get("status") or "")
    reason = str(body.get("reason") or "").strip()[:300]
    if status not in {"active", "suspended"}:
        return jsonify({"success": False, "error": "用户状态无效"}), 400
    if uid == admin["id"]:
        return jsonify({"success": False, "error": "不能停用自己的管理员账号"}), 400
    conn = get_conn()
    target = conn.execute("SELECT id, username, is_admin FROM users WHERE id = ?", (uid,)).fetchone()
    if not target:
        conn.close()
        return jsonify({"success": False, "error": "用户不存在"}), 404
    if target["is_admin"]:
        conn.close()
        return jsonify({"success": False, "error": "不能修改管理员状态"}), 400
    conn.execute(
        """UPDATE users SET status = ?, suspension_reason = ?,
               suspended_at = CASE WHEN ? = 'suspended' THEN CURRENT_TIMESTAMP ELSE NULL END
           WHERE id = ?""",
        (status, reason if status == "suspended" else None, status, uid),
    )
    _audit(conn, admin, f"user.{status}", target_user_id=uid,
           target_username=target["username"], details={"reason": reason})
    conn.commit()
    conn.close()
    return jsonify({"success": True, "data": {"id": uid, "status": status}})


@admin_bp.route("/api/users/<int:uid>/reset-password", methods=["POST"])
@require_admin_write
def reset_user_password(uid: int):
    body = request.get_json(silent=True) or {}
    admin = _confirmed_admin(body)
    if not admin:
        return jsonify({"success": False, "error": "管理员密码错误"}), 403
    if uid == admin["id"]:
        return jsonify({"success": False, "error": "请通过个人设置修改管理员密码"}), 400
    conn = get_conn()
    target = conn.execute("SELECT id, username, is_admin FROM users WHERE id = ?", (uid,)).fetchone()
    if not target:
        conn.close()
        return jsonify({"success": False, "error": "用户不存在"}), 404
    if target["is_admin"]:
        conn.close()
        return jsonify({"success": False, "error": "不能重置管理员密码"}), 400
    temporary_password = secrets.token_urlsafe(12)
    conn.execute("UPDATE users SET password_hash = ?, must_change_password = 1 WHERE id = ?",
                 (generate_password_hash(temporary_password), uid))
    _audit(conn, admin, "user.password_reset", target_user_id=uid,
           target_username=target["username"])
    conn.commit()
    conn.close()
    return jsonify({"success": True, "data": {"temporary_password": temporary_password}})


@admin_bp.route("/api/users/<int:uid>", methods=["DELETE"])
@require_admin_write
def delete_user(uid: int):
    body = request.get_json(silent=True) or {}
    admin = _confirmed_admin(body)
    if not admin:
        return jsonify({"success": False, "error": "管理员密码错误"}), 403
    if uid == admin["id"]:
        return jsonify({"success": False, "error": "不能删除自己"}), 400
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        target = conn.execute("SELECT id, username, is_admin FROM users WHERE id = ?", (uid,)).fetchone()
        if not target:
            conn.rollback()
            return jsonify({"success": False, "error": "用户不存在"}), 404
        if target["is_admin"]:
            conn.rollback()
            return jsonify({"success": False, "error": "不能删除管理员"}), 400
        if str(body.get("confirmation") or "") != target["username"]:
            conn.rollback()
            return jsonify({"success": False, "error": "请输入完整用户名确认删除"}), 400
        _audit(conn, admin, "user.deleted", target_user_id=uid, target_username=target["username"])
        for table in ("search_history", "favorites", "ai_daily_usage",
                      "ai_quota_reservations", "ai_active_requests"):
            conn.execute(f"DELETE FROM {table} WHERE user_id = ?", (uid,))
        conn.execute("DELETE FROM users WHERE id = ?", (uid,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return jsonify({"success": True, "data": None})


@admin_bp.route("/api/overview", methods=["GET"])
@require_admin
def overview():
    try:
        days = min(max(int(request.args.get("days", 30)), 7), 90)
    except ValueError:
        return jsonify({"success": False, "error": "天数参数无效"}), 400
    today = datetime.now(SHANGHAI).date()
    cutoff = (today - timedelta(days=days - 1)).isoformat()
    usage_date = today.isoformat()
    conn = get_conn()
    totals = conn.execute(
        """SELECT
             (SELECT COUNT(*) FROM users) AS users,
             (SELECT COUNT(*) FROM users WHERE status = 'suspended') AS suspended_users,
             (SELECT COUNT(*) FROM search_history) AS searches,
             (SELECT COUNT(*) FROM favorites) AS favorites,
             (SELECT COALESCE(SUM(used_count), 0) FROM ai_daily_usage WHERE usage_date = ?) AS ai_today,
             (SELECT COUNT(*) FROM history_backfill_jobs WHERE status = 'failed') AS failed_jobs""",
        (usage_date,),
    ).fetchone()
    daily = conn.execute(
        """WITH dates AS (
               SELECT date(created_at, '+8 hours') AS day FROM users
                 WHERE date(created_at, '+8 hours') >= ?
               UNION ALL SELECT date(created_at, '+8 hours') FROM search_history
                 WHERE date(created_at, '+8 hours') >= ?
           )
           SELECT day,
              (SELECT COUNT(*) FROM users WHERE date(created_at, '+8 hours') = dates.day) AS registrations,
              (SELECT COUNT(*) FROM search_history WHERE date(created_at, '+8 hours') = dates.day) AS searches
           FROM dates GROUP BY day ORDER BY day""",
        (cutoff, cutoff),
    ).fetchall()
    conn.close()
    values = {row["day"]: dict(row) for row in daily}
    trend = []
    for offset in range(days - 1, -1, -1):
        day = (today - timedelta(days=offset)).isoformat()
        trend.append(values.get(day, {"day": day, "registrations": 0, "searches": 0}))
    return jsonify({"success": True, "data": {"totals": dict(totals), "trend": trend}})


@admin_bp.route("/api/health", methods=["GET"])
@require_admin
def health():
    price_enabled = os.environ.get("ENABLE_PRICE_COLLECTOR", "false").lower() == "true"
    opportunity_enabled = os.environ.get("ENABLE_OPPORTUNITY_COLLECTOR", "false").lower() == "true"
    conn = get_conn()
    page_count = conn.execute("PRAGMA page_count").fetchone()[0]
    page_size = conn.execute("PRAGMA page_size").fetchone()[0]
    heartbeats = [dict(row) for row in conn.execute(
        """SELECT *,
                  CAST(strftime('%s', 'now') - strftime('%s', last_seen_at) AS INTEGER) AS age_seconds
           FROM service_heartbeats ORDER BY service_name""").fetchall()]
    jobs = {row["status"]: row["count"] for row in conn.execute(
        "SELECT status, COUNT(*) AS count FROM history_backfill_jobs GROUP BY status").fetchall()}
    # 落盘口径分布：kline 越多说明网站同步退化越多，管理端要能看到退化率。
    job_sources = {row["source"]: row["count"] for row in conn.execute(
        "SELECT COALESCE(source, 'unknown') AS source, COUNT(*) AS count "
        "FROM history_backfill_jobs WHERE status = 'completed' GROUP BY 1").fetchall()}
    latest_snapshot = conn.execute("SELECT MAX(created_at) FROM price_history").fetchone()[0]
    conn.close()
    for item in heartbeats:
        try:
            item["metadata"] = json.loads(item.pop("metadata_json") or "{}")
        except (TypeError, json.JSONDecodeError):
            item["metadata"] = {}
        interval_seconds = max(int(item["metadata"].get("interval_minutes", 1)) * 60, 60)
        enabled = {
            "price_collector": price_enabled,
            "opportunity_collector": opportunity_enabled,
        }.get(item["service_name"], True)
        age_seconds = int(item.get("age_seconds") or 0)
        stale_after = 300 if item["status"] == "running" else max(interval_seconds * 3, 300)
        item["freshness"] = "stale" if age_seconds > stale_after else "fresh"
        if not enabled:
            item["effective_status"] = "disabled"
        elif item["freshness"] == "stale":
            item["effective_status"] = "stale"
        else:
            item["effective_status"] = item["status"]
    return jsonify({"success": True, "data": {
        "database": {"status": "ok", "size_bytes": page_count * page_size},
        "collectors": heartbeats, "history_jobs": jobs,
        "history_job_sources": job_sources,
        "history_sync": {
            **history_sync.breaker_state(),
            "queue_depth": history_sync.queue_depth(),
            "max_auto_attempts": history_sync.MAX_AUTO_ATTEMPTS,
        },
        "latest_market_snapshot_at": latest_snapshot,
        "configuration": {
            "price_collector_enabled": price_enabled,
            "opportunity_collector_enabled": opportunity_enabled,
            "steamdt_configured": bool(os.environ.get("STEAMDT_API_KEY")),
            "deepseek_configured": bool(os.environ.get("DEEPSEEK_API_KEY")),
        },
    }})


@admin_bp.route("/api/audit", methods=["GET"])
@require_admin
def audit_log():
    try:
        page = max(int(request.args.get("page", 1)), 1)
        page_size = min(max(int(request.args.get("page_size", 20)), 1), 100)
    except ValueError:
        return jsonify({"success": False, "error": "分页参数无效"}), 400
    conn = get_conn()
    total = conn.execute("SELECT COUNT(*) FROM admin_audit_log").fetchone()[0]
    rows = [dict(row) for row in conn.execute(
        "SELECT * FROM admin_audit_log ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
        (page_size, (page - 1) * page_size),
    ).fetchall()]
    conn.close()
    for row in rows:
        try:
            row["details"] = json.loads(row.pop("details_json") or "{}")
        except (TypeError, json.JSONDecodeError):
            row["details"] = {}
    return jsonify({"success": True, "data": {
        "items": rows, "page": page, "page_size": page_size, "total": total,
    }})


# Legacy read endpoints remain during the React migration.
@admin_bp.route("/api/stats", methods=["GET"])
@require_admin
def stats():
    conn = get_conn()
    data = {
        "total_users": conn.execute("SELECT COUNT(*) FROM users").fetchone()[0],
        "total_searches": conn.execute("SELECT COUNT(*) FROM search_history").fetchone()[0],
        "total_favs": conn.execute("SELECT COUNT(*) FROM favorites").fetchone()[0],
    }
    conn.close()
    return jsonify({"success": True, "data": data})


@admin_bp.route("/api/dashboard", methods=["GET"])
@require_admin
def dashboard():
    conn = get_conn()
    users = conn.execute(
        """SELECT u.id, u.username, u.created_at, u.is_admin,
                  (SELECT COUNT(*) FROM search_history WHERE user_id = u.id) AS search_count,
                  (SELECT COUNT(*) FROM favorites WHERE user_id = u.id) AS fav_count
           FROM users u ORDER BY u.created_at DESC""").fetchall()
    data = {
        "total_users": len(users),
        "total_searches": conn.execute("SELECT COUNT(*) FROM search_history").fetchone()[0],
        "total_favs": conn.execute("SELECT COUNT(*) FROM favorites").fetchone()[0],
        "users": [dict(row) for row in users],
    }
    conn.close()
    return jsonify({"success": True, "data": data})
