"""compare.png: renders (from the game GLBs) beside photo crops. Usage: make_compare.py"""
import os
from PIL import Image, ImageDraw, ImageFont
W = os.path.join(os.path.dirname(__file__), '..', '..', 'work', 'models', 'astronaut')
REF = os.path.join(W, '..', 'ref')
FB = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
rows = [
    ('(c) side/front-left, seated: render vs AS17-147-22526', 'final_c_side.png', ('AS17-147-22526.jpg', (480, 360, 1220, 880))),
    ('(d) helmet and chest: render vs AS17-134-20384', 'final_d_helmet.png', ('AS17-134-20384.jpg', (0, 420, 900, 1600))),
    ('(e) gloves: render (T-handle grip) vs AS16-116-18718 / AS17-140-21390', 'final_e_hands.png', ('AS16-116-18718.jpg', (330, 560, 640, 880))),
    ('(e) overshoes: render vs AS17-140-21390', 'final_e2_boots.png', ('AS17-140-21390.jpg', (620, 1180, 1120, 1480))),
    ('(a) front 3/4 on the rover: render vs AS17-134-20454 (driving, LMP photo)', 'final_a_front34.png', ('AS17-134-20454.jpg', (480, 680, 1120, 1480))),
    ('(b) PLSS/OPS from behind: render vs AS17-134-20387', 'final_b_rear34.png', ('AS17-134-20387.jpg', (0, 620, 1000, 1420))),
]
H = 560
def sq(im, box):
    # square crop of the given photo box (centre), same size as the render cell
    x0, y0, x1, y1 = box; s = max(x1 - x0, y1 - y0); cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    return im.crop((int(cx - s / 2), int(cy - s / 2), int(cx + s / 2), int(cy + s / 2)))
f = ImageFont.truetype(FB, 20)
cells = []
for title, render, (photo, box) in rows:
    a = Image.open(os.path.join(W, 'r', render) if os.path.exists(os.path.join(W, 'r', render)) else os.path.join(W, render)).convert('RGB')
    b = sq(Image.open(os.path.join(REF, photo)).convert('RGB'), box)
    a = a.resize((H, H)); b = b.resize((H, H))
    cell = Image.new('RGB', (a.width + b.width + 10, H + 34), (20, 20, 20))
    d = ImageDraw.Draw(cell)
    d.text((6, 6), title + '   [left: game GLB render, right: photo]', fill=(255, 255, 255), font=f)
    cell.paste(a, (0, 34)); cell.paste(b, (a.width + 10, 34))
    cells.append(cell)
Wd = max(c.width for c in cells)
out = Image.new('RGB', (Wd, sum(c.height for c in cells)), (20, 20, 20))
y = 0
for c in cells:
    out.paste(c, (0, y)); y += c.height
out.save(os.path.join(W, 'compare.png'))
print(out.size)
