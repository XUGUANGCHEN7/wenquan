"""One-time migration of existing Web presentation rules to Coral tokens."""
from pathlib import Path
import re

root = Path(__file__).resolve().parents[2] / 'frontend_web' / 'src'
style = root / 'style.css'
text = style.read_text(encoding='utf-8')
text = text[text.index('* { box-sizing:'):]
colors = {
 '#eef7f3':'ink', '#203e37':'surface-2', '#2f5d54':'surface-2', '#3e8e7e':'surface-2',
 '#cfdcd7':'muted', '#d9e8e2':'ink', '#294f46':'ink', '#f5f1e5':'surface', '#c8d8d2':'muted',
 '#e3b868':'accent', '#b7cec6':'line-strong', '#e1bcb4':'danger-line', '#fff8f5':'danger-soft',
 '#b8cdc5':'line-strong', '#2f6b5e':'ink', '#f4faf7':'surface-2', '#8b928d':'muted',
 '#e2d3b9':'warn-line', '#fbf6ea':'warn-soft', '#326d60':'success', '#e7f1ec':'success-soft',
 '#f8e8e3':'danger-soft', '#f8efe0':'warn-soft', '#b8cec6':'line-strong', '#55645e':'muted',
 '#d6cfbf':'line-strong', '#fff':'surface', '#f9e9e4':'danger-soft', '#bcd8cd':'success-line',
 '#286353':'success', '#edf7f2':'success-soft', '#f5f1e8':'surface-2', '#f2f8f5':'surface-2',
 '#e6f1ec':'success-soft', '#f4f0e7':'surface-2', '#eee8db':'line', '#eee9dd':'line',
 '#eff7f3':'ink', '#d4e1dc':'muted', '#d9e2de':'muted', '#e9c989':'ink', '#8a928d':'muted',
 '#f3efe6':'surface-2', '#cfe0d9':'line', '#9fb8b0':'muted',
 '#e8e1d4':'line', '#fffdf8':'surface', '#a54437':'danger', '#595959':'neutral', '#ededed':'neutral-soft',
 '#226344':'success', '#e3f3e8':'success-soft', '#245b9e':'info', '#e5effc':'info-soft',
 '#87500c':'warn', '#fff0d4':'warn-soft', '#a43131':'danger', '#fbe4e4':'danger-soft',
 '#786b60':'muted', '#eee9e3':'neutral-soft', '#246b61':'accent',
}
def convert(s):
    s = re.sub(r'var\(--line,\s*#[\da-fA-F]+\)', 'var(--line)', s)
    s = re.sub(r'var\(--surface,\s*#[\da-fA-F]+\)', 'var(--surface)', s)
    s = re.sub(r'#[\da-fA-F]{3,8}\b', lambda m: 'var(--'+colors[m[0].lower()]+')', s)
    s = re.sub(r'rgba\([^)]*\)', 'var(--edge-shade)', s)
    s = re.sub(r'(?<=[: ,])white(?=[;} ])', 'var(--on-primary)', s)
    s = re.sub(r'"STSong",\s*"Songti SC",\s*serif|"STSong",\s*serif|Georgia,\s*serif', 'var(--font-body)', s)
    s = re.sub(r'"Cascadia Code",\s*Consolas,\s*monospace|"Cascadia Code",\s*monospace|Consolas,\s*monospace', 'var(--font-figures)', s)
    s = re.sub(r'((?:margin|padding)(?:-(?:top|bottom|left|right|inline|block))?|(?:column-|row-)?gap)\s*:\s*([^;}]+)',
       lambda m: m[1]+': '+re.sub(r'(?<![\w-])(-?\d+)px', lambda n: ('-' if int(n[1])<0 else '')+'var(--space-'+str(min(16, int(abs(int(n[1]))/4+.5)))+')', m[2]), s)
    return s
text = convert(text)
text = re.sub(r'^\.login-story \{[^\n]*\}', '.login-story { padding: var(--space-12); display: flex; flex-direction: column; justify-content: center; color: var(--ink); background: var(--surface-2); }', text, flags=re.M)
stamp = '/* Hallmark · shape: app screen · theme: Coral (by request) · scope: app · nav: existing operator roles and destinations · signature: verification and ledger on paper · v2.0.0 */\n/* Hallmark · pre-emit critique: P4 H4 E4 S4 R5 V4 · preserve business wiring and status semantics */\n@import "./coral-tokens.css";\n:root { font-family: var(--font-body); color: var(--ink); background: var(--paper); font-synthesis: none; }\n'
style.write_text(stamp + text, encoding='utf-8')
for name in ['AccessView.vue','RoomsView.vue','TicketsView.vue','ReportsView.vue','ExceptionsView.vue']:
    path = root / 'views' / name
    source = path.read_text(encoding='utf-8')
    before, after = source.split('<style scoped>', 1)
    path.write_text(before+'<style scoped>'+convert(after), encoding='utf-8')
print('Migrated shared and scoped presentation rules to Coral tokens.')
