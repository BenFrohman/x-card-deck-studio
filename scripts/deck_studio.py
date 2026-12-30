#!/usr/bin/env python3
"""X Card Deck Studio (GBS Playbook 06) - render a 5-card 1600x1050 X carousel from a deck.json spec.

Usage:
  python3 scripts/deck_studio.py examples/playbook06-deck.json --out cards/
  python3 scripts/deck_studio.py examples/playbook06-deck.json --out /tmp/deck --json
  python3 scripts/deck_studio.py --list-fonts

Requires Pillow (pip install -r requirements.txt). Paths inside deck.json are
resolved relative to the deck.json file, then relative to the repository root.
Exit codes: 0 rendered (no overflow), 1 overflow/clipping detected, 2 bad spec.
"""
import argparse
import glob
import json
import os
import re
import sys

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
except ImportError:  # pragma: no cover
    sys.stderr.write("deck_studio.py needs Pillow: pip install -r requirements.txt\n")
    sys.exit(2)

VERSION = "1.0.0"
W, H = 1600, 1050
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULT_THEME = {
    "bg": "#08090B",
    "fg": "#F4F6F8",
    "chrome": "#A6B0BD",
    "divider": "#1E232B",
    "panel": "#0C0E11",
    "muted": "#7C8794",
    "accent": "#10B981",
    "accent_hi": "#34D399",
}

LAYOUTS = ("cover", "bullets", "grid", "compare", "code", "quickstart")


class SpecError(Exception):
    pass


# ---------------------------------------------------------------- fonts
FONT_DIRS = [
    "/usr/share/fonts", "/usr/local/share/fonts", os.path.expanduser("~/.fonts"),
    os.path.expanduser("~/.local/share/fonts"),
    "/System/Library/Fonts", "/System/Library/Fonts/Supplemental", "/Library/Fonts",
    os.path.expanduser("~/Library/Fonts"),
    "C:\\Windows\\Fonts",
]
# (family key, weight) -> candidate file names, best first
FONT_CANDIDATES = {
    ("sans", "regular"): ["Inter-Regular.ttf", "SpaceGrotesk-Regular.ttf", "SpaceGrotesk-VariableFont_wght.ttf",
                          "Inter-VariableFont_opsz,wght.ttf", "IBMPlexSans-Regular.ttf",
                          "LiberationSans-Regular.ttf", "DejaVuSans.ttf", "Arial.ttf", "Helvetica.ttc",
                          "NotoSans-Regular.ttf", "arial.ttf"],
    ("sans", "medium"): ["Inter-Medium.ttf", "SpaceGrotesk-Medium.ttf", "SpaceGrotesk-VariableFont_wght.ttf", "IBMPlexSans-Medium.ttf",
                         "LiberationSans-Regular.ttf", "DejaVuSans.ttf"],
    ("sans", "semibold"): ["Inter-SemiBold.ttf", "SpaceGrotesk-SemiBold.ttf", "SpaceGrotesk-VariableFont_wght.ttf", "IBMPlexSans-SemiBold.ttf",
                           "LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf"],
    ("sans", "bold"): ["Inter-Bold.ttf", "SpaceGrotesk-Bold.ttf", "SpaceGrotesk-VariableFont_wght.ttf", "IBMPlexSans-Bold.ttf",
                       "LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf", "Arial Bold.ttf", "arialbd.ttf",
                       "NotoSans-Bold.ttf"],
    ("mono", "regular"): ["IBMPlexMono-Regular.ttf", "JetBrainsMono-Regular.ttf", "DejaVuSansMono.ttf",
                          "LiberationMono-Regular.ttf", "Menlo.ttc", "SFNSMono.ttf", "consola.ttf",
                          "NotoSansMono-Regular.ttf"],
    ("mono", "medium"): ["IBMPlexMono-Medium.ttf", "JetBrainsMono-Medium.ttf", "DejaVuSansMono.ttf",
                         "LiberationMono-Regular.ttf"],
    ("mono", "bold"): ["IBMPlexMono-SemiBold.ttf", "IBMPlexMono-Bold.ttf", "DejaVuSansMono-Bold.ttf",
                       "LiberationMono-Bold.ttf", "consolab.ttf"],
}
VAR_WEIGHT = {"regular": b"Regular", "medium": b"Medium", "semibold": b"SemiBold", "bold": b"Bold"}


def _index_fonts():
    idx = {}
    for d in FONT_DIRS:
        if not os.path.isdir(d):
            continue
        for p in glob.glob(os.path.join(d, "**", "*"), recursive=True):
            if p.lower().endswith((".ttf", ".otf", ".ttc")):
                idx.setdefault(os.path.basename(p), p)
    return idx


