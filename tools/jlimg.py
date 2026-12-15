"""JieLi BR25 flash image helpers: crc16, keystream en/decrypt, JLFS listing."""
import struct
def crc16(d, c=0):
    for b in d:
        c ^= b << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) & 0xffff if c & 0x8000 else (c << 1) & 0xffff
    return c
def _ks(k):
    o = bytearray(32)
    for i in range(32):
        o[i] = k & 0xff
        k = ((k << 1) ^ (0x1021 if k & 0x8000 else 0)) & 0xffff
    return o
def crypt(buf, start, end, key, base=0x1000):
    """XOR [start,end) in place; blocks are 32 bytes aligned relative to base."""
    for a in range(start, end, 32):
        s = _ks((key ^ ((a - base) >> 2)) & 0xffff)
        n = min(32, end - a)
        for i in range(n):
            buf[a + i] ^= s[i]
def hdr(d, p):
    hc, dc, off, size, attr, res, idx = struct.unpack_from('<HHIIBBH', d, p)
    name = d[p+16:p+32].split(b'\0')[0].decode('latin1')
    return dict(p=p, hcrc=hc, dcrc=dc, off=off, size=size, attr=attr, idx=idx, name=name,
                ok=crc16(d[p+2:p+32]) == hc)
