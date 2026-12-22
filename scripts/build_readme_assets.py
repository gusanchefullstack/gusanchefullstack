#!/usr/bin/env python3
"""Build the profile README's SVG assets in the style of gustavosanchez.dev.

Writes light and dark variants of the hero, process, project cards and stack
images to assets/readme/. Everything an SVG needs (fonts, screenshots, the
portrait) is embedded as data URIs, because GitHub renders SVGs as <img> and
blocks external resources inside them.

Requirements:
  pip install fonttools brotli
  macOS `sips` (screenshots are resized and re-encoded as JPEG)

Usage:
  python3 scripts/build_readme_assets.py --site <landing-page checkout> --fonts <dir>

  --site   checkout of github.com/gusanchefullstack/gustavosanchez-landing-page
           (screenshots come from public/projects, brand icons from lib/brand-marks.json)
  --fonts  directory with raleway-latin-{500,600,700}-normal.woff2
           (from `npm pack @fontsource/raleway`, in package/files)

Copy in DATA below mirrors lib/content.ts on the site; update both together.
"""
import argparse
import base64
import io
import json
import math
import os
import subprocess
import tempfile
from xml.sax.saxutils import escape

from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'assets', 'readme')

# Site tokens (app/globals.css)
THEMES = {
    'dark': dict(page='#0e0e52', panel='#150578', tint='#151563', ink='#f5f8fc', sub='#d6e2f0', quiet='#a9bdd6',
                 line='#23316e', accent='#78c0e0', decor='#449dd1', onaccent='#0e0e52', shadow=.28),
    'light': dict(page='#f5f8fc', panel='#ffffff', tint='#e6f1f9', ink='#0e0e52', sub='#150578', quiet='#53537f',
                  line='#cad6e8', accent='#192bc2', decor='#449dd1', onaccent='#f5f8fc', shadow=.22),
}

SITE = 'https://www.gustavosanchez.dev'

HERO = dict(
    overline='Portfolio / 01',
    name='Gustavo Sanchez',
    role='Full-stack AI Software Engineer',
    location='San Francisco, CA',
    availability='Open to full-stack AI engineering roles',
    headline=['I build full-stack', 'AI apps'],
    accent='and ship them to production.',
    stats=[('20+', 'Software projects shipped in 2026'),
           ('5', 'AI products shipped: LLM agents, voice pipelines and open-weight models'),
           ('86%', 'Active learners on EnglishChunks.guru, my production AI coach')],
)

PROCESS = [
    [dict(id='01 / Spec', label='Ideas / Specs', brands=['github'], desc='Turn the idea into a spec with GitHub Spec Kit.')],
    [dict(id='02A / Interface', label='Figma Design', brands=['figma'], desc='Map the user experience and design the interface.'),
     dict(id='02B / Architecture', label='Systems Design', brands=['@layers'], desc='Define the architecture, data flows, and interfaces.')],
    [dict(id='03 / Build', label='Claude Code', brands=['claudecode', 'modelcontextprotocol'], desc='Bring both designs together in code and review the implementation.')],
    [dict(id='04 / Verify', label='Test', brands=['vitest'], desc='Verify that the implementation behaves as intended.')],
    [dict(id='05 / Ship', label='Deployment in Production', brands=['vercel', 'amazonaws', 'googlecloud'], desc='Ship to Vercel, AWS, or Google Cloud.')],
]

