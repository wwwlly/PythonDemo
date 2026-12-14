# NextcloudDownloader — FDM 下载适配器

Playwright 验证 Nextcloud 分享并捕获认证请求；Python 协调并校验；FDM 实际下载。

已在本机 FDM **6.34.1.6907** 验证。使用官方支持的 `--qurl` 加载专用适配界面，再通过官方扩展使用的 native messaging 传递 Cookie/Referer/User-Agent。此适配器依赖当前版本 QML API，不是厂商承诺兼容所有版本的稳定外部 API。

## 目录结构与文件作用

```text
NextcloudDownloader/
├── main.py                      # CLI 入口：解析参数、加载配置、选择准备/下载/查询等模式
├── config.json                  # 默认配置：下载目录、浏览器显示、超时、FDM 可执行文件路径
├── requirements.txt             # Python 依赖及版本（Playwright）
├── README.md                    # 项目结构、安装、使用、测试和排查说明
├── .gitignore                   # 忽略环境、认证配置、任务、日志、截图及测试产物
│
├── core/                        # 核心业务和 FDM 适配
│   ├── __init__.py              # 标记 core 为 Python 包
│   ├── browser.py               # 管理 Chromium/浏览器上下文，禁止 Playwright 实际下载文件
│   ├── nextcloud.py             # 访问分享、验证取件码、识别文件、拦截并中止实际下载请求
│   ├── download_request.py      # DownloadRequest 数据结构：URL、请求头、文件名、大小和可选 SHA256
│   ├── downloader.py            # 准备加密任务、保存异常截图/DOM，提供文件大小与 SHA256 校验
│   ├── download_flow.py         # 串联页面认证、任务准备和 FDM 提交，实现一条命令下载
│   ├── fdm_client.py            # FDM 客户端：原生握手、认证信息传递、任务提交、状态及暂停/恢复
│   ├── fdm_bridge.py            # 启动 --qurl 适配器和本机 HTTP 协调服务，等待就绪、分发命令
│   ├── fdm_bridge.qml           # FDM 控制界面模板：设置目录、获取真实任务 ID/状态、暂停/继续
│   └── fdm_tasks.py             # 管理任务生命周期：防止重复提交、持久化 FDM ID、监控与完成校验
│
├── utils/                       # 公共工具
│   ├── __init__.py              # 标记 utils 为 Python 包
│   ├── logger.py                # 配置控制台及滚动文件日志，写入 logs/download.log
│   ├── file_utils.py            # 清理文件名、检查磁盘空间、验证文件非空及大小
│   └── secure_tasks.py          # 使用 Windows 当前用户 DPAPI 加密、读取和更新任务记录
│
├── tests/                       # 单元测试及模拟页面测试，不下载真实分享文件
│   ├── test_phase1.py           # 页面密码事件、失效链接、布局变化、文件/空间/配置及日志脱敏测试
│   ├── test_fdm.py              # 请求拦截、认证传递、未支持接口保护、任务加密和 SHA256 测试
│   ├── test_fdm_tasks.py        # 完成状态、失败保留、监控超时、校验失败和重复提交保护测试
│   └── test_download_flow.py    # 默认自动准备并提交、prepare-only 不提交的流程测试
│
├── tools/                       # 开发验证工具，不是正式下载入口
│   ├── probe_fdm_api.py         # 加载只读 QML 探测界面，检查本机 FDM 对象/方法/属性
│   ├── verify_fdm_local.py      # 使用本机合成数据验证 FDM 下载、断点恢复及正式任务生命周期
│   └── fdm-qml-reference/       # 开发时下载的官方 QML 示例源码；已忽略，运行项目不依赖此目录
│
├── docs/
│   └── FDM_INTEGRATION.md       # 本机接口依据、版本、实测结果、任务流程及已知限制
├── skills/
│   └── nextcloud-downloader/    # 可供 Codex 等 agent 使用的技能源码
│       ├── SKILL.md             # 触发场景、脚本调用、FDM 前置检查和认证/失败处理规则
│       └── agents/openai.yaml   # Codex 中显示的名称、简介和默认提示词
│
├── tasks/                       # 自动生成，包含敏感认证材料，已忽略
│   ├── <任务ID>.task            # DPAPI 加密任务：认证请求、目录、真实 FDM ID、状态和校验结果
│   ├── fdm_bridge_<随机ID>.qml  # 临时控制界面，含本次本机通信令牌，正常清理时删除
│   ├── fdm_api_probe.qml        # 探测工具生成的临时 QML
│   ├── fdm_api_probe.json       # 探测结果：FDM 对象、方法和属性类型
│   └── local_verification_*/    # 本机合成测试文件，如 synthetic.bin
├── logs/                        # 自动生成，运行日志及轮转备份，已忽略
├── screenshots/                 # 自动生成，失败截图 .png 与处理后的页面 DOM .html，已忽略
├── downloads/                   # 早期预留的下载目录；当前默认下载位置在项目外，见下文
├── .venv/                       # 本项目 Python 虚拟环境和依赖，可重建，已忽略
├── .browsers/                   # Playwright 安装的 Chromium 等组件，可重装，已忽略
└── __pycache__/                 # Python 自动生成的字节码缓存，各 Python 包内也可能存在
```

