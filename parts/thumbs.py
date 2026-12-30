"""The thumbnail of a clip or a whole VOD: the logo of the game and the title, over a picture from it that's blurred or clear.

It gets made when you download or post a clip, and you can see it in the Thumbnail tab first. For a clip it's 1080 x 1920, the shape of Shorts, TikTok and Reels.
For a whole VOD it's 1920 x 1080, the shape of a normal YouTube video. You change that one in the Archive.
Logos come from the Steam store and from the Steam on this PC, whichever is the better one. A game that isn't on Steam gets its cover from Twitch,
and without that the name is written out. A logo that you pick yourself always wins. They're all saved in the logos folder.
"""
import base64, difflib, hashlib, html, json, os, re, secrets, shutil, subprocess, threading, time, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from . import chat, find, sharper, store

Oops = find.Oops
LOGOS = os.path.join(store.DATA, 'logos')
W, H, DRAWN = 1080, 1920, 1    # DRAWN goes up when the thumbnail looks different, so old ones get made again
HOLD = .6                      # how many seconds the thumbnail is at the end of a video that gets posted
SITES = ('tiktok', 'instagram')   # the places where Buffer can pick the cover. YouTube always picks its own
one = threading.RLock()
_missed = {}                   # games without a logo, and when I looked. It tries again after an hour


# ---------- WHICH GAME ----------
def game_of(vod, c):
    """The game in this clip. A stream can have more than one."""
    if c.get('game'):
        return c['game']
    rows = [g for g in vod.get('games') or [] if isinstance(g, list) and len(g) == 2 and g[1]]
    if len({g[1] for g in rows}) > 1:
        return ([g for g in rows if g[0] <= c['at'] + 1] or rows)[-1][1]
    return (rows[0][1] if rows else str(vod.get('game') or '').split(', ')[0]).strip()


def set_game(vid, cid, name):
    """You typed the game. With one game in the stream it counts for every clip in it."""
    name = ' '.join(str(name).split())[:80]

    def go(v):
        many = len({g[1] for g in v.get('games') or [] if isinstance(g, list) and len(g) == 2}) > 1
        if many:
            store.clip_of(v, cid)['game'] = name
        else:
            v['game'] = name
            v.pop('games', None)
            for c in v['clips']:
                c.pop('game', None)
    store.change(vid, go)


# ---------- THE LOGO ----------
def plain(name):
    return re.sub(r'[^a-z0-9]+', ' ', re.sub(r'[™®©]', '', name.lower())).strip()


def slug(name):
    return re.sub(r' ', '-', plain(name))[:60] or 'game-' + hashlib.sha1(name.encode()).hexdigest()[:10]


def get(url, most=12_000_000, data=None, head=None):
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers={'User-Agent': 'DungeonClips', **(head or {})}), timeout=15) as r:
        return r.read(most)


def on_steam(name):
    """The number of the game in the Steam store, if the name really is the same."""
    got = json.loads(get('https://store.steampowered.com/api/storesearch/?' + urllib.parse.urlencode({'term': name, 'l': 'english', 'cc': 'US'}))).get('items') or []
    want = plain(name)
    best = max(((difflib.SequenceMatcher(None, want, plain(x['name'])).ratio(), -i, x['id']) for i, x in enumerate(got) if x.get('type') == 'app'), default=(0, 0, 0))
    return int(best[2]) if best[0] >= .88 else 0


