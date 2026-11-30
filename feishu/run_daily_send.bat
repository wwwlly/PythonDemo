@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "LARK_CLI=C:\Users\Admin\AppData\Roaming\npm\lark-cli.cmd"
"D:\Python\Python314\python.exe" "%~dp0feishu_daily_send.py" >> "%~dp0feishu_send_log.txt" 2>&1
