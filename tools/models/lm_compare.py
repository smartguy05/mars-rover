"""compare.png for the LM: each render (re-imported GLB) beside the photo crop, same size, labelled."""
import os, sys
from PIL import Image, ImageDraw, ImageFont
W = '/home/anthony/Code/mars/work/models/lm'
FB = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
ROWS = [
 ('front 3/4 (Quad 1 + decal, ladder right): render vs AS15-88-11866', 'a_front34', 'AS15-88-11866', (560, 260, 1260, 880)),
 ('MESA side / aft: render vs AS16-113-18331', 'c_rear', 'AS16-113-18331', None),
 ('ladder leg, band, decal, foil: render vs AS17-134-20480', 'i_porch', 'AS17-134-20480', None),
 ('front, game-like bounce light: render vs AS16-113-18339', 'k_front', 'AS16-113-18339', (60, 200, 820, 960)),
]
H = 560; f = ImageFont.truetype(FB, 17); cells = []
for title, suf, photo, box in ROWS:
    rp = f'{W}/r/lm_{suf}.png'
    if not os.path.exists(rp): continue
    a = Image.open(rp).convert('RGB').resize((H, H))
    b = Image.open(f'{W}/ref/{photo}.png').convert('RGB')
    if box:
        x0, y0, x1, y1 = box; s = max(x1 - x0, y1 - y0); cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        b = b.crop((int(cx - s / 2), int(cy - s / 2), int(cx + s / 2), int(cy + s / 2)))
    b = b.resize((H, H))
    cell = Image.new('RGB', (2 * H + 10, H + 30), (20, 20, 20))
    ImageDraw.Draw(cell).text((6, 5), title + '   [left: GLB render, right: photo]', fill=(255, 255, 255), font=f)
    cell.paste(a, (0, 30)); cell.paste(b, (H + 10, 30)); cells.append(cell)
res = Image.new('RGB', (cells[0].width, sum(c.height for c in cells)), (20, 20, 20)); y = 0
for c in cells: res.paste(c, (0, y)); y += c.height
res.save(f'{W}/compare.png'); print(res.size)
