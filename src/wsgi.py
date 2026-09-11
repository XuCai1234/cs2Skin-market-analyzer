"""Gunicorn 入口：先初始化 SQLite，再导出 Flask 应用。"""
from src.db import init_db

init_db()

from src.web_server import app  # noqa: E402

__all__ = ["app"]