class Fonts:
    """Font discovery across Linux/macOS/Windows with a clean fallback to Pillow's default."""

    def __init__(self, overrides=None):
        self.index = _index_fonts()
        self.overrides = overrides or {}
        self.cache = {}
        self.used = {}

    def path_for(self, family, weight):
        ov = self.overrides.get(family)
        if ov and os.path.isfile(ov):
            return ov
        order = [weight] + [w for w in ("semibold", "medium", "bold", "regular") if w != weight]
        for w in order:
            for name in FONT_CANDIDATES.get((family, w), []):
                if name in self.index:
                    return self.index[name]
        # last resort: any sans/mono looking font on the system
        for name, p in sorted(self.index.items()):
            low = name.lower()
            if family == "mono" and "mono" in low:
                return p
            if family == "sans" and "mono" not in low and "serif" not in low:
                return p
        return None

    def get(self, family, weight, size):
        key = (family, weight, int(size))
        if key in self.cache:
            return self.cache[key]
        path = self.path_for(family, weight)
        font = None
        if path:
            try:
                font = ImageFont.truetype(path, int(size))
                if "Variable" in os.path.basename(path) or "variable" in path.lower():
                    try:
                        names = font.get_variation_names()
                        want = VAR_WEIGHT.get(weight, b"Regular")
                        if want in names:
                            font.set_variation_by_name(want)
                        elif weight == "semibold" and b"Bold" in names:
                            font.set_variation_by_name(b"Bold")
                    except Exception:
                        pass
            except Exception:
                font = None
        if font is None:
            try:
                font = ImageFont.load_default(size=int(size))
            except TypeError:  # very old Pillow
                font = ImageFont.load_default()
            path = "<pillow-default>"
        self.used[(family, weight)] = path
        self.cache[key] = font
        return font


# ---------------------------------------------------------------- helpers
def hex2rgb(s):
    s = s.lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6 or not re.fullmatch(r"[0-9a-fA-F]{6}", s):
        raise SpecError("bad color: %r" % s)
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def resolve(path, base):
    if os.path.isabs(path):
        return path
    for cand in (os.path.join(base, path), os.path.join(ROOT, path)):
        if os.path.exists(cand):
            return cand
    return os.path.join(base, path)


def slugify(s):
    s = re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")
    return s or "card"


class Ctx:
    def __init__(self, spec, base, strict=True):
        self.spec = spec
        self.base = base
        t = dict(DEFAULT_THEME)
        t.update(spec.get("theme", {}) or {})
        self.theme = {k: hex2rgb(v) for k, v in t.items()}
        self.fonts = Fonts(spec.get("fonts"))
        self.warnings = []
        self.strict = strict
        self.card = ""

    def c(self, name):
        return self.theme.get(name, hex2rgb(name) if name.startswith("#") else self.theme["fg"])

    def warn(self, msg):
        self.warnings.append("%s: %s" % (self.card, msg))

    def f(self, family, weight, size):
        return self.fonts.get(family, weight, size)


def text_w(draw, s, font):
    return draw.textlength(s, font=font)


def tracked_w(draw, s, font, tracking):
    if not s:
        return 0
    return sum(draw.textlength(ch, font=font) for ch in s) + tracking * (len(s) - 1)


def draw_tracked(draw, xy, s, font, fill, tracking=0, anchor_right=None):
    x, y = xy
    if anchor_right is not None:
        x = anchor_right - tracked_w(draw, s, font, tracking)
    for ch in s:
        draw.text((x, y), ch, font=font, fill=fill)
        x += draw.textlength(ch, font=font) + tracking
    return x


def wrap(draw, text, font, max_w):
    """Word wrap; long unbreakable tokens are broken by character."""
    lines = []
    for para in str(text).split("\n"):
        words = para.split(" ")
        cur = ""
        for w in words:
            trial = w if not cur else cur + " " + w
            if draw.textlength(trial, font=font) <= max_w:
                cur = trial
                continue
            if cur:
                lines.append(cur)
            cur = w
            while draw.textlength(cur, font=font) > max_w and len(cur) > 1:
                k = len(cur) - 1
                while k > 1 and draw.textlength(cur[:k], font=font) > max_w:
                    k -= 1
                lines.append(cur[:k])
                cur = cur[k:]
        lines.append(cur)
    return lines


