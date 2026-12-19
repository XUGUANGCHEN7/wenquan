# Windows 本地设备服务

该进程只主动向 FastAPI 发起 HTTPS 请求，领取并回传设备任务；云端无需访问园区内网。Mock 适配器仍负责卡片类任务，`PRINT_FOOD_TICKET` 走 ESC/POS 小票适配器。

## 日常使用（推荐）

双击 `打印机服务.bat`，按菜单操作：

| 编号 | 功能 |
| --- | --- |
| 1 | 启动打印服务 |
| 2 | 停止打印服务 |
| 3 | 查看运行状态、打印机状态、最近任务 |
| 4 | 查看日志 |
| 5 | 重启 |
| 6 | 设置开机自启 |
| 7 | 取消开机自启 |
| 8 | 编辑配置文件 |

打印机名、后端地址、设备令牌在 `printer-service.config.json` 里修改。`printerName` 必须和 `Get-Printer` 显示的名称完全一致；不确定时按 `1`，脚本会列出本机打印机并让你选择。

无线打印机接入、开机自启和演示部署步骤见 [演示部署与运行手册](../docs/demo-deployment.md)。

## 手动调试

```powershell
$env:WENQUAN_API_BASE="http://127.0.0.1:8000/api/v1"
$env:WENQUAN_DEVICE_TOKEN="dev-device-service-change-me"
$env:WENQUAN_WORKER_ID="windows-frontdesk-01"
$env:WENQUAN_READER_ID="mock-reader"
$env:WENQUAN_MOCK_RESULT="SUCCEEDED" # SUCCEEDED / FAILED / UNKNOWN
$env:WENQUAN_RESULT_JOURNAL=".\pending-device-result.json"
$env:WENQUAN_PRINTER_NAME="DL-58P"   # Windows 打印队列名，Get-Printer 可查
$env:WENQUAN_PRINTER_ENCODING="gbk"  # 得力 58mm 热敏机中文默认 GBK
$env:WENQUAN_TASK_TYPES="PRINT_FOOD_TICKET" # 可选，只领取小票任务
.venv\Scripts\python.exe -m wenquan_device_service.main
```

## 58mm 小票打印机

- 打印链路：支付成功 → 后端创建 `PRINT_FOOD_TICKET` 任务 → 本服务轮询领取 → ESC/POS（GBK）→ Windows RAW 打印到队列。
- 打印机需先在 Windows 安装驱动并出现打印队列（`Get-Printer` 能看到队列名），队列名填入 `WENQUAN_PRINTER_NAME`。
- 未接打印机时可设置 `WENQUAN_PRINT_PREVIEW_DIR=".\print-preview"`：每次任务写出 `.txt` 预览和 `.bin` 原始 ESC/POS 字节，便于验证链路。
- 58mm 纸宽 32 个半角字符/16 个汉字；机型无切刀，打印完走纸 4 行后手动撕纸。
- 打印失败记为 `FAILED`，不会自动重打；门店可用后台补打接口重新入队。

## 安全与未知结果

- `UNKNOWN` 或超时不会自动重试设备命令，后端任务、实体权限和柜位预占都不会被自动释放。
- 已完成设备动作但后端回传失败时，结果写入 `WENQUAN_RESULT_JOURNAL`，后续轮询周期重试同一唯一任务号。
- 适配器接口位于 `wenquan_device_service/worker.py` 的 `DeviceAdapter`。真实 Windows SDK 适配器必须在取得厂商 DLL、位数、ABI、驱动、许可和样机后实现。
- 本文不虚构 DLL 名、函数签名、端口、卡片扇区或密钥结构。

## 测试

```powershell
.venv\Scripts\python.exe -m pytest -q
```

## 待样机验证

同一张实体手牌能否同时持有柜锁与私汤锁权限、授权有效期、加钟是否需重新写卡、挂失撤销、清卡、断外网开锁和回传能力。模拟成功不能替代真实设备联调。
