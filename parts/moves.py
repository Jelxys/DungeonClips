"""What DungeonClips does with your avatar by itself, without a hotkey: spins, sizes, colors, wind, things to wear, effects and the goose.

Every move puts things back how they were. If DungeonClips gets closed in the middle, it does that the next time.
"""
import colorsys, contextlib, itertools, json, math, os, random, re, threading, time
from . import avatar, store
from .avatar import ask
from .find import Oops

HOME = os.path.join(store.SAVES, 'avatar-home.json')   # where your avatar was, while a move is busy
GOOSE = {'out': 'Goose kun.exp3.json', 'beak': 'Goose honk.exp3.json', 'up': 'Goose wings up.exp3.json', 'down': 'Goose wings down.exp3.json', 'neck': 'Goose neck.exp3.json'}
HELPERS = {GOOSE[k] for k in ('beak', 'up', 'down', 'neck')}   # these only do something as part of a goose move
SHADES, HAMMER, CLOWN, HALO, BLANKET = 'sunglasses_deal_with_it', 'hammer', 'clown_nose', 'Halo', 'blanket_cute'
EGG = 'Clip Line egg'   # DungeonClips's own pictures, in the Items folder of VTube Studio: the egg, the shell, and a splat for each of these spots on your face
SPLATS = ((0, -.02), (-.27, -.12), (.27, -.15), (-.24, .17), (.25, .13), (.02, .3))   # how far the splat is from the middle of its picture. All of them are stuck to your nose, so the picture has the place in it
SNACKS = ('bread', 'egg (', 'live2d_pudding')
HAIRS = ('moustache_black', 'moustache_pink', 'moustache_rainbow')
DRINKS = {'boba': ('Pink Boba', 'Green Boba', 'Orange Boba', 'beverage_Boba'), 'cocoa': ('xmas_hot_cocoa',), 'chocolate': ('xmas_hot_cocoa',), 'wine': ('Wine',), 'water': ('beverage_water',), 'coffee': ('beverage_SevenBucks',), 'cola': ('beverage_Soda_Cola',), 'soda': ('beverage_Soda_Cola',), 'coke': ('beverage_Soda_Cola',), 'pepsi': ('beverage_Bepis',), 'bepis': ('beverage_Bepis',), 'energy': ('beverage_7Bull (',), 'monster': ('beverage_Creature',), 'eggnog': ('xmas_egg_drink',)}
COLORS = {'red': 'ff3b3b', 'pink': 'ff7ac8', 'hot pink': 'ff2f9e', 'purple': 'a24bff', 'violet': '8f5bff', 'lavender': 'c9a8ff', 'blue': '4b7bff', 'light blue': '8fd0ff', 'navy': '27408f', 'teal': '1fc7b6', 'cyan': '39e6ff', 'aqua': '39e6ff', 'mint': '9dffd0', 'green': '43d957', 'lime': 'b4ff3b', 'yellow': 'ffe53b', 'gold': 'ffc83b', 'orange': 'ff9a3b', 'peach': 'ffc3a0', 'brown': '9a6238', 'black': '2b2b33', 'gray': '8d8d96', 'grey': '8d8d96', 'white': 'ffffff'}

# id: name, how many seconds (0: it always takes the same time), what can't happen at the same time, what it does
MENU = {
    'spin': ('Barrel roll', 0, '', 'You spin around one time'),
    'upside': ('Upside down', 10, '', 'You hang upside down'),
    'hop': ('Boing', 0, '', 'You bounce up and down'),
    'shake': ('Earthquake', 0, '', 'Everything shakes'),
    'tiny': ('Tiny me', 30, 'size', 'You stand very small at the bottom of the screen'),
    'giant': ('Giant me', 20, 'size', 'Your face fills the screen'),
    'hide': ('Hide', 8, 'size', 'You duck down, and only your eyes peek out'),
    'float': ('Raptured', 10, 'size', 'You float up out of the screen with a halo, and fall back down'),
    'wind': ('Windy', 15, '', 'Your hair blows around'),
    'disco': ('Disco', 15, 'color', 'You go through all the colors'),
    'paint': ('Paint me', 30, 'color', "You get the color that the viewer types. Tick that they have to type something, or it's a surprise"),
    'honk': ('Goose honk', 0, 'goose', 'The goose comes out and honks 3 times'),
    'flap': ('Goose flaps', 8, 'goose', 'The camera goes back, and the goose flaps its wings'),
    'fly': ('Goose carries you away', 0, 'goose', 'The goose flaps so hard that you both leave the screen'),
    'talk': ('Goose talks for you', 30, 'goose', "The goose's beak moves when you talk"),
    'bonk': ('Bonk', 0, 'bonk', 'A hammer hits you on the head'),
    'throw': ('Throw snacks', 0, 'throw', 'Three snacks fly at your face'),
    'egg': ('Throw an egg', 0, '', 'A small egg goes splat on your face. Lots of them can fly at the same time'),
    'shades': ('Deal with it', 30, 'eyes', 'Sunglasses slide onto your face'),
    'clown': ('Clown nose', 60, 'nose', 'You get a red nose'),
    'moustache': ('Moustache', 60, 'nose', 'You get a moustache'),
    'blankie': ('Blankie', 300, 'blankie', 'You get wrapped in a blanket'),
    'drink': ('Pick my drink', 15, 'drink', 'You get the drink that the viewer types: boba, cocoa, wine, water, coffee, cola'),
    'mystery': ('Mystery box', 0, '', 'One of these, by surprise'),
}
SURPRISES = ('spin', 'upside', 'hop', 'shake', 'tiny', 'giant', 'hide', 'float', 'wind', 'disco', 'honk', 'flap', 'fly', 'bonk', 'throw', 'egg', 'shades', 'clown', 'moustache')
FAST = {'egg'}   # a viewer can do these again and again
SHORT = {'upside': 6, 'tiny': 12, 'giant': 10, 'disco': 10, 'shades': 15, 'clown': 20, 'moustache': 20}   # a surprise doesn't stay as long