def fit_text(ctx, draw, text, family, weight, size, max_w, max_lines, min_size=None):
    """Shrink font until wrapped text fits max_lines and width; warn if it cannot."""
    min_size = min_size or max(12, int(size * 0.6))
    s = size
    while True:
        font = ctx.f(family, weight, s)
        lines = wrap(draw, text, font, max_w)
        if len(lines) <= max_lines and all(draw.textlength(l, font=font) <= max_w for l in lines):
            return font, lines, s
        if s <= min_size:
            ctx.warn("text overflow: %r does not fit %d line(s) at %dpx" % (str(text)[:60], max_lines, s))
            return font, lines[:max_lines], s
        s -= 2


def line_h(font, factor=1.3):
    asc, desc = font.getmetrics()
    return int((asc + desc) * factor)


def draw_lines(draw, xy, lines, font, fill, lh):
    x, y = xy
    for l in lines:
        draw.text((x, y), l, font=font, fill=fill)
        y += lh
    return y


def guard_box(ctx, box, label):
    x0, y0, x1, y1 = box
    if x0 < 40 or y0 < 30 or x1 > W - 40 or y1 > H - 30:
        ctx.warn("%s clipped at card edge: %s" % (label, [int(v) for v in box]))


# ---------------------------------------------------------------- chrome
def frame(ctx, d, img, top_right, footer_left, footer_right):
    fg, ch, dv = ctx.c("fg"), ctx.c("chrome"), ctx.c("divider")
    # corner brackets
    L, m = 34, 30
    for (x, y, sx, sy) in ((m, m, 1, 1), (W - m, m, -1, 1), (m, H - m, 1, -1), (W - m, H - m, -1, -1)):
        d.line([(x, y), (x + sx * L, y)], fill=ctx.c("accent_hi"), width=2)
        d.line([(x, y), (x, y + sy * L)], fill=ctx.c("accent_hi"), width=2)
    mono = ctx.f("mono", "regular", 19)
    draw_tracked(d, (84, 52), ctx.spec.get("brand", "GBS // SVEN"), mono, fg, 4)
    if top_right:
        draw_tracked(d, (0, 52), top_right, mono, ch, 4, anchor_right=W - 84)
    d.line([(84, H - 104), (W - 84, H - 104)], fill=dv, width=1)
    if footer_left:
        draw_tracked(d, (84, H - 82), footer_left, mono, ch, 3)
    if footer_right:
        draw_tracked(d, (0, H - 82), footer_right, mono, ch, 3, anchor_right=W - 84)


def panel(ctx, d, box, outline=None, fill=None, width=1):
    d.rectangle(box, fill=fill or ctx.c("panel"), outline=outline or ctx.c("divider"), width=width)


def heading(ctx, d, card, y=132):
    """Eyebrow + title used by content cards. Returns y below the title."""
    eb = card.get("eyebrow", "")
    x = 84
    if eb:
        mono = ctx.f("mono", "regular", 22)
        draw_tracked(d, (x, y), eb, mono, ctx.c("chrome"), 3)
        y += 44
    title = card.get("title", "")
    if title:
        font, lines, _ = fit_text(ctx, d, title, "sans", "semibold", card.get("title_size", 62), W - 168, 2)
        lh = line_h(font, 1.12)
        y = draw_lines(d, (x, y), lines, font, ctx.c("fg"), lh)
        y += 26
    return y


# ---------------------------------------------------------------- hero blend
def blend_hero(ctx, img, hero_path, box, fade=0.22):
    """Paste hero portrait into box with a seamless vignette fading its edges into bg."""
    x0, y0, x1, y1 = [int(v) for v in box]
    bw, bh = x1 - x0, y1 - y0
    hero = Image.open(hero_path).convert("RGB")
    scale = max(bw / hero.width, bh / hero.height)
    hero = hero.resize((max(1, int(hero.width * scale)), max(1, int(hero.height * scale))), Image.LANCZOS)
    # center crop
    cx = (hero.width - bw) // 2
    cy = (hero.height - bh) // 2
    hero = hero.crop((cx, cy, cx + bw, cy + bh))
    # lift near-black background of the portrait to the theme bg so no rectangle shows
    bg = ctx.c("bg")
    px = hero.load()
    # build mask: 1 in the middle, 0 at the edges (smoothstep on distance to each edge)
    mask = Image.new("L", (bw, bh), 255)
    mp = mask.load()
    fx, fy = max(1, int(bw * fade)), max(1, int(bh * fade * 0.7))
    fb = max(1, int(bh * 0.16))

    def sstep(t):
        t = max(0.0, min(1.0, t))
        return t * t * (3 - 2 * t)

    for yy in range(bh):
        vy = min(sstep(yy / fy), sstep((bh - 1 - yy) / fb))
        for xx in range(bw):
            vx = min(sstep(xx / fx), sstep((bw - 1 - xx) / (fx * 0.6)))
            mp[xx, yy] = int(255 * vx * vy)
    mask = mask.filter(ImageFilter.GaussianBlur(6))
    base = img.crop((x0, y0, x1, y1))
    img.paste(Image.composite(hero, base, mask), (x0, y0))
    # ensure the portrait's own black blends: nothing else needed since mask hits 0 at edges
    del px, bg


