import QtQuick
import QtQuick.Window
import QtQuick.Controls
import org.freedownloadmanager.fdm

// 方法与信号来自官方 fdm-qml-ui 6.34.1；只操作本次明确绑定的下载 ID。
Window {
    id: root
    visible: true
    width: 520; height: 180
    title: "Nextcloud FDM 下载适配器"
    property string endpoint: __ENDPOINT__
    property string token: __TOKEN__
    property var pending: null
    property var builtRequest: null
    property var bindings: ({})
    property var configuring: null
    property string notice: "适配器就绪；没有自动启动真实分享下载"
    property bool polling: false
    property string currentId: ""

    Column {
        anchors.centerIn: parent; width: parent.width - 32; spacing: 12
        Label { width: parent.width; wrapMode: Text.Wrap; text: root.notice }
        Row {
            spacing: 12
            Button {text:"暂停当前任务";enabled:root.currentId.length>0;onClicked:App.downloads.mgr.stopDownload(Number(root.currentId), false)}
            Button {text:"继续当前任务";enabled:root.currentId.length>0;onClicked:App.downloads.mgr.startDownload(Number(root.currentId), true)}
        }
    }

    function http(method, path, body, callback) {
        var xhr = new XMLHttpRequest();
        xhr.open(method, endpoint + path);
        xhr.setRequestHeader("Authorization", "Bearer " + token);
        xhr.setRequestHeader("Content-Type", "application/json");
        xhr.onreadystatechange = function() {
            if (xhr.readyState === XMLHttpRequest.DONE && callback) {
                try { callback(xhr.status === 200 ? JSON.parse(xhr.responseText) : null); }
                catch(e) { callback(null); }
            }
        };
        xhr.send(body ? JSON.stringify(body) : "");
    }
    function result(id, value, error) {
        http("POST", "/result", {id:id, result:value || {}, error:error || ""});
    }
    function snapshot(id) {
        var info = App.downloads.infos.info(Number(id));
        if (!info || String(info.id) !== String(id)) throw new Error("missing_task");
        return {fdm_id:String(info.id), finished:info.finished, running:info.running,
            has_error:!!(info.error && info.error.hasError), missing_files:info.missingFiles,
            bytes_downloaded:info.bytesDownloaded, size:info.size,
            destination:info.destinationPath, filename:info.filesCount === 1 ? info.fileInfo(0).path : "",
            resume_support:info.resumeSupport, building:info.buildingFinalDownload,
            merging:info.mergingFiles, checking:info.checkingFiles};
    }
    function dispatch(command) {
        if (!command || !command.id) return;
        try {
            var d = command.data;
            if (command.op === "arm") {
                if (pending || builtRequest) {result(command.id, {}, "busy"); return;}
                pending = d;
                result(command.id, {armed:true});
            } else if (command.op === "collect") {
                if (!bindings[d.local_id]) {result(command.id, {ready:false});return;}
                result(command.id, {ready:true, task:bindings[d.local_id]});
            } else if (command.op === "commit") {
                if (!configuring || String(configuring.info.id) !== String(d.fdm_id)) {
                    result(command.id, {}, "unbound_task");return;
                }
                App.downloads.creator.add(configuring.id);
                currentId = String(configuring.info.id);
                configuring = null; builtRequest = null;
                notice = "FDM 正在管理下载，关闭此窗口会退出适配器。";
                result(command.id, {committed:true});
            } else if (command.op === "status" || command.op === "start" || command.op === "pause") {
                currentId = String(d.fdm_id);
                if (command.op === "start") App.downloads.mgr.startDownload(Number(d.fdm_id), true);
                if (command.op === "pause") App.downloads.mgr.stopDownload(Number(d.fdm_id), false);
                result(command.id, snapshot(d.fdm_id));
            } else if (command.op === "quit") {
                if (App.downloads.tracker.runningDownloadsCount > 0) {
                    result(command.id, {quitting:false});return;
                }
                result(command.id, {quitting:true});
                quitTimer.start();
            } else result(command.id, {}, "unknown_operation");
        } catch(e) {result(command.id, {}, "operation_failed");}
    }
    Timer { id: quitTimer; interval: 300; onTriggered: Qt.quit() }
    Timer {
        id: configureTimer; interval: 200; repeat: true
        onTriggered: {
            if (!root.configuring) {stop();return;}
            var c = root.configuring;
            function normalize(path) {return String(path).replace(/\\/g,"/").replace(/\/$/,"").toLowerCase();}
            if (normalize(c.info.destinationPath) === normalize(c.options.destination) && c.info.fileInfo(0).path === c.options.filename) {
                root.bindings[c.options.local_id] = {fdm_id:String(c.info.id), destination:c.info.destinationPath, filename:c.info.fileInfo(0).path};
                root.notice = "已核对下载目录，等待 Python 确认文件路径后入队。";
                stop();
            } else if (++c.attempts > 25) {
                root.bindings[c.options.local_id] = {error:"options_not_applied"};
                root.configuring = null;
                root.builtRequest = null;
                stop();
            }
        }
    }
    Timer {
        interval: 200; running: true; repeat: true
        onTriggered: {
            if (!root.polling) {
                root.polling = true;
                root.http("GET", "/command", null, function(command) {root.polling=false;root.dispatch(command);});
            }
            if (root.pending && !root.builtRequest && App.downloads.newDownloadsRequests.hasRequests()) {
                var req = App.downloads.newDownloadsRequests.nextRequest();
                var info = req.downloadInfo(0);
                if (String(info.resourceUrl) !== root.pending.url || req.downloadCount !== 1) {
                    root.bindings[root.pending.local_id] = {error:"unexpected_request"};
                    root.pending = null;
                    return;
                }
                // 仅在 Python 已显式允许 start 后处理；metadata 构建可能读取数据。
                root.builtRequest = {id:req.id, options:root.pending};
                root.pending = null;
                App.downloads.creator.create(req);
            }
        }
    }
    Connections {
        target: App.downloads.creator
        function onBuilt(id) {
            if (!root.builtRequest || root.builtRequest.id !== id) return;
            var info = App.downloads.creator.downloadInfo(id, 0);
            var options = root.builtRequest.options;
            info.destinationPath = options.destination;
            // 使用服务器/FDM 识别的实际文件名，避免分享标题遗漏扩展名。
            options.filename = info.fileInfo(0).path;
            // UI 属性通过异步核心更新；等待读回确认后才真正加入任务。
            root.configuring = {id:id, info:info, options:options, attempts:0};
            configureTimer.start();
        }
        function onFailed(id, error, allowedToReport) {
            if (!root.builtRequest || root.builtRequest.id !== id) return;
            root.bindings[root.builtRequest.options.local_id] = {error:"metadata_failed"};
            root.builtRequest = null;
        }
    }
    Component.onCompleted: http("POST", "/ready", {ready:true})
}
