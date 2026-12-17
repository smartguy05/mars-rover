"""Draw simplified mission patches and name tags (PIL). Output: work/models/astronaut/decals/*.png"""
import os, math
from PIL import Image, ImageDraw, ImageFont
W = os.path.join(os.path.dirname(__file__), '..', '..', 'work', 'models', 'astronaut', 'decals')
os.makedirs(W, exist_ok=True)
FB = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
def font(n): return ImageFont.truetype(FB, n)
BLUE, RED, WHITE, GOLD = (30, 55, 130), (190, 40, 45), (240, 240, 236), (210, 170, 70)

def nametag(name):
    im = Image.new('RGB', (256, 80), (236, 236, 232)); d = ImageDraw.Draw(im)
    d.rectangle((0, 0, 255, 79), outline=BLUE, width=5)
    f = font(46)
    d.text((128, 42), name, fill=BLUE, font=f, anchor='mm')
    im.save(f'{W}/nametag_{name.lower()}.png')

def ringed(n=256, ring=BLUE):
    im = Image.new('RGB', (n, n), (226, 223, 214)); d = ImageDraw.Draw(im)
    d.ellipse((2, 2, n - 3, n - 3), fill=ring)
    d.ellipse((38, 38, n - 39, n - 39), fill=(236, 236, 232))
    return im, d

def eagle(d, cx, cy, s, col):
    pts = [(-1, -0.2), (-0.5, -0.55), (-0.15, -0.35), (0, -0.7), (0.15, -0.35), (0.5, -0.55), (1, -0.2), (0.45, 0.05), (0.2, 0.5), (0, 0.3), (-0.2, 0.5), (-0.45, 0.05)]
    d.polygon([(cx + x * s, cy + y * s) for x, y in pts], fill=col)

def label(d, txt, n, y, size, col):
    d.text((n // 2, y), txt, fill=col, font=font(size), anchor='mm')

def patch17():
    n = 256; im, d = ringed(n, BLUE)
    # stripes (red/white/blue) lower half
    for i, c in enumerate((RED, WHITE, RED)):
        d.polygon([(60, 150 + i * 16), (196, 130 + i * 16), (196, 142 + i * 16), (60, 162 + i * 16)], fill=c)
    eagle(d, 128, 110, 62, (90, 90, 96))
    d.ellipse((98, 52, 158, 112), outline=GOLD, width=5)
    label(d, 'APOLLO 17', n, 20, 24, WHITE)
    label(d, 'APOLLO 17', n, 236, 24, WHITE)
    im.save(f'{W}/patch_apollo17.png')

def patch16():
    n = 256; im, d = ringed(n, BLUE)
    d.rectangle((48, 88, 208, 168), fill=(236, 236, 232))
    for i in range(5):
        d.rectangle((48, 88 + i * 16, 208, 88 + i * 16 + 8), fill=RED)
    d.rectangle((48, 88, 110, 128), fill=BLUE)
    eagle(d, 150, 128, 56, (60, 60, 66))
    label(d, 'APOLLO 16', n, 20, 24, WHITE)
    label(d, 'APOLLO 16', n, 236, 24, WHITE)
    im.save(f'{W}/patch_apollo16.png')

def patch15():
    n = 256; im, d = ringed(n, BLUE)
    d.ellipse((42, 42, 214, 214), fill=(25, 40, 90))
    for k, (x, y) in enumerate(((128, 100), (96, 150), (160, 150))):
        eagle(d, x, y, 28, (236, 236, 232))
    d.arc((50, 50, 206, 206), 20, 160, fill=RED, width=8)
    label(d, 'APOLLO 15', n, 20, 24, WHITE)
    label(d, 'APOLLO 15', n, 236, 24, WHITE)
    im.save(f'{W}/patch_apollo15.png')

for n in ('SCOTT', 'IRWIN', 'YOUNG', 'DUKE', 'CERNAN', 'SCHMITT'): nametag(n)
patch15(); patch16(); patch17()
print('decals ok')
