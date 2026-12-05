param(
    [ValidateSet("menu", "start", "autostart", "stop", "status", "logs", "restart", "autostart-install", "autostart-remove")]
    [string]$Action = "menu"
)

$ErrorActionPreference = "Stop"
$ServiceDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path $ServiceDir ".venv\Scripts\python.exe"
$ConfigFile = Join-Path $ServiceDir "printer-service.config.json"
$PidFile = Join-Path $ServiceDir "printer-service.pid"
$LogFile = Join-Path $ServiceDir "printer-service.log"
$ErrorLogFile = Join-Path $ServiceDir "printer-service-error.log"
$StartupShortcut = Join-Path ([Environment]::GetFolderPath("Startup")) "温泉打印服务.lnk"

$DefaultConfig = [ordered]@{
    backendBase = "http://127.0.0.1:8000/api/v1"
    deviceToken = "dev-device-service-change-me"
    workerId    = "windows-frontdesk-01"
    readerId    = "mock-reader"
    mockResult  = "SUCCEEDED"
    printerName = "DL-58"
    encoding    = "gbk"
    taskTypes   = "PRINT_FOOD_TICKET"
}

function Get-ServiceConfig {
    $config = [ordered]@{}
    foreach ($key in $DefaultConfig.Keys) { $config[$key] = $DefaultConfig[$key] }
    if (Test-Path $ConfigFile) {
        try {
            $loaded = Get-Content $ConfigFile -Raw -Encoding UTF8 | ConvertFrom-Json
            foreach ($property in $loaded.PSObject.Properties) {
                if ($config.Contains($property.Name) -and $null -ne $property.Value) {
                    $config[$property.Name] = [string]$property.Value
                }
            }
        } catch {
            Write-Host "配置文件读取失败，先使用默认配置：$($_.Exception.Message)" -ForegroundColor Yellow
        }
    }
    return $config
}

function Save-ServiceConfig($config) {
    $config | ConvertTo-Json | Set-Content -Path $ConfigFile -Encoding UTF8
}

$Config = Get-ServiceConfig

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

function Get-RealPrinters {
    Get-Printer -ErrorAction SilentlyContinue | Where-Object {
        $_.Name -notmatch "Microsoft Print to PDF|Microsoft XPS|OneNote|Fax"
    }
}

function Resolve-PrinterName($config, [switch]$NonInteractive) {
    $printers = @(Get-RealPrinters)
    if ($config.printerName -and ($printers.Name -contains $config.printerName)) {
        return $config.printerName
    }
    if ($NonInteractive) {
        throw "配置里的打印机「$($config.printerName)」没有找到，请先在 Windows 安装打印机，或修改 $ConfigFile"
    }
    if ($config.printerName) {
        Write-Host "配置里的打印机「$($config.printerName)」没有找到。" -ForegroundColor Yellow
    }
    if ($printers.Count -eq 0) {
        throw "没有找到可用打印机。请先安装打印机驱动，确认「设置 → 打印机和扫描仪」里能看到它。"
    }
    Write-Host "本机可用打印机：" -ForegroundColor Cyan
    for ($index = 0; $index -lt $printers.Count; $index += 1) {
        Write-Host ("  {0}. {1}" -f ($index + 1), $printers[$index].Name)
    }
    if ($printers.Count -eq 1) {
        $selected = $printers[0].Name
        Write-Host "自动选择唯一打印机：$selected" -ForegroundColor Green
    } else {
        $choice = Read-Host "请输入打印机编号"
        $number = 0
        if (-not [int]::TryParse($choice, [ref]$number) -or $number -lt 1 -or $number -gt $printers.Count) {
            throw "打印机编号无效"
        }
        $selected = $printers[$number - 1].Name
    }
    $config.printerName = $selected
    Save-ServiceConfig $config
    Write-Host "已把打印机名保存到配置文件：$ConfigFile" -ForegroundColor DarkGray
    return $selected
}