# ---------------------------------------------------------------- layouts
def layout_cover(ctx, img, d, card):
    hero = card.get("hero") or ctx.spec.get("hero")
    if hero:
        hp = resolve(hero, ctx.base)
        if os.path.exists(hp):
            blend_hero(ctx, img, hp, card.get("hero_box", [860, 40, 1560, 1000]), card.get("hero_fade", 0.24))
        else:
            ctx.warn("hero portrait not found: %s" % hero)
    frame(ctx, d, img, card.get("top_right", ""), card.get("footer_left", ctx.spec.get("footer_left", "")),
          card.get("footer_right", ""))
    x = 84
    y = 214
    series = card.get("series", "")
    if series:
        mono = ctx.f("mono", "regular", 22)
        tw = tracked_w(d, series, mono, 3)
        d.rectangle([x, y, x + tw + 44, y + 54], outline=ctx.c("accent"), width=1)
        draw_tracked(d, (x + 22, y + 14), series, mono, ctx.c("fg"), 3)
        y += 92
    title = card.get("title", "")
    lines_in = title if isinstance(title, list) else [title]
    size = card.get("title_size", 104)
    max_w = card.get("title_width", 800)
    fonts_lines = []
    for i, t in enumerate(lines_in):
        font, ls, _ = fit_text(ctx, d, t, "sans", "bold", size, max_w, 1)
        fonts_lines.append((font, ls[0] if ls else "", i))
    for font, t, i in fonts_lines:
        col = ctx.c("chrome") if i in card.get("accent_lines", []) else ctx.c("fg")
        d.text((x, y), t, font=font, fill=col)
        y += line_h(font, 1.02)
    y += 26
    sub = card.get("subtitle", "")
    if sub:
        font, ls, _ = fit_text(ctx, d, sub, "sans", "regular", 34, card.get("subtitle_width", 720), 3)
        y = draw_lines(d, (x, y), ls, font, ctx.c("fg"), line_h(font, 1.32))
        y += 30
    chips = card.get("chips", [])
    if chips:
        mono = ctx.f("mono", "regular", 18)
        cx = x
        for chp in chips:
            tw = tracked_w(d, chp, mono, 2)
            d.rectangle([cx, y, cx + tw + 30, y + 44], outline=ctx.c("divider"), width=1)
            draw_tracked(d, (cx + 15, y + 11), chp, mono, ctx.c("chrome"), 2)
            cx += tw + 30 + 12
        if cx - 12 > x + max_w + 40:
            ctx.warn("chips overflow cover width")
    cap = card.get("hero_caption")
    if cap:
        mono_b = ctx.f("sans", "bold", 34)
        mono = ctx.f("mono", "regular", 17)
        rx = W - 96
        if len(cap) > 1:
            draw_tracked(d, (0, 884), cap[1], mono, ctx.c("chrome"), 4, anchor_right=rx)
        draw_tracked(d, (0, 838), cap[0], mono_b, ctx.c("fg"), 6, anchor_right=rx)


def aside_block_height(ctx, d, b, max_w):
    h = 0
    if b.get("label"):
        h += 38
    if b.get("value"):
        vf = ctx.f("sans", "bold", 54)
        h += line_h(vf, 1.1) + 10
    for ln in b.get("lines", []):
        lf = ctx.f("mono" if b.get("mono_lines") else "sans", "regular", 21 if b.get("mono_lines") else 24)
        h += line_h(lf, 1.35) * len(wrap(d, ln, lf, max_w))
    return h


