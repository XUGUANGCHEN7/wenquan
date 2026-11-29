# 商家与菜品图片上传实施计划

目标:在 Web 后台的商家管理页(`MerchantMenuView.vue`)中,支持管理员为每个商家上传一张店铺图、为每个菜品上传一张菜品图。上传的文件保存在后端,通过已有的 `/media` 静态目录对外提供,点餐小程序立即生效。手填外部图片 URL 的方式继续保留。遵循 `.clinerules` §11 的约束:数据库变更一律使用 alembic 迁移脚本;管理接口保持仅 ADMIN 角色可访问并记录审计。

1. **后端依赖**:在 `pyproject.toml` 的 dependencies 中新增 `python-multipart`(FastAPI `UploadFile` 必需),并安装进 `.venv`。一期不引入 Pillow——不做服务端缩放/压缩;界面与文档提示使用 400×400 正方形 JPG,`aspectFill` 裁切显示可以容忍其他尺寸。

2. **数据模型**:`dining/models.py` 的 `Merchant` 增加 `image_url`(String(500),可空),配套迁移 `b8c9d0e1f2a3_merchant_image_url`(down_revision 为 `a7b8c9d0e1f2`,沿用现有迁移的防御式 `has_table` 写法)。`MenuItem.image_url` 已存在,不做改动。

3. **上传接口**(在 `operations/admin.py` 新增 `POST /api/v1/admin/media`):multipart `file` 字段,仅 `require_roles(Role.ADMIN)` 可访问。校验文件大小(≤2MB)与文件头魔数——JPG 为 `FF D8 FF`,PNG 为 `89 50 4E 47`;完全忽略客户端传来的文件名,存储为 `media/uploads/<new_id>.jpg|.png`(服务端生成文件名:杜绝路径穿越与覆盖;目录不存在时按需创建)。返回 `{"url": "/media/uploads/<id>..."}`。写入 `MEDIA_UPLOADED` 审计记录。同时给 `MerchantPayload` 增加 `image_url`(strip 后为空则存 None),`/admin/merchants` 与小程序端 `/dining/merchants` 的响应都包含 `image_url`。

4. **Web 端 API 客户端**:`api/client.ts` 中当 `options.body` 是 `FormData` 时原样透传,并跳过 JSON 的 `Content-Type` 请求头。其余请求保持 JSON 不变。

5. **Web 端界面**(`MerchantMenuView.vue`):商家表单增加店铺图控件——文件选择器(accept `.jpg,.png`)、前端类型/大小预检、本地 objectURL 预览、上传到 `/admin/media`、把返回的 URL 回填进表单,随现有"保存商家"流程一起提交;提供"清除图片"操作。商品表单保留"图片地址"输入框,旁边加"上传图片"按钮,上传成功后自动回填同一字段(预览能力已有)。展示上传中与错误两种状态;提示文案推荐 400×400 正方形 JPG、单张 ≤100KB。前端预检逻辑抽成纯函数(如 `checkImageFile`)供 vitest 测试。

6. **小程序端**(`frontend_2`):`presentation.js` 的 `merchantCover` 优先取 `merchant.image_url`,其次取第一道菜品图,最后退到本地插画。首页(`pages/room/index.vue`)必须直接使用 `merchant.image_url`,因为首页不加载菜单数据,不做这一步上传了店铺图首页也不会显示。`node --test` 补充取图优先级断言。

7. **测试**:后端 pytest——上传成功(文件落盘、可经 `/media/...` 访问、审计有记录)、非管理员得到 403、伪装扩展名(魔数不符)拒绝、超过 2MB 拒绝、商家 `image_url` 持久化且 `/api/v1/dining/merchants` 返回该字段。Web 端 vitest——客户端 `FormData` 分支与 `checkImageFile`。frontend_2 `node --test`——`merchantCover` 优先级。三套测试加 `vue-tsc` 全部运行。

8. **交付说明**:图片存于后端本地磁盘 `media/` 目录,环境迁移时该目录必须随行(部署位置本来就是 `.clinerules` §3.7 的待确认事项,此条并入交付说明);一期不做服务端图片处理——超大或非正方形图片按 aspect-fill 裁切显示,服务端只做大小/类型限制。
