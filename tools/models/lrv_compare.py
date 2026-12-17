"""compare.png for the LRV: each render (from the re-imported GLB) beside the photo, same size, labelled.
usage: lrv_compare.py <render prefix> <out.png> [cell px]"""
import os, sys
from PIL import Image, ImageDraw, ImageFont
HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, '..', '..', 'work', 'models', 'lrv')
REF = os.path.join(WORK, 'ref')
FB = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
# (title, render suffix, photo, crop box in the 1600 px photo or None)
ROWS = [
 ('front 3/4, driving: render vs AS17-147-22526 (Cernan, LMP seat empty)', 'k_22526', 'AS17-147-22526', (150, 330, 1250, 1060)),
 ('front chassis: render vs AS16-116-18718 (covers open in the photo, closed here)', 'o_front_18718', 'AS16-116-18718', None),
 ('wheel, fender and A17 mended extension: render vs AS17-137-20979', 'l_wheel_20979', 'AS17-137-20979', None),
 ('across the seats, console: render vs AS16-113-18344', 'm_seats_18344', 'AS16-113-18344', None),
 ('aft tool carrier: render vs AS16-114-18433', 'n_aft_18433', 'AS16-114-18433', None),
 ('forward chassis from above: render vs AS15-88-11891', 'p_top_11891', 'AS15-88-11891', None),
]
prefix, out = sys.argv[1], sys.argv[2]
H = int(sys.argv[3]) if len(sys.argv) > 3 else 560
f = ImageFont.truetype(FB, 18)
cells = []
for title, suf, photo, box in ROWS:
    rp = f'{prefix}_{suf}.png'
    if not os.path.exists(rp): continue
    a = Image.open(rp).convert('RGB').resize((H, H))
    b = Image.open(os.path.join(REF, photo + '.jpg')).convert('RGB')
    if box:
        x0, y0, x1, y1 = box; s = max(x1 - x0, y1 - y0); cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        b = b.crop((int(cx - s / 2), int(cy - s / 2), int(cx + s / 2), int(cy + s / 2)))
    b = b.resize((H, H))
    cell = Image.new('RGB', (2 * H + 10, H + 30), (20, 20, 20))
    ImageDraw.Draw(cell).text((6, 5), title + '   [left: GLB render, right: photo]', fill=(255, 255, 255), font=f)
    cell.paste(a, (0, 30)); cell.paste(b, (H + 10, 30))
    cells.append(cell)
res = Image.new('RGB', (cells[0].width, sum(c.height for c in cells)), (20, 20, 20))
y = 0
for c in cells: res.paste(c, (0, y)); y += c.height
res.save(out); print(res.size)