def layout_bullets(ctx, img, d, card):
    frame(ctx, d, img, card.get("top_right", ""), card.get("footer_left", ctx.spec.get("footer_left", "")),
          card.get("footer_right", ""))
    y0 = heading(ctx, d, card)
    items = card.get("items", [])
    aside = card.get("aside")
    x0, x1 = 84, (960 if aside else W - 84)
    top, bot = y0 + 6, H - 140
    panel(ctx, d, [x0, top, x1, bot])
    n = max(1, len(items))
    rh = (bot - top) / n
    num_font = ctx.f("sans", "bold", 50)
    for i, it in enumerate(items):
        ry = top + i * rh
        if i:
            d.line([(x0, ry), (x1, ry)], fill=ctx.c("divider"), width=1)
        num = it.get("n", "%02d" % (i + 1))
        d.text((x0 + 30, ry + rh / 2 - 34), num, font=num_font, fill=ctx.c("chrome"))
        tx = x0 + 130
        tw = x1 - tx - 30
        title_size, body_size = 30, 24
        while True:
            tf = ctx.f("sans", "semibold", title_size)
            bf = ctx.f("sans", "regular", body_size)
            tl = wrap(d, it.get("title", ""), tf, tw)
            bl = wrap(d, it.get("body", ""), bf, tw)
            th, bh_ = line_h(tf, 1.1), line_h(bf, 1.15)
            total = th + 6 + bh_ * len(bl)
            fits = (len(tl) <= 1 and len(bl) <= 2 and total <= rh - 20
                    and all(text_w(d, l, tf) <= tw for l in tl)
                    and all(text_w(d, l, bf) <= tw for l in bl))
            if fits or (title_size <= 20 and body_size <= 15):
                if not fits:
                    ctx.warn("bullet item %d overflow" % (i + 1))
                break
            title_size = max(20, title_size - 1)
            body_size = max(15, body_size - 1)
        yy = ry + (rh - total) / 2
        yy = draw_lines(d, (tx, yy), tl, tf, ctx.c("fg"), th) + 6
        draw_lines(d, (tx, yy), bl, bf, ctx.c("chrome"), bh_)
    if aside:
        ax0, ax1 = 990, W - 84
        blocks = aside.get("blocks", [])
        gap = 22
        bh_each = (bot - top - gap * (len(blocks) - 1)) / max(1, len(blocks))
        for j, b in enumerate(blocks):
            by = top + j * (bh_each + gap)
            emph = b.get("highlight", False)
            panel(ctx, d, [ax0, by, ax1, by + bh_each], outline=ctx.c("chrome") if emph else ctx.c("divider"))
            lbl = ctx.f("mono", "regular", 18)
            content_h = aside_block_height(ctx, d, b, ax1 - ax0 - 56)
            yy = by + max(26, (bh_each - content_h) / 2)
            if b.get("label"):
                draw_tracked(d, (ax0 + 28, yy), b["label"], lbl, ctx.c("chrome"), 3)
                yy += 38
            if b.get("value"):
                vf, vl, _ = fit_text(ctx, d, b["value"], "sans", "bold", 54, ax1 - ax0 - 56, 1)
                d.text((ax0 + 28, yy), vl[0], font=vf, fill=ctx.c("fg"))
                yy += line_h(vf, 1.1) + 10
            for ln in b.get("lines", []):
                lf, ll, _ = fit_text(ctx, d, ln, "mono" if b.get("mono_lines") else "sans", "regular",
                                     21 if b.get("mono_lines") else 24, ax1 - ax0 - 56, 2)
                yy = draw_lines(d, (ax0 + 28, yy), ll, lf, ctx.c("fg") if not b.get("mono_lines") else ctx.c("chrome"),
                                line_h(lf, 1.35))
            if yy > by + bh_each - 8:
                ctx.warn("aside block %d overflow" % (j + 1))


def grid_cell_height(ctx, d, c, max_w):
    h = 0
    if c.get("tag"):
        h += 38
    tf = ctx.f("sans", "semibold", 34)
    h += line_h(tf, 1.15) * min(2, len(wrap(d, c.get("title", ""), tf, max_w))) + 12
    if c.get("body"):
        bf = ctx.f("sans", "regular", 25)
        h += line_h(bf, 1.32) * len(wrap(d, c["body"], bf, max_w))
    if c.get("code"):
        cf = ctx.f("mono", "regular", 20)
        h += 6 + line_h(cf, 1.4) * len(c["code"])
    return h


