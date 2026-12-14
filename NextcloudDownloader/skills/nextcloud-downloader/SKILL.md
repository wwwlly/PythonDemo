---
name: nextcloud-downloader
description: 下载 Nextcloud 分享文件，支持从飞书发布通知提取链接和取件码，以及验证分享、查询进度和恢复下载。
---

# NextcloudDownloader

调用现有 Python 项目，不重新实现下载器。默认项目位置为 `D:\workspace_git\PythonDemo\NextcloudDownloader`，用户指定位置时使用其路径。确认 `main.py`、`config.json`、`.venv\Scripts\python.exe` 存在；参数以 `main.py --help` 为准，环境或集成问题查项目 `README.md`、`docs/FDM_INTEGRATION.md`。

## 选择操作

- 明确要求下载：准备请求 → 提交 FDM → 监控并校验，不要求用户复制任务 ID。
- 仅验证链接、取件码或准备请求：使用 `--prepare-only`，完成后报告“请求已准备，未启动下载”。
- 查询：使用已有本地任务 ID，仅报告状态，不执行四阶段下载流程。
- 恢复：检查原任务后执行恢复，进入开始、进度和结果阶段，不重新准备请求或新建任务。
- 阅读通知、解释命令、创建或安装 Skill 不代表授权下载。

从当前通知提取 Nextcloud HTTP(S) 实际分享 URL 和取件码，兼容 Markdown 链接，不重复询问已有信息。链接与取件码配对不明或受保护分享缺码时先询问；不使用示例或历史凭据。通知解析由 agent 完成，不是项目自带功能。无取件码时，脚本会提示交互输入（无密码分享需回车）；先确认可交互操作，不能交互时报告此限制，不直接启动后无限等待。

## 运行前检查

1. FDM 路径读取配置；新任务使用配置或用户指定的下载目录，已有任务使用加密记录中的 `destination`。提交或恢复前检查实际目标目录和已知文件大小对应的可用空间（未知时注明未验证容量）；准备阶段识别大小后补查。首次缺少环境时按项目 README 安装依赖和 Chromium。
2. 实际提交、查询或恢复前执行：

   ```powershell
   Get-Process -Name fdm -ErrorAction SilentlyContinue | Select-Object Id,ProcessName
   ```

   普通 FDM 已运行时，要求用户从托盘完全退出后继续。不得强制结束进程或操作界面。适配器依赖启动时加载 `--qurl`，不能热接管；启动存在竞争，约 15 秒未就绪会失败。仅准备请求无需退出 FDM。
3. 提交前不要额外运行 `--fdm-doctor`，它可能启动普通 FDM。已知版本、认证头等不兼容问题须先报告，不继续提交。

## 执行命令

在项目根目录使用虚拟环境 Python。以下均为占位参数；按 PowerShell 规则引用用户输入，单引号内的单引号加倍，不直接拼接原始通知。

下载优先分两步连续执行，以便先确认可下载再通知开始：

```powershell
.\.venv\Scripts\python.exe main.py --url 'SHARE_URL' --code 'PICKUP_CODE' --prepare-only
.\.venv\Scripts\python.exe -u main.py --submit-task 'LOCAL_TASK_ID' --start
```

准备成功后自动使用返回的本地任务 ID。脚本也支持 `--url 'SHARE_URL' --code 'PICKUP_CODE'` 一步实际下载；没有 `--start` 不代表预检。仅用户要求改变目录时增加 `--download-dir 'TARGET_DIRECTORY'`，可按偏好加 `--headless`。

已有任务操作：

```powershell
.\.venv\Scripts\python.exe -u main.py --resume-task 'LOCAL_TASK_ID' --start
.\.venv\Scripts\python.exe main.py --task-status 'LOCAL_TASK_ID'
```

已有任务沿用加密记录中的目录和认证信息，不与 `--url`、`--code`、`--download-dir` 混用。本地 ID 对应 `tasks/<ID>.task`，不是 FDM ID。查询不发起新下载，但 FDM 启动时可能按原设置恢复任务。

## 四阶段输出

新下载按四阶段执行；仅准备止于第一阶段，恢复跳过重新认证准备，查询仅报告现状。

仅依据当前任务真实结果播报，不输出凭据或完整分享 URL。阶段消息由 agent 输出，不要求改变工具卡片样式。

### 1. 运行前检测

先告知“正在检测是否可下载”。完成环境检查，并用 `--prepare-only` 验证分享、密码和文件识别后输出：