lock = threading.RLock()
running = {}                                    # id -> what's busy
avatar.hidden.update(HELPERS)
have = {'t': 0, 'model': None, 'items': [], 'effects': [], 'nose': ''}
spots = {'get': lambda: {}, 'set': lambda m, v: None}   # where your avatar's face is. rewards.py fills this in
log = lambda e: None


# ---------- MOVING THE WHOLE AVATAR ----------
def ease(p):
    p = min(1, max(0, p))
    return p * p * (3 - 2 * p)


def bounce(p):
    """From 0 to 1, like something that falls and bounces."""
    if p < .55:
        return (p / .55) ** 2
    if p < .82:
        return 1 - .16 * (1 - ((p - .685) / .135) ** 2)
    return 1 - .04 * (1 - ((min(1, p) - .91) / .09) ** 2)


def fade(t, secs, f=.6):
    return ease(min(t / f, (secs - t) / f))


def turn(s, deg, o):
    """Around the middle of the screen, so you stay in view."""
    a, r = o['wide'], math.radians(deg)
    x, y = (s['x'] - o['x']) * a, s['y']
    s['x'], s['y'] = o['x'] + (x * math.cos(r) + y * math.sin(r)) / a, y * math.cos(r) - x * math.sin(r)
    s['r'] += deg


def zoom(s, k, y, e, o, x=None):
    """To another size, with the middle of your avatar at y. e goes from 0 (not yet) to 1 (there)."""
    s['k'] *= 1 + (k - 1) * e
    s['y'] += (y - o['y']) * e
    if x is not None:
        s['x'] += (x - o['x']) * e


def _spin(s, t, n, o):
    turn(s, 360 * ease(t / n), o)


def _upside(s, t, n, o):
    turn(s, 180 * fade(t, n, .8), o)


def _hop(s, t, n, o):
    s['y'] += .26 * abs(math.sin(math.pi * t / .6)) * (1 - t / n * .6)


def _shake(s, t, n, o):
    e = fade(t, n, .3)
    s['x'] += .018 * e * (math.sin(t * 61) + .6 * math.sin(t * 97))
    s['y'] += .03 * e * (math.sin(t * 73) + .6 * math.sin(t * 111))
    s['r'] += 2.2 * e * math.sin(t * 53)


def _tiny(s, t, n, o):
    k = min(.8, .9 / o['high'])
    zoom(s, k, -.92 + (o['y'] - o['low']) * k, fade(t, n), o)


def _giant(s, t, n, o):
    zoom(s, 1.9, -.05 + (o['y'] - o['face']) * 1.9, fade(t, n), o, 0)


def _hide(s, t, n, o):
    s['y'] += (-.86 - o['eyes']) * fade(t, n, .7)


def _up(o):
    return 1.35 - o['low']


def _float(s, t, n, o):
    up = min(3.6, n * .45)
    if t < n - 1:
        s['y'] += _up(o) * ease(t / up) ** 1.3
        s['r'] += 4 * math.sin(t * 2.2) * min(1, t)
    else:
        s['y'] += _up(o) * (1 - bounce(t - n + 1))


def _back(s, o, e):
    """The camera goes back until you see the whole goose."""
    k = min(1, 1.85 / (.6 * o['high']))
    zoom(s, k, .86 - (o['top'] - o['y']) * k, e, o)


def _flap(s, t, n, o):
    e = fade(t, n, .7)
    _back(s, o, e)
    s['y'] += .035 * e * math.sin(t * 2 * math.pi * 2.9)


def _fly(s, t, n, o):
    _back(s, o, fade(t, n, .7))
    s['y'] += .04 * min(1, t) * math.sin(t * 2 * math.pi * 2.9)
    if t < n - 1.6:
        s['y'] += 2.7 * ease((t - 2.2) / 3) ** 1.6
        s['r'] += 5 * math.sin(t * 5) * ease((t - 1.5) / 2)
    else:
        s['y'] += 2.7 * (1 - bounce((t - n + 1.6) / .9))


def _ouch(s, t, n, o):
    e = math.exp(-t * 5)
    s['y'] -= .1 * e * abs(math.cos(t * 14))
    s['r'] += 5 * e * math.sin(t * 24)