ARTIFACTS = [
    dict(slug='englishchunks', image='englishchunks-guru.png', title='EnglishChunks.guru', descriptor='AI speaking coach in production',
         metric='0', label='recordings sent to third-party AI APIs', tags=['AI', 'SDD', 'Next.js 16', 'TypeScript', 'Python', 'FastAPI', 'PostgreSQL', 'Stripe']),
    dict(slug='campaign-budget-agent', image='campaign-budget-agent.png', title='Campaign Budget Agent', descriptor='AI ad-budget allocation agent',
         metric='500/500', label='decisions passed the independent evaluator', tags=['AI', 'Python', 'Claude', 'Message Batches API', 'SQLite', 'LLM evaluation']),
    dict(slug='voice-profile-onboarding', image='voice-profile-onboarding.png', title='Voice Profile Onboarding', descriptor='Voice AI onboarding experiment',
         metric='−70%', label='voice cost per user ($0.53 → $0.16)', tags=['AI', 'Next.js 16', 'TypeScript', 'Claude', 'ElevenLabs', 'Google Maps', 'PostgreSQL']),
    dict(slug='idiomsmastergirl', image='idioms-master-girl.png', title='IdiomsMasterGirl', descriptor='Local-first AI idiom coach',
         metric='0', label='recordings leave the laptop', tags=['AI', 'SDD', 'Next.js 16', 'TypeScript', 'Python', 'FastAPI', 'SQLite', 'Ollama']),
    dict(slug='fx-checker', image='fx-checker.png', title='FX Checker', descriptor='Tested currency research tool',
         metric='121', label='automated tests', tags=['SDD', 'React 19', 'TypeScript', 'Vitest', 'Testing Library']),
    dict(slug='jobpilot', image='jobpilot.png', title='JobPilot', descriptor='AI job-hunting agent',
         metric='0–100', label='fit score per job', tags=['AI', 'Next.js 16', 'TypeScript', 'OpenAI GPT-4o', 'Browserbase', 'Stagehand', 'PostHog']),
]

STACK = [
    ('Languages', ['TypeScript', 'JavaScript', 'Python']),
    ('Frontend', ['React', 'Next.js', 'Vite', 'Tailwind CSS']),
    ('Backend', ['Node.js', 'Express', 'FastAPI']),
    ('AI', ['Claude Code', 'Cursor', 'Claude API', 'ElevenLabs', 'Ollama']),
    ('Data', ['PostgreSQL', 'Prisma', 'Drizzle', 'Neon', 'MongoDB']),
    ('Testing', ['Vitest', 'Testing Library', 'Playwright']),
    ('Tools & deploy', ['Git', 'GitHub', 'Vercel', 'Postman', 'Figma', 'VS Code']),
]

TOOL_BRANDS = {
    'TypeScript': 'typescript', 'JavaScript': 'javascript', 'Python': 'python', 'React': 'react', 'Next.js': 'nextdotjs',
    'Vite': 'vite', 'Tailwind CSS': 'tailwindcss', 'Node.js': 'nodedotjs', 'Express': 'express', 'FastAPI': 'fastapi',
    'Claude Code': 'claudecode', 'Cursor': 'cursor', 'Claude API': 'claude', 'ElevenLabs': 'elevenlabs', 'Ollama': 'ollama',
    'PostgreSQL': 'postgresql', 'Prisma': 'prisma', 'Drizzle': 'drizzle', 'Neon': 'neon', 'MongoDB': 'mongodb',
    'Vitest': 'vitest', 'Testing Library': 'testinglibrary', 'Playwright': 'playwright', 'Git': 'git', 'GitHub': 'github',
    'Vercel': 'vercel', 'Postman': 'postman', 'Figma': 'figma', 'VS Code': 'visualstudiocode',
}

# Lucide-style "layers" icon (24×24 stroke), used for Systems Design.
LAYERS_ICON = '<path d="m12 2 10 5-10 5L2 7Z"/><path d="m2 17 10 5 10-5"/><path d="m2 12 10 5 10-5"/>'


