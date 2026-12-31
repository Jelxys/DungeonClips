"""Music for your stream: your own songs from a folder on this PC, with the rule and the credit of every song.

Nothing gets copied or changed in that folder, and no music comes with DungeonClips. One page plays the sound (deck.html, in OBS or in this window), and everything here only tells it what to do.
A song that needs a credit always shows it while it plays, and what played gets written down, so you can put the credits under your video later.
Every folder in it is a playlist, and so is every folder inside that one ("Fantasy / Tavern"). One playlist is on, and nothing that plays by itself ever comes from another one: turns() is the only place that says what may.
"""
import contextlib, hashlib, json, os, random, re, threading, time
from . import find, store
from .find import Oops

FILE = os.path.join(store.SAVES, 'music.json')
PLAYED = os.path.join(store.SAVES, 'music played.txt')   # one line of json per song that played
KINDS = ('.mp3', '.wav', '.ogg', '.oga', '.opus', '.m4a', '.flac', '.aac')
MOST, DEEP, LOOSE, AHEAD = 2000, 8, 'Loose songs', 12   # the last one is how far shuffle looks ahead
RULES = ('', 'free', 'credit', 'no')      # not filled in, fine without a credit, only with a credit, not on stream
CARDS = ('need', 'start', 'all')          # when the card with the title shows. A song that needs a credit always shows it
LOOKS = ('jelx', 'clouds', 'dungeon')     # the same ones as the alert box
START = {'folder': '', 'category': '', 'shuffle': False, 'repeat': False, 'vol': 65, 'card': 'start', 'songs': {}, 'folders': {}, 'last': ''}
ALIVE, BACK = 11, 120   # seconds without a word before the player counts as gone, and how long the music may still come back by itself after that

lock, bell, line = threading.RLock(), threading.Condition(), threading.RLock()   # line is for what plays next. Always take it before the other two
now = {'n': 1, 'id': '', 'want': False, 'real': False, 'again': 0, 'at': 0.0, 'len': 0.0, 'when': 0.0, 'why': ''}   # want is what you pressed, real is what the player says
box = {'id': '', 'who': '', 'seen': 0.0}   # the one page that may make sound
shelf = {'at': 0.0, 'folder': None, 'songs': [], 'by': {}, 'why': '', 'more': False}
bag, been, bad = [], [], set()   # what shuffle plays next, what it played before this, and files that don't play
open_row, kept = {'is': None}, {'is': None}
reading = {'on': False, 'done': 0, 'of': 0}
log = lambda e: None


# ---------- WHAT GETS SAVED ----------
def _note(v):
    v = v if isinstance(v, dict) else {}
    return {'rule': v.get('rule') if v.get('rule') in RULES else '', 'credit': tidy(v.get('credit'), 300), **({'title': tidy(v['title'], 200)} if v.get('title') else {})}


def _check(d):
    if not isinstance(d, dict):
        raise ValueError('not music')
    out = {**START, **{k: v for k, v in d.items() if k in START and isinstance(v, type(START[k]))}}
    out['vol'] = min(100, max(0, round(d['vol']))) if isinstance(d.get('vol'), (int, float)) and not isinstance(d['vol'], bool) else START['vol']
    out['card'] = out['card'] if out['card'] in CARDS else START['card']
    for k in ('songs', 'folders'):
        out[k] = {str(i): _note(v) for i, v in out[k].items()}
    return out


def tidy(t, most):
    return ' '.join(str(t or '').encode('utf-8', 'ignore').decode('utf-8').split())[:most]


def load():
    """Only for looking. It reads the file one time, and after that this program is the only one that changes it."""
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
        return out