`tasks`、日志、截图和探测文件按实际运行情况生成，不保证每次都存在。可选的 `config.local.json` 用于本机配置；通过 `--config config.local.json` 读取，已被忽略，不应将敏感配置写入可提交的 `config.json`。

实际下载文件默认保存到 **`D:\Downloads\NextcloudDownloads`**，由 `config.json` 的 `download_dir` 决定，不是上面项目内的 `downloads/`。

主要调用关系：

```text
main.py
  └─ download_flow.download_url()
       ├─ downloader.download_share()       准备并加密保存任务
       │    ├─ browser.browser_page()       启动和清理浏览器
       │    └─ nextcloud                    认证、识别和捕获请求
       └─ fdm_tasks.run_task()              提交、监控和校验
            ├─ fdm_client.FDMClient         原生认证交接和任务控制
            │    └─ fdm_bridge.py + .qml    本机协调服务与 FDM 控制接口
            └─ secure_tasks                 加密持久化任务 ID 和状态
```

排查“FDM 已运行导致接口无法加载”时，重点查看 `fdm_bridge.py` 的 `FDMBridge.launch()`：启动适配器后等待就绪 15 秒，超时抛出异常；目前不是在启动前主动检测已有 FDM 进程。

## 安装

建议 Python 3.12；本机实际用 Python 3.14.6 测试。已有 .venv 时不用重复创建。

```powershell
cd D:\workspace_git\PythonDemo\NextcloudDownloader
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:PLAYWRIGHT_BROWSERS_PATH = "$PWD\.browsers"
.\.venv\Scripts\python.exe -m playwright install chromium --no-shell
```

config.json 中设置 FDM 安装路径，默认下载目录为 `D:\Downloads\NextcloudDownloads`。download_timeout 默认 7200000 毫秒，即监控 2 小时，可根据文件和网络调整。

## 供 agent 使用的 Skill

技能源码位于 `skills/nextcloud-downloader/`，本机已安装副本位于 `C:\Users\Admin\.codex\skills\nextcloud-downloader/`。后续修改项目技能时，需要同步更新已安装副本。

向支持该技能的 agent 发送以下请求，并附上本次真实的分享链接/取件码或版本通知：

```text
使用 $nextcloud-downloader 下载以下版本通知中的文件：
（粘贴通知）
```

如只验证认证、不实际下载，明确说“使用 $nextcloud-downloader 仅准备请求，不下载”。技能会要求 agent 检查已有 FDM 进程，遵守当前必须退出普通 FDM 的限制，不自动终止进程、不操作 FDM 界面。创建或安装技能本身不会启动下载。

## 1. 准备请求，不下载

```powershell
.\.venv\Scripts\python.exe main.py --url "你的分享链接" --prepare-only
```

按提示输入取件码。程序验证密码、识别文件，拦截实际 GET 请求后立即中止，不接收文件响应体。输出一个本地任务 ID，认证请求整体用 Windows 当前用户 DPAPI 加密保存至 tasks/<ID>.task。

必须显式加 `--prepare-only` 才只准备请求。当前代码中，提供 `--url` 而不指定模式时，会自动准备任务并实际提交下载，无需复制任务 ID，也无需额外加 `--start`。例如：

```powershell
.\.venv\Scripts\python.exe main.py --url "你的分享链接" --code "你的取件码"
```

这条命令会真正下载文件，且当前仍要求普通 FDM 已完全退出，以便加载控制接口。`--code` 参数会出现在终端历史/进程参数中；如不希望留下取件码，可不传此参数，按安全提示输入。可通过 `--download-dir` 覆盖本次任务的目录；相对路径以项目目录为基准。

仅验证 native 握手可使用 `main.py --fdm-doctor`，它不会创建新下载任务。

## 2. 提交并实际下载

先暂停其他 FDM 任务，并从系统托盘彻底退出普通 FDM。关闭窗口通常仅最小化，不能替代退出。程序不会强制结束用户的 FDM 进程。

```powershell
.\.venv\Scripts\python.exe main.py --submit-task "上一步输出的任务ID" --start
```

**这条命令会真正访问文件 URL 并开始下载。** FDM 构建元数据时就可能读取部分文件内容，所以不提供“只提交但绝不接收文件内容”的假保证。

流程：解密任务 → 检查认证头支持 → 加载专用 FDM 界面 → 携带 Cookie 等提交 → 核对实际文件名和保存目录 → 确认真实 FDM ID → 监控状态 → FDM finished 且后处理结束 → 文件存在/非空/大小校验 → 如有可信 SHA256 则校验。

