param(
    [ValidateSet("menu", "start", "stop", "status", "logs", "restart")]
    [string]$Action = "menu"
)

$ErrorActionPreference = "Stop"
$ServiceDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path $ServiceDir ".venv\Scripts\python.exe"
$PidFile = Join-Path $ServiceDir "printer-service.pid"
$LogFile = Join-Path $ServiceDir "printer-service.log"
$ErrorLogFile = Join-Path $ServiceDir "printer-service-error.log"
$PrinterName = "DL-58"
$BackendBase = "http://127.0.0.1:8000/api/v1"

function Get-WorkerProcesses {
    Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -and $_.CommandLine -like "*wenquan_device_service*" }
}

function Test-WorkerRunning {
    return @(Get-WorkerProcesses).Count -gt 0
}

function Show-WorkerProcesses {
    Get-WorkerProcesses | ForEach-Object {
        Write-Host ("  PID {0}  启动时间 {1}" -f $_.ProcessId, $_.CreationDate) -ForegroundColor DarkGray
    }
}

function Start-Worker {
    if (Test-WorkerRunning) {
        Write-Host "打印服务已经在运行，不需要重复启动。" -ForegroundColor Yellow
        Show-WorkerProcesses
        return
    }
    if (-not (Test-Path $Python)) {
        Write-Host "找不到打印服务使用的 Python：$Python" -ForegroundColor Red
        return
    }
    $env:WENQUAN_API_BASE = $BackendBase
    $env:WENQUAN_DEVICE_TOKEN = "dev-device-service-change-me"
    $env:WENQUAN_WORKER_ID = "windows-frontdesk-01"
    $env:WENQUAN_READER_ID = "mock-reader"
    $env:WENQUAN_MOCK_RESULT = "SUCCEEDED"
    $env:WENQUAN_RESULT_JOURNAL = ".\pending-device-result.json"
    $env:WENQUAN_PRINTER_NAME = $PrinterName
    $env:WENQUAN_PRINTER_ENCODING = "gbk"
    $env:WENQUAN_TASK_TYPES = "PRINT_FOOD_TICKET"
    $process = Start-Process -FilePath $Python `
        -ArgumentList "-m", "wenquan_device_service.main" `
        -WorkingDirectory $ServiceDir `
        -WindowStyle Hidden `
        -RedirectStandardOutput $LogFile `
        -RedirectStandardError $ErrorLogFile `
        -PassThru
    Set-Content -Path $PidFile -Value $process.Id -Encoding ASCII
    Start-Sleep -Seconds 3
    if (Test-WorkerRunning) {
        Write-Host "打印服务已启动。" -ForegroundColor Green
        Show-WorkerProcesses
        Write-Host "日志文件：$LogFile" -ForegroundColor DarkGray
    } else {
        Write-Host "打印服务启动失败，请查看错误日志。" -ForegroundColor Red
        if (Test-Path $ErrorLogFile) { Get-Content $ErrorLogFile -Tail 20 }
    }
}

function Stop-Worker {
    $processes = @(Get-WorkerProcesses)
    if ($processes.Count -eq 0) {
        Write-Host "打印服务当前没有运行。" -ForegroundColor Yellow
        Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
        return
    }
    foreach ($item in $processes) {
        try {
            Stop-Process -Id $item.ProcessId -Force -ErrorAction Stop
            Write-Host "已停止进程 PID $($item.ProcessId)。" -ForegroundColor Green
        } catch {
            Write-Host "停止 PID $($item.ProcessId) 失败：$($_.Exception.Message)" -ForegroundColor Red
        }
    }
    Start-Sleep -Seconds 1
    if (Test-WorkerRunning) {
        Write-Host "仍有打印服务进程在运行，请再执行一次停止。" -ForegroundColor Red
        Show-WorkerProcesses
    } else {
        Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
        Write-Host "打印服务已停止。" -ForegroundColor Green
    }
}

