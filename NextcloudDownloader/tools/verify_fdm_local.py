"""只使用本机生成的 64 KiB 测试数据验证 FDM；不接触真实分享。"""
import asyncio
import argparse
import hashlib
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.download_request import DownloadRequest
from core.fdm_client import FDMClient
from core.downloader import verify_completed_file


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--resume-cycle", action="store_true", help="使用本机 16 MiB 限速数据验证暂停和恢复")
    parser.add_argument("--lifecycle", action="store_true", help="验证正式任务持久化和监控流程")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    config = json.loads((root / "config.json").read_text())
    content = bytes(range(256)) * (65536 if args.resume_cycle else 256)
    observations = {"authenticated": 0, "unauthorized": 0, "body_bytes_sent": 0, "range_requests":0}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_): pass
        def do_HEAD(self): self.serve(False)
        def do_GET(self): self.serve(True)
        def serve(self, body):
            if self.headers.get("Cookie") != "test_session=synthetic" or self.headers.get("Referer") != "http://127.0.0.1/local-share":
                observations["unauthorized"] += 1
                self.send_error(403)
                return
            observations["authenticated"] += 1
            start, end = 0, len(content) - 1
            range_header = self.headers.get("Range")
            if range_header:
                observations["range_requests"] += 1
                import re
                match = re.fullmatch(r"bytes=(\d+)-(\d*)", range_header)
                if not match:
                    self.send_error(416); return
                start = int(match[1]); end = int(match[2]) if match[2] else end
            self.send_response(206 if range_header else 200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(end-start+1))
            self.send_header("Content-Disposition", 'attachment; filename="synthetic.bin"')
            self.send_header("Accept-Ranges", "bytes")
            if range_header: self.send_header("Content-Range", f"bytes {start}-{end}/{len(content)}")
            self.end_headers()
            if body:
                try:
                    for offset in range(start, end+1, 65536):
                        chunk = content[offset:min(end+1, offset+65536)]
                        self.wfile.write(chunk);self.wfile.flush()
                        observations["body_bytes_sent"] += len(chunk)
                        if args.resume_cycle: time.sleep(.02)
                except ConnectionError: pass  # 暂停/分段探测时主动断开属于预期行为。

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    directory = root / "tasks" / ("local_verification_" + str(time.time_ns()))
    directory.mkdir()
    request = DownloadRequest(f"http://127.0.0.1:{server.server_port}/synthetic.bin", "GET", {
        "cookie":"test_session=synthetic", "referer":"http://127.0.0.1/local-share", "user-agent":"NextcloudDownloader-Local-Test",
    }, "synthetic.bin", len(content), hashlib.sha256(content).hexdigest())
    if args.lifecycle:
        import logging
        from core.fdm_tasks import run_task
        from utils.secure_tasks import save_task, load_task
        task_id = save_task(root, request, directory, "prepared_not_submitted")
        config["download_timeout"] = 45000
        try:
            await run_task(root, config, task_id, "submit", logging.getLogger("local-test"))
            record = load_task(root, task_id)
            print(json.dumps({"lifecycle_state":record["state"],"fdm_id":record["fdm_id"],"file_size":record["file_size"],"observations":observations}),flush=True)
        finally:
            server.shutdown();server.server_close()
        return
    client = FDMClient(Path(config["fdm"]["executable"]))
    fdm_id = None
    try:
        await client.open(root)
        print("QML bridge ready", flush=True)
        fdm_id = await client.submit(request, directory, start=True)
        status = await client.status(fdm_id)
        print(json.dumps({"fdm_id":fdm_id, "submitted_status":status, "observations":dict(observations)}), flush=True)
        if args.resume_cycle:
            if status["finished"]: raise RuntimeError("test_completed_before_pause")
            await client.pause(fdm_id)
            for _ in range(20):
                status = await client.status(fdm_id)
                if not status["running"]: break
                await asyncio.sleep(.2)
            if status["running"]: raise RuntimeError("test_pause_failed")
            print(json.dumps({"paused":True,"bytes_downloaded":status["bytes_downloaded"]}),flush=True)
            await client.retry(fdm_id)
        deadline = time.monotonic()+45
        while time.monotonic()<deadline:
            status = await client.status(fdm_id)
            if status["has_error"]:
                raise RuntimeError("local_fixture_fdm_failed")
            if status["finished"]:
                size = verify_completed_file(directory / status["filename"], len(content), request.sha256)
                print(json.dumps({"completed":True,"size":size,"observations":observations}), flush=True)
                break
            await asyncio.sleep(.25)
        else: raise TimeoutError("local_fixture_not_completed")
    finally:
        print(json.dumps({"final_observations":observations}), flush=True)
        if fdm_id and client.bridge:
            await client.pause(fdm_id)
            await asyncio.sleep(.3)
        await client.close(quit_fdm=True)
        server.shutdown();server.server_close()


if __name__ == "__main__": asyncio.run(main())
