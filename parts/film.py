"""The Video editor: projects with as many tracks as you like, and the finished video. The page is video.html, and it draws the same things in video.js.

A project is one file in the films folder. The videos in it stay where they are on your PC, so only small copies and pictures go in the project's own folder.
The finished video gets made in pieces. A new piece starts wherever something comes in or goes out, so FFmpeg only ever has a few things to do at once.
A piece that didn't change since the last time doesn't get made again.
"""
import base64, concurrent.futures, contextlib, hashlib, json, math, os, re, shutil, subprocess, threading, time, wave
import numpy as np
from . import faces, files, find, fx, respell, sharper, sounds, store
from .editors import look_at, rows as in_rows, lines
from .find import QUIET, Oops

HOME = os.path.join(os.path.dirname(store.CLIPS), 'films')
LOW = QUIET | subprocess.BELOW_NORMAL_PRIORITY_CLASS
SHOWS = ('.mp4', '.mov', '.m4v', '.mkv', '.webm', '.flv', '.ts', '.avi', '.wmv', '.mpg', '.mpeg')
HEARS = ('.mp3', '.wav', '.m4a', '.ogg', '.flac', '.aac', '.opus', '.wma')
SEES = ('.png', '.jpg', '.jpeg', '.webp', '.bmp', '.gif')
RATE, BEAT = 48000, 50   # sound, and how many times a second its loudness gets written down for the timeline
lock, work, door, letters = threading.RLock(), {}, threading.Semaphore(2), {}
T = {'fade': 'fade', 'black': 'fadeblack', 'white': 'fadewhite', 'wipel': 'wipeleft', 'wiper': 'wiperight', 'wipeu': 'wipeup', 'wiped': 'wipedown', 'soft': 'smoothleft', 'pushl': 'slideleft', 'pushr': 'slideright', 'pushu': 'slideup', 'pushd': 'slidedown',
     'coverl': 'coverleft', 'coveru': 'coverup', 'circle': 'circleopen', 'zoom': 'zoomin', 'pixel': 'pixelize', 'whip': 'slideleft', 'glitch': 'fade', 'shake': 'fade'}   # what FFmpeg calls the transitions
GOES = ('pushl', 'pushr', 'pushu', 'pushd', 'coverl', 'coveru', 'zoom', 'pixel', 'whip', 'glitch', 'shake')   # these move the picture, so on a higher track they only get that track
num = fx.NUM
MOVES = ('px', 'py', 'size', 'turn', 'see')


# ---------- PROJECTS ----------
def where(pid):
    if not re.fullmatch(r'f[0-9a-f]{10}', str(pid)):
        raise Oops("That video project isn't there anymore.")
    return os.path.join(HOME, pid)


def load(pid):
    def good(p):
        p['name'], p['edited'], p['tracks'], p['items'], p['media']
        return p
    try:
        return store.read_json(os.path.join(where(pid), 'project.json'), good)
    except FileNotFoundError:
        raise Oops("That video project isn't there anymore.")
    except ValueError:
        raise Oops("That video project is damaged, and so is its backup.")


def every():
    out = []
    for n in os.listdir(HOME) if os.path.isdir(HOME) else []:
        with contextlib.suppress(Exception):
            p = load(n)
            out.append({'id': n, 'name': p['name'], 'edited': p['edited'], 'long': length(p), 'w': p['w'], 'h': p['h'], 'pic': os.path.exists(os.path.join(where(n), 'cover.jpg'))})
    return sorted(out, key=lambda p: -p['edited'])


def length(p):
    return round(max([i['at'] + i['len'] for i in p['items']] or [0]), 4)


def fresh(name='', w=1920, h=1080, fps=60):
    return {'name': name or 'My video', 'made': time.time(), 'edited': time.time(), 'w': w, 'h': h, 'fps': fps, 'bg': '#000000', 'even': True,
            'tracks': [{'id': 'v1'}, {'id': 'v2'}, {'id': 'v3'}, {'id': 'a1'}, {'id': 'a2'}], 'items': [], 'marks': [], 'media': {}}


word = lambda x, n=80: re.sub(r'[\x00-\x1f]', ' ', str(x or '')).strip()[:n]
COLOR = re.compile(r'#[0-9a-fA-F]{6}')
color = lambda x, d='': x if isinstance(x, str) and COLOR.fullmatch(x) else d


def clean(p, old):
    """Only what makes sense gets saved. The media list comes from here and never from the page."""
    out = {'name': word(p.get('name')) or 'My video', 'made': old['made'], 'edited': time.time(), 'w': int(num(p.get('w'), 128, 4096, 1920)) // 2 * 2, 'h': int(num(p.get('h'), 128, 4096, 1080)) // 2 * 2,
           'fps': p['fps'] if p.get('fps') in (24, 25, 30, 50, 60) else 60, 'bg': color(p.get('bg'), '#000000'), 'even': bool(p.get('even', True)), 'media': old['media']}
    tr = []
    for t in p.get('tracks') or []:
        if re.fullmatch(r'[va]\d{1,2}', str(t.get('id'))) and t['id'] not in [x['id'] for x in tr]:
            tr.append({'id': t['id'], **{k: True for k in ('off', 'lock') if t.get(k)}, **({'name': word(t['name'], 24)} if t.get('name') else {})})
    out['tracks'] = tr[:40] or old['tracks']
    have, items, seen = {t['id'] for t in out['tracks']}, [], set()
    for i in (p.get('items') or [])[:5000]:
        kind, tid = i.get('kind'), i.get('tr')
        if tid not in have or kind not in ('video', 'image', 'text', 'sound') or (kind == 'sound') != (tid[0] == 'a') or kind != 'text' and i.get('m') not in old['media']:
            continue
        g = {'id': word(i.get('id'), 12) or os.urandom(4).hex(), 'tr': tid, 'kind': kind, 'at': num(i.get('at'), 0, 86400), 'len': num(i.get('len'), .02, 86400, 1.)}
        if g['id'] in seen:
            g['id'] = os.urandom(4).hex()
        seen.add(g['id'])
        if kind != 'text':
            g['m'] = i['m']
        if kind in ('video', 'sound'):
            g.update({'from': num(i.get('from'), 0, 86400), 'x': num(i.get('x', 1), .1, 16, 1.), 'vol': num(i.get('vol', 100), 0, 400, 100.), 'fin': num(i.get('fin'), 0, 60), 'fout': num(i.get('fout'), 0, 60)})
            g.update({k: True for k in ('hold', 'duck', 'mute') if i.get(k)})
            if v := {k: x for k, x in fx.clean_voice(i.get('voice')).items() if k != 'duck'}:
                g['voice'] = v
        if kind != 'sound':
            g.update({'px': num(i.get('px', .5), -3, 4, .5), 'py': num(i.get('py', .5), -3, 4, .5), 'size': num(i.get('size', 1), .01, 20, 1.), 'turn': num(i.get('turn'), -3600, 3600), 'see': num(i.get('see', 1), 0, 1, 1.)})
            g['fit'] = i['fit'] if i.get('fit') in ('fill', 'blur') else 'fit'
            for k in ('round', 'blur'):
                if num(i.get(k), 0, 1):
                    g[k] = num(i[k], 0, 1)
            if i.get('flip'):
                g['flip'] = True
            c = [num(x, 0, .95) for x in (i.get('crop') or [])][:4]
            if len(c) == 4 and any(c) and c[0] + c[2] < .97 and c[1] + c[3] < .97:
                g['crop'] = c
            if q := fx.clean_color(i.get('grade')):
                g['grade'] = q
            for k in ('tin', 'tout'):
                if isinstance(i.get(k), dict) and i[k].get('t') in T:
                    g[k] = {'t': i[k]['t'], 'len': num(i[k].get('len'), .05, 5, .5)}
            ks = {num(k.get('t'), 0, 86400): k for k in (i.get('keys') or [])[:200]}
            if ks:
                g['keys'] = [{'t': t, 'px': num(k.get('px', .5), -3, 4, .5), 'py': num(k.get('py', .5), -3, 4, .5), 'size': num(k.get('size', 1), .01, 20, 1.), 'turn': num(k.get('turn'), -3600, 3600), 'see': num(k.get('see', 1), 0, 1, 1.)} for t, k in sorted(ks.items())]
                g['ease'] = i['ease'] if i.get('ease') in ('in', 'out', 'over', 'on') else ''
        if kind == 'text':
            s = i.get('look') or {}
            g['text'] = str(i.get('text') or '')[:2000]
            g['look'] = {'font': word(s.get('font')) or 'Segoe UI', 'px': num(s.get('px'), .01, 1, .08), 'color': color(s.get('color'), '#ffffff'), 'edge': color(s.get('edge'), '#000000'), 'line': num(s.get('line'), 0, 1), 'back': color(s.get('back')), 'wide': num(s.get('wide'), .05, 1.5, .9),
                         'align': s['align'] if s.get('align') in ('left', 'right') else 'center', **{k: True for k in ('bold', 'italic', 'caps', 'shadow') if s.get(k)}, **({'hot': color(s['hot'])} if color(s.get('hot')) else {})}
            if i.get('words'):   # a caption that knows when every word is said, counted from its own start
                g['words'] = [[num(w[0], 0, 600), num(w[1], 0, 600), word(w[2], 60)] for w in i['words'][:40]]
            if i.get('capt'):
                g['capt'] = True
        items.append(g)
    out['items'] = sorted(items, key=lambda i: (i['at'], i['tr']))
    out['marks'] = [{'t': num(m.get('t'), 0, 86400), 'n': word(m.get('n'), 60), **({'b': 1} if m.get('b') else {})} for m in (p.get('marks') or [])[:3000]]
    return out


