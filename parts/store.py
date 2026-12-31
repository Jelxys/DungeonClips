"""Where everything is saved: your settings, your Buffer key, and one folder per VOD."""
import base64, contextlib, ctypes, hashlib, json, os, re, shutil, threading, time
from ctypes import wintypes

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.environ.get('CLIPLINE_DATA', HERE)   # tests use their own folder, so they can't touch your VODs
SAVES = os.path.join(DATA, 'saves')
CLIPS = os.path.join(DATA, 'clips')
os.environ['PATH'] = os.path.join(HERE, 'tools', 'ffmpeg') + os.pathsep + os.environ.get('PATH', '')   # the setup puts ffmpeg there. Without it, the one on this PC is used
os.makedirs(SAVES, exist_ok=True)
os.makedirs(CLIPS, exist_ok=True)
SETTINGS = os.path.join(SAVES, 'settings.json')
lock = threading.RLock()
THIN = ('Georgia', 'Palatino Linotype', 'Book Antiqua', 'Constantia', 'Cambria')   # fonts with thin letters, so the captions use the bold ones. page.html has the same list

TUBE = 'youtube-direct'   # the place in channels that goes right to YouTube (tube.py). The others are in Buffer

DEFAULTS = {
    'theme': 'jelx', 'sound': True,
    'name': '',               # what people call you, so Claude and the captions spell it right
    'misheard': '',           # what the captions write when they get your name wrong, with commas in between
    'about': '',              # anything Claude should know about you and your stream
    'hide': False,            # its own window, that doesn't show on screen capture
    'channel': '',            # your Twitch name, for finding new VODs
    'tiktok': '',             # your TikTok name, for the chat of your TikTok LIVE. Empty means that nothing looks at TikTok
    'login': '',              # the browser whose Twitch login gets borrowed for Twitch links, like firefox. Empty is off
    'youtube': '',            # your YouTube name, the part after youtube.com/@
    'thumbs': True,           # make a thumbnail for every clip that gets downloaded or posted
    'cover': True,            # and use it as the cover on TikTok and Instagram
    'fetch': True,            # get new versions from the internet by itself. It only counts in a version that has an address for them, see fetch.py
    'watch': False,           # look for new VODs by itself while DungeonClips is open
    'count': 10,              # how many moments to find in each VOD
    'claude': True,           # let Claude pick the best moments and write the titles
    'autopost': False,        # post the best ones without asking
    'story': True,            # look for whole stories, with pieces from anywhere in the VOD
    'autocount': 3,
    'swaps': [],              # words that get replaced in the captions: [what it hears, what you want]
    'hashtags': '', 'tagline': '', 'notes': [],   # notes are your own editing rules, like "never zoom on my face"
    # how a new clip looks. cam is where your camera or avatar sits on the stream: left, top, width and height, from 0 to 1.
    # As long as cam is the one below, nobody has shown DungeonClips where the camera is, so new clips get the game on the full screen
    'look': {'layout': 'stack', 'cam': [0.7, 0.62, 0.3, 0.38], 'pos': 0.5, 'zoom': 1.25, 'style': 'mine',
             'color': '#3fb0fa', 'font': 'Segoe UI Black', 'size': 130, 'y': None, 'titleon': False, 'opener': False, 'censor': False, 'tag': True, 'sign': True, 'signx': None, 'signy': None, 'signw': 880, 'alive': True, 'fw': .504,   # fw is how wide the font's letters are
             # titleon shows the title the whole time, opener shows the hook for the first 3 seconds
             # tag shows your Twitch name at the end, and with sign it's the moving one. signx and signy are the middle of it, if you moved it, and signw is how wide it is
             # the boxes: how tall the camera is, how far the game is zoomed in and how high up it sits, how much of the height "blurred edges" uses, and the bubble's size and place
             'camh': 826, 'gz': 1, 'gy': .5, 'gh': 1, 'bub': 340, 'bx': 50, 'by': 1190,
             'grade': {}, 'voice': {}},   # colors and a cleaner voice, see fx.py
    'folder': '', 'lastas': '',   # where finished videos go, and the folder you picked last with Save as. Empty is Downloads\\DungeonClips
    'faces': '',              # the folder with your reaction pictures
    'sfx': '',                # the folder with your sound effects
    'vault': '',              # a notes folder, like an Obsidian vault. DungeonClips also writes down there how you edit
    'channels': [], 'org': '', 'use': [], 'seen': [],
    'tubeat': ['17:00'],      # YouTube has no schedule with open times like Buffer, so these are the times of day for Next open time
    'tubewait': True,         # uploads to YouTube wait until OBS is closed
    'hushed': [],             # failed posts that you dismissed in the Calendar. They're still in Buffer
    'sharp': True,            # use the sharper ones of your pictures. Off shows all the old ones, and nothing gets lost
    'sharpas': '',            # how a picture gets made sharper the first time: draw, photo, or empty to find out by itself
    'aihome': '',             # the folder on another drive where the AI voices are. Empty is with DungeonClips itself
    'aispeed': True, 'aifun': True, 'airead': True, 'aicolor': True, 'aisharp': True,   # what Claude may use when it edits a new clip by itself, see tricks.py
    'livechat': {},   # the chat window on top of your game: how it looks, and if it was open
    'pcown': [], 'pcon': None,   # On this PC: the folders you added, and the ones that are ticked. None is the ones it starts with
}
NOCAM = list(DEFAULTS['look']['cam'])   # with the camera right here, nobody has shown where it is
ME = ('#3f97ff', '#14cdcd', '#0b1a3d')    # the two colors and the edge of your own captions
UPDATES = ''                              # the GitHub repo with new versions, like owner/name
try:   # a version that's made for one streamer starts with their own look and channel. tools/make_edition.py puts this file there
    with open(os.path.join(HERE, 'parts', 'start.json'), encoding='utf-8') as _f:
        _own = json.load(_f)
    DEFAULTS['look'].update(_own.pop('look', {}))
    ME = tuple(_own.pop('me', ME))
    UPDATES = _own.pop('updates', '') if re.fullmatch(r'[\w.-]+/[\w.-]+', _own.get('updates', '')) else ''
    DEFAULTS.update({k: v for k, v in _own.items() if k in DEFAULTS})
