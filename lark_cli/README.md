# 飞书 CLI 消息发送

Python 调用本机 `lark-cli`，默认以 **本人（user）身份**发送文本或卡片，复用 CLI 已有用户授权。不再使用 `lark_oapi`，也不读取 FEISHU_APP_ID、FEISHU_APP_SECRET、FEISHU_USER_ACCESS_TOKEN。

## 准备

安装官方 lark-cli 并按安装向导完成应用配置和用户授权。已有正常可用的 CLI 无需重装；授权缺失或失效时执行：

```cmd
lark-cli auth login
```

安装及登录入口：[官方 CLI](https://github.com/larksuite/cli)。CLI 负责管理授权；授权被撤销或需要补充权限时仍需重新授权。脚本不自动登录、不读取或输出 CLI 的凭据。

脚本仅用 Python 标准库，可直接使用本机 Python，无需安装 Python 第三方包，也无需 .venv。

## 使用（CMD / PowerShell）

```cmd
cd lark_cli
python lark_send_msg.py --list
python lark_send_msg.py --chat "oc_目标会话ID" --text "你好"
python lark_send_msg.py --chat "目标群名称" --text "你好"
python lark_send_msg.py --chat "oc_目标会话ID" --card card.example.json
```

这些发送命令会真实发送。--chat 接收 oc_ 开头的会话 ID；能否向该会话发送取决于当前身份及权限。群名称通过群列表解析，--list 只查询群，不列出单聊；oc_ 前缀本身不能判断是群聊还是单聊。

发送卡片前可仅本地预检：

```cmd
python lark_send_msg.py --chat "oc_目标会话ID" --card card.example.json --dry-run
```

**--dry-run 完全不调用 CLI、不访问飞书、不验证权限**，因此必须给出准确 chat_id，不能与 --list 组合，也不能解析群名。预览会显示消息内容，但普通运行日志不记录正文或认证信息。

显式选择机器人身份（需 CLI 已配置相应应用身份，机器人需有目标会话权限）：

```cmd
python lark_send_msg.py --chat "oc_目标会话ID" --text "机器人消息" --as bot
```

--as user 为默认值。--text 和 --card 互斥；发送时必须指定其中一个；不再提供默认文本文件。卡片 JSON 修改 card.example.json，支持 UTF-8 BOM，只做基础结构校验；不负责上传图片、事件回调或导出文件。

## 使用示例

以下命令在 `lark_cli` 目录中执行。将 `oc_目标会话ID` 替换为实际 ID；除 `--list`、`--help` 和 `--dry-run` 外，发送命令会真实发送消息。

### 查看帮助和本人加入的群

```cmd
python lark_send_msg.py --help
python lark_send_msg.py --list
```

`--list` 输出群名及 chat_id。已知单聊会话 ID 时可直接发送，但此命令不列出单聊。

### 以本人身份发送文本

```cmd
python lark_send_msg.py --chat "oc_目标会话ID" --text "你好，这是一条测试消息"
python lark_send_msg.py --chat "项目通知群" --text "今天 18:00 开会"
```

也可以显式加 `--as user`，效果与默认身份相同。群名需要唯一匹配；优先使用准确会话 ID。

### 以机器人身份发送文本或卡片

```cmd
python lark_send_msg.py --chat "oc_目标会话ID" --text "构建完成" --as bot
python lark_send_msg.py --chat "oc_目标会话ID" --card card.example.json --as bot
```

使用 `--as bot` 向群发送消息的要求：

- CLI 已配置对应应用的机器人身份。
- 应用已获得发送消息权限。
- 对应应用机器人已加入目标群。

### 本地预检和发送自定义卡片

将自己的卡片本体 JSON 保存为 `my-card.json`，再执行：

```cmd
python lark_send_msg.py --chat "oc_目标会话ID" --card my-card.json --dry-run
python lark_send_msg.py --chat "oc_目标会话ID" --card my-card.json
```

第一条仅预览，第二条实际发送。`card.example.json` 只是结构示例，不是固定消息来源。JSON 文件相对路径以终端当前目录为准，例如：

```cmd
python lark_send_msg.py --chat "oc_目标会话ID" --card "cards/my-card.json"
```

### 动态生成卡片并调用发送方法

在 `PythonDemo` 根目录运行自己的 Python 程序时，可直接传入动态构造的字典，无需 JSON 文件：

```python
from lark_cli.lark_send_msg import find_cli, send_card


def notify(chat_id: str, title: str, message: str, dry_run: bool = True) -> int:
    card = {
        "schema": "2.0",
        "header": {"title": {"tag": "plain_text", "content": title}},
        "body": {"elements": [{"tag": "markdown", "content": message}]},
    }
    cli = "" if dry_run else find_cli()
    return send_card(cli, chat_id, card, dry_run=dry_run)


# 默认仅本地预检；显式传 dry_run=False 才实际发送。
notify("oc_目标会话ID", "下载成功", "文件已下载完成")
```

### 需要重复发送相同内容时

默认使用幂等键减少重复发送。如果确实要再次发送相同内容，可显式关闭：

```cmd
python lark_send_msg.py --chat "oc_目标会话ID" --text "重复测试消息" --no-idem
```

发送成功输出 `发送成功 message_id=...`，运行日志写入脚本同目录 `send_msg.log`。结果未确认时先核查会话，不要直接用 `--no-idem` 重试。

## CLI 定位及结果

仅从 PATH 定位已安装的 lark-cli，不扫描豆包目录，不支持 --cli 或 LARK_CLI 手动路径配置。执行脚本前，请先安装并授权 CLI，确认当前终端能执行 `lark-cli --help`。

Windows npm 包装器仍映射到同一安装目录中包内的原生 lark-cli.exe，通过参数数组传递文本和 JSON，避免 cmd 二次解析；安装不完整时会明确报错。

--list 按 --page-token 分页，不依赖本机版本不存在的 --page-all。空列表会输出提示。

幂等键包含日期、身份、完整会话 ID、消息类型和内容摘要，JSON 键顺序不影响结果。去重窗口由服务端决定，不保证全天去重；--no-idem 显式关闭。

返回码：0 发送确认成功或本地预检完成；1 CLI/API 失败；2 配置/输入/用户授权缺失；3 未取得 message_id 或执行超时等结果未确认。结果未确认时不要盲目重发，脚本不自动重试。原始 CLI 错误不写日志，避免泄露敏感数据。

## Python 调用

```python
from lark_cli.lark_send_msg import find_cli, send, send_card
from lark_cli.lark_card_utils import read_card

cli = find_cli()
result = send_card(cli, "oc_目标会话ID", read_card("lark_cli/card.example.json"), dry_run=True)
```

首个参数为 CLI 原生程序路径，不再是 SDK Client；create_client/request_options 已移除。

## 文件

| 文件 | 作用 |
|---|---|
| lark_send_msg.py | CLI 定位、群查询/解析、文本/卡片发送、身份及结果判断 |
| lark_card_utils.py | 加载及基础校验卡片 JSON |
| card.example.json | 卡片模板 |
| requirements.txt | 标明无需第三方 Python 包 |
| run_daily_send.bat | 计划任务入口，沿用原 Python 路径 |
| send_msg.log | 运行日志 |
| tests/test_feishu_send.py | Mock CLI 测试，不实际发送 |
| __init__.py | 包标记 |
| .gitignore | 忽略虚拟环境、缓存、日志 |

已有 .venv 可以继续使用，但不是必需；其中旧 SDK 包不再被调用。批处理中的 Python 路径需按运行环境配置，任务运行账号须能访问 CLI 和它的用户授权。

## 测试

从 PythonDemo 根目录执行：

```cmd
python -m unittest discover -s lark_cli/tests -v
```

测试模拟 CLI 调用，覆盖身份、文本/卡片、幂等、授权失败、分页、空列表、结果未确认及本地预检，不实际发送消息。

不带消息参数直接运行将提示指定 --text 或 --card；原有无参数计划任务也需补充消息参数。