function Install-AutoStart {
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($StartupShortcut)
    $shortcut.TargetPath = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
    $shortcut.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$ServiceDir\printer-service.ps1`" -Action autostart"
    $shortcut.WorkingDirectory = $ServiceDir
    $shortcut.WindowStyle = 7
    $shortcut.Description = "登录 Windows 后自动启动温泉小票打印服务"
    $shortcut.Save()
    Write-Host "已设置开机自启。" -ForegroundColor Green
    Write-Host "快捷方式：$StartupShortcut" -ForegroundColor DarkGray
    Write-Host "下次登录 Windows 会自动在后台启动打印服务。" -ForegroundColor DarkGray
}

function Remove-AutoStart {
    if (Test-Path $StartupShortcut) {
        Remove-Item $StartupShortcut -Force
        Write-Host "已取消开机自启。" -ForegroundColor Green
    } else {
        Write-Host "当前没有设置开机自启。" -ForegroundColor Yellow
    }
}

function Start-Worker([switch]$NonInteractive) {
    if (Test-WorkerRunning) {
        Write-Host "打印服务已经在运行，不需要重复启动。" -ForegroundColor Yellow
        Show-WorkerProcesses
        return
    }
    if (-not (Test-Path $Python)) {
        Write-Host "找不到打印服务使用的 Python：$Python" -ForegroundColor Red
        return
    }
    $script:Config = Get-ServiceConfig
    try {
        $printerName = Resolve-PrinterName $Config -NonInteractive:$NonInteractive
    } catch {
        Write-Host $_.Exception.Message -ForegroundColor Red
        Add-Content -Path $ErrorLogFile -Value "$(Get-Date -Format s) $($_.Exception.Message)" -Encoding UTF8
        return
    }
    $env:WENQUAN_API_BASE = $Config.backendBase
    $env:WENQUAN_DEVICE_TOKEN = $Config.deviceToken
    $env:WENQUAN_WORKER_ID = $Config.workerId
    $env:WENQUAN_READER_ID = $Config.readerId
    $env:WENQUAN_MOCK_RESULT = $Config.mockResult
    $env:WENQUAN_RESULT_JOURNAL = Join-Path $ServiceDir "pending-device-result.json"
    $env:WENQUAN_PRINTER_NAME = $printerName
    $env:WENQUAN_PRINTER_ENCODING = $Config.encoding
    $env:WENQUAN_TASK_TYPES = $Config.taskTypes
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
    $script:Config = Get-ServiceConfig
    Write-Host "配置文件：$ConfigFile" -ForegroundColor DarkGray
    Write-Host "后端地址：$($Config.backendBase)"
    Write-Host "打印机名：$($Config.printerName)"

    if (Test-WorkerRunning) {
        Write-Host "打印服务：运行中" -ForegroundColor Green
        Show-WorkerProcesses
    } else {
        Write-Host "打印服务：未运行" -ForegroundColor Red
    }

    try {
        $health = Invoke-RestMethod -Uri "$($Config.backendBase)/health" -TimeoutSec 3
        Write-Host "后端服务：正常（$($health.status)）" -ForegroundColor Green
    } catch {
        Write-Host "后端服务：无法连接，请先启动后端。" -ForegroundColor Red
    }

    try {
        $printer = Get-Printer -Name $Config.printerName -ErrorAction Stop
        Write-Host "打印机 $($Config.printerName)：$($printer.PrinterStatus)" -ForegroundColor Green
        $jobs = @(Get-PrintJob -PrinterName $Config.printerName -ErrorAction SilentlyContinue)
        Write-Host "打印队列：$($jobs.Count) 个任务"
        if ($jobs.Count -gt 0) {
            $jobs | Select-Object Id, DocumentName, JobStatus, SubmittedTime | Format-Table -AutoSize
        }
    } catch {
        Write-Host "打印机 $($Config.printerName)：未找到或不可用" -ForegroundColor Red
        $available = @(Get-RealPrinters)
        if ($available.Count -gt 0) {
            Write-Host "本机可用打印机：$($available.Name -join '、')" -ForegroundColor Yellow
        } else {
            Write-Host "本机没有检测到打印机，请先安装驱动。" -ForegroundColor Yellow
        }
    }

    try {
        $headers = @{ Authorization = "Bearer dev-frontdesk" }
        $overview = Invoke-RestMethod -Uri "$($Config.backendBase)/operations/access/overview" -Headers $headers -TimeoutSec 5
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
    Write-Host "6. 设置开机自启（推荐）"
    Write-Host "7. 取消开机自启"
    Write-Host "8. 编辑配置文件（打印机名/后端地址）"
    Write-Host "0. 退出"
    Write-Host "====================================" -ForegroundColor Cyan
    if (Test-Path $StartupShortcut) {
        Write-Host "开机自启：已设置" -ForegroundColor Green
    } else {
        Write-Host "开机自启：未设置" -ForegroundColor Yellow
    }
}

if ($Action -eq "menu") {
    while ($true) {
        Show-Menu
        $choice = Read-Host "请输入编号"
        if ([string]::IsNullOrWhiteSpace($choice)) { break }
        if ($choice -eq "0") { break }
        switch ($choice) {
            "1" { Start-Worker }
            "2" { Stop-Worker }
            "3" { Show-Status }
            "4" { Show-Logs }
            "5" { Stop-Worker; Start-Sleep -Seconds 1; Start-Worker }
            "6" { Install-AutoStart }
            "7" { Remove-AutoStart }
            "8" { if (Test-Path $ConfigFile) { Start-Process notepad.exe $ConfigFile } else { Write-Host "配置文件不存在：$ConfigFile" -ForegroundColor Yellow } }
            default { Write-Host "没有这个选项，请重新输入。" -ForegroundColor Yellow }
        }
        if ($choice -in @("1", "2", "3", "4", "5", "6", "7", "8")) {
            Read-Host "按回车继续" | Out-Null
        }
    }
} else {
    switch ($Action) {
        "start" { Start-Worker }
        "autostart" { Start-Worker -NonInteractive }
        "stop" { Stop-Worker }
        "status" { Show-Status }
        "logs" { Show-Logs }
        "restart" { Stop-Worker; Start-Sleep -Seconds 1; Start-Worker }
        "autostart-install" { Install-AutoStart }
        "autostart-remove" { Remove-AutoStart }
    }
}

