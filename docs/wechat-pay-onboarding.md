# 微信支付接入资料清单（交付前）

> 用途：由甲方在微信公众平台 / 微信支付商户平台完成配置后，把本清单填好回传。
> 注意：APIv3 密钥、商户私钥等敏感信息不要发在聊天/群里，直接填入服务器的 `.env` 或通过安全方式交付。

## 一、主体与资质

| 项目 | 填写 | 说明 |
| --- | --- | --- |
| 公司/个体户名称 |  | 需与小程序主体、商户号主体一致 |
| 营业执照统一社会信用代码 |  |  |
| 小程序主体是否已微信认证 | 是 / 否 | 未认证无法开通微信支付 |
| 商户号申请主体 | 企业 / 个体工商户 | 个人身份证无法申请普通商户号 |

## 二、小程序信息

| 项目 | 票务小程序 | 点餐小程序 | 在哪里看 |
| --- | --- | --- | --- |
| AppID |  |  | 微信公众平台 → 开发 → 开发管理 → 开发设置 |
| 是否已认证 |  |  | 设置 → 基本设置 → 微信认证 |
| 是否已关联商户号 |  |  | 商户平台 → 产品中心 → AppID 账号管理 |

## 三、微信支付商户平台

登录 <https://pay.weixin.qq.com>，由超级管理员或已授权操作员完成。

| 项目 | 填写 | 在哪里看/操作 |
| --- | --- | --- |
| 商户号（mchid） |  | 账户中心 → 商户信息 |
| 商户主体名称 |  | 账户中心 → 商户信息 |
| 是否开通 JSAPI 支付 | 是 / 否 | 产品中心 → 我的产品 → JSAPI 支付 |
| 两个小程序 AppID 是否都已关联 | 是 / 否 | 产品中心 → AppID 账号管理 → 关联 AppID |
| APIv3 密钥（32 位） | 不建议填写，直接配置到服务器 | 账户中心 → API 安全 → APIv3 密钥 |
| 商户 API 证书序列号 |  | 账户中心 → API 安全 → 申请 API 证书 |
| 商户私钥文件 `apiclient_key.pem` | 上传给开发，勿发群 | 申请证书时生成 |
| 商户证书文件 `apiclient_cert.pem` | 上传给开发，勿发群 | 申请证书时生成 |
| 微信支付公钥 ID（如使用公钥模式） |  | 账户中心 → API 安全 → 微信支付公钥 |
| 微信支付公钥文件（如使用公钥模式） | 上传给开发 | 账户中心 → API 安全 → 微信支付公钥 |
| 退款权限 | 已开通 / 未开通 | 账户中心 → 操作员/权限；API 退款需要证书 |

## 四、服务器与域名

| 项目 | 填写 | 说明 |
| --- | --- | --- |
| 支付回调域名 |  | 例：`https://api.example.com` |
| 域名是否已 ICP 备案 | 是 / 否 | 未备案域名无法用于正式回调 |
| HTTPS 证书是否已配置 | 是 / 否 | 微信支付回调必须 HTTPS |
| 服务器公网 IP |  | 用于部署和联调 |
| 小程序 request 合法域名 |  | 微信公众平台 → 开发管理 → 服务器域名，加入回调域名 |

本项目回调地址固定为：

```text
https://你的域名/api/v1/payments/wechat/notify
```

退款结果回调地址（如启用）：

```text
https://你的域名/api/v1/payments/wechat/refund-notify
```

## 五、联调与验收

1. 甲方完成商户号申请、AppID 关联、JSAPI 开通、API 证书和 APIv3 密钥配置。
2. 开发把商户参数写入服务器 `.env`，将 `WENQUAN_PAYMENT_PROVIDER` 从 `mock` 切为 `wechat`。
3. 使用 1 分钱真实支付完成下单 → 支付 → 回调 → 订单状态验证。
4. 使用 1 分钱订单完成退款 → 退款回调 → 订单/支付单状态验证。
5. 验收后再用正式金额，建议先小额跑通再放量。

## 六、需要甲方配合的账号操作

- 商户平台超级管理员扫码/验证（申请证书、设置 APIv3 密钥时需要）。
- 小程序管理员在公众平台添加服务器域名、确认 AppID 关联。
- 财务确认结算账户已绑定（否则无法正常结算，但不影响支付联调）。

## 七、开发侧对应配置项（资料到位后填写）

配置写在 `backend/.env`，字段名与后端 Settings 一致：

```dotenv
PAYMENT_PROVIDER=wechat
WECHAT_TICKET_APPID=
WECHAT_TICKET_APPSECRET=
WECHAT_DINING_APPID=
WECHAT_DINING_APPSECRET=
WECHAT_PAY_MCHID=
WECHAT_PAY_API_V3_KEY=
WECHAT_PAY_CERT_SERIAL_NO=
WECHAT_PAY_PRIVATE_KEY_PATH=./secrets/apiclient_key.pem
WECHAT_PAY_PUBLIC_KEY_ID=
WECHAT_PAY_PUBLIC_KEY_PATH=./secrets/wechatpay_public_key.pem
WECHAT_PAY_NOTIFY_URL=https://你的域名/api/v1/payments/wechat/notify
WECHAT_PAY_REFUND_NOTIFY_URL=https://你的域名/api/v1/payments/wechat/refund-notify
```

未填完之前保持 `PAYMENT_PROVIDER=mock`，现有开发和测试不受影响。切到 `wechat` 后，票务、点餐、储值的小程序支付会走微信收银台；退款会调用微信退款接口，并通过退款回调更新状态。

