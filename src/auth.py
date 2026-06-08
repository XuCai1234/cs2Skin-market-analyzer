"""
认证模块 — Flask Blueprint (注册/登录/登出)
"""
from __future__ import annotations

import functools
from flask import Blueprint, jsonify, request, session

from werkzeug.security import generate_password_hash, check_password_hash

from src.db import create_user, get_user_by_id, get_user_by_username

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


def login_required(f):
    @functools.wraps(f)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            return jsonify({"success": False, "error": "请先登录"}), 401
        return f(*args, **kwargs)

    return wrapper


@auth_bp.route("/register", methods=["POST"])
def register():
    body = request.get_json(silent=True) or {}
    username = (body.get("username") or "").strip()
    password = (body.get("password") or "").strip()

    if not username or len(username) < 2:
        return jsonify({"success": False, "error": "用户名至少2个字符"}), 400
    if not password or len(password) < 4:
        return jsonify({"success": False, "error": "密码至少4个字符"}), 400

    pw_hash = generate_password_hash(password)
    user = create_user(username, pw_hash)
    if user is None:
        return jsonify({"success": False, "error": "用户名已存在"}), 409

    session["user_id"] = user["id"]
    return jsonify({"success": True, "data": user})


@auth_bp.route("/login", methods=["POST"])
def login():
    body = request.get_json(silent=True) or {}
    username = (body.get("username") or "").strip()
    password = (body.get("password") or "").strip()

    if not username or not password:
        return jsonify({"success": False, "error": "请输入用户名和密码"}), 400

    user = get_user_by_username(username)
    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify({"success": False, "error": "用户名或密码错误"}), 401

    session["user_id"] = user["id"]
    return jsonify({"success": True, "data": {"id": user["id"], "username": user["username"]}})


@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"success": True})


@auth_bp.route("/me", methods=["GET"])
def me():
    uid = session.get("user_id")
    if not uid:
        return jsonify({"success": True, "data": None})
    user = get_user_by_id(uid)
    return jsonify({"success": True, "data": user})
