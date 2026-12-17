"""GLB helpers: read JSON chunk, print node tree, fix material alphaMode. usage: glbtool.py <file> [tree|fix]"""
import sys, json, struct
def read(path):
    b = open(path, 'rb').read()
    ln = struct.unpack('<I', b[12:16])[0]
    js = json.loads(b[20:20 + ln]); rest = b[20 + ln:]
    return js, rest
def write(path, js, rest):
    j = json.dumps(js, separators=(',', ':')).encode()
    while len(j) % 4: j += b' '
    total = 12 + 8 + len(j) + len(rest)
    open(path, 'wb').write(b'glTF' + struct.pack('<II', 2, total) + struct.pack('<I', len(j)) + b'JSON' + j + rest)
def tree(js, i=None, d=0, out=None):
    out = [] if out is None else out
    nodes = js['nodes']
    roots = js['scenes'][0]['nodes'] if i is None else [i]
    for r in roots:
        n = nodes[r]
        t = n.get('translation'); q = n.get('rotation'); s = n.get('scale')
        out.append('  ' * d + n.get('name', '?') + ('  mesh' if 'mesh' in n else '') + (f'  t={[round(x,4) for x in t]}' if t else '') + (f'  rot={[round(x,4) for x in q]}' if q else '') + (f'  scale={s}' if s else ''))
        for c in n.get('children', []): tree(js, c, d + 1, out)
    return out
if __name__ == '__main__':
    js, rest = read(sys.argv[1])
    if len(sys.argv) > 2 and sys.argv[2] == 'fix':
        for m in js['materials']:
            if m['name'] == 'mesh':
                m['alphaMode'] = 'MASK'; m['alphaCutoff'] = 0.45; m['doubleSided'] = True
            else:
                m.pop('alphaMode', None)
        write(sys.argv[1], js, rest)
    print('\n'.join(tree(js)))
    print('materials', [(m['name'], m.get('alphaMode'), m.get('doubleSided')) for m in js['materials']])
    print('extensionsUsed', js.get('extensionsUsed'), 'images', len(js.get('images', [])), [i.get('mimeType') for i in js.get('images', [])])
