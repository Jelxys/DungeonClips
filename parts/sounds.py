"""Your sound effects: which ones there are, what they sound like, and where they go in a clip.

Claude can't hear them, so every sound has a few words about it here. DungeonClips measures the rest itself: how long it is,
where it really starts, where the loudest bit is, and how loud it is. That way a boom lands right on the word.
"""
import json, os, re, struct, subprocess, threading, time
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from . import store

KINDS = ('.mp3', '.wav', '.ogg', '.oga', '.m4a', '.aac', '.flac', '.aif', '.aiff', '.wma', '.opus', '.mp4', '.webm')
OWN = os.path.join(store.DATA, 'sounds')   # the ones you add yourself. Their names start with my:
FILE = os.path.join(store.SAVES, 'sounds.json')      # what got measured
WORDS = os.path.join(store.SAVES, 'soundwords.json')   # what you wrote about them yourself
RATE = 16000
MOST, LONGEST = 60, 300      # sounds in one clip, and how many seconds one can be
GROUPS = ('Whoosh', 'Hit', 'Riser', 'Pop', 'Click', 'Alert', 'Money', 'Cartoon', 'People', 'Glitch', 'Tech', 'Camera', 'Clock', 'Paper', 'World', 'Music', 'Many in one', 'Other')
LAND = ('Whoosh', 'Hit', 'Riser')   # the loudest bit of these goes on the moment. All the others start there

# group | file | what it is and when it fits. A - in front means that Claude doesn't get offered it. One line for each sound, like:
# Hit|boom.wav|big deep boom. A heavy reveal
# You don't have to. Without it, Claude goes by the file name and by what you write under a sound in the Sounds tab
LIST = """
"""
KNOWN = {}
for _r in LIST.strip().splitlines():
    _g, _n, _t = _r.split('|')
    KNOWN[_n] = (_g.lstrip('-'), _t, not _r.startswith('-'))
# for new files: what the name gives away
GUESS = [('Music', r'\b(music|song|beat|lofi|track|instrumental)\b'), ('Whoosh', r'wh?oo+sh|swi+sh|swipe|swing|transition'), ('Riser', r'riser|build.?up|drum.?roll|suspense'), ('Camera', r'camera|shutter'),
         ('Money', r'cash|money|coin|kaching|register'), ('Cartoon', r'cartoon|goofy|boing|fart|splat|honk|clown|slip|silly'), ('Pop', r'\bpop\b|bubble|cork'), ('Glitch', r'glitch|static|rewind|scratch|fast.?forward'),
         ('Hit', r'\bhit\b|boom|impact|punch|slam|bass|thud|crash|bonk|smack|explo|break|shatter'), ('Click', r'click|\btap\b|select|press'), ('Alert', r'ding|bell|notif|alert|error|wrong|correct|beep|buzz|alarm|discord|message'),
         ('Clock', r'clock|tick|heart'), ('Paper', r'paper|writ|pencil|typ(e|ing)|keyboard|page'), ('People', r'crowd|cheer|laugh|applause|clap|gasp|aww|yay|scream|kids|voice'),
         ('Tech', r'sci.?fi|digital|data|robot|laser|comput|hack|ui\b'), ('World', r'wind|rain|thunder|dog|cat|bird|water|door|car\b|step')]
lock = threading.RLock()
_seen = {'t': 0, 'names': []}


# ---------- which ones there are ----------
def _list(top, pre=''):
    out = []
    try:
        for d, dirs, files in os.walk(top):
            deep = os.path.relpath(d, top)
            if deep.count(os.sep) >= 2:
                dirs[:] = []
            out += [pre + (n if deep == '.' else deep.replace(os.sep, '/') + '/' + n) for n in files if n.lower().endswith(KINDS) and not n.startswith('._')]
            if len(out) > 3000:
                break
    except OSError:
        pass
    return sorted(out, key=str.lower)


def names(fresh=False):
    """Every sound in your folder, then the ones you added. It looks again every few seconds, so new files show up by themselves."""
    with lock:
        if fresh or time.time() - _seen['t'] > 4:
            _seen.update(names=_list(store.settings()['sfx']) + _list(OWN, 'my:'), t=time.time())
        return list(_seen['names'])