def layout_grid(ctx, img, d, card):
    frame(ctx, d, img, card.get("top_right", ""), card.get("footer_left", ctx.spec.get("footer_left", "")),
          card.get("footer_right", ""))
    y0 = heading(ctx, d, card)
    cells = card.get("cells", [])
    cols = card.get("columns", 2)
    rows = (len(cells) + cols - 1) // cols
    gap = 24
    x0, x1 = 84, W - 84
    top, bot = y0 + 4, H - 140
    cw = (x1 - x0 - gap * (cols - 1)) / cols
    chh = (bot - top - gap * (rows - 1)) / max(1, rows)
    tagf = ctx.f("mono", "regular", 18)
    for i, c in enumerate(cells):
        r, k = divmod(i, cols)
        cx = x0 + k * (cw + gap)
        cy = top + r * (chh + gap)
        panel(ctx, d, [cx, cy, cx + cw, cy + chh])
        yy = cy + max(26, (chh - grid_cell_height(ctx, d, c, cw - 60)) / 2)
        if c.get("tag"):
            draw_tracked(d, (cx + 30, yy), c["tag"], tagf, ctx.c("chrome"), 3)
            yy += 38
        tf, tl, _ = fit_text(ctx, d, c.get("title", ""), "sans", "semibold", 34, cw - 60, 2)
        yy = draw_lines(d, (cx + 30, yy), tl, tf, ctx.c("fg"), line_h(tf, 1.15)) + 12
        if c.get("body"):
            bf, bl, _ = fit_text(ctx, d, c["body"], "sans", "regular", 25, cw - 60, 4)
            yy = draw_lines(d, (cx + 30, yy), bl, bf, ctx.c("chrome"), line_h(bf, 1.32))
        if c.get("code"):
            yy += 6
            cf = ctx.f("mono", "regular", 20)
            for ln in c["code"]:
                d.text((cx + 30, yy), ln, font=cf, fill=ctx.c("fg"))
                if d.textlength(ln, font=cf) > cw - 60:
                    ctx.warn("code line too wide in cell %d" % (i + 1))
                yy += line_h(cf, 1.4)
        if yy > cy + chh - 14:
            ctx.warn("grid cell %d content overflow" % (i + 1))


def layout_code(ctx, img, d, card):
    frame(ctx, d, img, card.get("top_right", ""), card.get("footer_left", ctx.spec.get("footer_left", "")),
          card.get("footer_right", ""))
    y0 = heading(ctx, d, card)
    top, bot = y0 + 4, H - 140
    cols = card.get("columns", [])
    gap = 24
    x0 = 84
    total_w = W - 168
    weights = [c.get("weight", 1) for c in cols]
    avail = total_w - gap * (len(cols) - 1)
    lbl = ctx.f("mono", "regular", 18)
    for c, wt in zip(cols, weights):
        cw = avail * wt / sum(weights)
        panel(ctx, d, [x0, top, x0 + cw, bot])
        yy = top + 26
        if c.get("label"):
            draw_tracked(d, (x0 + 30, yy), c["label"], lbl, ctx.c("chrome"), 3)
            yy += 44
        kind = c.get("kind", "code")
        if kind == "code":
            size = c.get("size", 21)
            cf = ctx.f("mono", "regular", size)
            lh = line_h(cf, 1.5)
            for ln in c.get("lines", []):
                col = ctx.c("muted") if ln.lstrip().startswith("#") else ctx.c("fg")
                # highlight leading prompt
                if ln.startswith("$ "):
                    d.text((x0 + 30, yy), "$", font=cf, fill=ctx.c("chrome"))
                    d.text((x0 + 30 + d.textlength("$ ", font=cf), yy), ln[2:], font=cf, fill=col)
                else:
                    d.text((x0 + 30, yy), ln, font=cf, fill=col)
                if d.textlength(ln, font=cf) > cw - 60:
                    ctx.warn("code line too wide: %r" % ln[:50])
                yy += lh
        elif kind == "checks":
            tf = ctx.f("sans", "semibold", 28)
            bf = ctx.f("sans", "regular", 23)
            items = c.get("items", [])
            rh = (bot - yy - 20) / max(1, len(items))
            for i, it in enumerate(items):
                ry = yy + i * rh
                if i:
                    d.line([(x0 + 30, ry), (x0 + cw - 30, ry)], fill=ctx.c("divider"), width=1)
                # check mark box
                bx, by = x0 + 30, ry + rh / 2 - 17
                d.rectangle([bx, by, bx + 34, by + 34], outline=ctx.c("chrome"), width=2)
                d.line([(bx + 8, by + 18), (bx + 15, by + 25), (bx + 27, by + 9)], fill=ctx.c("fg"), width=3)
                tx = bx + 56
                t_l = [it.get("title", "")]
                b_l = wrap(d, it.get("body", ""), bf, x0 + cw - 30 - tx) if it.get("body") else []
                th, bh2 = line_h(tf, 1.1), line_h(bf, 1.3)
                tot = th + (8 + bh2 * len(b_l) if b_l else 0)
                ty = ry + (rh - tot) / 2
                d.text((tx, ty), t_l[0], font=tf, fill=ctx.c("fg"))
                if d.textlength(t_l[0], font=tf) > x0 + cw - 30 - tx:
                    ctx.warn("check title too wide: %r" % t_l[0])
                ty += th + 8
                draw_lines(d, (tx, ty), b_l, bf, ctx.c("chrome"), bh2)
        if yy > bot - 10 and kind == "code":
            ctx.warn("code column overflow")
        x0 += cw + gap


