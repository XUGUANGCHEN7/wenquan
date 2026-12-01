# 点餐小票自动打印：完整实现说明

> 文档版本：1.0  
> 编写日期：2026-11-30  
> 涉及代码：`backend/`、`device_service/`、`frontend_2/`（点餐小程序）  
> 结论：小程序下单并支付成功后，前台 Windows 电脑上的 `device_service` 会自动领取打印任务，通过 Windows 打印队列驱动得力 DL-58P 打印 58mm 取餐小票。

## 1. 最终效果

1. 顾客在点餐小程序选菜、下单。
2. 顾客点“支付”。开发环境使用 Mock 微信支付，会自动确认成功。
3. 后端在处理“支付成功”时，自动生成一条 `PRINT_FOOD_TICKET` 设备任务。
4. 前台 Windows 电脑上的设备服务轮询到任务，把小票内容编码成 ESC/POS 指令，发送到 Windows 打印队列 `DL-58`。
5. 热敏打印机打出小票，内容包括：取餐号、商家、取餐位置、下单时间、订单号、菜品与金额、合计、餐具份数。

实测小票预览：[20261130-104812-DT20261130024812D93F40043D98.txt](file:///f:/demo1/device_service/print-preview/20261130-104812-DT20261130024812D93F40043D98.txt)（Q0003，合计 ￥92.00）。

## 2. 为什么必须要有 device_service

这是整件事最关键的设计点：

| 方案 | 是否可行 | 原因 |
|---|---|---|
| 小程序直接连打印机 | ❌ | 微信小程序运行在沙箱里，不能访问本机 USB、串口、Windows 打印队列或 DLL |
| 后端服务器直接打印 | ❌ | 后端部署在服务器上，无法访问前台电脑插着的 USB 打印机 |
| 前台电脑装一个本地服务 | ✅ | 本地服务可以调用 Windows 打印接口，又能通过 HTTPS 主动访问后端 |

所以采用了“**云端下发任务、本地主动领取**”的模式：

- 后端只负责生成打印任务，不关心打印机型号。
- `device_service` 是运行在前台 Windows 电脑上的 Python 小程序，只主动向后台发请求，园区内网不需要对外开放端口。
- 即使打印服务临时断网，任务也会留在数据库里，恢复后继续领取。

## 3. 总体架构与数据流

```mermaid
flowchart LR
    U[顾客] -->|选菜下单/支付| MP[点餐小程序 frontend_2]
    MP -->|HTTPS /api/v1| API[FastAPI 后端]
    API -->|支付成功钩子| SVC[DiningService.mark_paid]
    SVC -->|创建任务| DB[(device_tasks 表)]
    DS[Windows device_service] -->|POST /devices/tasks/poll| API
    API -->|返回 PENDING 任务| DS
    DS -->|ESC/POS + Windows RAW| SP[Windows 打印队列 DL-58]
    SP --> PRT[得力 DL-58P 热敏打印机]
    DS -->|claim / start / result| API
```

任务状态流转：

```text
PENDING → CLAIMED → RUNNING → SUCCEEDED
                            ↘ FAILED
                            ↘ UNKNOWN（结果不确定，不自动重打）
```

## 4. 后端到底改了什么

后端没有新增数据库迁移，复用了已有的 `device_tasks` 表，只改了 4 个文件、加了 2 组测试。

### 4.1 支付成功时创建打印任务

文件：[dining/service.py](file:///f:/demo1/backend/app/modules/dining/service.py#L93-L158)

新增了两个方法：

| 方法 | 作用 |
|---|---|
| `ticket_payload(session, order, food)` | 组装小票需要的数据 |
| `queue_print_task(session, order, food, idempotency_key=...)` | 调用设备任务服务，创建 `PRINT_FOOD_TICKET` 任务 |

并在 `mark_paid()` 把订单置为 `QUEUED` 之后调用 `queue_print_task()`。

为什么挂在 `mark_paid()` 上：所有支付方式（Mock 微信、余额支付）最终都会经过 `PaymentService._dispatch()` → `DiningService.mark_paid()`，所以只改这一处就能覆盖所有支付入口。

任务的关键字段：

| 字段 | 值 | 说明 |
|---|---|---|
| `task_type` | `PRINT_FOOD_TICKET` | 打印点餐小票 |
| `idempotency_key` | `print-food-{order_no}` | 同一个订单只创建一次，重复支付回调不会重复出票 |
| `operator` | `system:dining` | 标记为系统自动创建 |
| `room_id` | 私汤房订单的房间 ID | 公共餐厅订单为空 |
| `payload` | 见下方 JSON | 小票的全部内容 |

`payload` 示例（实际测试订单）：

```json
{
  "pickup_no": "Q0003",
  "order_no": "FD2026113002481285DBE221020F",
  "merchant_name": "山泉食坊",
  "dining_scene": "PUBLIC_RESTAURANT",
  "location": "公共餐厅 · 到店取餐",
  "utensils": null,
  "created_at": "2026-11-30 10:48",
  "amount_cents": 9200,
  "items": [
    {"name": "暖汤荞麦面", "quantity": 2, "unit_price_cents": 3800},
    {"name": "桂花乌龙", "quantity": 1, "unit_price_cents": 1600}
  ]
}
```

注意：时间在后端就转成了 `Asia/Shanghai`（UTC+8），打印机端不依赖电脑时区。

### 4.2 新增“补打”接口

文件：[dining/operations.py](file:///f:/demo1/backend/app/modules/dining/operations.py#L34-L46)

```http
POST /api/v1/operations/dining/orders/{food_order_id}/print
Authorization: Bearer <商家/前台/管理员 token>
```

- 权限：`MERCHANT`、`FRONTDESK`、`ADMIN` 三种角色。
- 只允许已支付订单（`QUEUED / ACCEPTED / PREPARING / DELIVERED`），否则返回 `409 FOOD_ORDER_NOT_PAID`。
- 每次补打都会生成一条新任务，幂等键为 `reprint-food-{order_no}-{随机串}`，所以可以反复补打。
- 返回：`{"task_id": "...", "task_no": "...", "status": "PENDING"}`。

这是本次唯一新增的对外业务接口。**没有**新增“支付后打印”的专用接口——打印是支付成功后的服务端副作用，小程序不需要额外调用。

### 4.3 设备轮询支持按任务类型过滤

文件：[devices/service.py](file:///f:/demo1/backend/app/modules/devices/service.py#L22-L30)、[devices/router.py](file:///f:/demo1/backend/app/modules/devices/router.py#L16-L19)

`POST /api/v1/devices/tasks/poll` 的请求体新增了一个可选字段：

```json
{
  "worker_id": "windows-frontdesk-01",
  "reader_id": "dl58-printer",
  "task_types": ["PRINT_FOOD_TICKET"]
}
```

`DeviceService.poll()` 会在 `task_types` 存在时增加 `WHERE task_type IN (...)` 条件。

作用：这台电脑以后可能还要处理发卡、清卡、加钟等任务；打印服务只领取 `PRINT_FOOD_TICKET`，不会把别人的任务抢走。不传 `task_types` 时行为与原来完全一致（兼容旧客户端）。

### 4.4 涉及的既有接口（本次未改，但链路要用）

| 接口 | 代码位置 | 作用 |
|---|---|---|
| `POST /api/v1/dining/orders` | [dining/router.py](file:///f:/demo1/backend/app/modules/dining/router.py#L99-L108) | 创建点餐订单 |
| `POST /api/v1/orders/{order_no}/payments` | [orders/router.py](file:///f:/demo1/backend/app/modules/orders/router.py#L93-L105) | 创建支付单 |
| `POST /api/v1/payments/{payment_no}/mock-confirm` | [payments/router.py](file:///f:/demo1/backend/app/modules/payments/router.py#L14-L28) | 开发环境模拟支付成功（仅非生产 + Mock 支付时可用） |
| `GET /api/v1/dining/orders/{order_no}` | [dining/router.py](file:///f:/demo1/backend/app/modules/dining/router.py#L111-L118) | 查询订单履约状态 |

## 5. 小程序端是怎么连上的

**小程序端没有改代码。** 它原来就有一条完整的“下单 → 支付”链路，打印只是后端在支付成功时多做了一件事。

调用顺序（点餐小程序）：

```mermaid
sequenceDiagram
    participant P as 结算页 checkout
    participant A as utils/api.js payOrder
    participant B as FastAPI
    participant D as device_tasks
    participant W as device_service
    participant R as DL-58P

    P->>B: POST /dining/orders
    B-->>P: order_no + pickup_no
    P->>A: payOrder(order_no, "WECHAT")
    A->>B: POST /orders/{order_no}/payments
    B-->>A: payment_no
    A->>B: POST /payments/{payment_no}/mock-confirm
    B->>B: PaymentService._dispatch → DiningService.mark_paid
    B->>D: 创建 PRINT_FOOD_TICKET（幂等）
    B-->>P: 订单状态 QUEUED
    W->>B: POST /devices/tasks/poll (task_types=PRINT_FOOD_TICKET)
    B-->>W: 任务 payload
    W->>R: Windows RAW / ESC/POS
    W->>B: claim → start → result=SUCCEEDED
```

具体代码位置：

- 结算页创建订单、调用支付：[checkout/index.vue](file:///f:/demo1/frontend_2/src/pages/checkout/index.vue#L165-L193)
- `payOrder()` 内部先创建支付单，再调用 Mock 确认：[api.js](file:///f:/demo1/frontend_2/src/utils/api.js#L43-L53)
- 小程序 API 地址：开发者工具用 `http://127.0.0.1:8000/api/v1`，真机用局域网 IP，见 [config.js](file:///f:/demo1/frontend_2/src/config.js)

也就是说，前后端之间仍然是普通的 HTTP JSON 调用；打印是后端内部的异步任务，不阻塞小程序支付结果。

## 6. device_service 是什么

`device_service/` 是一个运行在前台 Windows 电脑上的 Python 常驻程序。它最初是为了 NFC 读写器、柜锁等设备准备的，本次给它增加了小票打印机适配器。

### 6.1 代码组成

| 文件 | 作用 |
|---|---|
| [main.py](file:///f:/demo1/device_service/wenquan_device_service/main.py) | 读取环境变量、组装适配器、循环执行任务 |
| [client.py](file:///f:/demo1/device_service/wenquan_device_service/client.py) | 用 `httpx` 调后端 poll/claim/start/result |
| [worker.py](file:///f:/demo1/device_service/wenquan_device_service/worker.py) | 任务生命周期、失败分类、结果补报日志 |
| [printer.py](file:///f:/demo1/device_service/wenquan_device_service/printer.py) | **本次新增**：小票排版、GBK 编码、ESC/POS、Windows RAW 打印 |
| [tests/test_printer.py](file:///f:/demo1/device_service/tests/test_printer.py) | **本次新增**：排版宽度、编码、预览、适配器分派测试 |

### 6.2 一次任务的处理过程

`TaskWorker.process_once()`：

1. `poll()`：向后端要一条 `PENDING` 任务。
2. `claim()`：把任务标记为 `CLAIMED`，绑定 `worker_id`。
3. `start()`：标记 `RUNNING`。
4. `adapter.execute(task)`：真正干活（打印）。
5. `report()`：上报 `SUCCEEDED / FAILED / UNKNOWN`。
6. 如果上报时后端断网，结果会写入 `pending-device-result.json`，下次启动先补报，避免“实际打了但系统不知道”。

失败分类：

- `DeviceFailure`：确定没打出来（例如打印机打不开），报 `FAILED`。
- `DeviceUncertain`：可能已经打了一半（例如写到一半出错），报 `UNKNOWN`。
- 两种情况都**不会自动重打**，避免重复出票；需要人工判断后使用补打接口。

### 6.3 适配器怎么分派

`main.py` 里：

- 配置了打印机或预览目录时：`CompositeAdapter({"PRINT_FOOD_TICKET": PrinterAdapter(...)}, default=MockAdapter(...))`。
- 其他任务（发卡、清卡、加钟）仍走原来的 `MockAdapter`。
- 没配置打印机时：整体仍使用 `MockAdapter`，不影响原有联调。

`CompositeAdapter` 按任务的 `task_type` 选择适配器，见 [worker.py](file:///f:/demo1/device_service/wenquan_device_service/worker.py#L43-L54)。

### 6.4 小票是怎么排版的

`printer.py` 做了这些事：

1. 把 `payload` 排成 58mm 纸的 32 列文本：
   - 汉字算 2 列，英文/数字算 1 列；
   - 取餐号用加粗 + 倍宽倍高；
   - 菜品名太长会自动换行；
   - 订单号太长时第二行缩进对齐（不会再出现单独一个字符掉行）。
2. 编码为 **GBK**（得力 58mm 热敏机的中文编码），生僻字用 `?` 替换。
3. 加入 ESC/POS 指令：
   - `ESC @` 初始化；
   - 对齐、加粗、倍宽倍高；
   - 打印完走纸 4 行（`ESC d 4`），因为 DL-58P 没有切刀，需要手动撕纸。
4. 通过 `pywin32` 的 `win32print` 发送到 Windows 队列：
   - `OpenPrinter("DL-58")`
   - `StartDocPrinter(..., "RAW")`
   - `WritePrinter(data)`
   - `EndDocPrinter`

小票排版效果（Q0003）：

```text
           温泉度假区
          点餐取餐凭证
--------------------------------
             Q0003
            取 餐 号
--------------------------------
商家：山泉食坊
位置：公共餐厅 · 到店取餐
时间：2026-11-30 10:48
单号：FD2026113002481285DBE22102
      0F
--------------------------------
暖汤荞麦面 x2            ￥76.00
桂花乌龙 x1              ￥16.00
--------------------------------
合计：￥92.00
--------------------------------
         请凭取餐号取餐
          祝您用餐愉快
```

## 7. 打印机与驱动（本次实际安装的）

### 7.1 设备信息

| 项目 | 值 |
|---|---|
| 打印机型号 | 得力 DL-58P（58mm 热敏，USB） |
| Windows 队列名 | `DL-58` |
| 驱动名称 | `DL-58 Driver` |
| 端口 | `USB001` |
| 打印宽度 | 58mm 纸，32 个半角字符 / 16 个汉字 |
| 切刀 | 无，打印后走纸 4 行，手动撕纸 |

刚插上 USB 时，Windows 只在设备管理器里显示 `USB Printing Support` / `DL-58 DL58`，**没有打印队列**，所以无法打印。必须安装得力官方驱动，Windows 才会出现名为 `DL-58` 的打印机。

（之前截图里的 `LIGHTSPEED Receiver` 是罗技无线鼠标/键盘接收器，不是打印机。）

### 7.2 驱动下载地址

得力官网下载中心（票据打印机驱动：DL-58P、DL-58YW、DL-58PW）：

- 下载页：<https://www.nbdeli.com/services/download/37.html>
- 驱动包直链（RAR）：<https://www.nbdeli.com/bocupload/2026/06/01/17802972572138kkr4e.rar>

驱动包解压后是一个安装程序：`SPPrinterSetup.exe`（约 1.5MB，窗口标题“得力票据打印机驱动安装”）。

本机已经下载到：

`C:\Users\lenovo\Downloads\DL58P_driver\SPPrinterSetup.exe`

### 7.3 安装步骤（本机已按此完成）

1. 打印机插 USB、开机。
2. 解压驱动包，右键 `SPPrinterSetup.exe` → **以管理员身份运行**。
3. 在 UAC 弹窗点“是”。
4. 按向导安装完成。
5. 打开“设置 → 蓝牙和其他设备 → 打印机和扫描仪”，确认出现 `DL-58`。
6. 在 PowerShell 执行 `Get-Printer`，应看到：

   ```text
   Name    DriverName      PortName
   DL-58   DL-58 Driver    USB001
   ```

安装过程中遇到过一个坑：当时 **C 盘只剩 0 字节**，驱动安装程序无法释放临时文件，安装会失败或没有反应。清理 C 盘空间（例如清空回收站、把大文件移到 F 盘）后重新安装即可。

### 7.4 打印机就绪检查

```powershell
Get-Printer -Name "DL-58" | Select-Object Name,PrinterStatus
# PrinterStatus 应为 Normal
Get-PrintJob -PrinterName "DL-58"
# 打印过程中能看到任务，打印完成后列表为空
```

## 8. 如何启动和运行

### 8.1 启动后端（8000 端口）

```powershell
cd f:\demo1\backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

开发数据库：`backend/wenquan.sqlite3`（已重建并自动种子）。

### 8.2 启动设备服务（接真实打印机）

在 `f:\demo1\device_service` 下：

```powershell
$env:WENQUAN_API_BASE="http://127.0.0.1:8000/api/v1"
$env:WENQUAN_DEVICE_TOKEN="dev-device-service-change-me"
$env:WENQUAN_WORKER_ID="windows-frontdesk-01"
$env:WENQUAN_READER_ID="dl58-printer"
$env:WENQUAN_PRINTER_NAME="DL-58"
$env:WENQUAN_PRINTER_ENCODING="gbk"
$env:WENQUAN_TASK_TYPES="PRINT_FOOD_TICKET"
$env:WENQUAN_POLL_SECONDS="1"
.\.venv\Scripts\python.exe -m wenquan_device_service.main
```

环境变量说明：

| 变量 | 必填 | 说明 |
|---|---|---|
| `WENQUAN_API_BASE` | 是 | 后端 API 根地址 |
| `WENQUAN_DEVICE_TOKEN` | 是 | 设备角色 Token，生产必须更换 |
| `WENQUAN_WORKER_ID` | 是 | 本机工作器标识，写进任务记录 |
| `WENQUAN_READER_ID` | 是 | 读卡器/打印机标识，便于排查 |
| `WENQUAN_PRINTER_NAME` | 接真实打印机时必填 | Windows 队列名，必须和 `Get-Printer` 完全一致 |
| `WENQUAN_PRINTER_ENCODING` | 否 | 默认 `gbk` |
| `WENQUAN_PRINT_PREVIEW_DIR` | 否 | 预览模式：把每张票写成 `.txt` 和 `.bin`，不打印 |
| `WENQUAN_TASK_TYPES` | 否 | 只领取指定任务类型，逗号分隔；打印服务建议 `PRINT_FOOD_TICKET` |
| `WENQUAN_POLL_SECONDS` | 否 | 空闲轮询间隔，默认 2 秒 |
| `WENQUAN_RESULT_JOURNAL` | 否 | 结果补报日志文件 |
| `WENQUAN_MOCK_RESULT` | 否 | Mock 适配器返回结果，仅联调用 |

### 8.3 没接打印机时怎么验证

只配置 `WENQUAN_PRINT_PREVIEW_DIR`（不配置 `WENQUAN_PRINTER_NAME`），下单支付后会生成：

```text
f:\demo1\device_service\print-preview\
  20261130-104812-DT....txt   ← 人眼可读的小票
  20261130-104812-DT....bin   ← 原始 ESC/POS 字节
```

用预览模式可以先把“支付 → 任务 → 排版”整条链路验证通，再接实体打印机。

## 9. 实测记录

| 步骤 | 结果 |
|---|---|
| 后端健康 | 正常，`/api/v1` 可用 |
| 140 个后端测试 | 全部通过（2 个 MySQL 并发测试跳过） |
| device_service 测试 | 12 个全部通过 |
| 创建测试订单 | `FD2026113002481285DBE221020F`，取餐号 `Q0003`，合计 ￥92.00 |
| Mock 支付确认 | `SUCCESS`，订单 `QUEUED` |
| 自动创建打印任务 | `DT20261130024812D93F40043D98` |
| 设备服务领取并打印 | `SUCCEEDED`，打印机 `DL-58` |
| 小票文件 | `.txt` + `.bin` 均生成 |

## 10. 日常操作、补打与排障

### 10.1 正常使用

顾客小程序下单 → 支付成功 → 自动出小票。前台不需要点任何按钮。

### 10.2 补打

后台（商家/前台/管理员）调用：

```http
POST /api/v1/operations/dining/orders/{food_order_id}/print
Authorization: Bearer <token>
```

或者在小程序订单详情拿到 `food_order_id` 后交给前台操作。补打会重新排队，不会影响订单状态。

### 10.3 常见问题

| 现象 | 可能原因 | 处理 |
|---|---|---|
| 支付成功但完全不出纸 | 设备服务没启动 / 打印机队列名不对 | 看设备服务日志是否在 poll；`Get-Printer` 核对 `WENQUAN_PRINTER_NAME` |
| 任务一直是 `PENDING` | 设备服务未运行，或 `WENQUAN_TASK_TYPES` 不包含 `PRINT_FOOD_TICKET` | 重启设备服务并检查环境变量 |
| 任务 `FAILED`，错误含 `cannot open printer` | 队列名错误 / 打印机被删除 / 脱机 | 修正队列名，重新补打 |
| 出纸空白 | 热敏纸装反、纸卷用完、打印机未就绪 | 检查纸卷和盖板，`PrinterStatus` 应为 `Normal` |
| 中文乱码 | 打印机不支持 GBK 或编码配置错误 | 保持 `WENQUAN_PRINTER_ENCODING=gbk`；仍乱码需确认机型指令集 |
| 只打出半张 | 打印中途断纸/断电 | 任务会记 `UNKNOWN`，不会自动重打；处理后在后台补打 |
| 电脑重启后不打印 | 后端和设备服务都没启动 | 先启动后端，再启动设备服务 |
| 装驱动没反应 | C 盘空间不足或未以管理员运行 | 清理磁盘，右键“以管理员身份运行” |

### 10.4 当前边界

- 所有商家的点餐小票都打到同一台打印机，尚未实现“按商家分打印机”。
- 打印失败不会自动重试，必须人工补打。
- 生产环境需要把 Mock 支付替换成真实微信支付，并把设备 Token 换成正式密钥。
- 小票不含二维码/图片，只有文本和 ESC/POS 样式。

## 11. 本次改动文件清单

后端：

- [dining/service.py](file:///f:/demo1/backend/app/modules/dining/service.py)：小票 payload、创建打印任务、支付成功钩子
- [dining/operations.py](file:///f:/demo1/backend/app/modules/dining/operations.py)：补打接口
- [devices/service.py](file:///f:/demo1/backend/app/modules/devices/service.py)：轮询按 `task_type` 过滤
- [devices/router.py](file:///f:/demo1/backend/app/modules/devices/router.py)：poll 请求新增可选 `task_types`
- [test_dining.py](file:///f:/demo1/backend/tests/test_dining.py)、[test_devices.py](file:///f:/demo1/backend/tests/test_devices.py)：打印任务与过滤测试

设备服务：

- [printer.py](file:///f:/demo1/device_service/wenquan_device_service/printer.py)：新增小票适配器
- [worker.py](file:///f:/demo1/device_service/wenquan_device_service/worker.py)：`CompositeAdapter`
- [client.py](file:///f:/demo1/device_service/wenquan_device_service/client.py)：poll 携带任务类型
- [main.py](file:///f:/demo1/device_service/wenquan_device_service/main.py)：打印机环境变量与装配
- [pyproject.toml](file:///f:/demo1/device_service/pyproject.toml)：增加 Windows 依赖 `pywin32`
- [README.md](file:///f:/demo1/device_service/README.md)：运行说明
- [tests/test_printer.py](file:///f:/demo1/device_service/tests/test_printer.py)：排版、编码、预览、分派测试

小程序：**无代码改动**，原有下单/支付链路直接生效。
