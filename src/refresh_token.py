"""
Token 管理辅助脚本 — 从多个来源加载 YOUPIN_COOKIE
优先级: 环境变量 > settings.local.json > 浏览器 Cookie
"""
from __future__ import annotations

import json
import os
import sys
import webbrowser


def _find_token_env() -> str | None:
    """从环境变量获取 Token"""
    return os.environ.get("YOUPIN_COOKIE") or os.environ.get("YOUPIN_TOKEN")


def _find_token_settings() -> str | None:
    """从 .claude/settings.local.json 获取 Token"""
    settings_paths = [
        os.path.join(os.path.dirname(__file__), "..", ".claude", "settings.local.json"),
        os.path.join(os.path.dirname(__file__), "..", "..", ".claude", "settings.local.json"),
    ]
    for p in settings_paths:
        try:
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
            token = (data.get("env", {}) or {}).get("YOUPIN_COOKIE") or data.get("env", {}).get("YOUPIN_TOKEN")
            if token:
                return token
        except (FileNotFoundError, json.JSONDecodeError, KeyError):
            continue
    return None


def get_token() -> str | None:
    """加载 YOUPIN_COOKIE Token，按优先级依次尝试"""
    token = _find_token_env()
    if token:
        return token

    token = _find_token_settings()
    if token:
        return token

    return None


def prompt_get_token() -> str:
    """交互式获取 Token — 引导用户从浏览器复制"""
    print()
    print("╔══════════════════════════════════════════════════╗")
    print("║        需要悠悠有品登录 Token                    ║")
    print("╠══════════════════════════════════════════════════╣")
    print("║                                                  ║")
    print("║  1. 即将打开 youpin898.com                       ║")
    print("║  2. 用手机验证码登录                              ║")
    print("║  3. F12 → Application → Local Storage            ║")
    print("║  4. 搜索 'token'，复制值                         ║")
    print("║  5. 或者 F12 → Console 运行:                     ║")
    print("║     copy(localStorage.token)                     ║")
    print("║                                                  ║")
    print("╚══════════════════════════════════════════════════╝")
    print()

    resp = input("是否现在打开浏览器? [Y/n]: ").strip().lower()
    if resp != "n":
        webbrowser.open("https://www.youpin898.com")
        print("已打开 https://www.youpin898.com")

    print()
    token = input("请粘贴 Token: ").strip()
    if token:
        _save_to_local_settings(token)
    return token


def _save_to_local_settings(token: str) -> None:
    """将 Token 持久化到 .claude/settings.local.json"""
    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    claude_dir = os.path.join(project_root, ".claude")
    settings_path = os.path.join(claude_dir, "settings.local.json")

    # 加载已有配置
    existing: dict = {}
    try:
        with open(settings_path, "r", encoding="utf-8") as f:
            existing = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        pass

    # 合并 env
    if "env" not in existing or not isinstance(existing.get("env"), dict):
        existing["env"] = {}
    existing["env"]["YOUPIN_COOKIE"] = token

    # 写入
    os.makedirs(claude_dir, exist_ok=True)
    with open(settings_path, "w", encoding="utf-8") as f:
        json.dump(existing, f, ensure_ascii=False, indent=2)
    print(f"Token 已保存到 {settings_path}")
    print("下次启动 Claude Code 时将自动加载。")


if __name__ == "__main__":
    token = get_token()
    if token:
        print(f"Token 已加载 ({len(token)} 字符)")
        print(token[:20] + "..." + token[-10:])
    else:
        print("未找到 Token")
        if len(sys.argv) > 1 and sys.argv[1] == "--interactive":
            token = prompt_get_token()
            if token:
                print("Token 配置完成!")
        else:
            print("提示: 使用 `python src/refresh_token.py --interactive` 进入引导模式")