def path(name):
    """Only gives back files that are really in your folders."""
    from . import faces
    if not isinstance(name, str):
        return None
    if name.startswith('tts:'):   # what a voice said, see speak.py
        from . import speak
        return speak.path(name)
    if name.startswith('my:') and faces.moving(name):   # the sound of a video that you put on the timeline
        return faces.path(name)
    if name not in names():
        return None
    return os.path.join(OWN if name.startswith('my:') else store.settings()['sfx'], *name.removeprefix('my:').split('/'))


def add_own(name, tmp):
    """Keeps a sound you dragged in. tmp is the file it came in as."""
    stem, kind = os.path.splitext(os.path.basename(name))
    kind = kind.lower() if kind.lower() in KINDS else '.mp3'
    base = re.sub(r'[^\w \-]', '', stem).strip()[:60] or 'sound'
    os.makedirs(OWN, exist_ok=True)
    with lock:
        out, n = base + kind, 1
        while os.path.exists(os.path.join(OWN, out)):
            n += 1
            out = f'{base} {n}{kind}'
        store.put(tmp, os.path.join(OWN, out))
        names(True)
    measure(['my:' + out])
    return 'my:' + out


def drop_own(name):
    if name in names(True) and name.startswith('my:'):
        os.remove(path(name))
        names(True)


# ---------- measuring them ----------
CODES = '0123456789abcdefghijklmnopqrstuvwxyz'


