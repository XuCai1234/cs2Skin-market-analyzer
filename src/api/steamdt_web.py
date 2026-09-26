"""Read SteamDT's public website trend through a normal local browser session."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Any
from urllib.parse import quote
from uuid import uuid4


class SteamDTWebTrendError(RuntimeError):
    """SteamDT website trend could not be read safely."""


class SteamDTWebTrendClient:
    """Fetch synchronized hourly and daily ask price/listing-count history.

    SteamDT's documented Open API only exposes price OHLC data. The public
    website exposes the paired series to a browser, so this client launches the
    user's installed Chrome/Edge and asks that page for its one-year range.
    """

    def __init__(self, timeout_seconds: float = 45) -> None:
        self._timeout = timeout_seconds
        frontend = Path(__file__).resolve().parents[2] / "frontend"
        self._cli = frontend / "node_modules" / "@playwright" / "cli" / "playwright-cli.js"
        self._script = frontend / "scripts" / "read-steamdt-year.js"

    def get_trends(self, market_hash_name: str) -> dict[str, list[list[Any]]]:
        item_name = market_hash_name.strip()
        if not item_name or len(item_name) > 200:
            raise ValueError("market_hash_name 格式不正确")
        node = shutil.which("node")
        if not node:
            raise SteamDTWebTrendError("本机未安装 Node.js")
        if not self._cli.is_file() or not self._script.is_file():
            raise SteamDTWebTrendError("SteamDT 历史同步脚本不存在")

        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        session_name = f"steamdt-sync-{uuid4().hex[:12]}"
        page_url = (
            f"https://www.steamdt.com/cs2/{quote(item_name, safe='')}"
            "?tab=trend&type=charts"
        )
        base_command = [node, str(self._cli), "--session", session_name]
        open_command = [*base_command, "open"]
        browser = os.environ.get("STEAMDT_PLAYWRIGHT_BROWSER", "").strip()
        if browser:
            open_command.append(f"--browser={browser}")
        open_command.append(page_url)
        try:
            with tempfile.TemporaryDirectory(
                prefix="steamdt-trend-", ignore_cleanup_errors=True,
            ) as temp_dir:
                try:
                    opened = subprocess.run(
                        open_command,
                        cwd=temp_dir,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        timeout=self._timeout,
                        check=False,
                        creationflags=creationflags,
                    )
                    if opened.returncode != 0:
                        raise SteamDTWebTrendError("SteamDT 页面加载失败")
                    completed = subprocess.run(
                        [*base_command, "--raw", "run-code", f"--filename={self._script}"],
                        cwd=temp_dir,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        timeout=self._timeout,
                        check=False,
                        creationflags=creationflags,
                    )
                finally:
                    subprocess.run(
                        [*base_command, "close"],
                        cwd=temp_dir,
                        capture_output=True,
                        timeout=10,
                        check=False,
                        creationflags=creationflags,
                    )
        except subprocess.TimeoutExpired as exc:
            raise SteamDTWebTrendError("SteamDT 在售数量历史请求超时") from exc
        raw_json = completed.stdout.strip()
        if not raw_json:
            raise SteamDTWebTrendError("SteamDT 在售数量历史读取失败")
        try:
            data = json.loads(raw_json)
            if isinstance(data, str):
                data = json.loads(data)
        except (json.JSONDecodeError, TypeError) as exc:
            raise SteamDTWebTrendError("SteamDT 在售数量历史响应无效") from exc
        if completed.returncode != 0:
            raise SteamDTWebTrendError("SteamDT 在售数量历史格式不正确")
        # 兼容旧脚本只返回一年日线数组的情况。
        if isinstance(data, list):
            return {"hourly": [], "daily": data}
        if not isinstance(data, dict):
            raise SteamDTWebTrendError("SteamDT 在售数量历史格式不正确")
        hourly = data.get("hourly")
        daily = data.get("daily")
        if not isinstance(hourly, list) or not isinstance(daily, list):
            raise SteamDTWebTrendError("SteamDT 在售数量历史格式不正确")
        return {"hourly": hourly, "daily": daily}

    def get_year_trend(self, market_hash_name: str) -> list[list[Any]]:
        """保留旧接口；新同步流程使用 get_trends 同时取小时和日数据。"""
        return self.get_trends(market_hash_name)["daily"]