class Body:
    """One thread moves your avatar, so a spin works while you're tiny."""
    def __init__(self):
        self.jobs, self.lock, self.on, self.home, self.o = [], threading.RLock(), False, None, None

    def add(self, act, shape, t0=None):
        with self.lock:
            if not self.on:
                self.start()
            self.jobs.append([act, shape, t0 or time.perf_counter()])

    def start(self):
        ws = avatar.second()
        try:
            m = avatar.talk(ws, 'CurrentModelRequest')
            if not m.get('modelLoaded'):
                raise Oops("There's no model loaded in VTube Studio.")
            p, self.id = m['modelPosition'], str(m.get('modelID') or '')
            self.home = {'x': p['positionX'], 'y': p['positionY'], 'r': (p['rotation'] + 180) % 360 - 180, 'size': p['size']}
            self.o = outline(ws, self.home)
            self.keep()
        except BaseException:
            ws.close()
            raise
        self.on = True
        threading.Thread(target=self.run, args=(ws,), daemon=True).start()

    def keep(self):
        with contextlib.suppress(OSError), open(HOME, 'w', encoding='utf-8') as f:
            json.dump({'model': self.id, **self.home}, f)

    def where(self, now):
        s = {'x': self.home['x'], 'y': self.home['y'], 'r': 0.0, 'k': 1.0}
        for act, shape, t0 in self.jobs:
            shape(s, max(0, min(now - t0, act.secs)), act.secs, self.o)
        size = (self.home['size'] + ZERO) * s['k'] - ZERO
        r = self.home['r'] + s['r']
        return {'positionX': round(max(-900, min(900, s['x'])), 5), 'positionY': round(max(-900, min(900, s['y'])), 5), 'rotation': round((r + 360) % 720 - 360, 3), 'size': round(max(-100, min(100, size)), 4)}

    def run(self, ws):
        last, open_, still = None, 0, 0
        try:
            while True:
                tick = time.perf_counter()
                with self.lock:
                    self.jobs = [j for j in self.jobs if tick - j[2] < j[0].secs and not j[0].gone]
                    if not self.jobs:
                        self.put(ws, self.where(tick), .15)   # exactly back home
                        self.on = False
                        with contextlib.suppress(OSError):
                            os.remove(HOME)
                        return
                    to = self.where(tick)
                if to == last:
                    still += 1
                else:
                    if still > 60:   # you may have dragged your avatar somewhere else in the meantime
                        p = self.wait(ws, 'CurrentModelRequest')['modelPosition']
                        dx, dy, ds = p['positionX'] - last['positionX'], p['positionY'] - last['positionY'], p['size'] - last['size']
                        if abs(dx) + abs(dy) > .02 or abs(ds) > .5:
                            with self.lock:
                                self.home['x'] += dx
                                self.home['y'] += dy
                                self.keep()
                                to = self.where(tick)
                        open_ = 0
                    still = 0
                    ws.send(avatar.pack('MoveModelRequest', {'timeInSeconds': 0, 'valuesAreRelativeToModel': False, **to})[1])
                    open_ += 1
                    last = to
                while open_:   # it answers every one. A few may be on their way, not more
                    try:
                        m = json.loads(ws.recv(timeout=1 if open_ > 3 else .0005))
                    except TimeoutError:
                        if open_ > 3:
                            raise
                        break
                    open_ -= 1
                    if m.get('messageType') == 'APIError':
                        raise Oops(str((m.get('data') or {}).get('message') or ''))
                time.sleep(max(.001, 1 / 60 - (time.perf_counter() - tick)))
        except Exception as e:
            if not isinstance(e, (Oops, OSError, avatar.WebSocketException)):
                log(e)
        finally:
            with self.lock:
                self.on, self.jobs = False, []
            with contextlib.suppress(Exception):
                ws.close()

    def wait(self, ws, kind, data=None):
        return avatar.talk(ws, kind, data)

    def put(self, ws, to, secs):
        avatar.talk(ws, 'MoveModelRequest', {'timeInSeconds': secs, 'valuesAreRelativeToModel': False, **to})


ZERO = 101.2   # at this much under zero, an avatar in VTube Studio has no size left
body = Body()


def edge(ws):
    """The line around your avatar, on the screen of VTube Studio."""
    avatar.talk(ws, 'EventSubscriptionRequest', {'eventName': 'ModelOutlineEvent', 'subscribe': True, 'config': {'draw': False}})
    try:
        end = time.time() + 2
        while True:
            m = json.loads(ws.recv(timeout=max(.05, end - time.time())))
            if m.get('messageType') == 'ModelOutlineEvent':
                break
    finally:
        with contextlib.suppress(Exception):
            avatar.talk(ws, 'EventSubscriptionRequest', {'eventName': 'ModelOutlineEvent', 'subscribe': False})
    return m['data']


def outline(ws, home):
    """How high your avatar is on the screen, and where its face is."""
    d = edge(ws)
    ys, w = [p['y'] for p in d['convexHull']], d['windowSize']
    top, low = max(ys), min(ys)
    high = max(.05, top - low)
    nose = spot().get('nose') or [0, .095]
    return {'x': home['x'], 'y': home['y'], 'top': top, 'low': low, 'high': high, 'wide': max(.2, w['x'] / max(1, w['y'])),
            'face': top - (nose[1] - .005) * high, 'eyes': top - (nose[1] - .017) * high, 'nose': (home['x'] + nose[0] * high, top - nose[1] * high)}


def box():
    """The part of VTube Studio's window that your avatar is in: left, top, right, bottom, from 0 to 1."""
    ws = avatar.second()
    try:
        d = edge(ws)
    finally:
        ws.close()
    xs, ys = [(p['x'] + 1) / 2 for p in d['convexHull']], [(1 - p['y']) / 2 for p in d['convexHull']]
    return tuple(min(1, max(0, n)) for n in (min(xs) - .012, min(ys) - .03, max(xs) + .012, max(ys) + .03))


