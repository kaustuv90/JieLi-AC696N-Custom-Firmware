"""Build a flashable image for a JieLi BR25 chip (e.g. AC696N, 256 KB flash) from the SDK build.

  python make_custom_fw.py <sdk jl_isd.bin> <original backup.bin> <resources image> <out.bin> [tone dir]

- app area (dir + app.bin) comes from the SDK build
- the 4K flash header (uboot + chip-key record) comes from the original image
- resources (tone dir, cfg_tool.bin, eq) come from <resources image> (normally backup.bin too)
- VM/PRCT entries are moved to sit after the resources, BTIF (BT info) copied from original

Nothing is hard-coded for one particular factory firmware: the chip key, where the resources
start and end, the VM (settings) area and its minimum size, and the BT info area are all read
from the original image itself.
"""
import struct, sys
sys.path.insert(0, __import__('os').path.dirname(__file__))
from jlimg import crc16, crypt, hdr

HDR0 = 0x1000                                    # flash header table (32-byte entries) starts here


def find_key(img, what):
    """Chip key: the one that makes the first header's checksum valid (tries all 65536)."""
    for k in range(0x10000):
        x = bytearray(img[HDR0:HDR0 + 32])
        crypt(x, 0, 32, k, base=0)
        if crc16(x[2:32]) == int.from_bytes(x[0:2], 'little') and x[16:29] == b'app_area_head':
            return k
    sys.exit(f'{what}: no chip key makes its flash header valid - not a JieLi BR25 image?')


def header_table(d):
    """All valid 32-byte headers from HDR0 on, by name."""
    hs, p = {}, HDR0
    while hdr(d, p)['ok']:
        h = hdr(d, p); hs[h['name']] = h; p += 32
    return hs


sdk_raw, orig_raw, res_raw, out_path = sys.argv[1:5]
o = open(orig_raw, 'rb').read(); r = bytearray(open(res_raw, 'rb').read())
SIZE = len(o)
assert SIZE in (0x40000, 0x80000, 0x100000, 0x200000) and len(r) == SIZE, \
    f'{orig_raw}: {len(o)} bytes - expected a full flash dump (256 KB / 512 KB / 1 MB / 2 MB)'
b = bytearray(open(sdk_raw, 'rb').read()); b += b'\xff' * (SIZE - len(b))

ORIG_KEY = find_key(o, orig_raw)
SDK_KEY = find_key(b, sdk_raw)

# original image layout, read from its own headers
od = bytearray(o); crypt(od, HDR0, SIZE, ORIG_KEY)
oh = header_table(od)
for n in ('app_area_head', 'app.bin', 'VM', 'PRCT', 'BTIF'):
    assert n in oh, f'{orig_raw}: no {n} header'
RES_START_ORIG = HDR0 + oh['app_area_head']['size']     # resources follow the program area
VM_ORIG, VM_MIN = oh['VM']['off'], oh['VM']['size']       # settings area; never make it smaller
BTIF = oh['BTIF']['off']
# resources end where the erased gap (0xFF, never encrypted) before the runtime record begins
RES_END_ORIG = VM_ORIG - 0x20
while RES_END_ORIG > RES_START_ORIG and o[RES_END_ORIG - 1] == 0xFF:
    RES_END_ORIG -= 1
assert all(x == 0xFF for x in o[RES_END_ORIG:VM_ORIG - 0x20]), 'resource end not found'
print(f'  original: key {ORIG_KEY:#06x}, resources {RES_START_ORIG:#x}-{RES_END_ORIG:#x}, '
      f'VM {VM_ORIG:#x} size {VM_MIN:#x}, BT info {BTIF:#x}')

crypt(b, HDR0, SIZE - 0x100, SDK_KEY)            # decrypt build (beyond its data: harmless)
crypt(r, HDR0, RES_END_ORIG, ORIG_KEY)          # decrypt resource image
bh, rh = header_table(b), header_table(r)
for d, hs in ((b, bh), (r, rh)):
    for n in ('app_area_head', 'app.bin', 'VM', 'PRCT'):
        assert n in hs, f'missing {n} header'

area = hdr(b, 0x1000)
app_end = 0x1000 + area['size']
app = hdr(b, 0x1020)
assert crc16(b[0x1000 + app['off']:0x1000 + app['off'] + app['size']]) == app['dcrc']
assert crc16(b[0x1020:app_end]) == area['dcrc']

res = r[RES_START_ORIG:RES_END_ORIG]
t = hdr(res, 0); assert t['ok'] and t['name'] == 'tone'
c = hdr(res, t['size']); assert c['ok'] and c['name'] == 'cfg_tool.bin'