# ---------------------------------------------------------------- fonts
class Fonts:
    def __init__(self, font_dir):
        self.data, self.fonts = {}, {}
        for w in (500, 600, 700):
            path = os.path.join(font_dir, f'raleway-latin-{w}-normal.woff2')
            with open(path, 'rb') as fh:
                self.data[w] = fh.read()
            self.fonts[w] = TTFont(io.BytesIO(self.data[w]))

    def width(self, text, size, weight=500, spacing=0.0):
        f = self.fonts[weight]
        cmap, hmtx, upm = f.getBestCmap(), f['hmtx'], f['head'].unitsPerEm
        total = 0
        for ch in text:
            glyph = cmap.get(ord(ch)) or cmap.get(ord('?'))
            total += hmtx[glyph][0]
        return total * size / upm + spacing * max(len(text) - 1, 0)

    def wrap(self, text, maxw, size, weight=500):
        lines, cur = [], ''
        for word in text.split():
            trial = f'{cur} {word}'.strip()
            if cur and self.width(trial, size, weight) > maxw:
                lines.append(cur)
                cur = word
            else:
                cur = trial
        if cur:
            lines.append(cur)
        return lines

    def face(self, used):
        """@font-face rules with each weight subset to the characters it draws."""
        rules = []
        for w, chars in sorted(used.items()):
            if not chars:
                continue
            font = TTFont(io.BytesIO(self.data[w]))
            opts = Options()
            opts.flavor = 'woff2'
            opts.layout_features = ['kern', 'liga']
            opts.name_IDs = []
            opts.notdef_outline = True
            sub = Subsetter(opts)
            sub.populate(text=''.join(sorted(chars)) + ' ')
            sub.subset(font)
            buf = io.BytesIO()
            font.flavor = 'woff2'
            font.save(buf)
            b64 = base64.b64encode(buf.getvalue()).decode()
            rules.append(f"@font-face{{font-family:'Raleway GS';font-weight:{w};src:url(data:font/woff2;base64,{b64}) format('woff2')}}")
        return ''.join(rules)


# ---------------------------------------------------------------- svg helpers
class Svg:
    def __init__(self, fonts, w, h, title, t):
        self.fonts, self.w, self.h, self.title, self.t = fonts, w, h, title, t
        self.defs, self.body = [], []
        self.used = {500: set(), 600: set(), 700: set()}

    def text(self, x, y, s, size, weight=500, fill=None, anchor='start', spacing=0.0, upper=False, extra=''):
        s = s.upper() if upper else s
        self.used[weight].update(s)
        ls = f' letter-spacing="{spacing:g}"' if spacing else ''
        an = f' text-anchor="{anchor}"' if anchor != 'start' else ''
        self.body.append(f'<text x="{x:g}" y="{y:g}" font-size="{size:g}" font-weight="{weight}" fill="{fill or self.t["ink"]}"{ls}{an}{extra}>{escape(s)}</text>')

    def add(self, s):
        self.body.append(s)

    def render(self):
        style = f"<style>{self.fonts.face(self.used)}text{{font-family:'Raleway GS',Raleway,'Segoe UI',Helvetica,Arial,sans-serif}}</style>"
        t = escape(self.title, {'"': '&quot;'})
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" viewBox="0 0 {self.w} {self.h}" '
                f'fill="none" role="img" aria-label="{t}"><title>{escape(self.title)}</title>{style}'
                f'<defs>{"".join(self.defs)}</defs>{"".join(self.body)}</svg>')


def brand_svg(marks, brand, x, y, size, color):
    if brand == '@layers':
        s = size / 24
        return (f'<g transform="translate({x:g} {y:g}) scale({s:g})" stroke="{color}" stroke-width="2" '
                f'stroke-linecap="round" stroke-linejoin="round" fill="none">{LAYERS_ICON}</g>')
    m = marks[brand]
    vb = [float(v) for v in m['viewBox'].split()]
    s = size / max(vb[2], vb[3])
    rule = ' fill-rule="evenodd"' if brand in ('browserbase', 'stagehand') else ''
    paths = ''.join(f'<path d="{p}"{rule}/>' for p in m['paths'])
    return f'<g transform="translate({x:g} {y:g}) scale({s:g}) translate({-vb[0]:g} {-vb[1]:g})" fill="{color}">{paths}</g>'


def jpeg_data_uri(src, width, quality=72):
    with tempfile.TemporaryDirectory() as tmp:
        dst = os.path.join(tmp, 'out.jpg')
        subprocess.run(['sips', '-Z', str(width), '-s', 'format', 'jpeg', '-s', 'formatOptions', str(quality), src, '--out', dst],
                       check=True, capture_output=True)
        with open(dst, 'rb') as fh:
            return 'data:image/jpeg;base64,' + base64.b64encode(fh.read()).decode()