def look_now():
    """The outline of right now, also when nothing is moving."""
    ws = avatar.second()
    try:
        p = avatar.talk(ws, 'CurrentModelRequest')
        if not p.get('modelLoaded'):
            raise Oops("There's no model loaded in VTube Studio.")
        p = p['modelPosition']
        return outline(ws, {'x': p['positionX'], 'y': p['positionY']})
    finally:
        ws.close()


def put_back():
    """DungeonClips closed in the middle of a move. Your avatar goes back to where it was."""
    try:
        with open(HOME, encoding='utf-8') as f:
            h = json.load(f)
    except (OSError, ValueError):
        return
    if body.on or running:
        return
    m = ask('CurrentModelRequest')
    if m.get('modelLoaded') and str(m.get('modelID')) == h.get('model'):
        ask('MoveModelRequest', {'timeInSeconds': .3, 'valuesAreRelativeToModel': False, 'positionX': h['x'], 'positionY': h['y'], 'rotation': h['r'], 'size': h['size']})
        for f in HELPERS:
            if any(x['file'] == f and x['on'] for x in avatar.now['faces']):
                face(f, False)
    os.remove(HOME)


# ---------- ONE MOVE ----------
class Act:
    def __init__(self, id, secs, said=''):
        self.id, self.secs, self.said, self.t0 = id, secs, said, time.perf_counter()
        self.quit, self.gone, self.done = threading.Event(), False, threading.Event()

    def t(self):
        return time.perf_counter() - self.t0

    def left(self):
        return 0 if self.quit.is_set() else max(0, self.secs - self.t())

    def rest(self, secs=1e9):
        """Waits, but not longer than the move takes. False when it's over."""
        end = time.perf_counter() + secs
        while self.left() and time.perf_counter() < end:
            self.quit.wait(min(self.left(), max(.001, end - time.perf_counter()), .5))
        return self.left() > 0

    def move(self, shape):
        body.add(self, shape, self.t0)


def end(ids):
    """Stops moves early, and waits until they put things back."""
    with lock:
        acts = [a for i, a in running.items() if i in ids or i.partition('#')[0] in ids]   # an egg has a number behind it
    for a in acts:
        if a.id in SMOOTH and a.secs - a.t() > .8:   # a big or small avatar goes back in a moment, not in one jump
            a.secs = a.t() + .75
        else:
            a.quit.set()
    for a in acts:
        a.done.wait(3)
        a.gone = True


SMOOTH = {'upside', 'tiny', 'giant', 'hide', 'flap'}


def start(id, secs=0, said=''):
    """Gives back what went wrong in words, or nothing."""
    if avatar.now['state'] != 'on' or not avatar.now['model']:
        avatar.look()
    if not avatar.now['model']:
        raise Oops("There's no model loaded in VTube Studio.")
    kind, _, what = id.partition(':')
    if kind == 'mystery':
        can = [m['id'] for m in menu(True) if m['id'] in SURPRISES and m['id'] not in running]
        kind = id = random.choice(can)
        secs = SHORT.get(id, 0)
    if kind in MENU:
        name, usual, group, _ = MENU[kind]
        go = globals()['do_' + kind]
        if not ready(kind):
            raise Oops(f'"{name}" can\'t work with {avatar.now["model"]}, or its item is gone from VTube Studio.')
    elif kind in ('fx', 'item', 'face') and what:
        usual, group, go = {'fx': 15, 'item': 10, 'face': 20}[kind], 'fx' if kind == 'fx' else '', {'fx': do_fx, 'item': do_item, 'face': do_face}[kind]
        name = what
    else:
        raise Oops("DungeonClips doesn't know that move anymore. Pick another one.")
    secs = float(secs or 0) if usual else 0
    if kind == 'egg':   # each egg flies by itself, so a viewer can throw a lot of them
        id = f'egg#{next(many)}'
    with lock:
        a = running.get(id)
        if a and usual and not a.quit.is_set():   # the same one again only makes it last longer
            a.secs += secs or usual
            return ''
        others = [i for i in running if i == id or group and MENU.get(i.partition(':')[0], ('', 0, 'fx' if i.startswith('fx:') else ''))[2] == group]
    if others:
        end(others)
    a = Act(id, secs or usual or 3, said)
    with lock:
        running[id] = a

    def run():
        try:
            go(a, what) if what else go(a)
        except Oops as e:
            note(a, str(e))
        except Exception as e:
            log(e)
            note(a, "That didn't work.")
        finally:
            a.gone = a.gone or a.quit.is_set() or bool(a.note)
            with lock:
                if running.get(id) is a:
                    del running[id]
            a.done.set()
    a.note = ''
    threading.Thread(target=run, daemon=True).start()
    a.done.wait(.35)   # long enough to hear that something's wrong
    return a.note


def note(a, text):
    a.note = text


def face(file, on, secs=.08):
    ask('ExpressionActivationRequest', {'expressionFile': file, 'fadeTime': secs, 'active': on})


def is_on(file):
    return any(x.get('active') for x in ask('ExpressionStateRequest', {'details': False, 'expressionFile': file}).get('expressions') or [])


# ---------- THE MOVES ----------
def _just(shape, secs=None):
    def go(a):
        if secs:
            a.secs = secs
        a.move(shape)
        a.rest()
        if a.quit.is_set():
            a.gone = True
    return go


do_spin, do_upside, do_hop, do_shake = _just(_spin, 1.7), _just(_upside), _just(_hop, 3), _just(_shake, 2.6)
do_tiny, do_giant, do_hide = _just(_tiny), _just(_giant), _just(_hide)


