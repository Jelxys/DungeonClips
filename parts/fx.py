"""Color, speed, a cleaner voice, and files for other editors. The clip editor and the Video editor both use this.

fx.js has the same math for the preview. If you change a number here, change it there too.
"""
import hashlib, json, os, subprocess, threading
import numpy as np
from xml.sax.saxutils import escape
from . import store

NUM = lambda x, lo, hi, d=0.: round(min(hi, max(lo, float(x))), 4) if isinstance(x, (int, float)) and not isinstance(x, bool) and x == x else d

# ---------- COLOR ----------
KEYS = ('b', 'c', 's', 'w', 't', 'f', 'v')   # brightness, contrast, how strong the colors are, warm or cold, green or pink, faded, dark edges
LOOKS = {   # sh and hi are the color that goes in the dark and the light parts
    'jelx': {'n': 'Jelx purple', 'c': .16, 's': .12, 'sh': [.32, .02, .62], 'hi': [.16, .02, .2], 'v': .25},
    'vivid': {'n': 'Vivid', 'c': .22, 's': .38, 'b': .04},
    'film': {'n': 'Warm film', 'c': .1, 's': -.08, 'w': .28, 'f': .3, 'sh': [.0, .1, .16], 'hi': [.18, .1, -.05], 'v': .2},
    'cold': {'n': 'Cold', 'c': .14, 's': -.14, 'w': -.34, 'sh': [0, .06, .2]},
    'night': {'n': 'Night', 'b': -.24, 'c': .14, 's': -.3, 'w': -.4, 'sh': [0, .04, .3], 'v': .4},
    'pop': {'n': 'Teal and orange', 'c': .18, 's': .16, 'sh': [-.12, .14, .3], 'hi': [.3, .08, -.22]},
    'old': {'n': 'Old tape', 'c': -.14, 's': -.28, 'w': .22, 'f': .6, 'v': .35},
    'mono': {'n': 'Black and white', 'c': .2, 's': -1},
}
N = 33


def clean_color(g):
    g = g if isinstance(g, dict) else {}
    out = {k: NUM(g.get(k), 0 if k in 'fv' else -1, 1) for k in KEYS}
    out = {k: v for k, v in out.items() if v}
    if g.get('look') in LOOKS:
        out.update(look=g['look'], amt=NUM(g.get('amt', 1), 0, 1, 1.))
    return out


def full(g):
    """Your own sliders and the look on top of each other."""
    p, a = LOOKS.get((g or {}).get('look'), {}), (g or {}).get('amt', 1)
    out = {k: (g or {}).get(k, 0) + a * p.get(k, 0) for k in KEYS}
    out['s'], out['f'], out['v'] = max(-1, out['s']), min(1, out['f']), min(1, out['v'])
    return {**out, 'sh': [a * x for x in p.get('sh', (0, 0, 0))], 'hi': [a * x for x in p.get('hi', (0, 0, 0))]}


def matrix(p):
    s, y = 1 + p['s'], (.2126, .7152, .0722)
    gain = (1 + .22 * p['w'] + .06 * p['t'], 1 - .16 * p['t'], 1 - .22 * p['w'] + .06 * p['t'])
    return [[gain[i] * ((1 - s) * y[j] + (s if i == j else 0)) for j in range(3)] for i in range(3)]


def bend(p, i, x):
    """What happens to one color channel, from 0 to 1."""
    y = np.power(x, 2 ** (-1.1 * p['b']))
    y = (y - .5) * (1 + p['c'] * (.9 if p['c'] > 0 else .7)) + .5
    y = np.clip(y, 0, 1)
    y = y * (1 - .2 * p['f']) + .13 * p['f']
    return np.clip(y + .3 * p['sh'][i] * (1 - x) ** 2 * x ** .5 + .3 * p['hi'][i] * x ** 2, 0, 1)


def colored(g):
    """Is there anything to do? Dark edges are a layer of their own."""
    p = full(g)
    return any(abs(p[k]) > .001 for k in 'bcswtf') or any(p['sh']) or any(p['hi'])


RGB = 'scale=in_color_matrix=bt709:out_range=pc:flags=bicubic+accurate_rnd+full_chroma_int,format=gbrp'   # a video that doesn't say how its colors are stored counts as HD, the same as in a browser
YUV = 'scale=out_color_matrix=bt709:out_range=tv:flags=bicubic+accurate_rnd,format=yuv420p'