def grid_pattern(pid, t, size=20, bg=None, opacity=.5):
    fill = f'<rect width="{size}" height="{size}" fill="{bg}"/>' if bg else ''
    return (f'<pattern id="{pid}" width="{size}" height="{size}" patternUnits="userSpaceOnUse">{fill}'
            f'<path d="M{size} 0H0V{size}" stroke="{t["line"]}" stroke-opacity="{opacity}"/></pattern>')


def drop_shadow(fid, t, dy=4, sd=3):
    return (f'<filter id="{fid}" x="-20%" y="-20%" width="140%" height="160%" color-interpolation-filters="sRGB">'
            f'<feDropShadow dx="0" dy="{dy}" stdDeviation="{sd}" flood-color="{t["decor"]}" flood-opacity="{t["shadow"]}"/></filter>')


# ---------------------------------------------------------------- hero
def blueprint(svg, t, x, y, size):
    """The site's hero artwork: interface, application and infrastructure layers, each with an AI cube."""
    svg.defs.append(grid_pattern('bp-grid', t, 24, t['page'], 1))
    svg.defs.append(drop_shadow('bp-shadow', t))
    svg.defs.append(drop_shadow('bp-cube', t, 2, 1.5))
    s = size / 340
    g = [f'<g transform="translate({x:g} {y:g}) scale({s:g})">',
         f'<rect x="2" y="2" width="336" height="336" fill="url(#bp-grid)" stroke="{t["line"]}"/>',
         f'<path d="M2 18V2h16m304 0h16v16M2 322v16h16m304 0h16v-16" stroke="{t["accent"]}" stroke-width="1.35"/>',
         f'<g stroke="{t["accent"]}" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">']
    for ly, label, width in [(254, 'INFRASTRUCTURE', 84), (158, 'APPLICATION', None), (62, 'INTERFACE', None)]:
        svg.used[700].update(label)
        tl = f' textLength="{width}" lengthAdjust="spacingAndGlyphs"' if width else ''
        g.append(f'<path d="M170 {ly - 30} 264 {ly}v24l-94 30-94-30v-24Z" fill="url(#bp-grid)" filter="url(#bp-shadow)"/>')
        g.append(f'<g transform="translate(170 {ly})"><path d="m-94 0 94 30L94 0M0 30v24"/>'
                 f'<text transform="translate(-47 27) skewY(18)" y="4" text-anchor="middle" font-size="10.5" font-weight="700" '
                 f'letter-spacing=".6" stroke="none" fill="{t["accent"]}"{tl}>{label}</text>'
                 f'<path d="M0-10 30 0 0 10-30 0Z" stroke="{t["decor"]}" stroke-width="1"/>'
                 f'<g filter="url(#bp-cube)" stroke="none"><path d="M-22-17 0-10V7L-22 0Z" fill="{t["panel"]}"/>'
                 f'<path d="M0-10 22-17V0L0 7Z" fill="{t["tint"]}"/><path d="M0-24 22-17 0-10-22-17Z" fill="{t["page"]}"/></g>'
                 f'<text transform="translate(11 -5) skewY(-18)" y="3.5" text-anchor="middle" font-size="10" font-weight="700" '
                 f'fill="{t["accent"]}" stroke="none">AI</text></g>')
        svg.used[700].update('AI')
    g.append('</g></g>')
    svg.add(''.join(g))