# ---------- YOUR SONGS ----------
def walk(top):
    """Every song in the folder, with its playlist, and every credits.txt. It never follows a link to somewhere else."""
    todo, out, papers = [(top, '', 0)], [], []
    while todo and len(out) <= MOST:
        where, cat, deep = todo.pop()
        try:
            with os.scandir(where) as d:
                rows = sorted(d, key=lambda e: e.name.lower())
        except OSError:
            if where == top:
                raise
            continue
        for e in rows:
            with contextlib.suppress(OSError):
                if e.is_symlink() or e.is_junction():
                    continue
                if e.is_dir():
                    if deep < DEEP and not e.name.startswith('.'):
                        todo.append((e.path, f'{cat} / {e.name}' if deep == 1 else cat or e.name, deep + 1))
                elif e.name.lower().endswith(KINDS):
                    out.append((e.path, cat, e.stat().st_size))
                elif e.name.lower() == 'credits.txt' and deep < 3:
                    papers.append((e.path, cat))
    return out, papers


def written(papers):
    """A folder can bring its own credits: credits.txt, with a line for everything in it, or lines like: song name | credit."""
    out = {}
    for paper, cat in papers:
        try:
            with open(paper, encoding='utf-8-sig', errors='replace') as f:
                text = f.read(200_000)
        except OSError:
            continue
        whole, each = '', {}
        for row in text.splitlines():
            a, bar, b = row.partition('|')
            if bar and tidy(a, 200) and tidy(b, 300):
                each[re.sub(r'\.\w{2,4}$', '', tidy(a, 200)).lower()] = tidy(b, 300)
            elif not bar and tidy(row, 300) and not whole:
                whole = tidy(row, 300)
        out[cat] = (whole, each)
    return out


def listed(top):
    """Another music program can hand over what it knows: songs.json in the music folder, with a row per song. This never reads anything but words and one number from it."""
    try:
        with open(os.path.join(top, 'songs.json'), encoding='utf-8-sig') as f:
            rows = json.loads(f.read(5_000_000))
    except (OSError, ValueError):
        return {}
    out, rows = {}, rows.get('songs') if isinstance(rows, dict) else rows
    for r in rows if isinstance(rows, list) else []:
        if isinstance(r, dict) and isinstance(r.get('file'), str) and r['file']:
            g, v = r.get('gain'), {k: tidy(r[k], 300) for k in ('genre', 'title', 'credit') if isinstance(r.get(k), str)}
            a = [x for x in (tidy(x, 80) for x in re.split(r'[/\\]', v.pop('genre', ''))) if x][:2]
            out[os.path.normpath(r['file']).lower()] = {**v, 'cat': ' / '.join(a), 'gain': max(-30.0, min(12.0, float(g))) if isinstance(g, (int, float)) and not isinstance(g, bool) and g == g else 0.0}
    return out


def order(t):
    """2 before 10."""
    return [int(x) if n % 2 else x for n, x in enumerate(re.split(r'(\d+)', t.lower()))]


def look(old=1e9):
    """What's in the folder. It only looks again when that was more than this many seconds ago, so a page that plays never keeps a hard drive awake."""
    d = load()
    with lock:
        if shelf['folder'] == d['folder'] and time.time() - shelf['at'] < (min(old, 10) if shelf['why'] else old):
            return shelf
        songs, why, more, paper, given = [], '', False, {}, {}
        if d['folder']:
            try:
                rows, papers = walk(d['folder'])
                more, paper, given = len(rows) > MOST, written(papers), listed(d['folder'])
                for path, cat, size in rows[:MOST]:
                    name, rel = os.path.splitext(os.path.basename(path))[0], os.path.relpath(path, d['folder'])
                    x = given.get(rel.lower()) or given.get(os.path.basename(path).lower()) or {}
                    songs.append({'id': hashlib.sha1(rel.lower().encode('utf-8', 'surrogatepass')).hexdigest()[:16], 'key': hashlib.sha1(f'{os.path.basename(path).lower()}|{size}'.encode('utf-8', 'surrogatepass')).hexdigest()[:16],
                                  'name': x.get('title') or tidy(re.sub(r'^\d{1,3}[ ._-]+(?=\D)', '', name.replace('_', ' ')), 200) or name[:200], 'cat': x.get('cat') or cat or LOOSE, 'in': cat, 'path': path, 'said': x.get('credit', ''), 'gain': x.get('gain', 0.0), 'at': order(rel)})
            except OSError:
                why = "DungeonClips can't open your music folder right now. Is its drive plugged in?"
        for s in songs:
            s['top'], names, s['paper'] = s['cat'].partition(' / ')[0], (os.path.splitext(os.path.basename(s['path']))[0].lower(), s['name'].lower()), s.pop('said')
            for c in dict.fromkeys((s['in'], s['in'].partition(' / ')[0])):   # the closest credits.txt goes first
                whole, each = paper.get(c, ('', {}))
                s['paper'] = s['paper'] or each.get(names[0]) or each.get(names[1]) or whole
        songs.sort(key=lambda s: (s['top'] == LOOSE, s['top'].lower(), s['cat'] != s['top'], s['cat'].lower(), s['at']))   # the way you see them is the way they play
        shelf.update(at=time.time(), folder=d['folder'], songs=songs, by={s['id']: s for s in songs}, why=why, more=more)
        return shelf


