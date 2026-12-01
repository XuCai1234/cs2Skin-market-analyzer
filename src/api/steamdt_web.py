"""Read SteamDT's public website trend through a normal local browser session."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from typing import Any
from urllib.parse import quote


logger = logging.getLogger(__name__)


class SteamDTWebTrendError(RuntimeError):
    """SteamDT website trend could not be read safely."""


def _positive_seconds(raw: Any, default: float | None) -> float | None:
    """把环境变量/参数解析成正的秒数，非法值回落到默认值。"""
    if raw not in (None, ""):
        try:
            value = float(raw)
        except (TypeError, ValueError):
            value = None
        if value is not None and value > 0:
            return value
    return default


def _failure_detail(result: Any = None, *, stdout_chars: int = 0) -> str:
    """把子进程的退出码与 stderr 末尾拼成诊断后缀；不包含任何凭据。"""
    parts: list[str] = []
    if result is not None:
        code = getattr(result, "returncode", None)
        if code is not None:
            parts.append(f"exit={code}")
        stderr = " ".join(str(getattr(result, "stderr", "") or "").split())
        if stderr:
            parts.append(f"stderr={stderr[-400:]}")
        if stdout_chars:
            stdout = " ".join(str(getattr(result, "stdout", "") or "").split())
            if stdout:
                parts.append(f"stdout={stdout[:stdout_chars]}")
    return f"（{'；'.join(parts)}）" if parts else ""


class SteamDTWebTrendClient:
    """Fetch synchronized hourly and daily ask price/listing-count history.

    SteamDT's documented Open API only exposes price OHLC data. The public
    website exposes the paired series to a browser, so this client launches the
    user's installed Chrome/Edge and asks that page for its one-year range.
    """

    _DEFAULT_PAGE_TIMEOUT = 45.0
    # 页面脚本自己最多等 2×25 秒（近3个月 + 近1年两段响应），脚本阶段的预算
    # 必须明显大于这个和，否则后段偏慢必然整段超时并丢掉已读到的数据。
    _DEFAULT_SCRIPT_TIMEOUT = 120.0

    def __init__(
        self,
        timeout_seconds: float = _DEFAULT_PAGE_TIMEOUT,
        *,
        script_timeout_seconds: float | None = None,
    ) -> None:
        # timeout_seconds 保持原义（页面加载预算），脚本阶段用独立的更长预算。
        self._timeout = _positive_seconds(
            os.environ.get("STEAMDT_WEB_PAGE_TIMEOUT_SECONDS"), timeout_seconds,
        ) or self._DEFAULT_PAGE_TIMEOUT
        self._script_timeout = _positive_seconds(
            os.environ.get("STEAMDT_WEB_SCRIPT_TIMEOUT_SECONDS"), script_timeout_seconds,
        ) or self._DEFAULT_SCRIPT_TIMEOUT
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
        # 会话按进程复用：P1 的单 worker 队列是串行的，同一个浏览器可以接着用，
        # 省掉每件饰品重新拉起 Chromium 的几秒开销；进程之间用 PID 隔离。
        session_name = (
            os.environ.get("STEAMDT_PLAYWRIGHT_SESSION", "").strip()
            or f"steamdt-sync-{os.getpid()}"
        )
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
        phase = "页面加载"
        budget = self._timeout
        keep_session = False
        completed: subprocess.CompletedProcess[str] | None = None
        started_at = time.monotonic()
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
                        raise SteamDTWebTrendError(
                            f"SteamDT 页面加载失败{_failure_detail(opened)}"
                        )
                    phase = "脚本执行"
                    budget = self._script_timeout
                    completed = subprocess.run(
                        [*base_command, "--raw", "run-code", f"--filename={self._script}"],
                        cwd=temp_dir,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        timeout=self._script_timeout,
                        check=False,
                        creationflags=creationflags,
                    )
                    keep_session = True
                finally:
                    # 成功就留着会话给下一次用；失败才关掉，避免坏状态拖累后续。
                    if not keep_session:
                        try:
                            subprocess.run(
                                [*base_command, "close"],
                                cwd=temp_dir,
                                capture_output=True,
                                timeout=10,
                                check=False,
                                creationflags=creationflags,
                            )
                        except subprocess.TimeoutExpired:
                            # 关闭会话失败不能掩盖真正的失败原因。
                            pass
        except subprocess.TimeoutExpired as exc:
            raise SteamDTWebTrendError(
                f"SteamDT 在售数量历史请求超时（{phase}，预算 {budget:g} 秒）"
            ) from exc
        elapsed = time.monotonic() - started_at
        logger.info(
            "SteamDT web trend read for %s in %.1fs (session=%s)",
            item_name, elapsed, session_name,
        )
        if completed is None:
            raise SteamDTWebTrendError("SteamDT 在售数量历史读取失败")
        raw_json = completed.stdout.strip()
        if not raw_json:
            raise SteamDTWebTrendError(
                f"SteamDT 在售数量历史读取失败{_failure_detail(completed)}"
            )
        try:
            data = json.loads(raw_json)
            if isinstance(data, str):
                data = json.loads(data)
        except (json.JSONDecodeError, TypeError) as exc:
            raise SteamDTWebTrendError(
                f"SteamDT 在售数量历史响应无效{_failure_detail(completed, stdout_chars=300)}"
            ) from exc
        if completed.returncode != 0:
            raise SteamDTWebTrendError(
                f"SteamDT 在售数量历史格式不正确{_failure_detail(completed, stdout_chars=300)}"
            )
        # 兼容旧脚本只返回一年日线数组的情况。
        if isinstance(data, list):
            return {"hourly": [], "daily": data}
        if not isinstance(data, dict):
            raise SteamDTWebTrendError("SteamDT 在售数量历史格式不正确")
        hourly = data.get("hourly")
        daily = data.get("daily")
        if not isinstance(hourly, list) or not isinstance(daily, list):
            raise SteamDTWebTrendError("SteamDT 在售数量历史格式不正确")
        errors = data.get("errors") if isinstance(data.get("errors"), dict) else {}
        if not hourly and not daily:
            detail = "；".join(
                f"{label}：{str(errors.get(key) or '未返回数据')[:160]}"
                for label, key in (("小时线", "hourly"), ("日线", "daily"))
            )
            raise SteamDTWebTrendError(f"SteamDT 网站趋势读取失败（{detail}）")
        if data.get("partial"):
            logger.warning(
                "SteamDT web trend returned partial ranges for market_hash_name=%s"
                " (hourly=%d, daily=%d, errors=%s)",
                item_name, len(hourly), len(daily), errors,
            )
        return {"hourly": hourly, "daily": daily}

    def get_year_trend(self, market_hash_name: str) -> list[list[Any]]:
        """保留旧接口；新同步流程使用 get_trends 同时取小时和日数据。"""
        return self.get_trends(market_hash_name)["daily"]
