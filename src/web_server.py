"""
悠悠有品 CS2 饰品分析 — Web 服务器
"""
from __future__ import annotations

import json as _json
import logging
import math
import os
import secrets
import sys
import time
import webbrowser
from typing import Any

from flask import Flask, jsonify, request, send_file, send_from_directory, session

from src.analyzer.analyzer import SkinAnalyzer
from src.api.steamdt import SteamDTClient
from src.auth import auth_bp, login_required
from src.admin import admin_bp
from src.db import (
    add_favorite,
    add_history,
    add_snapshot,
    get_favorites,
    get_history,
    get_snapshots,
    init_db,
    is_favorited,
    remove_favorite,
)

app = Flask(__name__, static_folder=None)
_WEB_DIR = os.path.join(os.path.dirname(__file__), "web")
logger = logging.getLogger(__name__)

# ── 安全配置 ────────────────────────────────────────────────────────

# Session key — 使用环境变量或持久化文件，确保 gunicorn 多 worker 共享同一密钥
_secret = os.environ.get("SECRET_KEY")
if not _secret:
    _secret_file = os.path.join(os.path.dirname(__file__), "..", "data", ".secret_key")
    try:
        with open(_secret_file, "r") as f:
            _secret = f.read().strip()
    except FileNotFoundError:
        _secret = secrets.token_hex(32)
        os.makedirs(os.path.dirname(_secret_file), exist_ok=True)
        with open(_secret_file, "w") as f:
            f.write(_secret)
app.secret_key = _secret

# Session 安全
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,   # JS 不可读取 cookie
    SESSION_COOKIE_SAMESITE="Lax",  # 防止 CSRF
    SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE", "").lower() in {"1", "true", "yes"},
    PERMANENT_SESSION_LIFETIME=86400,  # 24小时过期
)

# ── 速率限制 ────────────────────────────────────────────────────────

_rate_limits: dict[str, tuple[float, int]] = {}  # key -> (窗口起始, 次数)

def _check_rate(key: str, max_requests: int = 30, window: int = 60) -> bool:
    """滑动窗口速率限制。返回 True 表示未超限。"""
    now = time.time()
    entry = _rate_limits.get(key)
    if entry is None or now - entry[0] > window:
        _rate_limits[key] = (now, 1)
        return True
    start, count = entry
    if count >= max_requests:
        return False
    _rate_limits[key] = (start, count + 1)
    return True

@app.before_request
def _global_rate_limit():
    # 静态文件不受限
    if request.path.startswith("/static"):
        return None
    ip = request.remote_addr or "unknown"
    if not _check_rate(f"global:{ip}", max_requests=120, window=60):
        return jsonify({"success": False, "error": "请求过于频繁，请稍后再试"}), 429
    return None

# ── CSP 安全头 ──────────────────────────────────────────────────────

@app.after_request
def _add_security_headers(response):
    # CSP: 允许本站 + Chart.js CDN + DeepSeek API
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "connect-src 'self' https://api.deepseek.com; "
        "img-src 'self' data:; "
        "frame-ancestors 'none'; "
        "base-uri 'self'; "
        "form-action 'self'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response

# ── 账号操作限速 ────────────────────────────────────────────────────

@app.before_request
def _auth_rate_limit():
    if request.path.startswith("/api/auth/"):
        ip = request.remote_addr or "unknown"
        if not _check_rate(f"auth:{ip}", max_requests=30, window=60):
            return jsonify({"success": False, "error": "操作过于频繁"}), 429
    return None

# ── 路由 ────────────────────────────────────────────────────────────

app.register_blueprint(auth_bp)
app.register_blueprint(admin_bp)
# Gunicorn imports ``app`` directly instead of calling main(); initialize the
# schema here so a fresh container can serve registration and favorites.
init_db()


def _ensure_keys() -> None:
    """从 settings.local.json 加载 Token 和 SteamDT Key（若未设置）"""
    settings_path = os.path.join(os.path.dirname(__file__), "..", ".claude", "settings.local.json")
    try:
        with open(settings_path, "r", encoding="utf-8") as f:
            cfg = _json.load(f)
    except Exception:
        return

    env = cfg.get("env", {}) or {}
    if not os.environ.get("YOUPIN_COOKIE") and env.get("YOUPIN_COOKIE"):
        os.environ["YOUPIN_COOKIE"] = env["YOUPIN_COOKIE"]
    if not os.environ.get("STEAMDT_API_KEY") and env.get("STEAMDT_API_KEY"):
        os.environ["STEAMDT_API_KEY"] = env["STEAMDT_API_KEY"]


