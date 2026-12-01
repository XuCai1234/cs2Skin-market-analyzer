"""历史数据同步的单一判定、调度与重试中心。

Web 与小程序两个入口过去各抄一份「尾部新鲜度 / 退化重试」规则，判定口径
迟早漂移。这份模块把它们收成一套：

- 判定：payload 组装、是否需要重新同步；
- 调度：单 worker 有界队列 + 同名任务去重（不会为一次分析拉起两个浏览器）；
- 退避：按任务行 attempts 指数退避（1h → 24h 封顶），超过上限不再自动重试，
  避免永久退化的饰品每小时空转一次浏览器；
- 熔断：连续 N 次退化/失败后暂停 N 分钟，页面结构变化时不再全站空转。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
import queue as queue_module
from threading import Lock, Thread
from typing import Callable

from src.db import (
    get_latest_snapshot_listing_at,
    get_latest_synchronized_history_at,
    release_stale_claims,
)


logger = logging.getLogger(__name__)

# 4：任务行开始记录本次落盘口径（source / degraded_reason）。
HISTORY_SYNC_VERSION = 4
# 同步口径按小时出点：落盘尾部落后超过这个窗口，在售数量线就不再新鲜。
SYNCHRONIZED_TAIL_FRESH_AFTER = timedelta(hours=3)
# 同步一次覆盖一年日线 + 近三个月小时线，因此按天刷新即可。
SYNC_STALE_AFTER = timedelta(hours=20)
# 退化/失败后的自动重试间隔：1h、2h、4h、8h、16h、24h 封顶。
RETRY_BASE = timedelta(hours=1)
RETRY_CAP = timedelta(hours=24)
# 超过这次数不再自动重试，只保留人工「重试同步」。
MAX_AUTO_ATTEMPTS = 6
# 连续这么多次退化/失败就熔断，暂停一个冷却窗口。
BREAKER_THRESHOLD = 5
BREAKER_COOLDOWN = timedelta(minutes=15)
# 单 worker 队列长度上限；溢出时拒绝而不是无限堆积。
QUEUE_LIMIT = 16

SHANGHAI = timezone(timedelta(hours=8))


# ── 判定 ────────────────────────────────────────────────────────────


def job_finished_at(job: dict | None) -> datetime | None:
    """解析任务的完成时间；缺失或损坏时返回 None（不强行重排）。"""
    finished_at = (job or {}).get("finished_at")
    if not finished_at:
        return None
    try:
        return datetime.strptime(str(finished_at), "%Y-%m-%d %H:%M:%S").replace(
            tzinfo=timezone.utc,
        )
    except ValueError:
        return None


def tail_is_fresh(
    synchronized_latest_at: str | None, *, now: datetime | None = None,
) -> bool | None:
    """落盘的同步历史是否覆盖到最新；没有数据或时间损坏时返回 None。"""
    if not synchronized_latest_at:
        return None
    try:
        latest = datetime.strptime(
            str(synchronized_latest_at), "%Y-%m-%d %H:%M:%S",
        ).replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return (now or datetime.now(timezone.utc)) - latest <= SYNCHRONIZED_TAIL_FRESH_AFTER


def history_is_stale(job: dict | None, *, now: datetime | None = None) -> bool:
    """同步结果是否已经过期，需要重新拉取。"""
    finished = job_finished_at(job)
    if finished is None:
        return False
    return (now or datetime.now(timezone.utc)) - finished >= SYNC_STALE_AFTER


def retry_delay(attempts: int) -> timedelta:
    """按已失败次数算下一次自动重试的间隔，1h 起、24h 封顶。"""
    step = max(int(attempts or 0), 1)
    return min(RETRY_BASE * (2 ** min(step - 1, 8)), RETRY_CAP)


def attempts_from(job: dict | None) -> int:
    try:
        return max(int((job or {}).get("attempts") or 0), 0)
    except (TypeError, ValueError):
        return 0


def needs_sync(
    job: dict | None,
    listing_days: int,
    hourly_points: int = 0,
    *,
    now: datetime | None = None,
    synchronized_latest_at: str | None = None,
    snapshot_listing_fresh: bool | None = None,
) -> bool:
    """对旧版、过期或退化的已完成任务重新排队一次同步。

    ``snapshot_listing_fresh`` 为真表示本机快照已经兜住了在售数量的尾部：
    这时不再为了「尾部新鲜」去拉浏览器，只保留每日刷新。
    """
    if not job or job.get("status") != "completed":
        return False
    now = now or datetime.now(timezone.utc)
    attempts = attempts_from(job)
    if int(job.get("sync_version") or 0) < HISTORY_SYNC_VERSION:
        return True

    finished = job_finished_at(job)
    waited = finished is not None and now - finished >= retry_delay(attempts)
    exhausted = attempts >= MAX_AUTO_ATTEMPTS

    # 任务行写着「这次落盘的是单平台价格 K 线」：确定的退化，按退避重试。
    if str(job.get("source") or "") == "kline" and not exhausted and waited:
        return True

    if history_is_stale(job, now=now):
        # 按天刷新的下限；自动重试预算用完就不再拉起浏览器。
        return not exhausted

    if tail_is_fresh(synchronized_latest_at, now=now) is not True:
        if snapshot_listing_fresh is True:
            # 本机快照已经覆盖尾部：交给每日刷新，不再按小时拉起浏览器。
            return False
        if not exhausted and waited:
            # 数据旧（stale）不等于口径退化，但尾部既没同步线也没快照时仍需补一次。
            return True

    expected_points = int(job.get("expected_points") or 0)
    available_days = int(job.get("available_days") or listing_days or 0)
    expected_hourly = max(expected_points - available_days, 0)
    # SteamDT 近3个月通常约 2,000 个小时点。允许边界时间和少量缺口，
    # 但任务声称有完整小时数据而本地不足 80% 时重新同步。
    has_hourly_source = expected_hourly >= 24 * 30
    hourly_incomplete = hourly_points < int(expected_hourly * 0.8)
    listing_incomplete = listing_days < int(available_days * 0.8)
    if exhausted:
        # 自动重试预算已用完：只等人工「重试同步」。
        return False
    return has_hourly_source and (hourly_incomplete or listing_incomplete)


def next_retry_at(job: dict | None, *, now: datetime | None = None) -> str | None:
    """下一次自动重试的时间（上海时间）；不会自动重试时返回 None。"""
    if not job or job.get("status") not in ("completed", "failed"):
        return None
    attempts = attempts_from(job)
    if str(job.get("source") or "") == "sync" and job.get("status") == "completed":
        if not history_is_stale(job, now=now):
            return None
    if attempts >= MAX_AUTO_ATTEMPTS:
        return None
    finished = job_finished_at(job)
    if finished is None:
        return None
    return _local_stamp((finished + retry_delay(attempts)).strftime("%Y-%m-%d %H:%M:%S"))


def _local_stamp(stamp: str | None) -> str | None:
    """把库里存的 UTC 时间转成上海时间字符串，避免前端显示差 8 小时。"""
    if not stamp:
        return None
    try:
        parsed = datetime.strptime(str(stamp), "%Y-%m-%d %H:%M:%S").replace(
            tzinfo=timezone.utc,
        )
    except ValueError:
        return None
    return parsed.astimezone(SHANGHAI).strftime("%Y-%m-%d %H:%M:%S")


def payload(job: dict | None, market_hash_name: str | None = None) -> dict:
    """把同步任务行转成前端 payload。

    ``source`` 是写入时记录的事实：``sync`` = 网站同步历史（价格 + 全平台
    在售数量），``kline`` = 退化成单平台价格 K 线，``unknown`` = 旧任务没记录。
    ``stale`` 单独表达「数据过没过期」，与「口径退化」是两件事。
    """
    if not job:
        return {
            "status": "not_requested", "available_days": 0, "expected_points": None,
            "inserted_points": 0, "error": None, "source": "unknown",
            "stale": False, "last_synced_at": None, "degraded_reason": None,
            "attempts": 0, "next_retry_at": None, "snapshot_listing_at": None,
        }
    payload = {
        "status": job["status"],
        "available_days": min(int(job["available_days"] or 0), 365),
        "expected_points": job.get("expected_points"),
        "inserted_points": job.get("inserted_points") or 0,
        "error": job.get("error_message"),
        "source": str(job.get("source") or "unknown"),
        "stale": False,
        "last_synced_at": None,
        "degraded_reason": job.get("degraded_reason"),
        "attempts": attempts_from(job),
        "next_retry_at": next_retry_at(job),
        "snapshot_listing_at": None,
    }
    if market_hash_name:
        last_synced_at = get_latest_synchronized_history_at(market_hash_name)
        payload["last_synced_at"] = _local_stamp(last_synced_at)
        payload["snapshot_listing_at"] = _local_stamp(
            get_latest_snapshot_listing_at(market_hash_name),
        )
        if job["status"] == "completed":
            payload["stale"] = tail_is_fresh(last_synced_at) is not True
    return payload


# ── 熔断 ────────────────────────────────────────────────────────────


_state_lock = Lock()
_breaker = {"failures": 0, "opened_at": None}


def record_outcome(source: str) -> None:
    """记录一次同步结果；连续的退化/失败会打开熔断。"""
    with _state_lock:
        if source == "sync":
            _breaker["failures"] = 0
            _breaker["opened_at"] = None
            return
        _breaker["failures"] += 1
        if _breaker["failures"] >= BREAKER_THRESHOLD and _breaker["opened_at"] is None:
            _breaker["opened_at"] = datetime.now(timezone.utc)
            logger.warning(
                "History sync circuit breaker opened after %d consecutive failures",
                _breaker["failures"],
            )


def breaker_open(*, now: datetime | None = None) -> bool:
    with _state_lock:
        opened = _breaker["opened_at"]
        if opened is None:
            return False
        if (now or datetime.now(timezone.utc)) - opened >= BREAKER_COOLDOWN:
            _breaker["opened_at"] = None
            _breaker["failures"] = 0
            return False
        return True


def breaker_state() -> dict:
    with _state_lock:
        opened = _breaker["opened_at"]
        return {
            "open": opened is not None,
            "consecutive_failures": _breaker["failures"],
            "opened_at": _local_stamp(
                opened.strftime("%Y-%m-%d %H:%M:%S"),
            ) if opened else None,
        }


def accepting() -> bool:
    """当前是否还允许排队新的同步任务。"""
    return not breaker_open()


# ── 调度 ────────────────────────────────────────────────────────────


_queue: "queue_module.Queue[tuple[str, Callable[[], None]]]" = queue_module.Queue(
    maxsize=QUEUE_LIMIT,
)
_pending: set[str] = set()
_worker: Thread | None = None
_swept_orphans = False


def queue_depth() -> int:
    return _queue.qsize()


def submit(market_hash_name: str, run: Callable[[], None]) -> bool:
    """把一次回填放进单 worker 队列；重名、队列满或熔断时返回 False。

    返回 False 的调用方应把已认领的任务行退回 queued 或标记失败，不能假定
    任务会被执行。
    """
    name = (market_hash_name or "").strip()
    if not name or not accepting():
        return False
    with _state_lock:
        if name in _pending:
            return False
        _pending.add(name)
    try:
        _queue.put_nowait((name, run))
    except queue_module.Full:
        with _state_lock:
            _pending.discard(name)
        logger.warning("History sync queue is full; task for %s dropped", name)
        return False
    _ensure_worker()
    return True


def _ensure_worker() -> None:
    global _worker, _swept_orphans
    with _state_lock:
        if _worker is not None and _worker.is_alive():
            return
        if not _swept_orphans:
            _swept_orphans = True
            # 进程重启会把「已认领但没跑完」的任务留在 running，单 worker 不会
            # 去捡：这里先扫一遍，超过 30 分钟的一律退回 queued。
            try:
                released = release_stale_claims()
                if released:
                    logger.info("Released %d stale history sync claim(s)", released)
            except Exception:
                logger.exception("Failed to sweep stale history sync claims")
        _worker = Thread(target=_worker_loop, name="history-sync", daemon=True)
        _worker.start()


def _worker_loop() -> None:
    while True:
        name, run = _queue.get()
        try:
            run()
        except Exception:
            logger.exception("History sync task failed for market_hash_name=%s", name)
        finally:
            with _state_lock:
                _pending.discard(name)
            _queue.task_done()


def reset_state() -> None:
    """清空熔断与队列状态，仅供测试和本机排查使用。"""
    with _state_lock:
        _breaker["failures"] = 0
        _breaker["opened_at"] = None
        _pending.clear()
    while True:
        try:
            _queue.get_nowait()
        except queue_module.Empty:
            break
        else:
            _queue.task_done()