def layout_compare(ctx, img, d, card):
    cols = []
    for side in ("left", "right"):
        s = card.get(side, {})
        cols.append({"label": s.get("label", ""), "kind": s.get("kind", "checks"), "items": s.get("items", []),
                     "lines": s.get("lines", []), "weight": s.get("weight", 1)})
    c2 = dict(card)
    c2["columns"] = cols
    layout_code(ctx, img, d, c2)


def rows_count(blocks, cols):
    return (len(blocks) + cols - 1) // cols


def layout_quickstart(ctx, img, d, card):
    frame(ctx, d, img, card.get("top_right", ""), card.get("footer_left", ctx.spec.get("footer_left", "GBS // SVEN")),
          card.get("footer_right", ""))
    y0 = heading(ctx, d, card)
    blocks = card.get("blocks", [])
    top = y0
    stats = card.get("stats", [])
    cta = card.get("cta")
    cta_h = 190 if cta else 0
    stats_h = 108 if stats else 0
    gap = 22
    bot_blocks = H - 140 - (cta_h + gap if cta else 0) - (stats_h + gap if stats else 0)
    cols = min(2, max(1, len(blocks)))
    wts = [bb.get("weight", 1) for bb in blocks[:cols]] if rows_count(blocks, cols) == 1 else [1] * cols
    rows = (len(blocks) + cols - 1) // cols
    x0, x1 = 84, W - 84
    avail_w = x1 - x0 - gap * (cols - 1)
    bh = (bot_blocks - top - gap * (rows - 1)) / max(1, rows)
    lbl = ctx.f("mono", "regular", 18)
    for i, b in enumerate(blocks):
        r, k = divmod(i, cols)
        widths = [avail_w * w / sum(wts) for w in wts]
        cw = widths[k]
        bx = x0 + sum(widths[:k]) + k * gap
        by = top + r * (bh + gap)
        panel(ctx, d, [bx, by, bx + cw, by + bh])
        yy = by + 20
        if b.get("label"):
            draw_tracked(d, (bx + 28, yy), b["label"], lbl, ctx.c("chrome"), 3)
            yy += 36
        size = b.get("size", 21)
        cf = ctx.f("mono", "regular", size)
        lh = line_h(cf, 1.36)
        for ln in b.get("lines", []):
            if ln.startswith("$ "):
                d.text((bx + 28, yy), "$", font=cf, fill=ctx.c("chrome"))
                d.text((bx + 28 + d.textlength("$ ", font=cf), yy), ln[2:], font=cf, fill=ctx.c("fg"))
            else:
                d.text((bx + 28, yy), ln, font=cf, fill=ctx.c("muted") if ln.lstrip().startswith("#") else ctx.c("fg"))
            if d.textlength(ln, font=cf) > cw - 56:
                ctx.warn("quickstart line too wide: %r" % ln[:50])
            yy += lh
        if yy > by + bh - 8:
            ctx.warn("quickstart block %d overflow" % (i + 1))
    y = bot_blocks + gap
    if stats:
        panel(ctx, d, [x0, y, x1, y + stats_h])
        sw = (x1 - x0) / len(stats)
        kf = ctx.f("mono", "regular", 17)
        for i, s in enumerate(stats):
            sx = x0 + i * sw
            if i:
                d.line([(sx, y + 22), (sx, y + stats_h - 22)], fill=ctx.c("divider"), width=1)
            draw_tracked(d, (sx + 28, y + 22), s.get("k", ""), kf, ctx.c("chrome"), 3)
            vf, vl, _ = fit_text(ctx, d, s.get("v", ""), "sans", "semibold", 30, sw - 50, 1)
            d.text((sx + 28, y + 54), vl[0], font=vf, fill=ctx.c("fg"))
        y += stats_h + gap
    if cta:
        d.rectangle([x0, y, x1, y + cta_h], outline=ctx.c("accent"), width=1, fill=ctx.c("panel"))
        hero = cta.get("hero") or ctx.spec.get("hero")
        text_right = x1 - 40
        if hero:
            hp = resolve(hero, ctx.base)
            if os.path.exists(hp):
                size = cta_h - 24
                blend_hero(ctx, img, hp, [x1 - size - 30, y + 12, x1 - 30, y + 12 + size], 0.3)
                text_right = x1 - size - 60
        yy = y + 26
        if cta.get("label"):
            draw_tracked(d, (x0 + 32, yy), cta["label"], lbl, ctx.c("chrome"), 3)
            yy += 40
        lines = cta.get("lines", [])
        for i, ln in enumerate(lines):
            f, ls, _ = fit_text(ctx, d, ln, "sans", "semibold", 34, text_right - x0 - 32, 1)
            d.text((x0 + 32, yy), ls[0], font=f, fill=ctx.c("fg") if i == len(lines) - 1 else ctx.c("fg"))
            yy += line_h(f, 1.22)
        if yy > y + cta_h - 8:
            ctx.warn("cta overflow")


