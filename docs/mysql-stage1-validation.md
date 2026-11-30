# 第一阶段：MySQL 业务联调记录

验证日期：2026-11-30。范围为开发环境和 Mock 支付；不作为正式收款、真实微信身份或硬件验收依据。

## 环境与隔离

- MySQL 8.4.13，Docker 容器 `wenquan-mysql-dev`，本机端口 `3307`。
- 运行中的后端使用 `wenquan` 开发库，本次不迁移原 SQLite 数据。
- 自动化接口联调使用独立库 `wenquan_stage1_test`，测试账号 `wenquan_stage1` 仅拥有该库权限。
- 迁移先通过 `alembic upgrade head` 建表；每个接口用例运行前清空测试库业务记录，保留迁移版本和表结构。
- `--mysql-api-url` 拒绝非 MySQL、库名不以 `_test` 结尾或使用 root 的连接。测试库不可与开发、生产共用，不可同时运行多组 MySQL 接口测试。
- 默认不传该参数时，既有测试继续使用独立临时 SQLite。

## 覆盖范围

1. 会员注册接口、会话、权限与统一会员账本。微信上游响应使用测试替身，未验证真实微信账号。
2. 充值 Mock 确认、本金优先消费、余额不足、余额退款按原来源冲回。
3. 公共票服务端计价、付款出票、多人核验、单次核销、退款审核与核销互斥。
4. 私汤连续场次、实际使用冲突检查、明确选房、核销、结束使用及房态释放。
5. 私汤送餐与公共餐厅点餐、余额/Mock 微信付款、取餐号、商家接单/制作/送达。
6. 手牌押金支付、未发卡退款、模拟发卡与归还，以及设备清卡结果处理。
7. 同一个 HTTP 用例串联充值、购票、核销、私汤选房、两类点餐、商家出餐、结束用房、余额退款，最后核对会员余额与账本流水。

## 发现与修复

MySQL 启用外键约束后发现四处父记录尚未写入就引用其 ID 的问题：

| 流程 | 问题 | 修复 |
| --- | --- | --- |
| 点餐下单 | `food_orders` 早于所属 `orders` 写入 | 同一事务中先 flush 订单，再写点餐单 |
| 押金下单 | `deposit_groups` 早于所属 `orders` 写入 | 同一事务中先 flush 订单，再写押金组 |
| 发卡 | `card_bindings` 早于 `visits` 写入 | 同一事务中先 flush 到店记录，再写绑定 |
| 押金退款 | `deposits.refund_id` 引用尚未写入的退款单 | 先 flush 退款单，再更新押金记录 |

未关闭外键约束，也未增加中途 commit；原业务事务边界保持不变。

`test_seed_foreign_keys.py` 的 5 项 SQLite 回归用例显式启用外键约束，覆盖演示数据重复初始化、两类点餐，以及未发卡/已发卡两种押金退款，便于没有 MySQL 的环境发现同类问题。

## 验证结果

| 验证项 | 结果 |
| --- | --- |
| 独立 MySQL 库核心业务/接口回归 | 80 passed，152.60 秒 |
| 相同核心用例及外键回归在 SQLite 上运行 | 85 passed，91.92 秒 |
| 当前开发库迁移版本 | `d6e7f8a9b0c1 (head)` |
| `alembic check` | `No new upgrade operations detected` |
| 开发后端健康检查 | HTTP 200，`status=ok` |

两组后端测试均有一条既有的 Starlette/httpx 弃用提示，无测试失败。MySQL 最终日志保存在 `tmp/stage1-mysql-final.log`，SQLite 日志保存在 `tmp/stage1-sqlite-regression.log`。本次回归后核对开发库仍为 `wenquan`，订单数仍为 1；自动化业务订单均在独立测试库中。

前端已验证：

- 购票小程序：50 项测试通过，微信生产构建成功。
- 点餐小程序：29 项测试通过，微信生产构建成功。
- 运营 Web：27 项测试通过，类型检查和生产构建成功。
- Chrome 中刷新运营 Web，私汤页能加载 17 间房的房态；会员账本页按 `member-demo` 查询成功。
- 微信开发者工具中观察到点餐首页商家和购票端私汤场次页面；未逐页完成模拟器购票/支付/核销操作，不将页面加载计作完整 UI 验收。

## 复现方法

先创建专用测试库和仅有该库权限的账号。将完整连接串放入当前 PowerShell 环境变量；示例中的账号密码需替换：

```powershell
$env:WENQUAN_API_TEST_MYSQL_URL = 'mysql+pymysql://测试账号:密码@127.0.0.1:3307/wenquan_stage1_test?charset=utf8mb4'
Set-Location backend
..\.venv\Scripts\python.exe -m pytest --mysql-api-url $env:WENQUAN_API_TEST_MYSQL_URL tests/test_stage1_business_flow.py -v
```

核心回归文件：

```powershell
$stage1Tests = @(
  'tests/test_foundation.py', 'tests/test_registration.py',
  'tests/test_wallet_identity.py', 'tests/test_tickets.py',
  'tests/test_flexible_tickets.py', 'tests/test_batch_ticket_verification.py',
  'tests/test_ticket_verification_flow.py', 'tests/test_rooms.py',
  'tests/test_private_room_selection.py', 'tests/test_frontdesk_api.py',
  'tests/test_dining.py', 'tests/test_dining_pickup.py',
  'tests/test_member_api.py', 'tests/test_merchant_order.py',
  'tests/test_operations_api.py', 'tests/test_access.py',
  'tests/test_stage1_business_flow.py'
)
..\.venv\Scripts\python.exe -m pytest --mysql-api-url $env:WENQUAN_API_TEST_MYSQL_URL @stage1Tests -v
```

不要将迁移专项测试或 `test_mysql_concurrency.py` 与上述共享测试库的接口用例混跑。并发测试属于下一阶段，需另设专用库。

## 尚待验收

- 点餐端 `frontend_2/src/manifest.json` 的 AppID 仍是占位值，需配置独立的真实 AppID。
- 真实微信登录/手机号授权、真实微信支付和退款回调不在本次 Mock 联调结论内。
- 两个小程序的模拟器逐页操作、手机真机和网络切换验收尚未完成；局域网地址当前为 `192.168.43.235`，与源码配置一致。
- 本阶段未执行 MySQL 并发专项、生产压力测试、备份恢复或真实设备联调。
