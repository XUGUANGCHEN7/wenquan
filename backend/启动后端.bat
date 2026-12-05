@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo [错误] 后端环境不存在，请先双击根目录的“安装环境.bat”。
  pause
  exit /b 1
)
if not exist ".env" (
  echo [提示] 没有 .env，正在从 .env.example 复制...
  copy /y ".env.example" ".env" >nul
)

echo 正在启动后端：http://127.0.0.1:8000
echo 关闭这个窗口或按 Ctrl+C 即可停止后端。
echo.
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 0.0.0.0 --reload --port 8000
echo.
echo 后端已退出，按任意键关闭窗口...
pause >nul
