@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

if not exist "backend\.venv\Scripts\python.exe" (
  echo [错误] 后端环境不存在，请先双击“安装环境.bat”。
  pause
  exit /b 1
)
if not exist "frontend_web\node_modules" (
  echo [错误] 前端依赖未安装，请先双击“安装环境.bat”。
  pause
  exit /b 1
)
if not exist "backend\.env" (
  echo [提示] 没有 backend\.env，正在从 backend\.env.example 复制...
  copy /y "backend\.env.example" "backend\.env" >nul
)

echo 正在启动温泉演示环境...
start "温泉后端" "%~dp0backend\启动后端.bat"
start "温泉前端" "%~dp0frontend_web\启动前端.bat"
call "%~dp0device_service\打印机服务.bat" start
timeout /t 3 /nobreak >nul

start "" "http://localhost:5173"
echo.
echo 已启动：
echo   后端  http://127.0.0.1:8000/api/v1/health
echo   前端  http://localhost:5173
echo   打印服务 由“打印机服务.bat”管理
echo.
echo 关闭对应的黑色窗口即可停止后端/前端。
pause