def told(path):
    """A small file with what's known about something. Empty when it isn't there."""
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def put(pid, p):
    os.makedirs(where(pid), exist_ok=True)
    store.write_json(os.path.join(where(pid), 'project.json'), p)


# ---------- FILES ----------
def size_of(path):
    """How big it looks. A video from a phone can be lying on its side in the file."""
    i = look_at(path)
    s = ((json.loads(find.run([find.tool('ffprobe'), '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=codec_name:stream_side_data=rotation:stream_tags=alpha_mode', '-of', 'json', path])).get('streams') or [{}]) if i['w'] else [{}])[0]
    if any(abs(int(x.get('rotation') or 0)) % 180 == 90 for x in s.get('side_data_list') or []):
        i['w'], i['h'] = i['h'], i['w']
    i['alpha'] = {'vp9': 'libvpx-vp9', 'vp8': 'libvpx'}.get(s.get('codec_name'), '') if (s.get('tags') or {}).get('alpha_mode') == '1' or (s.get('tags') or {}).get('ALPHA_MODE') == '1' else ''   # which reader keeps it see-through
    return i


def add(pid, path, name=''):
    """Puts a file in the project. It stays where it is."""
    path = os.path.normpath(str(path))
    end = os.path.splitext(path)[1].lower()
    if not os.path.isfile(path):
        raise Oops(f"{path} isn't there.")
    if end not in SHOWS + HEARS + SEES:
        raise Oops(f"{os.path.basename(path)} isn't a video, a picture or a sound.")
    with lock:
        p = load(pid)
        for k, m in p['media'].items():
            if os.path.normcase(m['path']) == os.path.normcase(path):
                return k
    try:
        i = size_of(path)
    except Oops:
        raise Oops(f"{os.path.basename(path)} is broken, or it isn't finished yet.")
    kind = 'image' if end in SEES and not (end == '.gif' and i['long'] > .2) else 'video' if i['w'] and end not in HEARS else 'sound'
    if kind == 'sound' and not i['sound'] or kind == 'video' and not i['long']:
        raise Oops(f"I can't find a picture or a sound in {os.path.basename(path)}.")
    with lock:
        p = load(pid)
        k = f"m{max([int(k[1:]) for k in p['media']] or [0]) + 1}"
        p['media'][k] = {'path': path, 'name': word(name) or os.path.splitext(os.path.basename(path))[0][:80], 'kind': kind, 'w': i['w'], 'h': i['h'], 'fps': round(i['fps'], 3), 'long': round(i['long'], 3), 'sound': i['sound'] and kind != 'image', **({'alpha': i['alpha']} if i['alpha'] else {}), **({'loop': True} if end == '.gif' and kind == 'video' else {})}
        put(pid, p)
    return k


def sharp_name(d, name, end):
    """A new file in the project itself."""
    q = os.path.join(d, 'own')
    os.makedirs(q, exist_ok=True)
    base, n = os.path.join(q, files.good_name(name, 'Picture') + ' sharper'), 1
    to = base + end
    while os.path.exists(to):
        n += 1
        to = f'{base} {n}{end}'
    return to


def easy(path):
    """Can a browser play it the way it is?"""
    got = json.loads(find.run([find.tool('ffprobe'), '-v', 'error', '-show_entries', 'stream=codec_type,codec_name,pix_fmt:stream_disposition=attached_pic', '-of', 'json', path])).get('streams') or []
    v = next((s for s in got if s['codec_type'] == 'video' and not (s.get('disposition') or {}).get('attached_pic')), None)
    a = next((s for s in got if s['codec_type'] == 'audio'), None)
    end = os.path.splitext(path)[1].lower()
    pic = not v or v['codec_name'] in ('h264', 'vp8', 'vp9', 'av1') and v.get('pix_fmt') in ('yuv420p', 'yuvj420p')
    snd = not a or a['codec_name'] in ('aac', 'mp3', 'opus', 'vorbis', 'flac') or a['codec_name'].startswith('pcm_') and end == '.wav'
    return pic, snd, end in ('.mp4', '.m4v', '.mov', '.webm', '.mp3', '.wav', '.m4a', '.ogg', '.flac', '.opus', '.aac') and not (end in ('.mov', '.mp4', '.m4v') and a and a['codec_name'].startswith('pcm_'))


def ready(pid, k):
    """Gets a file ready for the timeline: how loud it is, little pictures, and a copy if a browser can't play it. It does that once, in the background."""
    d, m = where(pid), load(pid)['media'][k]
    base, src = os.path.join(d, k), m['path']
    say = work.setdefault((pid, k), {})
    try:
        if not os.path.exists(src):
            return say.update(say='gone')
        if m['kind'] == 'image':
            return say.update(say='ok', v=int(os.path.getmtime(src)))
        with door:
            mark = f"{os.path.getmtime(src)}-{os.path.getsize(src)}-3"
            if told(base + '.json').get('mark') != mark:
                pic, snd, box = easy(src)
                copy_ = not (pic and snd and box)
                if copy_:
                    say['say'] = 'copy'
                    end = '.webm' if m.get('loop') else '.mp4' if m['kind'] == 'video' else '.m4a'
                    how = [] if m['kind'] == 'sound' else ['-c:v', 'copy'] if pic else ['-vf', "scale='min(1280,iw)':-2,format=yuv420p", '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23', '-g', '30']
                    tmp = base + '.new' + end
                    r = subprocess.run([find.tool('ffmpeg'), '-v', 'error', '-y', '-i', src, *(['-map', '0:v:0'] if m['kind'] == 'video' else ['-vn']), *(['-c:v', 'libvpx-vp9', '-pix_fmt', 'yuva420p', '-crf', '28', '-b:v', '0', '-deadline', 'realtime', '-cpu-used', '6', '-an'] if m.get('loop') else ['-map', '0:a:0?', *how, '-c:a', 'aac', '-b:a', '192k', '-ac', '2', '-movflags', '+faststart']), tmp], capture_output=True, creationflags=LOW)
                    if r.returncode:
                        raise Oops('no copy')
                    store.put(tmp, base + '.play' + end)
                say['say'] = 'look'
                if m['sound']:
                    loud(src, base + '.wave')
                if m['kind'] == 'video':
                    n = max(1, min(100, math.ceil(m['long'] / 2)))
                    subprocess.run([find.tool('ffmpeg'), '-v', 'error', '-y', *(['-skip_frame', 'nokey'] if m['long'] > 240 else []), '-i', src, '-an', '-vf', f"fps={n / m['long']:.6f}:round=up,tpad=stop=3:stop_mode=clone,scale=112:63:force_original_aspect_ratio=increase,crop=112:63,tile={n}x1", '-frames:v', '1', '-q:v', '4', base + '.jpg'], capture_output=True, creationflags=LOW)
                store.write_json(base + '.json', {'mark': mark, 'copy': end if copy_ else '', 'n': n if m['kind'] == 'video' else 0})
        i = told(base + '.json')
        say.update(say='ok', v=int(os.path.getmtime(base + '.json')), n=i.get('n') or 0)
    except Exception as e:
        print('film:', k, e)
        say.update(say='bad')