@app.route("/", methods=["GET"])
def index():
    return send_file(os.path.join(_WEB_DIR, "index.html"))


@app.route("/static/<path:filename>")
def static_files(filename: str):
    return send_from_directory(_WEB_DIR, filename)


@app.route("/api/suggest", methods=["GET"])
def api_suggest():
    """搜索建议 —— 根据关键词返回匹配的饰品列表"""
    keyword = request.args.get("keyword", "").strip()
    if not keyword or len(keyword) < 1:
        return jsonify({"success": True, "data": []})
    if len(keyword) > 200:
        return jsonify({"success": False, "error": "饰品名称过长"}), 400

    try:
        from src.api.client import YouPinClient
        client = YouPinClient()
        templates = client.search(keyword)
        suggestions = [
            {
                "id": t.id,
                "name": t.commodityName,
                "price": float(t.current_price),
                "steam_price": float(t.steam_price),
                "hash_name": t.commodityHashName,
                "on_sale_count": t.onSaleCount,
                "on_lease_count": t.onLeaseCount,
            }
            for t in templates  # 返回全部匹配结果
        ]
        return jsonify({"success": True, "data": suggestions})
    except Exception:
        logger.exception("Suggestion request failed")
        return jsonify({"success": False, "error": "搜索服务暂不可用，请稍后重试"}), 500


def _serialize_result(result: Any) -> dict:
    data = result.model_dump(mode="json")
    data["risk_level"] = result.risk_level.value
    data["suggestion"] = result.suggestion.value
    data["current_price"] = float(result.current_price)
    data["steam_price"] = float(result.steam_price)
    data["lowest_price"] = float(result.lowest_price)
    data["avg_price_7d"] = float(result.avg_price_7d)
    data["avg_price_30d"] = float(result.avg_price_30d)
    data["discount_level"] = result.discount_level
    data["trend_pattern"] = result.trend_pattern
    data["price_tiers"] = result.price_tiers
    data["multi_platform_spread"] = result.multi_platform_spread
    for td in data.get("trend_data", []):
        td["price"] = float(td.get("price", 0))
    for pp in data.get("platform_prices", []):
        pp["sell_price"] = float(pp.get("sell_price", 0))
        pp["bidding_price"] = float(pp.get("bidding_price", 0))
    return data


@app.route("/api/analyze", methods=["GET"])
def api_analyze():
    keyword = request.args.get("keyword", "").strip()
    if not keyword:
        return jsonify({"success": False, "error": "请输入饰品名称"}), 400
    if len(keyword) > 200:
        return jsonify({"success": False, "error": "饰品名称过长"}), 400

    try:
        steamdt_key = os.environ.get("STEAMDT_API_KEY", "")
        steamdt = SteamDTClient(steamdt_key) if steamdt_key else None
        analyzer = SkinAnalyzer(steamdt_client=steamdt)
        result = analyzer.analyze(keyword)
        data = _serialize_result(result)

        # 保存历史记录
        uid = session.get("user_id")
        if uid:
            try:
                add_history(uid, keyword, _json.dumps(data, ensure_ascii=False, default=str))
            except Exception:
                pass

        return jsonify({"success": True, "data": data})
    except ValueError as e:
        return jsonify({"success": False, "error": str(e)}), 404
    except Exception:
        logger.exception("Analysis request failed")
        return jsonify({"success": False, "error": "分析服务暂不可用，请稍后重试"}), 500


# ── Favorites ───────────────────────────────────────────────────────


@app.route("/api/favorites", methods=["GET"])
@login_required
def api_favorites():
    uid = session["user_id"]
    favs = get_favorites(uid)
    return jsonify({"success": True, "data": favs})


@app.route("/api/favorites", methods=["POST"])
@login_required
def api_favorites_add():
    uid = session["user_id"]
    body = request.get_json(silent=True) or {}
    try:
        tid = int(body.get("template_id", 0))
        price = float(body.get("current_price", 0))
        steam = float(body.get("steam_price", 0))
    except (TypeError, ValueError):
        return jsonify({"success": False, "error": "收藏参数格式不正确"}), 400

    name = body.get("name", "")
    if not isinstance(name, str) or not name.strip() or len(name) > 200:
        return jsonify({"success": False, "error": "饰品名称格式不正确"}), 400
    if tid <= 0:
        return jsonify({"success": False, "error": "缺少 template_id"}), 400
    if not all(math.isfinite(value) and value >= 0 for value in (price, steam)):
        return jsonify({"success": False, "error": "价格格式不正确"}), 400
    ok = add_favorite(uid, tid, name, price, steam)
    if not ok:
        return jsonify({"success": False, "error": "已收藏或参数错误"}), 409

    # 首次收藏时立即采集快照
    try:
        if price > 0:
            add_snapshot(tid, price)
    except Exception:
        pass

    return jsonify({"success": True})


