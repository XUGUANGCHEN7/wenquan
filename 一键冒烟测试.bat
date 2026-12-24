@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0"
uv run --project backend --frozen --extra dev python -X utf8 scripts/smoke.py %*
set "code=%errorlevel%"
if not "%code%"=="0" echo [失败] 请查看上方错误并确认已安装 Python、uv、Node.js 和 Chrome 或 Edge。
popd
if not defined CI pause
exit /b %code%