def ruled(d, cat):
    """The rule and the credit of a playlist. What isn't filled in for a folder inside another one comes from that one."""
    a, b = d['folders'].get(cat, {}), d['folders'].get(cat.partition(' / ')[0], {})
    return {k: a.get(k) or b.get(k, '') for k in ('rule', 'credit')}


def about(s, d=None):
    """One song with its rule and credit: its own, or the one of its folder, or what credits.txt says."""
    d = d or load()
    own, whole = d['songs'].get(s['key'], {}), ruled(d, s['cat'])
    credit = own.get('credit') or whole['credit'] or s['paper']
    return {'id': s['id'], 'title': own.get('title') or s['name'], 'cat': s['cat'], 'credit': credit, 'rule': own.get('rule') or whole['rule'] or ('credit' if s['paper'] and not own and not any(whole.values()) else ''), 'own': {'rule': own.get('rule', ''), 'credit': own.get('credit', '')}, 'bad': s['id'] in bad}


def fine(a):
    """May this one play by itself?"""
    return a['rule'] != 'no' and not (a['rule'] == 'credit' and not a['credit']) and not a['bad']


def path(i):
    """Only files that are really in your music folder."""
    s = look()['by'].get(i)
    return s['path'] if s else None


# ---------- THE PLAYER ----------
def alive():
    return bool(box['id']) and time.time() - box['seen'] < ALIVE


def tell(**new):
    with bell:
        now.update(new)
        now['n'] += 1
        bell.notify_all()


def close_row():
    """Writes down what just played, for the credits."""
    r, open_row['is'] = open_row['is'], None
    if r and r['to'] - r['from'] >= 5:
        try:
            with open(PLAYED, 'a', encoding='utf-8') as f:
                f.write(json.dumps(r, ensure_ascii=False) + '\n')
        except OSError as e:
            log(e)


def may(i):
    a = about(look()['by'][i])
    if a['rule'] == 'no':
        raise Oops('You said that this song may not play on stream. Change its rule first.')
    if a['rule'] == 'credit' and not a['credit']:
        raise Oops('This song needs a credit. Write down first who made it.')


def put_on(i, back=False, want=True):
    may(i)
    if now['id'] and now['id'] != i and not back:
        been.append(now['id'])
        del been[:-200]
    if i in bag:
        bag.remove(i)
    close_row()
    bad.discard(i)
    tell(id=i, want=want, real=False, again=now['again'] + 1, at=0.0, len=0.0, when=time.time(), why='')
    change(lambda d: d.update(last=i))


# ---------- THE PLAYLIST THAT'S ON ----------
def inside(s, name):
    """Is this song in that playlist? The name of a folder with folders in it means all of those."""
    return not name or name in (s['cat'], s['top'])


def turns(d=None):
    """The only songs that may play by themselves: the ones in the playlist that's on, without the ones that may not play."""
    d = d or load()
    return [s['id'] for s in look()['songs'] if inside(s, d['category']) and fine(about(s, d))]


def mixed(ids):
    """What shuffle plays next. Every song gets its turn before one comes back, and it's always long enough to show you what comes."""
    have = set(ids)
    bag[:] = [i for i in bag if i in have]
    while ids and len(bag) < AHEAD:
        new = random.sample(ids, len(ids))
        if not bag and now['id'] in have and len(new) > 1:   # that one just had its turn
            new.remove(now['id'])
        elif bag and len(new) > 1 and new[0] == bag[-1]:
            new.append(new.pop(0))
        bag.extend(new)
    return bag


