"""
悠悠有品 CS2 饰品分析 — Web 服务器
"""
from __future__ import annotations

import os
import sys
import webbrowser

from flask import Flask, jsonify, request, send_file, send_from_directory

from src.analyzer.analyzer import SkinAnalyzer
from src.api.steamdt import SteamDTClient

app = Flask(__name__, static_folder=None)
_WEB_DIR = os.path.join(os.path.dirname(__file__), "web")


def _ensure_keys() -> None:
    """从 settings.local.json 加载 Token 和 SteamDT Key（若未设置）"""
    import json as _json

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
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/analyze", methods=["GET"])
def api_analyze():
    keyword = request.args.get("keyword", "").strip()
    if not keyword:
        return jsonify({"success": False, "error": "请输入饰品名称"}), 400

    try:
        steamdt_key = os.environ.get("STEAMDT_API_KEY", "")
        steamdt = SteamDTClient(steamdt_key) if steamdt_key else None
        analyzer = SkinAnalyzer(steamdt_client=steamdt)
        result = analyzer.analyze(keyword)
        data = result.model_dump(mode="json")
        # 将枚举、Decimal 等转为可序列化的字符串
        data["risk_level"] = result.risk_level.value
        data["suggestion"] = result.suggestion.value
        data["current_price"] = float(result.current_price)
        data["steam_price"] = float(result.steam_price)
        data["lowest_price"] = float(result.lowest_price)
        data["avg_price_7d"] = float(result.avg_price_7d)
        data["avg_price_30d"] = float(result.avg_price_30d)
        # trend_data 已在上层转为 float，这里 Pydantic 序列化后确保数值正常
        for td in data.get("trend_data", []):
            td["price"] = float(td.get("price", 0))
        for pp in data.get("platform_prices", []):
            pp["sell_price"] = float(pp.get("sell_price", 0))
            pp["bidding_price"] = float(pp.get("bidding_price", 0))
        return jsonify({"success": True, "data": data})
    except ValueError as e:
        return jsonify({"success": False, "error": str(e)}), 404
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


def main() -> None:
    _ensure_keys()
    host = "127.0.0.1"
    port = 5080
    url = f"http://{host}:{port}"
    print(f"  悠悠有品分析网页已启动: {url}")
    print(f"  按 Ctrl+C 停止")
    webbrowser.open(url)
    app.run(host=host, port=port, debug=False)


if __name__ == "__main__":
    main()