def cube(folder, g):
    """The colors as a table that FFmpeg reads. Gives back the filter, with a file name without a path, because a path needs signs that FFmpeg trips over."""
    if not colored(g):
        return ''
    p = full(g)
    name = 'color-' + hashlib.sha1(json.dumps([p, 3], sort_keys=True).encode()).hexdigest()[:12] + '.cube'
    if not os.path.exists(os.path.join(folder, name)):
        t = np.linspace(0, 1, N)
        b, gr, r = np.meshgrid(t, t, t, indexing='ij')   # red goes fastest in this kind of file
        rgb = np.clip(np.stack([r.ravel(), gr.ravel(), b.ravel()], 1) @ np.array(matrix(p)).T, 0, 1)
        out = np.stack([bend(p, i, rgb[:, i]) for i in range(3)], 1)
        with open(os.path.join(folder, name + '.tmp'), 'w', encoding='ascii') as f:
            f.write(f'LUT_3D_SIZE {N}\n' + '\n'.join('%.5f %.5f %.5f' % tuple(x) for x in out) + '\n')
        store.put(os.path.join(folder, name + '.tmp'), os.path.join(folder, name))
    return f'{RGB},lut3d={name}:interp=tetrahedral,{YUV}'


def edges(folder, g, w, h):
    """The dark edges as a see-through picture. Gives back its name, or nothing."""
    v = full(g)['v']
    if v < .01:
        return ''
    name = f'edges-{w}x{h}-{round(v * 100)}.pam'
    if not os.path.exists(os.path.join(folder, name)):
        y, x = np.mgrid[0:h, 0:w]
        d = np.hypot((x + .5) / w * 2 - 1, (y + .5) / h * 2 - 1)
        q = np.clip((d - .55) / .87, 0, 1)
        a = (v * .85 * q * q * (3 - 2 * q) * 255 + .5).astype(np.uint8)
        px = np.zeros((h, w, 4), np.uint8)
        px[..., 3] = a
        with open(os.path.join(folder, name + '.tmp'), 'wb') as f:
            f.write(f'P7\nWIDTH {w}\nHEIGHT {h}\nDEPTH 4\nMAXVAL 255\nTUPLTYPE RGB_ALPHA\nENDHDR\n'.encode() + px.tobytes())
        store.put(os.path.join(folder, name + '.tmp'), os.path.join(folder, name))
    return name


# ---------- SPEED ----------
STOP = .06   # a frozen picture is this little bit of the video, stretched out


def clean_speeds(rows, length):
    """Pieces that go faster or slower, and pictures that stand still. They never lie on top of each other."""
    out = []
    for r in sorted((r for r in rows if isinstance(r, dict)), key=lambda r: NUM(r.get('at'), 0, length))[:40]:
        at = round(NUM(r.get('at'), 0, max(0, length - STOP)), 3)
        if out and at < out[-1]['at'] + out[-1]['len'] - .001:
            at = round(out[-1]['at'] + out[-1]['len'], 3)
        if r.get('hold'):
            q = {'at': at, 'len': STOP, 'hold': NUM(r['hold'], .2, 10, 1.)}
        else:
            q = {'at': at, 'len': round(NUM(r.get('len'), .1, length, 1.), 3), 'x': NUM(r.get('x'), .1, 8, 1.)}
        q['len'] = round(min(q['len'], length - at), 3)
        if q['len'] >= STOP - .001:
            out.append(q)
    return out


rate = lambda r: r['len'] / r['hold'] if r.get('hold') else r.get('x') or 1


class Piece(tuple):
    """A piece of a clip, as (start, end). x is how fast it goes, and hold is how long a frozen one stays."""
    x, hold = 1, 0


def split(segs, speeds):
    """Cuts the pieces where the speed changes."""
    if not speeds:
        return segs
    out = []
    for s, e in segs:
        for r in [*sorted(speeds, key=lambda r: r['at']), {'at': e, 'len': 0}]:
            a, b = max(s, r['at']), min(e, r['at'] + r['len'])
            if a > s + .001:
                out.append(Piece((s, min(a, e))))
                s = min(a, e)
            if b > a + .001:
                p = Piece((a, b))
                p.x, p.hold = rate(r), r.get('hold') or 0
                out.append(p)
                s = b
            if s >= e - .001:
                break
    return out


fast = lambda p: getattr(p, 'x', 1)
size = lambda segs: sum((e - s) / fast(p) for p in segs for s, e in (p,))


def tempo(x):
    """Faster or slower with the same voice. One filter only goes from half to double well."""
    out = ''
    while x > 2.001 or x < .499:
        n = 2 if x > 1 else .5
        out, x = out + f',atempo={n}', x / n
    return out + (f',atempo={x:.5f}' if abs(x - 1) > .0005 else '')


# ---------- VOICE ----------
def clean_voice(v):
    v = v if isinstance(v, dict) else {}
    out = {'noise': NUM(v.get('noise'), 0, 1), **{k: True for k in ('hum', 'click', 'ess', 'even', 'clear', 'duck') if v.get(k)}}
    if v.get('fun') in FUN and not FUN[v['fun']][3]:
        out['fun'] = v['fun']
    return {k: x for k, x in out.items() if x}


# ---------- FUNNY VOICES ----------
# name, how it's made, how long it keeps ringing after the piece, and only for a piece of a clip. The numbers for the volume keep a voice about as loud as it was.
def _on(late, chain):
    """The same sound, but on time: these filters give it back a few milliseconds late."""
    n = int(late * 48)
    return f'apad=pad_len={n},{chain},atrim=start_sample={n},asetpts=PTS-{n}/SR/TB'