# ---- optional: swap tones for higher-quality SBC files (<name>.sbc in SBC_DIR)
SBC_DIR = sys.argv[5] if len(sys.argv) > 5 else None
if SBC_DIR:
    import os
    sub_off, dir_size = t['off'], t['size']
    ents = []
    h = sub_off
    while True:
        e = bytearray(res[h:h + 32]); eh = hdr(e, 0); assert eh['ok']
        ents.append([e, eh['name'], bytes(res[eh['off']:eh['off'] + eh['size']])])
        h += 32
        if eh['idx'] == 1:
            break
    # a factory tone (.wtg) is kept only if the tone folder has a file for it; all others are dropped
    have = {f.rsplit('.', 1)[0] for f in os.listdir(SBC_DIR) if f.lower().endswith(('.sbc', '.msbc', '.wav'))}
    drop = {e[1].rsplit('.', 1)[0] for e in ents if e[1].endswith('.wtg')} - have
    for e in [e for e in ents if e[1].rsplit('.', 1)[0] in drop]:
        print(f'  tone {e[1]:14s} dropped ({len(e[2])} bytes)')
    ents = [e for e in ents if e[1].rsplit('.', 1)[0] not in drop]
    for i, e in enumerate(ents):                     # last-entry flag (idx==1)
        struct.pack_into('<H', e[0], 14, 1 if i == len(ents) - 1 else 0)
    for e in ents:
        base = e[1].rsplit('.', 1)[0]
        for ext in ('.sbc', '.msbc', '.wav'):
            p = os.path.join(SBC_DIR, base + ext)
            if not os.path.isfile(p):
                continue
            data = open(p, 'rb').read()
            if ext == '.sbc':
                assert data[0] == 0x9C and len(data) % 78 == 0, f'{p}: need 16k mono SBC, 78-byte frames'
            elif ext == '.msbc':
                assert len(data) % 58 == 0 and all(data[i] == 0xAD for i in range(0, len(data), 58)), \
                    f'{p}: need mSBC frames of 57 bytes + 1 pad byte'
            else:
                assert data[:4] == b'RIFF' and data[8:12] == b'WAVE', f'{p}: not a WAV file'
                fmt, ch = struct.unpack_from('<HH', data, 20)
                assert fmt == 2 and ch == 1, f'{p}: need mono MS-ADPCM WAV (fmt 2), got fmt {fmt} ch {ch}'
            nm = (base + ext).encode()
            e[0][16:32] = nm + b'\0' * (16 - len(nm))
            print(f'  tone {e[1]:14s} -> {base}{ext} ({len(e[2])} -> {len(data)} bytes)')
            e[1], e[2] = base + ext, data
            break
    pos = sub_off + 32 * len(ents)
    body = bytearray()
    for i, (e, nm, data) in enumerate(ents):
        struct.pack_into('<II', e, 4, pos, len(data))
        struct.pack_into('<H', e, 2, crc16(data))
        struct.pack_into('<H', e, 0, crc16(e[2:32]))
        pos = (pos + len(data) + 15) & ~15
    new_size = pos
    d = bytearray(b'\xff' * new_size)
    d[:32] = res[:32]
    for i, (e, nm, data) in enumerate(ents):
        d[sub_off + 32 * i:sub_off + 32 * i + 32] = e
        o2 = hdr(e, 0)['off']; d[o2:o2 + len(data)] = data
    struct.pack_into('<I', d, 8, new_size)
    struct.pack_into('<H', d, 2, crc16(d[32:new_size]))
    struct.pack_into('<H', d, 0, crc16(d[2:32]))
    res = d + res[dir_size:]
    t = hdr(res, 0); assert t['ok'] and hdr(res, t['size'])['name'] == 'cfg_tool.bin'
    print(f'  tone directory 0x{dir_size:X} -> 0x{new_size:X} bytes')

out = bytearray(b'\xff' * SIZE)
out[:0x1000] = o[:0x1000]
out[0x1000:app_end] = b[0x1000:app_end]
res_end = app_end + len(res)
out[app_end:res_end] = res

vm_off = (res_end + 0x20 + 0xFF) & ~0xFF        # keep 0x20 bytes below VM for the runtime record
assert vm_off + VM_MIN <= BTIF, \
    f'program + tones too big: {vm_off + VM_MIN - BTIF} bytes over (VM must stay >= {VM_MIN:#x}, the original size)'
vm_size = BTIF - vm_off
VM_HDR, PRCT_HDR = bh['VM']['p'], bh['PRCT']['p']
struct.pack_into('<II', out, VM_HDR + 4, vm_off, vm_size)
struct.pack_into('<I', out, PRCT_HDR + 8, vm_off)
for p in (VM_HDR, PRCT_HDR):
    struct.pack_into('<H', out, p, crc16(out[p + 2:p + 32]))
struct.pack_into('<H', out, 0x1002, crc16(out[0x1020:app_end]))
struct.pack_into('<H', out, 0x1000, crc16(out[0x1002:0x1020]))

crypt(out, 0x1000, res_end, ORIG_KEY)
# runtime record the original firmware keeps just below VM, and BT info area
out[vm_off - 0x20:vm_off] = o[VM_ORIG - 0x20:VM_ORIG]
out[BTIF:SIZE] = o[BTIF:SIZE]
# ---- verify by decoding the result like the chip would (file is written only if this passes)
v = bytearray(out); crypt(v, 0x1000, res_end, ORIG_KEY)
for p in range(HDR0, HDR0 + 32 * len(bh), 32):
    assert hdr(v, p)['ok'], f'verify: bad header at {p:#x}'
a2 = hdr(v, 0x1020)
assert crc16(v[0x1000 + a2['off']:0x1000 + a2['off'] + a2['size']]) == a2['dcrc']
assert crc16(v[0x1020:0x1000 + hdr(v, 0x1000)['size']]) == hdr(v, 0x1000)['dcrc']
assert v[0x1000 + a2['off']:0x1000 + a2['off'] + a2['size']] == b[0x1000 + app['off']:0x1000 + app['off'] + app['size']]
assert v[app_end:res_end] == res
open(out_path, 'wb').write(out)
print(f'app.bin {app["size"]} B, resources {app_end:#x}-{res_end:#x}, VM {vm_off:#x} size {vm_size:#x}')
print('OK ->', out_path)
