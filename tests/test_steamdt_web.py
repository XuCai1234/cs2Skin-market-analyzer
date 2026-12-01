import json
import os
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from src.api.steamdt_web import SteamDTWebTrendClient, SteamDTWebTrendError


class SteamDTWebTrendClientTests(unittest.TestCase):
    def test_reads_double_encoded_raw_cli_result(self) -> None:
        points = [["1757289600", 101.5, 320]]
        client = SteamDTWebTrendClient()
        client._cli = Path(__file__)
        client._script = Path(__file__)
        results = [
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
            subprocess.CompletedProcess([], 0, stdout=json.dumps(json.dumps(points)), stderr=""),
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
        ]

        with patch("src.api.steamdt_web.shutil.which", return_value="node"), patch(
            "src.api.steamdt_web.subprocess.run", side_effect=results,
        ):
            self.assertEqual(client.get_year_trend("item"), points)

    def test_uses_configured_browser_for_container_runtime(self) -> None:
        client = SteamDTWebTrendClient()
        client._cli = Path(__file__)
        client._script = Path(__file__)
        results = [
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
            subprocess.CompletedProcess([], 0, stdout="[]", stderr=""),
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
        ]

        with patch.dict(os.environ, {"STEAMDT_PLAYWRIGHT_BROWSER": "chromium"}), patch(
            "src.api.steamdt_web.shutil.which", return_value="node",
        ), patch("src.api.steamdt_web.subprocess.run", side_effect=results) as run:
            client.get_year_trend("item")

        self.assertIn("--browser=chromium", run.call_args_list[0].args[0])

    def test_reads_hourly_and_daily_ranges(self) -> None:
        payload = {
            "hourly": [["1757289600", 101.5, 320]],
            "daily": [["1757203200", 100.0, 330]],
        }
        client = SteamDTWebTrendClient()
        client._cli = Path(__file__)
        client._script = Path(__file__)
        results = [
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
            subprocess.CompletedProcess([], 0, stdout=json.dumps(payload), stderr=""),
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
        ]

        with patch("src.api.steamdt_web.shutil.which", return_value="node"), patch(
            "src.api.steamdt_web.subprocess.run", side_effect=results,
        ):
            self.assertEqual(client.get_trends("item"), payload)

    def test_script_failure_reports_exit_code_and_stderr_tail(self) -> None:
        client = SteamDTWebTrendClient()
        client._cli = Path(__file__)
        client._script = Path(__file__)
        results = [
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
            subprocess.CompletedProcess([], 1, stdout="", stderr="browser has been closed"),
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
        ]

        with patch("src.api.steamdt_web.shutil.which", return_value="node"), patch(
            "src.api.steamdt_web.subprocess.run", side_effect=results,
        ):
            with self.assertRaises(SteamDTWebTrendError) as context:
                client.get_trends("item")

        message = str(context.exception)
        self.assertIn("exit=1", message)
        self.assertIn("browser has been closed", message)

    def test_page_failure_includes_the_failing_exit_code(self) -> None:
        client = SteamDTWebTrendClient()
        client._cli = Path(__file__)
        client._script = Path(__file__)
        results = [
            subprocess.CompletedProcess([], 2, stdout="", stderr="navigation failed"),
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
        ]

        with patch("src.api.steamdt_web.shutil.which", return_value="node"), patch(
            "src.api.steamdt_web.subprocess.run", side_effect=results,
        ):
            with self.assertRaises(SteamDTWebTrendError) as context:
                client.get_trends("item")

        message = str(context.exception)
        self.assertIn("页面加载失败", message)
        self.assertIn("exit=2", message)
        self.assertIn("navigation failed", message)

    def test_page_and_script_use_separate_timeout_budgets(self) -> None:
        payload = {"hourly": [], "daily": [["1757203200", 100.0, 330]]}
        client = SteamDTWebTrendClient()
        client._cli = Path(__file__)
        client._script = Path(__file__)
        results = [
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
            subprocess.CompletedProcess([], 0, stdout=json.dumps(payload), stderr=""),
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
        ]

        with patch("src.api.steamdt_web.shutil.which", return_value="node"), patch(
            "src.api.steamdt_web.subprocess.run", side_effect=results,
        ) as run:
            client.get_trends("item")

        # 页面脚本自己最多等 2×25 秒，脚本阶段必须比页面加载宽松得多。
        self.assertEqual(run.call_args_list[0].kwargs["timeout"], 45.0)
        self.assertEqual(run.call_args_list[1].kwargs["timeout"], 120.0)

    def test_timeout_budgets_can_be_overridden_by_environment(self) -> None:
        with patch.dict(os.environ, {
            "STEAMDT_WEB_PAGE_TIMEOUT_SECONDS": "10",
            "STEAMDT_WEB_SCRIPT_TIMEOUT_SECONDS": "240",
        }):
            client = SteamDTWebTrendClient()

        self.assertEqual(client._timeout, 10.0)
        self.assertEqual(client._script_timeout, 240.0)

    def test_empty_script_output_still_raises(self) -> None:
        client = SteamDTWebTrendClient()
        client._cli = Path(__file__)
        client._script = Path(__file__)
        results = [
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
            subprocess.CompletedProcess([], 0, stdout="   ", stderr=""),
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
        ]

        with patch("src.api.steamdt_web.shutil.which", return_value="node"), patch(
            "src.api.steamdt_web.subprocess.run", side_effect=results,
        ):
            with self.assertRaises(SteamDTWebTrendError) as context:
                client.get_trends("item")

        self.assertIn("读取失败", str(context.exception))


    def test_success_keeps_the_browser_session_for_the_next_item(self) -> None:
        payload = json.dumps({"hourly": [], "daily": [["1757203200", 100.0, 330]]})
        client = SteamDTWebTrendClient()
        client._cli = Path(__file__)
        client._script = Path(__file__)
        results = [
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
            subprocess.CompletedProcess([], 0, stdout=payload, stderr=""),
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
            subprocess.CompletedProcess([], 0, stdout=payload, stderr=""),
        ]

        with patch("src.api.steamdt_web.shutil.which", return_value="node"), patch(
            "src.api.steamdt_web.subprocess.run", side_effect=results,
        ) as run:
            client.get_trends("item-a")
            client.get_trends("item-b")

        commands = [call.args[0] for call in run.call_args_list]
        # 成功不关会话：第二件饰品复用同一个浏览器，只花一次 open + run-code。
        self.assertFalse(any("close" in command for command in commands))
        self.assertEqual(run.call_count, 4)
        self.assertEqual(commands[0][commands[0].index("--session") + 1], commands[2][commands[2].index("--session") + 1])


if __name__ == "__main__":
    unittest.main()
