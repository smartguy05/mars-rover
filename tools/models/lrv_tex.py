"""LRV textures: wire-mesh tile (alpha), panel atlas (console face + radiator-mirror grid). PIL only."""
import os, math
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import numpy as np
OUT = os.path.join(os.path.dirname(__file__), '..', '..', 'work', 'models', 'lrv', 'tex')
os.makedirs(OUT, exist_ok=True)
FB = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'

def weave(size=256, big=4):
    """Diamond lattice of piano wire: two diagonal wire families, 2x2 diamonds per tile, tileable. RGBA, white wire, alpha coverage."""
    S = size * big
    im = Image.new('L', (S, S), 0)
    d = ImageDraw.Draw(im)
    cell = S // 2
    w = int(S * 0.085)
    for k in range(-3, 6):
        for (x0, y0, x1, y1) in ((k * cell, 0, k * cell + S, S), (k * cell + S, 0, k * cell, S)):
            d.line((x0, y0, x1, y1), fill=255, width=w)
    # over/under: darken wire crossings slightly via a second pass in the colour channel
    a = im.resize((size, size), Image.LANCZOS)
    arr = np.asarray(a, float) / 255.0
    arr = np.clip(arr * 1.15, 0, 1)
    rgb = np.full((size, size, 3), 255, np.uint8)
    # subtle shade variation along the wires
    yy, xx = np.mgrid[0:size, 0:size] / size
    shade = 0.82 + 0.18 * np.cos(2 * math.pi * (xx + yy) * 4) ** 2
    rgb = (rgb * shade[..., None]).astype(np.uint8)
    out = np.dstack([rgb, (arr * 255).astype(np.uint8)])
    Image.fromarray(out, 'RGBA').save(os.path.join(OUT, 'weave.png'))

def dial(d, cx, cy, r, ticks=24, needle=0.7, label='', sweep=(-135, 135)):
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(22, 22, 24), outline=(190, 190, 185), width=max(2, r // 14))
    f = ImageFont.truetype(FB, max(8, r // 3))
    for i in range(ticks + 1):
        a = math.radians(sweep[0] + (sweep[1] - sweep[0]) * i / ticks - 90)
        l = r * (0.18 if i % 4 == 0 else 0.1)
        d.line((cx + math.cos(a) * r * 0.86, cy + math.sin(a) * r * 0.86, cx + math.cos(a) * (r * 0.86 - l), cy + math.sin(a) * (r * 0.86 - l)), fill=(225, 225, 215), width=max(1, r // 28))
    a = math.radians(sweep[0] + (sweep[1] - sweep[0]) * needle - 90)
    d.line((cx, cy, cx + math.cos(a) * r * 0.72, cy + math.sin(a) * r * 0.72), fill=(235, 235, 225), width=max(2, r // 12))
    d.ellipse((cx - r * .08, cy - r * .08, cx + r * .08, cy + r * .08), fill=(200, 200, 195))
    if label:
        w = d.textlength(label, font=f)
        d.text((cx - w / 2, cy + r * 0.38), label, fill=(225, 225, 215), font=f)

def console(w=512, h=332):
    im = Image.new('RGB', (w, h), (58, 62, 66))
    d = ImageDraw.Draw(im)
    d.rectangle((4, 4, w - 5, h - 5), outline=(120, 124, 128), width=3)
    f = ImageFont.truetype(FB, 12)
    # top row: directional gyro (heading), bearing, distance, range indicators
    dial(d, 100, 92, 62, 36, 0.5, 'HDG', (-180, 180))
    d.rectangle((188, 36, 480, 150), fill=(30, 30, 32), outline=(150, 150, 145), width=2)
    for i, lab in enumerate(('BEARING', 'DISTANCE', 'RANGE')):
        x = 198 + i * 94
        d.rectangle((x, 48, x + 84, 92), fill=(8, 8, 8), outline=(100, 100, 100))
        d.text((x + 8, 52), '188' if i == 0 else ('5.9' if i == 1 else '7.4'), fill=(240, 235, 210), font=ImageFont.truetype(FB, 26))
        d.text((x + 6, 100), lab, fill=(220, 220, 210), font=f)
    # pitch / roll / speed / power gauges
    for i, (lab, n) in enumerate((('PITCH', .45), ('ROLL', .5), ('SPEED', .3), ('AMP', .35), ('BAT TEMP', .6))):
        dial(d, 54 + i * 96, 222, 40, 20, n, lab)
    # switch rows
    for r in range(2):
        for c in range(14):
            x = 24 + c * 33; y = 290 + r * 22
            d.rectangle((x, y, x + 14, y + 12), fill=(185, 185, 180) if (c + r) % 3 else (30, 30, 30), outline=(20, 20, 20))
    for c in range(7):
        d.ellipse((24 + c * 66, 276 - 30 * 0, 34 + c * 66, 286), fill=(220, 60, 50) if c == 3 else (60, 200, 90))
    return im

def mirror(w=512, h=512):
    """Second-surface mirror radiator panel: dark glassy squares between pale bonding lines in a pale frame."""
    im = Image.new('RGB', (w, h), (205, 200, 190))
    d = ImageDraw.Draw(im)
    m = 28
    d.rectangle((m, m, w - m, h - m), fill=(176, 178, 182))
    nc, nr = 9, 9
    cw = (w - 2 * m) / nc; ch = (h - 2 * m) / nr
    rng = np.random.RandomState(4)
    for r in range(nr):
        for c in range(nc):
            x0 = m + c * cw + 3; y0 = m + r * ch + 3
            v = rng.randint(-6, 7)
            d.rectangle((x0, y0, x0 + cw - 6, y0 + ch - 6), fill=(46 + v, 52 + v, 60 + v))
            d.line((x0, y0, x0 + cw - 6, y0), fill=(95, 105, 118))
    return im

def panels():
    atlas = Image.new('RGB', (1024, 1024), (128, 128, 128))
    atlas.paste(console(), (0, 0))
    atlas.paste(mirror(), (512, 0))
    # tan webbing/foil sample areas unused; plain pale cloth block for decals if needed
    atlas.paste(Image.new('RGB', (512, 512), (214, 210, 198)), (0, 512))
    atlas = atlas.filter(ImageFilter.GaussianBlur(0.6))
    atlas.save(os.path.join(OUT, 'panels.png'))

if __name__ == '__main__':
    weave(); panels(); print('textures ->', OUT)
