"""V社动向市场预警邮件服务（仅标准库 smtplib + email.mime，无第三方依赖）。

编排层调用契约：
    is_email_configured() -> bool
    send_valve_report(updates, *, subject_prefix="[CS2 市场预警]", dry_run=False) -> bool

设计要点：
- 输入 ``updates`` 为 ``src.db.list_valve_updates`` / ``get_valve_updates_pending_notify``
  返回的 dict 列表（title/source/url/summary/ai_analysis/impact_level/score/tags/
  published_at/fetched_at），字段缺失或为 None 均不报错。
- 影响级别优先级：high > medium > low > none（未知或缺失按 none 参与排序，标签显示“未评级”）。
- ``_build_email()`` 是内部模板构建入口，返回 ``(subject, html_body, text_body)``，
  dry_run 与真实发送共用同一份内容，因此无凭据环境也能完整验证模板。
- 任何发送异常都被捕获并 ``logger.error`` 记录后返回 False，绝不向上抛；
  日志只输出主机/端口/收件人数与脱敏后的异常文本，凭据不会进入日志。
"""
from __future__ import annotations

import html
import logging
import os
import re
import smtplib
import ssl
from datetime import datetime, timezone
from email.header import Header
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr, formatdate, make_msgid

logger = logging.getLogger(__name__)

DEFAULT_SMTP_PORT = 465
DEFAULT_SUBJECT_PREFIX = "[CS2 市场预警]"
_SMTP_TIMEOUT_SECONDS = 20.0

# 影响级别优先级：high > medium > low > none
IMPACT_RANK: dict[str, int] = {"high": 3, "medium": 2, "low": 1, "none": 0}
_IMPACT_LABELS: dict[str, str] = {
    "high": "高影响",
    "medium": "中影响",
    "low": "低影响",
    "none": "无影响",
    "unknown": "未评级",
}
_IMPACT_COLORS: dict[str, str] = {
    "high": "#c62828",
    "medium": "#ef6c00",
    "low": "#2e7d32",
    "none": "#607d8b",
    "unknown": "#78909c",
}
_IMPACT_BACKGROUNDS: dict[str, str] = {
    "high": "#fdecea",
    "medium": "#fff4e5",
    "low": "#e8f5e9",
    "none": "#eceff1",
    "unknown": "#eceff1",
}
_EMPTY_ANALYSIS_TEXT = "分析生成中"
_EMPTY_SUMMARY_TEXT = "（暂无摘要）"
_HEADER_BREAKS = re.compile(r"[\r\n]+")


# ── 配置解析 ────────────────────────────────────────────────────────


def _split_recipients(raw: str | None) -> list[str]:
    """解析逗号分隔的收件人列表；同时容忍分号与空白。"""
    if not raw:
        return []
    recipients: list[str] = []
    for chunk in re.split(r"[,;]", raw):
        address = "".join(_HEADER_BREAKS.split(chunk)).strip()
        if address:
            recipients.append(address)
    return recipients


def _env_flag(name: str) -> bool | None:
    """读取布尔型环境变量；未设置返回 None。"""
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return None
    return raw.strip().lower() in {"1", "true", "yes", "on", "ssl", "starttls", "tls"}


def _resolve_port() -> int:
    raw = os.environ.get("SMTP_PORT", "").strip()
    if not raw:
        return DEFAULT_SMTP_PORT
    try:
        port = int(raw)
    except ValueError:
        logger.warning("SMTP_PORT 不是合法整数，回退到默认端口 %s", DEFAULT_SMTP_PORT)
        return DEFAULT_SMTP_PORT
    return port if 0 < port < 65536 else DEFAULT_SMTP_PORT


def _resolve_tls_mode(port: int, override: bool | None) -> str:
    """返回 "ssl" / "starttls" / "plain"。

    默认：465 走 SMTP_SSL，587 走 STARTTLS，其它端口明文（由 SMTP_USE_TLS 覆盖）。
    """
    if override is True:
        return "ssl" if port == DEFAULT_SMTP_PORT else "starttls"
    if override is False:
        return "plain"
    if port == 465:
        return "ssl"
    if port == 587:
        return "starttls"
    return "plain"


def _load_config() -> dict | None:
    """读取 SMTP 配置；缺少任一必需项时返回 None。"""
    host = os.environ.get("SMTP_HOST", "").strip()
    user = os.environ.get("SMTP_USER", "").strip()
    password = os.environ.get("SMTP_PASS", "")
    recipients = _split_recipients(os.environ.get("MAIL_TO"))
    if not host or not user or not password or not recipients:
        return None
    port = _resolve_port()
    return {
        "host": host,
        "port": port,
        "user": user,
        "password": password,
        "recipients": recipients,
        "mode": _resolve_tls_mode(port, _env_flag("SMTP_USE_TLS")),
    }


