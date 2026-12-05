"""
悠悠有品 CS2 饰品分析 — Web 服务器
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json as _json
import hashlib
import logging
import math
import os
from concurrent.futures import ThreadPoolExecutor, wait
from threading import Lock
import secrets
import sys
import time
import webbrowser
from typing import Any

from dotenv import load_dotenv
from flask import Flask, g, jsonify, request, send_file, send_from_directory, session
from werkzeug.middleware.proxy_fix import ProxyFix

# 本地开发时以项目 .env 为准，避免 Windows 用户环境中的旧 Key 覆盖当前项目配置。
# 部署镜像不包含 .env，因此线上仍使用容器环境变量。
load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"), override=True)

from src.ai.analyzer import AIAnalyzer, AI_LENGTHS, AI_PERSPECTIVES, AI_PROMPT_VERSION
from src.analyzer.analyzer import SkinAnalyzer
from src.analyzer.market_metrics import calculate_market_metrics
from src.api.steamdt import SteamDTAPIError, SteamDTClient, create_interactive_client
from src.api.steamdt_web import SteamDTWebTrendClient
from src.auth import auth_bp, login_required
from src.admin import admin_bp
from src.db import (
    add_favorite,
    add_history,
    add_snapshot,
    claim_history_backfill,
    clear_history,
    release_history_backfill,
    get_favorites,
    get_history_backfill_job,
    get_user_by_id,
    get_history,
    get_hourly_price_history_count,
    get_price_history_day_count,
    get_hourly_price_history,
    get_listing_history_day_count,
    get_latest_snapshot_listing_at,
    get_latest_synchronized_history_at,
    get_price_history,
    get_snapshots,
    init_db,
    is_favorited,
    remove_favorite,
    queue_history_backfill,
    update_history_backfill_job,
)
from src.services import history_sync
from src.services.background_tasks import submit_background_task
from src.services.ai_access import AIAccessStore, anonymous_subject_id
from src.services.market_service import MarketData, MarketService
from src.services.opportunity_service import OpportunityService
from src.services.item_resolver import (
    SteamMarketNameResolver,
    display_item_name,
    localize_market_hash_name,
    resolve_common_chinese_name,
    random_items,
    resolve_item_image,
    suggest_common_chinese_items,
)
from src.miniprogram_api import mp_bp
from src.services.suggestion_service import (
    get_suggestions,
    prefer_resolved_item,
    split_wear_name,
    youpin_source_enabled,
)

app = Flask(__name__, static_folder=None)
# The production container is reachable only through the local Nginx proxy.
# Trust exactly that one hop so Flask sees the original host, scheme and IP.
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
_PROJECT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
_BUILT_WEB_DIR = os.path.join(_PROJECT_DIR, "frontend", "dist")
_LEGACY_WEB_DIR = os.path.join(os.path.dirname(__file__), "web")
_WEB_DIR = (
    _BUILT_WEB_DIR
    if os.path.isfile(os.path.join(_BUILT_WEB_DIR, "index.html"))
    else _LEGACY_WEB_DIR
)
logger = logging.getLogger(__name__)
_ai_access_store = AIAccessStore()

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
_rate_limits_lock = Lock()

def _check_rate(key: str, max_requests: int = 30, window: int = 60) -> bool:
    """滑动窗口速率限制。返回 True 表示未超限。"""
    now = time.time()
    with _rate_limits_lock:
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
    if request.path.startswith("/api/"):
        g.request_started_at = time.monotonic()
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
    started_at = getattr(g, "request_started_at", None)
    if started_at is not None:
        duration_ms = (time.monotonic() - started_at) * 1000
        response.headers["Server-Timing"] = f"app;dur={duration_ms:.1f}"
        threshold_ms = 500 if "suggest" in request.path else 2000
        if duration_ms >= threshold_ms:
            logger.warning(
                "Slow API request path=%s status=%s duration_ms=%.1f",
                request.path,
                response.status_code,
                duration_ms,
            )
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

# ── 安卓壳 CORS（默认关闭）─────────────────────────────────────────
# 只有配置了 APP_ORIGINS 才生效；Web 端 Origin 不在名单内，行为与之前完全一致。
# 例：APP_ORIGINS="https://localhost,capacitor://localhost,http://localhost"

_APP_ORIGINS = {
    origin.strip()
    for origin in os.environ.get("APP_ORIGINS", "").split(",")
    if origin.strip()
}


@app.before_request
def _app_cors_preflight():
    if not _APP_ORIGINS:
        return None
    if request.method == "OPTIONS" and request.headers.get("Origin") in _APP_ORIGINS:
        return app.make_default_options_response()
    return None


@app.after_request
def _app_cors_headers(response):
    origin = request.headers.get("Origin")
    if not origin or origin not in _APP_ORIGINS:
        return response
    response.headers["Access-Control-Allow-Origin"] = origin
    response.headers["Access-Control-Allow-Credentials"] = "true"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, PATCH, DELETE, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = request.headers.get(
        "Access-Control-Request-Headers", "Content-Type"
    )
    response.headers.add("Vary", "Origin")
    # 只改写"来自 App Origin"的响应里的 session cookie：跨站需要 SameSite=None + Secure，
    # Web 端仍然保持 SameSite=Lax，CSRF 防护不受影响。
    cookies = response.headers.getlist("Set-Cookie")
    if cookies:
        del response.headers["Set-Cookie"]
        for cookie in cookies:
            if cookie.startswith("session=") and "SameSite=Lax" in cookie:
                cookie = cookie.replace("SameSite=Lax", "SameSite=None")
                if "Secure" not in cookie:
                    cookie = f"{cookie}; Secure"
            response.headers.add("Set-Cookie", cookie)
    return response


# ── 账号操作限速 ────────────────────────────────────────────────────

@app.before_request
def _auth_rate_limit():
    if request.path.startswith("/api/auth/"):
        ip = request.remote_addr or "unknown"
        if not _check_rate(f"auth:{ip}", max_requests=30, window=60):
            return jsonify({"success": False, "error": "操作过于频繁"}), 429
    return None


@app.before_request
def _enforce_account_state():
    """Invalidate suspended sessions and enforce one-time password changes."""
    uid = session.get("user_id")
    if not uid:
        return None
    user = get_user_by_id(uid)
    if not user or user.get("status") != "active":
        session.clear()
        if request.path.startswith("/api/") or request.path.startswith("/admin/api/"):
            return jsonify({
                "success": False,
                "error": "账号已被停用，请重新登录或联系管理员",
                "error_code": "account_suspended",
            }), 403
        return None
    allowed = {"/api/auth/me", "/api/auth/password", "/api/auth/logout"}
    if user.get("must_change_password") and request.path.startswith("/api/") \
            and request.path not in allowed:
        return jsonify({
            "success": False,
            "error": "请先修改临时密码",
            "error_code": "password_change_required",
        }), 403
    return None

# ── 路由 ────────────────────────────────────────────────────────────

app.register_blueprint(auth_bp)
app.register_blueprint(admin_bp)
app.register_blueprint(mp_bp)
# Gunicorn imports ``app`` directly instead of calling main(); initialize the
# schema here so a fresh container can serve registration and favorites.
init_db()

# 判定、退避与调度统一在 src/services/history_sync.py：Web 与小程序共用一套，
# 不再各抄一份「尾部新鲜度 / 退化重试」规则。下面的名字保留给调用方与测试。
_HISTORY_SYNC_VERSION = history_sync.HISTORY_SYNC_VERSION
_HISTORY_SYNC_STALE_AFTER = history_sync.SYNC_STALE_AFTER
_SYNCHRONIZED_TAIL_FRESH_AFTER = history_sync.SYNCHRONIZED_TAIL_FRESH_AFTER
_DEGRADED_SYNC_RETRY_AFTER = history_sync.RETRY_BASE
_job_finished_at = history_sync.job_finished_at
_synchronized_history_is_stale = history_sync.history_is_stale
_synchronized_tail_is_fresh = history_sync.tail_is_fresh
_needs_synchronized_history = history_sync.needs_sync
_history_sync_payload = history_sync.payload


def _backfill_history_async(
    item_name: str,
    market_hash_name: str,
    steamdt_key: str,
    preferred_platform: str | None = None,
) -> None:
    """由 SQLite 原子认领任务，再交给单 worker 队列执行。

    队列满、熔断或同名任务在跑时要退回 queued：任务不能凭空消失。
    """
    if claim_history_backfill(market_hash_name) is None:
        return

    def run() -> None:
        source = "unknown"
        try:
            def progress(expected_points: int, inserted_points: int) -> None:
                update_history_backfill_job(
                    market_hash_name,
                    available_days=get_price_history_day_count(market_hash_name),
                    expected_points=expected_points,
                    inserted_points=inserted_points,
                )

            outcome: dict[str, str] = {}
            inserted = MarketService(
                SteamDTClient(steamdt_key),
                web_trend_client=SteamDTWebTrendClient(),
            ).backfill_year_history(
                item_name,
                market_hash_name,
                progress=progress,
                preferred_platform=preferred_platform,
                outcome=outcome,
            )
            if not isinstance(inserted, int):
                inserted = 0
            source = outcome.get("source") or "unknown"
            attempts = history_sync.attempts_from(get_history_backfill_job(market_hash_name))
            update_history_backfill_job(
                market_hash_name,
                status="completed",
                available_days=get_price_history_day_count(market_hash_name),
                inserted_points=inserted,
                sync_version=_HISTORY_SYNC_VERSION,
                source=source,
                degraded_reason=outcome.get("reason"),
                attempts=0 if source == "sync" else attempts + 1,
                finished=True,
            )
        except Exception:
            logger.exception("History backfill failed for market_hash_name=%s", market_hash_name)
            source = "failed"
            attempts = history_sync.attempts_from(get_history_backfill_job(market_hash_name))
            update_history_backfill_job(
                market_hash_name,
                status="failed",
                error_message="历史数据源暂不可用，请重试",
                attempts=attempts + 1,
                finished=True,
            )
        finally:
            # 退化与失败都计入熔断，避免页面结构变化时全站空转浏览器。
            history_sync.record_outcome(source)

    if not history_sync.submit(market_hash_name, run):
        release_history_backfill(market_hash_name)


def _persist_web_analysis(
    market_data: MarketData,
    *,
    template_id: int,
    keyword: str,
    result_json: str,
    user_id: int | None,
    steamdt_key: str,
) -> None:
    """在响应返回后完成非关键写入和历史回填排队。"""
    try:
        MarketService.persist_market_data(market_data, template_id=template_id)
    except Exception:
        logger.exception("Failed to persist market snapshot")
    try:
        OpportunityService().cache_market(market_data)
    except Exception:
        logger.exception("Failed to cache opportunity for market_hash_name=%s", market_data.market_hash_name)
    try:
        available_days = get_price_history_day_count(market_data.market_hash_name)
        listing_days = get_listing_history_day_count(market_data.market_hash_name)
        hourly_points = get_hourly_price_history_count(market_data.market_hash_name)
        existing_job = get_history_backfill_job(market_data.market_hash_name)
        upgrade_to_synchronized_history = _needs_synchronized_history(
            existing_job, listing_days, hourly_points,
            synchronized_latest_at=get_latest_synchronized_history_at(
                market_data.market_hash_name
            ),
            # 刚写入的快照已覆盖尾部时，不必为了「尾部新鲜」再拉浏览器。
            snapshot_listing_fresh=_synchronized_tail_is_fresh(
                get_latest_snapshot_listing_at(market_data.market_hash_name)
            ),
        )
        queue_history_backfill(
            market_data.item_name,
            market_data.market_hash_name,
            available_days,
            retry=upgrade_to_synchronized_history,
        )
        _backfill_history_async(
            market_data.item_name,
            market_data.market_hash_name,
            steamdt_key,
            MarketService.primary_platform(market_data.platform_prices),
        )
    except Exception:
        logger.exception("Failed to queue history backfill for market_hash_name=%s", market_data.market_hash_name)
    if user_id:
        try:
            add_history(user_id, keyword, result_json)
        except Exception:
            logger.exception("Failed to save search history")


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


@app.route("/assets/<path:filename>")
def frontend_assets(filename: str):
    return send_from_directory(os.path.join(_WEB_DIR, "assets"), filename)


@app.route("/skins/<path:filename>")
def frontend_skin_assets(filename: str):
    return send_from_directory(os.path.join(_WEB_DIR, "skins"), filename)


@app.route("/empty-weapon.webp")
@app.route("/favicon.svg")
@app.route("/icons.svg")
def frontend_public_asset():
    return send_from_directory(_WEB_DIR, request.path.lstrip("/"))


def _random_item_prices(items: list[dict[str, Any]]) -> dict[str, float | None]:
    """并发抓取每件饰品的最低在售价；单件失败或整体超时只留空，不影响列表。"""
    if not items:
        return {}
    api_key = os.environ.get("STEAMDT_API_KEY", "")
    if not api_key:
        return {}
    service = MarketService(create_interactive_client(api_key))

    def fetch(item: dict[str, Any]) -> tuple[str, float | None]:
        try:
            data = service.get_market_data(item["name"], item["market_hash_name"], history_days=0)
            return item["id"], data.lowest_price
        except Exception:
            return item["id"], None

    prices: dict[str, float | None] = {}
    with ThreadPoolExecutor(max_workers=min(6, len(items))) as pool:
        futures = [pool.submit(fetch, item) for item in items]
        done, _ = wait(futures, timeout=8)
    for future in done:
        try:
            item_id, price = future.result(timeout=0)
            prices[item_id] = price
        except Exception:
            continue
    return prices


@app.route("/api/random-items", methods=["GET"])
def api_random_items():
    """随机推荐 —— 手机端首页「随机饰品」区块，返回带实时最低价的组合。"""
    try:
        count = int(request.args.get("count", "6"))
    except (TypeError, ValueError):
        count = 6
    exclude = [part for part in str(request.args.get("exclude", "")).split(",") if part]
    items = random_items(max(2, min(count, 30)), exclude)
    prices = _random_item_prices(items)
    for item in items:
        item["lowest_price"] = prices.get(item["id"])
    return jsonify({"success": True, "data": items})


@app.route("/api/suggest", methods=["GET"])
def api_suggest():
    """搜索建议 —— 根据关键词返回匹配的饰品列表"""
    keyword = request.args.get("keyword", "").strip()
    if not keyword or len(keyword) < 1:
        return jsonify({"success": True, "data": []})
    if len(keyword) > 200:
        return jsonify({"success": False, "error": "饰品名称过长"}), 400

    try:
        return jsonify({"success": True, "data": get_suggestions(keyword)})
    except Exception:
        logger.exception("Suggestion request failed")
        return jsonify({"success": True, "data": []})


class TemplateMappingError(ValueError):
    """请求携带的悠悠 template_id 与目标商品不一致。"""


class AmbiguousItemError(ValueError):
    """自由文本同时命中多个不同饰品。"""


_LOCAL_TEMPLATE_ID_BASE = 1_000_000_000_000


def _stable_local_template_id(market_hash_name: str) -> int:
    """Generate a deterministic, JavaScript-safe favorite identity per wear."""
    normalized = " ".join(market_hash_name.casefold().split())
    digest = hashlib.sha256(normalized.encode("utf-8")).digest()
    return _LOCAL_TEMPLATE_ID_BASE + int.from_bytes(digest[:6], "big")


def _resolve_youpin_template_id(
    market_hash_name: str,
    requested_template_id: int | None = None,
) -> int:
    """按精确 market_hash_name 解析并校验悠悠商品 ID。"""
    local_template_id = _stable_local_template_id(market_hash_name)
    if requested_template_id is None or requested_template_id == local_template_id:
        return local_template_id
    if not youpin_source_enabled():
        return local_template_id

    from src.api.client import YouPinClient

    try:
        templates = YouPinClient(timeout=(0.5, 1.0), max_retries=0).search(market_hash_name)
    except Exception:
        # 悠悠仅提供收藏实体映射；其故障不能阻断 SteamDT 核心分析。
        logger.exception("YouPin template mapping failed for %s", market_hash_name)
        return local_template_id

    normalized_hash = " ".join(market_hash_name.casefold().split())
    exact = [
        template for template in templates
        if " ".join(template.commodityHashName.casefold().split()) == normalized_hash
    ]
    if requested_template_id is not None:
        if any(template.id == requested_template_id for template in exact):
            return requested_template_id
        raise TemplateMappingError("template_id 不存在或与当前磨损商品不匹配")
    return exact[0].id if exact else local_template_id


def _serialize_v5_result(market_data: MarketData, metrics: dict[str, Any], ai_report: dict) -> dict:
    """保留旧前端字段，并以新增字段承载 V5 标准数据。"""
    steam_price = None
    for price in market_data.platform_prices:
        if price.get("platform", "").casefold() == "steam" and price.get("ask_valid", True):
            steam_price = float(price["sell_price"])
            break

    current_price = market_data.current_price or 0.0
    discount_rate = (1 - current_price / steam_price) if steam_price is not None and steam_price > 0 else None
    quant_score = metrics.get("quant_score")
    volatility_pct = metrics.get("volatility_7d")
    if volatility_pct is not None and volatility_pct >= 15:
        risk_level, suggestion = "高", "不建议买入"
    elif quant_score is not None and quant_score >= 70:
        risk_level, suggestion = "低", "适合入手"
    else:
        risk_level, suggestion = "中", "观望"

    # 求购总量与「多平台比价」表保持一致：表里展示的是平台原始挂单数。
    # 盘口倒挂/跨平台交叉只说明「求购价」这个价格不可信（用于 best_bid 和最低价），
    # 不代表该平台没有求购单，因此计数不再按 bid_valid 过滤，否则会出现
    # 表里显示 69/21/43、顶部却是 0 的矛盾。
    buy_count = sum(
        int(price.get("bidding_count") or 0) for price in market_data.platform_prices
    )
    sell_count = market_data.listing_count or 0
    supply_demand_ratio = round(sell_count / buy_count, 2) if buy_count > 0 else None

    return {
        "name": display_item_name(market_data.market_hash_name, market_data.item_name),
        "template_id": market_data.template_id,
        "current_price": current_price,
        "steam_price": steam_price,
        "discount_rate": discount_rate,
        "discount_level": "未知" if discount_rate is None else ("折扣" if discount_rate >= 0 else "溢价"),
        "lowest_price": market_data.lowest_price,
        "avg_price_7d": metrics.get("avg_price_7d"),
        "avg_price_30d": metrics.get("avg_price_30d"),
        # 旧字段使用小数比例；新增 V5 字段保留百分比表示。
        "change_7d": _as_ratio(metrics.get("price_change_7d")),
        "change_30d": _as_ratio(metrics.get("price_change_30d")),
        "volatility": _as_ratio(volatility_pct),
        "sell_count": sell_count,
        "buy_count": buy_count,
        "supply_demand_ratio": supply_demand_ratio,
        "total_trades_30d": len(market_data.history),
        "liquidity_score": 0,
        "risk_level": risk_level,
        "suggestion": suggestion,
        "summary": f"V5 市场数据已获取；{'历史数据不足，建议谨慎观察。' if metrics['data_insufficient'] else '请结合量化评分与风险提示判断。'}",
        "platform_prices": market_data.platform_prices,
        "trend_data": [
            {
                "localDate": row["created_at"],
                "price": row["price"],
                # SteamDT K 线不包含数量；只有本机实时快照才有真实在售数量。
                "listing_count": row.get("listing_count"),
                "source": row.get("source", ""),
            }
            for row in [
                *market_data.history,
                *get_hourly_price_history(market_data.market_hash_name, days=90),
            ]
        ],
        "price_tiers": [],
        "trend_pattern": "数据不足" if metrics["data_insufficient"] else "详见 AI 分析",
        "multi_platform_spread": {},
        # V5 新增字段
        "market_hash_name": market_data.market_hash_name,
        "image_url": resolve_item_image(market_data.market_hash_name, market_data.item_name),
        "volume_24h": market_data.volume_24h,
        "transaction_count_24h": market_data.transaction_count_24h,
        "transaction_amount_24h": market_data.transaction_amount_24h,
        "transaction_observed_hours": market_data.transaction_observed_hours,
        "transaction_as_of": market_data.transaction_as_of,
        "liquidity": market_data.liquidity,
        "data_sources": market_data.data_sources,
        "metrics": metrics,
        "quant_score": quant_score,
        "ai_report": ai_report,
        "history_range_days": 365,
        "v5": True,
    }


def _as_ratio(value: float | None) -> float | None:
    return round(value / 100, 6) if value is not None else None


def _positive_env_int(name: str, default: int) -> int:
    try:
        return max(int(os.environ.get(name, str(default))), 1)
    except ValueError:
        return default


def _ai_report_cache_key(
    market_data: MarketData,
    metrics: dict[str, Any],
    *,
    length: str,
    perspective: str,
) -> str:
    relevant_market = {
        "item_name": market_data.item_name,
        "market_hash_name": market_data.market_hash_name,
        "current_price": market_data.current_price,
        "lowest_price": market_data.lowest_price,
        "listing_count": market_data.listing_count,
        "volume_24h": market_data.volume_24h,
        "platform_prices": market_data.platform_prices,
        "data_sources": market_data.data_sources,
        "transaction_count_24h": market_data.transaction_count_24h,
        "transaction_amount_24h": market_data.transaction_amount_24h,
        "transaction_observed_hours": market_data.transaction_observed_hours,
        "transaction_as_of": market_data.transaction_as_of,
        "liquidity": market_data.liquidity,
    }
    encoded = _json.dumps(
        {
            "prompt_version": AI_PROMPT_VERSION,
            "market": relevant_market,
            "metrics": metrics,
            "length": length,
            "perspective": perspective,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@app.route("/api/opportunities", methods=["GET"])
def api_opportunities():
    category = request.args.get("category", "overall").strip().lower()
    sort = request.args.get("sort", "score").strip().lower()
    if category not in OpportunityService.CATEGORIES:
        return jsonify({"success": False, "error": "category 参数不正确"}), 400
    if sort not in OpportunityService.SORTS:
        return jsonify({"success": False, "error": "sort 参数不正确"}), 400
    try:
        price_min = _optional_query_float("price_min", minimum=0)
        price_max = _optional_query_float("price_max", minimum=0)
        min_score = _query_int("min_score", 0, 0, 100)
        min_confidence = _query_int("min_confidence", 0, 0, 100)
        page = _query_int("page", 1, 1, 10000)
        page_size = _query_int("page_size", 20, 1, 100)
        if price_min is not None and price_max is not None and price_min > price_max:
            raise ValueError("最低价格不能高于最高价格")
        data = OpportunityService().list(
            category=category,
            price_min=price_min,
            price_max=price_max,
            min_score=min_score,
            min_confidence=min_confidence,
            sort=sort,
            page=page,
            page_size=page_size,
        )
        return jsonify({"success": True, "data": data})
    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400
    except Exception:
        logger.exception("Opportunity list failed")
        return jsonify({"success": False, "error": "市场机会服务暂不可用"}), 500


def _optional_query_float(name: str, *, minimum: float) -> float | None:
    value = request.args.get(name, "").strip()
    if not value:
        return None
    try:
        number = float(value)
    except ValueError as exc:
        raise ValueError(f"{name} 参数不正确") from exc
    if not math.isfinite(number) or number < minimum:
        raise ValueError(f"{name} 参数不正确")
    return number


def _query_int(name: str, default: int, minimum: int, maximum: int) -> int:
    value = request.args.get(name, "").strip()
    try:
        number = int(value) if value else default
    except ValueError as exc:
        raise ValueError(f"{name} 参数不正确") from exc
    if not minimum <= number <= maximum:
        raise ValueError(f"{name} 参数不正确")
    return number


_WEAR_FALLBACK_PRIORITY = {
    "久经沙场": 0,
    "略有磨损": 1,
    "崭新出厂": 2,
    "破损不堪": 3,
    "战痕累累": 4,
}


def _wear_fallback_candidates(keyword: str, current_hash: str) -> list[Any]:
    """同饰品其他磨损，按更可能有报价的顺序排列（久经沙场优先）。"""
    base_name = split_wear_name(keyword)[0]
    candidates: list[tuple[int, Any]] = []
    for item in suggest_common_chinese_items(base_name, limit=30):
        item_base, wear = split_wear_name(item.name)
        if item_base != base_name or item.market_hash_name == current_hash:
            continue
        candidates.append((_WEAR_FALLBACK_PRIORITY.get(wear, 9), item))
    candidates.sort(key=lambda pair: pair[0])
    return [item for _, item in candidates]


@app.route("/api/history-sync", methods=["GET"])
def api_history_sync_status():
    market_hash_name = request.args.get("market_hash_name", "").strip()
    if not market_hash_name or len(market_hash_name) > 200:
        return jsonify({"success": False, "error": "商品标识不正确"}), 400
    return jsonify({"success": True, "data": _history_sync_payload(
        get_history_backfill_job(market_hash_name), market_hash_name,
    )})


@app.route("/api/history-sync/retry", methods=["POST"])
def api_history_sync_retry():
    body = request.get_json(silent=True) or {}
    market_hash_name = str(body.get("market_hash_name", "")).strip()
    if not market_hash_name or len(market_hash_name) > 200:
        return jsonify({"success": False, "error": "商品标识不正确"}), 400
    job = get_history_backfill_job(market_hash_name)
    if not job:
        return jsonify({"success": False, "error": "尚未创建历史同步任务"}), 404
    steamdt_key = os.environ.get("STEAMDT_API_KEY", "")
    if not steamdt_key:
        return jsonify({"success": False, "error": "未配置 STEAMDT_API_KEY"}), 503
    # 人工重试重置 attempts，重新给满自动重试预算。
    job = queue_history_backfill(
        job["item_name"], market_hash_name, job["available_days"],
        retry=True, reset_attempts=True,
    )
    _backfill_history_async(job["item_name"], market_hash_name, steamdt_key)
    return jsonify({"success": True, "data": _history_sync_payload(job, market_hash_name)})


@app.route("/api/analyze", methods=["GET"])
def api_analyze():
    keyword = request.args.get("keyword", "").strip()
    if not keyword:
        return jsonify({"success": False, "error": "请输入饰品名称"}), 400
    if len(keyword) > 200:
        return jsonify({"success": False, "error": "饰品名称过长"}), 400

    requested_template_id = None
    raw_template_id = request.args.get("template_id", "").strip()
    if raw_template_id:
        try:
            requested_template_id = int(raw_template_id)
        except ValueError:
            return jsonify({"success": False, "error": "template_id 格式不正确"}), 400
        if requested_template_id <= 0:
            return jsonify({"success": False, "error": "template_id 必须为正整数"}), 400

    steamdt_key = os.environ.get("STEAMDT_API_KEY", "")
    if not steamdt_key:
        return jsonify({"success": False, "error": "未配置 STEAMDT_API_KEY，无法获取市场行情"}), 503

    try:
        requested_hash_name = request.args.get("market_hash_name", "").strip()
        resolved_candidates = []
        template_id = 0
        if requested_hash_name:
            from src.services.item_resolver import ResolvedItem
            resolved_candidates = [ResolvedItem(keyword, requested_hash_name)]
            template_id = _resolve_youpin_template_id(
                requested_hash_name,
                requested_template_id,
            )
        if not resolved_candidates:
            resolved_item = resolve_common_chinese_name(keyword)
            if resolved_item is not None:
                resolved_candidates = [resolved_item]
        if not resolved_candidates:
            local_candidates = suggest_common_chinese_items(keyword, limit=30)
            base_names = {split_wear_name(item.name)[0] for item in local_candidates}
            if len(base_names) == 1:
                preferred = prefer_resolved_item(local_candidates)
                resolved_candidates = [preferred] if preferred else []
            elif len(base_names) > 1:
                raise AmbiguousItemError("匹配到多个饰品，请从联想列表中选择")
        if not resolved_candidates:
            try:
                resolved_item = SteamMarketNameResolver(timeout=(0.5, 1.0)).resolve(keyword)
            except Exception:
                resolved_item = None
            if resolved_item is not None:
                resolved_candidates = [resolved_item]
        if not resolved_candidates:
            from src.services.item_resolver import ResolvedItem
            resolved_candidates = [ResolvedItem(localize_market_hash_name(keyword), keyword)]

        resolved_item = resolved_candidates[0]
        market_service = MarketService(create_interactive_client(steamdt_key))
        market_data = market_service.get_market_data(
            resolved_item.name,
            resolved_item.market_hash_name,
            history_days=365,
        )
        fallback_from = None
        if market_data.current_price is None:
            # SteamDT 对个别磨损没有报价，回退到同饰品更常见的磨损，避免整单失败。
            for candidate in _wear_fallback_candidates(
                resolved_item.name, resolved_item.market_hash_name
            ):
                fallback_data = market_service.get_market_data(
                    candidate.name,
                    candidate.market_hash_name,
                    history_days=365,
                )
                if fallback_data.current_price is not None:
                    fallback_from = resolved_item.market_hash_name
                    market_data = fallback_data
                    break
        if market_data.current_price is None:
            return jsonify({"success": False, "error": f"SteamDT 未返回有效行情: {keyword}"}), 404

        item_name = market_data.item_name
        market_hash_name = market_data.market_hash_name
        if not requested_hash_name or fallback_from:
            template_id = _resolve_youpin_template_id(market_hash_name, requested_template_id)
        market_data.template_id = template_id
        if 0 < template_id < _LOCAL_TEMPLATE_ID_BASE:
            market_data.data_sources["youpin"] = "ok"
        MarketService.include_current_snapshot(market_data)
        metrics = calculate_market_metrics(market_data.history, market_data.current_price)
        ai_report = {"status": "not_requested", "content": None, "provider": "deepseek", "error": None}
        data = _serialize_v5_result(market_data, metrics, ai_report)
        if fallback_from:
            data["wear_fallback"] = {
                "from": fallback_from,
                "to": market_data.market_hash_name,
            }
        data["ai_context_id"] = _ai_access_store.save_context({
            "market_data": market_data.to_dict(),
            "metrics": metrics,
        })
        available_days = get_price_history_day_count(market_hash_name)
        listing_days = get_listing_history_day_count(market_hash_name)
        hourly_points = get_hourly_price_history_count(market_hash_name)
        existing_job = get_history_backfill_job(market_hash_name)
        needs_synchronized_upgrade = _needs_synchronized_history(
            existing_job, listing_days, hourly_points,
            synchronized_latest_at=get_latest_synchronized_history_at(market_hash_name),
            snapshot_listing_fresh=_synchronized_tail_is_fresh(
                get_latest_snapshot_listing_at(market_hash_name)
            ),
        )
        data["history_sync"] = _history_sync_payload(existing_job, market_hash_name) if (
            existing_job and not (
                existing_job.get("status") == "completed" and needs_synchronized_upgrade
            )
        ) else {
            "status": "queued",
            "available_days": available_days,
            "expected_points": None,
            "inserted_points": 0,
            "error": None,
            "source": "unknown",
            "stale": False,
            "last_synced_at": get_latest_synchronized_history_at(market_hash_name),
            "degraded_reason": None,
        }
        submitted = submit_background_task(
            _persist_web_analysis,
            deepcopy(market_data),
            template_id=template_id,
            keyword=keyword,
            result_json=_json.dumps(data, ensure_ascii=False, default=str),
            user_id=session.get("user_id"),
            steamdt_key=steamdt_key,
        )
        if not submitted and (existing_job is None or needs_synchronized_upgrade):
            data["history_sync"] = _history_sync_payload(None)

        return jsonify({"success": True, "data": data})
    except SteamDTAPIError as e:
        return jsonify({"success": False, "error": f"SteamDT 行情获取失败: {e}"}), 502
    except TemplateMappingError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    except AmbiguousItemError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    except ValueError as e:
        return jsonify({"success": False, "error": str(e)}), 404
    except Exception:
        logger.exception("Analysis request failed")
        return jsonify({"success": False, "error": "分析服务暂不可用，请稍后重试"}), 500


@app.route("/api/ai-analysis", methods=["POST"])
def api_ai_analysis():
    """生成 AI 报告；登录用户按账号额度，匿名访客按 IP 额度，个人 Key 仅用于本次请求。"""
    body = request.get_json(silent=True) or {}
    context_id = str(body.get("context_id") or "").strip()
    length = str(body.get("length") or "detailed").strip().lower()
    perspective = str(body.get("perspective") or "balanced").strip().lower()
    if not context_id or len(context_id) > 100:
        return jsonify({"success": False, "error": "AI 分析上下文无效", "error_code": "ai_context_invalid"}), 400
    if length not in AI_LENGTHS or perspective not in AI_PERSPECTIVES:
        return jsonify({"success": False, "error": "AI 分析参数不正确", "error_code": "ai_parameters_invalid"}), 400

    user_id = session.get("user_id")
    if user_id:
        subject_id = int(user_id)
        daily_limit = _positive_env_int("AI_DAILY_LIMIT", 100)
        rate_limit = _positive_env_int("AI_RATE_LIMIT_PER_MINUTE", 5)
        rate_key = f"ai:user:{subject_id}"
    else:
        # 账号模块关闭后 AI 仍可用：匿名访问者按 IP 计额度，严格于注册账号。
        client_ip = request.remote_addr or "unknown"
        subject_id = anonymous_subject_id(client_ip)
        daily_limit = _positive_env_int("AI_ANON_DAILY_LIMIT", 100)
        rate_limit = _positive_env_int("AI_ANON_RATE_LIMIT_PER_MINUTE", 10)
        rate_key = f"ai:anon:{client_ip}"
    if not _ai_access_store.consume_rate_limit(
        rate_key, limit=rate_limit, window_seconds=60
    ):
        return jsonify({
            "success": False,
            "error": "AI 请求过于频繁，请稍后再试",
            "error_code": "ai_rate_limited",
        }), 429

    context = _ai_access_store.get_context(context_id)
    if not context:
        return jsonify({
            "success": False,
            "error": "行情数据已过期，请重新查询后再分析",
            "error_code": "ai_context_expired",
        }), 410

    try:
        market_data = MarketData(**context["market_data"])
        metrics = context["metrics"]
    except (KeyError, TypeError, ValueError):
        return jsonify({"success": False, "error": "AI 分析上下文损坏", "error_code": "ai_context_invalid"}), 400

    cache_key = _ai_report_cache_key(
        market_data, metrics, length=length, perspective=perspective
    )
    quota = _ai_access_store.get_daily_quota(subject_id, limit=daily_limit)
    cached = _ai_access_store.get_cached_report(cache_key)
    if cached:
        return jsonify({"success": True, "data": {
            **cached,
            "quota": quota.to_dict(),
            "cached": True,
            "using_personal_key": False,
        }})

    global_limit = _positive_env_int("AI_MAX_CONCURRENCY", 2)
    if not _ai_access_store.acquire_slot(subject_id, global_limit=global_limit):
        return jsonify({
            "success": False,
            "error": "已有 AI 请求处理中，或当前服务繁忙",
            "error_code": "ai_busy",
        }), 429

    personal_key = request.headers.get("X-DeepSeek-Api-Key", "").strip()
    if len(personal_key) > 512:
        _ai_access_store.release_slot(subject_id)
        return jsonify({"success": False, "error": "个人 API Key 格式不正确", "error_code": "personal_key_invalid"}), 400

    reservation = None
    try:
        if not personal_key:
            reservation = _ai_access_store.reserve_daily_quota(subject_id, limit=daily_limit)
            if not reservation.allowed:
                return jsonify({
                    "success": False,
                    "error": "今日免费 AI 分析次数已用完，可使用自己的 DeepSeek API Key",
                    "error_code": "ai_quota_exceeded",
                    "data": {"quota": reservation.to_dict(), "allow_personal_key": True},
                }), 429

        report = AIAnalyzer(api_key=personal_key or None).analyze(
            replace(
                market_data,
                item_name=display_item_name(market_data.market_hash_name, market_data.item_name),
            ),
            metrics,
            length=length,
            perspective=perspective,
        ).to_dict()
        success = report.get("status") == "ok"
        if reservation:
            _ai_access_store.finish_daily_quota(reservation, success=success)
            reservation = None
        if success:
            _ai_access_store.put_cached_report(
                cache_key,
                report,
                ttl_seconds=_positive_env_int("AI_CACHE_TTL_SECONDS", 21600),
            )
        quota = _ai_access_store.get_daily_quota(subject_id, limit=daily_limit)
        return jsonify({"success": True, "data": {
            **report,
            "quota": quota.to_dict(),
            "cached": False,
            "using_personal_key": bool(personal_key),
        }})
    except Exception:
        logger.exception("AI analysis request failed for subject_id=%s", subject_id)
        if reservation:
            _ai_access_store.finish_daily_quota(reservation, success=False)
            reservation = None
        return jsonify({
            "success": False,
            "error": "AI 分析服务暂不可用，请稍后重试",
            "error_code": "ai_service_error",
        }), 503
    finally:
        if reservation:
            _ai_access_store.finish_daily_quota(reservation, success=False)
        _ai_access_store.release_slot(subject_id)


# ── Favorites ───────────────────────────────────────────────────────


@app.route("/api/favorites", methods=["GET"])
@login_required
def api_favorites():
    uid = session["user_id"]
    favs = get_favorites(uid)
    for favorite in favs:
        favorite["image_url"] = resolve_item_image(
            favorite.get("market_hash_name"), favorite.get("name")
        )
        favorite["name"] = display_item_name(
            favorite.get("market_hash_name") or favorite.get("name"),
            favorite.get("name"),
        )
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
    if not all(math.isfinite(value) and value >= 0 for value in (price, steam)):
        return jsonify({"success": False, "error": "价格格式不正确"}), 400

    market_hash_name = str(body.get("market_hash_name") or "").strip()
    if tid <= 0 and not market_hash_name:
        return jsonify({"success": False, "error": "缺少商品标识"}), 400
    if market_hash_name:
        if len(market_hash_name) > 200:
            return jsonify({"success": False, "error": "商品标识不正确"}), 400
        try:
            verified_id = _resolve_youpin_template_id(
                market_hash_name,
                tid if tid > 0 else None,
            )
        except TemplateMappingError as e:
            return jsonify({"success": False, "error": str(e)}), 400
        if tid <= 0:
            tid = verified_id
        elif verified_id != tid:
            return jsonify({"success": False, "error": "暂时无法验证商品 ID，请稍后重试"}), 503

    ok = add_favorite(uid, tid, name, price, steam, market_hash_name or None)
    if not ok:
        return jsonify({"success": False, "error": "已收藏或参数错误"}), 409

    # 首次收藏时立即采集快照
    try:
        if price > 0:
            add_snapshot(tid, price)
    except Exception:
        pass

    return jsonify({"success": True, "data": {"template_id": tid}})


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


@app.route("/api/history", methods=["GET", "DELETE"])
@login_required
def api_history():
    uid = session["user_id"]
    if request.method == "DELETE":
        return jsonify({"success": True, "data": {"deleted": clear_history(uid)}})
    items = get_history(uid)
    for item in items:
        result: dict[str, Any] = {}
        try:
            parsed = _json.loads(item.pop("result_json", "") or "{}")
            if isinstance(parsed, dict):
                result = parsed
        except (TypeError, ValueError):
            pass
        market_hash_name = result.get("market_hash_name")
        item["market_hash_name"] = market_hash_name
        item["display_name"] = display_item_name(
            market_hash_name or item.get("keyword"),
            result.get("name") or item.get("keyword"),
        )
        resolved_image = resolve_item_image(
            market_hash_name, result.get("name"), item.get("keyword")
        )
        stored_image = result.get("image_url")
        item["image_url"] = (
            resolved_image
            if resolved_image != "/empty-weapon.webp" or stored_image == "/empty-weapon.webp"
            else stored_image or resolved_image
        )

    # 历史记录按饰品聚合：同一饰品的不同磨损只保留最近的一条，展示名去掉磨损后缀。
    # 记录本身按时间倒序，因此第一条即最新；key 与 market_hash_name 仍指向最近查看的磨损，
    # 点击后直接回到该磨损的行情页。
    grouped: list[dict[str, Any]] = []
    seen_items: set[str] = set()
    for item in items:
        base_name = split_wear_name(
            str(item.get("display_name") or item.get("keyword") or "")
        )[0].strip()
        if base_name:
            item["display_name"] = base_name
            if base_name in seen_items:
                continue
            seen_items.add(base_name)
        grouped.append(item)
    return jsonify({"success": True, "data": grouped})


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


# ── V社动向监控 ─────────────────────────────────────────────────────

def _valve_update_payload(row: dict) -> dict:
    """只暴露前端需要的字段，不泄露 content_hash 等内部列。"""
    return {
        "id": row.get("id"),
        "source": row.get("source"),
        "title": row.get("title"),
        "url": row.get("url"),
        "summary": row.get("summary"),
        "ai_analysis": row.get("ai_analysis"),
        "impact_level": row.get("impact_level"),
        "score": row.get("score"),
        "tags": row.get("tags") or [],
        "published_at": row.get("published_at"),
        "fetched_at": row.get("fetched_at"),
    }


@app.route("/api/valve-updates", methods=["GET"])
def api_valve_updates():
    """V社动向列表；共享市场情报，与 /api/opportunities 一致不要求登录。"""
    from src.db import list_valve_updates

    def _int_arg(name: str, default: int, low: int, high: int) -> int:
        try:
            return max(low, min(int(request.args.get(name, default)), high))
        except (TypeError, ValueError):
            return default

    limit = _int_arg("limit", 50, 1, 200)
    offset = _int_arg("offset", 0, 0, 1_000_000)
    source = (request.args.get("source") or "").strip() or None
    impact_level = (request.args.get("impact_level") or "").strip().lower() or None
    if impact_level and impact_level not in {"high", "medium", "low", "none"}:
        return jsonify({"success": False, "error": "impact_level 取值不正确"}), 400

    rows = list_valve_updates(
        limit=limit, offset=offset, source=source, impact_level=impact_level,
    )
    return jsonify({
        "success": True,
        "data": {
            "items": [_valve_update_payload(row) for row in rows],
            "limit": limit,
            "offset": offset,
            "count": len(rows),
        },
    })


@app.route("/api/valve-updates/latest", methods=["GET"])
def api_valve_updates_latest():
    """最新一条高影响动向；无高影响记录时退回最新一条，供前端顶部提示。"""
    from src.db import list_valve_updates

    rows = list_valve_updates(limit=1, impact_level="high") or list_valve_updates(limit=1)
    return jsonify({
        "success": True,
        "data": _valve_update_payload(rows[0]) if rows else None,
    })


@app.route("/api/valve-updates/health", methods=["GET"])
def api_valve_updates_health():
    """采集健康度：最近检查时间、最近一次抓取/入库数量、待推送条数。

    列表接口只返回公告本身，分不清「没新公告」和「采集坏了」；这个接口把
    心跳与最近一轮的计数单独暴露出来，前端据此显示采集状态。
    """
    from src.db import get_conn

    conn = get_conn()
    row = conn.execute(
        "SELECT status, last_seen_at, last_success_at, last_error, metadata_json "
        "FROM service_heartbeats WHERE service_name = 'valve_monitor'"
    ).fetchone()
    latest_at = conn.execute("SELECT MAX(fetched_at) FROM valve_updates").fetchone()[0]
    conn.close()

    meta: dict = {}
    if row and row["metadata_json"]:
        try:
            meta = _json.loads(row["metadata_json"])
        except (TypeError, ValueError):
            meta = {}
    interval = int(meta.get("interval_minutes") or 0)
    status = "unknown"
    if row:
        status = "ok"
        try:
            checked = datetime.strptime(
                str(row["last_seen_at"] or ""), "%Y-%m-%d %H:%M:%S",
            ).replace(tzinfo=timezone.utc)
            age = (datetime.now(timezone.utc) - checked).total_seconds()
            if interval and age > interval * 60 * 2:
                status = "stale"
        except ValueError:
            status = "stale"
    return jsonify({"success": True, "data": {
        "status": status,
        "last_checked_at": row["last_seen_at"] if row else None,
        "last_success_at": row["last_success_at"] if row else None,
        "last_error": row["last_error"] if row else None,
        "latest_update_at": latest_at,
        "fetched": int(meta.get("fetched") or 0),
        "inserted": int(meta.get("inserted") or 0),
        "analyzed": int(meta.get("analyzed") or 0),
        "pending_notify": int(meta.get("pending_notify") or 0),
        "email_configured": bool(meta.get("email_configured")),
        "interval_minutes": interval,
    }})


def main() -> None:
    _ensure_keys()
    init_db()
    from src.scheduler import (
        start_opportunity_collector,
        start_price_collector,
        start_scheduler,
        start_valve_monitor,
    )
    snapshot_scheduler = start_scheduler(interval_minutes=30)
    price_collector = start_price_collector()
    opportunity_collector = start_opportunity_collector()
    opportunity_collector = start_opportunity_collector()
    valve_monitor = start_valve_monitor()
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "5080"))
    url = f"http://{host}:{port}"
    print(f"  CS2饰品哨兵已启动: {url}")
    print(f"  按 Ctrl+C 停止")
    webbrowser.open(url)
    try:
        app.run(host=host, port=port, debug=False)
    finally:
        snapshot_scheduler.stop()
        if price_collector:
            price_collector.stop()
        if opportunity_collector:
            opportunity_collector.stop()
        if valve_monitor:
            valve_monitor.stop()


if __name__ == "__main__":
    main()