def beside(ids, step):
    """The song after or before this one, in the order that you see. Also when this one may not play anymore."""
    d, have = load(), set(ids)
    row = [s['id'] for s in look()['songs'] if inside(s, d['category'])]
    at = row.index(now['id']) if now['id'] in row else -1 if step > 0 else len(row)
    return next(x for x in (row[(at + step * n) % len(row)] for n in range(1, len(row) + 1)) if x in have)


def ahead(most=5):
    """What comes next, so you can see it."""
    with line:
        d, ids = load(), turns()
        if not ids:
            return []
        first = [] if now['id'] else [d['last']] if d['last'] in ids else []   # nothing played yet since DungeonClips opened
        if d['shuffle']:
            return (first + [i for i in mixed(ids) if i not in first])[:most]
        at = ids.index(first[0] if first else beside(ids, 1))
        return [ids[(at + n) % len(ids)] for n in range(min(most, len(ids)))]


def next_song(step=1, want=True):
    """The one after this, or before it. It's always one of the playlist that's on, and after the last one it starts over."""
    ids = turns()
    if not ids:
        tell(want=False, real=False, why='')
        raise Oops('There is no song here that may play. Pick another playlist, or fill in the rules of these songs.')
    if not load()['shuffle']:
        return put_on(beside(ids, step), want=want)
    i, have = now['id'], set(ids)
    if step > 0:
        return put_on(mixed(ids)[0], want=want)
    while been:
        x = been.pop()
        if x in have and x != i:
            put_on(x, back=True)
            if i in have:   # so Next brings you back to it
                bag.insert(0, i)
            return
    put_on(i if i in have else mixed(ids)[0], back=True)


def switch(name):
    """Another playlist. A song that's in both stays on. If not, the first one of the new playlist comes on right away, and it only plays when the music was playing."""
    if name and name not in {x['name'] for x in lists()}:
        raise Oops("That playlist isn't there anymore.")
    ids = turns({**load(), 'category': name})
    if not ids:
        raise Oops('No song in that playlist may play yet. Fill in the rules of its songs first.')
    if name != load()['category']:
        change(lambda d: d.update(category=name))
        bag.clear(), been.clear()
    if now['id'] in ids or not now['id'] and load()['last'] in ids:
        return tell()
    put_on(mixed(ids)[0] if load()['shuffle'] else ids[0], back=True, want=now['want'])


def lists():
    """Every playlist with how many songs of it may play, for the buttons."""
    d, n = load(), {}
    for s in look()['songs']:
        ok = fine(about(s, d))
        for k in dict.fromkeys((s['top'], s['cat'])):
            n.setdefault(k, {'name': k, 'of': s['top'] if k != s['top'] else '', 'n': 0})['n'] += ok
    return list(n.values())


def press(what, b):
    """One button, from this window or from a phone."""
    with line:
        return pressed(what, b)


def pressed(what, b):
    if what == 'play':
        if not alive():
            raise Oops('Nothing plays your music yet. Add the music page to OBS, or turn on Play it on this PC.')
        i, ids = now['id'] or load()['last'], turns()
        if i in ids and i == now['id']:
            tell(want=True, why='')
        elif i in ids:
            put_on(i)
        else:
            next_song()
    elif what == 'pause':
        tell(want=False)
    elif what == 'stop':
        close_row()
        tell(want=False, real=False, at=0.0, again=now['again'] + 1)
    elif what == 'restart':
        if now['id']:
            tell(again=now['again'] + 1, at=0.0, want=True)
    elif what in ('next', 'previous'):
        next_song(1 if what == 'next' else -1)
    elif what == 'song':
        s, d = look()['by'].get(str(b['id'])), load()
        if not s:
            raise Oops("That song isn't in your folder anymore.")
        if not alive():
            raise Oops('Nothing plays your music yet. Add the music page to OBS, or turn on Play it on this PC.')
        may(s['id'])
        # Which playlist goes on after it? The one you picked it from. His Android app doesn't say which one that is, so there it's the genre of the song itself, and never everything
        name = b['list'] if isinstance(b.get('list'), str) else d['category'] or s['cat']
        name = name if inside(s, name) else s['cat']
        if name != d['category']:
            change(lambda d: d.update(category=name))
            bag.clear(), been.clear()
        put_on(s['id'])
    elif what in ('shuffle', 'repeat'):
        if type(b['on']) is not bool:
            raise ValueError
        if load()[what] != b['on']:
            change(lambda d: d.update({what: b['on']}))
            if what == 'shuffle':
                bag.clear(), been.clear()
    elif what == 'vol':
        v = b['vol']
        if type(v) not in (int, float) or not 0 <= v <= 100:
            raise ValueError
        change(lambda d: d.update(vol=round(v)))
        tell()
    elif what == 'category':
        switch(str(b['cat']))
    else:
        return False
    return True