def is_email_configured() -> bool:
    """SMTP_HOST / SMTP_USER / SMTP_PASS / MAIL_TO 均就绪时返回 True。"""
    return _load_config() is not None


# ── 内容构建 ────────────────────────────────────────────────────────


def _text(update: dict, key: str) -> str:
    value = update.get(key)
    return "" if value is None else str(value)


def _impact_token(update: dict) -> str:
    raw = _text(update, "impact_level").strip().lower()
    return raw if raw in IMPACT_RANK else "unknown"


def _impact_rank(update: dict) -> int:
    return IMPACT_RANK.get(_impact_token(update), 0)


def _impact_label(token: str) -> str:
    return _IMPACT_LABELS.get(token, _IMPACT_LABELS["unknown"])


def _time_of(update: dict) -> str:
    return _text(update, "published_at").strip() or _text(update, "fetched_at").strip() or "时间未知"


def _tags_of(update: dict) -> list[str]:
    tags = update.get("tags")
    if isinstance(tags, (list, tuple)):
        return [str(tag) for tag in tags if str(tag).strip()]
    if isinstance(tags, str) and tags.strip():
        return [tag.strip() for tag in re.split(r"[,，]", tags) if tag.strip()]
    return []


def _sort_by_impact(updates: list[dict]) -> list[dict]:
    """按影响级别降序；同级别内按时间降序（两次稳定排序实现）。"""
    ordered = sorted(updates, key=_time_of, reverse=True)
    ordered.sort(key=_impact_rank, reverse=True)
    return ordered


def _top_impact(updates: list[dict]) -> str:
    known = [_impact_token(update) for update in updates]
    ranked = [token for token in known if token in IMPACT_RANK]
    if not ranked:
        return "none"
    return max(ranked, key=lambda token: IMPACT_RANK[token])


def _safe_url(raw: str) -> str:
    """仅允许 http/https 链接；其它协议按纯文本处理，避免 javascript: 注入。"""
    candidate = raw.strip()
    lowered = candidate.lower()
    if lowered.startswith("http://") or lowered.startswith("https://"):
        return candidate
    return ""


def _escape(value: str) -> str:
    return html.escape(value, quote=True)


def _render_meta_line(update: dict, tags: list[str]) -> str:
    parts = [f"来源：{_escape(_text(update, 'source') or '未知来源')}", f"时间：{_escape(_time_of(update))}"]
    if tags:
        chips = " ".join(
            f'<span style="display:inline-block;background:#eef2f6;color:#42526e;'
            f'border-radius:10px;padding:1px 8px;font-size:11px;margin-right:4px;">{_escape(tag)}</span>'
            for tag in tags
        )
        parts.append(f"标签：{chips}")
    return " · ".join(parts)


def _render_card(update: dict, index: int) -> str:
    token = _impact_token(update)
    color = _IMPACT_COLORS.get(token, _IMPACT_COLORS["unknown"])
    background = _IMPACT_BACKGROUNDS.get(token, _IMPACT_BACKGROUNDS["unknown"])
    title = _escape(_text(update, "title") or "（无标题）")
    summary = _escape(_text(update, "summary").strip() or _EMPTY_SUMMARY_TEXT)
    analysis = _escape(_text(update, "ai_analysis").strip() or _EMPTY_ANALYSIS_TEXT)
    tags = _tags_of(update)
    score = update.get("score")
    score_chip = ""
    if score is not None and _text(update, "score").strip():
        score_chip = (
            f'<span style="display:inline-block;background:#eef2f6;color:#42526e;border-radius:4px;'
            f'padding:2px 8px;font-size:12px;margin-left:6px;">评分 {_escape(_text(update, "score"))}</span>'
        )
    url = _safe_url(_text(update, "url"))
    if url:
        link = (
            f'<a href="{_escape(url)}" style="color:#0969da;text-decoration:none;font-size:13px;">'
            f'查看原文 →</a>'
        )
    else:
        raw_url = _text(update, "url").strip()
        link = (
            f'<span style="color:#8c959f;font-size:13px;">原文链接：{_escape(raw_url)}</span>'
            if raw_url
            else '<span style="color:#8c959f;font-size:13px;">无原文链接</span>'
        )
    return f"""    <div style="background:#ffffff;border:1px solid #d8dee4;border-left:4px solid {color};border-radius:8px;padding:16px;margin-bottom:14px;">
      <div style="margin-bottom:8px;">
        <span style="display:inline-block;background:{background};color:{color};border-radius:4px;padding:2px 8px;font-size:12px;font-weight:bold;">{_escape(_impact_label(token))}（{_escape(token)}）</span>{score_chip}
        <span style="color:#8c959f;font-size:12px;margin-left:6px;">#{index}</span>
      </div>
      <h2 style="font-size:16px;line-height:1.5;margin:0 0 8px;color:#1f2328;">{title}</h2>
      <p style="font-size:12px;line-height:1.8;color:#57606a;margin:0 0 10px;">{_render_meta_line(update, tags)}</p>
      <div style="font-size:14px;line-height:1.7;margin-bottom:10px;color:#24292f;">
        <strong>原文摘要：</strong>{summary}
      </div>
      <div style="font-size:14px;line-height:1.7;background:#f6f8fa;border-radius:6px;padding:10px;color:#24292f;">
        <strong>AI 市场影响分析：</strong>{analysis}
      </div>
      <p style="margin:12px 0 0;">{link}</p>
    </div>"""


