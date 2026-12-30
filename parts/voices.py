"""Who is talking. A small model on this PC turns a bit of speech into a list of numbers, and the same voice gives nearly the same numbers.
Nothing is sent anywhere. The numbers are kept in saves/voices.json, and taking a person off the list deletes theirs."""
import ctypes, json, os, re, subprocess, threading
import numpy as np
from . import store

MODEL = os.path.join(store.HERE, 'models', 'voice.onnx')
_got = {}


def _mel():
    """80 bands from low to high, spaced the way ears hear."""
    m = lambda f: 1127 * np.log(1 + f / 700)
    lo, hi = m(20.0), m(8000.0)
    step, freq = (hi - lo) / 81, m(np.arange(257) * 16000 / 512)
    out = np.zeros((80, 257), np.float32)
    for i in range(80):
        a = lo + i * step
        out[i] = np.maximum(0, np.minimum((freq - a) / step, (a + 2 * step - freq) / step))
    out[:, 256] = 0
    return out


def bands(sound):
    x = sound.astype(np.float32) * 32768
    n = 1 + (len(x) - 400) // 160
    f = x[np.arange(400)[None] + 160 * np.arange(n)[:, None]]
    f = f - f.mean(1, keepdims=True)
    f = np.concatenate([f[:, :1] * .03, f[:, 1:] - .97 * f[:, :-1]], 1) * np.hamming(400).astype(np.float32)
    p = np.abs(np.fft.rfft(f, 512)) ** 2
    if 'mel' not in _got:
        _got['mel'] = _mel()
    b = np.log(np.maximum(p @ _got['mel'].T, 1.1920929e-07)).astype(np.float32)
    return b - b.mean(0, keepdims=True)


