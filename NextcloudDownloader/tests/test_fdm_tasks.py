import logging
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from core.download_request import DownloadRequest
from core.fdm_client import FDMIntegrationError
from core.fdm_tasks import run_task
from utils.secure_tasks import save_task, load_task


@unittest.skipUnless(os.name == "nt", "Windows DPAPI only")
class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.output = self.root / "output"
        self.output.mkdir()
        self.request = DownloadRequest("https://fixture.invalid/file", "GET", {"cookie":"synthetic"}, "f.bin", 3)
        self.task_id = save_task(self.root, self.request, self.output, "prepared_not_submitted")
        self.config = {"fdm":{"executable":"fdm.exe"},"download_timeout":1000}
        self.logger = logging.getLogger("lifecycle-test")
        self.patch = patch("core.fdm_tasks.FDMClient")
        self.client_type = self.patch.start()
        self.client = self.client_type.return_value
        for name in ("open","close","submit","status","retry"):
            setattr(self.client, name, AsyncMock())
        self.client.submit.return_value = "42"
        self.status = {"fdm_id":"42","has_error":False,"missing_files":False,
                       "finished":True,"building":False,"merging":False,"checking":False,
                       "filename":"f.bin","size":3,"bytes_downloaded":3,"running":False}
        self.client.status.return_value = self.status

    async def asyncTearDown(self):
        self.patch.stop()
        self.temporary.cleanup()

    async def test_completed_and_duplicate_submission_prevented(self):
        (self.output / "f.bin").write_bytes(b"abc")
        await run_task(self.root, self.config, self.task_id, "submit", self.logger)
        task = load_task(self.root, self.task_id)
        self.assertEqual(task["state"], "completed")
        self.assertEqual(task["fdm_id"], "42")
        self.client.submit.assert_awaited_once()
        with self.assertRaises(FDMIntegrationError):
            await run_task(self.root, self.config, self.task_id, "submit", self.logger)
        self.client.submit.assert_awaited_once()

    async def test_validation_failure_preserves_task(self):
        (self.output / "f.bin").write_bytes(b"bad-size")
        with self.assertRaises(ValueError):
            await run_task(self.root, self.config, self.task_id, "submit", self.logger)
        self.assertEqual(load_task(self.root,self.task_id)["state"], "validation_failed")

    async def test_fdm_failure_preserves_real_id(self):
        self.status["has_error"] = True
        with self.assertRaises(FDMIntegrationError):
            await run_task(self.root, self.config, self.task_id, "submit", self.logger)
        task = load_task(self.root, self.task_id)
        self.assertEqual(task["state"], "failed")
        self.assertEqual(task["fdm_id"], "42")

    async def test_timeout_does_not_resubmit(self):
        self.config["download_timeout"] = 0
        with self.assertRaises(FDMIntegrationError):
            await run_task(self.root, self.config, self.task_id, "submit", self.logger)
        self.assertEqual(load_task(self.root,self.task_id)["state"], "monitor_timeout")
        self.client.submit.assert_awaited_once()