def cats():
    return list(dict.fromkeys(s['cat'] for s in look()['songs']))


def next_look(after, me, who, look_of):
    """The page that plays asks this all the time. Only one page makes sound: OBS goes before this window, and the first one before the others."""
    t = time.time()
    if not re.fullmatch(r'[a-z0-9]{8,40}', me):
        raise ValueError
    with bell:
        if who != 'look' and box['id'] != me and (not alive() or who == 'obs' and box['who'] != 'obs'):
            if now['want'] and box['id'] and (box['who'] != who or t - box['seen'] > BACK):   # it went from this PC to OBS, or it was gone for a long time. Music never starts on stream by surprise
                now.update(want=False, real=False)
            box.update(id=me, who=who)
            now['n'] += 1
            after = -1
            bell.notify_all()
        mine = box['id'] == me
        if mine:
            box['seen'] = t
        if after >= 0:
            bell.wait_for(lambda: now['n'] != after or mine != (box['id'] == me), 5)
        mine = box['id'] == me
        if mine:
            box['seen'] = time.time()
        d, s = load(), look()['by'].get(now['id'])
        out = {'n': now['n'], 'yours': mine, 'want': bool(mine and now['want'] and s), 'again': now['again'], 'at': now['at'], 'vol': d['vol'], 'card': d['card'], 'look': look_of(), 'real': now['real'], 'song': None}
        if s:
            a = about(s, d)
            out['song'] = {k: a[k] for k in ('id', 'title', 'credit')} | {'need': a['rule'] == 'credit', 'gain': s['gain']}
        return out


def heard(b):
    """What the player says: it plays, it stopped, the song is over, or it can't play it."""
    with line:
        said(b)


def said(b):
    if box['id'] != b['me'] or b['id'] != now['id'] or b['again'] != now['again']:
        return
    what, t = b['state'], time.time()
    box['seen'] = t
    now.update(at=max(0.0, float(b.get('at') or 0)), len=max(0.0, float(b.get('len') or 0)), when=t, real=what == 'playing')
    s = look()['by'].get(now['id'])
    if what == 'playing' and s:
        now['why'] = ''
        r = open_row['is']
        if not r or r['id'] != s['id']:
            close_row()
            a = about(s)
            open_row['is'] = {'id': s['id'], 'key': s['key'], 'title': a['title'], 'credit': a['credit'], 'rule': a['rule'], 'from': round(t), 'to': round(t)}
        else:
            r['to'] = round(t)
    elif what == 'blocked':
        now['why'] = 'The browser wants a click before it plays sound. In OBS, right-click the music source, pick Interact, and click on it.' if box['who'] == 'obs' else 'Click anywhere in this window, and it plays.'
    elif what in ('ended', 'bad'):
        close_row()
        if what == 'bad':
            bad.add(now['id'])
            log(f'music: {s and os.path.basename(s["path"])} does not play')
        if what == 'ended' and load()['repeat']:
            return tell(again=now['again'] + 1, at=0.0)
        if len(bad) > 20 and what == 'bad':   # it's not the songs
            return tell(want=False, real=False, why="DungeonClips can't play these songs. Are they broken, or protected?")
        try:
            next_song(want=now['want'])   # Pause in the last moment of a song stays Pause
        except Oops as e:
            tell(want=False, real=False, why=str(e))