def print_of(sound):
    """The numbers for one voice. It needs about a second of talking."""
    if len(sound) < 9600:
        return None
    if 'net' not in _got:
        import onnxruntime as ort
        o = ort.SessionOptions()
        o.intra_op_num_threads = max(2, (os.cpu_count() or 8) // 4)
        o.log_severity_level = 3
        _got['net'] = ort.InferenceSession(MODEL, o, providers=['CPUExecutionProvider'])
    net = _got['net']
    v = net.run(None, {net.get_inputs()[0].name: bands(sound)[None]})[0][0]
    return v / max(1e-9, float(np.linalg.norm(v)))


# ---------- PEOPLE AND THEIR CAPTION TEMPLATES ----------
PEOPLE, PRINTS = os.path.join(store.SAVES, 'people.json'), os.path.join(store.SAVES, 'voices.json')
one = threading.RLock()
SHOW = store.DEFAULTS['look']['font']
FIRST = [('me', 'Me', *store.ME), ('chatbot', 'Chat bot', '#8ccf1f', '#e0522b', '#14180a')]   # everybody else gets added in People


def _read(path, empty):
    def check(x):
        want = ('who', 'key', 'p') if path == PRINTS else ('id', 'name', 'font', 'fw', 'c1', 'c2', 'edge', 'caps', 'scale')
        if not isinstance(x, list) or not all(isinstance(r, dict) and all(k in r for k in want) for r in x):
            raise ValueError('not a list of people')
        return x
    try:
        return store.read_json(path, check)
    except (OSError, ValueError):
        return empty


def people():
    got = _read(PEOPLE, None)
    return got if isinstance(got, list) else [{'id': i, 'name': store.settings()['name'] or n if i == 'me' else n, 'font': SHOW, 'fw': store.DEFAULTS['look']['fw'], 'c1': a, 'c2': b, 'edge': e, 'caps': True, 'scale': 1.0} for i, n, a, b, e in FIRST]


def save_people(rows):
    """Checks and saves the templates. Somebody who is taken off the list loses their voice numbers too."""
    out = []
    for p in rows[:40]:
        if not re.fullmatch(r'[a-z0-9]{1,24}', str(p['id'])) or not all(re.fullmatch('#[0-9a-fA-F]{6}', str(p[k])) for k in ('c1', 'c2', 'edge')):
            raise ValueError
        out.append({'id': p['id'], 'name': str(p['name']).strip()[:30] or 'Somebody', 'font': str(p['font'])[:60], 'fw': min(1.4, max(.25, float(p['fw']))), 'c1': p['c1'], 'c2': p['c2'], 'edge': p['edge'],
                    'caps': bool(p['caps']), 'scale': min(1.5, max(.5, float(p['scale'])))})
    with one:
        store.write_json(PEOPLE, out)
        ids = {p['id'] for p in out}
        old = _read(PRINTS, [])
        if any(x['who'] not in ids for x in old):
            store.write_json(PRINTS, [x for x in old if x['who'] in ids])


def known():
    """How many lines of each person DungeonClips has learned from."""
    n = {}
    for x in _read(PRINTS, []):
        n[x['who']] = n.get(x['who'], 0) + 1
    return n


def lines(words):
    """Splits the words where somebody else could start talking."""
    out, now = [], []
    for i, w in enumerate(words):
        if now:
            q = words[now[-1]]
            if len(now) >= 8 or w[0] - q[1] > .35 or re.search(r'[.!?]$', q[2]) or (w[3:5] or ['']) != (q[3:5] or ['']):
                out.append(now)
                now = []
        now.append(i)
    return out + [now] if now else out


def sound_of(vid, cid):
    p = os.path.join(store.folder(vid), cid + '.mp4')
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', p, '-map', '0:a:0', '-ac', '1', '-ar', '16000', '-f', 's16le', '-'], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768


def piece(sound, a, b):
    if b - a < 1:   # a short line gets a little bit of what's around it
        a, b = a - (1 - b + a) / 2, b + (1 - b + a) / 2
    return sound[max(0, int(a * 16000)):int(b * 16000)]


def tag(vid, cids=None):
    """Works out who says each line. Lines that you set yourself stay, and it leaves a line alone if it isn't sure."""
    with one:
        prints = {}
        for x in _read(PRINTS, []):
            prints.setdefault(x['who'], []).append(np.array(x['p'], np.float32))
        if not prints or not os.path.exists(MODEL):
            return 0
        ids = list(prints)
        mid = {i: (lambda m: m / max(1e-9, float(np.linalg.norm(m))))(np.sum(prints[i], 0)) for i in ids}
        many = 0
        for c in store.load(vid)['clips']:
            if (cids and c['id'] not in cids) or not c['words']:
                continue
            sound, ws, got = sound_of(vid, c['id']), [[*w[:3], *(w[3:5] if len(w) > 4 and w[4] else ['', 0])] for w in c['words']], []
            for g in lines(ws):
                a, b = ws[g[0]][0], ws[g[-1]][1]
                if ws[g[0]][4]:
                    got.append([g, ws[g[0]][3], True, a, b])
                    continue
                v, who = print_of(piece(sound, a, b)), ''
                if v is not None:
                    s = sorted(((max(float(v @ mid[i]), float(np.mean(sorted((float(v @ p) for p in prints[i]), reverse=True)[:3]))), i) for i in ids), reverse=True)
                    need = .36 if b - a >= 1 else .44
                    if s[0][0] >= need and (len(s) < 2 or s[0][0] - s[1][0] >= .06):
                        who = s[0][1]
                got.append([g, who, False, a, b])
            for n, x in enumerate(got):   # a line it isn't sure about, in between two lines of the same person
                if not x[1] and 0 < n < len(got) - 1:
                    p, q = got[n - 1], got[n + 1]
                    if p[1] and p[1] == q[1] and x[3] - p[4] < .8 and q[3] - x[4] < .8:
                        x[1] = p[1]
            who = {ws[i][0]: (x[1], x[2]) for x in got for i in x[0]}
            many += sum(bool(x[1]) for x in got)

            def go(v):
                for w in store.clip_of(v, c['id'])['words']:
                    if w[0] in who and not (len(w) > 4 and w[4]):
                        w[3:5] = [who[w[0]][0], 0]
            store.change(vid, go)
        return many


def teach(vid, cid, a, b, who):
    """You said who is talking in this line, so it learns that voice. An empty who means nobody from the list."""
    if who and who not in {p['id'] for p in people()}:
        raise ValueError
    c = store.clip_of(store.load(vid), cid)
    if not 0 <= a <= b < len(c['words']):
        raise ValueError
    s, e, key = c['words'][a][0], c['words'][b][1], f"{vid}/{cid}/{c['words'][a][0]:.2f}"

    def go(v):
        for w in store.clip_of(v, cid)['words'][a:b + 1]:
            w[3:5] = [who, 1]
    store.change(vid, go)
    with one:
        old = [x for x in _read(PRINTS, []) if x['key'] != key]
        p = print_of(piece(sound_of(vid, cid), s, e)) if who and e - s >= .5 and os.path.exists(MODEL) else None
        if p is not None:
            old.append({'who': who, 'key': key, 'p': [round(float(x), 4) for x in p]})
            mine = [x for x in old if x['who'] == who]
            if len(mine) > 40:
                old.remove(mine[0])
        store.write_json(PRINTS, old)
    tag(vid, [cid])
    return p is not None


def forget(who):
    with one:
        store.write_json(PRINTS, [x for x in _read(PRINTS, []) if x['who'] != who])


def fonts():
    """Every font on this PC."""
    if 'fonts' not in _got:
        from ctypes import wintypes as w

        class LF(ctypes.Structure):
            _fields_ = [('n', w.LONG * 5), ('b', w.BYTE * 8), ('face', w.WCHAR * 32)]
        found, g, u = set(), ctypes.WinDLL('gdi32'), ctypes.WinDLL('user32')
        kind = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.POINTER(LF), ctypes.c_void_p, w.DWORD, w.LPARAM)
        u.GetDC.restype, u.GetDC.argtypes, u.ReleaseDC.argtypes = w.HDC, [w.HWND], [w.HWND, w.HDC]
        g.EnumFontFamiliesExW.argtypes = [w.HDC, ctypes.POINTER(LF), kind, w.LPARAM, w.DWORD]
        ask, dc = LF(), u.GetDC(None)
        ask.b[5] = 1   # any alphabet

        def each(f, *_):
            if not f.contents.face.startswith('@'):
                found.add(f.contents.face)
            return 1
        g.EnumFontFamiliesExW(dc, ctypes.byref(ask), kind(each), 0, 0)
        u.ReleaseDC(None, dc)
        _got['fonts'] = sorted(found, key=str.lower)
    return _got['fonts']
