"""
悠悠有品 API 客户端
"""

from __future__ import annotations

import json
import logging
import os
import random
import string
import time
import uuid
from decimal import Decimal
from typing import Any, TypeAlias

import requests

from src.api.crypt import UUApiCrypt
from src.models.models import (
    OnSaleItem,
    PriceTrendResponse,
    SaleTemplate,
    TemplateDetail,
    TradeDataPoint,
    parse_decimal,
)

logger = logging.getLogger(__name__)


class YouPinAPIError(Exception):
    """API 调用异常"""


def _random_str(length: int) -> str:
    return "".join(random.choice(string.ascii_letters + string.digits) for _ in range(length))


def _bump_version(ver: str) -> str:
    """App 版本号自动递增（x.y.z → x.y.z+1）"""
    parts = ver.split(".")
    try:
        last = int(parts[-1])
        parts[-1] = str(last + 1)
        return ".".join(parts)
    except (ValueError, IndexError):
        return "5.28.4"


RequestTimeout: TypeAlias = float | tuple[float, float]


class YouPinClient:
    """悠悠有品 API 封装客户端"""

    BASE_URL = "https://api.youpin898.com"

    def __init__(self, timeout: RequestTimeout = 15, max_retries: int = 2) -> None:
        self._session = requests.Session()
        self._token: str | None = os.environ.get("YOUPIN_TOKEN") or os.environ.get("YOUPIN_COOKIE")
        self._device_token = _random_str(32)
        self._device_id = _random_str(32)
        self._uk: str | None = None
        self._uk_time: float = 0
        self._last_total_count: int = 0

        self._session.headers.update({
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": "okhttp/3.14.9",
            "App-Version": "5.28.3",
            "AppType": "4",
            "deviceType": "1",
            "package-type": "uuyp",
            "DeviceToken": self._device_token,
            "DeviceId": self._device_id,
            "platform": "pc",
            "Gameid": "730",
            "Device-Info": json.dumps({
                "deviceId": self._device_id,
                "deviceType": self._device_id,
                "hasSteamApp": 1,
                "requestTag": _random_str(32).upper(),
                "systemName": "Windows",
                "systemVersion": "11",
            }, ensure_ascii=False),
        })
        if self._token:
            self._session.headers["authorization"] = f"Bearer {self._token}"
        self._timeout = timeout
        self._max_retries = max_retries

    # ── UK 令牌 ───────────────────────────────────────────────────

    def _fetch_uk(self) -> str | None:
        """从 /api/deviceW2 获取有效 uk 令牌"""
        # 缓存 30 秒
        if self._uk and (time.time() - self._uk_time < 30):
            return self._uk

        try:
            api_crypt = UUApiCrypt(_random_str(16))
            data = {"iud": str(uuid.uuid4())}
            resp = self._session.post(
                f"{self.BASE_URL}/api/deviceW2",
                json={
                    "encryptedData": api_crypt.uu_encrypt(json.dumps(data)),
                    "encryptedAesKey": api_crypt.get_encrypted_aes_key(),
                },
                timeout=self._timeout,
            )
            if resp.status_code == 200 and resp.content:
                result = json.loads(api_crypt.uu_decrypt(resp.content))
                self._uk = result.get("u", "")
                self._uk_time = time.time()
                return self._uk
        except Exception as e:
            logger.warning("UK 令牌获取失败: %s", e)
            raise

    @property
    def last_total_count(self) -> int:
        """最近一次 get_on_sale_list 返回的商品总数"""
        return self._last_total_count

    def _ensure_uk(self) -> None:
        """确保 uk header 已设置（PC 端点需要）"""
        try:
            uk = self._fetch_uk()
            if uk:
                self._session.headers["uk"] = uk
        except Exception:
            logger.warning("无法获取 UK 令牌，跳过设置")

    def _remove_uk(self) -> None:
        self._session.headers.pop("uk", None)

    # ── 平台切换 ───────────────────────────────────────────────────

    def _use_pc_platform(self) -> None:
        self._session.headers["platform"] = "pc"
        self._session.headers["Device-Info"] = json.dumps({
            "deviceId": self._device_id,
            "deviceType": self._device_id,
            "hasSteamApp": 1,
            "requestTag": _random_str(32).upper(),
            "systemName": "Android",
            "systemVersion": "15",
        }, ensure_ascii=False)
        self._ensure_uk()

    def _use_android_platform(self) -> None:
        self._session.headers["platform"] = "android"
        self._session.headers["Device-Info"] = json.dumps({
            "deviceId": self._device_id,
            "deviceType": self._device_id,
            "hasSteamApp": 1,
            "requestTag": _random_str(32).upper(),
            "systemName": "Android",
            "systemVersion": "15",
        }, ensure_ascii=False)
        self._remove_uk()

    # ── 业务 API ───────────────────────────────────────────────────

    def search(self, keywords: str, list_type: str = "10") -> list[SaleTemplate]:
        self._use_pc_platform()
        payload: dict[str, Any] = {
            "keyWords": keywords,
            "listType": list_type,
        }
        try:
            data = self._post("/api/homepage/pc/goods/market/querySaleTemplate", payload)
        finally:
            self._use_android_platform()

        if not isinstance(data, list):
            return []
        return [SaleTemplate(**item) for item in data]

    def get_detail(
        self,
        template_id: int,
        game_id: str = "730",
        list_type: str = "10",
        order_type: str = "1",
    ) -> TemplateDetail:
        self._use_pc_platform()
        payload: dict[str, Any] = {
            "gameId": game_id,
            "listType": list_type,
            "templateId": str(template_id),
            "orderType": order_type,
        }
        try:
            data = self._post("/api/homepage/pc/goods/market/queryTemplateDetail", payload)
        finally:
            self._use_android_platform()

        return TemplateDetail(**data) if isinstance(data, dict) else TemplateDetail()

    def get_on_sale_list(
        self,
        template_id: int,
        game_id: str = "730",
        list_type: str = "10",
        page_index: int = 1,
        page_size: int = 20,
    ) -> list[OnSaleItem]:
        self._use_pc_platform()
        payload: dict[str, Any] = {
            "gameId": game_id,
            "listType": list_type,
            "templateId": str(template_id),
            "pageIndex": page_index,
            "pageSize": page_size,
            "orderType": "1",
        }
        try:
            full_body = self._post_raw("/api/homepage/pc/goods/market/queryOnSaleCommodityList", payload)
        finally:
            self._use_android_platform()

        if isinstance(full_body, dict):
            self._last_total_count = full_body.get("TotalCount", 0)
            items = full_body.get("Data", [])
        else:
            self._last_total_count = 0
            items = full_body if isinstance(full_body, list) else []

        if not isinstance(items, list):
            items = []
        return [OnSaleItem(**item) for item in items]

    def get_lowest_price(
        self,
        template_id: int,
        game_id: str = "730",
        list_type: str = "10",
    ) -> Decimal | None:
        items = self.get_on_sale_list(template_id, game_id, list_type, page_size=5)
        prices = [price for item in items if (price := parse_decimal(item.price)) > 0]
        return min(prices) if prices else None

    def get_price_trend(
        self,
        template_id: int,
        game_id: str = "730",
        days: int = 30,
    ) -> list[TradeDataPoint]:
        payload: dict[str, Any] = {
            "gameId": game_id,
            "templateId": str(template_id),
            "days": days,
            "orderType": "1",
        }
        data = self._post("/api/youpin/price/trend/data", payload)
        if isinstance(data, dict):
            # API 对无交易数据的新饰品返回 null，强制转为空列表
            if data.get("tradeDataList") is None:
                data["tradeDataList"] = []
            result = PriceTrendResponse(**data)
        else:
            result = PriceTrendResponse()
        return result.tradeDataList

    # ── HTTP 层 ───────────────────────────────────────────────────

    def _request(self, path: str, payload: dict[str, Any], extract_data: bool = True) -> Any:
        """统一 HTTP 请求方法。

        Args:
            path: API 路径。
            payload: 请求体 JSON。
            extract_data: True 时自动解包响应中的 Data/data 字段。
        """
        url = f"{self.BASE_URL}{path}"

        for attempt in range(self._max_retries + 1):
            try:
                resp = self._session.post(url, json=payload, timeout=self._timeout)
                body = resp.json() if resp.text else {}
            except requests.Timeout:
                if attempt < self._max_retries:
                    self._sleep_before_retry(attempt)
                    continue
                raise YouPinAPIError(f"请求超时: {url}")
            except Exception as e:
                raise YouPinAPIError(f"请求失败: {e}")

            # 85100/84103: app 版本过低 → 自动升级 App-Version header 重试
            if isinstance(body, dict):
                code = body.get("Code", body.get("code"))
                if code in (85100, 84103) and attempt < self._max_retries:
                    current_ver = self._session.headers.get("App-Version", "5.28.3")
                    new_ver = _bump_version(current_ver)
                    self._session.headers["App-Version"] = new_ver
                    logger.info("App 版本自动升级: %s -> %s (code=%s)", current_ver, new_ver, code)
                    self._sleep_before_retry(attempt)
                    continue

                # 429 限流检查必须在业务错误之前，否则可能错误抛异常而放弃重试
                if resp.status_code == 429 and attempt < self._max_retries:
                    self._sleep_before_retry(attempt)
                    continue

                if code is not None and code not in (0, 1, 200):
                    msg = body.get("Message", body.get("msg", "未知错误"))
                    # 对 84103 错误打印更多调试信息
                    if code == 84103:
                        logger.warning("84103 错误 - URL: %s, platform: %s, App-Version: %s",
                                       url, self._session.headers.get("platform"), self._session.headers.get("App-Version"))
                    raise YouPinAPIError(f"业务错误 (code={code}): {msg}")

            try:
                resp.raise_for_status()
            except requests.HTTPError:
                if attempt < self._max_retries:
                    self._sleep_before_retry(attempt)
                    continue
                raise YouPinAPIError(f"HTTP 错误 {resp.status_code}: {url}")

            break

        if extract_data and isinstance(body, dict):
            data = body.get("Data", body.get("data"))
            if data is not None:
                return data

        return body

    def _post_raw(self, path: str, payload: dict[str, Any]) -> Any:
        """POST 请求，返回完整响应体（不解包 Data）"""
        return self._request(path, payload, extract_data=False)

    def _post(self, path: str, payload: dict[str, Any]) -> Any:
        """POST 请求，自动解包 Data 字段"""
        return self._request(path, payload, extract_data=True)

    @staticmethod
    def _sleep_before_retry(attempt: int) -> None:
        delay = (2 ** attempt) + random.uniform(0.5, 1.5)
        time.sleep(delay)