def steam_here(app):
    """The Steam on this PC keeps the logos of your games, also the ones that the store hides."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam') as k:
            top = os.path.join(winreg.QueryValueEx(k, 'SteamPath')[0], 'appcache', 'librarycache', str(app))
        found = [os.path.join(d, n) for d, _, names in os.walk(top) for n in names if re.fullmatch(r'logo(_2x)?\.png', n)]
        if found:
            with open(max(found, key=os.path.getsize), 'rb') as f:
                return f.read(12_000_000)
    except OSError:
        pass
    return b''


NOT_GAMES = {'just chatting', 'irl', 'music', 'art', 'asmr', 'always on', 'special events', 'sports', 'talk shows podcasts', 'pools hot tubs and beaches', 'food drink', 'makers crafting', 'software and game development', 'travel outdoors', 'fitness health', 'games demos', 'retro', 'djs', 'co working studying', 'animals aquariums and zoos', 'i m only sleeping', 'politics', 'crypto', 'science technology', 'beauty body art', 'miniatures models', 'writing reading'}   # on Twitch. Steam has games with some of these names


def steam_logo(name):
    app = 0 if plain(name) in NOT_GAMES else on_steam(name)
    if not app:
        return b''
    found, bad = [steam_here(app)], None
    try:
        found.append(get(f'https://shared.steamstatic.com/store_item_assets/steam/apps/{app}/logo.png'))
    except urllib.error.HTTPError:   # not every game has one there
        pass
    except OSError as e:
        bad = e

    def wide(data):   # the widest one is the plain name. Something extra on it, like New chapter available, makes it taller, and an old icon without the name is square
        p = trim(pixels(data))
        return p.shape[1] / p.shape[0]
    found = [x for x in found if x[:8] == b'\x89PNG\r\n\x1a\n']
    if bad and not found:
        raise bad
    return max(found, key=wide, default=b'')


def twitch_cover(name):
    ask = {'query': 'query($n: String!) { game(name: $n) { boxArtURL(width: 600, height: 800) } }', 'variables': {'n': name}}
    g = (json.loads(get('https://gql.twitch.tv/gql', data=json.dumps(ask).encode(), head={'Client-ID': chat.CLIENT, 'Content-Type': 'application/json'})).get('data') or {}).get('game') or {}
    url = g.get('boxArtURL') or ''
    if not url.startswith('https://static-cdn.jtvnw.net/') or '404_boxart' in url:
        return b''
    data = get(url)
    return data if data[:3] == b'\xff\xd8\xff' else b''


def pixels(data):
    """A picture as numbers, with how see-through it is."""
    info = json.loads(find.start([find.tool('ffprobe'), '-v', 'error', '-show_entries', 'stream=width,height', '-of', 'json', '-'], input=data, encoding=None, errors=None, creationflags=find.QUIET, timeout=30).stdout or b'{}')
    s = (info.get('streams') or [{}])[0]
    raw = find.start([find.tool('ffmpeg'), '-v', 'error', '-i', '-', '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgba', '-'], input=data, encoding=None, errors=None, creationflags=find.QUIET, timeout=30).stdout
    if not s.get('width') or len(raw) != s['width'] * s['height'] * 4:
        raise Oops("I can't read that picture. Try a PNG.")
    return np.frombuffer(raw, np.uint8).reshape(s['height'], s['width'], 4)


def trim(p):
    """Takes off the empty space around it."""
    on = p[..., 3] > 12
    if not on.any():
        raise Oops('That picture is empty.')
    y, x = np.flatnonzero(on.any(1)), np.flatnonzero(on.any(0))
    return p[y[0]:y[-1] + 1, x[0]:x[-1] + 1]


def keep(data, path):
    """Saves a logo without the empty space around it."""
    p = trim(pixels(data))
    os.makedirs(LOGOS, exist_ok=True)
    tmp = f'{path}.{threading.get_ident()}.png'
    r = find.start([find.tool('ffmpeg'), '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', f'{p.shape[1]}x{p.shape[0]}', '-i', '-', '-frames:v', '1', tmp], input=p.tobytes(), encoding=None, errors=None, creationflags=find.QUIET, timeout=30)
    if r.returncode:
        raise Oops("I couldn't save that picture.")
    store.put(tmp, path)


def add_own(name, data):
    """A logo that you picked yourself. It stays for every clip of that game."""
    name = ' '.join(str(name).split())[:80]
    if not name:
        raise Oops('Type which game it is first.')
    keep(data, os.path.join(LOGOS, slug(name) + '-mine.png'))


def drop_own(name):
    p = os.path.join(LOGOS, slug(name) + '-mine.png')
    if os.path.exists(p):
        sharper.forget(p)
        os.remove(p)


def logo(name, plain=False):
    """The picture for a game, and what it is: mine, logo, cover, or nothing. plain is the one before you made it sharper."""
    if not name:
        return None, ''
    s = os.path.join(LOGOS, slug(name))
    for end, kind in (('-mine.png', 'mine'), ('-logo.png', 'logo'), ('-cover.png', 'cover')):
        if os.path.exists(s + end):
            return s + end if plain else sharper.of(s + end), kind
    if time.time() - _missed.get(s, 0) < 3600:
        return None, ''
    bad = 0
    for how, end, kind in ((steam_logo, '-logo.png', 'logo'), (twitch_cover, '-cover.png', 'cover')):
        try:
            data = how(name)
            if data:
                keep(data, s + end)
                return s + end, kind
        except (OSError, ValueError, KeyError, TypeError, Oops) as e:   # no internet, or they changed something. The name works too
            print('logo:', repr(e))
            bad = 3540
    _missed[s] = time.time() - bad   # without internet it tries again after a minute
    return None, ''


# ---------- THE PICTURE BEHIND IT ----------
def worth(p):
    """How much there is to see in each picture: colors and light, but not black or white screens."""
    light = p.mean(3)
    mean, much, color = light.mean((1, 2)), light.std((1, 2)), (p.max(3) - p.min(3)).mean((1, 2))
    return much + .6 * color - np.where(mean < .1, .5, 0) - np.where(mean > .85, .4, 0)


def moment(src, c):
    """The second with the most to see: colors and light, and a bit more if it's loud there."""
    a, long = c['in'], max(1, c['out'] - c['in'])
    raw = find.start([find.tool('ffmpeg'), '-v', 'error', '-skip_frame', 'nokey', '-ss', f'{a:.2f}', '-t', f'{long:.2f}', '-i', src, '-an', '-vf', 'fps=1,scale=48:48', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], encoding=None, errors=None, creationflags=find.QUIET, timeout=60).stdout
    p = np.frombuffer(raw[:len(raw) // 6912 * 6912], np.uint8).reshape(-1, 48, 48, 3).astype(np.float32) / 255
    if not len(p):
        return a + long / 2
    loud = np.array([max((c.get('peaks') or [0])[int((a + i) * 10):int((a + i + 1) * 10)] or [0]) / 99 for i in range(len(p))])
    score = worth(p) + .12 * loud
    if len(p) > 6:   # the very start and end are often a cut or your name
        score[0] -= .1
        score[-3:] -= .1
    return min(c['len'] - .1, a + int(score.argmax()) + .2)


LOOK = """html,body{margin:0;background:#120a26}body{position:relative;width:1080px;height:1920px;overflow:hidden}
.bg{position:absolute;inset:-70px;background-position:center;background-size:cover;filter:blur(15px) brightness(var(--b)) saturate(1.35)}
.shade{position:absolute;inset:0;background:radial-gradient(ellipse 85% 55% at 50% 50%,#0a051a73,#0a051a1f 75%,#0a051a40)}
.mid{position:absolute;left:60px;right:60px;top:250px;height:1420px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:88px}
.logo{display:block;flex:none;filter:drop-shadow(0 0 3px #000c) drop-shadow(0 12px 26px #000d)}.logo.lit{filter:drop-shadow(0 0 3px #fff) drop-shadow(0 0 16px #fffb)}.logo.cover{border-radius:26px;box-shadow:0 0 0 7px #ffffffe6,0 18px 44px #000c;filter:none}
.game{font:800 66px/1.1 "Segoe UI Black","Segoe UI",sans-serif;color:#f4d181;text-align:center;text-transform:uppercase;letter-spacing:.04em;-webkit-text-stroke:14px #14100a;paint-order:stroke fill;overflow-wrap:anywhere}
h1{margin:0;max-width:var(--w);flex:none;text-align:center;color:#fff;text-transform:uppercase;line-height:1.1;font-weight:400;text-wrap:balance;-webkit-text-stroke:.17em #14100a;paint-order:stroke fill;filter:drop-shadow(0 10px 18px #000b)}
.wide{width:1920px;height:1080px}.wide .mid{left:110px;right:110px;top:70px;height:940px;gap:58px}
.clear .bg{inset:0;filter:saturate(1.08)}.clear .shade{background:linear-gradient(#0a051abf,#0a051a00 34%,#0a051a00 50%,#0a051ae0 82%)}.clear .mid{justify-content:space-between}
.wide.clear .shade{background:linear-gradient(90deg,#0a051ae6,#0a051aa6 36%,#0a051a00 74%)}.wide.clear .mid{align-items:flex-start;justify-content:center}.wide.clear :is(h1,.game){text-align:left}"""
# the title gets smaller until it fits: how wide it can be, how high, and how big it starts
FIT = "const h=document.querySelector('h1'),m=document.querySelector('.mid');let s=%(big)d;h.style.fontSize=s+'px';while(s>44&&(h.scrollWidth>h.clientWidth+1||h.scrollWidth>%(w)d+2||h.offsetHeight>%(h)d||m.scrollHeight>m.clientHeight+1)){s-=4;h.style.fontSize=s+'px'}h.style.overflowWrap='anywhere'"
FITS = {'': {'w': 960, 'h': 720, 'big': 190}, 'clear': {'w': 960, 'h': 620, 'big': 170}, 'wide': {'w': 1660, 'h': 560, 'big': 230}, 'wide clear': {'w': 1060, 'h': 600, 'big': 190}}


def glow(back):
    """How much lighter or darker the picture has to be. The words are white, so it can't be too light either."""
    light = pixels(back)[..., :3].astype(np.float32) @ np.array([.2126, .7152, .0722], np.float32)
    return round(float(min(2.6, max(.6, 92 / max(1, light.mean())))), 2)


def dark(p):
    """A black logo needs a light edge, or you can't see it."""
    a = p[..., 3] > 128
    return a.any() and float((p[..., :3][a] @ np.array([.2126, .7152, .0722])).mean()) < 62


def sheet(title, name, pic, kind, back, font, how=''):
    """The little page that it gets drawn from. Only the script that makes the title fit can run in it."""
    b64 = lambda p: base64.b64encode(p).decode()
    head = f'<div class="game">{html.escape(name)}</div>' if name else ''
    if pic:
        with open(pic, 'rb') as f:
            data = f.read()
        p = pixels(data)
        h, w = p.shape[:2]
        mw, mh = ((420, 560) if kind == 'cover' else (900, 460)) if 'wide' not in how else ((300, 400) if kind == 'cover' else (760, 330))
        n = min(mw / w, mh / h, 3 if kind != 'cover' else 9)
        head = f'<img class="logo {"cover" if kind == "cover" else "lit" if dark(p) else ""}" width="{round(w * n)}" height="{round(h * n)}" src="data:image/png;base64,{b64(data)}">'
    key, font = secrets.token_hex(8), font.replace('\\', '').replace('"', '')
    return (f"""<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:; script-src 'nonce-{key}'"><style>{LOOK}</style><body class="{how}" style="--w:{FITS[how]['w']}px">"""
            f'<div class="bg" style="--b:{glow(back)};background-image:url(data:image/jpeg;base64,{b64(back)})"></div><div class="shade"></div>'
            f'<div class="mid">{head}<h1 style="font-weight:{700 if font in store.THIN else 400};font-family:{html.escape(chr(34) + font + chr(34))},&quot;Segoe UI Black&quot;,&quot;Segoe UI Emoji&quot;">{html.escape(title)}</h1></div><script nonce="{key}">{FIT % FITS[how]}</script>')


# ---------- MAKING IT ----------
def where(vid, cid):
    return os.path.join(store.folder(vid), cid + '-thumb.jpg')


def clean(t, new):
    """What you picked for a thumbnail: the picture, your own words, and if the picture is blurred. None takes something off again."""
    t = {k: v for k, v in {**(t or {}), **new}.items() if v not in (None, '', False)}
    if 'words' in t:
        t['words'] = ' '.join(str(t['words']).split())[:120]
    return t or None


def same(mark, now, out):
    try:
        with open(mark, encoding='utf-8') as f:
            return f.read() == now and os.path.getsize(out) > 0
    except OSError:
        return False


def paint(out, how, title, name, pic, kind, font, grab):
    """Draws it with the browser. grab(file, high) gets the picture that goes behind it."""
    web = find.browser()
    if not web:
        raise Oops('I need Edge or Chrome to draw a thumbnail.')
    (w, h), base = (1920, 1080) if 'wide' in how else (W, H), out[:-4]
    page, shot, back = base + '-draw.html', base + '-draw.png', base + '-draw.jpg'
    try:
        grab(back, h if 'clear' in how else h // 2 if 'wide' in how else 960)
        with open(back, 'rb') as f:
            behind = f.read()
        with open(page, 'w', encoding='utf-8') as f:
            f.write(sheet(title, name, pic, kind, behind, font, how))
        with chat.drawing:   # the browser without a window has one folder of its own, so one at a time
            subprocess.run([web, '--headless=new', '--disable-gpu', '--hide-scrollbars', '--force-device-scale-factor=1', f'--window-size={w},{h + 200}', '--no-first-run', '--no-default-browser-check', '--disable-extensions', '--disable-background-networking',
                            f'--user-data-dir={os.path.join(store.SAVES, "drawing")}', f'--screenshot={shot}', 'file:///' + urllib.request.pathname2url(page).lstrip('/')], capture_output=True, creationflags=find.QUIET, timeout=60)
        for q in (2, 4, 7):   # YouTube takes 2 MB at most
            find.run([find.tool('ffmpeg'), '-v', 'error', '-y', '-i', shot, '-vf', f'crop={w}:{h}:0:0', '-frames:v', '1', '-q:v', str(q), base + '-new.jpg'], timeout=60)
            if os.path.getsize(base + '-new.jpg') < 1_950_000:
                break
        store.put(base + '-new.jpg', out)
    except (OSError, subprocess.SubprocessError) as e:
        raise Oops("I couldn't draw the thumbnail. Try it again.") from e
    finally:
        for p in (page, shot, back, base + '-new.jpg'):
            if os.path.exists(p):
                os.remove(p)


def make(vid, cid):
    """Draws the thumbnail, unless nothing changed since the last time. Gives back the file and what's on it."""
    with one:
        vod = store.load(vid)
        c = store.clip_of(vod, cid)
        src, out, t = os.path.join(store.folder(vid), cid + '.mp4'), where(vid, cid), c.get('thumb') or {}
        name = game_of(vod, c)
        pic, kind = logo(name)
        title = t.get('words') or ' '.join(c['title'].split()) or vod['title']
        own, how = t.get('at'), 'clear' if t.get('clear') else ''
        font = str(c['look'].get('font') or 'Segoe UI Black')
        now = hashlib.sha1(json.dumps([DRAWN, title, name, kind, os.path.getmtime(pic) if pic else 0, own, c['in'], c['out'], os.path.getmtime(src), font] + [how] * bool(how)).encode()).hexdigest()
        told, mark = {'file': out, 'game': name, 'logo': kind, 'own': own is not None, 'words': t.get('words', ''), 'clear': bool(how), 'title': title}, out[:-4] + '.same'
        if same(mark, now, out):
            return told
        at = min(c['len'] - .1, max(0, own)) if own is not None else moment(src, c)

        def grab(to, high):
            wide = round(high * W / H)
            find.run([find.tool('ffmpeg'), '-v', 'error', '-y', '-ss', f'{at:.2f}', '-i', src, '-frames:v', '1', '-vf', f"scale='if(gt(a,9/16),-2,{wide})':'if(gt(a,9/16),{high},-2)'", '-q:v', '2' if how else '3', to], timeout=60)
        paint(out, how, title, name, pic, kind, font, grab)
        with open(mark, 'w', encoding='utf-8') as f:
            f.write(now)
        return told


# ---------- A WHOLE VOD ----------
def wide(vid):
    return os.path.join(store.folder(vid), 'whole-thumb.jpg')


def game_of_whole(vod, t):
    return t.get('game') or game_of({**vod, 'games': (vod.get('games') or [])[:1]}, {'at': 0})


def set_game_whole(vid, name):
    """You typed the game of a VOD. With more than one game in it, this is only for its thumbnail."""
    from . import whole
    name = ' '.join(str(name).split())[:80]

    def go(v):
        w = whole.of(v)
        if len({g[1] for g in v.get('games') or [] if isinstance(g, list) and len(g) == 2}) > 1:
            v['whole'] = {**w, 'thumb': {**w['thumb'], 'game': name}}
        else:
            v['game'] = name
            v.pop('games', None)
    store.change(vid, go)


def best_of(vod, stay):
    """A second of the stream with a lot to see. It looks at 40 spots of what isn't cut out, in the small copy or in your recording."""
    small = os.path.join(store.folder(vod['id']), 'source.mp4')
    src, long = small if os.path.exists(small) else vod['src'], sum(b - a for a, b in stay)

    def second(x):
        for a, b in stay:
            if x < b - a:
                return a + x
            x -= b - a
        return stay[-1][1] - 1
    spots = [second(long * (i + .5) / 40) for i in range(40)]
    if find.is_link(src):   # without a copy, looking around in it takes too long
        best = max((c for c in vod['clips'] if any(a <= c['at'] < b for a, b in stay)), key=lambda c: c['score'], default=None)
        return best['at'] + 2 if best else spots[13]

    def see(t):
        raw = find.start([find.tool('ffmpeg'), '-v', 'error', '-ss', f'{t:.2f}', '-i', src, '-an', '-frames:v', '1', '-vf', 'scale=48:48', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], encoding=None, errors=None, creationflags=find.QUIET, timeout=60).stdout
        return np.frombuffer(raw if len(raw) == 6912 else bytes(6912), np.uint8).reshape(48, 48, 3)
    with ThreadPoolExecutor(6) as six:
        p = np.stack(list(six.map(see, spots))).astype(np.float32) / 255
    return spots[int(worth(p).argmax())]


def make_wide(vid):
    """The thumbnail of a whole VOD, unless nothing changed since the last time."""
    from . import render, source, whole
    with one:
        vod = store.load(vid)
        t, out, long = whole.of(vod)['thumb'], wide(vid), vod['length']
        stay = [(a, min(b, long)) for a, b in render.keeps(store.clip_of(vod, store.FULL)) if a < long - .5] or [(0, long)]   # not from after the video
        name_ = whole.brief(vod)['title']
        name_ = '' if re.fullmatch(r'[\d\s_.:,()-]+', name_) else name_   # OBS names a recording after the day and the time, and nobody clicks on that
        name = game_of_whole(vod, t)
        pic, kind = logo(name)
        title, how = t.get('words') or name_, 'wide clear' if t.get('clear') else 'wide'
        font, own, mark = str(store.settings()['look'].get('font') or 'Segoe UI Black'), t.get('at'), out[:-4] + '.same'
        told = {'file': out, 'game': name, 'logo': kind, 'own': own is not None, 'words': t.get('words', ''), 'clear': 'clear' in how, 'title': title}
        at = own if own is not None else t.get('auto')
        if at is None or own is None and not any(a <= at < b for a, b in stay):   # it was never picked, or that part got cut out
            at = round(best_of(vod, stay), 2)
            whole.change(vid, thumb={**t, 'auto': at})
        now = hashlib.sha1(json.dumps([DRAWN, title, name, kind, os.path.getmtime(pic) if pic else 0, at, font, how]).encode()).hexdigest()
        if same(mark, now, out):
            return told

        def grab(to, high):
            size = ['-frames:v', '1', '-vf', f"scale='if(gt(a,16/9),-2,{round(high * 16 / 9)})':'if(gt(a,16/9),{high},-2)'", '-q:v', '2']
            try:
                find.still(vod['src'], at, to, size)
            except Oops:   # Twitch doesn't have it anymore. The small copy is a bit blurry, but it works
                if not os.path.exists(source.path(vid)):
                    raise
                find.still(source.path(vid), at, to, size)
        paint(out, how, title, name, pic, kind, font, grab)
        with open(mark, 'w', encoding='utf-8') as f:
            f.write(now)
        return told


def ready(vid, cid):
    """The thumbnail for a clip that's going out, or None. A problem with it never stops the clip."""
    if not store.settings()['thumbs']:
        return None
    try:
        return make(vid, cid)['file']
    except find.Stopped:
        raise
    except Exception as e:
        print('thumbnail:', repr(e))
        return None


def beside(pic, video):
    """Puts it next to the finished video, with the same name."""
    out, n = video[:-4] + '.jpg', 1
    while os.path.exists(out):
        n += 1
        out = f'{video[:-4]} thumbnail{"" if n == 2 else f" {n - 1}"}.jpg'
    try:
        shutil.copyfile(pic, out)
    except OSError as e:   # the video itself is there
        print('thumbnail:', repr(e))


def cover(pic, video):
    """TikTok and Instagram can only use a picture from the video itself as the cover. So the thumbnail goes on the very end, and they get told where it is.
    Gives back the new video, and that time in thousandths of a second. If it doesn't work, the clip goes out the normal way."""
    from . import render
    out = video[:-len('-done.mp4')] + '-post.mp4'
    enc = ['-c:v', 'h264_amf', '-quality', 'quality', '-rc', 'cqp', '-qp_i', '18', '-qp_p', '20'] if find.encoder() else ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '17', '-maxrate', '24M', '-bufsize', '40M']
    try:
        long = float(json.loads(find.run([find.tool('ffprobe'), '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=duration', '-of', 'json', video]))['streams'][0]['duration'])
        rate = render.rate_of(video)
        graph = (f'[0:v]setsar=1,format=yuv420p[a];[1:v]scale={W}:{H}:in_range=full:out_range=tv:in_color_matrix=bt601:out_color_matrix=bt709,setsar=1,fps={rate},format=yuv420p[b];'
                 f'[a][b]concat=n=2:v=1:a=0[v];[0:a]apad=pad_dur={HOLD}[s]')
        find.run([find.tool('ffmpeg'), '-v', 'error', '-y', '-i', video, '-loop', '1', '-framerate', rate, '-t', str(HOLD), '-i', pic, '-filter_complex', graph, '-map', '[v]', '-map', '[s]', '-t', f'{long + HOLD:.3f}', '-map_metadata', '-1',
                  *enc, '-g', '120', '-ar', '48000', '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', out],
                 soft=find.QUIET | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
        return out, round((long + HOLD / 2) * 1000)
    except find.Stopped:
        raise
    except Exception as e:
        print('cover:', repr(e))
        clear(out)
        return video, None


def clear(path):
    if path.endswith('-post.mp4') and os.path.exists(path):
        try:
            os.remove(path)
        except OSError:
            pass


def games():
    """Every game in your list, so you only have to type one once."""
    out = {}
    for v in store.vods():
        for n in [g[1] for g in v.get('games') or [] if isinstance(g, list) and len(g) == 2] + str(v.get('game') or '').split(', ') + [c.get('game') for c in v['clips']]:
            if n:
                out[n] = 1
    return sorted(out)[:60]