```text
【运行前检测】可下载（前置检查通过）
文件：{文件名}
大小：{已知大小；未知写“服务器尚未提供”}
保存目录：{实际目录}
```

检查失败则输出 `【运行前检测】不可下载`、已确认原因和处理建议，停止提交。不确定原因写“具体原因尚未确认”，检查脱敏日志或截图，不按异常类型猜测。前置通过不代表传输一定成功。

### 2. 开始下载

提交前输出一次：

```text
【开始下载】正在将 {文件名} 提交给 FDM
保存目录：{实际目录}
```

随后提交原任务。获得确认前不声称 FDM 已接收；提交失败不重复提交。

### 3. 下载中

**获取方式**：持续读取本次 `main.py --submit-task ... --start` 或 `--resume-task ... --start` 命令会话的新增输出，不另行执行状态查询。进度由 `core/fdm_tasks.py` 的 `run_task()` 约每 5 秒输出，读取以下完整日志行中的 `progress_percent`：

```text
FDM ID {fdm_id}：已下载 {downloaded_bytes} / {total_bytes} 字节；progress_percent={数值或null}
```

从本次提交日志 `已提交 FDM，任务 ID：{local_task_id}；FDM ID：{fdm_id}` 确认任务关联；恢复时可用 `utils.secure_tasks.load_task(root, local_task_id)` 仅读取指定任务的 `fdm_id`，其中 `root` 为项目根目录的 `Path`。只采用当前 FDM ID 的最新完整记录，未确认关联时不展示数值。

`core/fdm_client.py` 的 `FDMClient.calculate_progress_percent()` 负责计算；`status()` 返回 `progress_percent` 字段，范围 0～100，保留一位小数，未知或无效为 `null`。Agent 直接使用该值，不自行计算百分比。

**展示格式**：将日志中的数值直接加 `%` 展示；容量使用一致单位（如 GiB）。

```text
【下载中】{文件名}
进度：{百分比}%（{已下载容量} / {总容量}）
```

**更新频率**：首次获得进度时展示；后续仅在有新数据，且满足“增加至少 10 个百分点”或“距上次展示约 30 秒”之一时更新。

**特殊情况**：`progress_percent=null` 时只展示已下载容量，注明百分比不可用；无数据或无法读取时如实说明，不推测百分比。达到 100% 后仍须等待最终校验；快速完成不必补发中间进度。

### 4. 结果

```text
【下载成功】{文件名}
保存位置：{完整路径}
文件大小：{实际大小}
校验结果：{实际完成的校验；未提供 SHA256 时明确未进行哈希校验}
```

失败时输出 `【下载失败】`、失败阶段（提交/下载/校验）、已确认原因、本地任务 ID（如有）及处理建议。前置检查失败只报告“不可下载”。

若监控超时、连接丢失或用户中断，输出 `【下载状态未确认】监控已停止，FDM 可能仍在下载`，保留任务 ID 与检查建议，不将停止监控等同于停止下载。

## 完成与停止条件

- 持续读取同一执行会话直到命令结束；用户要求暂停或停止时立即停止继续任务操作。
- 仅在脚本完成日志和加密任务记录 `completed` 一致时确认成功：FDM finished、后处理结束、文件存在且非空、可信大小匹配；有可信 SHA256 才声明哈希通过。准备成功、握手、FDM ID、100% 或文件出现均不能单独代表成功。
- 失败、校验失败、提交不确定、监控超时或中断时保留任务及分段文件，不覆盖、不重复提交。先核查入队状态，在用户授权范围内恢复原任务，不用新建任务伪装续传。

## 认证与边界

- 取件码、Cookie、认证头、带令牌 URL 不写入 Skill、普通日志、Git 或回复。`--code` 会进入进程参数/终端历史，不额外回显或持久化；用户不接受时使用现有私有配置或交互输入，不臆造传参功能。
- 任务由当前 Windows 用户 DPAPI 加密。只读取必要状态、文件名、大小、目录和 FDM ID，不打印完整解密记录，不上传任务材料。
- 适配器仅验证 FDM `6.34.1.6907` 的 Cookie/Referer/User-Agent 路径。其他版本、自定义认证头、过期 Cookie、跨站或证书问题按项目文档排查；不忽略认证、不绕过证书、不切换 Playwright/requests 实际下载、不猜测 FDM CLI 参数。
- 单元/模拟测试使用项目虚拟环境运行 `python -m unittest discover -s tests -v`。`tools/verify_fdm_local.py` 会创建真实的合成下载任务，仅用户要求该类集成测试时运行。
