@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

if not exist "node_modules" (
  echo [错误] 前端依赖未安装，请先双击根目录的“安装环境.bat”。
  pause
  exit /b 1
)

echo 正在启动运营 Web：http://localhost:5173
echo 关闭这个窗口或按 Ctrl+C 即可停止前端。
echo.
npm run dev
echo.
echo 前端已退出，按任意键关闭窗口...
pause >nul
