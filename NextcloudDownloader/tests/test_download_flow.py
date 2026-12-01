import logging
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from core.download_flow import download_url


class FlowTests(unittest.IsolatedAsyncioTestCase):
    async def test_default_prepares_and_submits_without_manual_id(self):
        with patch("core.download_flow.download_share", new_callable=AsyncMock) as prepare, patch("core.download_flow.run_task", new_callable=AsyncMock) as submit:
            prepare.return_value = "local-id"
            await download_url("https://fixture.invalid", "synthetic", {}, Path("."), logging.getLogger("test"))
            submit.assert_awaited_once()
            self.assertEqual(submit.await_args.args[2:4], ("local-id", "submit"))

    async def test_prepare_only_never_submits(self):
        with patch("core.download_flow.download_share", new_callable=AsyncMock) as prepare, patch("core.download_flow.run_task", new_callable=AsyncMock) as submit:
            prepare.return_value = "local-id"
            result = await download_url("https://fixture.invalid", "synthetic", {}, Path("."), logging.getLogger("test"), prepare_only=True)
            self.assertEqual(result, "local-id")
            submit.assert_not_awaited()