def do_float(a):
    a.secs = max(6, a.secs)
    halo = item_file(HALO)
    i = None
    try:
        if halo and spot().get('pins', {}).get('top'):
            i = load_item(halo, 0, .5, .3, order=22)
            pin(i, 'top', .33)
        a.t0 = time.perf_counter()
        a.move(_float)
        a.rest()
    finally:
        unload(i)


def do_wind(a):
    while a.left():
        ask('SetCurrentModelPhysicsRequest', {'strengthOverrides': [{'id': '', 'value': 65, 'setBaseValue': True, 'overrideSeconds': 2.2}], 'windOverrides': [{'id': '', 'value': 100, 'setBaseValue': True, 'overrideSeconds': 2.2}]})
        a.rest(1.5)


def tint(r, g, b, **who):
    ask('ColorTintRequest', {'colorTint': {'colorR': int(r), 'colorG': int(g), 'colorB': int(b), 'colorA': 255, 'mixWithSceneLightingColor': 1}, 'artMeshMatcher': {'tintAll': True, 'artMeshNumber': [], 'nameExact': [], 'nameContains': [], 'tagExact': [], 'tagContains': [], **who}})


def do_disco(a):
    try:
        while a.left():
            tint(*(255 * c for c in colorsys.hsv_to_rgb(a.t() / 2.4 % 1, .62, 1)))
            a.rest(.07)
    finally:
        tint(255, 255, 255)


def color(said):
    """The color in what somebody typed. A name, or a code like #ff66cc."""
    low = said.lower()
    m = re.search(r'#?\b([0-9a-f]{6})\b', low)
    if m:
        return tuple(int(m[1][i:i + 2], 16) for i in (0, 2, 4))
    for n in sorted(COLORS, key=len, reverse=True):
        if re.search(rf'\b{n}\b', low):
            c = COLORS[n]
            break
    else:
        c = COLORS[random.choice([k for k in COLORS if k not in ('white', 'black', 'gray', 'grey')])]
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def do_paint(a):
    c, n = color(a.said), 12
    try:
        for i in range(1, n + 1):   # it fades in
            tint(*(255 + (x - 255) * i / n for x in c))
            a.rest(.04)
        a.rest()
        for i in range(n - 1, 0, -1):
            tint(*(255 + (x - 255) * i / n for x in c))
            time.sleep(.03)
    finally:
        tint(255, 255, 255)


@contextlib.contextmanager
def goose():
    """The goose comes out. It only goes away again when it wasn't out already."""
    was = is_on(GOOSE['out'])
    try:
        if not was:
            face(GOOSE['out'], True, .3)
        yield
    finally:
        for f in HELPERS:
            with contextlib.suppress(Oops):
                face(f, False)
        if not was:
            face(GOOSE['out'], False, .3)


HONKS = (.7, 1.3, 1.9)   # the sound "Goose honk" has its honks at these moments


def do_honk(a):
    a.secs = 3.4
    with goose():
        for at in HONKS:
            a.rest(max(0, at - a.t()))
            face(GOOSE['beak'], True, .06)
            face(GOOSE['neck'], True, .06)
            a.rest(.32)
            face(GOOSE['beak'], False)
            face(GOOSE['neck'], False)
        a.rest(1)


def flapping(a, until):
    up = False
    while a.left() and a.t() < until:
        up = not up
        face(GOOSE['down' if up else 'up'], False, .07)
        face(GOOSE['up' if up else 'down'], True, .07)
        if up and random.random() < .3:
            face(GOOSE['beak'], True, .06)
        elif not up:
            face(GOOSE['beak'], False, .06)
        a.rest(.17)


def do_flap(a):
    a.secs = max(3, a.secs)
    with goose():
        a.move(_flap)
        a.rest(.5)
        while a.left():
            flapping(a, a.secs - .2)


def do_fly(a):
    a.secs = 8.5
    with goose():
        a.move(_fly)
        a.rest(.6)
        flapping(a, 7)
        a.rest()


def do_talk(a):
    with goose():
        is_open = False
        while a.left():
            m = max(float(ask('ParameterValueRequest', {'name': n}).get('value') or 0) for n in ('MouthOpen', 'VoiceVolume'))
            if (m > .16) != is_open:
                is_open = not is_open
                face(GOOSE['beak'], is_open, .06)
            a.rest(.07)


def item_file(part):
    return next((x for x in have['items'] if x.lower().startswith(part.lower())), '')


def load_item(file, x, y, size, turned=0, order=20, fade_=.25, flip=False):
    return ask('ItemLoadRequest', {'fileName': file, 'positionX': x, 'positionY': y, 'size': max(.01, min(1, size)), 'rotation': turned, 'fadeTime': fade_, 'order': order, 'failIfOrderTaken': False, 'smoothing': 0, 'censored': False, 'flipped': flip, 'locked': False, 'unloadWhenPluginDisconnects': True})['instanceID']


def move_item(i, secs, how='linear', x=-1000, y=-1000, size=-1000, turned=-1000):
    ask('ItemMoveRequest', {'itemsToMove': [{'itemInstanceID': i, 'timeInSeconds': secs, 'fadeMode': how, 'positionX': x, 'positionY': y, 'size': size, 'rotation': turned, 'order': -1000, 'setFlip': False, 'flip': False, 'userCanStop': False}]})


