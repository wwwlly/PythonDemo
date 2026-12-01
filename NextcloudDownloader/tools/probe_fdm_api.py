"""只读探测官方 --qurl 中的对象能力；不创建下载任务。"""
import json
import secrets
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    config = json.loads((root / "config.json").read_text(encoding="utf-8"))
    token = secrets.token_hex(32)
    received = threading.Event()
    reports = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            if self.path != "/" + token:
                self.send_error(403)
                return
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 100000:
                self.send_error(413)
                return
            reports.append(json.loads(self.rfile.read(length)))
            received.set()
            self.send_response(200)
            self.end_headers()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    endpoint = f"http://127.0.0.1:{server.server_port}/{token}"
    directory = root / "tasks"
    directory.mkdir(exist_ok=True)
    qml = directory / "fdm_api_probe.qml"
    qml.write_text('''import QtQuick
import QtQuick.Window
import org.freedownloadmanager.fdm
import org.freedownloadmanager.fdm.abstractdownloadoption
Window {
    visible: false
    function describe(object) {
        var result = {};
        for (var key in object) {
            try {result[key] = typeof object[key];} catch(e) {result[key] = "unreadable";}
        }
        return result;
    }
    Timer {
        interval: 1000; running: true; repeat: false
        onTriggered: {
            var data = {creator:describe(App.downloads.creator),
                requests:describe(App.downloads.newDownloadsRequests),
                infos:describe(App.downloads.infos), manager:describe(App.downloads.mgr),
                jsonRequests:describe(App.jsonRequests), downloads:describe(App.downloads),
                options:describe(AbstractDownloadOption)};
            if (App.downloads.infosChanger) data.infosChanger = describe(App.downloads.infosChanger);
            // 创建请求描述不调用 creator.create/add，不发起网络下载。
            var req = App.downloads.newDownloadsRequests.createRequest("http://127.0.0.1:9/read-only-probe", "");
            data.request = describe(req);
            if (typeof req.downloadInfo === "function") data.requestInfo = describe(req.downloadInfo(0));
            var xhr = new XMLHttpRequest();
            xhr.open("POST", ENDPOINT);
            xhr.setRequestHeader("Content-Type", "application/json");
            xhr.onreadystatechange = function() {if (xhr.readyState === XMLHttpRequest.DONE) Qt.quit();};
            xhr.send(JSON.stringify(data));
        }
    }
}'''.replace("ENDPOINT", json.dumps(endpoint)), encoding="utf-8")
    try:
        process = subprocess.Popen(
            [config["fdm"]["executable"], "--qurl", qml.as_uri()],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if received.wait(20):
            report = reports[0]
            (directory / "fdm_api_probe.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
            print(json.dumps(report, indent=2))
        else:
            print("Probe not loaded: fully exit existing FDM instances before trying --qurl.")
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
