# 一期演示部署与运行手册

> 适用场景：把当前仓库部署到师兄的 Windows 电脑，完成“私汤房间小程序点餐 → 前台 Web → 小票打印”的一期演示。
>
> 一期范围：**1 台小票打印机**；公共区域点餐走线下；公共浴池、多商家多打印机后续再做。

## 1. 演示包含什么

| 模块 | 目录 | 默认地址 |
| --- | --- | --- |
| 后端 API | `backend/` | http://127.0.0.1:8000/api/v1 |
| 运营 Web | `frontend_web/` | http://localhost:5173 |
| 会员/票务小程序 | `frontend_1/` | 微信开发者工具导入 |
| 私汤点餐小程序 | `frontend_2/` | 微信开发者工具导入 |
| 打印服务 | `device_service/` | 后台进程，无端口 |

后端默认使用 **SQLite**（`backend/wenquan.sqlite3`），不需要安装 MySQL、不需要 Docker。开发环境首次启动会自动建表并写入演示数据。

## 2. 电脑环境要求

| 软件 | 版本 | 说明 |
| --- | --- | --- |
| Windows | 10/11 64 位 | 打印服务只在 Windows 上运行 |
| Python | 3.12 | 安装时勾选 `Add Python to PATH` |
| uv | 0.11+ | 安装：`powershell -c "irm https://astral.sh/uv/install.ps1 | iex"` |
| Node.js | 20 或 24 | npm 会一起安装 |
| 微信开发者工具 | 最新稳定版 | 运行两个小程序 |
| 打印机驱动 | 厂家提供 | 打印机出现在“设置 → 打印机和扫描仪”里 |

本机已验证版本：Python 3.12.7、Node.js 24.14.1、npm 11.11.0、uv 0.11.16。

## 3. 第一次部署（师兄的电脑）

### 3.1 拉代码

```powershell
git clone https://github.com/XUGUANGCHEN7/wenquan.git
cd wenquan
```

### 3.2 一键安装（推荐）

双击根目录的 **`安装环境.bat`**。它会：

1. 检查 Python / Node / uv
2. 创建 `backend/.venv` 和 `device_service/.venv`
3. 安装后端、打印服务依赖
4. 安装 `frontend_web`、`frontend_1`、`frontend_2` 的 npm 依赖
5. 生成 `backend/.env` 和 `frontend_web/.env`

国内网络如果下载慢，先执行：

```powershell
$env:UV_DEFAULT_INDEX="https://pypi.tuna.tsinghua.edu.cn/simple"
$env:npm_config_registry="https://registry.npmmirror.com"
```

然后再双击 `安装环境.bat`。

### 3.3 手动安装（如果用 IDE）

后端：

```powershell
cd backend
copy .env.example .env
uv sync --extra dev
```

打印服务：

```powershell
cd device_service
uv sync --extra dev
```

运营 Web：

```powershell
cd frontend_web
copy .env.example .env
npm install
```

两个小程序：

```powershell
cd frontend_1
npm install

cd ..\frontend_2
npm install
```

> 不要使用仓库根目录的 `.env.example` 作为演示配置，它是 MySQL/生产参考。演示请用 `backend/.env.example`。

## 4. 启动方式

### 4.1 一键启动（推荐）

双击根目录 **`启动演示.bat`**，会打开：

- 后端窗口：`uvicorn app.main:app --reload --port 8000`
- 前端窗口：`npm run dev`（http://localhost:5173）
- 打印服务：后台启动
- 浏览器：自动打开运营 Web

关闭对应的黑色窗口即可停止后端/前端。打印服务用 `device_service/打印机服务.bat` 停止。

### 4.2 用 IDE / 终端手动启动

后端（工作目录必须是 `backend`）：

```powershell
cd backend
.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --reload --port 8000
```

- IDE 解释器选：`<仓库路径>\backend\.venv\Scripts\python.exe`
- 模块名：`uvicorn`
- 参数：`app.main:app --host 0.0.0.0 --reload --port 8000`
- 工作目录：`<仓库路径>\backend`

前端（工作目录 `frontend_web`）：

```powershell
cd frontend_web
npm run dev
```

打开 http://localhost:5173。

### 4.3 验证启动是否成功

