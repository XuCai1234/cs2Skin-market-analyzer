"""
管理后台 — Flask Blueprint
"""
from __future__ import annotations

import os

from flask import Blueprint, jsonify, request, send_file, session

from src.db import get_conn, get_user_by_id, get_user_by_username

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")
_TEMPLATE_DIR = os.path.join(os.path.dirname(__file__), "..", "src", "web")


def require_admin(f):
    def wrapper(*args, **kwargs):
        uid = session.get("user_id")
        if not uid:
            return jsonify({"success": False, "error": "请先登录"}), 401
        user = get_user_by_id(uid)
        if not user or not user.get("is_admin"):
            return jsonify({"success": False, "error": "无管理员权限"}), 403
        return f(*args, **kwargs)
    wrapper.__name__ = f.__name__
    return wrapper


@admin_bp.route("/", methods=["GET"])
def admin_page():
    uid = session.get("user_id")
    if not uid:
        return send_file(os.path.join(_TEMPLATE_DIR, "admin_login.html"))
    user = get_user_by_id(uid)
    if not user or not user.get("is_admin"):
        return "无管理员权限", 403
    return send_file(os.path.join(_TEMPLATE_DIR, "admin.html"))


@admin_bp.route("/api/users", methods=["GET"])
@require_admin
def list_users():
    conn = get_conn()
    rows = conn.execute("""
        SELECT u.id, u.username, u.created_at, u.is_admin,
               (SELECT COUNT(*) FROM search_history WHERE user_id = u.id) as search_count,
               (SELECT COUNT(*) FROM favorites WHERE user_id = u.id) as fav_count
        FROM users u
        ORDER BY u.created_at DESC
    """).fetchall()
    conn.close()
    return jsonify({"success": True, "data": [dict(r) for r in rows]})


@admin_bp.route("/api/users/<int:uid>", methods=["DELETE"])
@require_admin
def delete_user(uid: int):
    if uid == session["user_id"]:
        return jsonify({"success": False, "error": "不能删除自己"}), 400
    conn = get_conn()
    conn.execute("DELETE FROM search_history WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM favorites WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM users WHERE id = ?", (uid,))
    conn.commit()
    conn.close()
    return jsonify({"success": True})


@admin_bp.route("/api/stats", methods=["GET"])
@require_admin
def stats():
    conn = get_conn()
    total_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    total_searches = conn.execute("SELECT COUNT(*) FROM search_history").fetchone()[0]
    total_favs = conn.execute("SELECT COUNT(*) FROM favorites").fetchone()[0]
    recent_users = conn.execute(
        "SELECT username, created_at FROM users ORDER BY created_at DESC LIMIT 5"
    ).fetchall()
    conn.close()
    return jsonify({
        "success": True,
        "data": {
            "total_users": total_users,
            "total_searches": total_searches,
            "total_favs": total_favs,
            "recent_users": [dict(r) for r in recent_users],
        }
    })


@admin_bp.route("/api/dashboard", methods=["GET"])
@require_admin
def dashboard():
    """合并 stats + users，减少请求数"""
    conn = get_conn()
    total_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    total_searches = conn.execute("SELECT COUNT(*) FROM search_history").fetchone()[0]
    total_favs = conn.execute("SELECT COUNT(*) FROM favorites").fetchone()[0]
    rows = conn.execute("""
        SELECT u.id, u.username, u.created_at, u.is_admin,
               (SELECT COUNT(*) FROM search_history WHERE user_id = u.id) as search_count,
               (SELECT COUNT(*) FROM favorites WHERE user_id = u.id) as fav_count
        FROM users u
        ORDER BY u.created_at DESC
    """).fetchall()
    conn.close()
    return jsonify({
        "success": True,
        "data": {
            "total_users": total_users,
            "total_searches": total_searches,
            "total_favs": total_favs,
            "users": [dict(r) for r in rows],
        }
    })