def look_at(p):
    """How long a sound is, where it starts and stops, where its loudest bit is, and how much louder or softer it has to be."""
    from .find import QUIET, tool
    r = subprocess.run([tool('ffmpeg'), '-v', 'error', '-i', p, '-map', '0:a:0', '-vn', '-ac', '1', '-ar', str(RATE), '-t', '600', '-f', 'f32le', '-'], capture_output=True, creationflags=QUIET, timeout=90).stdout
    x = np.nan_to_num(np.frombuffer(r[:len(r) // 4 * 4], np.float32))
    if len(x) < RATE * .03 or np.abs(x).max() < 1e-4:
        return {'len': round(len(x) / RATE, 2), 'bad': True}
    k = RATE // 100
    y = np.pad(x, (0, -len(x) % k)).reshape(-1, k)
    rms = np.sqrt((y ** 2).mean(1))
    db = 20 * np.log10(rms + 1e-6)
    on = np.flatnonzero(db > db.max() - 34)
    soft = np.convolve(rms, np.ones(4) / 4, 'same')
    slow = np.sqrt(np.convolve(rms ** 2, np.ones(min(20, len(rms))) / min(20, len(rms)), 'same'))   # a fifth of a second is about how the ear judges it
    peak = float(np.abs(x).max())
    gain = min(10 ** ((-17 - 20 * np.log10(slow.max() + 1e-6)) / 20), .7 / peak)
    n = max(1, min(1200, int(len(x) / RATE * 25)))
    top = np.array([p.max() for p in np.array_split(np.abs(x), n)])
    return {'len': round(len(x) / RATE, 3), 'lead': round(max(0, int(on[0]) - 1) * .01, 2), 'end': round(min(len(x) / RATE, (int(on[-1]) + 6) * .01), 2), 'hit': round(int(soft.argmax()) * .01, 2),
            'gain': round(float(min(8, max(.05, gain))), 3), 'wave': ''.join(CODES[int(v)] for v in np.sqrt(top / top.max()) * 35)}


def saved():
    try:
        return store.read_json(FILE, lambda d: {k: v for k, v in d.items() if isinstance(v, dict) and 'len' in v and 's' in v})
    except (OSError, ValueError):
        return {}


_have = None


def info():
    global _have
    with lock:
        if _have is None:
            _have = saved()
        return _have


def _stamp(p):
    s = os.stat(p)
    return [s.st_size, round(s.st_mtime, 1)]


def measure(only=None):
    """Measures the new and changed ones. The rest is kept from last time. Four at once, so it stays quick without taking over the PC."""
    todo = []
    for n in only or names(True):
        try:
            p = path(n)
            if p and info().get(n, {}).get('s') != _stamp(p):
                todo.append((n, p))
        except OSError:
            pass

    def one(x):
        try:
            return x[0], {**look_at(x[1]), **({'gain': 1} if x[0].startswith('tts:') else {}), 's': _stamp(x[1])}   # a voice is as loud as you already
        except Exception:   # a damaged file. It stays in the list, but it can't be used
            return x[0], None
    if not todo:
        return 0
    with ThreadPoolExecutor(4) as pool:
        got = list(pool.map(one, todo))
    with lock:
        new = {**info(), **{n: i for n, i in got if i}}
        if not only and os.path.isdir(store.settings()['sfx']):   # an unplugged drive is no reason to forget them
            keep = set(names())
            new = {n: i for n, i in new.items() if n in keep or n.startswith(('my:', 'tts:'))}
        global _have
        _have = new
        store.write_json(FILE, new)
    return len(got)


def about(name):
    """What is known about one sound. It gets measured first if that didn't happen yet."""
    if name not in info() and path(name):
        measure([name])
    i = info().get(name)
    return i if i and not i.get('bad') else None


def wave(name, start=0, span=0):
    """A sound the way the browser can always play it. Some of the files say mp3 but are something else inside."""
    from .find import QUIET, tool
    p = path(name)
    if not p or not (0 <= start < 36000 and 0 <= span <= LONGEST):
        return None
    raw = subprocess.run([tool('ffmpeg'), '-v', 'error', '-ss', f'{start:.3f}', '-t', f'{span or LONGEST:.3f}', '-i', p, '-map', '0:a:0', '-vn', '-ac', '2', '-ar', '44100', '-f', 's16le', '-'], capture_output=True, creationflags=QUIET, timeout=60).stdout
    if not raw:
        return None
    return b'RIFF' + struct.pack('<I', 36 + len(raw)) + b'WAVEfmt ' + struct.pack('<IHHIIHH', 16, 1, 2, 44100, 176400, 4, 16) + b'data' + struct.pack('<I', len(raw)) + raw


def kind_of(p):
    """What's inside a file: a for sound, v for video, both, or nothing for a picture."""
    from .find import QUIET, tool
    r = subprocess.run([tool('ffprobe'), '-v', 'error', '-show_entries', 'stream=codec_type,codec_name:stream_disposition=attached_pic:format=format_name', '-of', 'json', p], capture_output=True, creationflags=QUIET, timeout=60).stdout
    d = json.loads(r or b'{}')
    if re.search(r'image2|_pipe|gif|webp', d.get('format', {}).get('format_name', '')):
        return ''
    return ''.join(sorted({'audio': 'a', 'video': 'v'}[s['codec_type']] for s in d.get('streams', []) if s.get('codec_type') in ('audio', 'video') and not s.get('disposition', {}).get('attached_pic'))).replace('aa', 'a').replace('vv', 'v')


# ---------- what they sound like ----------
def words():
    try:
        return store.read_json(WORDS, lambda d: {str(k): v for k, v in d.items() if isinstance(v, str)})
    except (OSError, ValueError):
        return {}


def keep(new):
    with lock:
        s = words()
        for k, v in new.items():
            v = ' '.join(str(v).split())[:160]
            if v and v != KNOWN.get(k, ('', ''))[1]:
                s[k] = v
            else:
                s.pop(k, None)
        store.write_json(WORDS, s)


def group(name):
    if name in KNOWN:
        return KNOWN[name][0]
    t = os.path.splitext(name.removeprefix('my:'))[0].replace('_', ' ').lower()
    if info().get(name, {}).get('len', 0) > 45:
        return 'Music'
    return next((g for g, p in GUESS if re.search(p, t)), 'Other')


def nice(name):
    t = os.path.splitext(name.removeprefix('my:').rsplit('/', 1)[-1])[0]
    t = re.sub(r'\.(wav|mp3|2)$|\((HD|MP3_160K|no copyright ?|\s*256kbps cbr ?|MOST VIEWED VIDEO)\)|^onlymp3\.to - |-[\w-]{11}-\d+k-\d+$|- SFX Producer$|\bno copyright( free use)?\b|(?<=-)\d{4,6}$|_[\w-]{11}_\d+$', '', t, flags=re.I)
    t = re.sub(r'^mixkit-|(?<=[a-z])-\d{3,6}$|^-', '', t)
    t = re.sub(r'[_\s]+', ' ', re.sub(r'(?<=\w)-(?=\w)', ' ', t)).strip(' -.') or name
    t = re.sub(r'(?i)(?<=\w)( -)? (sound ?effects?|sound fx|sfx|\.mp3)\b', '', t).strip(' -.') or t
    t = re.sub(r'^\((.*)\)$', r'\1', t) if t.count('(') == t.count(')') else t.replace('(', '').replace(')', '')
    t = re.sub(r'  +', ' ', t.replace('- Free Music to use, - TALK#1', '')).strip(' -.') or t
    t = re.sub(r'^\d{1,2}[ .-]+(?=[A-Za-z]{3})', '', t)   # 06 Drum Roll
    return t[0].upper() + t[1:]


def every():
    """All of them for the page."""
    w, out = words(), []
    for n in names():
        i, k = info().get(n) or {}, KNOWN.get(n)
        out.append({'n': n, 't': nice(n), 'g': group(n), 'd': w.get(n) or (k[1] if k else ''), **{x: i[x] for x in ('len', 'lead', 'end', 'hit', 'gain', 'wave') if x in i}, **({'bad': 1} if i.get('bad') else {}), **({} if i else {'new': 1})})
    return out


def stamp():
    """Changes when there's something new, so the page only asks for the list when it has to."""
    n = names()
    return f'{len(n)}-{len(info())}-{hash(tuple(n)) & 0xffffff:x}'


def shelf(music=False):
    """The list for Claude. With music it's also the songs and the censor beeps, for when you ask for something yourself."""
    w, rows = words(), []
    for n in names():
        i = about(n) if n in info() else None
        k = KNOWN.get(n)
        g = group(n)
        if not i or g == 'Many in one' or g == 'Music' and not music or k and not k[2] and not music:
            continue
        rows.append(f"{n} | {g} | {i['end'] - i['lead']:.1f}s | {w.get(n) or (k[1] if k else nice(n))}")
    return 'Sounds you can use, as file name | kind | length | what it is:\n' + ('\n'.join(rows) or 'none, so leave them out') + '\n'


# ---------- sounds in a clip ----------
NUM = lambda x, a, b: min(b, max(a, float(x)))


def clean(sfx, length, most=None):
    """Only lets through sounds that make sense."""
    out = []
    for s in sfx[:most or MOST]:
        g = {'f': str(s['f'])[:240], 'at': round(NUM(s['at'], 0, max(0, length - .05)), 3), 'len': round(NUM(s['len'], .05, 600 if most else LONGEST), 3), 'from': round(NUM(s.get('from') or 0, 0, 3600), 3),
             'vol': int(NUM(s.get('vol', 100), 0, 200)), 'tr': s['tr'] if re.fullmatch('a[2-8]', str(s.get('tr'))) else 'a2'}
        for k in ('fin', 'fout'):
            g[k] = round(NUM(s.get(k) or 0, 0, min(20, g['len'])), 2)
        if s.get('why'):
            g['why'] = ' '.join(re.sub(r'[\u2013\u2014]', ',', str(s['why'])).split())[:140]
        if s.get('low'):   # everything else goes quieter while this talks
            g['low'] = 1
        if s.get('q'):   # the message that it reads. They move together
            g['q'], g['qa'] = str(s['q'])[:40], round(NUM(s.get('qa') or 0, -60, 60), 3)
        if g['f'].startswith('tts:'):   # which voice you picked, and which take it is
            g['v'], g['k'] = str(s.get('v') or '')[:90], int(NUM(s.get('k') or 0, 0, 999))
        if any(v != v for v in g.values()):   # not a number
            raise ValueError
        out.append(g)
    return sorted(out, key=lambda s: s['at'])


BASE = {'v2': 'Emotes', 'a1': 'Stream', 'a2': 'Sounds'}   # these are always there


def clean_tracks(rows):
    out = {}
    for t in rows[:20]:
        i = str(t.get('id'))
        if not re.fullmatch('v[2-6]|a[1-8]', i) or i in out:
            continue
        out[i] = {'id': i, 'name': ' '.join(str(t.get('name') or BASE.get(i) or '').split())[:24], 'vol': int(NUM(t.get('vol', 100), 0, 100 if i == 'a1' else 200)), 'off': bool(t.get('off')), 'lock': bool(t.get('lock'))}
    return [out[i] for i in sorted(out)]


def tracks(clip):
    """All the tracks of a clip by name, also the ones that are always there and the ones that something is on."""
    used = {x.get('tr') for x in (clip.get('sfx') or []) + (clip.get('fx') or [])} - {None}
    out = {i: {'id': i, 'name': BASE.get(i, ''), 'vol': 100, 'off': False} for i in {*BASE, *used}}
    out.update({t['id']: t for t in clip.get('tracks') or []})
    return out


def heard(clip, m, end):
    """Every sound that ends up in the finished video, with its times there. page.html has the same thing."""
    tr, out, cuts = tracks(clip), [], clip.get('cuts') or []
    for s in clip.get('sfx') or []:
        t = tr.get(s['tr']) or tr['a2']
        if t['off'] or s['at'] >= clip['out'] - .02 or any(q['at'] + .05 < s['at'] < q['at'] + q['len'] - .05 for q in cuts):   # it was on a part that's cut out
            continue
        skip = max(0, clip['in'] - s['at'])
        out.append({**({'low': 1} if s.get('low') else {}), 'f': s['f'], 'at': m(s['at']), 'from': s['from'] + skip, 'len': s['len'] - skip, 'fin': 0 if skip else s['fin'], 'fout': s['fout'], 'vol': s['vol'] / 100 * t['vol'] / 100})
    for f in clip.get('fx') or []:   # videos on the timeline bring their own sound
        t = tr.get(f.get('tr', 'v2')) or tr['v2']
        if f['kind'] == 'face' and f.get('vol') and not t['off'] and f['at'] + f['len'] > clip['in']:
            a, b = m(f['at']), m(f['at'] + f['len'])
            out.append({'f': f['f'], 'at': a, 'from': f.get('from') or 0, 'len': b - a, 'fin': 0, 'fout': .03, 'vol': f['vol'] / 100})
    good = []
    for f in clip.get('fx') or []:   # a cutaway is quiet, unless you turned it up
        if f['kind'] == 'away' and f.get('vol') and f.get('path') and f['at'] + f['len'] > clip['in']:
            a, b = m(f['at']), min(end, m(f['at'] + f['len']))
            if b - a > .05:
                good.append({'f': f['f'], 'at': a, 'from': f.get('from') or 0, 'len': b - a, 'fin': .03, 'fout': .03, 'vol': f['vol'] / 100, 'path': f['path']})
    for s in out:
        s['len'] = min(s['len'], end - s['at'])
        i = about(s['f']) if s['len'] > .03 and s['vol'] > 0 else None
        if i and s['from'] < i['len'] - .02:
            s['len'] = min(s['len'], i['len'] - s['from'])
            good.append({**s, 'vol': s['vol'] * i['gain'], 'path': path(s['f'])})
    return good


def edges(path, segs, words):
    """How much has to stay silent at the start and the end of every piece, in seconds. A cut can leave a scrap of the sound next to it: a tiny
    bit of noise, then nothing, then your first word. That sounds like a glitch. A word that's in the captions always stays."""
    from .find import QUIET, tool
    a0, k = segs[0][0], RATE // 100
    raw = subprocess.run([tool('ffmpeg'), '-v', 'error', '-ss', f'{a0:.3f}', '-i', path, '-t', f'{segs[-1][1] - a0:.3f}', '-map', '0:a:0', '-vn', '-ac', '1', '-ar', str(RATE), '-f', 's16le', '-'],
                         capture_output=True, creationflags=QUIET, timeout=90).stdout
    x = np.frombuffer(raw[:len(raw) // 2 * 2], np.int16).astype(np.float32) / 32768
    db = 10 * np.log10((x[:len(x) // k * k].reshape(-1, k) ** 2).mean(1) + 1e-9)   # one number for every 10 ms

    def scrap(d):
        if len(d) < 60 or d[:2].max() < -42:   # it starts in silence, so that's fine
            return 0
        still = d < min(-42, d[:20].max() - 15)
        return next((i / 100 for i in range(2, 21) if still[i:i + 8].all()), 0)
    out = []
    for s, e in segs:
        d = db[int(round((s - a0) * 100)):int(round((e - a0) * 100))]
        a, b = scrap(d), scrap(d[::-1])
        if any(w[0] < s + a - .03 and w[1] > s + .03 for w in words):
            a = 0
        if any(w[0] < e - .03 and w[1] > e - b + .03 for w in words):
            b = 0
        out.append((a, b))
    return out


def lift(path, segs):
    """How many dB louder the finished video gets. It's one number for the whole clip, so it sounds just like the preview. loudnorm did this
    before, but in one go it keeps turning the volume up and down while you talk."""
    from .find import QUIET, tool
    keep = '+'.join(f'between(t,{s:.3f},{e:.3f})' for s, e in segs)
    r = subprocess.run([tool('ffmpeg'), '-hide_banner', '-nostats', '-i', path, '-map', '0:a:0', '-vn', '-af', f"aselect='{keep}',asetpts=N/SR/TB,aformat=channel_layouts=stereo,ebur128=peak=true", '-f', 'null', '-'],
                       capture_output=True, encoding='utf-8', errors='replace', creationflags=QUIET, timeout=120).stderr
    loud, top = re.findall(r'I:\s+(-?[\d.]+) LUFS', r), re.findall(r'Peak:\s+(-?[\d.]+) dBFS', r)
    if not loud or not top or float(loud[-1]) < -60:   # nothing to hear
        return 0.
    return round(max(-20., min(24., -14 - float(loud[-1]), 6.5 - float(top[-1]))), 2)   # at most 8 dB of the peaks get held back, more sounds squashed


def mix(clip, m, end, n, voice, up, talks=()):
    """Lays the sounds under the voice. n is the number of the first free input, up is from lift(). Gives back the extra inputs and the filters, and [snd] is the result.
    talks is when somebody talks, if music has to be quieter then. Short sounds stay the way they are."""
    from .fx import ducking, talks as joined
    a1, ss = tracks(clip)['a1'], heard(clip, m, end)
    vol = 0 if a1['off'] else a1['vol'] / 100
    talk = joined([(s['at'], s['at'] + s['len']) for s in ss if s.get('low')])   # a voice reads something
    under = ducking(talk, 0, end, UNDER)
    graph = f'{voice}aformat=sample_fmts=fltp:channel_layouts=stereo,volume={up:.2f}dB,aresample=192000,alimiter=limit=.84:level=0:attack=5:release=80:latency=1,aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo' + (f',volume={vol:.3f}' if vol != 1 else '') + (f",volume=eval=frame:volume='{under}'" if under else '')
    if not ss:
        return [], graph + '[snd]'
    args, graph, pads = [], graph + '[voice]', ''
    for s in ss:
        args += ['-ss', f"{s['from']:.3f}", '-t', f"{s['len']:.3f}", '-i', s['path']]
        out = max(.008, min(s['fout'], s['len']))
        low = '*'.join(x for x in (ducking(talks, s['at'], s['len']), ducking(talk, s['at'], s['len'], UNDER)) if x) if s['len'] > LONG and not s.get('low') else ''
        graph += (f";[{n}:a:0]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,asetpts=PTS-STARTPTS,volume={s['vol']:.4f}" + (f",volume=eval=frame:volume='{low}'" if low else '')
                  + (f",afade=t=in:d={min(s['fin'], s['len']):.3f}" if s['fin'] else '') + f",afade=t=out:st={max(0, s['len'] - out):.3f}:d={out:.3f},adelay={int(s['at'] * 1000)}:all=1[y{n}]")
        pads, n = pads + f'[y{n}]', n + 1
    return args, graph + f';[voice]{pads}amix=inputs={len(ss) + 1}:normalize=0:dropout_transition=0:duration=first,alimiter=limit=.84:level=0:attack=2:release=60[snd]'


UNDER = .22   # how loud the rest still is while a voice reads something. page.html has the same number
LONG = 4   # a sound that's longer than this counts as music


def lane(sfx, m, clip, u, n):
    """The first sound track that has room there. If none has, it makes one more."""
    for i in [f'a{x}' for x in range(2, 9)]:
        if not any(s['tr'] == i and m(s['at']) < u + n and m(s['at']) + s['len'] > u for s in sfx):
            return i
    return 'a2'


HOW = """Sounds go by what happens. Put one where it makes the joke land harder: on the punch word, or in the silence right after a line. Think about what an editor of funny Shorts would do.
Most of them should be about what is said or what happens right there, and that is what makes them funny: a shutter when somebody gets caught, a kaching for money, an error or a failing computer when something makes no sense, a clock or a heartbeat in an awkward wait, glass for a broken heart, a sad power-down when somebody gives up, a crowd that gasps, a bell when a fight starts, a drum roll before a reveal. Read the whole list and look for the one that fits this exact line. Pops, clicks and whooshes that go with a picture, a cut or a zoom are only small extras: at most two of those. The boom is the easy choice, so use it at most once, and only if nothing fits better.
word is the number of the word where the sound lands. DungeonClips lines it up by itself, so the loudest bit of a whoosh, a hit or a riser is right on that word, and every other sound starts there. For a cut, use the first word after the cut.
sound is the exact file name from the list. Compare what the sound is with what is being said or done, and don't go by one shared word. Short ones (under 2 seconds) are almost always better. Don't use the same one twice in a clip, except for small pops and whooshes.
volume: 100 is normal and sits under the voice. 60 to 80 for clicks, pops and whooshes that go with a picture or a cut, 110 to 130 for the one big punchline. Never put a loud or long sound on top of words that matter for the joke.
why: for @ME@, at most 12 plain words, like: the roast lands on "nobody asked". No dashes.
Too many sounds feel cheap. A clip that works without one gets none, and a wrong sound is worse than no sound."""


def place(got, clip, m, back, end, most):
    """Puts the sounds that Claude picked on their words."""
    ws, out, old = clip['words'], [], [s for s in clip.get('sfx') or [] if not s.get('why')]   # the ones you put in yourself stay
    for g in got:
        if len(out) >= most or not 0 <= g['word'] < len(ws):
            continue
        t, i = ws[g['word']][0], about(g['sound'])
        if not i or not clip['in'] <= t < clip['out'] - .1 or any(q['at'] + .05 < t < q['at'] + q['len'] - .05 for q in clip.get('cuts') or []):
            continue
        start = i['lead']
        if group(g['sound']) in LAND:
            start = max(start, i['hit'] - 2.5)   # a very long build-up only gets its last bit
            u = m(t) - (i['hit'] - start)
            if u < 0:
                start, u = start - u, 0
        else:
            u = m(t)
        n = min(i['end'] - start, 4 if i['end'] - start < 6 else 3, end - u)
        if n < .05 or any(abs(m(x['at']) - u) < .35 for x in out):
            continue
        out.append({'f': g['sound'], 'at': back(u), 'from': start, 'len': n, 'vol': NUM(g.get('volume', 100), 20, 150), 'fin': 0, 'fout': .4 if n < i['end'] - start - .05 else .03, 'why': g.get('why') or 'Claude put it here', 'tr': lane(old + out, m, clip, u, n)})
    return clean(old + out, clip['len'])


def level(vid, cid):
    """How loud your voice is in this clip. The preview needs that, because the finished video gets evened out and the preview doesn't."""
    from . import fx, render
    c, d = store.clip_of(store.load(vid), cid), store.folder(vid)
    return round(-14 - lift(fx.heard(d, c), render.keeps(c)), 2)