# ---------- THE RULES AND THE CREDITS ----------
def note(b):
    """The rule and the credit of a song, or of a whole folder."""
    new = {k: b[k] for k in ('rule', 'credit', 'title') if k in b}
    if new.get('rule', '') not in RULES:
        raise ValueError
    if 'id' in b:
        s = look()['by'].get(str(b['id']))
        if not s:
            raise Oops("That song isn't in your folder anymore.")
        where, k = 'songs', s['key']
    else:
        where, k = 'folders', str(b['cat'])
        if k not in {x['name'] for x in lists()}:
            raise Oops("That folder isn't there anymore.")

    def go(d):
        v = _note({**d[where].get(k, {}), **new})
        d[where].pop(k, None)
        if v['rule'] or v['credit'] or v.get('title'):
            d[where][k] = v
    change(go)
    s = look()['by'].get(now['id'])
    if s and not fine(about(s)) and now['want']:   # you just said that it may not play
        with line, contextlib.suppress(Oops):
            next_song()
    else:
        tell()


def from_files():
    """Reads what's written inside the songs, and makes a credit of it. What you wrote yourself stays."""
    d, todo = load(), []
    for s in look(0)['songs']:
        if not d['songs'].get(s['key'], {}).get('credit') and not d['folders'].get(s['cat'], {}).get('credit') and not s['paper']:
            todo.append(s)
    reading.update(on=True, done=0, of=len(todo))
    got = {}

    def keep():
        def go(d):
            for k, v in got.items():
                old = d['songs'].get(k, {})
                if not old.get('credit'):
                    d['songs'][k] = _note({**v, 'rule': old.get('rule') or v['rule'], 'title': old.get('title') or v['title']})
        if got:
            change(go)
            got.clear()
    try:
        for s in todo:
            with contextlib.suppress(Exception):
                f = json.loads(find.run([find.tool('ffprobe'), '-v', 'error', '-show_entries', 'format_tags:stream_tags', '-of', 'json', s['path']], timeout=30))
                t = {k.lower(): tidy(v, 300) for x in [*f.get('streams', []), f.get('format', {})] for k, v in (x.get('tags') or {}).items()}
                v = made_of(t)
                if v:
                    got[s['key']] = v
            reading['done'] += 1
            if len(got) >= 50:
                keep()
        keep()
    except Exception as e:
        log(e)
    finally:
        reading['on'] = False
        tell()


def made_of(t):
    """A title, a credit and a rule, from what's written in a file."""
    who, title = t.get('artist') or t.get('album_artist') or t.get('composer') or '', t.get('title') or ''
    law = t.get('license') or t.get('copyright') or t.get('wcop') or ''
    link = next((t[k] for k in ('license_url', 'url', 'woaf', 'wcop', 'comment') if re.match(r'https?://\S+$', t.get(k) or '')), '')
    text = f"{law} {t.get('comment') or ''}".lower()
    if not who:
        return None
    # cc0 and public domain ask nothing of you, and every other creative commons license wants its maker named
    rule = 'free' if re.search(r'\bcc0\b|public domain|publicdomain', text) else 'credit' if re.search(r'creative ?commons|\bcc[ -]by', text) else ''
    return {'title': f'{who} - {title}' if title and who.lower() not in title.lower() else title, 'credit': ', '.join(x for x in (f'{title} by {who}' if title else f'Music by {who}', law if law.lower() != who.lower() else '', link if link not in law else '') if x)[:300], 'rule': rule}


def rows():
    try:
        with open(PLAYED, encoding='utf-8') as f:
            all_ = f.readlines()
    except OSError:
        all_ = []
    if len(all_) > 6000:   # a year of streams is plenty
        all_ = all_[-4000:]
        with contextlib.suppress(OSError):
            with open(PLAYED + '.new', 'w', encoding='utf-8') as f:
                f.writelines(all_)
            store.put(PLAYED + '.new', PLAYED)
    out = []
    for x in all_:
        with contextlib.suppress(ValueError, TypeError, KeyError):
            r = json.loads(x)
            out.append({'key': str(r['key']), 'title': str(r['title']), 'credit': str(r['credit']), 'rule': str(r['rule']), 'from': float(r['from']), 'to': float(r['to'])})
    r = open_row['is']
    return out + ([r] if r and r['to'] - r['from'] >= 5 else [])


