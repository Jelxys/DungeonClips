"""What moves on your stream besides the alerts: weather over the whole screen, and an avatar made of your own pictures.

weather.html draws the weather, and it only draws while there is some. puppet.html is the avatar: a picture that breathes, blinks, talks when you talk, and does moods and gestures.
How loud you are comes from the meters of OBS, so nothing listens to your microphone here, and nothing gets recorded.
"""
import contextlib, json, os, re, secrets, shutil, threading, time
from . import store, studio
from .find import Oops

FILE = os.path.join(store.SAVES, 'stage.json')
HOME = os.path.join(store.DATA, 'avatars')   # a folder per outfit, with idle, talk, blink and both in it
WEATHER = {'snow': 'Snow', 'rain': 'Rain', 'fire': 'Fire', 'stars': 'Starlight', 'aurora': 'Northern lights', 'blizzard': 'Blizzard', 'thunder': 'Thunderstorm', 'wildfire': 'Wildfire', 'confetti': 'Confetti'}
MOODS = {'neutral': 'Neutral', 'happy': 'Happy', 'sad': 'Sad', 'angry': 'Angry', 'surprised': 'Surprised', 'focused': 'Focused', 'worried': 'Worried', 'sleepy': 'Sleepy', 'smug': 'Smug'}
LOOKS = {'front': 'Front', 'left': 'Left', 'right': 'Right', 'up': 'Up', 'down': 'Down'}
MOVES = {'nod': 'Nod', 'shake': 'Shake head', 'wave': 'Wave', 'lookup': 'Look up', 'shiver': 'Shiver', 'bow': 'Bow', 'cheer': 'Cheer', 'think': 'Think', 'laugh': 'Laugh', 'sigh': 'Sigh'}
VOICES = {'auto': 'When I talk', 'off': 'Never', 'talking': 'Always'}
SLOTS = ('idle', 'talk', 'blink', 'both')
KINDS = ('.png', '.gif', '.webp', '.jpg')
START = {'secs': 30, 'full': 70, 'mic': '', 'loud': 8, 'voice': 'auto', 'mood': 'neutral', 'look': 'front', 'wear': '', 'outfits': [], 'phone': 'auto'}   # full is how thick the weather is, loud is how loud counts as talking, phone is which avatar the phone moves
LONG, MOST, OUTFITS, MOVING = 120, 5, 12, 2.4

lock, bell = threading.RLock(), threading.Condition()
now = {'n': 1, 'move': '', 'moved': 0.0, 'm': 0, 'talk': 0}
line = []   # the weather that's on, and what waits behind it: {'id', 'secs', 'end', 'n'}
there = {'weather': 0.0, 'puppet': 0.0, 'here': 0.0}   # when OBS last asked
count, kept = {'n': 0}, {'is': None}
log = lambda e: None


# ---------- WHAT GETS SAVED ----------
def _check(d):
    if not isinstance(d, dict):
        raise ValueError('not the stage')
    out = {**START, **{k: v for k, v in d.items() if k in START and isinstance(v, type(START[k]))}}
    for k, a, b in (('secs', 5, LONG), ('full', 10, 100), ('loud', 1, 100)):
        out[k] = min(b, max(a, out[k]))
    out['outfits'] = [{'id': str(o['id']), 'name': str(o['name'])[:40]} for o in out['outfits'] if isinstance(o, dict) and re.fullmatch(r'[0-9a-f]{8}', str(o.get('id')))][:OUTFITS]
    for k, have in (('voice', VOICES), ('mood', MOODS), ('look', LOOKS), ('phone', ('auto', 'vts', 'pictures'))):
        out[k] = out[k] if out[k] in have else START[k]
    if out['wear'] not in [o['id'] for o in out['outfits']]:
        out['wear'] = out['outfits'][0]['id'] if out['outfits'] else ''
    return out


def load():
    """Only for looking. It reads the file one time, because the avatar asks this many times a second."""
    with lock:
        if kept['is'] is None:
            try:
                kept['is'] = store.read_json(FILE, _check)
            except (OSError, ValueError):
                return json.loads(json.dumps(START))
        return kept['is']


def change(fn):
    with lock:
        d = json.loads(json.dumps(load()))
        out = fn(d)
        d = _check(d)
        store.write_json(FILE, d)
        kept['is'] = d
    tell()
    return out


def tell():
    with bell:
        now['n'] += 1
        bell.notify_all()