RENDERERS = {
    "cover": layout_cover, "bullets": layout_bullets, "grid": layout_grid, "code": layout_code,
    "compare": layout_compare, "quickstart": layout_quickstart,
}


# ---------------------------------------------------------------- driver
def load_spec(path):
    try:
        with open(path, encoding="utf-8") as fh:
            spec = json.load(fh)
    except FileNotFoundError:
        raise SpecError("deck spec not found: %s" % path)
    except json.JSONDecodeError as e:
        raise SpecError("deck spec is not valid JSON: %s" % e)
    if not isinstance(spec, dict) or not isinstance(spec.get("cards"), list) or not spec["cards"]:
        raise SpecError("deck spec must be an object with a non-empty 'cards' list")
    size = spec.get("size", [W, H])
    if list(size) != [W, H]:
        raise SpecError("only 1600x1050 decks are supported (X carousel card size)")
    for i, c in enumerate(spec["cards"], 1):
        if c.get("layout") not in LAYOUTS:
            raise SpecError("card %d: unknown layout %r (use one of %s)" % (i, c.get("layout"), ", ".join(LAYOUTS)))
    return spec


def card_filename(i, card):
    slug = card.get("slug") or card.get("id") or card.get("layout")
    return "card_%02d_%s.png" % (i, slugify(slug))


def render(spec_path, out_dir, strict=True):
    spec = load_spec(spec_path)
    base = os.path.dirname(os.path.abspath(spec_path))
    ctx = Ctx(spec, base, strict)
    os.makedirs(out_dir, exist_ok=True)
    outputs = []
    for i, card in enumerate(spec["cards"], 1):
        name = card_filename(i, card)
        ctx.card = name
        img = Image.new("RGB", (W, H), ctx.c("bg"))
        d = ImageDraw.Draw(img)
        RENDERERS[card["layout"]](ctx, img, d, card)
        path = os.path.join(out_dir, name)
        img.save(path, "PNG", optimize=True)
        outputs.append(path)
    return outputs, ctx


def main(argv=None):
    ap = argparse.ArgumentParser(description="Render a 5-card 1600x1050 X carousel deck from deck.json (Pillow).")
    ap.add_argument("spec", nargs="?", help="path to deck.json")
    ap.add_argument("--out", default="cards", help="output directory (default: cards)")
    ap.add_argument("--json", action="store_true", help="print a JSON report")
    ap.add_argument("--list-fonts", action="store_true", help="show which fonts would be used")
    ap.add_argument("--version", action="version", version="deck_studio " + VERSION)
    a = ap.parse_args(argv)
    if a.list_fonts:
        f = Fonts()
        for fam in ("sans", "mono"):
            for w in ("regular", "medium", "semibold", "bold"):
                f.get(fam, w, 20)
        for (fam, w), p in sorted(f.used.items()):
            print("%-5s %-9s %s" % (fam, w, os.path.basename(p)))
        return 0
    if not a.spec:
        ap.print_usage(sys.stderr)
        return 2
    try:
        outputs, ctx = render(a.spec, a.out)
    except SpecError as e:
        sys.stderr.write("error: %s\n" % e)
        return 2
    ok = not ctx.warnings
    report = {"ok": ok, "cards": [os.path.basename(p) for p in outputs], "size": [W, H],
              "warnings": ctx.warnings,
              "fonts": {"%s-%s" % k: os.path.basename(v) for k, v in sorted(ctx.fonts.used.items())}}
    if a.json:
        print(json.dumps(report, indent=2))
    else:
        print("X CARD DECK STUDIO // render")
        for p in outputs:
            print("  wrote %s" % p)
        for wmsg in ctx.warnings:
            print("  [WARN] " + wmsg)
        print("status: %s" % ("OK" if ok else "OVERFLOW DETECTED"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