_vib = lambda f, d: _on(33, f'adelay=30:all=1,vibrato=f={f}:d={d}')   # it starts with rubbish that was still in memory, so that part has to be cut off
FUN = {
    'deep': ('Deep', _on(10, 'rubberband=pitch=.76:pitchq=quality') + ',volume=1.5dB', 0, False),
    'high': ('Chipmunk', 'rubberband=pitch=1.55:pitchq=quality,adelay=17:all=1,volume=1.5dB', 0, False),
    'monster': ('Monster', _on(23, 'rubberband=pitch=.58:pitchq=quality') + ',volume=6dB,asoftclip=type=tanh,bass=g=5:f=130,volume=-5dB', 0, False),
    'robot': ('Robot', _on(13, "afftfilt=real='hypot(re,im)*sin(0)':imag='hypot(re,im)*cos(0)':win_size=512:overlap=.75") + ',highpass=f=90,volume=15dB', 0, False),
    'phone': ('Phone', 'highpass=f=420:p=2,highpass=f=420,lowpass=f=3100:p=2,lowpass=f=3100,volume=12dB,asoftclip=type=tanh,volume=-6.5dB', 0, False),
    'mega': ('Megaphone', 'highpass=f=600,lowpass=f=4200,equalizer=f=1700:t=q:w=1:g=9,volume=22dB,asoftclip=type=atan,volume=-10.5dB,aecho=.9:.8:42:.3', .1, False),
    'cave': ('Cave', 'aecho=.75:.7:29|41|61:.42|.36|.3,aecho=.8:.7:97|149|227:.42|.34|.26,aecho=.85:.75:311|433:.3|.22,volume=7.5dB', 1.6, False),
    'echo': ('Echo', 'aecho=.9:.85:280|560|840:.5|.27|.14', .9, False),
    'water': ('Under water', 'lowpass=f=520:p=2,lowpass=f=700,' + _vib(3.2, .35) + ',volume=3dB', 0, False),
    'wobble': ('Wobbly', _vib(5.5, .75), 0, False),
    'back': ('Backwards', 'areverse', 0, True),
    'bleep': ('Bleep', '', 0, True),
    'mute': ('Silence', '', 0, True)}


def clean_funs(rows, length):
    """Pieces of a clip with a funny voice, a bleep or no sound. They never lie on top of each other."""
    out = []
    for r in sorted((r for r in rows if isinstance(r, dict) and r.get('k') in FUN), key=lambda r: NUM(r.get('at'), 0, length))[:80]:
        at = round(NUM(r.get('at'), 0, max(0, length - .05)), 3)
        if out and at < out[-1]['at'] + out[-1]['len'] - .001:
            at = round(out[-1]['at'] + out[-1]['len'], 3)
        long = round(min(NUM(r.get('len'), .05, length, 1.), length - at), 3)
        if long >= .049:
            out.append({'at': at, 'len': long, 'k': r['k']})
    return out


