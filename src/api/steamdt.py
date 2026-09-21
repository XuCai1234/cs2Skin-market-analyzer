"""
SteamDT 开放平台 API 客户端
"""

from __future__ import annotations

import logging
import random
import threading
import time
from typing import Any

import requests

logger = logging.getLogger(__name__)


class SteamDTAPIError(Exception):
    """SteamDT API 调用异常"""


class SteamDTClient:
    """SteamDT 饰品价格查询客户端"""

    BASE_URL = "https://open.steamdt.com"
    cache_namespace = BASE_URL
    _thread_local = threading.local()

    def __init__(self, api_key: str, timeout: int = 15, max_retries: int = 2) -> None:
        self._session = self._session_for_api_key(api_key)
        self._timeout = timeout
        self._max_retries = max_retries

    @classmethod
    def _session_for_api_key(cls, api_key: str) -> requests.Session:
        """每个线程、每个密钥复用一个 Session，避免跨线程共享可变状态。"""
        sessions = getattr(cls._thread_local, "sessions", None)
        if sessions is None:
            sessions = {}
            cls._thread_local.sessions = sessions
        session = sessions.get(api_key)
        if session is None:
            session = requests.Session()
            session.headers.update({
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            })
            sessions[api_key] = session
        return session

    # ── 业务 API ───────────────────────────────────────────────────

    def get_price_single(self, market_hash_name: str) -> list[dict[str, Any]]:
        """查询单个饰品在各平台的价格（60次/分钟）"""
        data = self._get("/open/cs2/v1/price/single", params={"marketHashName": market_hash_name})
        return data if isinstance(data, list) else []

    def get_price_kline(
        self,
        market_hash_name: str,
        *,
        kline_type: int = 2,
        platform: str = "STEAM",
    ) -> list[list[Any]]:
        """查询价格 K 线；type=2 为 SteamDT 提供的一年日线范围。"""
        data = self._post(
            "/open/cs2/item/v1/kline",
            {
                "marketHashName": market_hash_name,
                "type": kline_type,
                "platform": platform,
                "specialStyle": "",
            },
        )
        return data if isinstance(data, list) else []

    # ── HTTP 层 ───────────────────────────────────────────────────

    def _get(self, path: str, params: dict[str, str] | None = None) -> Any:
        url = f"{self.BASE_URL}{path}"

        for attempt in range(self._max_retries + 1):
            try:
                resp = self._session.get(url, params=params, timeout=self._timeout)
                body = resp.json() if resp.text else {}
            except requests.Timeout:
                if attempt < self._max_retries:
                    self._sleep_before_retry(attempt)
                    continue
                raise SteamDTAPIError(f"请求超时: {url}")
            except Exception as e:
                raise SteamDTAPIError(f"请求失败: {e}")

            if resp.status_code == 404:
                raise SteamDTAPIError(f"接口不存在: {path}")

            if resp.status_code == 429:
                if attempt < self._max_retries:
                    self._sleep_before_retry(attempt)
                    continue
                raise SteamDTAPIError("请求过于频繁 (429)")

            try:
                resp.raise_for_status()
            except requests.HTTPError:
                raise SteamDTAPIError(f"HTTP 错误 {resp.status_code}: {url}")

            if isinstance(body, dict):
                success = body.get("success", False)
                if not success:
                    code = body.get("errorCode", -1)
                    msg = body.get("errorMsg", "未知错误")
                    raise SteamDTAPIError(f"业务错误 (code={code}): {msg}")
                return body.get("data")

            return body

    def _post(self, path: str, payload: dict[str, Any]) -> Any:
        url = f"{self.BASE_URL}{path}"
        for attempt in range(self._max_retries + 1):
            try:
                resp = self._session.post(url, json=payload, timeout=self._timeout)
                body = resp.json() if resp.text else {}
            except requests.Timeout:
                if attempt < self._max_retries:
                    self._sleep_before_retry(attempt)
                    continue
                raise SteamDTAPIError(f"请求超时: {url}")
            except Exception as e:
                raise SteamDTAPIError(f"请求失败: {e}")

            if resp.status_code == 429:
                if attempt < self._max_retries:
                    self._sleep_before_retry(attempt)
                    continue
                raise SteamDTAPIError("请求过于频繁 (429)")
            try:
                resp.raise_for_status()
            except requests.HTTPError:
                raise SteamDTAPIError(f"HTTP 错误 {resp.status_code}: {url}")
            if isinstance(body, dict):
                if not body.get("success", False):
                    raise SteamDTAPIError(
                        f"业务错误 (code={body.get('errorCode', -1)}): {body.get('errorMsg', '未知错误')}"
                    )
                return body.get("data")
            return body

    @staticmethod
    def _sleep_before_retry(attempt: int) -> None:
        delay = (2 ** attempt) + random.uniform(0.5, 1.5)
        time.sleep(delay)