def _build_html(updates: list[dict], subject_prefix: str, generated_at: str) -> str:
    cards = "\n".join(_render_card(update, index) for index, update in enumerate(updates, start=1))
    if not cards:
        cards = (
            '    <div style="background:#ffffff;border:1px solid #d8dee4;border-radius:8px;padding:16px;'
            'color:#57606a;font-size:14px;">本次没有需要推送的 V社新动向。</div>'
        )
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{_escape(subject_prefix)} V社动向研判</title>
</head>
<body style="margin:0;padding:0;background:#f4f5f7;font-family:'Microsoft YaHei','PingFang SC','Hiragino Sans GB',Arial,sans-serif;color:#1f2328;">
  <div style="max-width:720px;margin:0 auto;padding:24px 16px;">
    <h1 style="font-size:20px;line-height:1.5;margin:0 0 6px;color:#1f2328;">{_escape(subject_prefix)} CS2 市场动向研判</h1>
    <p style="font-size:13px;color:#57606a;margin:0 0 20px;">
      生成时间 {_escape(generated_at)} · 共 {len(updates)} 条动向 · 按影响级别从高到低排列
    </p>
{cards}
    <p style="font-size:12px;line-height:1.7;color:#8c959f;margin:20px 0 0;">
      本邮件由 youpin-cs2-analyzer「V社动向监控」自动生成。AI 研判仅供研究参考，不构成投资建议。
    </p>
  </div>