except FileNotFoundError:
    pass


_shut = set()   # files that another program was holding when we wanted to read them


def put(new, to):
    """The new file takes the place of the old one. The player or a virus scanner can be holding one of them for a moment, so it waits for that."""
    for tries in range(40):
        try:
            return os.replace(new, to)
        except PermissionError:
            if tries == 39:
                raise
            time.sleep(.15)


def write_json(path, what):
    if path in _shut:   # what we want to save was made without knowing what's in it, so it would throw that away
        _shut.discard(path)
        raise PermissionError(13, 'Another program is holding this file', path)
    tmp, text = path + '.tmp', json.dumps(what, ensure_ascii=False)   # in one go and without the spaces. That's about 6 times faster for a big VOD
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())   # really on the disk, also if the power goes out right after
    bak = path + '.bak'
    try:   # the one from about a minute ago stays as a backup
        if not os.path.exists(bak) or time.time() - os.path.getmtime(bak) > 60:
            with open(path, encoding='utf-8') as f:
                old = f.read()
            json.loads(old)
            with open(bak, 'w', encoding='utf-8') as f:
                f.write(old)
    except (OSError, ValueError):
        pass
    for tries in range(8):   # a virus scanner can be holding the file for a moment
        try:
            return os.replace(tmp, path)
        except PermissionError:
            if tries == 7:
                raise
            time.sleep(.1)