function Show-Status {
    if (Test-WorkerRunning) {
        Write-Host "打印服务：运行中" -ForegroundColor Green
        Show-WorkerProcesses
    } else {
        Write-Host "打印服务：未运行" -ForegroundColor Red
    }

    try {
        $health = Invoke-RestMethod -Uri "$BackendBase/health" -TimeoutSec 3
        Write-Host "后端服务：正常（$($health.status)）" -ForegroundColor Green
    } catch {
        Write-Host "后端服务：无法连接，请先启动后端。" -ForegroundColor Red
    }

    try {
        $printer = Get-Printer -Name $PrinterName -ErrorAction Stop
        Write-Host "打印机 $PrinterName：$($printer.PrinterStatus)" -ForegroundColor Green
        $jobs = @(Get-PrintJob -PrinterName $PrinterName -ErrorAction SilentlyContinue)
        Write-Host "打印队列：$($jobs.Count) 个任务"
        if ($jobs.Count -gt 0) {
            $jobs | Select-Object Id, DocumentName, JobStatus, SubmittedTime | Format-Table -AutoSize
        }
    } catch {
        Write-Host "打印机 $PrinterName：未找到或不可用" -ForegroundColor Red
    }

    try {
        $headers = @{ Authorization = "Bearer dev-frontdesk" }
        $overview = Invoke-RestMethod -Uri "$BackendBase/operations/access/overview" -Headers $headers -TimeoutSec 5
        $tasks = @($overview.device_tasks | Where-Object { $_.task_type -eq "PRINT_FOOD_TICKET" } | Select-Object -First 5)
        if ($tasks.Count -gt 0) {
            Write-Host "最近 5 条小票任务："
            $tasks | Select-Object task_no, status, created_at, raw_error | Format-Table -AutoSize
        } else {
            Write-Host "最近没有小票打印任务。"
        }
    } catch {
        Write-Host "无法读取打印任务，请确认后端和操作员权限正常。" -ForegroundColor Yellow
    }
}

function Show-Logs {
    if (Test-Path $LogFile) {
        Write-Host "----- 运行日志（最后 40 行）-----" -ForegroundColor Cyan
        Get-Content $LogFile -Tail 40
    } else {
        Write-Host "还没有运行日志，请先启动打印服务。" -ForegroundColor Yellow
    }
    if (Test-Path $ErrorLogFile) {
        $errors = Get-Content $ErrorLogFile -Tail 20
        if ($errors) {
            Write-Host "----- 错误日志（最后 20 行）-----" -ForegroundColor Red
            $errors
        }
    }
}

function Show-Menu {
    Write-Host ""
    Write-Host "========== 打印机服务控制 ==========" -ForegroundColor Cyan
    Write-Host "1. 启动打印服务"
    Write-Host "2. 停止打印服务"
    Write-Host "3. 查看运行状态和最近任务"
    Write-Host "4. 查看日志"
    Write-Host "5. 重启打印服务"
    Write-Host "0. 退出"
    Write-Host "====================================" -ForegroundColor Cyan
}

if ($Action -eq "menu") {
    while ($true) {
        Show-Menu
        $choice = Read-Host "请输入编号"
        if ($choice -eq "0") { break }
        switch ($choice) {
            "1" { Start-Worker }
            "2" { Stop-Worker }
            "3" { Show-Status }
            "4" { Show-Logs }
            "5" { Stop-Worker; Start-Sleep -Seconds 1; Start-Worker }
            default { Write-Host "没有这个选项，请重新输入。" -ForegroundColor Yellow }
        }
        if ($choice -in @("1", "2", "3", "4", "5")) {
            Read-Host "按回车继续" | Out-Null
        }
    }
} else {
    switch ($Action) {
        "start" { Start-Worker }
        "stop" { Stop-Worker }
        "status" { Show-Status }
        "logs" { Show-Logs }
        "restart" { Stop-Worker; Start-Sleep -Seconds 1; Start-Worker }
    }
}