</body>
</html>
"""


def _build_text(updates: list[dict], subject_prefix: str, generated_at: str, top_impact: str) -> str:
    lines = [
        f"{subject_prefix} CS2 市场动向研判",
        f"生成时间 {generated_at} · 共 {len(updates)} 条动向（最高影响：{top_impact}）",
        "",
    ]
    if not updates:
        lines.append("本次没有需要推送的 V社新动向。")
    for index, update in enumerate(updates, start=1):
        token = _impact_token(update)
        tags = _tags_of(update)
        lines.extend([
            f"[{index}] 影响级别：{_impact_label(token)}（{token}）",
            f"标题：{_text(update, 'title') or '（无标题）'}",
            f"来源：{_text(update, 'source') or '未知来源'} · 时间：{_time_of(update)}",
        ])
        if update.get("score") is not None and _text(update, "score").strip():
            lines.append(f"评分：{_text(update, 'score')}")
        if tags:
            lines.append(f"标签：{', '.join(tags)}")
        lines.append(f"原文摘要：{_text(update, 'summary').strip() or _EMPTY_SUMMARY_TEXT}")
        lines.append(f"AI 市场影响分析：{_text(update, 'ai_analysis').strip() or _EMPTY_ANALYSIS_TEXT}")
        lines.append(f"原文链接：{_text(update, 'url').strip() or '无'}")
        lines.append("-" * 56)
    lines.append("本邮件由 youpin-cs2-analyzer「V社动向监控」自动生成，AI 研判仅供参考，不构成投资建议。")
    return "\n".join(lines)


def _sanitize_header(value: str) -> str:
    """移除 CR/LF，避免邮件头注入。"""
    return _HEADER_BREAKS.sub(" ", value).strip()


def _build_email(
    updates: list[dict] | None,
    *,
    subject_prefix: str = DEFAULT_SUBJECT_PREFIX,
) -> tuple[str, str, str]:
    """构建邮件内容，返回 ``(subject, html_body, text_body)``；不发送、不读凭据。"""
    items = [dict(update) for update in (updates or []) if isinstance(update, dict)]
    ordered = _sort_by_impact(items)
    prefix = _sanitize_header(str(subject_prefix or DEFAULT_SUBJECT_PREFIX)) or DEFAULT_SUBJECT_PREFIX
    top_impact = _top_impact(ordered)
    generated_at = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S %z")
    subject = f"{prefix} 发现 {len(ordered)} 条 V社新动向（最高影响：{top_impact}）"
    html_body = _build_html(ordered, prefix, generated_at)
    text_body = _build_text(ordered, prefix, generated_at, top_impact)
    return subject, html_body, text_body


def _build_message(updates: list[dict], subject_prefix: str, config: dict) -> MIMEMultipart:
    subject, html_body, text_body = _build_email(updates, subject_prefix=subject_prefix)
    message = MIMEMultipart("alternative")
    message["Subject"] = Header(subject, "utf-8")
    # 只编码显示名，addr-spec 保持原样（整串 RFC2047 编码会让部分客户端无法识别发件人）
    message["From"] = formataddr(("CS2 市场预警", config["user"]))
    message["To"] = ", ".join(config["recipients"])
    message["Date"] = formatdate(localtime=True)
    message["Message-ID"] = make_msgid(domain="youpin-cs2-analyzer")
    message.attach(MIMEText(text_body, "plain", "utf-8"))
    message.attach(MIMEText(html_body, "html", "utf-8"))
    return message


# ── 发送 ────────────────────────────────────────────────────────────


def _deliver(message: MIMEMultipart, config: dict) -> None:
    """按配置建立连接并投递；异常由调用方处理。"""
    host = config["host"]
    port = config["port"]
    mode = config["mode"]
    context = ssl.create_default_context()
    if mode == "ssl":
        server: smtplib.SMTP = smtplib.SMTP_SSL(host, port, timeout=_SMTP_TIMEOUT_SECONDS, context=context)
    else:
        server = smtplib.SMTP(host, port, timeout=_SMTP_TIMEOUT_SECONDS)
    try:
        server.ehlo()
        if mode == "starttls":
            server.starttls(context=context)
            server.ehlo()
        server.login(config["user"], config["password"])
        server.sendmail(config["user"], config["recipients"], message.as_string())
    finally:
        try:
            server.quit()
        except Exception:  # noqa: BLE001 - 关闭失败不应掩盖真实错误
            logger.debug("SMTP 连接关闭失败（已忽略）")


def _safe_error(exc: Exception, secret: str) -> str:
    """异常文本脱敏，确保密码不会进入日志。"""
    text = f"{type(exc).__name__}: {exc}"
    if secret:
        text = text.replace(secret, "***")
    return text[:500]


def send_valve_report(
    updates: list[dict],
    *,
    subject_prefix: str = DEFAULT_SUBJECT_PREFIX,
    dry_run: bool = False,
) -> bool:
    """发送 V社动向中文研判邮件。

    - ``dry_run=True``：只构建内容（校验模板/转义）不发送，返回 True。
    - 空列表：视为无内容可推送，不发送，返回 True。
    - 未配置 SMTP 或发送失败：``logger.error`` 记录后返回 False，绝不抛异常。
    """
    items = [update for update in (updates or []) if isinstance(update, dict)]
    try:
        if dry_run:
            subject, html_body, text_body = _build_email(items, subject_prefix=subject_prefix)
            logger.info(
                "dry_run：已构建预警邮件（%s 条动向，HTML %s 字符，纯文本 %s 字符）：%s",
                len(items), len(html_body), len(text_body), subject,
            )
            return True
        config = _load_config()
        if config is None:
            logger.error("SMTP 未配置完整（需 SMTP_HOST/SMTP_USER/SMTP_PASS/MAIL_TO），跳过发送")
            return False
        if not items:
            logger.info("本次没有需要推送的 V社新动向，跳过发送")
            return True
        message = _build_message(items, subject_prefix, config)
        _deliver(message, config)
        logger.info(
            "V社动向预警邮件已发送：%s 条动向，%s 位收件人，SMTP %s:%s（%s）",
            len(items), len(config["recipients"]), config["host"], config["port"], config["mode"],
        )
        return True
    except Exception as exc:  # noqa: BLE001 - 邮件失败不得中断调度
        secret = ""
        try:
            secret = os.environ.get("SMTP_PASS", "")
        except Exception:  # noqa: BLE001
            secret = ""
        logger.error("V社动向预警邮件发送失败：%s", _safe_error(exc, secret))
        return False