# ---------- WEATHER ----------
def tidy():
    """Takes off what's over, and starts what waited behind it. Always with the bell in hand."""
    t, moved = time.time(), False
    while line and line[0]['end'] and line[0]['end'] <= t:
        line.pop(0)
        moved = True
    if line and not line[0]['end']:
        line[0]['end'] = t + line[0]['secs']
        moved = True
    if moved:
        now['n'] += 1
        bell.notify_all()


def weather(kind, secs=0, viewer=False):
    """Starts some weather. From you it starts right away, and from a viewer it waits until the one before is over."""
    if kind not in WEATHER:
        raise ValueError(kind)
    secs = min(LONG, max(3, float(secs or load()['secs'])))
    with bell:
        tidy()
        if not viewer:
            line.clear()
        elif len(line) > MOST:
            raise Oops('A lot of weather is waiting already, so this one was left out.')
        count['n'] += 1
        line.append({'id': kind, 'secs': secs, 'end': 0, 'n': count['n']})
        now['n'] += 1
        tidy()
        bell.notify_all()


def clear():
    with bell:
        line.clear()
        now['n'] += 1
        bell.notify_all()


def showing():
    with bell:
        tidy()
        w = line[0] if line else None
        return {'id': w['id'], 'n': w['n'], 'left': round(max(0, w['end'] - time.time()), 2), 'secs': w['secs']} if w else None


def next_weather(after, who):
    """The page that draws it asks this all the time. It gets an answer when something changed, or after a while."""
    t = time.time()
    if who == 'obs':
        there['weather'] = t
    with bell:
        tidy()
        end = t + 20
        while after >= 0 and now['n'] == after and time.time() < end:
            soon = line[0]['end'] if line and line[0]['end'] else end
            bell.wait(max(.02, min(end, soon) - time.time()))
            tidy()
        if who == 'obs':
            there['weather'] = time.time()
        return {'n': now['n'], 'is': showing(), 'full': load()['full'] / 100}


# ---------- THE AVATAR OF PICTURES ----------
def slots(oid):
    """The pictures of one outfit, with a number that changes when the picture does."""
    out, top = {}, os.path.join(HOME, oid)
    for s in SLOTS:
        for k in KINDS:
            with contextlib.suppress(OSError):
                out[s] = f'{os.stat(os.path.join(top, s + k)).st_mtime_ns:x}'
                break
    return out


def picture(oid, slot):
    if not re.fullmatch(r'[0-9a-f]{8}', oid) or slot not in SLOTS:
        return None
    return next((p for k in KINDS if os.path.isfile(p := os.path.join(HOME, oid, slot + k))), None)


def add(oid, slot, tmp):
    """One picture of an outfit, that came in through the window."""
    if oid not in [o['id'] for o in load()['outfits']] or slot not in SLOTS:
        raise Oops("That outfit isn't there anymore.")
    with open(tmp, 'rb') as f:
        head = f.read(16)
    kind = '.png' if head[:8] == b'\x89PNG\r\n\x1a\n' else '.gif' if head[:6] in (b'GIF87a', b'GIF89a') else '.jpg' if head[:3] == b'\xff\xd8\xff' else '.webp' if head[:4] == b'RIFF' and head[8:12] == b'WEBP' else ''
    if not kind:
        raise Oops('That has to be a picture: a PNG, a GIF or a WebP. With a see-through background it looks best.')
    if os.path.getsize(tmp) > 20_000_000:
        raise Oops('That picture is too big. Pick one under 20 MB.')
    top = os.path.join(HOME, oid)
    os.makedirs(top, exist_ok=True)
    old = picture(oid, slot)
    store.put(tmp, os.path.join(top, slot + kind))
    if old and not old.endswith(kind):
        os.remove(old)
    tell()


def talking():
    """How loud you are right now, from 0 to 3. Anything above 0 is talking."""
    d = load()
    if d['voice'] != 'auto':
        return 2 if d['voice'] == 'talking' else 0
    v = studio.levels.get(d['mic'], 0) if d['mic'] else 0
    k = v / (d['loud'] / 100) ** 2 if v else 0   # the slider goes slower at the quiet end, like ears do
    return 0 if k < 1 else 1 if k < 2.5 else 2 if k < 6 else 3


def about():
    """Everything the page has to know to draw it."""
    d = load()
    return {'wear': d['wear'], 'pics': slots(d['wear']) if d['wear'] else {}, 'mood': d['mood'], 'look': d['look'], 'move': now['move'], 'm': now['m'], 'voice': d['voice']}


