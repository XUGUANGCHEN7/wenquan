# 私汤点餐小程序启动说明

## 项目路径

```text
C:\Users\16861\.cline\worktrees\82ef6\wenquan\frontend_2
```

## 项目类型

uni-app + Vue 3，微信小程序编译目标为 `mp-weixin`。

## 首次安装

```powershell
cd C:\Users\16861\.cline\worktrees\82ef6\wenquan\frontend_2
npm install
```

## 开发启动

先确保后端运行在 `8000` 端口，然后执行：

```powershell
cd C:\Users\16861\.cline\worktrees\82ef6\wenquan\frontend_2
npm run dev:mp-weixin
```

保持该终端运行，等待：

```text
DONE Build complete.
```

微信开发者工具导入：

```text
C:\Users\16861\.cline\worktrees\82ef6\wenquan\frontend_2\dist\dev\mp-weixin
```

**不要导入 `frontend_2` 根目录。**

## 生产构建

```powershell
cd C:\Users\16861\.cline\worktrees\82ef6\wenquan\frontend_2
npm run build:mp-weixin
```

微信开发者工具导入：

```text
C:\Users\16861\.cline\worktrees\82ef6\wenquan\frontend_2\dist\build\mp-weixin
```

## 测试

```powershell
cd C:\Users\16861\.cline\worktrees\82ef6\wenquan\frontend_2
npm test
```

## 环境配置

- 微信 AppID：`src/manifest.json` 的 `mp-weixin.appid`
- API 地址：`src/config.js`
- 开发者工具使用 `127.0.0.1`
- 真机使用 `lanApiBase`，当前为 `http://192.168.43.235:8000/api/v1`

电脑 IP 变化后，修改 `src/config.js` 的 `lanApiBase` 并重新编译。

## 页面

- `pages/room/index` 点餐首页（私汤房/公共餐厅位置切换、搜索、分类、商家列表）
- `pages/merchant/index` 商家详情（分类菜单、单商家购物车、去结算）
- `pages/checkout/index` 确认订单（履约位置、商品、餐具/备注、支付方式、金额）
- `pages/orders/index` 点餐订单
- `pages/mine/index` 我的/会员余额

## 重要说明

- UI 组件使用 `@wot-ui/ui`，`pages.json` 的 easycom 会自动注册 `wd-*` 组件；品牌主题变量在 `src/styles/theme.css`。
- 位置支持私汤房与公共餐厅；下单时必须区分 `PRIVATE_ROOM` / `PUBLIC_RESTAURANT`。两类场景都可下单支付：私汤房需房间有有效使用记录；公共餐厅一期统一按固定履约目标“到店取餐”提交，不绑定房间。
- 房间码 scene 为 `ROOM-01` 至 `ROOM-17`；公共餐厅桌码/入口方式仍待确认。
- 真机需要与后端电脑同一局域网。
- 房间无有效使用记录时只能浏览菜单，不能下单。
- 各商家购物车独立保存，切换商家保留已选商品；按当前商家结算或清空，不影响其他商家。
- 确认订单页的餐具份数与订单备注为前端预留字段；后端当前消费 `dining_scene`、`room_code`/`fulfillment_target` 与 `items`，餐具/备注尚未持久化。
- 下单请求携带 `dining_scene`（私汤房另带 `room_code`，公共餐厅另带 `fulfillment_target: "到店取餐"`），后端已持久化场景与履约目标，订单列表与商家后台按场景展示履约位置。
- 店铺封面取图优先级：商家 `image_url`（Web 后台“商家商品”页可上传）→ 该商家第一道菜图 → `src/static/images/` 本地插画兜底。
- 后端商品图片为空时使用 `src/static/images/` 下的本地插画兜底。
- 当前微信支付、会员登录和设备均为开发 Mock。