def read_json(path, check):
    """Reads a file, or its backup if the file got damaged. check gives back the good data or raises ValueError."""
    for p in (path, path + '.bak'):
        try:
            for tries in range(8):   # Windows can be holding the file for a moment
                try:
                    with open(p, encoding='utf-8') as f:
                        text = f.read()
                    break
                except PermissionError:
                    if tries == 7:
                        raise
                    time.sleep(.1)
            _shut.discard(path)
            return check(json.loads(text))
        except (ValueError, TypeError, AttributeError, KeyError) as e:
            bad = e
        except OSError as e:
            bad = e
            if p == path and not isinstance(e, FileNotFoundError):
                _shut.add(path)
                raise
    if not isinstance(bad, OSError) or os.path.exists(path):   # neither one can be read, so keep a copy before something new gets saved over it
        try:
            stem, kind = os.path.splitext(path)
            if os.path.getsize(path) and not os.path.exists(stem + '-broken' + kind):
                shutil.copy2(path, stem + '-broken' + kind)
        except OSError:
            pass
    raise bad if isinstance(bad, (OSError, ValueError)) else ValueError(str(bad))


def _settings(s):
    if not isinstance(s, dict):
        raise ValueError('not settings')
    ok = lambda x, d: isinstance(x, (int, float)) and not isinstance(x, bool) if isinstance(d, (int, float)) and not isinstance(d, bool) else d is None or isinstance(x, type(d))
    s = {k: v for k, v in s.items() if k in DEFAULTS and ok(v, DEFAULTS[k])}
    if 'look' in s:
        s['look'] = _look(s['look'])
    return s


def _look(k):
    d = DEFAULTS['look']
    num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)
    out = {a: b for a, b in k.items() if a in d and (b is None if d[a] is None and not num(b) else num(b) if d[a] is None or num(d[a]) else isinstance(b, type(d[a])))}
    if 'cam' in out and not (len(out['cam']) == 4 and all(num(x) for x in out['cam'])):
        out.pop('cam')
    return out


def settings():
    with lock:
        try:
            s = read_json(SETTINGS, _settings)
        except (OSError, ValueError):
            s = {}
        out = json.loads(json.dumps(DEFAULTS))
        had = s.get('look', {})
        look = {**out['look'], **had}
        out.update(s)
        out['look'] = look
        return out


def me():
    """What to call the streamer in a sentence."""
    return settings()['name'] or 'the streamer'


def save_settings(**new):
    with lock:
        s = settings()
        s.update({k: v for k, v in new.items() if k in DEFAULTS})
        write_json(SETTINGS, s)
        return s


# ---------- KEYS ----------
# Windows locks it so only your Windows account on this PC can open it again.
class Blob(ctypes.Structure):
    _fields_ = [('n', wintypes.DWORD), ('p', ctypes.POINTER(ctypes.c_char))]


def _dp(data, name):
    buf = ctypes.create_string_buffer(data, len(data))
    a, b = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), Blob()
    if not getattr(ctypes.windll.crypt32, name)(ctypes.byref(a), None, None, None, None, 1, ctypes.byref(b)):
        raise OSError('Windows could not lock the key')
    try:
        return ctypes.string_at(b.p, b.n)
    finally:
        ctypes.windll.kernel32.LocalFree(b.p)


KEYFILE = os.path.join(SAVES, 'buffer.key')


def lock_up(name, text):
    """Keeps a login in a file that only your Windows account on this PC can open. Empty takes it away."""
    p = os.path.join(SAVES, name)
    with lock:
        if not text:
            if os.path.exists(p):
                os.remove(p)
            return
        with open(p + '.tmp', 'wb') as f:
            f.write(base64.b64encode(_dp(text.encode(), 'CryptProtectData')))
            f.flush()
            os.fsync(f.fileno())
        put(p + '.tmp', p)


def open_up(name):
    try:
        with lock, open(os.path.join(SAVES, name), 'rb') as f:
            return _dp(base64.b64decode(f.read()), 'CryptUnprotectData').decode()
    except (OSError, ValueError):
        return ''


def save_key(key):
    if not key:
        if os.path.exists(KEYFILE):
            os.remove(KEYFILE)
        return
    with open(KEYFILE, 'wb') as f:
        f.write(base64.b64encode(_dp(key.encode(), 'CryptProtectData')))


