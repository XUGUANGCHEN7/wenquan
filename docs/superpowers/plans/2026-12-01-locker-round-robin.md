# 柜号循环顺序分配实施计划

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 自动分柜从该柜区上次成功分配的柜号之后继续，末尾回绕，不抢先复用前面的空闲柜。

**Architecture:** 男、女柜区各保存一个数据库游标，与核销、柜位占用同事务更新。沿用柜位按 ID 加锁顺序，再读取并锁定游标；无游标时以当前使用中最大柜号初始化，否则从最小可用号起步。按柜号数字排序，跳过停用、删除及占用的柜位；游标存柜号而非外键，删除柜位不影响继续分配。

**Tech Stack:** FastAPI、SQLAlchemy、Alembic、pytest、Vue。

**Spec:** 本次用户要求：2–6号使用中、1号空闲时，下一位分配7号。

## Constraints and review focus

- 男、女柜区独立；释放不重置游标，重启不丢失游标。
- 批量不足或核销中途失败，柜位、票券与游标一起回滚。
- 重复请求返回原结果，不移动游标。
- 柜号支持旧数字号与 M/F 前缀，尾部数字按数值排序。
- 保留工作区已有改动；不改变实体卡发放流程。

## Task 1: 循环分配及数据库兼容

- [x] 添加接口回归测试，覆盖7号优先、释放不回退、末尾回绕、柜区独立及失败回滚，运行确认失败：新增3个测试均因原代码返回 M001 而失败。
- [x] 增加游标模型及兼容已有 metadata 初始化的 Alembic 迁移，修改分配逻辑。
- [x] 运行分区自动分配、人工柜位、批量核验及迁移测试：8个测试文件共31项通过，包含缺表升级及已初始化表升级。
- [x] 更新 Web 提示和需求说明，完成前端构建与 diff 检查。

## Verification

- `python -m pytest tests/test_auto_locker_zones.py tests/test_manual_lockers.py tests/test_batch_ticket_verification.py tests/test_manual_lockers_migration.py tests/test_locker_deletion.py tests/test_locker_cursor_migration.py tests/test_locker_status.py tests/test_locker_total.py -o addopts='' -q`：31 passed；仅既有 Starlette 测试客户端弃用警告。
- `npm run build`：类型检查及生产构建通过。
- 当前本地 MySQL 开发库由 `f8a9b0c1d2e3` 升级至 `a9b0c1d2e3f4`。没有修改票券或现有柜位使用状态。
- 自动化业务回归使用临时 SQLite；未运行 MySQL 并发压力测试。
