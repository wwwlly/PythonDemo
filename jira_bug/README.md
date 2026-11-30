# Jira Media Bug Analysis Tools

用于辅助 Codex 自动获取 Jira Bug 信息、下载附件、处理 MediaLog，并为后续 Media Bug 自动分析和修复提供结构化输入。

本项目主要负责确定性的工具操作：

- 获取 Jira Issue
- 获取 Jira Comments
- 下载 Jira 附件
- 导出 `issue.md` / `issue.json`
- 解压 MediaLog
- 根据 Bug 发生时间筛选相关日志
- 解密 Tencent Mars Xlog

Bug 的语义理解、日志分析、源码分析、问题归因以及代码修复由 Codex + Skill 负责。


# 1. 项目目录

推荐目录结构：

```text
D:\workspace_ai\
│
├── jira_tool\
│   ├── jira_fetch.py
│   ├── jira_client.py
│   ├── attachment_downloader.py
│   ├── issue_exporter.py
│   └── jira_config.json
│
├── log_tool\
│   ├── log_extractor.py
│   ├── log_selector.py
│   └── log_decryptor.py
│
├── tools\
│   └── mars-xlog\
│       └── mars-xlog.exe
│
├── jira_cert\
│   ├── client.crt
│   └── client.key
│
├── log\
│   └── <ISSUE_KEY>\
│
└── bug_results\
    └── <ISSUE_KEY>.md