def build_hero(fonts, t, portrait):
    W, H = 840, 568
    h = HERO
    title = (f'{h["name"]} — {h["role"]}, {h["location"]}. {" ".join(h["headline"])} {h["accent"]} '
             + ' · '.join(f'{v} {l}' for v, l in h['stats']))
    svg = Svg(fonts, W, H, title, t)
    svg.add(f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="16" fill="{t["page"]}" stroke="{t["line"]}"/>')
    x = 40
    # overline
    svg.add(f'<path d="M{x} 59.5h32" stroke="{t["accent"]}"/>')
    svg.text(x + 44, 64, h['overline'], 13, 600, t['accent'], spacing=2.1, upper=True)
    # portrait + identity
    svg.defs.append('<clipPath id="portrait"><circle cx="76" cy="124" r="36"/></clipPath>')
    svg.add(f'<circle cx="76" cy="124" r="36" fill="{t["tint"]}"/>')
    svg.add(f'<image href="{portrait}" x="40" y="88" width="72" height="72" clip-path="url(#portrait)" preserveAspectRatio="xMidYMid slice"/>')
    svg.add(f'<circle cx="76" cy="124" r="36" stroke="{t["line"]}"/>')
    svg.text(128, 119, h['name'], 22, 700, t['ink'], spacing=-.4)
    role_w = fonts.width(h['role'], 14, 500)
    svg.text(128, 144, h['role'], 14, 500, t['sub'])
    svg.text(128 + role_w + 6, 144, '·', 14, 700, t['accent'])
    svg.text(128 + role_w + 16, 144, h['location'], 14, 500, t['sub'])
    # availability pill
    pw = fonts.width(h['availability'], 14, 600) + 44
    svg.add(f'<rect x="{x}.5" y="180.5" width="{pw:g}" height="35" rx="17.5" fill="{t["tint"]}" stroke="{t["line"]}"/>')
    svg.add(f'<circle cx="{x + 18}" cy="198" r="4" fill="{t["accent"]}"/>')
    svg.text(x + 30, 203, h['availability'], 14, 600, t['accent'])
    # headline
    y = 280
    for line in h['headline']:
        svg.text(x, y, line, 52, 700, t['ink'], spacing=-3)
        y += 56
    svg.text(x, y, h['accent'], 52, 700, t['accent'], spacing=-3)
    # artwork
    blueprint(svg, t, 492, 40, 308)
    # stats band
    by, bh = 416, 128
    svg.add(f'<rect x="{x}.5" y="{by}.5" width="{W - 2 * x - 1}" height="{bh}" rx="12" fill="{t["tint"]}" stroke="{t["line"]}"/>')
    cw = (W - 2 * x) / 3
    for i, (value, label) in enumerate(h['stats']):
        cx = x + i * cw
        if i:
            svg.add(f'<path d="M{cx:g} {by + 1}v{bh - 1}" stroke="{t["line"]}"/>')
        svg.text(cx + 24, by + 46, value, 38, 700, t['accent'], spacing=-1.8)
        for j, ln in enumerate(fonts.wrap(label, cw - 44, 13.5, 600)):
            svg.text(cx + 24, by + 70 + j * 18, ln, 13.5, 600, t['sub'])
    return svg.render()


# ---------------------------------------------------------------- process
def build_process(fonts, t, marks):
    W = 840
    pad, gap = 24, 30
    colw = (W - 2 * pad - 4 * gap) / 5
    inner = colw - 24
    title = 'My process: from spec to production. ' + ' → '.join(
        ' + '.join(f'{n["label"]} ({n["desc"].rstrip(".")})' for n in col) for col in PROCESS)

    def node_h(n):
        lines = fonts.wrap(n['label'], inner, 15, 700)
        desc = fonts.wrap(n['desc'], inner, 13, 500)
        return 12 + 16 + 6 + len(lines) * 19 + 4 + len(desc) * 18 + 10 + 28 + 12, lines, desc

    heights = [[node_h(n)[0] for n in col] for col in PROCESS]
    single = max(h[0] for h, col in zip(heights, PROCESS) if len(col) == 1)
    branch = max(max(h) for h, col in zip(heights, PROCESS) if len(col) == 2)
    vgap = 16
    track_h = max(single, branch * 2 + vgap)
    top = 92
    H = top + track_h + pad + 4
    svg = Svg(fonts, W, H, title, t)
    svg.defs.append(f'<pattern id="dots" width="16" height="16" patternUnits="userSpaceOnUse"><circle cx="8" cy="8" r="1" fill="{t["line"]}"/></pattern>')
    svg.defs.append(drop_shadow('node-shadow', t))
    svg.add(f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="12" fill="{t["tint"]}" stroke="{t["line"]}"/>')
    svg.add(f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="12" fill="url(#dots)"/>')
    svg.text(pad, 44, 'From spec to production', 13, 600, t['accent'], spacing=2.1, upper=True)
    svg.text(W - pad, 44, 'My process', 13, 600, t['quiet'], anchor='end', spacing=2.1, upper=True)
    svg.add(f'<path d="M{pad} 62.5H{W - pad}" stroke="{t["line"]}"/>')

    def draw_node(n, x, y, h):
        _, lines, desc = node_h(n)
        svg.add(f'<rect x="{x:g}" y="{y:g}" width="{colw:g}" height="{h:g}" fill="{t["panel"]}" stroke="{t["line"]}" filter="url(#node-shadow)"/>')
        cy = y + 12 + 13
        svg.text(x + 12, cy, n['id'], 12, 600, t['accent'], spacing=.3)
        cy += 6
        for ln in lines:
            cy += 19
            svg.text(x + 12, cy, ln, 15, 700, t['ink'])
        cy += 4
        for ln in desc:
            cy += 18
            svg.text(x + 12, cy, ln, 13, 500, t['sub'])
        iy = y + h - 12 - 28
        for k, b in enumerate(n['brands']):
            ix = x + 12 + k * 34
            svg.add(f'<rect x="{ix + .5:g}" y="{iy + .5:g}" width="28" height="28" fill="{t["page"]}" stroke="{t["line"]}"/>')
            svg.add(brand_svg(marks, b, ix + 6, iy + 6, 17, t['accent']))

    mid = top + track_h / 2
    a = t['accent']
    for c, col in enumerate(PROCESS):
        x = pad + c * (colw + gap)
        if len(col) == 1:
            draw_node(col[0], x, mid - single / 2, single)
        else:
            y1, y2 = mid - vgap / 2 - branch, mid + vgap / 2
            draw_node(col[0], x, y1, branch)
            draw_node(col[1], x, y2, branch)
        if c < len(PROCESS) - 1:
            x0, x1 = x + colw, x + colw + gap
            xm = (x0 + x1) / 2
            nxt = PROCESS[c + 1]
            ya, yb = mid - vgap / 2 - branch / 2, mid + vgap / 2 + branch / 2
            if len(nxt) == 2:  # split
                svg.add(f'<path d="M{x0:g} {mid:g}H{xm:g}M{xm:g} {ya:g}V{yb:g}M{xm:g} {ya:g}H{x1 - 2:g}M{xm:g} {yb:g}H{x1 - 2:g}" stroke="{a}"/>')
                svg.add(f'<circle cx="{xm:g}" cy="{mid:g}" r="3" fill="{a}"/>')
                ends = [ya, yb]
            elif len(col) == 2:  # join
                svg.add(f'<path d="M{x0:g} {ya:g}H{xm:g}M{x0:g} {yb:g}H{xm:g}M{xm:g} {ya:g}V{yb:g}M{xm:g} {mid:g}H{x1 - 2:g}" stroke="{a}"/>')
                svg.add(f'<circle cx="{xm:g}" cy="{mid:g}" r="3" fill="{a}"/>')
                ends = [mid]
            else:
                svg.add(f'<path d="M{x0:g} {mid:g}H{x1 - 2:g}" stroke="{a}"/>')
                ends = [mid]
            for ey in ends:
                svg.add(f'<path d="m{x1 - 6:g} {ey - 4:g} 4 4-4 4" stroke="{a}" stroke-linecap="round" stroke-linejoin="round"/>')
    return svg.render()


# ---------------------------------------------------------------- project cards
CARD_W = 420


def tag_rows(fonts, tags, maxw):
    rows, cur, cw = [], [], 0
    for tag in tags:
        w = fonts.width(tag.upper(), 11, 600, 1) + 20
        if cur and cw + 6 + w > maxw:
            rows.append(cur)
            cur, cw = [], 0
        cur.append((tag, w))
        cw += (6 if cw else 0) + w
    if cur:
        rows.append(cur)
    return rows


def card_layout(fonts, a):
    inner = CARD_W - 40
    label = fonts.wrap(a['label'], inner, 14, 600)
    title = fonts.wrap(a['title'], inner - 24, 22, 700)
    rows = tag_rows(fonts, a['tags'], inner)
    # Mirrors the vertical steps in build_card.
    y = 20 + 278 + 22 + 58 + 6 + len(label) * 20 + 14 + len(title) * 28 + 26 + 18 + len(rows) * 30
    return dict(label=label, title=title, rows=rows, height=y + 56)


def build_card(fonts, t, a, idx, shot, height):
    lay = card_layout(fonts, a)
    n = f'{idx + 1:02d}'
    title = f'{n} {a["title"]} — {a["descriptor"]}. {a["metric"]} {a["label"]}. Opens the case study.'
    svg = Svg(fonts, CARD_W, height, title, t)
    svg.add(f'<rect x=".5" y=".5" width="{CARD_W - 1}" height="{height - 1}" rx="12" fill="{t["panel"]}" stroke="{t["line"]}"/>')
    # screenshot in the site's browser-window frame
    sx, sy, sw, sh = 20, 20, CARD_W - 40, 278
    svg.defs.append(grid_pattern('shot-grid', t, 20))
    svg.defs.append(f'<clipPath id="shot-clip"><rect x="{sx}" y="{sy}" width="{sw}" height="{sh}" rx="8"/></clipPath>')
    svg.defs.append(f'<filter id="frame-shadow" x="-10%" y="-10%" width="120%" height="130%"><feDropShadow dx="0" dy="10" stdDeviation="9" flood-color="#000" flood-opacity=".25"/></filter>')
    svg.add(f'<rect x="{sx}.5" y="{sy}.5" width="{sw - 1}" height="{sh - 1}" rx="8" fill="{t["tint"]}" stroke="{t["line"]}"/>')
    svg.add(f'<rect x="{sx}" y="{sy}" width="{sw}" height="{sh}" fill="url(#shot-grid)" clip-path="url(#shot-clip)"/>')
    fx, fy, fw = sx + 16, sy + 16, sw - 32
    ih = round(fw * 10 / 16)
    fh = 30 + ih
    svg.defs.append(f'<clipPath id="frame-clip"><rect x="{fx}" y="{fy}" width="{fw}" height="{fh}" rx="8"/></clipPath>')
    svg.add(f'<rect x="{fx}" y="{fy}" width="{fw}" height="{fh}" rx="8" fill="{t["page"]}" filter="url(#frame-shadow)"/>')
    svg.add(f'<g clip-path="url(#frame-clip)"><image href="{shot}" x="{fx}" y="{fy + 30}" width="{fw}" height="{ih}" preserveAspectRatio="xMidYMin slice"/></g>')
    svg.add(f'<path d="M{fx} {fy + 29.5}H{fx + fw}" stroke="{t["line"]}"/>')
    svg.add(f'<rect x="{fx}.5" y="{fy}.5" width="{fw - 1}" height="{fh - 1}" rx="8" stroke="{t["line"]}"/>')
    for k, c in enumerate((t['accent'], t['decor'], t['line'])):
        svg.add(f'<circle cx="{fx + 14 + k * 10}" cy="{fy + 15}" r="3" fill="{c}"/>')
    svg.text(fx + fw - 12, fy + 19.5, a['title'], 11.5, 600, t['quiet'], anchor='end')
    # copy
    x = 20
    y = sy + sh + 22
    svg.text(x, y + 14, f'/{n}', 13, 600, t['quiet'], spacing=2)
    svg.add(f'<g transform="translate({CARD_W - 40} {y})" stroke="{t["accent"]}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
            f'<path d="M5 15 15 5M7 5h8v8"/></g>')
    y += 44 + 14
    svg.text(x, y, a['metric'], 40, 700, t['accent'], spacing=-1.5)
    y += 6
    for ln in lay['label']:
        y += 20
        svg.text(x, y, ln, 14, 600, t['sub'])
    y += 14
    for ln in lay['title']:
        y += 28
        svg.text(x, y, ln, 22, 700, t['ink'], spacing=-.5)
    y += 26
    svg.text(x, y, a['descriptor'], 14, 500, t['quiet'])
    y += 18
    for row in lay['rows']:
        tx = x
        for tag, w in row:
            flag = tag in ('AI', 'SDD')
            fill, stroke, col = (t['accent'], t['accent'], t['onaccent']) if flag else (t['tint'], t['line'], t['sub'])
            svg.add(f'<rect x="{tx + .5:g}" y="{y + .5:g}" width="{w - 1:g}" height="23" rx="11.5" fill="{fill}" stroke="{stroke}"/>')
            svg.text(tx + 10, y + 16, tag, 11, 600, col, spacing=1, upper=True)
            tx += w + 6
        y += 30
    # call to action, pinned to the bottom so cards side by side line up
    cy = height - 26
    svg.add(f'<path d="M{x} {cy - 26.5}H{CARD_W - x}" stroke="{t["line"]}"/>')
    cta = 'Read the case study'
    svg.text(x, cy, cta, 14, 700, t['accent'])
    ax = x + fonts.width(cta, 14, 700) + 8
    svg.add(f'<path d="M{ax:g} {cy - 5}h12m-4.5-4.5L{ax + 12:g} {cy - 5}l-4.5 4.5" stroke="{t["accent"]}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>')
    return svg.render()


# ---------------------------------------------------------------- stack
def build_stack(fonts, t, marks):
    W, pad, lab = 840, 24, 160
    tile_h, gap = 40, 10
    maxw = W - pad - (pad + lab)
    groups = []
    for group, names in STACK:
        rows, cur, cw = [], [], 0
        for name in names:
            w = fonts.width(name, 14, 600) + 14 + 20 + 10 + 14
            if cur and cw + gap + w > maxw:
                rows.append(cur)
                cur, cw = [], 0
            cur.append((name, w))
            cw += (gap if cw else 0) + w
        rows.append(cur)
        groups.append((group, rows))
    H = pad + sum(len(r) * (tile_h + gap) - gap + 28 for _, r in groups) + pad - 4
    title = 'Stack. ' + ' '.join(f'{g}: {", ".join(n)}.' for g, n in STACK)
    svg = Svg(fonts, W, H, title, t)
    svg.add(f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="12" fill="{t["page"]}" stroke="{t["line"]}"/>')
    y = pad
    for i, (group, rows) in enumerate(groups):
        if i:
            svg.add(f'<path d="M{pad} {y - 14.5}H{W - pad}" stroke="{t["line"]}"/>')
        svg.text(pad, y + 25, group, 13, 600, t['accent'], spacing=2.1, upper=True)
        for row in rows:
            x = pad + lab
            for name, w in row:
                svg.add(f'<rect x="{x + .5:g}" y="{y + .5:g}" width="{w - 1:g}" height="{tile_h - 1}" rx="10" fill="{t["panel"]}" stroke="{t["line"]}"/>')
                svg.add(brand_svg(marks, TOOL_BRANDS[name], x + 14, y + 10, 19, t['accent']))
                svg.text(x + 14 + 19 + 10, y + 25, name, 14, 600, t['ink'])
                x += w + gap
            y += tile_h + gap
        y += 28 - gap
    return svg.render()


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--site', required=True)
    ap.add_argument('--fonts', required=True)
    args = ap.parse_args()

    fonts = Fonts(args.fonts)
    with open(os.path.join(args.site, 'lib', 'brand-marks.json')) as fh:
        marks = json.load(fh)
    portrait = jpeg_data_uri(os.path.join(args.site, 'public', 'gustavo-sanchez.webp'), 144, 80)
    shots = {a['slug']: jpeg_data_uri(os.path.join(args.site, 'public', 'projects', a['image']), 720, 68) for a in ARTIFACTS}
    card_h = max(card_layout(fonts, a)['height'] for a in ARTIFACTS)

    os.makedirs(OUT, exist_ok=True)
    out = {}
    for mode, t in THEMES.items():
        out[f'hero-{mode}.svg'] = build_hero(fonts, t, portrait)
        out[f'process-{mode}.svg'] = build_process(fonts, t, marks)
        out[f'stack-{mode}.svg'] = build_stack(fonts, t, marks)
        for i, a in enumerate(ARTIFACTS):
            out[f'card-{i + 1:02d}-{mode}.svg'] = build_card(fonts, t, a, i, shots[a['slug']], card_h)
    for name, content in out.items():
        with open(os.path.join(OUT, name), 'w') as fh:
            fh.write(content)
        print(f'{name:24} {math.ceil(len(content.encode()) / 1024):>4} KB')


if __name__ == '__main__':
    main()
