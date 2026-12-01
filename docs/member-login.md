# 两个小程序的统一会员号与手机号登录

2026-12-01：frontend_1、frontend_2 共用内部 member_id、对外 member_no 和同一份余额账本。

## 会员号

8位纯数字，从10000001开始。数据库唯一约束及事务序列统一发号；号码生成后不可修改、注销/删除后不复用。旧会员按注册时间、内部ID顺序补号，保留原ID、订单、钱包与身份映射。两端“我的”页昵称下显示会员号，点击复制；Web“会员账本”支持会员号、手机号及兼容内部ID查询。会员号不能作为登录或扣款凭证。

## 登录和关联

两端分别用自己的微信AppID交换登录code，首次登录须主动授权微信手机号，并勾选同意关联本人已有会员账户。注册请求带 link_existing=true 时，仅允许目标小程序尚无该会员身份、且原会员手机号已经验证的跨应用关联。保留原昵称和钱包；同一小程序不同微信身份、试图合并两个已有会员或未同意关联时仍拒绝，转商家核验。关联留审计事件。

真实微信接口由后端核验；前端不能指定member_id、member_no或直接提交手机号建立身份。注册凭证10分钟且单次使用，会话数据库只存哈希，退出/过期/停用后不能访问余额。frontend_2正式登录现已提供独立授权页；开发预览入口仍使用原演示会员，与真实登录分开。

## 后端配置

在本机根目录.env或服务端环境中设置下列值，AppSecret不进入前端、Git或聊天：

```dotenv
WECHAT_TICKET_APPID=
WECHAT_TICKET_APPSECRET=
WECHAT_DINING_APPID=
WECHAT_DINING_APPSECRET=
MEMBER_SESSION_SECONDS=604800
```

两组AppID分别对应两端manifest.json。未配置对应凭据时返回WECHAT_NOT_CONFIGURED，不回退到另一端AppID或演示账号。两端均需真实手机号授权能力及合法请求域名。本次检查本机两组微信凭据均未配置，真实微信登录/双端关联尚待配置后真机联调；自动化测试使用微信传输替身。

## 接口

- POST /api/v1/auth/wechat/login：购票端默认client=ticket；点餐端使用?client=dining。
- POST /api/v1/auth/wechat/register：同样指定client；提交registration_token、phone_code、consent=true、可选昵称及明确同意关联的link_existing=true。
- GET /api/v1/members/me：返回本人member_id、member_no字符串、昵称和脱敏手机号。
- GET /api/v1/operations/wallet-by-member-no?member_no=10000001：仅财务/管理员查询账本；原手机号与内部ID查询保留。
- POST /api/v1/auth/logout：撤销本人会员会话。

## 数据库与本地状态

新迁移b0c1d2e3f4a5（上接a9b0c1d2e3f4）增加会员号、唯一约束和发号序列，幂等补号，不重建会员或余额。部署时先备份、停止后端，执行alembic upgrade head后再启动；create_all不能为旧表补列。

本机MySQL已于2026-12-01备份并完成迁移。备份位于忽略目录tmp/mysql-before-member-numbers-20261201.sql；会员、钱包、微信身份原有字段的迁移前后指纹一致。现有开发会员号为10000001。不要把这一状态套用于其他环境；其他环境需分别备份和迁移。

## 构建与验证

两端npm test、npm run build:mp-weixin；微信开发者工具使用dist/dev/mp-weixin时需运行npm run dev:mp-weixin同步。生产构建在dist/build/mp-weixin。本次未发布小程序，真实微信支付仍按原适配配置，不将开发模拟视为实付。
