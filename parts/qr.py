"""Makes a QR code, up to 200 letters. For the phone remote."""
# for each size: how many letters a block gets for repairs, and how long the blocks are. This is level M, where 15% can be unreadable
BLOCKS = {1: (10, [16]), 2: (16, [28]), 3: (26, [44]), 4: (18, [32] * 2), 5: (24, [43] * 2), 6: (16, [27] * 4), 7: (18, [31] * 4), 8: (22, [38] * 2 + [39] * 2), 9: (22, [36] * 3 + [37] * 2), 10: (26, [43] * 4 + [44])}
SMALL = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34], 7: [6, 22, 38], 8: [6, 24, 42], 9: [6, 26, 46], 10: [6, 28, 50]}   # where the small squares go
MASKS = [lambda y, x: (y + x) % 2, lambda y, x: y % 2, lambda y, x: x % 3, lambda y, x: (y + x) % 3, lambda y, x: (y // 2 + x // 3) % 2, lambda y, x: y * x % 2 + y * x % 3, lambda y, x: (y * x % 2 + y * x % 3) % 2, lambda y, x: ((y + x) % 2 + y * x % 3) % 2]
EXP = [1]
for _ in range(254):
    EXP.append(EXP[-1] << 1 ^ (0x11D if EXP[-1] & 128 else 0))
LOG = {v: i for i, v in enumerate(EXP)}
times = lambda a, b: EXP[(LOG[a] + LOG[b]) % 255] if a and b else 0


def repair(data, n):
    """The extra letters that make it readable when a part of it isn't."""
    gen = [1]
    for i in range(n):
        gen = [a ^ times(b, EXP[i]) for a, b in zip(gen + [0], [0] + gen)]
    rest = list(data) + [0] * n
    for i in range(len(data)):
        lead = rest[i]
        for j, g in enumerate(gen):
            rest[i + j] ^= times(g, lead)
    return rest[-n:]


def check(value, bits, poly):
    r = value << bits
    while r.bit_length() > bits:
        r ^= poly << r.bit_length() - bits - 1
    return value << bits | r


def letters(text):
    """The size it needs, and everything that goes in it."""
    raw = text.encode()
    v = next((v for v, (_, b) in BLOCKS.items() if sum(b) * 8 >= 4 + (16 if v > 9 else 8) + 8 * len(raw)), 0)
    if not v:
        raise ValueError('too long for a QR code')
    n, blocks = BLOCKS[v]
    bits = '0100' + format(len(raw), '016b' if v > 9 else '08b') + ''.join(format(c, '08b') for c in raw)
    bits += '0' * min(4, sum(blocks) * 8 - len(bits))
    bits += '0' * (-len(bits) % 8)
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    data += [0xEC, 0x11] * sum(blocks)
    parts, at = [], 0
    for b in blocks:
        parts.append(data[at:at + b])
        at += b
    fix = [repair(p, n) for p in parts]
    return v, [p[i] for i in range(max(blocks)) for p in parts if i < len(p)] + [f[i] for i in range(n) for f in fix]


def ugly(g):
    """How hard it is to read. The lowest one wins."""
    n, out = len(g), 0
    for lines in (g, [list(c) for c in zip(*g)]):
        for row in lines:
            s, run = ''.join(map(str, row)), 1
            for a, b in zip(s, s[1:] + ' '):
                if a == b:
                    run += 1
                else:
                    out, run = out + (run - 2 if run > 4 else 0), 1
            out += 40 * sum(s[i:i + 11] in ('10111010000', '00001011101') for i in range(n - 10))
    out += 3 * sum(g[y][x] == g[y][x + 1] == g[y + 1][x] == g[y + 1][x + 1] for y in range(n - 1) for x in range(n - 1))
    dark = sum(map(sum, g)) * 100 / n / n
    return out + 10 * int(abs(dark - 50) / 5)


def grid(text, mask=None):
    """Rows of 1 for dark and 0 for light, without the white edge."""
    v, code = letters(text)
    n = 17 + 4 * v
    g, set_ = [[0] * n for _ in range(n)], [[False] * n for _ in range(n)]

    def dot(y, x, on):
        if 0 <= y < n and 0 <= x < n:
            g[y][x], set_[y][x] = int(on), True
    for cy, cx in ((3, 3), (3, n - 4), (n - 4, 3)):   # the three big squares
        for y in range(-4, 5):
            for x in range(-4, 5):
                dot(cy + y, cx + x, max(abs(y), abs(x)) not in (2, 4))
    for i in range(8, n - 8):
        dot(6, i, i % 2 == 0)
        dot(i, 6, i % 2 == 0)
    for cy in SMALL[v]:
        for cx in SMALL[v]:
            if not set_[cy][cx] or 6 in (cy, cx) and 8 < cy + cx - 6 < n - 9:
                for y in range(-2, 3):
                    for x in range(-2, 3):
                        dot(cy + y, cx + x, max(abs(y), abs(x)) != 1)
    if v > 6:
        size = check(v, 12, 0x1F25)
        for i in range(18):
            dot(i // 3, n - 11 + i % 3, size >> i & 1)
            dot(n - 11 + i % 3, i // 3, size >> i & 1)

    def about(m):
        f = check(0b00 << 3 | m, 10, 0x537) ^ 0x5412
        for i in range(15):
            b = f >> i & 1
            dot(*((i, 8) if i < 6 else (i + 1, 8) if i < 8 else (n - 15 + i, 8)), b)
            dot(*((8, n - 1 - i) if i < 8 else (8, 7) if i == 8 else (8, 14 - i)), b)
        dot(n - 8, 8, 1)
    about(0)
    bits, up, x = ''.join(format(c, '08b') for c in code), True, n - 1
    at = 0
    while x > 0:
        x -= x == 6
        for y in range(n - 1, -1, -1) if up else range(n):
            for k in (x, x - 1):
                if not set_[y][k]:
                    g[y][k] = int(at < len(bits) and bits[at] == '1')
                    at += 1
        x, up = x - 2, not up
    free = [(y, x) for y in range(n) for x in range(n) if not set_[y][x]]
    plain, best = [r[:] for r in g], None
    for m in range(8) if mask is None else [mask]:
        g[:] = [r[:] for r in plain]
        for y, x in free:
            g[y][x] ^= not MASKS[m](y, x)
        about(m)
        score = ugly(g)
        if best is None or score < best[0]:
            best = score, [r[:] for r in g]
    return best[1]


def path(text):
    """The dark parts as an SVG path, and how wide it is with its white edge."""
    g = grid(text)
    return {'w': len(g) + 8, 'd': ''.join(f'M{x + 4} {y + 4}h1v1h-1z' for y, r in enumerate(g) for x, on in enumerate(r) if on)}