def get_key():
    try:
        with open(KEYFILE, 'rb') as f:
            return _dp(base64.b64decode(f.read()), 'CryptUnprotectData').decode()
    except (OSError, ValueError):
        return ''


# ---------- VODS ----------
ID = re.compile(r'[a-z0-9-]{1,40}')


def folder(vid):
    if not ID.fullmatch(str(vid)):
        raise ValueError('bad id')
    return os.path.join(CLIPS, vid)


def load(vid):
    return read_json(os.path.join(folder(vid), 'vod.json'), lambda v: _vod(v, vid))


def _vod(v, vid):
    """Fills in what's missing, so one damaged clip can't stop the whole program."""
    if not isinstance(v, dict) or not isinstance(v.get('clips'), list):
        raise ValueError('not a VOD')
    num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)
    v['id'] = vid
    for k, d in (('title', 'A VOD'), ('made', 0), ('length', 0), ('state', 'ready'), ('note', '')):
        if k not in v or (num(d) and not num(v[k])):
            v[k] = d
    v['clips'] = [_clip(c) for c in v['clips'] if isinstance(c, dict) and isinstance(c.get('id'), str)]
    return v


def _clip(c):
    num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)
    look = _look(c['look']) if isinstance(c.get('look'), dict) else {'tag': True, 'fw': DEFAULTS['look']['fw']}
    c['look'] = {**{k: x for k, x in DEFAULTS['look'].items() if k not in ('tag', 'fw')}, **look}
    for k, d in (('title', ''), ('caption', ''), ('why', ''), ('hashtags', []), ('words', []), ('score', 0), ('at', 0), ('len', 60)):
        if not (num(c.get(k)) if num(d) else isinstance(c.get(k), type(d))):
            c[k] = d
    for k in ('fx', 'cuts', 'sfx', 'speeds', 'funs', 'tracks', 'past', 'future', 'posts', 'versions'):
        if k in c and not isinstance(c[k], list):
            c.pop(k)
    if 'versions' in c:
        c['versions'] = [x for x in c['versions'] if isinstance(x, dict) and num(x.get('t')) and isinstance(x.get('clip'), dict) and num(x['clip'].get('in')) and num(x['clip'].get('out'))]
    c['words'] = [w for w in c['words'] if isinstance(w, list) and len(w) > 2 and num(w[0]) and num(w[1]) and isinstance(w[2], str)]
    if not (num(c.get('in')) and num(c.get('out')) and 0 <= c['in'] < c['out']):
        c['in'], c['out'] = 0, c['len']
    return c


FULL = 'full'   # the whole stream as one long clip, for the Archive. It has a file of its own, because with captions it gets big


def full_file(vid):
    return os.path.join(folder(vid), 'full.json')