def unload(*ids, secs=.3):
    ids = [i for i in ids if i]
    if ids:
        with contextlib.suppress(Oops):
            ask('ItemUnloadRequest', {'unloadAllInScene': False, 'unloadAllLoadedByThisPlugin': False, 'allowUnloadingItemsLoadedByUserOrOtherPlugins': False, 'instanceIDs': ids, 'fileNames': []})


def spot():
    return spots['get']().get(avatar.now['model']) or {}


def pin(i, where, size, turned=0):
    p = spot()['pins'][where]
    ask('ItemPinRequest', {'pin': True, 'itemInstanceID': i, 'angleRelativeTo': 'RelativeToModel', 'sizeRelativeTo': 'RelativeToWorld', 'vertexPinType': 'Provided', 'pinInfo': {**p, 'modelID': '', 'angle': turned, 'size': max(.01, min(1, size))}})


WIDE = 3.83   # an item of size 1 is this wide, when the screen is 2 high


def big(o, size):
    """The size of an item that fits an avatar that's this high on the screen."""
    return size * o['high'] / 4.77


def wear(a, file, where, size, slide=False):
    """An item that stays on your face."""
    o, i = look_now(), None
    x, y = o['nose'][0], o['nose'][1] + {'eyes': .017, 'lip': -.009, 'chest': -.13}.get(where, 0) * o['high']
    try:
        i = load_item(file, x, 1.3 if slide else y, big(o, size), order=21)
        if slide:
            move_item(i, 1.6, 'linear', x, y)
            a.rest(1.65)
        pin(i, where, big(o, size))
        a.rest()
    finally:
        unload(i)


def do_shades(a):
    a.secs = max(4, a.secs)
    wear(a, item_file(SHADES), 'eyes', .155, True)


def do_clown(a):
    wear(a, item_file(CLOWN), 'nose', .1)


def do_moustache(a):
    wear(a, random.choice([f for f in map(item_file, HAIRS) if f]), 'lip', .15)


def do_blankie(a):
    wear(a, item_file(BLANKET), 'chest', .36)


def ouch(secs=.8):
    b = Act('ouch', secs)
    with contextlib.suppress(Oops):
        b.move(_ouch)


def do_bonk(a):
    a.secs = 3.6
    o, i, dizzy = look_now(), None, next((x['file'] for x in avatar.now['faces'] if x['name'].lower() in ('dumb', 'dizzy', 'woozy') and not x['on']), '')
    x, y, s = o['nose'][0], o['nose'][1], big(o, .42)
    try:
        i = load_item(item_file(HAMMER), x + .34, y + .42, s, 35, 23)
        a.rest(max(.1, .7 - a.t()))
        move_item(i, .25, 'easeOut', x + .38, y + .5, s, 60)   # swings back first
        a.rest(max(.1, 1 - a.t()))
        move_item(i, .13, 'easeIn', x + .2, y + .3, s, -38)
        a.rest(.12)   # the sound "Bonk" hits at 1.1
        ouch()
        if dizzy:
            face(dizzy, True, .1)
        a.rest(.45)
        unload(i)
        i = None
        a.rest()
    finally:
        unload(i)
        if dizzy:
            face(dizzy, False)


def do_throw(a):
    a.secs = 5
    o, all_ = look_now(), []
    x, y = o['nose']
    files = [f for f in map(item_file, SNACKS) if f]
    try:
        for n in range(3):
            side = 1 if (n + int(a.t0)) % 2 else -1
            i = load_item(random.choice(files), x + side * 1.3, y - .5 + random.random(), big(o, .24), random.randrange(-180, 180), 23 + n, 0)
            all_.append(i)
            move_item(i, .38, 'linear', x + side * .03, y + random.uniform(-.06, .08), turned=random.randrange(-360, 360))
            if not a.rest(.37):
                break
            ouch(.6)
            move_item(i, .9, 'easeIn', x + side * random.uniform(.1, .5), -1.6, turned=random.randrange(-360, 360))
            a.rest(.5)
        a.rest(.8)
    finally:
        unload(*all_)


eggs, many = {}, itertools.count(1)   # which spot of your face has which egg


def _tap(s, t, n, o):
    e = math.exp(-t * 9)
    s['y'] -= .022 * e * abs(math.cos(t * 16))
    s['r'] += 1.3 * e * math.sin(t * 30)


def do_egg(a):
    """A small one. Each lands on another spot, and when all spots are taken, the oldest one goes away."""
    a.secs = 5.4
    with lock:
        free = [n for n in range(len(SPLATS)) if n not in eggs]
        n = random.choice(free) if free else next(iter(eggs))
        old = eggs.pop(n, None)
        eggs[n] = a
    o, mess, side = look_now(), [], random.choice((-1, 1))
    u, size = o['high'] / 4.77, big(o, .145)
    x, y = o['nose'][0] + SPLATS[n][0] * size * WIDE / o['wide'], o['nose'][1] + SPLATS[n][1] * size * WIDE   # where it lands

    def put(name, x, y, size, order, turned=0):
        mess.append(load_item(item_file(name), x, y, size, turned, order, 0))
        return mess[-1]
    try:
        egg = put(EGG + '.', x + side * .62 * u, y - 1.05 * u, big(o, .1), 30)
        splat = put(f'{EGG} splat {n + 1}.', o['nose'][0], -3, size, 24)
        a.rest(.12 - a.t())
        fly = max(.12, .4 - a.t())   # the sound "Egg splat" hits at .42
        move_item(egg, fly, 'easeOut', x, y, big(o, .055), side * 300)
        if not a.rest(fly):
            return
        if old:
            old.quit.set()
        move_item(splat, 0, x=o['nose'][0], y=o['nose'][1])
        unload(egg)
        if 'nose' in (spot().get('pins') or {}):   # it sticks to your face when you move
            pin(splat, 'nose', size)
        tap = Act('ouch', .5)
        with contextlib.suppress(Oops):
            tap.move(_tap)
        bits = [put(EGG + ' shell.', x + way * .02 * u, y, big(o, .035), 28, way * 30) for way in (-1, 1)]
        for i, way in zip(bits, (-1, 1)):
            move_item(i, .2, 'easeOut', x + way * .1 * u, y + .14 * u, turned=way * 150)
        a.rest(.2)
        for i, way in zip(bits, (-1, 1)):
            move_item(i, .55, 'easeIn', x + way * .2 * u, -1.5, turned=way * 340)
        a.rest(.6)
        unload(*bits)
        a.rest(a.left() - 1)
        ask('ItemPinRequest', {'pin': False, 'itemInstanceID': splat})   # and now it slides off
        move_item(splat, 1, 'easeIn', y=-2.2)
        a.rest(1)
    finally:
        with lock:
            if eggs.get(n) is a:
                del eggs[n]
        unload(*mess)


