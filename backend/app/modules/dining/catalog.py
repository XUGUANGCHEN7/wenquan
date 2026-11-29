"""User-approved initial storefront catalog; prices are in integer cents.
Apply explicitly with `python -m app.modules.dining.configure_catalog`.
Normal application startup does not reset administrator price changes.
"""
MERCHANT_CATALOG = [{'id': 'merchant-laoli',
  'name': '老李家常菜',
  'description': '家常小炒 · 盖饭套餐',
  'items': [{'id': 'menu-laoli-1', 'name': '宫保鸡丁饭', 'category': '盖饭套餐', 'price_cents': 1800},
            {'id': 'menu-laoli-2', 'name': '鱼香肉丝饭', 'category': '盖饭套餐', 'price_cents': 1800},
            {'id': 'menu-laoli-3', 'name': '回锅肉饭', 'category': '盖饭套餐', 'price_cents': 2000},
            {'id': 'menu-laoli-4', 'name': '蛋炒饭', 'category': '家常小炒', 'price_cents': 1200}]},
 {'id': 'merchant-zhangji',
  'name': '张记面馆',
  'description': '牛肉面 · 炸酱面 · 米粉',
  'items': [{'id': 'menu-zhangji-1', 'name': '红烧牛肉面', 'category': '牛肉面', 'price_cents': 1800},
            {'id': 'menu-zhangji-2', 'name': '杂酱面', 'category': '炸酱面', 'price_cents': 1400},
            {'id': 'menu-zhangji-3', 'name': '重庆小面', 'category': '小面', 'price_cents': 1200},
            {'id': 'menu-zhangji-4', 'name': '酸辣米粉', 'category': '米粉', 'price_cents': 1400}]},
 {'id': 'merchant-liuji',
  'name': '刘记麻辣烫',
  'description': '麻辣烫 · 冒菜 · 串串',
  'items': [{'id': 'menu-liuji-1', 'name': '经典麻辣烫', 'category': '麻辣烫', 'price_cents': 2200},
            {'id': 'menu-liuji-2', 'name': '番茄麻辣烫', 'category': '麻辣烫', 'price_cents': 2200},
            {'id': 'menu-liuji-3', 'name': '冒菜套餐', 'category': '冒菜', 'price_cents': 2600}]},
 {'id': 'merchant-dakou',
  'name': '大口吃炸鸡',
  'description': '炸鸡 · 薯条 · 小吃',
  'items': [{'id': 'menu-dakou-1', 'name': '香酥鸡腿', 'category': '炸鸡', 'price_cents': 1200},
            {'id': 'menu-dakou-2', 'name': '炸鸡翅', 'category': '炸鸡', 'price_cents': 1400},
            {'id': 'menu-dakou-3', 'name': '鸡米花', 'category': '小吃', 'price_cents': 1600},
            {'id': 'menu-dakou-4', 'name': '薯条', 'category': '薯条', 'price_cents': 1000}]},
 {'id': 'merchant-xiaochen',
  'name': '小陈奶茶店',
  'description': '奶茶 · 果茶 · 咖啡',
  'items': [{'id': 'menu-xiaochen-1', 'name': '珍珠奶茶', 'category': '奶茶', 'price_cents': 1200},
            {'id': 'menu-xiaochen-2', 'name': '柠檬茶', 'category': '果茶', 'price_cents': 1000},
            {'id': 'menu-xiaochen-3', 'name': '葡萄果茶', 'category': '果茶', 'price_cents': 1600},
            {'id': 'menu-xiaochen-4', 'name': '美式咖啡', 'category': '咖啡', 'price_cents': 1200}]},
 {'id': 'merchant-tiantian',
  'name': '天天鲜果',
  'description': '鲜切水果 · 水果拼盘',
  'items': [{'id': 'menu-tiantian-1', 'name': '西瓜果切', 'category': '鲜切水果', 'price_cents': 1200},
            {'id': 'menu-tiantian-2', 'name': '混合水果拼盘', 'category': '水果拼盘', 'price_cents': 1800},
            {'id': 'menu-tiantian-3', 'name': '水果杯', 'category': '鲜切水果', 'price_cents': 1000},
            {'id': 'menu-tiantian-4', 'name': '鲜榨果汁', 'category': '鲜榨果汁', 'price_cents': 1500}]}]
CATALOG_BY_ID = {item["id"]: item for item in MERCHANT_CATALOG}


def merchant_description(merchant):
    return merchant.description or CATALOG_BY_ID.get(merchant.id, {}).get("description", "")
