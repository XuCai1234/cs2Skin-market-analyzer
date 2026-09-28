"""
认证模块 — Flask Blueprint (注册/登录/登出)
"""
from __future__ import annotations

import functools
import hashlib
import hmac
import os
import secrets
from io import BytesIO

from flask import Blueprint, current_app, jsonify, request, send_file, session
from PIL import Image, ImageDraw, ImageFont
from werkzeug.security import check_password_hash, generate_password_hash

from src.db import create_user, get_conn, get_user_by_id, get_user_by_username
from src.services.ai_access import AIAccessStore

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")
_access_store = AIAccessStore()
_CAPTCHA_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _positive_env_int(name: str, default: int, *, minimum: int = 1) -> int:
    try:
        return max(int(os.environ.get(name, str(default))), minimum)
    except ValueError:
        return default


def _create_captcha_text() -> str:
    return "".join(secrets.choice(_CAPTCHA_ALPHABET) for _ in range(5))


def _captcha_digest(value: str) -> str:
    secret = str(current_app.secret_key).encode("utf-8")
    return hmac.new(secret, value.upper().encode("utf-8"), hashlib.sha256).hexdigest()


def _captcha_image(value: str) -> BytesIO:
    image = Image.new("RGB", (180, 60), "#111827")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("arial.ttf", 34)
    except OSError:
        font = ImageFont.load_default(size=32)
    for _ in range(12):
        draw.line(
            (
                secrets.randbelow(180), secrets.randbelow(60),
                secrets.randbelow(180), secrets.randbelow(60),
            ),
            fill=(70 + secrets.randbelow(80), 60 + secrets.randbelow(80), 120 + secrets.randbelow(100)),
            width=1,
        )
    for index, character in enumerate(value):
        draw.text(
            (14 + index * 32, 8 + secrets.randbelow(8)),
            character,
            font=font,
            fill=(210 + secrets.randbelow(45), 210 + secrets.randbelow(45), 230 + secrets.randbelow(25)),
        )
    output = BytesIO()
    image.save(output, format="PNG", optimize=True)
    output.seek(0)
    return output


@auth_bp.route("/captcha", methods=["GET"])
def captcha():
    value = _create_captcha_text()
    session["register_captcha"] = _access_store.save_captcha(_captcha_digest(value))
    response = send_file(_captcha_image(value), mimetype="image/png", max_age=0)
    response.headers["Cache-Control"] = "no-store"
    return response


def login_required(f):
    @functools.wraps(f)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            return jsonify({"success": False, "error": "请先登录"}), 401
        return f(*args, **kwargs)

    return wrapper


@auth_bp.route("/register", methods=["POST"])
def register():
    ip = request.remote_addr or "unknown"
    register_limit = _positive_env_int("REGISTER_RATE_LIMIT", 5)
    register_window = _positive_env_int("REGISTER_RATE_WINDOW_SECONDS", 3600, minimum=60)
    require_rate_limit = current_app.config.get("REQUIRE_REGISTRATION_RATE_LIMIT", True)
    if require_rate_limit and not _access_store.consume_rate_limit(
        f"register:{ip}", limit=register_limit, window_seconds=register_window
    ):
        return jsonify({
            "success": False,
            "error": "注册尝试过于频繁，请稍后再试",
            "error_code": "register_rate_limited",
        }), 429

    body = request.get_json(silent=True) or {}
    username = (body.get("username") or "").strip()
    password = (body.get("password") or "").strip()
    captcha_value = (body.get("captcha") or "").strip()
    captcha_state = session.pop("register_captcha", None)

    require_captcha = current_app.config.get("REQUIRE_REGISTRATION_CAPTCHA", True)
    if require_captcha and (not captcha_state or not captcha_value):
        return jsonify({
            "success": False,
            "error": "请先获取并填写验证码",
            "error_code": "captcha_required",
        }), 400
    captcha_valid = (
        _access_store.consume_captcha(str(captcha_state), _captcha_digest(captcha_value))
        if require_captcha and captcha_state and captcha_value
        else False
    )
    if require_captcha and not captcha_valid:
        return jsonify({
            "success": False,
            "error": "验证码错误或已过期，请刷新后重试",
            "error_code": "captcha_invalid",
        }), 400

    if not username or len(username) < 2:
        return jsonify({"success": False, "error": "用户名至少2个字符"}), 400
    if not password or len(password) < 4:
        return jsonify({"success": False, "error": "密码至少4个字符"}), 400

    pw_hash = generate_password_hash(password)
    user = create_user(username, pw_hash)
    if user is None:
        return jsonify({"success": False, "error": "用户名已存在"}), 409

    session.clear()
    session["user_id"] = user["id"]
    return jsonify({"success": True, "data": user})


@auth_bp.route("/login", methods=["POST"])
def login():
    body = request.get_json(silent=True) or {}
    username = (body.get("username") or "").strip()
    password = (body.get("password") or "").strip()

    if not username or not password:
        return jsonify({"success": False, "error": "请输入用户名和密码"}), 400

    ip = request.remote_addr or "unknown"
    login_limit = _positive_env_int("LOGIN_RATE_LIMIT", 10)
    login_window = _positive_env_int("LOGIN_RATE_WINDOW_SECONDS", 900, minimum=60)
    username_key = hashlib.sha256(username.casefold().encode("utf-8")).hexdigest()
    if not _access_store.consume_rate_limit(
        f"login:{ip}:{username_key}", limit=login_limit, window_seconds=login_window
    ):
        return jsonify({
            "success": False,
            "error": "登录尝试过于频繁，请稍后再试",
            "error_code": "login_rate_limited",
        }), 429

    user = get_user_by_username(username)
    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify({"success": False, "error": "用户名或密码错误"}), 401
    if user.get("status", "active") != "active":
        return jsonify({
            "success": False,
            "error": "账号已被停用，请联系管理员",
            "error_code": "account_suspended",
        }), 403

    session.clear()
    session["user_id"] = user["id"]
    conn = get_conn()
    conn.execute("UPDATE users SET last_login_at = CURRENT_TIMESTAMP WHERE id = ?", (user["id"],))
    conn.commit()
    conn.close()
    return jsonify({"success": True, "data": {
        "id": user["id"],
        "username": user["username"],
        "is_admin": bool(user.get("is_admin")),
        "must_change_password": bool(user.get("must_change_password")),
    }})


@auth_bp.route("/password", methods=["POST"])
@login_required
def change_password():
    body = request.get_json(silent=True) or {}
    current_password = str(body.get("current_password") or "")
    new_password = str(body.get("new_password") or "")
    if len(new_password) < 8:
        return jsonify({"success": False, "error": "新密码至少8个字符"}), 400
    user = get_user_by_id(session["user_id"])
    full_user = get_user_by_username(user["username"]) if user else None
    if not full_user or not check_password_hash(full_user["password_hash"], current_password):
        return jsonify({"success": False, "error": "当前密码错误"}), 403
    conn = get_conn()
    conn.execute(
        "UPDATE users SET password_hash = ?, must_change_password = 0 WHERE id = ?",
        (generate_password_hash(new_password), session["user_id"]),
    )
    conn.commit()
    conn.close()
    return jsonify({"success": True, "data": None})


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
