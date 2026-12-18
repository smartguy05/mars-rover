"""compare.png and overview.png for the ALSEP/flag library: each GLB render beside the best matching photo crop (crop boxes in 800-px space of the 1580-px frame)."""
import os
from PIL import Image, ImageDraw, ImageFont
import sys
W = '/home/anthony/Code/mars/work/models/alsep'
PFX = sys.argv[1] if len(sys.argv) > 1 else 'f'; SUF = '_light' if PFX == 'l' else ''; P = '/home/anthony/Code/mars/public/missions/'
FB = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
ROWS = [  # (title, render, frame, box in 800-space or None)
 ('central station, Apollo 17 (gold on all sides, white deck, tall mast)', 'station_a', 'AS17-134-20491', (0, 0, 640, 640)),
 ('central station + antenna, Apollo 16', 'station_b', 'AS16-113-18375', (230, 0, 560, 530)),
 ('RTG on its tray (Apollo 16)', 'rtg_a', 'AS16-113-18371', (200, 300, 520, 620)),
 ('passive seismometer on its blanket (Apollo 15)', 'pse_a', 'AS15-86-11591', None),
 ('lunar surface magnetometer (Apollo 16)', 'lsm_a', 'AS16-113-18374', None),
 ('laser retroreflector, tilted toward Earth (Apollo 15)', 'lrrr_a', 'AS15-85-11468', None),
 ('solar wind spectrometer (Apollo 15)', 'sws_a', 'AS15-86-11593', None),
 ('ion detector on its ground screen (Apollo 15)', 'side_a', 'AS15-86-11595', None),
 ('cold cathode gauge (Apollo 15)', 'ccig_a', 'AS15-86-11597', None),
 ('ASE mortar package (Apollo 16)', 'mortar_a', 'AS16-113-18378', (380, 140, 800, 560)),
 ('far-UV camera on its tripod (Apollo 16)', 'fuv_a', 'AS16-114-18439', (170, 80, 420, 480)),
 ('geophone marker flag (Apollo 16)', 'geophone_a', 'AS16-113-18347', (590, 40, 800, 250)),
 ('flag (Apollo 16)', 'flag_a', 'AS16-113-18343', (0, 0, 220, 170)),
 ('cosmic ray detector on the LM (Apollo 16, size guessed)', 'crd_a', 'AS16-113-18335', (300, 120, 440, 560)),
 ('lunar surface gravimeter (Apollo 17)', 'lsg_a', 'AS17-147-22565', (150, 40, 330, 220)),
]
H = 520; f = ImageFont.truetype(FB, 16); cells = []
for title, r, fr, box in ROWS:
    rp = f'{W}/r/{PFX}_{r}.png'
    if not os.path.exists(rp): print('missing', rp); continue
    a = Image.open(rp).convert('RGB').resize((H, H))
    im = Image.open(f'{P}apollo{fr[2:4]}/photos/{fr}.webp').convert('RGB'); k = im.width / 800
    if box:
        x0, y0, x1, y1 = [v * k for v in box]; s = max(x1 - x0, y1 - y0); cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        x0, y0 = max(0, cx - s / 2), max(0, cy - s / 2); im = im.crop((int(x0), int(y0), int(min(im.width, x0 + s)), int(min(im.height, y0 + s))))
    b = im.resize((H, H))
    cell = Image.new('RGB', (2 * H + 10, H + 28), (20, 20, 20)); d = ImageDraw.Draw(cell)
    d.text((6, 5), f'{title}   [left: GLB render | right: {fr}]', fill=(255, 255, 255), font=f)
    cell.paste(a, (0, 28)); cell.paste(b, (H + 10, 28)); cells.append(cell)
cols = 2; rows = (len(cells) + 1) // 2
res = Image.new('RGB', (cols * cells[0].width + 10, rows * cells[0].height), (20, 20, 20))
for i, c in enumerate(cells): res.paste(c, ((i % cols) * (c.width + 10), (i // cols) * c.height))
res.save(f'{W}/compare{SUF}.png'); print(res.size)
o0 = Image.open(f'{W}/r/{PFX}_overview0.png').convert('RGB'); o1 = Image.open(f'{W}/r/{PFX}_overview1.png').convert('RGB')
ov = Image.new('RGB', (o0.width, o0.height + o1.height)); ov.paste(o0, (0, 0)); ov.paste(o1, (0, o0.height))
ImageDraw.Draw(ov).text((10, 8), 'scale bar: 1 m (4 x 25 cm); row 1: flag, station, RTG, PSE, LSM, SWS, SIDE, CCIG, HFE, probe; row 2: LRRR, LSG, LEAM, LACE, LSPE, mortar, geophone, FUV, CRD', fill=(255, 255, 0), font=f)
ov.save(f'{W}/overview{SUF}.png'); print(ov.size)
