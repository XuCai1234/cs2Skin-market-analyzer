import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from src.api.steamdt_web import SteamDTWebTrendClient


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


if __name__ == "__main__":
    unittest.main()