启动服务后，在项目根目录运行 `.\一键冒烟测试.bat --live`。它会检查后端、票价读取、Web 首页和登录跨域配置。完整的隔离业务检查和人工验收见[冒烟测试说明](smoke.md)。

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health
```

应返回 `status: ok`。

```powershell
Invoke-WebRequest http://127.0.0.1:5173 -UseBasicParsing | Select-Object StatusCode
```

应返回 `200`。

开发登录令牌（仅 `APP_ENV=development` 生效）：

| 角色 | Token |
| --- | --- |
| 前台 | `dev-frontdesk` |
| 商家 | `dev-merchant` |
| 财务 | `dev-finance` |
| 管理员 | `dev-admin` |
| 设备服务 | `dev-device-service-change-me` |

运营 Web 打开后选择角色即可进入，不需要真实账号。

## 5. 打印机配置

### 5.1 配置文件

打印服务首次运行前，先确认 Windows 里能看到打印机：

```powershell
Get-Printer | Select-Object Name, PrinterStatus
```

然后编辑 `device_service/printer-service.config.json`：

```json
{
  "backendBase": "http://127.0.0.1:8000/api/v1",
  "deviceToken": "dev-device-service-change-me",
  "workerId": "windows-frontdesk-01",
  "readerId": "mock-reader",
  "mockResult": "SUCCEEDED",
  "printerName": "DL-58",
  "encoding": "gbk",
  "taskTypes": "PRINT_FOOD_TICKET"
}
```

- `printerName` 必须和 `Get-Printer` 里的名称完全一致
- `backendBase` 如果后端在另一台电脑，改成那台电脑的局域网地址
- `workerId` 每台打印电脑保持唯一
- 不确定打印机名时，直接双击 `打印机服务.bat` → 按 `1`，脚本会列出本机打印机并让你选择，选择后自动写回配置

### 5.2 USB 打印机

1. 安装厂家驱动
2. 在“设置 → 打印机和扫描仪”确认打印机名称
3. 把名称填入 `printerName`
4. `打印机服务.bat` → `3` 查看状态，应显示“打印机：Normal”

### 5.3 无线（WiFi）打印机

多数小票打印机只支持 **2.4GHz WiFi**，不支持 5GHz。步骤：

1. 用厂家说明书/配网工具把打印机连到店里 WiFi，打印机和电脑必须在同一局域网
2. 打印自检页，记下打印机 IP
3. 建议在路由器里给打印机绑定固定 IP（DHCP 保留），避免断电后 IP 变化
4. Windows：设置 → 蓝牙和其他设备 → 打印机和扫描仪 → 添加设备 → 手动添加 → 使用 IP 地址添加 → 输入打印机 IP，端口选 `9100`（Raw），安装对应驱动
5. `Get-Printer` 确认名称，填入 `printerName`
6. 如果路由器开了“AP 隔离/访客网络”，电脑会连不上打印机，需要关闭

> 无线打印机不需要换掉现有 USB 打印机；USB 打印机也可以加一个 USB 打印服务器接入局域网。

### 5.4 打印服务日常操作

双击 `device_service/打印机服务.bat`：

| 编号 | 功能 |
| --- | --- |
| 1 | 启动打印服务 |
| 2 | 停止打印服务 |
| 3 | 查看运行状态、打印机状态、最近任务 |
| 4 | 查看日志 |
| 5 | 重启 |
| 6 | 设置开机自启（推荐交付时打开） |
| 7 | 取消开机自启 |
| 8 | 编辑配置文件 |

设置开机自启后，前台电脑登录 Windows 会自动在后台启动打印服务，不需要人工双击。

## 6. 两个小程序

### 6.1 导入微信开发者工具

先编译（开发模式会持续监听）：

```powershell
cd frontend_1
npm run dev:mp-weixin
```

```powershell
cd frontend_2
npm run dev:mp-weixin
```

然后在微信开发者工具中导入：

- 会员/票务：`frontend_1/dist/dev/mp-weixin`
- 私汤点餐：`frontend_2/dist/dev/mp-weixin`

演示前建议改用稳定构建：

```powershell
npm run build:mp-weixin
```

导入 `dist/build/mp-weixin`。

### 6.2 AppID 与真机调试

- `frontend_1/src/manifest.json`：会员端 AppID（当前配置为 `wx719408223b13f82a`）
- `frontend_2/src/manifest.json`：点餐端 AppID，必须与会员端不同（当前是占位符，真机前替换）

真机调试要求：

1. 手机和电脑在同一 WiFi
2. `frontend_1/src/config.js`、`frontend_2/src/config.js` 里的 `lanApiBase` 改成电脑当前局域网 IP，例如 `http://192.168.1.20:8000/api/v1`
3. Windows 防火墙放行 8000 端口（专用网络）
4. 开发者工具勾选“不校验合法域名、web-view（业务域名）、TLS 版本以及 HTTPS 证书”
5. 电脑 IP 变化后，两个 `config.js` 都要同步修改