def do_drink(a):
    a.secs = max(6, a.secs)
    low, o, i = a.said.lower(), look_now(), None
    want = next((w for w in DRINKS if re.search(rf'\b{w}', low)), '')
    files = [f for w in ([want] if want else DRINKS) for f in map(item_file, DRINKS[w]) if f] or [f for w in DRINKS.values() for f in map(item_file, w) if f]
    x, y = o['nose'][0], o['nose'][1]
    s, u = big(o, .17), o['high'] / 4.77
    here = (x + .19 * u, y - .78 * u)
    try:
        i = load_item(random.choice(files), here[0], here[1] - .8, s, order=22)
        move_item(i, .7, 'overshoot', *here)
        a.rest(1.5)
        while a.left() > 3:   # a sip now and then
            move_item(i, .6, 'easeBoth', x + .055 * u, y - .36 * u, turned=-20)
            a.rest(1.4)
            move_item(i, .6, 'easeBoth', *here, turned=0)
            a.rest(4)
        a.rest(max(0, a.left() - .6))
        move_item(i, .5, 'easeIn', here[0], here[1] - .9)
        a.rest(.5)
    finally:
        unload(i)


def do_item(a, file):
    """Something from your Items folder, next to your head."""
    o, i = look_now(), None
    x, y = o['nose'][0] + .32, o['nose'][1] + .12
    try:
        i = load_item(file, x, y, .03, order=22, fade_=.1)
        move_item(i, .45, 'overshoot', x, y, .17)
        a.rest()
    finally:
        unload(i)


def do_face(a, file):
    """An expression that has no hotkey."""
    was = is_on(file)
    try:
        face(file, True, .3)
        a.rest()
    finally:
        if not was:
            face(file, False, .3)


def do_fx(a, name):
    """One of the effects you saved in VTube Studio. What was on before comes back."""
    p = ask('PostProcessingListRequest', {'fillPostProcessingPresetsArray': False, 'fillPostProcessingEffectsArray': False, 'effectIDFilter': []})

    def put(on, preset='', off=False):
        ask('PostProcessingUpdateRequest', {'postProcessingOn': on, 'setPostProcessingPreset': bool(preset), 'setPostProcessingValues': off, 'presetToSet': preset, 'postProcessingFadeTime': .5, 'setAllOtherValuesToDefault': off, 'usingRestrictedEffects': False, 'randomizeAll': False, 'randomizeAllChaosLevel': 0, 'postProcessingValues': []})
    try:
        put(True, name)
        a.rest()
    finally:
        if p.get('presetIsActive') and p.get('activePreset'):
            put(bool(p.get('postProcessingActive')), str(p['activePreset']))
        else:
            put(True, off=True)
            time.sleep(.55)
            put(bool(p.get('postProcessingActive')))


# ---------- WHAT YOU CAN PICK ----------
def ready(id):
    files, pins = {x['file'] for x in avatar.now['faces']}, spot().get('pins') or {}
    if id in ('honk', 'flap', 'fly', 'talk'):
        return set(GOOSE.values()) <= files
    if id in ('shades', 'clown', 'moustache', 'blankie'):
        return {'shades': 'eyes', 'clown': 'nose', 'moustache': 'lip', 'blankie': 'chest'}[id] in pins and any(map(item_file, {'shades': (SHADES,), 'clown': (CLOWN,), 'moustache': HAIRS, 'blankie': (BLANKET,)}[id]))
    if id == 'bonk':
        return bool(item_file(HAMMER))
    if id == 'egg':
        return all(item_file(EGG + x) for x in ('.', ' shell.', *(f' splat {n + 1}.' for n in range(len(SPLATS)))))
    if id == 'throw':
        return any(map(item_file, SNACKS))
    if id == 'drink':
        return any(item_file(f) for w in DRINKS.values() for f in w)
    return True


