@echo off
chcp 65001 >nul
cd /d "%~dp0"
"D:\Python\Python314\python.exe" "%~dp0lark_send_msg.py" >> "%~dp0send_msg.log" 2>&1