def _seq(q):
    """The sequence: how big its picture is, and how many seconds it goes on after the video. 0 by 0 is the same size as the video."""
    q, num = q if isinstance(q, dict) else {}, lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)
    w, h, tail = (q.get(k) if num(q.get(k)) else 0 for k in ('w', 'h', 'tail'))
    side = lambda n: int(min(3840, max(240, n)) // 2 * 2)
    if w and h:   # not wider or taller than 4 to 1
        w, h = side(w), side(h)
        w, h = max(w, side(h / 4)), max(h, side(w / 4))
    return {'w': w if w and h else 0, 'h': h if w and h else 0, 'tail': round(min(43200, max(0, tail)), 3)}


def _full(vod):
    def check(c):
        if not isinstance(c, dict):
            raise ValueError('not a clip')
        c['seq'] = _seq(c.get('seq'))
        return _clip({**c, 'id': FULL, 'at': 0, 'len': round(vod['length'] + c['seq']['tail'], 3)})
    if os.path.exists(full_file(vod['id'])) or os.path.exists(full_file(vod['id']) + '.bak'):
        try:
            c = read_json(full_file(vod['id']), check)
            c['out'] = min(c['out'], c['len'])
            return c
        except (FileNotFoundError, ValueError):
            pass
    look = {**settings()['look'], 'layout': 'fill', 'gz': 1, 'gy': .5, 'pos': .5, 'style': 'off', 'size': 84, 'y': None, 'titleon': False, 'opener': False, 'tag': False}
    return _clip({'id': FULL, 'title': vod['title'], 'len': vod['length'], 'in': 0, 'out': vod['length'], 'look': look, 'words': [], 'fx': [], 'cuts': [], 'sfx': [], 'tracks': [], 'seq': _seq({})})


def _park(vid, full):
    """A long stream has tens of thousands of words, and every undo step and version has its own copy. Those go in files of their own that get
    written one time, or every little change would save 20 MB. In the step itself there's only the name of that file."""
    d, used = folder(vid), set()
    for s in (*(full.get('past') or []), *(full.get('future') or []), *(x['clip'] for x in full.get('versions') or []), full.get('before') or {}):
        if isinstance(s.get('words'), list) and len(s['words']) > 1000:
            text = json.dumps(s['words'], ensure_ascii=False).encode()
            name = hashlib.sha1(text).hexdigest()[:20]
            p = os.path.join(d, f'words-{name}.json')
            if not os.path.exists(p):
                with open(p + '.tmp', 'wb') as f:
                    f.write(text)
                    f.flush()
                    os.fsync(f.fileno())
                put(p + '.tmp', p)
            s['words'] = name
        if isinstance(s.get('words'), str):
            used.add(f"words-{s['words']}.json")
    return used


def unpark(vid, s):
    """An undo step or a version, with its own words back in it."""
    if not isinstance(s.get('words'), str):
        return s
    try:
        with open(os.path.join(folder(vid), f"words-{os.path.basename(s['words'])}.json"), encoding='utf-8') as f:
            return {**s, 'words': json.load(f)}
    except (OSError, ValueError):
        return {k: x for k, x in s.items() if k != 'words'}   # then the words stay what they are now


def save(vod):
    os.makedirs(folder(vod['id']), exist_ok=True)
    full = vod.pop('~full', None)
    if full is not None:
        used = _park(vod['id'], full)
        write_json(full_file(vod['id']), full)
        old = {n for n in os.listdir(folder(vod['id'])) if re.fullmatch(r'words-[0-9a-f]{20}\.json', n)} - used
        if old:   # no step has these anymore. The backup can still need them
            with contextlib.suppress(OSError):
                with open(full_file(vod['id']) + '.bak', encoding='utf-8') as f:
                    old -= {f'words-{x}.json' for x in re.findall(r'"words": "([0-9a-f]{20})"', f.read())}
                for n in old:
                    os.remove(os.path.join(folder(vod['id']), n))
    write_json(os.path.join(folder(vod['id']), 'vod.json'), vod)


def vods():
    out = []
    with lock:
        for n in os.listdir(CLIPS):
            try:
                out.append(load(n))
            except (OSError, ValueError):
                pass
    return sorted(out, key=lambda v: v['made'], reverse=True)


def change(vid, fn):
    """Load, change and save in one go, so two things can't overwrite each other."""
    with lock:
        v = load(vid)
        r = fn(v)
        save(v)
        return r


def clip_of(vod, cid):
    if cid == FULL:
        if '~full' not in vod:
            vod['~full'] = _full(vod)
        return vod['~full']
    c = next((c for c in vod['clips'] if c['id'] == cid), None)
    if not c:
        from .find import Oops
        raise Oops("That moment isn't in DungeonClips anymore.")
    return c


def change_clip(vid, cid, **new):
    def go(v):
        c = clip_of(v, cid)
        c.update(new)
        return dict(c)
    return change(vid, go)


def remove(vid):
    """Takes away the folder that DungeonClips made. Your own recording isn't in there."""
    with lock:
        shutil.rmtree(folder(vid))
