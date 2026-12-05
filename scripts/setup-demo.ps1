$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $Root

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  蜀南温泉一期演示环境安装" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan

function Fail($message) {
    Write-Host ""
    Write-Host "[失败] $message" -ForegroundColor Red
    exit 1
}

function Require-Command($name, $hint) {
    if (-not (Get-Command $name -ErrorAction SilentlyContinue)) {
        Fail "找不到 $name。$hint"
    }
}

Require-Command python "请安装 Python 3.12，并在安装时勾选 Add Python to PATH。"
Require-Command node "请安装 Node.js 20 或 24。"
Require-Command npm "请安装 Node.js（npm 会一起安装）。"
Require-Command uv "请安装 uv，安装命令：powershell -c ""irm https://astral.sh/uv/install.ps1 | iex"""

$pythonVersion = (& python --version) 2>&1
$nodeVersion = (& node --version) 2>&1
Write-Host "Python：$pythonVersion"
Write-Host "Node：$nodeVersion"
Write-Host "目录：$Root"
Write-Host ""

Write-Host "[1/4] 安装后端依赖..." -ForegroundColor Cyan
Push-Location backend
try {
    uv sync --extra dev
} finally { Pop-Location }
if (-not (Test-Path "backend\.env")) {
    Copy-Item "backend\.env.example" "backend\.env"
    Write-Host "已生成 backend\.env（SQLite + Mock 支付）。" -ForegroundColor Green
}

Write-Host "[2/4] 安装打印服务依赖..." -ForegroundColor Cyan
Push-Location device_service
try {
    uv sync --extra dev
} finally { Pop-Location }

Write-Host "[3/4] 安装运营 Web 依赖..." -ForegroundColor Cyan
Push-Location frontend_web
try {
    npm install --no-audit --no-fund
} finally { Pop-Location }
if (-not (Test-Path "frontend_web\.env")) {
    Copy-Item "frontend_web\.env.example" "frontend_web\.env"
}

Write-Host "[4/4] 安装两个小程序依赖..." -ForegroundColor Cyan
foreach ($app in @("frontend_1", "frontend_2")) {
    Push-Location $app
    try { npm install --no-audit --no-fund } finally { Pop-Location }
}

Write-Host ""
Write-Host "========================================" -ForegroundColor Green
Write-Host "安装完成。" -ForegroundColor Green
Write-Host "下一步：" -ForegroundColor Green
Write-Host "  1. 检查 backend\.env（默认 SQLite + Mock 支付，可直接演示）"
Write-Host "  2. 双击“启动演示.bat”"
Write-Host "  3. 打印机第一次使用：双击 device_service\打印机服务.bat，按 1 启动并按提示选择打印机"
Write-Host "  4. 建议在打印机服务菜单里按 6 设置开机自启"
Write-Host "========================================" -ForegroundColor Green
