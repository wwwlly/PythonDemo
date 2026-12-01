# FDM 本机集成验证 — 2026-12-01

## 结论

已接通 FDM 6.34.1.6907 的认证任务提交、指定目录、真实任务 ID、状态查询、完成校验，以及原任务暂停/恢复。仅在本机合成数据上验收，没有提交真实 Nextcloud 文件。

## 接口依据

- 本机安装路径：D:\ProgramFiles\Softdeluxe\Free Download Manager。
- 官方 Chrome 扩展 3.3.14 源码：fdmbhtasks.js、misc.js、nativehostmgr.js。使用 handshake/create_downloads，DownloadInfo 支持 httpCookies、httpReferer、userAgent、suggestedName。
- 官方 QML 源码：<https://github.com/FreeDownloadManagerTeam/fdm-qml-ui>，commit `7a428a827a8f33630ba98ed13f10ad357ae0c692`，提交说明 `6.34.1`。
- 官方 README 说明 `fdm.exe --qurl file:///.../main.qml` 可加载自定义界面。没有猜测 CLI Cookie/保存目录参数。
- BuildDownloadTools.qml：newDownloadsRequests.createRequest/nextRequest、creator.create、creator.built、creator.downloadInfo、info.destinationPath、fileInfo(0).path、creator.add。
- DownloadsItemTools.qml：finished、running、error、bytesDownloaded、size、destinationPath 等字段。
- SelectedDownloadsTools.qml：mgr.startDownload(id,true)、mgr.stopDownload(id,false)。
- 本机通过只读 QML introspection 验证上述对象、方法和属性存在。普通 FDM 必须完全退出后，才会加载自定义 QML。

QML 是官方支持的扩展入口，但内部模型仍有版本耦合，因此客户端锁定已验证版本；不是通用、长期稳定的 HTTP API。

## 验证记录

1. 原生握手返回版本 6.34.1.6907，error 为空。
2. 本机 HTTP 测试服务器要求合成 Cookie 和 Referer，FDM 请求通过认证，未出现未授权请求。
3. 64 KiB 合成文件保存至指定目录，FDM 返回真实 ID 23、finished=true、running=false，大小 65536，SHA256 通过。
4. 16 MiB 限速合成文件真实 ID 25，在 running=true 时暂停并确认停止，再用同一 ID 恢复；FDM 返回 finished=true，最终大小 16777216，SHA256 通过。
5. 此次 16 MiB 测试观察到 42 个 Range 请求，resume_support=1；这是本机支持 Range 的测试服务器结果，不代表真实 Nextcloud 一定支持相同连接策略或速度。
6. FDM UI 属性由异步核心更新，设置目录后必须等待读回确认，再调用 creator.add，不能立即读一次就断言失败。
7. FDM 元数据构建可能读取文件内容。只准备 URL/Cookie 的模式仍使用 Playwright 请求拦截；实际提交必须显式 --start，不能保证“提交暂停任务就绝不读取数据”。
8. 正式 run_task 生命周期使用 64 KiB 合成文件验证通过：真实 FDM ID 27，加密记录最终状态 completed，file_size=65536；请求认证通过。

测试工具只操作本机合成任务；没有读取已有真实认证任务的 Cookie 到日志，没有修改 FDM 安装文件、数据库或全局设置。

## 数据与任务生命周期

- Playwright 验证分享 → 拦截同站 GET → 保存完整认证请求到 DPAPI 加密 .task 文件。
- Python 加载 QML 适配器 → native 提交（含 Cookie 等） → QML 取得构建请求 → 设置目录并异步验证 → Python 核对实际文件名、拒绝覆盖 → commit 入队。
- 从 QML 获取真实 FDM ID 后立即加密持久化；native result 不作为下载完成证据。
- 查询 FDM finished，并等待 building/merging/checking 结束，再检查本地文件存在、非空、可信字节数及可用的可信 SHA256。
- 失败或监控中断保留任务和 ID，不删除分段文件；恢复使用原 ID。
- 提交响应不确定时记录 submission_uncertain，禁止盲目自动重复提交。

## 运行边界

专用 QML 适配器需要单独启动 FDM，不能热插入已经运行的普通界面。监控进程退出后本地协调服务停止；若 FDM 仍在下载，可用专用窗口暂停/继续。下次 CLI 命令前需退出这个 FDM 实例；退出前请先确认现有任务状态。

只支持当前验证过的 Cookie/Referer/User-Agent 认证请求。额外自定义认证头明确拒绝，不猜测字段或忽略认证。Cookie 过期后的认证刷新与原 FDM 任务更新尚未验证。跨机器恢复、进程崩溃瞬间的提交自动对账、任意版本兼容、真实 Nextcloud 的断点续传及证书异常尚未端到端验收。

本机调试保留的合成下载记录可在 FDM 中识别为 localhost 的 synthetic.bin；测试文件位于已忽略的 tasks/local_verification_*。