def funny(a, funs, rate=48000):
    """Changes the pieces in the sound itself. a is rows of (left, right)."""
    from .find import QUIET, Oops, tool
    ring, loud = np.zeros_like(a), (a[:len(a) // 2400 * 2400].reshape(-1, 4800) ** 2).mean(1)
    voice = float(np.clip(np.sqrt(np.percentile(loud, 85) * 2), .02, .3)) if len(loud) else .1   # a bleep is about as loud as the voice
    for f in funs:
        s, e = int(f['at'] * rate), min(len(a), int((f['at'] + f['len']) * rate))
        x = a[s:e].copy()
        if len(x) < 200:
            continue
        _, chain, after, _ = FUN[f['k']]
        more = np.zeros((0, 2), np.float32)
        if f['k'] == 'bleep':
            y = np.repeat((np.sin(np.arange(len(x)) * 2 * np.pi * 1000 / rate) * voice).astype(np.float32)[:, None], 2, 1)
        elif f['k'] == 'mute':
            y = np.zeros_like(x)
        else:
            r = subprocess.run([tool('ffmpeg'), '-v', 'error', '-f', 'f32le', '-ar', str(rate), '-ac', '2', '-i', '-', '-af', (f'apad=pad_dur={after},' if after else '') + chain, '-f', 'f32le', '-ar', str(rate), '-ac', '2', '-'],
                               input=x.tobytes(), capture_output=True, creationflags=QUIET | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
            if r.returncode:
                raise Oops("The funny voice didn't work. " + (r.stderr.decode('utf-8', 'replace').strip().splitlines() or [''])[-1][:160])
            y = np.frombuffer(r.stdout[:len(r.stdout) // 8 * 8], np.float32).reshape(-1, 2)
            more = y[len(x):]
            y = np.concatenate([y[:len(x)], np.zeros((max(0, len(x) - len(y)), 2), np.float32)])
            was, now = np.sqrt((x ** 2).mean()), np.sqrt((y ** 2).mean())   # just as loud as it was
            by = min(4, was / now) if now > 1e-6 else 1
            y, more = y * by, more * by
        n = min(len(x) // 3, int(.012 * rate))   # soft edges, so nothing ticks
        w = np.ones(len(x), np.float32)
        w[:n] = np.linspace(0, 1, n)
        w[len(x) - n:] = np.linspace(1, 0, n)
        w = w[:, None]
        a[s:e] = x * (1 - w) + y * w
        k = min(len(more), len(a) - e)
        ring[e:e + k] += more[:k]
    return np.clip(a + ring, -1.5, 1.5)


def mains(path):
    """Which hum there is from the power: 50 or 60 times a second."""
    from .find import QUIET, tool
    r = subprocess.run([tool('ffmpeg'), '-v', 'error', '-t', '180', '-i', path, '-vn', '-map', '0:a:0', '-ac', '1', '-ar', '2000', '-f', 'f32le', '-'], capture_output=True, creationflags=QUIET | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
    a = np.frombuffer(r.stdout[:len(r.stdout) // 4 * 4], np.float32)
    if len(a) < 8000:
        return 60
    a = a[:len(a) // 8000 * 8000].reshape(-1, 8000)   # pieces of 4 seconds, so every step is a quarter of a hertz
    f = np.median(np.abs(np.fft.rfft(a * np.hanning(8000), axis=1)), 0)
    peak = lambda h: f[h * 4 - 2:h * 4 + 3].max() / (np.median(f[h * 4 - 40:h * 4 + 41]) + 1e-9)
    return max((50, 60), key=lambda h: sum(np.log(peak(h * n)) for n in (1, 2, 3, 4)))


# ---------- THE BEAT ----------
def beats(path, start=0., long=0.):
    """When the beats in a song are, in seconds. Finds the tempo first, and then the row of beats that fits the loud starts best."""
    from .find import QUIET, tool
    rate, hop = 11025, 128
    r = subprocess.run([tool('ffmpeg'), '-v', 'error', *(['-ss', f'{start:.3f}'] if start else []), *(['-t', f'{long:.3f}'] if long else []), '-i', path, '-vn', '-map', '0:a:0', '-ac', '1', '-ar', str(rate), '-f', 'f32le', '-'],
                       capture_output=True, creationflags=QUIET | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
    a = np.frombuffer(r.stdout[:len(r.stdout) // 4 * 4], np.float32)
    fps, win = rate / hop, 1024
    n = (len(a) - win) // hop
    if n < fps * 4:
        return []
    edges = np.unique(np.geomspace(3, win // 2, 33).astype(int))
    power, w = np.zeros((n, len(edges) - 1), np.float32), np.hanning(win).astype(np.float32)
    at = np.arange(win)
    for i in range(0, n, 2000):
        q = np.abs(np.fft.rfft(a[(np.arange(i, min(n, i + 2000)) * hop)[:, None] + at] * w, axis=1)) ** 2
        power[i:i + len(q)] = np.log1p(np.add.reduceat(q, edges[:-1], axis=1)[:, :len(edges) - 1] * 20)
    up = np.maximum(0, np.diff(power, axis=0, prepend=power[:1])).sum(1)   # how much suddenly gets louder
    k = int(fps * .8) | 1
    up = np.maximum(0, up - np.convolve(np.pad(up, k // 2, mode='edge'), np.ones(k) / k, 'valid'))
    if up.std() < 1e-6:
        return []
    up = np.convolve(up / up.std(), np.array([.25, .5, .25]), 'same')
    f = np.fft.rfft(up, 2 * n)
    same = np.fft.irfft(f * np.conj(f))[:n] / np.arange(n, 0, -1)
    lag = np.arange(int(fps * 60 / 200), int(fps * 60 / 55))
    near = lambda x: np.interp(x, np.arange(n), same)
    score = (near(lag) + .5 * near(lag * 2) + .25 * near(lag * 4)) * np.exp(-.5 * (np.log2(lag / fps / .5) / .9) ** 2)   # around 120 a minute is the most likely
    i = int(np.argmax(score))
    if score[i] <= 0:
        return []
    step = float(lag[i])
    fine = np.arange(step - 1, step + 1.01, .02)   # a bit off is a lot after a hundred beats, so this looks much further ahead
    far = [m for m in (1, 2, 4, 8, 16, 32) if (step + 1) * m < n * .6]
    step = float(fine[np.argmax(sum(near(fine * m) for m in far))]) if far else step
    best, back = up.copy(), np.full(n, -1)
    lo, hi = int(round(step * .6)), int(round(step * 1.6))
    d = np.arange(lo, hi + 1)
    cost = -90 * np.log(d / step) ** 2
    for t in range(lo, n):
        c = t - d
        ok = c >= 0
        g = best[c[ok]] + cost[ok]
        j = int(np.argmax(g))
        if g[j] > 0:
            best[t] += g[j]
            back[t] = c[ok][j]
    t = int(np.argmax(best[-hi:])) + n - hi
    out = []
    while t >= 0:
        out.append(t)
        t = back[t]
    out = out[::-1]
    strong = np.array([up[max(0, t - 2):t + 3].max() for t in out])
    on = np.flatnonzero(strong > .35 * np.median(strong))   # not in the quiet before and after the song
    return [round(start + (t * hop + win / 2) / rate + .021, 3) for t in out[on[0]:on[-1] + 1]] if len(on) else []


def works(v):
    """Is there anything to do for this voice?"""
    return bool(voice_chain(v or {}) or (v or {}).get('click'))


def quiet(path, start, long, least=.6):
    """The pieces where nobody talks, as (from, to) in seconds. How quiet that is, depends on the recording itself."""
    from .find import QUIET, tool
    r = subprocess.run([tool('ffmpeg'), '-v', 'error', '-ss', f'{start:.3f}', '-t', f'{long:.3f}', '-i', path, '-vn', '-map', '0:a:0', '-af', 'highpass=f=100', '-ac', '1', '-ar', '16000', '-f', 'f32le', '-'], capture_output=True, creationflags=QUIET | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
    a = np.frombuffer(r.stdout[:len(r.stdout) // 1280 * 1280], np.float32).reshape(-1, 320)   # 20 ms each
    if len(a) < 50:
        return []
    db = 20 * np.log10(np.sqrt((a ** 2).mean(1)) + 1e-5)
    loud, soft = np.percentile(db, 90), max(-85, np.percentile(db, 5))
    if loud - soft < 14:   # it's about equally loud everywhere, like with music under it
        return []
    on = db > min(loud - 16, soft + .4 * (loud - soft))
    runs = np.split(np.arange(len(on)), np.flatnonzero(np.diff(on.astype(int))) + 1)
    for q in runs:   # a mouse click isn't talking
        if on[q[0]] and len(q) < 5:
            on[q] = False
    out = []
    for q in np.split(np.arange(len(on)), np.flatnonzero(np.diff(on.astype(int))) + 1):
        if not on[q[0]]:
            s, e = q[0] * .02 + (.16 if q[0] else 0), (q[-1] + 1) * .02 - (.1 if q[-1] + 1 < len(on) else 0)   # words fade out slowly and start fast
            if e - s >= max(.1, least - .26):
                out.append((round(start + s, 3), round(start + e, 3)))
    return out


def hiss(path, part=10):
    """How loud it is when nobody talks, in dB. The noise filter has to know that, or it does nothing, or it eats your voice. With part=85 it's how loud somebody talks."""
    from .find import QUIET, tool
    r = subprocess.run([tool('ffmpeg'), '-v', 'error', '-i', path, '-vn', '-map', '0:a:0', '-ac', '1', '-ar', '16000', '-f', 'f32le', '-'], capture_output=True, creationflags=QUIET | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
    a = np.frombuffer(r.stdout[:len(r.stdout) // 3200 * 3200], np.float32).reshape(-1, 800)
    loud = 20 * np.log10(np.sqrt((a ** 2).mean(1)) + 1e-9)
    loud = loud[loud > -85]   # not where the sound is really off
    return float(np.percentile(loud, part)) if len(loud) else -60


def voice_chain(v, floor=-60, power=60, talk=-24):
    out = []
    if v.get('hum'):
        out += ['aresample=48000', *(f'bandreject=f={power * n}:t=h:w={3 + n}' for n in range(1, 9))]
    if v.get('noise'):
        n, f = v['noise'], min(-36, max(-75, floor))
        out += ['aresample=48000', 'apad=pad_len=1200', 'highpass=f=75', f'afftdn=nr={8 + 16 * n:.1f}:nf={max(-80, min(-22, f + 8 + 5 * n)):.1f}', 'atrim=start_sample=1200', 'asetpts=PTS-1200/SR/TB',   # it gives the sound back 25 ms late, so that goes off again
                f'agate=threshold={10 ** ((f + 5) / 20):.6f}:ratio=2:range={1 - .8 * n:.3f}:attack=6:release=260:knee=6']   # and a bit quieter still in the pauses
    if v.get('ess'):
        out += [f'aresample=48000,acrossover=split=4800:order=4th[low][high];[high]acompressor=threshold={10 ** (max(-60, talk - 17) / 20):.6f}:ratio=5:attack=1:release=45:knee=4[soft];[low][soft]amix=inputs=2:normalize=0']   # only the high part, and only while an s is too loud
    if v.get('clear'):
        out += ['highpass=f=90', 'equalizer=f=260:t=q:w=1:g=-2.5', 'equalizer=f=3400:t=q:w=.8:g=3.5', 'treble=g=1.5:f=9000']
    if v.get('even'):
        out += ['acompressor=threshold=-26dB:ratio=3.2:attack=8:release=180:makeup=5dB:knee=6']
    if v.get('fun') in FUN:
        out += ['aresample=48000', FUN[v['fun']][1]]
    return ','.join(out)


one = threading.Lock()   # the preview and the finished video can ask for the same file at the same time


def voiced(src, to, v, tell=None, funs=()):
    with one:
        return _voiced(src, to, v, tell, funs)


def heard(d, c, tell=None):
    """The video of a clip, with the cleaner voice and the funny voices in it."""
    return voiced(os.path.join(d, c['id'] + '.mp4'), os.path.join(d, c['id'] + '-voice.mp4'), c['look'].get('voice'), tell, c.get('funs') or [])


def unclick(a):
    """Takes out clicks and crackle: very short, and much sharper than what's right around them. An s or a drum lasts longer, so that stays."""
    from numpy.lib.stride_tricks import sliding_window_view as slide
    h, hits = 48, 0   # a millisecond
    for c in range(a.shape[1]):
        x = a[:, c]
        d = np.abs(np.diff(x, 3, prepend=x[:1], append=[x[-1]] * 2))
        n = len(d) // h
        if n < 25:
            continue
        top = d[:n * h].reshape(n, h).max(1)
        calm = np.median(slide(np.pad(top, 10, mode='reflect'), 21), axis=1)
        for i in np.flatnonzero((top > 9 * calm + .004) & (top > .02)):
            s = max(4, i * h - 6)
            e = min(len(x) - 5, i * h + h + 6)
            on = np.flatnonzero(d[s:e] > max(2.5 * calm[i], top[i] * .04))
            if not len(on):
                continue
            s, e = s + on[0] - 2, s + on[-1] + 4
            if e - s > 100 or s < 3 or e > len(x) - 4:
                continue
            y0, y1, g0, g1, t = x[s - 1], x[e], (x[s - 1] - x[s - 3]) / 2, (x[e + 2] - x[e]) / 2, np.arange(1, e - s + 1) / (e - s + 1)
            m = min(1, 12 / (e - s + 1)) * (e - s + 1)   # a long gap doesn't follow the slope all the way, or it shoots over
            x[s:e] = (2 * t ** 3 - 3 * t ** 2 + 1) * y0 + (t ** 3 - 2 * t ** 2 + t) * g0 * m + (-2 * t ** 3 + 3 * t ** 2) * y1 + (t ** 3 - t ** 2) * g1 * m
            hits += 1
    return hits


def unclicked(src, to):
    """A sound file without clicks. In pieces of a minute, so a long stream fits too."""
    from .find import QUIET, tool
    how, size, lap = dict(creationflags=QUIET | subprocess.BELOW_NORMAL_PRIORITY_CLASS), 48000 * 60 * 8, 4800
    r = subprocess.Popen([tool('ffmpeg'), '-v', 'quiet', '-i', src, '-vn', '-map', '0:a:0', '-af', 'aresample=48000:async=1:first_pts=0', '-ac', '2', '-f', 'f32le', '-'], stdout=subprocess.PIPE, **how)
    w = subprocess.Popen([tool('ffmpeg'), '-v', 'quiet', '-y', '-f', 'f32le', '-ar', '48000', '-ac', '2', '-i', '-', '-c:a', 'flac', '-sample_fmt', 's32', to], stdin=subprocess.PIPE, **how)
    left = np.zeros((0, 2), np.float32)
    while True:
        b = r.stdout.read(size)
        a = np.concatenate([left, np.frombuffer(b[:len(b) // 8 * 8], np.float32).reshape(-1, 2)])
        last = len(b) < size
        if len(a):
            unclick(a)
            k = len(a) if last else len(a) - lap
            w.stdin.write(a[:k].tobytes())
            left = a[k:].copy()
        if last:
            break
    w.stdin.close()
    return not (r.wait() or w.wait())


def _voiced(src, to, v, tell, funs):
    """A copy of a video or a sound with the cleaner voice in it. The picture stays exactly the same. Gives back src if there's nothing to do."""
    v = v or {}
    if not voice_chain(v) and not funs and not v.get('click'):
        return src
    from .find import QUIET, Oops, tool
    mark = hashlib.sha1(json.dumps([voice_chain(v), os.path.getmtime(src), os.path.getsize(src), *(['no clicks'] if v.get('click') else []), *([funs, FUN] if funs else [])]).encode()).hexdigest()
    try:
        with open(to + '.same', encoding='ascii') as f:
            if f.read() == mark and os.path.exists(to):
                return to
    except OSError:
        pass
    if tell:
        tell('Cleaning up your voice' if voice_chain(v) or v.get('click') else 'Making the funny voices')
    part, film, calm = to + '.part' + os.path.splitext(to)[1], os.path.splitext(to)[1] in ('.mp4', '.mov'), to + '.calm.flac'
    snd = calm if v.get('click') and unclicked(src, calm) else src
    chain = voice_chain(v, hiss(snd) if v.get('noise') else -60, mains(snd) if v.get('hum') else 60, hiss(snd, 85) if v.get('ess') else -24)
    end, how = 'alimiter=limit=.97:level=0:latency=1', dict(capture_output=True, creationflags=QUIET | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
    keep = [*(['-i', src, '-map', '1:v:0', '-c:v', 'copy'] if film else ['-vn']), '-map', '0:a:0', '-af', ','.join(x for x in ('' if funs else chain, end) if x), '-ar', '48000',
            *(['-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart'] if film else ['-c:a', 'flac']), part]
    if funs:
        r = subprocess.run([tool('ffmpeg'), '-v', 'error', '-i', snd, '-vn', '-map', '0:a:0', '-af', ','.join(x for x in (chain, 'aresample=48000:async=1:first_pts=0') if x), '-ac', '2', '-ar', '48000', '-f', 'f32le', '-'], **how)
        if not r.returncode:
            a = funny(np.frombuffer(r.stdout[:len(r.stdout) // 8 * 8], np.float32).reshape(-1, 2).copy(), funs)
            r = subprocess.run([tool('ffmpeg'), '-v', 'error', '-y', '-f', 'f32le', '-ar', '48000', '-ac', '2', '-i', '-', *keep], input=a.astype(np.float32).tobytes(), **how)
    else:
        r = subprocess.run([tool('ffmpeg'), '-v', 'error', '-y', '-i', snd, *keep], **how)
    if os.path.exists(calm):
        os.remove(calm)
    if r.returncode:
        if os.path.exists(part):
            os.remove(part)
        raise Oops("Your voice couldn't be cleaned up. " + (r.stderr.decode('utf-8', 'replace').strip().splitlines() or [''])[-1][:160])
    store.put(part, to)
    with open(to + '.same', 'w', encoding='ascii') as f:
        f.write(mark)
    return to


QUIETER, IN, OUT, GAP = .3, .18, .5, .7   # how loud the music stays while somebody talks, how fast it goes down and comes back, and pauses shorter than GAP don't count


def talks(words):
    """When somebody talks, as (from, to). words only needs times."""
    out = []
    for a, b in sorted((w[0], w[1]) for w in words):
        if out and a - out[-1][1] < GAP + OUT:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def ducking(rows, at, n, low=None):
    """How loud a sound is while you talk, as a formula of its own time t. rows is from talks()."""
    out = ''
    for a, b in rows:
        a, b = a - at, b - at
        if b + OUT > 0 and a - IN < n:
            out += f'*(1-{1 - (QUIETER if low is None else low):.2f}*clip(min((t-{a - IN:.3f})/{IN},({b + OUT:.3f}-t)/{OUT}),0,1))'
    return '1' + out if out else ''


# ---------- FOR OTHER EDITORS ----------
def stamp(t):
    t = max(0, round(t * 1000))
    return f'{t // 3600000:02}:{t // 60000 % 60:02}:{t // 1000 % 60:02},{t % 1000:03}'


def srt(rows):
    """rows are (from, to, words)."""
    return '\n'.join(f'{i}\n{stamp(a)} --> {stamp(b)}\n{text}\n' for i, (a, b, text) in enumerate(rows, 1))


def xmeml(name, w, h, fps, video, audio, marks=()):
    """A timeline that Premiere, Resolve and FilmCraft can open (File, Import). video and audio are lists of tracks, and a track is a list of
    {path, name, at, len, from, x, long, w, h, fps, sound, vol, scale, px, py, turn, see, still}, with times in seconds. x is the speed."""
    base, drop = round(fps), 'TRUE' if abs(fps - round(fps)) > .01 else 'FALSE'
    F, files = lambda t, r=fps: int(round(t * r)), {}
    speed = lambda r: f'<rate><timebase>{round(r)}</timebase><ntsc>{"TRUE" if abs(r - round(r)) > .01 else "FALSE"}</ntsc></rate>'

    def url(p):
        from urllib.parse import quote
        p = os.path.abspath(p).replace('\\', '/')
        return 'file://localhost/' + quote(p, safe='/:') if p[1:2] == ':' else 'file:' + quote(p, safe='/:')

    def file(c):
        key = c['path']
        if key in files:
            return f'<file id="{files[key]}"/>'
        files[key] = f'file-{len(files) + 1}'
        r = c.get('fps') or fps
        pic = f"<video><samplecharacteristics>{speed(r)}<width>{c['w']}</width><height>{c['h']}</height></samplecharacteristics></video>" if c.get('w') else ''
        snd = '<audio><samplecharacteristics><depth>16</depth><samplerate>48000</samplerate></samplecharacteristics><channelcount>2</channelcount></audio>' if c.get('sound') else ''
        return f'<file id="{files[key]}"><name>{escape(os.path.basename(key))}</name><pathurl>{escape(url(key))}</pathurl>{speed(r)}<duration>{F(c["long"], r)}</duration><media>{pic}{snd}</media></file>'

    def one(n, text):
        return f'<parameter><parameterid>{n}</parameterid><name>{n.title()}</name>{text}</parameter>'

    def clip(c, i, kind):
        x = c.get('x') or 1
        fx = ''
        if kind == 'video':
            if any(abs(c.get(k, d) - d) > .001 for k, d in (('scale', 100), ('px', 0), ('py', 0), ('turn', 0))):
                fx += ('<filter><effect><name>Basic Motion</name><effectid>basic</effectid><effectcategory>motion</effectcategory><effecttype>motion</effecttype><mediatype>video</mediatype>'
                       + one('scale', f"<valuemin>0</valuemin><valuemax>1000</valuemax><value>{c.get('scale', 100):.2f}</value>") + one('rotation', f"<valuemin>-8640</valuemin><valuemax>8640</valuemax><value>{c.get('turn', 0):.2f}</value>")
                       + one('center', f"<value><horiz>{c.get('px', 0):.5f}</horiz><vert>{c.get('py', 0):.5f}</vert></value>") + '</effect></filter>')
            if any(x > .01 for x in c.get('crop') or []):
                fx += ('<filter><effect><name>Crop</name><effectid>crop</effectid><effectcategory>motion</effectcategory><effecttype>motion</effecttype><mediatype>video</mediatype>'
                       + ''.join(one(n, f'<valuemin>0</valuemin><valuemax>100</valuemax><value>{x:.3f}</value>') for n, x in zip(('left', 'top', 'right', 'bottom'), c['crop'])) + '</effect></filter>')
            if c.get('see', 1) < .999:
                fx += ('<filter><effect><name>Opacity</name><effectid>opacity</effectid><effectcategory>motion</effectcategory><effecttype>motion</effecttype><mediatype>video</mediatype>'
                       + one('opacity', f"<valuemin>0</valuemin><valuemax>100</valuemax><value>{c['see'] * 100:.1f}</value>") + '</effect></filter>')
        elif abs(c.get('vol', 1) - 1) > .001:
            fx += ('<filter><effect><name>Audio Levels</name><effectid>audiolevels</effectid><effectcategory>audiolevels</effectcategory><effecttype>audiolevels</effecttype><mediatype>audio</mediatype>'
                   + one('level', f"<valuemin>0</valuemin><valuemax>3.98109</valuemax><value>{c['vol']:.4f}</value>") + '</effect></filter>')
        if abs(x - 1) > .001:
            fx += ('<filter><effect><name>Time Remap</name><effectid>timeremap</effectid><effectcategory>motion</effectcategory><effecttype>motion</effecttype>'
                   f'<mediatype>{kind}</mediatype>' + one('variablespeed', '<valuemin>0</valuemin><valuemax>1</valuemax><value>0</value>') + one('speed', f'<valuemin>-100000</valuemin><valuemax>100000</valuemax><value>{x * 100:.2f}</value>') + '</effect></filter>')
        a = F(c['from'] / x)
        return (f'<clipitem id="{kind}-{i}"><name>{escape(c.get("name") or os.path.basename(c["path"]))}</name><enabled>TRUE</enabled><duration>{F(c["long"] / x)}</duration>{speed(fps)}'
                f'<start>{F(c["at"])}</start><end>{F(c["at"] + c["len"])}</end><in>{a}</in><out>{a + F(c["at"] + c["len"]) - F(c["at"])}</out>{file(c)}'
                + (f'<sourcetrack><mediatype>audio</mediatype><trackindex>1</trackindex></sourcetrack>' if kind == 'audio' else '') + fx + '</clipitem>')
    n = 0
    v = a = ''
    for kind, tracks in (('video', video), ('audio', audio)):
        for t in tracks:
            row = ''
            for c in t:
                n += 1
                row += clip(c, n, kind)
            if kind == 'video':
                v += f'<track>{row}</track>'
            else:
                a += f'<track>{row}</track>'
    end = max([c['at'] + c['len'] for t in [*video, *audio] for c in t] or [0])
    spots = ''.join(f'<marker><name>{escape(m.get("n") or "")}</name><comment></comment><in>{F(m["t"])}</in><out>-1</out></marker>' for m in marks)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n<xmeml version="4"><sequence>'
            f'<name>{escape(name)}</name><duration>{F(end)}</duration><rate><timebase>{base}</timebase><ntsc>{drop}</ntsc></rate>'
            f'<media><video><format><samplecharacteristics>{speed(fps)}<width>{w}</width><height>{h}</height><pixelaspectratio>square</pixelaspectratio></samplecharacteristics></format>{v}</video>'
            f'<audio><numOutputChannels>2</numOutputChannels><format><samplecharacteristics><depth>16</depth><samplerate>48000</samplerate></samplecharacteristics></format>{a}</audio></media>{spots}</sequence></xmeml>\n')
