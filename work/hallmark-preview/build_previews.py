"""Assemble local preview artifacts without touching the application's source or data."""
from pathlib import Path
import json
import base64
import html
from io import BytesIO
from PIL import Image

ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT.parents[1]
catalog = json.loads((ROOT / 'catalog.json').read_text(encoding='utf-8'))
private = json.loads((ROOT / 'private.json').read_text(encoding='utf-8'))
themes = [('coral', 'Coral'), ('refract', 'Refract'), ('atelier', 'Atelier')]
images = {}
for row in catalog['merchants'] + catalog['items']:
    url = row.get('image_url')
    if not url or url in images or not url.startswith('/media/'):
        continue
    path = WORKSPACE / 'backend' / url.lstrip('/')
    if not path.is_file():
        continue
    with Image.open(path) as im:
        im.thumbnail((240, 240))
        out = BytesIO(); im.convert('RGB').save(out, format='JPEG', quality=76)
    images[url] = 'data:image/jpeg;base64,' + base64.b64encode(out.getvalue()).decode()
catalog['images'] = images
merchant = catalog['merchants'][0]
products = [row for row in catalog['items'] if row['merchant_id'] == merchant['id']]
product = products[0]
esc = lambda value: html.escape(str(value), quote=True)
template = (ROOT / 'screen.html').read_text(encoding='utf-8')
style = (ROOT / 'preview.css').read_text(encoding='utf-8')
script = (ROOT / 'preview.js').read_text(encoding='utf-8')
def clock(value):
    return (value or '').replace('T', ' ')[:16]
merchants_markup = ''.join(
    f'<button type="button" class="merchant-choice" data-merchant="{esc(m["id"])}" aria-pressed="{str(m["id"] == merchant["id"]).lower()}"><strong>{esc(m["name"])}</strong><span>{m["item_count"]} 件商品</span></button>'
    for m in catalog['merchants']
)
products_markup = ''.join(
    f'<div class="product-row"><img src="{images[p["image_url"]]}" alt="" width="48" height="48" /><div><span class="product-name-display">{esc(p["name"])}</span><span class="product-meta">{esc(p["category"])} / ¥{p["price_cents"]/100:.2f} / {"不限库存" if p["stock"] is None else "库存 "+str(p["stock"])}</span></div><span class="status settled">{"可售" if p["available"] else "已下架"}</span></div>'
    for p in products
)
rooms_markup = ''.join(
    f'<div class="room-cell" data-status="{esc(r["status"])}"><strong>{esc(r["number"])}</strong><span>{"使用中" if r["status"] == "ACTIVE" else "空闲" if r["status"] == "FREE" else esc(r["status"])}</span>'
    + ('<button type="button" class="text-button preview-action">结束使用</button>' if r['status'] == 'ACTIVE' else '') + '</div>'
    for r in private['rooms']
)
options = ''.join(f'<option value="{esc(r["number"])}">{esc(r["number"])} 号房</option>' for r in private['rooms'] if r['status'] == 'FREE')
all_options = ''.join(f'<option value="{esc(r["number"])}">{esc(r["number"])} 号房</option>' for r in private['rooms'])
replacements = {
    'MERCHANTS': merchants_markup, 'PRODUCTS': products_markup,
    'MERCHANT_NAME': esc(merchant['name']), 'MERCHANT_DESCRIPTION': esc(merchant['description']),
    'MERCHANT_IMAGE': images[merchant['image_url']],
    'PRODUCT_NAME': esc(product['name']), 'PRODUCT_CATEGORY': esc(product['category']),
    'PRODUCT_PRICE': f'{product["price_cents"]/100:.2f}', 'PRODUCT_IMAGE_URL': esc(product['image_url']),
    'PRIVATE_PRICE': f'{private["amount_cents"]/100:.2f}',
    'VOUCHER_STATUS': '待使用' if private['voucher_status'] == 'UNUSED' else '已核销',
    'PRIVATE_TIMES': f'{clock(private["start_at"])} 至 {clock(private["end_at"])}',
    'PURCHASE_TIMES': f'{clock(private["start_at"])} 至 {clock(private["end_at"])}',
    'START': esc(private['start_at'][:16]), 'END': esc(private['end_at'][:16]),
    'ROOM_OPTIONS': options, 'ALL_ROOM_OPTIONS': all_options, 'ROOMS': rooms_markup,
}
screens = []
for slug, name in themes:
    screen = template
    for key, value in {**replacements, 'THEME': slug, 'NAME': name}.items():
        screen = screen.replace(f'@@{key}@@', value)
    assert '@@' not in screen
    screens.append((slug, name, screen))
data = json.dumps(catalog, ensure_ascii=False).replace('<', '\\u003c')
fragment = '<div id="hallmark-venue-preview" class="viz-carousel" aria-label="商家商品与私汤核验的三种主题" data-previous-label="上一种风格" data-next-label="下一种风格">\n'
for index, (slug, name, screen) in enumerate(screens):
    fragment += f'<section class="preview-stage" data-variant="{name}" aria-label="{name} 主题"' + (' hidden' if index else '') + '>\n' + screen + '</section>\n'
fragment += f'<script type="application/json" class="preview-source">{data}</script>\n</div>\n<style>\n{style}\n</style>\n<script>\n{script}\n</script>\n'
output = ROOT / 'venue-theme-comparison.html'
output.write_text(fragment, encoding='utf-8')
assert output.stat().st_size < 1024 * 1024
# Self-contained QA pages reuse exactly the same markup, styles, assets and local interactions.
for slug, name, screen in screens:
    for page in ['merchants', 'rooms']:
        view = screen
        if page == 'rooms':
            view = view.replace('class="view-merchants"', 'class="view-merchants" hidden').replace('class="view-rooms" hidden', 'class="view-rooms"')
            view = view.replace('class="nav-button is-current" aria-pressed="true"', 'class="nav-button" aria-pressed="false"')
            view = view.replace('data-view="rooms" class="nav-button"', 'data-view="rooms" class="nav-button is-current" aria-pressed="true"')
        doc = '<!doctype html><html lang="zh-CN" class="preview-light"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="description" content="蜀南温泉商家商品与私汤核验主题预览，不修改业务数据。"><title>' + name + ' ' + ('商家商品' if page == 'merchants' else '私汤核验') + '</title><style>' + style + 'html,body{margin:var(--space-0);overflow-x:clip}body{padding:var(--space-0)}*{box-sizing:border-box}</style></head><body><div id="hallmark-venue-preview">' + view + '<script type="application/json" class="preview-source">' + data + '</script></div><script>' + script + '</script></body></html>'
        (ROOT / slug / f'{page}.html').write_text(doc, encoding='utf-8')
print(f'Created 3 themes x 2 pages and inline comparison ({output.stat().st_size:,} bytes).')