def played(a, b=None):
    """Every song that played between two moments, one time each, with the newest credit you wrote for it."""
    d, out, by = load(), {}, {s['key']: s for s in look()['songs']}
    for r in rows():
        if r['to'] > a and (b is None or r['from'] < b):
            s = by.get(r['key'])
            x = about(s, d) if s else r
            out[r['key']] = {'title': x['title'], 'credit': x['credit'], 'rule': x['rule'], 't': r['from']}
    return sorted(out.values(), key=lambda x: x['t'])


def last_time():
    """When the last stream with music started. A break of three hours means that it was another one."""
    r, start = rows(), 0
    for x in reversed(r):
        if start and start - x['to'] > 3 * 3600:
            break
        start = x['from']
    return start


def words(songs):
    """The credits as text, for under a video."""
    return '\n'.join(['Music:', *(x['credit'] if x['title'].lower() in x['credit'].lower() else f"{x['title']}. {x['credit']}" if x['credit'] else x['title'] for x in songs)]) if songs else ''


# ---------- THE WINDOW ----------
def state(songs=False):
    d, t = load(), time.time()
    s = look(30 if songs else 60)
    cur = s['by'].get(now['id'])
    out = {'folder': d['folder'], 'why': s['why'] or now['why'], 'more': s['more'], 'category': d['category'], 'shuffle': d['shuffle'], 'repeat': d['repeat'], 'vol': d['vol'], 'card': d['card'], 'on': box['who'] if alive() else '',
           'next': [{k: a[k] for k in ('id', 'title', 'cat')} for a in (about(s['by'][i], d) for i in ahead() if i in s['by'])],
           'now': {**about(cur, d), 'want': now['want'], 'real': now['real'], 'at': now['at'] + (t - now['when'] if now['real'] else 0), 'len': now['len']} if cur else None, 'reading': dict(reading), 'file': os.path.join(store.HERE, 'Music for OBS.html'), 'n': len(s['songs'])}
    if songs:
        out.update(songs=[about(x, d) for x in s['songs']], cats=[{'name': c, **ruled(d, c)} for c in cats()], lists=lists())
    return out


def do(b):
    what = b['do']
    if what == 'said':   # from the page that plays
        heard(b)
        return {}
    if what == 'folder':
        where = str(b['path']).strip().strip('"').rstrip('\\/')
        if where and not os.path.isabs(where + '\\'):
            raise Oops("I can't find that folder.")
        if where and not os.path.isdir(where + '\\'):
            raise Oops("I can't find that folder.")
        with line:
            close_row()
            change(lambda d: d.update(folder=where + '\\' if where.endswith(':') else where, category='', last=''))
            bag.clear(), been.clear(), bad.clear()
            tell(id='', want=False, real=False, why='')
            look(0)
    elif what == 'again':
        bad.clear()
        look(0)
    elif what == 'note':
        note(b)
    elif what == 'read':
        if not reading['on'] and look()['songs']:
            reading.update(on=True, done=0, of=0)
            threading.Thread(target=from_files, daemon=True).start()
    elif what == 'card':
        if b['card'] not in CARDS:
            raise ValueError
        change(lambda d: d.update(card=b['card']))
        tell()
    elif what == 'played':
        a = {'last': last_time(), 'week': time.time() - 7 * 86400, 'all': 0}[b['since']]
        got = played(a)
        return {'songs': got, 'text': words(got), 'since': a}
    elif what == 'gone':   # you turned Play it on this PC off
        with bell:
            if box['who'] == 'here':
                box.update(id='', who='', seen=0.0)
        close_row()
        tell(want=False, real=False)
    elif what != 'look' and not press(what, b):
        raise ValueError(what)
    return state(bool(b.get('songs')))


def stop():
    close_row()