### 6.3 微信登录说明

- 开发阶段可在小程序里使用开发预览登录
- 真实微信快捷登录需要：小程序已认证、配置 AppID/AppSecret、开通“手机号快速验证”权限
- 未满足条件时，`getPhoneNumber` 会报 `jsapi has no permission`，这是微信侧权限问题，不是代码问题

## 7. 演示流程（建议按这个顺序）

1. 双击 `启动演示.bat`
2. 打开 http://localhost:5173，选择“前台”或“管理员”进入
3. 打开点餐小程序，选择房间（如 `ROOM-01`），选商家和商品，提交订单
4. 支付选择“微信支付”；当前 `PAYMENT_PROVIDER=mock`，会走模拟支付并直接成功
5. 观察打印服务：`打印机服务.bat` → `3`，最近任务应出现 `PRINT_FOOD_TICKET`，状态 `SUCCEEDED`
6. 打印机输出小票：取餐号、商家、房间、菜品、金额
7. 运营 Web 查看订单、核销记录、柜位等

## 8. 交付前检查清单

- [ ] `Invoke-RestMethod http://127.0.0.1:8000/api/v1/health` 返回 `ok`
- [ ] http://localhost:5173 能打开并登录
- [ ] `Get-Printer` 能看到打印机
- [ ] `打印机服务.bat` → `3`：打印服务运行中、后端正常、打印机正常
- [ ] 小程序能下单，模拟支付成功
- [ ] 打印任务状态 `SUCCEEDED`，实体小票内容正确
- [ ] `打印机服务.bat` → `6` 已设置开机自启
- [ ] 重启电脑后，后端/前端能按文档启动，打印服务自动运行
- [ ] `backend/.env` 没有提交到 Git，AppSecret 没有截图外传

## 9. 常见问题

### `npm run dev` 启动失败

- 确认 Node.js 版本 ≥ 18（推荐 20/24）
- 删除 `node_modules` 后重新 `npm install`
- 5173 端口被占用：`netstat -ano | findstr :5173`，结束对应进程
- 依赖下载慢：设置 `npm_config_registry=https://registry.npmmirror.com`

### 数据库结构过期或需要重置

旧电脑上的 `backend/wenquan.sqlite3` 可能是旧版本结构（启动报 `no such column`），或演示数据需要清空。演示环境直接重建即可（会清空本地订单，演示数据会重新生成）：

```powershell
# 先停止后端
Rename-Item backend\wenquan.sqlite3 "wenquan.sqlite3.bak-$(Get-Date -Format yyyyMMdd-HHmmss)"
# 重新启动后端
```

全新电脑第一次部署不会遇到这个问题。

### 后端启动失败

- `ModuleNotFoundError: No module named 'app'`：工作目录不对，必须 `cd backend`
- 解释器不对：使用 `backend\.venv\Scripts\python.exe`，不要用系统 Python
- `No module named 'cryptography'`：在 `backend` 下执行 `uv sync --extra dev`
- 8000 端口被占用：`netstat -ano | findstr :8000`

### 打印服务显示“未运行”

- 双击 `打印机服务.bat` → `1`
- 如果提示找不到 Python，说明 `device_service/.venv` 不存在，重新运行 `安装环境.bat`
- 看 `4` 日志；错误日志在 `device_service/printer-service-error.log`

### 打印机不打印

1. 后端是否启动
2. `打印机服务.bat` → `3`：打印服务是否运行、打印机是否 Normal
3. 运营 Web 查看任务状态：`PENDING` 说明没被领取，`FAILED` 看 `raw_error`
4. 打印机是否离线、缺纸、盖子没关
5. Windows 打印队列里是否有卡住的任务
6. 打印任务失败不会自动重打，可在后台补打接口重新入队

### 小程序请求失败

- 手机和电脑是否同一 WiFi
- `config.js` 的 `lanApiBase` 是否是电脑当前 IP
- 后端是否用 `--host 0.0.0.0` 启动
- Windows 防火墙是否放行 8000
- 开发者工具是否勾选“不校验合法域名”

## 10. 安全提醒

- `backend/.env` 含 AppSecret/支付密钥，已被 `.gitignore` 忽略，不要提交、不要截图外传
- 开发令牌只用于演示，生产必须替换
- 微信支付目前是 `mock`；真实支付需要商户号、APIv3 密钥、证书/公钥、回调域名
- 演示电脑不要让 8000 端口直接暴露到公网
