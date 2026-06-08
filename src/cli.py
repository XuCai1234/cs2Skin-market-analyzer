"""
悠悠有品 CS2 饰品市场分析 CLI
"""

from __future__ import annotations

import os
import sys

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from src.analyzer.analyzer import SkinAnalyzer
from src.api.client import YouPinAPIError
from src.api.steamdt import SteamDTClient
from src.models.models import AnalysisResult
from src.refresh_token import get_token

console = Console()


def print_banner() -> None:
    console.print(
        Panel(
            Text("悠悠有品 CS2 饰品市场分析", style="bold cyan", justify="center"),
            subtitle="数据来源: youpin898.com / steamdt.com",
            style="cyan",
        )
    )


def print_result(result: AnalysisResult) -> None:
    """按用户需要的格式输出分析结果"""

    # ── 基础信息 ──
    console.print()
    console.print("[bold cyan]━━━ 基础信息 ━━━[/]")
    console.print(f"  饰品:    {result.name}")
    console.print(f"  模板ID:  {result.template_id}")
    console.print(f"  当前价格: {result.current_price:,.2f} RMB")
    console.print(f"  Steam价格:{result.steam_price:,.2f} RMB")
    console.print(f"  最低在售价: {result.lowest_price:,.2f} RMB")

    # ── 多平台比价 ──
    if result.platform_prices:
        console.print()
        console.print("[bold cyan]━━━ 多平台比价 ━━━[/]")
        table = Table(show_header=True, header_style="bold magenta")
        table.add_column("平台", style="cyan")
        table.add_column("在售价", justify="right")
        table.add_column("在售数", justify="right")
        table.add_column("求购价", justify="right")
        table.add_column("求购数", justify="right")
        for pp in result.platform_prices:
            bid_price = f"¥{pp.bidding_price:,.2f}" if pp.bidding_price > 0 else "-"
            table.add_row(
                pp.platform,
                f"¥{pp.sell_price:,.2f}",
                str(pp.sell_count),
                bid_price,
                str(pp.bidding_count) if pp.bidding_count > 0 else "-",
            )
        console.print(table)

    # ── 市场情况 ──
    console.print()
    console.print("[bold cyan]━━━ 市场情况 ━━━[/]")
    console.print(f"  折扣率:     {result.discount_rate:.1%}")
    console.print(f"  在售数量:   {result.sell_count}")
    console.print(f"  求购/租赁:  {result.buy_count}")
    console.print(f"  供需比:     {result.supply_demand_ratio:.2f}")
    console.print(f"  流动性评分: {result.liquidity_score}/100")

    # ── 趋势分析 ──
    console.print()
    console.print("[bold cyan]━━━ 趋势分析 ━━━[/]")
    console.print(f"  7日均价:    {result.avg_price_7d:,.2f} RMB")
    console.print(f"  30日均价:   {result.avg_price_30d:,.2f} RMB")
    console.print(f"  7日涨跌:    {result.change_7d:+.2%}")
    console.print(f"  30日涨跌:   {result.change_30d:+.2%}")
    console.print(f"  波动率:     {result.volatility:.4f}")
    console.print(f"  30日样本:   {result.total_trades_30d} 个交易日")

    # ── 风险评级 ──
    console.print()
    console.print("[bold cyan]━━━ 风险评级 ━━━[/]")
    risk_color = {"低": "green", "中": "yellow", "高": "red"}.get(result.risk_level.value, "white")
    console.print(f"  风险等级:   [{risk_color} bold]{result.risk_level.value}[/]")

    # ── 操作建议 ──
    console.print()
    console.print("[bold cyan]━━━ 操作建议 ━━━[/]")
    sug_color = {
        "适合入手": "green",
        "观望": "yellow",
        "不建议买入": "red",
        "建议出售": "blue",
    }.get(result.suggestion.value, "white")
    console.print(f"  建议:       [{sug_color} bold]{result.suggestion.value}[/]")
    console.print()
    console.print(Panel(Text(result.summary, style="bold white"), title="总结", border_style="bright_blue"))


def _ensure_token() -> None:
    """自动加载 Token 并设置到环境变量"""
    if os.environ.get("YOUPIN_COOKIE") or os.environ.get("YOUPIN_TOKEN"):
        return  # 已经设好了
    token = get_token()
    if token:
        os.environ["YOUPIN_COOKIE"] = token


def run_analysis(keywords: str) -> None:
    _ensure_token()
    api_key = os.environ.get("STEAMDT_API_KEY", "")
    steamdt = SteamDTClient(api_key) if api_key else None
    analyzer = SkinAnalyzer(steamdt_client=steamdt)

    with console.status(f"[bold green]正在分析 [{keywords}] ...", spinner="dots"):
        result = analyzer.analyze(keywords)

    print_result(result)


def interactive_mode() -> None:
    while True:
        try:
            raw = console.input("[bold cyan]输入饰品名称[/] (输入 q 退出): ").strip()
            if not raw:
                continue
            if raw.lower() in ("q", "quit", "exit"):
                break
            run_analysis(raw)
        except YouPinAPIError as e:
            console.print(f"[red]API 错误: {e}[/]")
        except ValueError as e:
            console.print(f"[yellow]{e}[/]")
        except KeyboardInterrupt:
            console.print("\n[yellow]已退出[/]")
            break
        except Exception as e:
            console.print(f"[red]未知错误: {e}[/]")


def main() -> None:
    print_banner()

    args = sys.argv[1:]

    if args:
        keyword = " ".join(args)
        try:
            run_analysis(keyword)
        except Exception as e:
            console.print(f"[red]{e}[/]")
            sys.exit(1)
    else:
        interactive_mode()


if __name__ == "__main__":
    main()