def loud(src, to):
    """How loud it is, 50 times a second, as one number from 0 to 255 each."""
    p = subprocess.Popen([find.tool('ffmpeg'), '-v', 'error', '-i', src, '-vn', '-map', '0:a:0', '-ac', '1', '-ar', '8000', '-f', 's16le', '-'], stdout=subprocess.PIPE, creationflags=LOW)
    n, out = 8000 // BEAT, bytearray()
    while data := p.stdout.read(n * 2 * 3000):
        a = np.abs(np.frombuffer(data[:len(data) // 2 * 2], np.int16).astype(np.int32))
        a = np.pad(a, (0, -len(a) % n)).reshape(-1, n).max(1)
        out += np.minimum(255, a // 128).astype(np.uint8).tobytes()
    p.wait()
    with open(to + '.new', 'wb') as f:
        f.write(out)
    store.put(to + '.new', to)


def state(pid, p=None, start=True):
    p, out = p or load(pid), {}
    for k in p['media']:
        s, there = work.get((pid, k)), os.path.exists(p['media'][k]['path'])
        if s and s.get('say') == 'ok' and not there:
            s.update(say='gone')
        if s and s.get('say') == 'gone' and there:   # it's back
            work.pop((pid, k), None)
            s = None
        if s is None and start:
            s = work[pid, k] = {'say': 'wait'}
            threading.Thread(target=ready, args=(pid, k), daemon=True).start()
        out[k] = dict(s or {})
    return out


def play(pid, k):
    """The file that the page plays."""
    m = load(pid)['media'][k]
    base = os.path.join(where(pid), k)
    end = told(base + '.json').get('copy')
    return base + '.play' + end if end else m['path']


def cleaned(pid, k, v, tell=None):
    """The sound of a file with a cleaner voice in it."""
    if not fx.works(v):
        return ''
    name = f"{k}-{hashlib.sha1(json.dumps(v, sort_keys=True).encode()).hexdigest()[:8]}.flac"
    return fx.voiced(load(pid)['media'][k]['path'], os.path.join(where(pid), name), v, tell)


# ---------- WHERE THINGS ARE ----------
def eased(p, how):
    return {'': p, 'in': p * p, 'out': 1 - (1 - p) * (1 - p), 'over': 1 + 2.70158 * (p - 1) ** 3 + 1.70158 * (p - 1) ** 2}.get(how, p * p * (3 - 2 * p))


def curve(i, k, off, scale=1., add=0.):
    """One number of an item as a formula. off is when the item starts, on the clock of the piece."""
    ks, f = i.get('keys') or [], lambda v: f'{v * scale + add:.4f}'
    if not ks or all(q[k] == ks[0][k] for q in ks):
        return f((ks[0] if ks else i)[k])
    out = f(ks[-1][k])
    for a, b in zip(ks[-2::-1], ks[:0:-1]):
        n = max(.001, b['t'] - a['t'])
        p = f"clip((TT-{off + a['t']:.4f})/{n:.4f},0,1)"
        p = {'': p, 'in': f'({p}*{p})', 'out': f'(1-(1-{p})*(1-{p}))', 'over': f'(1+2.70158*pow({p}-1,3)+1.70158*pow({p}-1,2))'}.get(i.get('ease') or '', f'({p}*{p}*(3-2*{p}))')
        out = f"if(lt(TT,{off + b['t']:.4f}),{f(a[k])}+{(b[k] - a[k]) * scale:.4f}*{p},{out})"
    return f'({out})'


def value(i, k, t):
    ks = i.get('keys') or []
    if not ks:
        return i[k]
    if t <= ks[0]['t']:
        return ks[0][k]
    for a, b in zip(ks, ks[1:]):
        if t < b['t']:
            return a[k] + (b[k] - a[k]) * eased((t - a['t']) / max(.001, b['t'] - a['t']), i.get('ease') or '')
    return ks[-1][k]


# ---------- THE PICTURE ----------
even = lambda x: max(2, int(round(x / 2)) * 2)


class Shot:
    """Everything one export needs to know."""

    def __init__(self, pid, p, h, texts, q='good', card=False):
        self.p, self.pid, self.d, self.runs = p, pid, where(pid), []
        self.H = even(h)
        self.W = even(p['w'] * self.H / p['h'])
        self.k, self.fps, self.texts, self.q, self.card = self.H / p['h'], p['fps'], texts, q, card
        off = {t['id'] for t in p['tracks'] if t.get('off')}
        self.order = [t['id'] for t in p['tracks'] if t['id'][0] == 'v' and t['id'] not in off]
        F = lambda t: int(round(t * self.fps))
        self.F = F
        self.end = F(length(p))
        self.lanes = {}
        for t in self.order:
            row = []
            for i in sorted((i for i in p['items'] if i['tr'] == t), key=lambda i: i['at']):
                a, b = F(i['at']), F(i['at'] + i['len'])
                if b > a and (i['kind'] != 'text' or texts.get(i['id'])):
                    row.append({'i': i, 'a': a, 'b': b, 'to': b})   # to is how long it really stays, with a transition after it
            for n, r in enumerate(row):
                prev = row[n - 1] if n and row[n - 1]['b'] >= r['a'] else None
                if r['i'].get('tin'):
                    r['tin'] = max(1, min(F(r['i']['tin']['len']), r['b'] - r['a']))
                    if prev:
                        prev['to'], r['prev'] = r['a'] + r['tin'], True
                nxt = row[n + 1] if n + 1 < len(row) and row[n + 1]['a'] <= r['b'] else None
                if r['i'].get('tout') and not (nxt and nxt['i'].get('tin')) and not nxt:
                    r['tout'] = max(1, min(F(r['i']['tout']['len']), r['b'] - r['a'] - r.get('tin', 0)))
            self.lanes[t] = row

    def pieces(self):
        """Where the video gets split. Never in the middle of a transition."""
        cuts, busy = {0, self.end}, []
        for row in self.lanes.values():
            strip = [r for r in row if r['i'].get('capt')]
            for r in row:
                if r.get('tin'):
                    busy.append((r['a'], r['a'] + r['tin']))
                if r.get('tout'):
                    busy.append((r['b'] - r['tout'], r['b']))
                if r not in strip:
                    cuts |= {r['a'], r['b']}
        for a, b in busy:
            cuts |= {a, b}
        cuts = sorted(c for c in cuts if 0 <= c <= self.end and not any(a < c < b for a, b in busy))
        out = [cuts[0]]
        for c in cuts[1:]:   # hardly anything on its own isn't worth a new start
            if c - out[-1] >= 3 or c == self.end:
                out.append(c)
        return [(a, b) for a, b in zip(out, out[1:]) if b > a]

    def layer(self, r, A, B, args):
        """One item, as big as the whole video or as its own box. Gives back the filters for it, and where it goes: x, y."""
        i, W, H, R, d = r['i'], self.W, self.H, self.fps, self.d
        a, b = max(r['a'], A), min(r['to'], B)
        n, off, n_in = b - a, (r['a'] - A) / R, args.count('-i')
        if i['kind'] == 'text':
            t = self.texts[i['id']]
            w, h, x = t['w'], t['h'], 1
            if len(t['pics']) == 1:
                args += ['-loop', '1', '-framerate', str(R), '-t', f'{(n + 1) / R:.4f}', '-i', t['pics'][0][1]]
            else:
                args += ['-f', 'concat', '-safe', '0', '-i', self.strip([(max(0, r['a'] + self.F(s) - a), p) for s, p in t['pics']], n)]
            pre = f'fps={R}:start_time=0,format=rgba'
            see, base = True, 1 / t['x']
        else:
            m = self.p['media'][i['m']]
            w, h, see = m['w'], m['h'], i['kind'] == 'image' or bool(m.get('loop') or m.get('alpha'))
            if i['kind'] == 'image':
                args += ['-i', m['path']]
                pre = f'trim=end_frame=1,format=rgba,loop=-1:1,setpts=N/{R}/TB,fps={R}:start_time=0'
            else:
                x = 1 if i.get('hold') else i['x']
                t0 = i['from'] + (0 if i.get('hold') else (a - r['a']) / R * x)
                t0 = t0 % m['long'] if m.get('loop') else min(t0, max(0, m['long'] - 1.5 / (m['fps'] or 30)))
                args += (['-stream_loop', '-1'] if m.get('loop') else ['-c:v', m['alpha']] if m.get('alpha') else []) + ['-ss', f'{t0:.5f}', '-t', f"{1.5 / (m['fps'] or 30) if i.get('hold') else n / R * x + .25:.5f}", '-i', m['path']]
                pre = ('trim=end_frame=1,' if i.get('hold') else f'setpts=PTS/{x:.5f},' if x != 1 else '') + f'fps={R}:start_time=0,tpad=stop_mode=clone:stop=-1'
                if see:
                    pre += ',format=rgba'
        out = f"[{n_in}:v]{pre},trim=end_frame={n},setpts=PTS-STARTPTS"
        c = i.get('crop') or [0, 0, 0, 0]
        cw, ch = w * (1 - c[0] - c[2]), h * (1 - c[1] - c[3])
        if any(c):
            out += f',crop={max(2, round(cw))}:{max(2, round(ch))}:{round(w * c[0])}:{round(h * c[1])}:exact=1'
        if i.get('flip'):
            out += ',hflip'
        if i['kind'] != 'text':
            base = max(W / cw, H / ch) if i['fit'] == 'fill' else min(W / cw, H / ch)
        g = i.get('grade') or {}
        tint = fx.cube(d, g)
        if tint:
            out += ',' + (tint if not see else re.search(r'lut3d=[^,]+', tint)[0].join(['format=gbrap,', ',format=rgba']))
        most = max([i['size'], *(k['size'] for k in i.get('keys') or [])])
        tw, th = cw * base, ch * base   # how big it is at size 1
        if fx.full(g)['v'] >= .01:
            e = fx.edges(d, g, max(2, round(cw)), max(2, round(ch)))
            args += ['-i', os.path.join(d, e)]
            q = f'q{n_in}'
            out += f"{',format=yuv420p' if not see else ''}[{q}];[{n_in + 1}:v]format=rgba[{q}e];[{q}][{q}e]overlay=eof_action=repeat{':format=auto' if see else ''}"
        blur = f",gblur=sigma={i['blur'] ** 2 * 60 * H / 1080:.2f}:steps=2" if i.get('blur') else ''
        moves = any(k[z] != i['keys'][0][z] for z in ('px', 'py', 'size', 'turn') for k in i.get('keys') or [])
        turn = (i['keys'][0] if i.get('keys') else i)['turn'] % 360
        alpha = see or i.get('round') or i.get('see', 1) < 1 or i.get('keys')
        at = lambda k: value(i, k, 0)
        behind = ''
        if i['fit'] == 'blur' and i['kind'] != 'text' and not (i.get('round') or i.get('see', 1) < 1 or i.get('keys')):   # the same video, big and blurry behind itself
            q = f'b{n_in}'
            sw, sh = even(W / 4), even(H / 4)
            behind = f'{out},split[{q}a][{q}b];[{q}a]scale={even(sw * 1.06)}:{even(sh * 1.06)}:force_original_aspect_ratio=increase,format=yuv420p,gblur=sigma={9 * H / 1080:.2f},crop={sw}:{sh},lutyuv=y=16+(val-16)*.75:u=128+(val-128)*.75:v=128+(val-128)*.75,scale={W}:{H},setsar=1[{q}k];[{q}b]'
            out = ''
        if not moves and not turn:
            sw, sh = max(2, round(tw * at('size'))), max(2, round(th * at('size')))
            out += (',' if out else '') + f'scale={sw}:{sh}:flags=bicubic{self.to_yuv(see)}' + blur
            x, y = round(at('px') * W - sw / 2), round(at('py') * H - sh / 2)
            if i.get('round'):
                args_ = self.mask(sw, sh, i['round'])
                args += ['-i', args_]
                k_ = args.count('-i') - 1
                q = f'r{n_in}'
                out += (f",split[{q}a][{q}b];[{q}b]alphaextract[{q}c];[{k_}:v]format=gray[{q}m];[{q}c][{q}m]blend=all_mode=multiply[{q}d];[{q}a][{q}d]alphamerge" if see else f",format=yuv420p[{q}a];[{k_}:v]format=gray[{q}m];[{q}a][{q}m]alphamerge=repeatlast=1") + ',format=yuva420p'
        else:   # anything that moves or turns goes through one filter that can also land between two pixels
            big = max(.02, min(most, 2 * max(W / tw, H / th) if most > 1 else most))
            sw, sh = max(4, round(tw * big)), max(4, round(th * big))
            lim = min(1, 3 * W / sw, 3 * H / sh)
            sw, sh = max(4, round(sw * lim)), max(4, round(sh * lim))
            out += f',scale={sw}:{sh}:flags=bicubic{self.to_yuv(see)}' + blur
            if i.get('round'):
                args += ['-i', self.mask(sw, sh, i['round'])]
                k_ = args.count('-i') - 1
                q = f'r{n_in}'
                out += (f",split[{q}a][{q}b];[{q}b]alphaextract[{q}c];[{k_}:v]format=gray[{q}m];[{q}c][{q}m]blend=all_mode=multiply[{q}d];[{q}a][{q}d]alphamerge" if see else f",format=yuv420p[{q}a];[{k_}:v]format=gray[{q}m];[{q}a][{q}m]alphamerge=repeatlast=1")
            fw, fh = even(max(W, sw + 8)), even(max(H, sh + 8))
            out += f',format=yuva420p,pad={fw}:{fh}:4:4:color=black@0'
            o = off if r['a'] >= A else (r['a'] - A) / R
            o -= (a - A) / R   # the filter counts from where this layer starts
            px, py = curve(i, 'px', o, W), curve(i, 'py', o, H)
            sc, tu = curve(i, 'size', o), curve(i, 'turn', o, math.pi / 180)
            still = not tu.startswith('(') and abs(float(tu)) < 1e-6
            nums = []
            for X, Y in ((0, 0), (W, 0), (0, H), (W, H)):   # which spot of the picture lands in each corner of the video
                dx, dy = f'({X}-{px})', f'({Y}-{py})'
                ux, uy = (dx, dy) if still else (f'({dx}*cos({tu})+{dy}*sin({tu}))', f'({dy}*cos({tu})-{dx}*sin({tu}))')
                nums += [f'{4 + sw / 2:.3f}+{ux}*{sw / tw:.6f}/{sc}', f'{4 + sh / 2:.3f}+{uy}*{sh / th:.6f}/{sc}']
            nums = [v.replace('TT', f'((in-1)/{R})') for v in nums]
            out += ',perspective=' + ':'.join(f"{'xy'[j % 2]}{j // 2}='{v}'" for j, v in enumerate(nums)) + ':sense=source:interpolation=cubic:eval=frame'
            out += f',scale={W}:{H}:flags=bicubic' if (fw, fh) != (W, H) else ''
            x = y = 0
            sw, sh, alpha = W, H, True
        ks = i.get('keys') or []
        if any(k['see'] != ks[0]['see'] for k in ks):
            name = f'see-{n_in}-' + hashlib.sha1(json.dumps([ks, i.get('ease'), a - r['a'], n, R]).encode()).hexdigest()[:12] + '.txt'
            with open(os.path.join(d, name), 'w') as f:
                f.write(''.join(f"{max(0, j / R - .002):.4f} lutyuv@{name[:-4]} a val*{value(i, 'see', (a - r['a'] + j) / R):.4f};\n" for j in range(n)))
            out += f',format=yuva420p,sendcmd=f={name},lutyuv@{name[:-4]}=a=val'   # with a name, or the commands go to the first filter of this kind
        elif at('see') < 1:
            out += f",format=yuva420p,lutyuv=a=val*{at('see'):.4f}"
        if behind:
            out = behind + out + f'[b{n_in}f];[b{n_in}k][b{n_in}f]overlay={x}:{y}'
            x, y, sw, sh = 0, 0, W, H
        flat = not alpha and x <= 0 and y <= 0 and x + sw >= W and y + sh >= H   # nothing shows from behind it
        if flat and (sw, sh) != (W, H):
            out += f',crop={W}:{H}:{-x}:{-y}:exact=1'
            x = y = 0
        if a > A:
            out += f',setpts=PTS+{(a - A) / R:.5f}/TB'
        return out + ',setsar=1', x, y, flat and a == A and b == B, (a - A) / R, (b - A) / R

    def to_yuv(self, see):
        return ':out_color_matrix=bt709:out_range=tv,format=yuva420p' if see else ',setsar=1'

    def mask(self, w, h, r):
        """A white picture with round corners."""
        name = f'round-{w}x{h}-{round(r * 100)}.pgm'
        p = os.path.join(self.d, name)
        if not os.path.exists(p):
            q = r * min(w, h) / 2
            y, x = np.mgrid[0:h, 0:w] + .5
            dx, dy = np.maximum(0, np.abs(x - w / 2) - (w / 2 - q)), np.maximum(0, np.abs(y - h / 2) - (h / 2 - q))
            a = (np.clip(q - np.hypot(dx, dy) + .5, 0, 1) * 255 + .5).astype(np.uint8)
            with open(p + '.new', 'wb') as f:
                f.write(f'P5\n{w} {h}\n255\n'.encode() + a.tobytes())
            store.put(p + '.new', p)
        return p

    def strip(self, pics, n):
        """Pictures after each other, with how long each one stays. pics is a list of (from frame, path)."""
        rows = [(max(0, s), p) for s, p in pics]
        while len(rows) > 1 and rows[1][0] <= 0:
            rows.pop(0)
        rows[0] = (0, rows[0][1])
        rows = [r for r in rows if r[0] < n]
        text = 'ffconcat version 1.0\n'
        for (s, p), e in zip(rows, [r[0] for r in rows[1:]] + [n + 2]):
            if e > s:
                text += f"file '{os.path.basename(p)}'\nduration {(e - s) / self.fps:.6f}\n"
        text += f"file '{os.path.basename(rows[-1][1])}'\n"
        name = os.path.join(self.d, 'strip-' + hashlib.sha1(text.encode()).hexdigest()[:12] + '.txt')
        if not os.path.exists(name):   # the same one stays the same file, so the piece with it doesn't get made again
            with open(name, 'w', encoding='utf-8') as f:
                f.write(text)
        return name

    def captions(self, row, A, B):
        """All the captions of one track in this piece as one strip of pictures. They're all as big as the video is wide."""
        pics, t = [], [r for r in row if r['a'] < B and r['b'] > A]
        for n, r in enumerate(t):
            pics += [(r['a'] + self.F(s) - A, p) for s, p in self.texts[r['i']['id']]['pics']]
            if n + 1 == len(t) or t[n + 1]['a'] > r['b']:
                pics.append((r['b'] - A, self.texts['']['pics'][0][1]))
        if t and t[0]['a'] > A:
            pics.insert(0, (0, self.texts['']['pics'][0][1]))
        return sorted(pics, key=lambda q: q[0])

    def graph(self, A, B):
        """The filters and the inputs for one piece."""
        W, H, R, args, g, n = self.W, self.H, self.fps, [], [], 0
        long = (B - A) / R
        cur = None
        blank = f"color=0x{self.p['bg'][1:]}:s={W}x{H}:r={R}:d={long:.5f},format=yuv420p,setsar=1"

        def on_top(cur, r):
            nonlocal n
            n += 1
            f, x, y, flat, s, e = self.layer(r, A, B, args)
            if flat:
                g.append(f'{f},format=yuv420p[c{n}]')
                if cur:
                    g.append(f'[{cur}]nullsink')
                return f'c{n}'
            if cur is None:
                g.append(blank + f'[z{n}]')
                cur = f'z{n}'
            g.append(f"{f}[l{n}];[{cur}][l{n}]overlay={x}:{y}:eof_action=pass:format=yuv420:enable='between(t,{s - .3 / R:.5f},{e - .5 / R:.5f})'[c{n}]")
            return f'c{n}'

        for t in self.order:
            row = [r for r in self.lanes[t] if r['a'] < B and r['to'] > A]
            capt = [r for r in row if r['i'].get('capt')]
            row = [r for r in row if r not in capt]
            states, turns = [[]], []
            for r in row:
                if r.get('tin') and r['a'] >= A and r['a'] + r['tin'] <= B:
                    states.append([])
                    turns.append((r['i']['tin']['t'], r['a'] - A, r['tin']))
                states[-1].append(r)
                if r.get('tout') and r['b'] - r['tout'] >= A and r['b'] <= B:
                    states.append([])
                    turns.append((r['i']['tout']['t'], r['b'] - r['tout'] - A, r['tout']))
            if not turns:
                for r in row:
                    cur = on_top(cur, r)
            else:
                n += 1
                if cur is None:
                    g.append(blank + f'[z{n}]')
                    cur = f'z{n}'
                k, under = len(states), None
                if t != self.order[0]:
                    turns = [('fade' if a in ('black', 'white') else a, b, c) for a, b, c in turns]
                    if any(a in GOES for a, b, c in turns):   # a see-through picture of its own
                        under = cur
                        g.append(f"color=black@0:s={W}x{H}:r={R}:d={long:.5f},format=yuva420p,setsar=1[o{n}]")
                        cur = f'o{n}'
                g.append(f'[{cur}]split={k}' + ''.join(f'[s{n}x{j}]' for j in range(k)))
                was, ends = n, []
                for j, s in enumerate(states):
                    c = f's{was}x{j}'
                    for r in s:
                        c = on_top(c, r)
                    if under:
                        n += 1
                        g.append(f'[{c}]scale=in_color_matrix=bt709:in_range=tv:out_range=pc,format=gbrap,premultiply=inplace=1,settb=1/{R}[p{n}]')
                        c = f'p{n}'
                    ends.append(c)
                cur = ends[0]
                for (kind, s, long_), nxt in zip(turns, ends[1:]):
                    n += 1
                    if kind in ('glitch', 'shake'):   # a hard cut in the middle, or at the start
                        mid = s + (long_ // 2 if kind == 'glitch' else 0)
                        g.append(f"[{cur}][{nxt}]" + (f"xfade=transition=fade:duration={1 / R:.5f}:offset={(mid - 1) / R:.5f}" if under else f"overlay=format=yuv420:enable='gte(t,{(mid - .5) / R:.5f})'") + f'[x{n}]')
                    else:
                        rgb = kind in ('black', 'white')   # FFmpeg's own black is darker than black in the usual colors of a video
                        f = f'settb=1/{R}' + (f',{fx.RGB}' if rgb else '' if under else ',format=yuv420p')
                        g.append(f"[{cur}]{f}[x{n}a];[{nxt}]{f}[x{n}b];[x{n}a][x{n}b]xfade=transition={T[kind]}:duration={long_ / R:.5f}:offset={s / R:.5f}{',' + fx.YUV if rgb else ''}[x{n}]")
                    cur = f'x{n}'
                    a, e = s / R, (s + long_) / R
                    if kind == 'whip':
                        g.append(f"[{cur}]avgblur=sizeX={max(1, round(60 * W / 1920))}:sizeY=1:enable='between(t,{a + (e - a) * .12:.4f},{e - (e - a) * .12:.4f})'[y{n}]")
                        cur = f'y{n}'
                    if kind == 'glitch':
                        jump = (14, -22, 30, -12, 24, -34, 10, -18)
                        g.append(f'[{cur}]{"null" if under else fx.RGB}' + ''.join(f",rgbashift=rh={round(v * W / 1080)}:bh={-round(v * W / 1080)}:enable='between(t,{a + (e - a) * q / 8 - .3 / R:.4f},{a + (e - a) * (q + 1) / 8 - .5 / R:.4f})'" for q, v in enumerate(jump)) + f'{"" if under else "," + fx.YUV}[y{n}]')
                        cur = f'y{n}'
                    if kind == 'shake':
                        u = f'((in-1)/{R}-{a:.5f})'
                        q = f'(1-clip({u}/{e - a:.4f},0,1))'
                        z, dx, dy = f'(.03*{q})', f'(.024*{q}*sin({u}*61))', f'(.017*{q}*sin({u}*47+1))'
                        l, r_, o, b = f'W*({z}+{dx})', f'W*(1-{z}+{dx})', f'H*({z}+{dy})', f'H*(1-{z}+{dy})'
                        g.append(f"[{cur}]perspective=x0='{l}':y0='{o}':x1='{r_}':y1='{o}':x2='{l}':y2='{b}':x3='{r_}':y3='{b}':sense=source:interpolation=linear:eval=frame:enable='between(t,{a - .3 / R:.4f},{e:.4f})'[y{n}]")
                        cur = f'y{n}'
                if under:
                    n += 1
                    g.append(f'[{cur}]unpremultiply=inplace=1,scale=out_color_matrix=bt709:in_range=pc:out_range=tv,format=yuva420p[y{n}];[{under}][y{n}]overlay=eof_action=pass:format=yuv420[c{n}]')
                    cur = f'c{n}'
            if capt:
                n += 1
                box = self.texts[capt[0]['i']['id']]
                args += ['-f', 'concat', '-safe', '0', '-i', self.strip(self.captions(capt, A, B), B - A)]
                if cur is None:
                    g.append(blank + f'[z{n}]')
                    cur = f'z{n}'
                g.append(f"[{args.count('-i') - 1}:v]fps={R}:start_time=0,format=rgba,scale=iw:ih{self.to_yuv(True)}[l{n}];[{cur}][l{n}]overlay=0:{box['y']}:eof_action=repeat:format=yuv420[c{n}]")
                cur = f'c{n}'
        if cur is None:
            g.append(blank + '[z]')
            cur = 'z'
        g.append(f'[{cur}]trim=end_frame={B - A},setsar=1,format=yuv420p[out]')
        return args, ';\n'.join(g)

    def code(self):
        q = {'small': 25, 'good': 20, 'best': 16}[self.q]
        if self.card:
            return ['-c:v', 'h264_nvenc', '-preset', 'p5', '-rc', 'vbr', '-cq', str(q + 2), '-b:v', '0', '-bf', '2'] if card() == 'nvenc' else ['-c:v', 'h264_amf', '-quality', 'quality', '-rc', 'cqp', '-qp_i', str(q), '-qp_p', str(q + 2)]
        return ['-c:v', 'libx264', '-preset', 'faster' if self.q != 'best' else 'medium', '-crf', str(q)]

    def film(self, A, B, tell):
        """Makes one piece, or takes the one from last time. Gives back its file."""
        args, g = self.graph(A, B)
        used = [f"{x}|{os.path.getmtime(x)}" for x in args if os.path.isabs(x) and os.path.exists(x)]
        name = 'piece-' + hashlib.sha1(json.dumps([6, args, g, used, self.code()]).encode()).hexdigest()[:16]
        out = os.path.join(self.d, name + '.mp4')
        if os.path.exists(out):
            tell(B - A)
            return out
        with open(os.path.join(self.d, name + '.graph'), 'w', encoding='utf-8') as f:
            f.write(g)
        tmp = os.path.join(self.d, name + '.new.mp4')
        p = subprocess.Popen([find.tool('ffmpeg'), '-v', 'error', '-nostats', '-progress', 'pipe:1', '-y', *args, '-/filter_complex', name + '.graph', '-map', '[out]', '-an', '-r', str(self.fps), *self.code(), '-g', str(self.fps * 2), '-pix_fmt', 'yuv420p',
                              '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv', '-video_track_timescale', '60000', tmp], cwd=self.d, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8', errors='replace', creationflags=LOW)
        self.runs.append(p)
        err = []
        threading.Thread(target=lambda: err.append(p.stderr.read()), daemon=True).start()
        done = 0
        for x in p.stdout:
            if x.startswith('frame='):
                with contextlib.suppress(ValueError):
                    now = int(x[6:])
                    tell(now - done)
                    done = now
        p.wait()
        with contextlib.suppress(OSError):
            os.remove(os.path.join(self.d, name + '.graph')) if not p.returncode else None
        if p.returncode:
            with contextlib.suppress(OSError):
                os.remove(tmp)
            time.sleep(.1)
            print('film:', name, (err or [''])[0][-1500:])
            raise Oops("A piece of the video couldn't be made. " + ((err or [''])[0].strip().splitlines() or [''])[-1][:200])
        store.put(tmp, out)
        tell(B - A - done)
        return out


_card = {}


def card():
    """Which graphics card can make video here."""
    if 'x' not in _card:
        _card['x'] = next((e for e in ('nvenc', 'amf') if subprocess.run([find.tool('ffmpeg'), '-v', 'error', '-f', 'lavfi', '-i', 'color=s=640x360:d=0.2', '-c:v', 'h264_' + e, '-f', 'null', '-'], capture_output=True, creationflags=QUIET).returncode == 0), '')
    return _card['x']


# ---------- THE SOUND ----------
def heard(p):
    """Every sound in the video: which item, from when to when, and how it fades. video.js has the same thing."""
    off, out = {t['id'] for t in p['tracks'] if t.get('off')}, []
    for t in p['tracks']:
        row = sorted((i for i in p['items'] if i['tr'] == t['id']), key=lambda i: i['at'])
        for n, i in enumerate(row):
            if t['id'] in off or i['kind'] not in ('video', 'sound') or i.get('mute') or i.get('hold') or not i['vol'] or not p['media'][i['m']]['sound']:
                continue
            fin, fout, more = i['fin'], i['fout'], 0
            prev, nxt = row[n - 1] if n else None, row[n + 1] if n + 1 < len(row) else None
            if i.get('tin') and prev and prev['at'] + prev['len'] >= i['at'] - .001:
                fin = max(fin, min(i['tin']['len'], i['len']))
            if nxt and nxt.get('tin') and i['at'] + i['len'] >= nxt['at'] - .001:   # it goes on under the transition
                more = min(nxt['tin']['len'], nxt['len'])
                fout = max(fout, more)
            out.append({'i': i, 'at': i['at'], 'len': i['len'] + more, 'fin': fin, 'fout': fout, 'vol': i['vol'] / 100, 'duck': bool(i.get('duck'))})
    return out


def talking(pid, p, rows):
    """When somebody talks: where a sound that isn't music is about as loud as it gets. For music that goes quieter."""
    out = []
    for r in rows:
        if r['duck']:
            continue
        i = r['i']
        try:
            with open(os.path.join(where(pid), i['m'] + '.wave'), 'rb') as f:
                a = np.frombuffer(f.read(), np.uint8)
        except OSError:
            continue
        if not len(a):
            continue
        most = max(12, np.percentile(a, 95) * .35)
        s, e = int(i['from'] * BEAT), int((i['from'] + r['len'] * i['x']) * BEAT)
        on = np.flatnonzero(a[s:e] >= most)
        if len(on):
            cut = np.flatnonzero(np.diff(on) > 1)
            for x, y in zip(np.r_[on[0], on[cut + 1]], np.r_[on[cut], on[-1]]):
                out.append((r['at'] + x / BEAT / i['x'], r['at'] + (y + 1) / BEAT / i['x']))
    return fx.talks(out)


def mix(pid, p, to, tell, rate=RATE, only=None, stop=lambda: False):
    """All the sound of the video in one file."""
    rows, n = heard(p), int(math.ceil(length(p) * rate))
    talk = talking(pid, p, rows) if any(r['duck'] for r in rows) else []
    raw = to + '.raw'
    big = np.memmap(raw, np.float32, 'w+', shape=(max(1, n), 2))
    done, one = [0], threading.Lock()

    def add(r):
        i = r['i']
        if stop() or only and not only(r):
            return
        m = p['media'][i['m']]
        src = cleaned(pid, i['m'], i.get('voice')) or m['path']
        run = subprocess.Popen([find.tool('ffmpeg'), '-v', 'error', '-ss', f"{i['from']:.4f}", '-t', f"{r['len'] * i['x'] + .05:.4f}", '-i', src, '-vn', '-map', '0:a:0', '-af', f"aresample={rate}{fx.tempo(i['x'])}", '-ac', '2', '-f', 'f32le', '-'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=LOW)
        at, left, pos = int(round(r['at'] * rate)), int(round(r['len'] * rate)), 0
        while left > 0:
            if stop():
                run.kill()
                break
            data = run.stdout.read(min(left, rate * 8) * 8)
            a = np.frombuffer(data[:len(data) // 8 * 8], np.float32).reshape(-1, 2)
            if not len(a):
                break
            t = (pos + np.arange(len(a))) / rate
            v = np.full(len(a), r['vol'], np.float32)
            v *= np.clip(t / max(.004, r['fin']), 0, 1) * np.clip((r['len'] - t) / max(.004, r['fout']), 0, 1)
            if r['duck'] and talk:
                v *= ducked(talk, t + r['at'])
            k = min(len(a), n - at - pos)
            if k > 0:
                part = a[:k] * v[:k, None]
                with one:
                    big[at + pos:at + pos + k] += part
            pos, left = pos + len(a), left - len(a)
        run.stdout.close()
        run.wait()
        with one:
            done[0] += 1
            tell(done[0] / len(rows))

    with concurrent.futures.ThreadPoolExecutor(6) as pool:   # most of the time goes to opening files, so a few at once
        for t in [pool.submit(add, r) for r in rows]:
            t.result()
    # one steady volume, like the clips have, and never over the top
    gain = 1.
    if p['even'] and not only:
        big.flush()
        gain = 10 ** ((-14 - level(raw, rate)) / 20)
        gain = min(6., max(.1, gain))
    with wave.open(to, 'wb') as w:
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(rate)
        for s in range(0, n, rate * 8):
            w.writeframes((np.clip(big[s:s + rate * 8] * (gain if gain < 1 or not p['even'] else 1), -1, 1) * 32767).astype('<i2').tobytes() if gain <= 1 else (limited(big[s:s + rate * 8] * gain) * 32767).astype('<i2').tobytes())
    del big
    os.remove(raw)
    return to


def limited(a):
    """Rounds off what would be too loud."""
    b = np.abs(a)
    return np.where(b > .8, np.sign(a) * (.8 + .18 * np.tanh((b - .8) / .18)), a)


def level(raw, rate):
    r = subprocess.run([find.tool('ffmpeg'), '-hide_banner', '-f', 'f32le', '-ar', str(rate), '-ac', '2', '-i', raw, '-af', 'ebur128=framelog=quiet', '-f', 'null', '-'], capture_output=True, text=True, encoding='utf-8', errors='replace', creationflags=LOW)
    got = re.findall(r'I:\s+(-?[\d.]+) LUFS', r.stderr)
    return max(-50., float(got[-1])) if got and float(got[-1]) > -69 else -14.


def ducked(talk, t):
    v = np.ones(len(t), np.float32)
    lo, hi = t[0] - 1, t[-1] + 1
    for a, b in talk:
        if b > lo and a < hi:
            v *= 1 - (1 - fx.QUIETER) * np.clip(np.minimum((t - a + fx.IN) / fx.IN, (b + fx.OUT - t) / fx.OUT), 0, 1)
    return v


# ---------- MAKING IT ----------
def save_texts(pid, texts):
    """The page draws the letters, because it has the same fonts and that way they look exactly like in the editor."""
    d, out = where(pid), {}
    for k, t in texts.items():
        pics = []
        for s, data in t['pics']:
            raw = base64.b64decode(data.split(',', 1)[-1])
            if raw[:8] != b'\x89PNG\r\n\x1a\n':
                raise ValueError
            p = os.path.join(d, 'text-' + hashlib.sha1(raw).hexdigest()[:16] + '.png')
            if not os.path.exists(p):
                with open(p, 'wb') as f:
                    f.write(raw)
            pics.append((float(s), p))
        out[str(k)[:12]] = {'w': int(t['w']), 'h': int(t['h']), 'y': int(t.get('y') or 0), 'x': num(t.get('x', 1), .05, 20, 1.), 'pics': pics}
    return out


def make(pid, b, job):
    p = load(pid)
    d = where(pid)
    s = Shot(pid, p, b['h'], b['texts'], b.get('q', 'good'), bool(b.get('card')) and bool(card()))
    if s.end < 1:
        raise Oops('There is nothing on the timeline yet.')
    gone = [m['name'] for k, m in p['media'].items() if any(i.get('m') == k for i in p['items']) and not os.path.exists(m['path'])]
    if gone:
        raise Oops('A file is gone from where it was: ' + ', '.join(gone[:3]))
    done, out, one = [0], [], threading.Lock()

    def tell(n):
        with one:
            done[0] += n
        job.update(say='Making the picture', part=.08 + .86 * min(1, done[0] / s.end))
        if job['off']:
            for r in s.runs:
                r.kill()
            raise find.Stopped
    job.update(say='Mixing the sound', part=.01)
    snd = os.path.join(d, f'sound-{threading.get_ident()}.wav')
    try:
        if any(i['kind'] != 'text' for i in p['items']) and heard(p):
            mix(pid, p, snd, lambda q: job.update(part=.01 + .07 * q), stop=lambda: job['off'])
        if b.get('only'):   # just the sound
            if not os.path.exists(snd):
                raise Oops('There is no sound in this video.')
            job.update(say='Saving the sound', part=.95)
            if b['only'] == 'mp3':
                end = os.path.join(d, 'done.new.mp3')
                find.run([find.tool('ffmpeg'), '-v', 'error', '-y', '-i', snd, '-c:a', 'libmp3lame', '-b:a', '320k', '-id3v2_version', '3', '-metadata', f"title={p['name']}", end], soft=LOW)
            else:
                end = os.path.join(d, 'done.new.wav')
                store.put(snd, end)
            to, note = files.save(end, files.good_name(p['name'], 'My video'), b.get('to') or '', move=True, end='.' + b['only'])
            return job.update(done=True, part=1, to=to, say=note or '')
        parts = s.pieces()
        with concurrent.futures.ThreadPoolExecutor(2) as pool:   # two at a time, because a lot of the work in a piece can't be split
            todo = [pool.submit(s.film, A, B, tell) for A, B in parts]
            try:
                out = [t.result() for t in todo]
            except Exception:
                for t in todo:
                    t.cancel()
                for r in s.runs:
                    r.kill()
                raise
        job.update(say='Putting it together', part=.95)
        with open(os.path.join(d, 'all.txt'), 'w', encoding='utf-8') as f:
            f.write('ffconcat version 1.0\n' + ''.join(f"file '{os.path.basename(x)}'\nduration {(b_ - a_) / s.fps:.6f}\n" for x, (a_, b_) in zip(out, parts)))
        end = os.path.join(d, 'done.new.mp4')
        find.run([find.tool('ffmpeg'), '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', os.path.join(d, 'all.txt'), *(['-i', snd, '-map', '1:a', '-c:a', 'aac', '-b:a', '256k'] if os.path.exists(snd) else []), '-map', '0:v', '-c:v', 'copy', '-t', f'{s.end / s.fps:.5f}', '-movflags', '+faststart', end], soft=LOW)
    finally:
        with contextlib.suppress(OSError):
            os.remove(snd)
    for n in os.listdir(d):   # pieces and letters that aren't in this one
        if n.startswith(('piece-', 'text-', 'strip-', 'see-')) and os.path.join(d, n) not in out and time.time() - os.path.getmtime(os.path.join(d, n)) > 3 * 86400:
            with contextlib.suppress(OSError):
                os.remove(os.path.join(d, n))
    to, note = files.save(end, files.good_name(p['name'], 'My video'), b.get('to') or '')
    if b.get('srt') and (q := srt_of(p)):
        with open(os.path.splitext(to)[0] + '.srt', 'w', encoding='utf-8-sig') as f:
            f.write(q)
    with contextlib.suppress(OSError):
        store.put(end, os.path.join(d, 'done.mp4'))
    job.update(done=True, part=1, to=to, say=note or '')


def srt_of(p):
    return fx.srt([(i['at'], i['at'] + i['len'], ' '.join(i['text'].split())) for i in sorted(p['items'], key=lambda i: i['at']) if i.get('capt') and i['text'].strip()])


def go(pid, what, job, fn):
    def run():
        try:
            fn()
        except find.Stopped:
            job.update(off=True, done=True, say='Stopped.')
        except Oops as e:
            job.update(bad=str(e), done=True)
        except Exception as e:
            import traceback
            print('film:', traceback.format_exc())
            job.update(bad=f"That didn't work: {e}"[:300], done=True)
    work[pid, what] = job
    threading.Thread(target=run, daemon=True).start()


def listen(pid, job):
    """Writes down what's said on the timeline, with a time for every word."""
    p = load(pid)
    wav = os.path.join(where(pid), 'listen.wav')
    job.update(say='Getting the sound ready', part=.05)
    mix(pid, p, wav, lambda q: job.update(part=.05 + .2 * q), 16000, lambda r: not r['duck'] and r['i']['vol'] > 0)
    with wave.open(wav) as w:
        a = np.frombuffer(w.readframes(w.getnframes()), np.int16).reshape(-1, 2).astype(np.float32).mean(1) / 32768
    os.remove(wav)
    if not len(a) or np.abs(a).max() < .003:
        raise Oops("There's no sound on the timeline to listen to.")
    job.update(say='Listening to what you say', part=.3)
    got = respell.heard(find.words_of(a))   # with the words that you taught it
    job.update(done=True, part=1, words=[[round(float(w[0]), 3), round(float(w[1]), 3), w[2].strip()] for w in got if w[2].strip()])


def editors(pid, texts):
    """The timeline for Premiere and other editors, in a folder with every file that it uses."""
    from .editors import fresh as folder
    p = load(pid)
    s = Shot(pid, p, p['h'], texts)
    to, have, vids = folder(files.ready(), files.good_name(p['name'], 'My video') + ' for Premiere'), {}, []

    def bring(src, name):
        if src not in have:
            base, end = files.good_name(name, 'File'), os.path.splitext(src)[1]
            q, n = os.path.join(to, base + end), 1
            while os.path.exists(q):
                n += 1
                q = os.path.join(to, f'{base} {n}{end}')
            files.fits(os.path.getsize(src), to)
            shutil.copyfile(src, q)
            have[src] = {'path': q, **look_at(q)}
        return have[src]
    for t in s.order:
        row = []
        for r in s.lanes[t]:
            i = r['i']
            if i.get('capt'):
                continue
            if i['kind'] == 'text':
                q = bring(texts[i['id']]['pics'][0][1], ' '.join(i['text'].split())[:30] or 'Text')
                base = 1
            else:
                q = bring(p['media'][i['m']]['path'], p['media'][i['m']]['name'])
                base = (max if i['fit'] == 'fill' else min)(p['w'] / q['w'], p['h'] / q['h'])
            still = i['kind'] != 'video'
            row.append({**q, 'fps': q['fps'] if not still else p['fps'], 'long': i['len'] + 10 if still else q['long'], 'name': i.get('text', '')[:40] or p['media'].get(i.get('m'), {}).get('name'), 'at': i['at'], 'len': i['len'], 'from': i.get('from') or 0, 'x': i.get('x') or 1,
                        'scale': base * value(i, 'size', 0) * 100, 'px': (value(i, 'px', 0) - .5) * p['w'] / q['w'], 'py': (value(i, 'py', 0) - .5) * p['h'] / q['h'], 'turn': value(i, 'turn', 0), 'see': value(i, 'see', 0), 'crop': [100 * c for c in i.get('crop') or [0] * 4]})
        if row:
            vids.append(row)
    loud_ = [{**bring(p['media'][r['i']['m']]['path'], p['media'][r['i']['m']]['name']), 'at': r['at'], 'len': r['i']['len'], 'from': r['i']['from'], 'x': r['i']['x'], 'vol': r['vol']} for r in heard(p)]
    name = files.good_name(p['name'], 'My video')
    with open(os.path.join(to, name + '.xml'), 'w', encoding='utf-8') as f:
        f.write(fx.xmeml(p['name'], p['w'], p['h'], p['fps'], vids, in_rows(loud_), p['marks']))
    if q := srt_of(p):
        with open(os.path.join(to, name + '.srt'), 'w', encoding='utf-8-sig') as f:
            f.write(q)
    subprocess.Popen(['explorer', to])
    return to


# ---------- WHAT THE PAGE ASKS FOR ----------
def do(b):
    what, pid = b['do'], b.get('id')
    if what == 'list':
        return {'films': every(), 'card': card()}
    if what == 'new':
        pid = 'f' + os.urandom(5).hex()
        put(pid, fresh(word(b.get('name')), int(num(b.get('w'), 128, 4096, 1920)) // 2 * 2, int(num(b.get('h'), 128, 4096, 1080)) // 2 * 2, b['fps'] if b.get('fps') in (24, 25, 30, 50, 60) else 60))
        return {'id': pid}
    if what == 'clips':   # clips that you finished in here
        out = []
        for v in store.vods():
            for c in v['clips']:
                q = os.path.join(store.folder(v['id']), c['id'] + '-done.mp4')
                if os.path.exists(q):
                    pic = next((c['id'] + e for e in ('-thumb.jpg', '.jpg') if os.path.exists(os.path.join(store.folder(v['id']), c['id'] + e))), '')
                    out.append({'path': q, 'name': c['title'], 'pic': f"/video/{v['id']}/{pic}" if pic else '', 't': os.path.getmtime(q)})
        return {'clips': sorted(out, key=lambda x: -x['t'])[:200]}
    d = where(pid)
    if what == 'open':
        with lock:
            p = load(pid)
        for k in list(p['media']):   # a file that moved or came back gets looked at again
            if (work.get((pid, k)) or {}).get('say') in ('gone', 'bad'):
                work.pop((pid, k), None)
        q = os.path.join(d, 'own')
        lost = [m.groups() for n in (os.listdir(q) if os.path.isdir(q) else []) if (m := re.fullmatch(r'recording-([a-z0-9]+)-(\d+)\.pcm', n)) and time.time() - os.path.getmtime(os.path.join(q, n)) > 25]
        return {'film': p, 'state': state(pid, p), 'job': job_of(pid), 'lost': lost[:9]}   # lost is what you were recording when the app stopped
    if what == 'save':
        with lock:
            p = clean(b['film'], load(pid))
            put(pid, p)
        return {'edited': p['edited']}
    if what == 'cover':
        raw = base64.b64decode(b['pic'].split(',', 1)[-1])
        if raw[:3] == b'\xff\xd8\xff' and len(raw) < 400000:
            with open(os.path.join(d, 'cover.jpg'), 'wb') as f:
                f.write(raw)
        return {}
    if what == 'copy':
        new = 'f' + os.urandom(5).hex()
        with lock:
            p = load(pid)
            put(new, {**p, 'name': (p['name'] + ' copy')[:80], 'made': time.time(), 'edited': time.time()})
        return {'id': new}
    if what == 'drop':   # only the project. The videos on your PC stay
        load(pid)
        if (job_of(pid) or {}).get('done') is False:
            raise Oops('This video is being made right now. Stop that first.')
        shutil.rmtree(d)
        return {}
    if what == 'add':
        got, bad = [], []
        paths = b.get('paths') or []
        if b.get('pick'):
            q = files.pick('files', 'Pick videos, pictures and sounds', b.get('start') or os.path.expanduser('~'))
            paths = q if isinstance(q, list) else [q] if q else []
        if b.get('face'):
            paths = [faces.path(b['face'])]
            if paths[0] and paths[0] != faces.path(b['face'], plain=True):   # you made this one sharper. It gets a copy, so the video keeps it when you go back to the old one
                paths = [sharp_name(d, os.path.splitext(b['face'].removeprefix('my:'))[0], os.path.splitext(paths[0])[1])]
                shutil.copyfile(faces.path(b['face']), paths[0])
        if b.get('sound'):
            paths = [sounds.path(b['sound'])]
        for q in paths[:200]:
            try:
                got.append(add(pid, q, b.get('name') or ''))
            except Oops as e:
                bad.append(str(e))
        p = load(pid)
        return {'got': got, 'bad': bad, 'media': p['media'], 'state': state(pid, p)}
    if what == 'keep':   # a small file that was dropped, and that isn't anywhere on this PC
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', str(b['name']))[-80:] or 'file.png'
        raw = base64.b64decode(b['data'].split(',', 1)[-1])
        q = os.path.join(d, 'own')
        os.makedirs(q, exist_ok=True)
        q, n, (base, end) = os.path.join(q, name), 1, os.path.splitext(os.path.join(q, name))
        while os.path.exists(q):
            n += 1
            q = f'{base} {n}{end}'
        with open(q, 'wb') as f:
            f.write(raw)
        k = add(pid, q)
        p = load(pid)
        return {'got': [k], 'bad': [], 'media': p['media'], 'state': state(pid, p)}
    if what == 'sharp':   # a sharper picture instead of a small one, or back to the old one
        m = load(pid)['media'][b['m']]
        old = m.get('was') or {k: m[k] for k in ('path', 'w', 'h')}
        if m['kind'] != 'image':
            raise Oops('This only works for pictures.')
        made = {k: x for k, x in (m.get('made') or {}).items() if x['of'] == old['path'] and os.path.exists(x['path'])}   # what's made already stays, so the switch takes no time after the first time
        if m.get('was') and m.get('sharp'):
            made.setdefault(m['sharp'], {'path': m['path'], 'w': m['w'], 'h': m['h'], 'of': old['path']})
        if b.get('back'):
            new = {**old, 'was': None, 'sharp': '', 'made': made}
        else:
            k = b['kind'] if b.get('kind') in sharper.KINDS else m.get('as') or ''
            if k not in made:
                to = sharp_name(d, m['name'], '.png')
                r = sharper.make(old['path'], to, k, aim=max(load(pid)['w'], load(pid)['h']))
                k = r['kind']
                made[k] = {'path': to, 'w': r['w'], 'h': r['h'], 'of': old['path']}
            new = {**{x: made[k][x] for x in ('path', 'w', 'h')}, 'was': old, 'sharp': k, 'as': k, 'made': made}
        with lock:
            p = load(pid)
            p['media'][b['m']].update(new)
            put(pid, p)
        work.pop((pid, b['m']), None)
        return {'media': p['media'], 'state': state(pid, p)}
    if what in ('tape', 'said'):   # your voice while you record it. First the pieces, and then it's made into a normal file
        q = os.path.join(d, 'own')
        os.makedirs(q, exist_ok=True)
        rate, n = int(num(b.get('rate'), 8000, 192000, 48000)), 1
        raw = os.path.join(q, f"recording-{re.sub(r'[^a-z0-9]', '', str(b['tape']))[:20]}-{rate}.pcm")
        if what == 'tape':
            with open(raw, 'ab') as f:
                f.write(base64.b64decode(b['data']))
            return {'ok': 1}
        a = np.fromfile(raw, '<i2') if os.path.exists(raw) else np.zeros(0, '<i2')
        a = a[:len(a) // 2 * 2].reshape(-1, 2)
        l, r = (float(np.sqrt((a[:, k][::7].astype(np.float32) ** 2).mean())) if len(a) else 0. for k in (0, 1))
        if max(l, r) < 3:
            with contextlib.suppress(OSError):
                os.remove(raw)
            raise Oops("Nothing was recorded. Is it the right microphone, and isn't it muted?")
        if min(l, r) < .03 * max(l, r):   # some microphones are only on one side
            a = np.repeat(a[:, int(r > l)][:, None], 2, 1)
        while os.path.exists(out := os.path.join(q, f'My voice {n}.flac')):
            n += 1
        if subprocess.run([find.tool('ffmpeg'), '-v', 'error', '-y', '-f', 's16le', '-ar', str(rate), '-ac', '2', '-i', '-', '-ar', '48000', '-c:a', 'flac', out], input=a.tobytes(), capture_output=True, creationflags=LOW).returncode:
            raise Oops("The recording couldn't be saved. Is your disk full?")
        os.remove(raw)
        k = add(pid, out)
        p = load(pid)
        return {'got': [k], 'bad': [], 'media': p['media'], 'state': state(pid, p)}
    if what in ('beats', 'quiet'):
        src = load(pid)['media'][b['m']]['path']
        a, long = num(b.get('from'), 0, 86400), num(b.get('len'), .1, 86400, 60)
        return {'at': fx.beats(src, a, min(long, 3600)) if what == 'beats' else fx.quiet(src, a, long, num(b.get('least'), .3, 10, .6))}
    if what == 'out':   # takes a file out of the project. The file itself stays
        with lock:
            p = load(pid)
            if any(i.get('m') == b['m'] for i in p['items']):
                raise Oops('It is still on the timeline.')
            p['media'].pop(b['m'], None)
            put(pid, p)
        work.pop((pid, b['m']), None)
        return {'media': p['media']}
    if what == 'swap':   # the file moved, so you point at it again
        q = files.pick('file', 'Where is it now?', os.path.dirname(load(pid)['media'][b['m']]['path']))
        if q:
            i = size_of(q)
            with lock:
                p = load(pid)
                m = p['media'][b['m']]
                m.update(was=None, sharp='', made={}, path=q, w=i['w'], h=i['h'], fps=round(i['fps'], 3), long=round(i['long'], 3) if m['kind'] != 'image' else 0, sound=i['sound'] and m['kind'] != 'image')
                put(pid, p)
            work.pop((pid, b['m']), None)
        p = load(pid)
        return {'media': p['media'], 'state': state(pid, p)}
    if what == 'state':
        return {'state': state(pid), 'job': job_of(pid)}
    if what == 'voice':
        q = cleaned(pid, b['m'], fx.clean_voice(b['voice']))
        return {'src': f"/reel/{pid}/{os.path.basename(q)}?v={int(os.path.getmtime(q))}" if q else ''}
    if what == 'make':
        if (job_of(pid) or {}).get('done') is False:
            raise Oops('This video is being made already.')
        files.ready()
        to = ''
        if b.get('as'):
            to = files.save_as(files.good_name(load(pid)['name'], 'My video'), end='.' + b['only'] if b.get('only') in ('mp3', 'wav') else '.mp4')
            if not to:
                return {'off': 1}
        want = {'h': int(num(b.get('h'), 240, 4096, 1080)), 'q': b['q'] if b.get('q') in ('small', 'good', 'best') else 'good', 'card': bool(b.get('card')), 'srt': bool(b.get('srt')), 'only': b['only'] if b.get('only') in ('mp3', 'wav') else '', 'to': to, 'texts': dict(letters.get(pid) or {})}
        job = {'kind': 'make', 'done': False, 'off': False, 'part': 0, 'say': 'Starting', 't': time.time()}
        go(pid, 'job', job, lambda: make(pid, want, job))
        return {'job': job_of(pid)}
    if what == 'letters':   # the text as pictures, a few at a time
        if b.get('first'):
            letters[pid] = {}
        letters.setdefault(pid, {}).update(save_texts(pid, b['texts']))
        return {}
    if what == 'listen':
        if (job_of(pid) or {}).get('done') is False:
            raise Oops('Wait until the video is finished.')
        job = {'kind': 'listen', 'done': False, 'off': False, 'part': 0, 'say': 'Starting', 't': time.time()}
        go(pid, 'job', job, lambda: listen(pid, job))
        return {'job': job_of(pid)}
    if what == 'stop':
        if j := work.get((pid, 'job')):
            j['off'] = True
        return {}
    if what == 'seen':
        work.pop((pid, 'job'), None)
        return {}
    if what == 'show':
        j = work.get((pid, 'job')) or {}
        q = j.get('to') or ''
        if q and os.path.exists(q):
            subprocess.Popen(['explorer', '/select,', q])
        return {}
    if what == 'editors':
        return {'to': editors(pid, dict(letters.get(pid) or {}))}
    raise ValueError


def going():
    return any(k[1] == 'job' and not j.get('done') for k, j in list(work.items()))


def job_of(pid):
    j = work.get((pid, 'job'))
    return dict(j) if j else None


def serve(page, path):
    """What the page plays and shows from a project."""
    m = re.fullmatch(r'/reel/(f[0-9a-f]{10})/(m\d{1,4})\.(play|wave|jpg)', path)
    try:
        if m and m[3] == 'play':
            return page.video(play(m[1], m[2]))
        if m:
            return page.video(os.path.join(where(m[1]), f'{m[2]}.{m[3]}'))
        m = re.fullmatch(r'/reel/(f[0-9a-f]{10})/(cover\.jpg|m\d{1,4}-[0-9a-f]{8}\.flac)', path)
        if m:
            return page.video(os.path.join(where(m[1]), m[2]))
    except (Oops, KeyError):
        pass
    return page.give(404, b'')
