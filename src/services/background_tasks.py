"""有界后台任务池，用于不影响接口响应的非关键持久化。"""
from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor, wait
import logging
from threading import BoundedSemaphore, Lock
from typing import Any, Callable


logger = logging.getLogger(__name__)
_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="market-persistence")
_slots = BoundedSemaphore(18)  # 2 个运行任务 + 最多 16 个排队任务
_history_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="history-backfill")
_history_slots = BoundedSemaphore(5)  # 1 个运行任务 + 最多 4 个排队任务
_futures: set[Future[Any]] = set()
_futures_lock = Lock()


def submit_background_task(function: Callable[..., Any], *args: Any, **kwargs: Any) -> bool:
    """非阻塞提交任务；队列满时拒绝，避免慢数据库造成无限堆积。"""
    return _submit_task(_executor, _slots, function, *args, **kwargs)


def submit_history_backfill_task(function: Callable[..., Any], *args: Any, **kwargs: Any) -> bool:
    """历史回填独立限流，避免浏览器同步阻塞行情快照写入。"""
    return _submit_task(_history_executor, _history_slots, function, *args, **kwargs)


def _submit_task(
    executor: ThreadPoolExecutor, slots: BoundedSemaphore,
    function: Callable[..., Any], *args: Any, **kwargs: Any,
) -> bool:
    if not slots.acquire(blocking=False):
        logger.warning("Background task queue is full; task dropped")
        return False

    def run() -> None:
        try:
            function(*args, **kwargs)
        except Exception:
            logger.exception("Background persistence task failed")
        finally:
            slots.release()

    try:
        future = executor.submit(run)
    except Exception:
        slots.release()
        raise
    with _futures_lock:
        _futures.add(future)
    future.add_done_callback(_discard_future)
    return True


def drain_background_tasks(timeout: float = 10.0) -> None:
    """等待已提交任务完成，主要供测试和本机检查使用。"""
    with _futures_lock:
        pending = list(_futures)
    if pending:
        wait(pending, timeout=timeout)


def _discard_future(future: Future[Any]) -> None:
    with _futures_lock:
        _futures.discard(future)