def look():
    """Which items and effects there are. They don't change often, so it asks once a minute."""
    if avatar.now['state'] != 'on' or not avatar.now['model']:
        return
    if have['model'] == avatar.now['model'] and time.time() - have['t'] < 60:
        return
    d = ask('ItemListRequest', {'includeAvailableSpots': False, 'includeItemInstancesInScene': False, 'includeAvailableItemFiles': True, 'onlyItemsWithFileName': '', 'onlyItemsWithInstanceID': ''})
    p = ask('PostProcessingListRequest', {'fillPostProcessingPresetsArray': True, 'fillPostProcessingEffectsArray': False, 'effectIDFilter': []})
    have.update(items=[str(x.get('fileName') or '') for x in d.get('availableItemFiles') or [] if x.get('fileName')], effects=[str(x) for x in p.get('postProcessingPresets') or [] if x and x != 'vts_saved_visual_effects'], model=avatar.now['model'], t=time.time())
    put_back()


def nice(file):
    """Item names look like "hammer (@denchisoft)" or "IMG_1377perhaps.png"."""
    n = re.sub(r'\.(png|jpe?g|gif)$', '', file, flags=re.I)
    n = re.sub(r'\s*[(\[](by )?@[^)\]]*[)\]]?', '', n)
    n = re.sub(r'^(ANIM_|IMG_\d*|workshop_\d+_)', '', n).replace('_', ' ').strip()
    return (n[:1].upper() + n[1:])[:60] or file[:60]


def menu(short=False):
    if avatar.now['state'] != 'on' or not avatar.now['model']:
        return []
    out = [{'id': k, 'name': n, 'secs': s, 'kind': 'move', 'tip': tip} for k, (n, s, g, tip) in MENU.items() if ready(k)]
    if short:
        return out
    keyed = {h['file'] for h in avatar.now['hotkeys'] if h['type'] == 'ToggleExpression'}
    out += [{'id': 'face:' + x['file'], 'name': x['name'] or x['file'], 'secs': 20, 'kind': 'face', 'tip': ''} for x in avatar.now['faces'] if x['file'] not in keyed and x['file'] not in HELPERS]
    out += [{'id': 'fx:' + p, 'name': p, 'secs': 15, 'kind': 'fx', 'tip': ''} for p in have['effects']]
    own = lambda f: '@' in f or '(' in f   # things that you put there yourself come first
    return out + [{'id': 'item:' + f, 'name': nice(f), 'secs': 10, 'kind': 'item', 'tip': ''} for f in sorted(have['items'], key=lambda f: (own(f), nice(f).lower())) if not f.startswith(EGG)]


def state():
    return {'moves': menu(), 'moving': list(dict.fromkeys(i.partition('#')[0] for i in list(running))), 'nose': have['nose'], 'needs': bool(avatar.now['model']) and not spot().get('pins')}


# ---------- WHERE YOUR FACE IS ----------
POINTS = ('nose', 'eyes', 'lip', 'top', 'chest')


def ask_nose():
    """You click on five spots of your avatar in VTube Studio, one time for each model. have['nose'] says which one is next."""
    if have['nose'] in POINTS:
        return
    have['nose'] = 'nose'

    def go():
        try:
            o, hits, at = look_now(), {}, {}
            ws = avatar.second()
            try:
                avatar.talk(ws, 'EventSubscriptionRequest', {'eventName': 'ModelClickedEvent', 'subscribe': True, 'config': {'onlyClicksOnModel': True}})
                for k in POINTS:
                    have['nose'] = k
                    until = time.time() + 90
                    while True:
                        m = json.loads(ws.recv(timeout=max(.05, until - time.time())))
                        d = m.get('data') or {}
                        if m.get('messageType') == 'ModelClickedEvent' and d.get('modelWasClicked') and d.get('mouseButtonID', 0) == 0:
                            break
                    at[k], hits[k] = d['clickPosition'], [h['hitInfo'] for h in d.get('artMeshHits') or [] if not h.get('isMasked')]
            finally:
                ws.close()
            learn(o, at['nose'], hits)
            have['nose'] = 'done'
        except (TimeoutError, OSError, Oops, KeyError, ValueError, avatar.WebSocketException):
            have['nose'] = "That didn't work. Try it again, and click right on those spots."
        except Exception as e:
            log(e)
            have['nose'] = "That didn't work. Try it again."
    threading.Thread(target=go, daemon=True).start()


def learn(o, nose, hits):
    seen = [h['artMeshID'] for k in ('nose', 'eyes', 'lip', 'top') for h in hits[k]]
    if not seen:
        raise Oops('There was no avatar at that place.')
    head = max(dict.fromkeys(seen), key=seen.count)   # the piece that's behind all of these is the face itself
    pins = {}
    for k, hs in hits.items():
        h = next((h for h in hs if h['artMeshID'] == head), hs[0] if hs else None)
        if h:
            pins[k] = {f: h[f] for f in ('artMeshID', 'vertexID1', 'vertexID2', 'vertexID3', 'vertexWeight1', 'vertexWeight2', 'vertexWeight3')}
    spots['set'](avatar.now['model'], {'nose': [round((nose['x'] - o['x']) / o['high'], 5), round((o['top'] - nose['y']) / o['high'], 5)], 'pins': pins})


# ---------- FOR rewards.py ----------
def fire(h, secs, said=''):
    if h.get('type') != 'ClipLine':
        return avatar.fire(h, secs)
    try:
        return start(h['id'], secs, said)
    except Oops as e:
        return str(e)


def undo(h):
    if h.get('type') != 'ClipLine':
        return avatar.undo(h)
    threading.Thread(target=end, args=([h['id']],), daemon=True).start()


def stop():
    """Everything back to normal."""
    end(list(running))
    until = time.time() + 2
    while body.on and time.time() < until:
        time.sleep(.02)