@app.route("/api/favorites/<int:template_id>", methods=["DELETE"])
@login_required
def api_favorites_remove(template_id: int):
    uid = session["user_id"]
    remove_favorite(uid, template_id)
    return jsonify({"success": True})


@app.route("/api/favorites/check/<int:template_id>", methods=["GET"])
@login_required
def api_favorites_check(template_id: int):
    uid = session["user_id"]
    fav = is_favorited(uid, template_id)
    return jsonify({"success": True, "data": fav})


# ── History ─────────────────────────────────────────────────────────


@app.route("/api/history", methods=["GET"])
@login_required
def api_history():
    uid = session["user_id"]
    items = get_history(uid)
    return jsonify({"success": True, "data": items})


# ── Dashboard ───────────────────────────────────────────────────────


@app.route("/api/dashboard/summary", methods=["GET"])
@login_required
def api_dashboard_summary():
    uid = session["user_id"]
    favs = get_favorites(uid)
    if not favs:
        return jsonify({"success": True, "data": {"count": 0, "total_value": 0, "avg_discount": 0}})

    # 刷新收藏商品当前价格
    from src.api.client import YouPinClient
    client = YouPinClient()
    total = 0.0
    total_steam = 0.0
    for f in favs:
        try:
            price = client.get_lowest_price(f["template_id"])
            if price is not None and float(price) > 0:
                total += float(price)
                add_snapshot(f["template_id"], float(price))
        except Exception:
            total += f.get("current_price", 0) or 0
        total_steam += f.get("steam_price", 0) or 0

    avg_discount = 0.0
    if total_steam > 0:
        avg_discount = (1 - total / total_steam) if total_steam > 0 else 0

    return jsonify({
        "success": True,
        "data": {
            "count": len(favs),
            "total_value": round(total, 2),
            "avg_discount": round(avg_discount * 100, 1),
        }
    })


@app.route("/api/dashboard/snapshots", methods=["GET"])
@login_required
def api_dashboard_snapshots():
    uid = session["user_id"]
    favs = get_favorites(uid)
    if not favs:
        return jsonify({"success": True, "data": {}})

    tids = [f["template_id"] for f in favs]
    snaps = get_snapshots(tids, hours=168)  # 7 days

    # 按时间分组汇总
    timeline: dict[str, float] = {}
    for s in snaps:
        ts = s["captured_at"]
        timeline[ts] = timeline.get(ts, 0) + float(s["price"])

    return jsonify({
        "success": True,
        "data": {
            "labels": list(timeline.keys()),
            "values": list(timeline.values()),
        }
    })


@app.route("/api/dashboard/distribution", methods=["GET"])
@login_required
def api_dashboard_distribution():
    uid = session["user_id"]
    favs = get_favorites(uid)
    if not favs:
        return jsonify({"success": True, "data": {"up": [], "down": [], "flat": []}})

    # 为每个收藏商品获取最新分析数据
    from src.api.client import YouPinClient
    client = YouPinClient()
    up = []
    down = []
    flat = []

    for f in favs:
        try:
            trend = client.get_price_trend(f["template_id"])
            from src.analyzer.analyzer import SkinAnalyzer
            prices = SkinAnalyzer._prices_last_n(trend, 7)
            change = SkinAnalyzer._calc_change(prices)
            item = {"name": f["name"], "price": f.get("current_price", 0), "change": round(change * 100, 2)}
            if change > 0.01:
                up.append(item)
            elif change < -0.01:
                down.append(item)
            else:
                flat.append(item)
        except Exception:
            flat.append({"name": f["name"], "price": f.get("current_price", 0), "change": 0})

    return jsonify({"success": True, "data": {"up": up, "down": down, "flat": flat}})


def main() -> None:
    _ensure_keys()
    init_db()
    from src.scheduler import start_scheduler
    start_scheduler(interval_minutes=30)
    host = "0.0.0.0"
    port = int(os.environ.get("PORT", "5080"))
    url = f"http://{host}:{port}"
    print(f"  悠悠有品分析网页已启动: {url}")
    print(f"  按 Ctrl+C 停止")
    webbrowser.open(url)
    app.run(host=host, port=port, debug=False)


if __name__ == "__main__":
    main()
