from pathlib import Path

ROOT = Path(__file__).resolve().parent
themes = [('coral', 'Coral'), ('refract', 'Refract'), ('atelier', 'Atelier')]
base_style = (ROOT / 'preview.css').read_text(encoding='utf-8')
token_start = base_style.index(':root {')
token_end = base_style.index('#hallmark-venue-preview .venue-app')
tokens = base_style[token_start:token_end]
style = (ROOT / 'login.css').read_text(encoding='utf-8').replace('@@TOKENS@@', tokens)
script = (ROOT / 'login.js').read_text(encoding='utf-8')
template = (ROOT / 'login-screen.html').read_text(encoding='utf-8')
parts = []
for index, (slug, name) in enumerate(themes):
    screen = template.replace('@@THEME@@', slug).replace('@@NAME@@', name)
    parts.append(f'<section class="preview-stage" data-variant="{name}" aria-label="{name} 角色选择页"' + (' hidden' if index else '') + '>\n' + screen + '</section>\n')
    doc = '<!doctype html><html lang="zh-CN" class="preview-light"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="description" content="蜀南温泉工作台角色选择页主题预览，不会登录或修改业务数据。"><title>' + name + ' 工作台角色选择</title><style>' + style + 'html,body{margin:var(--space-0);overflow-x:clip}</style></head><body><div id="hallmark-login-preview">' + screen + '</div><script>' + script + '</script></body></html>'
    (ROOT / slug / 'login.html').write_text(doc, encoding='utf-8')
fragment = '<div id="hallmark-login-preview" class="viz-carousel" aria-label="工作台角色选择页的三种主题" data-previous-label="上一种风格" data-next-label="下一种风格">\n' + ''.join(parts) + '</div>\n<style>\n' + style + '\n</style>\n<script>\n' + script + '\n</script>\n'
out = ROOT / 'login-theme-comparison.html'
out.write_text(fragment, encoding='utf-8')
assert '<img' not in fragment and 'home-0' not in fragment and 'unsplash' not in fragment
assert '@@' not in fragment
print('Created role-selection previews: Coral, Refract, Atelier; no image assets;', out.stat().st_size, 'bytes.')
