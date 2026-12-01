---
name: nextcloud-downloader
description: 使用本机 NextcloudDownloader，通过 Playwright 验证 Nextcloud 分享并交给 FDM 下载、监控和校验；支持从用户粘贴的飞书版本通知提取分享链接与取件码，或仅准备请求、查询和恢复已有任务。
---

# NextcloudDownloader

调用已存在的 Python 项目，不重新实现下载器。默认项目位置为 `D:\workspace_git\PythonDemo\NextcloudDownloader`；用户指定其他位置时使用其路径。先确认该目录下的 `main.py`、`config.json` 和 `.venv\Scripts\python.exe` 存在。参数以实际 `main.py --help` 为准，疑难问题再读项目 `README.md` 和 `docs/FDM_INTEGRATION.md`。

## 选择操作

- 用户明确要求下载：认证、准备任务、提交 FDM 并监控到结果，不再要求用户手工复制任务 ID。
- 用户只要求验证链接、测试密码或准备请求：必须加 `--prepare-only`，不提交真实下载。
- 用户要求查询或恢复：使用已有本地任务 ID，不重新创建下载任务。
- 仅创建/安装本 skill、解释命令、阅读通知，不代表要求启动下载。本文示例不是待执行的真实任务。

用户提供发布通知时，由 agent 从本条通知提取 Nextcloud HTTP(S) 分享链接和取件码（兼容 Markdown 链接，只取实际 URL）。无需要求用户重新输入已经提供的取件码；不把示例通知或历史任务中的凭据用作当前任务。多个链接与取件码配对不明确、或受密码保护的分享缺少取件码时，先询问缺失信息。此能力来自 agent 阅读文本，项目尚无批量通知解析模块。

## 运行前检查

1. 读取配置中的下载目录与 FDM 路径，保持用户设置。当前本机默认目录为 `D:\Downloads\NextcloudDownloads`，实际值以配置为准。
2. **实际提交、查询或恢复前，检查普通 FDM 是否仍运行**：

   ```powershell
   Get-Process -Name fdm -ErrorAction SilentlyContinue | Select-Object Id,ProcessName
   ```

   若存在进程，告知用户需先从系统托盘彻底退出 FDM，再继续。关闭窗口通常只是最小化。不要强制结束进程、自动操作 FDM 界面，或尝试中断已有下载。用户已经接受此前置条件，但没有授权 agent 终止其进程。

   当前实现依赖启动时加载 `--qurl` 控制适配器，不能热接管普通 FDM。检查与启动之间仍可能发生竞争；接口约 15 秒未就绪就会失败，不能承诺任意已运行实例都可接管。仅 `--prepare-only` 不需要退出 FDM。
3. 首次环境缺失时，按照项目 README 安装依赖/Chromium，遵守实际工具的网络和文件权限；不要因握手探测而在提交前额外运行 `--fdm-doctor`，它可能提前启动普通 FDM，妨碍后续加载适配器。

## 调用项目

在项目根目录执行，使用项目虚拟环境的 Python。以下 URL/CODE/ID 都是占位值，需要替换；构造 shell 命令时按 PowerShell 字符串规则引用用户输入，单引号字符串内的单引号须加倍，不把原始通知直接拼接为可执行命令。

实际下载，一条命令完成认证和提交：

```powershell
.\.venv\Scripts\python.exe main.py --url 'SHARE_URL' --code 'PICKUP_CODE'
```

当前默认模式会**实际下载**；不要因没有 `--start` 就当作无下载测试。只有用户要求变更目的地时，才增加 `--download-dir 'TARGET_DIRECTORY'`；可按用户偏好增加 `--headless`。

仅验证并加密保存认证请求：

```powershell
.\.venv\Scripts\python.exe main.py --url 'SHARE_URL' --code 'PICKUP_CODE' --prepare-only
```

已有任务操作：

```powershell
.\.venv\Scripts\python.exe main.py --submit-task 'LOCAL_TASK_ID' --start
.\.venv\Scripts\python.exe main.py --resume-task 'LOCAL_TASK_ID' --start
.\.venv\Scripts\python.exe main.py --task-status 'LOCAL_TASK_ID'
```

已有任务读取加密记录中的目录和认证信息，不与 `--url`、`--code`、`--download-dir` 混用。任务 ID 是 `tasks/<ID>.task` 的本地 ID，与 FDM 自身 ID 不同。查询不会额外调用开始下载，但启动 FDM 本身可能按其原有设置恢复已有任务。

## 跟踪结果与停止条件

- 长时间下载时，保留并继续轮询同一个执行会话；不要因工具返回 session ID 就重复运行命令。用户要求暂停/停止时立即停止继续任务操作。
- 准备成功只代表 `prepared_not_submitted`；握手成功、获得 FDM ID、进度达到 100%、文件出现，都不单独代表最终校验成功。
- 以脚本完成日志与加密任务记录的 `completed` 状态确认结果：FDM `finished`、后处理结束、本地文件存在且非空、可用的可信大小匹配；只有提供可信 SHA256 时才声称 SHA256 已校验。不自行假设哈希值。
- 完成后简要报告实际文件路径、大小和校验结果；未完成则报告具体阶段及本地任务 ID。真实 Nextcloud 下载与本机合成测试要明确区分。
- `failed`、`validation_failed`、`submission_uncertain`、`monitor_timeout` 或监控中断时保留任务，不删除分段文件、不强行覆盖同名文件、不自动重复提交。不确定是否已入队时先核查状态；恢复原任务需依据用户已有授权，不能通过新建任务伪装续传。
- 监控超时/中断后 FDM 可能继续下载。清楚说明“停止监控”与“停止 FDM 下载”的区别，不在未经验证时宣称下载已经停止。

## 认证与边界

取件码、Cookie、认证头、带令牌的 URL 不写入 skill、普通日志、Git 或最终回复。`--code` 是当前支持的自动传参方式，会进入进程参数/终端历史；不要额外回显或持久化。如用户不接受此暴露，使用现有私有配置或交互输入，不假设项目支持不存在的环境变量/标准输入参数。

认证任务由 Windows 当前用户 DPAPI 加密。不要把解密后的完整任务内容打印到工具输出；诊断时只读取状态、FDM ID、目录等必要字段。不要将任务材料上传到第三方服务。

当前适配器只验证 FDM `6.34.1.6907` 的 Cookie/Referer/User-Agent 路径。遇到额外自定义认证头、过期 Cookie、其他版本、跨站下载或证书问题时，保留错误并按项目文档排查；不得忽略认证头、绕过证书验证、切换为 Playwright/requests 实际下载或猜测 FDM CLI 参数来宣称成功。

如果仅需验证环境，项目单元/模拟页面测试为 `python -m unittest discover -s tests -v`（使用项目虚拟环境）。`tools/verify_fdm_local.py` 会实际创建 FDM 合成下载任务，不当作无副作用检查运行；用户明确要求此类集成测试时再用。