同名文件存在时拒绝覆盖。保存目录使用准备任务时记录的目录；提交已有任务不接受通过 --download-dir 静默更换位置。

## 3. 恢复或查询原任务

```powershell
.\.venv\Scripts\python.exe main.py --resume-task "原本地任务ID" --start
.\.venv\Scripts\python.exe main.py --task-status "原本地任务ID"
```

恢复使用原 FDM ID 的 startDownload，不通过新建任务伪装断点续传。是否能续传/多连接取决于服务器的 Range 支持、文件是否变化和 Cookie 是否仍有效。过期 Cookie 不会自动刷新到旧 FDM 任务；此类失败需要重新准备认证并明确处理旧任务/文件。

每次新命令需要在适配器启动时加载 QML；如果上一次监控超时或 Ctrl-C 后 FDM 仍在运行，请先在适配器窗口暂停当前任务并退出，再执行恢复/查询命令。启动 FDM 本身可能按它原有设置恢复任务，查询命令不会额外调用 startDownload。

监控超时/Ctrl-C 不删除分段文件或 FDM 任务；专用窗口提供当前任务暂停/继续按钮。正常完成后在没有其他运行任务时退出专用 FDM。提交结果不确定时禁止自动重建，避免重复下载；任务记录中的 FDM ID 已确认后才可查询/恢复。

## 认证与限制

- 只支持经过核对的同站 GET 下载请求。
- 已验证 Cookie、Referer、User-Agent 传递。遇到额外 Authorization 或自定义认证头会明确拒绝，不丢弃认证信息后只传 URL。
- 程序不会把 Cookie 拼接到 FDM 命令行或普通日志；native 消息通过 stdin 传递，任务通过 DPAPI 加密。用户主动传入的 `--url`、`--code` 仍会出现在本次命令行中。
- 本地 QML 协调服务只监听 127.0.0.1，使用每次启动随机令牌，并校验 Host/Origin；runtime QML 在退出时清理。
- 使用专用自动化界面期间，不要从其他浏览器向 FDM 添加无关任务。无需修改普通 FDM 安装文件或全局浏览器设置；后续正常启动 FDM 可恢复默认界面。
- 版本锁定 6.34.1.6907；其他版本会拒绝实际提交，需重新验证。
- 不实现飞书通知解析、自动归档、自动重新创建失败任务；保留人工恢复入口。

## 测试

不启动真实 FDM 下载的单元/模拟 DOM 测试：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

本机 FDM 集成测试（必须先退出普通 FDM，仅访问 127.0.0.1）：

```powershell
.\.venv\Scripts\python.exe tools/verify_fdm_local.py
.\.venv\Scripts\python.exe tools/verify_fdm_local.py --resume-cycle
```

第一个使用本机生成的 64 KiB 数据验证认证、指定目录、完成状态和 SHA256；第二个使用本机生成的 16 MiB 限速数据验证暂停恢复与 Range 分段。它们会在 FDM 中留下本地合成测试任务和 tasks 下的测试文件，不涉及真实 Nextcloud 分享。

真实 Nextcloud 文件尚未下载验收；此前已验证真实密码和页面 DOM。测试结果、官方源码版本和局限见 docs/FDM_INTEGRATION.md。

## 排查与文件

- “适配器未加载”：从托盘退出已有 FDM，再重试；不要结束其他正在下载的任务。
- “自定义头未验证”：保留加密任务，不做 URL-only 降级；需要另行验证对应头的传递方式。
- “元数据失败”：可能是 Cookie 过期、链接失效或服务器不通；不自动重复创建。
- “目录/文件已存在”：换目录重新准备，或用原任务恢复。
- “监控超时”：FDM 可能仍下载，先看专用窗口，不要重复提交。
- “校验失败”：保留任务和文件供检查，不能报告成功。
- 页面错误查看 screenshots 的 PNG/DOM；业务日志在 logs/download.log。
- .venv、.browsers、tasks、downloads、logs、screenshots 已忽略，不提交认证材料到 Git。


### 下载进度百分比

`core/fdm_client.py` 的 `FDMClient.calculate_progress_percent(bytes_downloaded, total_bytes)` 返回保留一位小数的传输百分比；总大小未知或数据无效时返回 `None`。`FDMClient.status(fdm_id)` 在状态字典中返回 `progress_percent` 字段，`--task-status` 的 JSON 中对应数值或 `null`。

下载和恢复命令约每 5 秒输出一次：

```text
FDM ID 42：已下载 1 / 4 字节；progress_percent=25.0
```

Agent 从当前命令会话直接读取 `progress_percent`，不再计算百分比；不可计算时为 `progress_percent=null`。百分比只表示传输进度，100% 不代表后处理和校验已通过。
