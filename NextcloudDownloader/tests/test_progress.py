import unittest
from pathlib import Path
from unittest.mock import Mock

from core.fdm_client import FDMClient


class ProgressTests(unittest.IsolatedAsyncioTestCase):
    def test_percent_and_unknown_values(self):
        for downloaded, total, expected in [
            (0, 100, 0.0), (1, 4, 25.0), (1, 3, 33.3), (100, 100, 100.0),
            (1, 0, None), (1, -1, None), (-1, 100, None), (101, 100, None),
            (None, 100, None), (1, None, None), ("1", 100, None),
            (True, 100, None), (float("nan"), 100, None),
            (1, float("inf"), None),
        ]:
            with self.subTest(downloaded=downloaded, total=total):
                self.assertEqual(FDMClient.calculate_progress_percent(downloaded, total), expected)

    async def test_status_returns_calculated_percentage(self):
        client = FDMClient(Path("fdm.exe"))
        client.bridge = Mock()
        client.bridge.command.return_value = {"fdm_id": "42", "bytes_downloaded": 1, "size": 4}
        result = await client.status("42")
        self.assertEqual(result["progress_percent"], 25.0)
        self.assertEqual(result["bytes_downloaded"], 1)
        client.bridge.command.assert_called_once_with("status", {"fdm_id": "42"})

    async def test_status_unknown_percentage_is_json_null(self):
        import json
        client = FDMClient(Path("fdm.exe"))
        client.bridge = Mock()
        client.bridge.command.return_value = {"bytes_downloaded": 1, "size": -1}
        result = await client.status("42")
        self.assertIsNone(json.loads(json.dumps(result))["progress_percent"])