def watch(send, leaving, who):
    """One open avatar page. It gets everything when something changes, and in between only how loud you are."""
    n, was, quiet, woke = -1, -1, 0.0, 0.0
    d = load()
    while not leaving.is_set():
        t = time.time()
        there['puppet' if who == 'obs' else 'here'] = t
        if now['n'] != n:
            n, d = now['n'], load()
            send(f'data: {json.dumps(about())}\n\n')
        ears = d['voice'] == 'auto' and bool(d['mic'])
        if ears and t - woke > 4:   # it stays on the line with OBS for as long as this page is open
            woke = t
            studio.wake()
        loud = talking() if ears else 2 if d['voice'] == 'talking' else 0
        if loud:
            quiet = t + .16   # a mouth that closes between every two letters looks nervous
        elif t < quiet:
            loud = max(1, was)
        if loud != was:
            was = now['talk'] = loud
            send(f'event: l\ndata: {loud}\n\n')
        if ears and studio.now['state'] == 'on':
            with studio.bell:
                studio.bell.wait(.12)
            time.sleep(.03)
        else:
            with bell:
                bell.wait_for(lambda: now['n'] != n, 3)
            send(': still here\n\n')   # so it notices when the page is gone


def move(kind):
    if kind not in MOVES:
        raise ValueError(kind)
    now.update(move=kind, moved=time.time(), m=now['m'] + 1)
    tell()


def seen(what):
    return time.time() - there[what] < 30


# ---------- THE WINDOW ----------
def state():
    d = load()
    return {**{k: d[k] for k in ('secs', 'full', 'mic', 'loud', 'voice', 'mood', 'look', 'wear', 'phone')}, 'outfits': [{**o, 'pics': slots(o['id'])} for o in d['outfits']], 'weather': WEATHER, 'moods': MOODS, 'looks': LOOKS, 'moves': MOVES, 'voices': VOICES, 'on': showing(),
            'waits': max(0, len(line) - 1), 'obs': {'weather': seen('weather'), 'puppet': seen('puppet')}, 'studio': studio.now['state'], 'mics': [s['name'] for s in studio.now['sounds']], 'talk': talking(), 'level': round(min(1, studio.levels.get(d['mic'], 0) ** .5), 3) if d['mic'] else 0,
            'files': {'weather': os.path.join(store.HERE, 'Weather for OBS.html'), 'puppet': os.path.join(store.HERE, 'Picture avatar for OBS.html')}}


def do(b):
    what = b['do']
    if what == 'weather':
        weather(str(b['id']), b.get('secs') or 0)
    elif what == 'clear':
        clear()
    elif what == 'move':
        move(str(b['id']))
    elif what in ('mood', 'look', 'voice', 'phone'):
        if b['id'] not in {'mood': MOODS, 'look': LOOKS, 'voice': VOICES, 'phone': ('auto', 'vts', 'pictures')}[what]:
            raise ValueError
        change(lambda d: d.update({what: b['id']}))
    elif what in ('secs', 'full', 'loud'):
        v = round(float(b['v']))
        change(lambda d: d.update({what: min({'secs': LONG}.get(what, 100), max({'secs': 5, 'full': 10, 'loud': 1}[what], v))}))
    elif what == 'mic':
        change(lambda d: d.update(mic=str(b['name'])[:200]))
    elif what == 'new':
        def go(d):
            if len(d['outfits']) >= OUTFITS:
                raise Oops(f'You can have {OUTFITS} outfits.')
            o = {'id': secrets.token_hex(4), 'name': ' '.join(str(b.get('name') or '').split())[:40] or f"Outfit {len(d['outfits']) + 1}"}
            d['outfits'].append(o)
            d['wear'] = o['id']
        change(go)
    elif what == 'name':
        change(lambda d: [o.update(name=' '.join(str(b['name']).split())[:40] or o['name']) for o in d['outfits'] if o['id'] == b['id']])
    elif what == 'wear':
        if b['id'] not in [o['id'] for o in load()['outfits']]:
            raise Oops("That outfit isn't there anymore.")
        change(lambda d: d.update(wear=b['id']))
    elif what == 'off':   # one picture of an outfit
        p = picture(str(b['id']), str(b['slot']))
        if p:
            os.remove(p)
        tell()
    elif what == 'drop':
        oid = str(b['id'])
        if oid in [o['id'] for o in load()['outfits']]:
            change(lambda d: d.update(outfits=[o for o in d['outfits'] if o['id'] != oid], wear='' if d['wear'] == oid else d['wear']))
            shutil.rmtree(os.path.join(HOME, oid), ignore_errors=True)
            tell()
    elif what == 'ears':   # this window wants to see how loud the microphone is
        studio.wake()
    elif what != 'look at':
        raise ValueError(what)
    return state()
