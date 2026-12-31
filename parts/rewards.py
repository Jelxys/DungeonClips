"""Channel point rewards: what they cost on Twitch, the sound and picture on stream, and what your avatar does. Follows, subs, bits and raids get the same, see alerts.py.

Twitch only lets a program change the rewards that it made itself. The others can still get a sound, a picture and your avatar.
Redeems come in over a line that Twitch keeps open, so all of this works while DungeonClips is open.
"""
import collections, contextlib, http.client, itertools, json, os, re, subprocess, threading, time, urllib.error, urllib.parse, urllib.request, webbrowser
from websockets.exceptions import WebSocketException
from websockets.sync.client import connect
from . import alerts, avatar, faces, moves, sharper, sounds, stage, store, streamerbot
from .find import QUIET, Oops, tool

LOGIN = os.environ.get('CLIPLINE_TWITCH_LOGIN', 'https://id.twitch.tv/oauth2')   # these three are only changed when testing
API = os.environ.get('CLIPLINE_TWITCH', 'https://api.twitch.tv/helix')
LIVE = os.environ.get('CLIPLINE_TWITCH_LIVE', 'wss://eventsub.wss.twitch.tv/ws')
MAY = ' '.join(['channel:manage:redemptions', *alerts.MAY])   # all that DungeonClips asks for: your rewards, and to see who follows, subs and cheers
FILE = os.path.join(store.SAVES, 'rewards.json')
OWN = os.path.join(store.DATA, 'rewards')   # pictures you add for a reward. Their names start with rw:
KEY = 'twitch.key'
PICS = ('.png', '.gif', '.webp', '.jpg', '.mp4', '.webm')
LONGEST = 120   # seconds that one redeem can take
WORDS = '{name} redeemed {reward}'
ROW = {'sound': '', 'vol': 80, 'pic': '', 'words': WORDS, 'say': False, 'secs': 6, 'son': False, 'pon': False, 'aon': False, 'hotkey': None, 'back': 0, 'bon': False, 'bot': None, 'won': False, 'weather': '', 'by': {}}
PARTS = {'son': ('sound', 'vol'), 'pon': ('pic', 'words', 'say', 'secs'), 'aon': ('hotkey', 'back'), 'bon': ('bot',), 'won': ('weather',)}   # what belongs to each switch
# by says who does a part when a viewer redeems it: me is DungeonClips, twitch is Twitch's own alert box, and vts is VTube Studio by itself. DungeonClips only plays the last two when you try them
THEIRS = ('twitch', 'vts')
START = {'client': '', 'user': None, 'sound': True, 'picture': True, 'avatar': True, 'vol': 80, 'rows': {}, 'moving': {}, 'assets': {}, 'spots': {}, 'hidden': [], 'alerts': {}, 'look': 'dungeon', 'bot': True, 'weather': True, 'botexe': ''}   # alerts: which of the follow, sub, bits and raid alerts are on
LOOKS = ('jelx', 'clouds', 'dungeon')   # how the alert box looks on stream. onstream.html draws them

lock = threading.RLock()
now = {'rewards': [], 'got': 0, 'login': None, 'why': '', 'live': '', 'limited': False, 'gather': {'busy': False, 'why': ''}, 'there': {}, 'deaf': {}}
recent = collections.deque(maxlen=40)       # the latest redeems. They're only kept while DungeonClips is open
others = collections.deque(maxlen=30)       # the latest follows, subs, bits and raids. Apart, so a lot of follows can't push out a redeem that still waits for you
seen_ids = collections.deque(maxlen=300)    # Twitch can send the same one twice
log = lambda e: None


# ---------- WHAT GETS SAVED ----------
def _check(d):
    if not isinstance(d, dict) or not isinstance(d.get('rows', {}), dict):
        raise ValueError('not rewards')
    out = {**json.loads(json.dumps(START)), **{k: v for k, v in d.items() if k in START and (START[k] is None or isinstance(v, type(START[k])))}}
    if isinstance(d.get('vol'), (int, float)) and not isinstance(d['vol'], bool) and 0 <= d['vol'] <= 100:   # also when it's 50.0
        out['vol'] = round(d['vol'])
    out['rows'] = {k: _row(v) for k, v in out['rows'].items() if isinstance(v, dict)}
    out['look'] = out['look'] if out['look'] in LOOKS else LOOKS[0]
    out['alerts'] = {k: True for k, on in out['alerts'].items() if on is True and k in alerts.ALL}
    return out


def _row(v):
    r = {**ROW, **{k: x for k, x in v.items() if k in ROW}}
    num = lambda x, d, a, b: min(b, max(a, x)) if isinstance(x, (int, float)) and not isinstance(x, bool) and x == x else d
    r.update(vol=num(r['vol'], 80, 0, 200), secs=num(r['secs'], 6, 1, 60), back=num(r['back'], 0, 0, 3600))
    for k in ('sound', 'pic', 'words'):
        r[k] = str(r[k] or '')[:300]
    for k in ('say', 'son', 'pon', 'aon', 'bon', 'won'):
        r[k] = bool(r[k])
    r['by'] = {k: x for k, x in r['by'].items() if k in PARTS and x in ('me', *THEIRS)} if isinstance(r['by'], dict) else {}
    h = r['hotkey']
    r['hotkey'] = {k: str(h.get(k) or '')[:200] for k in ('id', 'name', 'type', 'file', 'model')} if isinstance(h, dict) and (h.get('id') or h.get('name')) else None
    r['weather'] = r['weather'] if r['weather'] in stage.WEATHER else ''
    b = r['bot']
    r['bot'] = {k: str(b.get(k) or '')[:120] for k in ('id', 'name')} if isinstance(b, dict) and b.get('id') else None
    return r


def load():
    with lock:
        try:
            return store.read_json(FILE, _check)
        except (OSError, ValueError):
            return json.loads(json.dumps(START))


def change(fn):
    with lock:
        d = load()
        out = fn(d)
        store.write_json(FILE, d)
        return out


def clothes():
    """How the alert box looks. The card of the music looks the same."""
    return load()['look']


# ---------- PICTURES ----------
def pictures():
    try:
        return ['rw:' + n for n in sorted(os.listdir(OWN), key=str.lower) if n.lower().endswith(PICS) and not n.startswith('~')]
    except OSError:
        return []


def path(name, plain=False):
    """Only gives back files that are really in one of your picture folders. plain is the one before you made it sharper."""
    if isinstance(name, str) and name.startswith('rw:'):
        p = os.path.join(OWN, name[3:]) if name in pictures() else None
        return p if plain else sharper.of(p)
    return None if str(name).startswith('quote:') else faces.path(name, plain)


def moving(name):
    return str(name).lower().endswith(('.mp4', '.webm'))


def free(base, kind):
    os.makedirs(OWN, exist_ok=True)
    base = re.sub(r'[^\w \-]', '', base).strip()[:50] or 'picture'
    out, n = base + kind, 1
    while os.path.exists(os.path.join(OWN, out)):
        n += 1
        out = f'{base} {n}{kind}'
    return out


def add_picture(name, tmp):
    """Keeps a picture or video that you picked for a reward. tmp is the file it came in as."""
    stem = os.path.splitext(os.path.basename(name))[0]
    with open(tmp, 'rb') as f:
        head = f.read(64)
    kind = '.png' if head[:8] == b'\x89PNG\r\n\x1a\n' else '.gif' if head[:6] in (b'GIF87a', b'GIF89a') else '.jpg' if head[:3] == b'\xff\xd8\xff' else '.webp' if head[:4] == b'RIFF' and head[8:12] == b'WEBP' else '.webm' if head[:4] == b'\x1aE\xdf\xa3' and name.lower().endswith('.webm') else ''
    if not kind and head[:4] == b'\x1a\x45\xdf\xa3' and b'webm' in head and os.path.getsize(tmp) < 20_000_000 and 'v' in sounds.kind_of(tmp):   # an mp4 can't be see-through, and this can
        kind = '.webm'
    if not kind:
        if 'v' not in sounds.kind_of(tmp):
            raise Oops("I can't use that file. Pictures, GIFs and videos work.")
        os.makedirs(OWN, exist_ok=True)
        new = os.path.join(OWN, f'~{threading.get_ident()}.mp4')
        try:
            r = subprocess.run([tool('ffmpeg'), '-v', 'error', '-y', '-i', tmp, '-t', str(LONGEST), '-map', '0:v:0', '-map', '0:a:0?', '-vf', "scale='2*trunc(min(1280,iw)/2)':-2,setsar=1", '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-movflags', '+faststart', new],
                               capture_output=True, creationflags=QUIET, timeout=600)
            if r.returncode or not os.path.getsize(new):
                raise Oops("I can't open that video. Try another one.")
            with lock:
                out = free(stem, '.mp4')
                store.put(new, os.path.join(OWN, out))
        except subprocess.TimeoutExpired:
            raise Oops('That video takes too long to get ready. Try a shorter one.')
        finally:
            if os.path.exists(new):
                os.remove(new)
        return 'rw:' + out
    if os.path.getsize(tmp) > 100_000_000:
        raise Oops('That file is too big. Pick one under 100 MB.')
    with lock:
        out = free(stem, kind)
        store.put(tmp, os.path.join(OWN, out))
    return 'rw:' + out


def drop_picture(name):
    if name in pictures():
        os.remove(os.path.join(OWN, name[3:]))

        def go(d):
            for r in d['rows'].values():
                if r['pic'] == name:
                    r.update(pic='', pon=False)
        change(go)


# ---------- TALKING TO TWITCH ----------
keylock = threading.RLock()


def keys():
    try:
        k = json.loads(store.open_up(KEY))
        return k if isinstance(k, dict) and k.get('access') and k.get('refresh') else {}
    except ValueError:
        return {}


def may():
    """What this login is allowed to see. One from before DungeonClips did follows and subs only has the rewards."""
    m = keys().get('may')
    return m.split() if isinstance(m, str) else m if isinstance(m, list) else []


def form(what, **q):
    """The login side of Twitch. Gives back the number it answers with, and what it says."""
    r = urllib.request.Request(LOGIN + what, data=urllib.parse.urlencode(q).encode(), headers={'User-Agent': 'ClipLine/1.0'})
    try:
        with urllib.request.urlopen(r, timeout=20) as x:
            return 200, json.load(x)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read())
        except (ValueError, OSError):
            return e.code, {}
    except (OSError, ValueError, http.client.HTTPException):
        raise Oops("I couldn't reach Twitch. Is your internet working?")


SECRET = "Twitch wants a secret for your app. Open it on dev.twitch.tv, set Client Type to Public, save it, and log in again here."


def renew(old):
    """A login only lasts four hours, and then it gets swapped for a new one. Each swap works one time, so the new one is saved right away."""
    with keylock:
        k = keys()
        if not k:
            raise Oops('Log in with Twitch first.')
        if k['access'] != old:   # something else just did it
            return k['access']
        st, d = form('/token', client_id=load()['client'], grant_type='refresh_token', refresh_token=k['refresh'])
        if st == 200 and d.get('access_token'):
            store.lock_up(KEY, json.dumps({'access': d['access_token'], 'refresh': d.get('refresh_token') or k['refresh'], 'may': d.get('scope') or k.get('may') or []}))
            return d['access_token']
        if 'secret' in str(d.get('message')).lower():
            now['why'] = SECRET
        elif st in (400, 401, 403):
            now['why'] = 'Your Twitch login ran out. Log in again, and all your rewards are still here.'
        else:
            raise Oops('Twitch has a problem right now. Try it again in a bit.')
        store.lock_up(KEY, '')
        hang_up()
        raise Oops(now['why'])


def human(code, said):
    t = said.lower()
    if 'duplicate' in t or 'unique' in t:
        return 'You already have a reward with that name. Twitch wants every name to be different.'
    if 'automod' in t or 'inappropriate' in t:
        return "Twitch doesn't allow those words in the name or the text."
    if 'too_many' in t or 'maximum number' in t or 'exceeds the maximum' in t:
        return 'Twitch allows 50 rewards at most. Delete one you no longer use first.'
    if 'partner or affiliate' in t or 'affiliate' in t:
        return 'Twitch only gives channel points to Affiliates and Partners.'
    if code == 403:
        return "That reward wasn't made in DungeonClips, so Twitch doesn't let DungeonClips change it. Move it to DungeonClips first."
    if code == 404:
        return "That one isn't on Twitch anymore."
    if code == 429:
        return 'That was too much at once for Twitch. Wait a minute and try it again.'
    if code >= 500:
        return 'Twitch has a problem right now. Try it again in a bit.'
    return f'Twitch said no: {said[:200]}'


def call(method, what, q=None, body=None):
    k = keys()
    if not k:
        raise Oops(now['why'] or 'Log in with Twitch first.')
    access, client = k['access'], load()['client']
    for last in (False, True):
        r = urllib.request.Request(f'{API}{what}?{urllib.parse.urlencode(q or {}, doseq=True)}', data=None if body is None else json.dumps(body).encode(), method=method,
                                   headers={'Authorization': 'Bearer ' + access, 'Client-Id': client, 'Content-Type': 'application/json', 'User-Agent': 'ClipLine/1.0'})
        try:
            with urllib.request.urlopen(r, timeout=20) as x:
                raw = x.read()
            return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            try:
                said = str(json.loads(e.read()).get('message') or '')
            except (ValueError, OSError, AttributeError):
                said = ''
            if e.code == 401 and not last:
                access = renew(access)
                continue
            raise Oops(human(e.code, said))
        except (OSError, ValueError, http.client.HTTPException):
            raise Oops("I couldn't reach Twitch. Is your internet working?")


def login(client):
    """Asks Twitch for a code, and opens the page where you say yes. Your password never comes in here."""
    client = str(client or load()['client']).strip()
    if not re.fullmatch(r'[a-z0-9]{20,40}', client):
        raise Oops("That doesn't look like a Client ID. It's the long row of small letters and numbers on your app's page.")
    st, d = form('/device', client_id=client, scopes=MAY)
    if st != 200 or not d.get('device_code'):
        raise Oops("Twitch doesn't know that Client ID. Copy it again from your app's page." if st in (400, 401, 403, 404) else 'Twitch has a problem right now. Try it again in a bit.')
    url = str(d.get('verification_uri') or '')
    if not url.startswith('https://www.twitch.tv/') and 'CLIPLINE_TWITCH_LOGIN' not in os.environ:
        raise Oops("Twitch sent me to a page that isn't Twitch, so I stopped.")
    mine = now['login'] = {'code': str(d.get('user_code') or ''), 'url': url, 'end': time.time() + min(1800, int(d.get('expires_in') or 1800))}
    now['why'] = ''
    change(lambda s: s.update(client=client))
    threading.Thread(target=wait_for, args=(mine, client, d['device_code'], max(1, int(d.get('interval') or 5))), daemon=True).start()
    if 'CLIPLINE_TWITCH_LOGIN' not in os.environ:
        webbrowser.open(url)


def wait_for(mine, client, code, every):
    try:
        while now['login'] is mine and time.time() < mine['end']:
            time.sleep(every)
            try:
                st, d = form('/token', client_id=client, scopes=MAY, device_code=code, grant_type='urn:ietf:params:oauth:grant-type:device_code')
            except Oops:   # the internet was gone for a moment
                continue
            if now['login'] is not mine:   # you pressed Cancel in the meantime
                return
            said = str(d.get('message') or '').lower()
            if st == 200 and d.get('access_token'):
                with keylock:
                    store.lock_up(KEY, json.dumps({'access': d['access_token'], 'refresh': d['refresh_token'], 'may': d.get('scope') or MAY.split()}))
                u = call('GET', '/users')['data'][0]
                who = {'id': str(u['id']), 'login': u['login'], 'name': u['display_name']}
                change(lambda s: s.update(user=who))
                now['login'] = None
                with contextlib.suppress(Oops):
                    refresh()
                hang_up()   # when you logged in again, so it asks for the follows and subs too
                ring.set()
                return
            if 'slow' in said:
                every += 5
            elif 'pending' not in said and st < 500:
                now.update(login=None, why=SECRET if 'secret' in said else 'Twitch stopped that login. Press the button to start again.')
                return
        if now['login'] is mine:
            now.update(login=None, why='That code ran out. Press the button to get a new one.')
    except Exception as e:
        log(e)
        now.update(login=None, why=str(e) if isinstance(e, Oops) else "The login didn't work. Try it again.")


def logout():
    k, client = keys(), load()['client']
    now.update(login=None, why='', rewards=[], got=0, limited=False)
    store.lock_up(KEY, '')
    hang_up()
    change(lambda s: s.update(user=None))
    if k:
        with contextlib.suppress(Oops):   # so the old login can't be used by anybody
            form('/revoke', client_id=client, token=k['access'])


# ---------- THE REWARDS ----------
def me():
    u = load()['user']
    if not u:
        raise Oops(now['why'] or 'Log in with Twitch first.')
    return u['id']


def simple(r, mine):
    most = lambda k, n: int((r.get(k) or {}).get(n) or 0) if (r.get(k) or {}).get('is_enabled') else 0
    return {'id': r['id'], 'title': r['title'], 'cost': r['cost'], 'prompt': r.get('prompt') or '', 'color': r.get('background_color') or '#9147FF', 'on': bool(r.get('is_enabled')), 'paused': bool(r.get('is_paused')),
            'asks': bool(r.get('is_user_input_required')), 'stream': most('max_per_stream_setting', 'max_per_stream'), 'person': most('max_per_user_per_stream_setting', 'max_per_user_per_stream'),
            'wait': most('global_cooldown_setting', 'global_cooldown_seconds'), 'skip': bool(r.get('should_redemptions_skip_request_queue')), 'mine': mine,
            'icon': (r.get('image') or {}).get('url_4x') or '', 'plain': (r.get('default_image') or {}).get('url_4x') or ''}


def refresh():
    """Gets all your rewards from Twitch, and which of them are DungeonClips's own."""
    q = {'broadcaster_id': me()}
    every = call('GET', '/channel_points/custom_rewards', q).get('data') or []
    try:
        mine = {r['id'] for r in call('GET', '/channel_points/custom_rewards', {**q, 'only_manageable_rewards': 'true'}).get('data') or []}
    except Oops:
        if every and not now['rewards']:
            raise
        mine = {r['id'] for r in now['rewards'] if r['mine']}
    now.update(rewards=sorted((simple(r, r['id'] in mine) for r in every), key=lambda r: (r['cost'], r['title'].lower())), got=time.time())


def one(rid):
    r = next((r for r in now['rewards'] if r['id'] == rid), None)
    if not r:
        raise Oops("That reward isn't on Twitch anymore.")
    return r


def thing(rid):
    """A reward, or one of the alerts."""
    return {'id': rid, 'cost': 0, **alerts.ALL[rid]} if rid in alerts.ALL else one(rid)


def fresh(rid):
    """How something starts, before you pick anything for it."""
    return _row({'words': alerts.ALL[rid]['words']} if rid in alerts.ALL else {})


def whole(x, a, b, what):
    try:
        n = float(x or 0)
        if n != int(n) or not a <= n <= b:
            raise ValueError
        return int(n)
    except (TypeError, ValueError, OverflowError):
        raise Oops(f'{what} has to be a whole number from {a:,} to {b:,}.')


def fields(b):
    """What you filled in, the way Twitch wants it."""
    title, prompt = ' '.join(str(b.get('title') or '').split()), str(b.get('prompt') or '').strip()
    if not 1 <= len(title) <= 45:
        raise Oops('Give the reward a name of at most 45 letters.')
    if len(prompt) > 200:
        raise Oops('The text can be 200 letters at most.')
    if b.get('asks') and not prompt:
        raise Oops('Write what viewers have to type, in the text under the name.')
    color = str(b.get('color') or '#9147FF').upper()
    if not re.fullmatch(r'#[0-9A-F]{6}', color):
        raise Oops("That color doesn't work. Pick another one.")
    out = {'title': title, 'cost': whole(b.get('cost'), 1, 1_000_000_000, 'The price'), 'prompt': prompt, 'background_color': color, 'is_user_input_required': bool(b.get('asks')), 'should_redemptions_skip_request_queue': bool(b.get('skip'))}
    for k, a, n, most, what in (('stream', 'is_max_per_stream_enabled', 'max_per_stream', 100_000, 'How many per stream'), ('person', 'is_max_per_user_per_stream_enabled', 'max_per_user_per_stream', 100_000, 'How many per person'), ('wait', 'is_global_cooldown_enabled', 'global_cooldown_seconds', 604_800, 'The wait')):
        x = whole(b.get(k), 0, most, what)
        out[a], out[n] = x > 0, max(1, x)
    return out


def put(new):
    """Puts one changed reward in the list, so the page doesn't have to wait for the whole list."""
    now['rewards'] = sorted([r for r in now['rewards'] if r['id'] != new['id']] + [new], key=lambda r: (r['cost'], r['title'].lower()))


def save(b):
    """Makes a reward on Twitch, or changes one."""
    q, body = {'broadcaster_id': me()}, fields(b)
    if b.get('id'):
        if not one(b['id'])['mine']:
            raise Oops("That reward wasn't made in DungeonClips. Move it to DungeonClips first, and then you can change it here.")
        d = call('PATCH', '/channel_points/custom_rewards', {**q, 'id': b['id']}, body)
    else:
        d = call('POST', '/channel_points/custom_rewards', q, {**body, 'is_enabled': bool(b.get('on', True))})
    new = simple(d['data'][0], True)
    put(new)
    if isinstance(b.get('row'), dict):
        row(new['id'], b['row'])
    return {'id': new['id'], 'kept': bool(b.get('id') and not body['prompt'] and new['prompt'])}


def flip(rid, on):
    """The Twitch switch. Off means that viewers don't see it."""
    if not one(rid)['mine']:
        raise Oops("Twitch only lets DungeonClips switch rewards that were made in DungeonClips. Move it to DungeonClips first.")
    put(simple(call('PATCH', '/channel_points/custom_rewards', {'broadcaster_id': me(), 'id': rid}, {'is_enabled': bool(on)})['data'][0], True))


def flip_all(on):
    todo, bad = [r for r in now['rewards'] if r['mine'] and r['on'] != bool(on)], None
    hid = [r for r in todo if on and r['id'] in load()['hidden']]   # nobody should get a reward switched on that they don't see
    todo = [r for r in todo if r not in hid]
    for r in todo:
        try:
            flip(r['id'], on)
        except Oops as e:
            bad = e
    if bad:
        raise bad
    return {'n': len(todo), 'hid': len(hid), 'left': sum(not r['mine'] and r['on'] != bool(on) for r in now['rewards'])}


def hide(ids, on):
    """Takes rewards out of the list in the Rewards tab, or puts them back. Twitch and the redeems don't change."""
    def go(d):
        have = {r['id'] for r in now['rewards']} | set(d['rows']) | set(alerts.ALL)
        d['hidden'] = [i for i in dict.fromkeys(d['hidden'] + (ids if on else [])) if i in have and (on or i not in ids)]
    ids = [str(i) for i in ids]
    change(go)


def drop(rid):
    if not one(rid)['mine']:
        raise Oops('That reward was made on Twitch, so it can only be deleted there.')
    call('DELETE', '/channel_points/custom_rewards', {'broadcaster_id': me(), 'id': rid})
    now['rewards'] = [r for r in now['rewards'] if r['id'] != rid]
    change(lambda d: d['rows'].pop(rid, None))


def take(rid):
    """The first half of moving a reward to DungeonClips: remember all of it, because you delete the old one yourself."""
    r = one(rid)
    if r['mine']:
        raise Oops("That one is already DungeonClips's.")
    icon = ''
    if r['icon'].startswith('https://'):   # its little picture goes away with it, so keep a copy
        with contextlib.suppress(OSError, ValueError, http.client.HTTPException):
            with urllib.request.urlopen(urllib.request.Request(r['icon'], headers={'User-Agent': 'ClipLine/1.0'}), timeout=15) as x:
                data = x.read(5_000_000)
            if data[:8] == b'\x89PNG\r\n\x1a\n':
                with lock:
                    icon = free(f"{r['title']} icon", '.png')
                    with open(os.path.join(OWN, icon), 'wb') as f:
                        f.write(data)
    change(lambda d: d['moving'].update({rid: {**r, 'row': d['rows'].get(rid) or dict(ROW), 'saved': icon}}))
    return {'icon': icon}


def moved(rid):
    """The second half: the old one is gone, so DungeonClips makes the same one again."""
    m = load()['moving'].get(rid)
    if not m:
        raise Oops('Start the move again.')
    refresh()
    if any(r['id'] == rid for r in now['rewards']):
        raise Oops(f'"{m["title"]}" is still on Twitch. Delete it there first, then press this again.')
    from . import gather
    r = _row(m['row'])   # the new one has its own number, so what VTube Studio and Twitch had for only the old one doesn't happen anymore
    r['by'].update({p: 'me' for p, who in r['by'].items() if who == 'vts' or who == 'twitch' and not gather.now['any']})
    its = streamerbot.does(rid)
    if its and not r['bot']:   # Streamer.bot started this one for the old reward. From now on DungeonClips does
        r.update(bot=its[0], bon=True)
    out = save({**{k: m[k] for k in ('title', 'cost', 'prompt', 'color', 'asks', 'stream', 'person', 'wait', 'skip', 'on')}, 'row': r})

    def go(d):
        d['moving'].pop(rid, None)
        d['rows'].pop(rid, None)
    change(go)
    learn_soon()
    return {**out, 'icon': m.get('saved') or ''}


def stay(rid):
    change(lambda d: d['moving'].pop(rid, None))


# ---------- WHAT A REDEEM DOES ----------
def row(rid, new):
    """The sound, the picture and the avatar of one reward."""
    if new.get('sound') and not sounds.path(new['sound']):
        raise Oops("I can't find that sound anymore. Pick another one.")
    if new.get('pic') and not path(new['pic']):
        raise Oops("I can't find that picture anymore. Pick another one.")
    old = load()['rows'].get(rid) or fresh(rid)
    touched = [p for p, more in PARTS.items() if 'by' not in new and any(k in new and new[k] != old[k] for k in (p, *more))]

    def go(d):
        d['rows'][rid] = _row({**old, 'by': {**old['by'], **dict.fromkeys(touched, 'me')}, **{k: v for k, v in new.items() if k in ROW}})
        return d['rows'][rid]
    r = change(go)
    if old['aon'] and old['hotkey'] and (not r['aon'] or r['hotkey'] != old['hotkey']):   # switched off while your avatar still has it on
        moves.undo(old['hotkey'])
    was = {old['by'].get(p) for p in touched}
    return "DungeonClips does that now. VTube Studio still does its own too, so take the Twitch trigger off that hotkey there." if 'vts' in was else "DungeonClips does that now. Twitch's alert box still does its own too, so switch that off there." if 'twitch' in was else ''


# ---------- WHAT YOUR REDEEMS ALREADY DO ----------
learning = threading.Lock()


def learn():
    """Puts in what your redeems already do in Twitch's alert box and in VTube Studio. What you picked in DungeonClips yourself stays how it is."""
    from . import gather
    with learning:
        ids, have, why, box, face = [(r['id'], r['title']) for r in now['rewards']], dict(load()['assets']), '', None, None
        now['gather'] = {**now['gather'], 'busy': True}
        try:
            try:
                box = gather.twitch(ids, have)
                why = "DungeonClips can't find Twitch's alert box in OBS." if box is None else ''
            except Oops as e:
                why = str(e)
            try:
                face = gather.vts(ids, avatar.now['model'])
            except Exception as e:
                log(e)

            def go(d):
                d['assets'] = have
                for rid, _ in ids:
                    r = d['rows'].get(rid) or _row({})
                    for part, who, got in (('son', 'twitch', box), ('pon', 'twitch', box), ('aon', 'vts', face)):
                        by = r['by'].get(part)
                        if got is None or by == 'me' or not by and (r[part] or r[PARTS[part][0]]):
                            continue
                        new = got.get(rid, {}).get(part)
                        if new or by:   # when it's gone over there, it goes away here too
                            r.update({k: ROW[k] for k in PARTS[part]}, **{part: False})
                            r.update(new or {})
                            r['by'].pop(part, None)
                            if new:
                                r['by'][part] = who
                    if r != _row({}):
                        d['rows'][rid] = _row(r)
            change(go)
            now['there'] = {rid: sorted({*(box or {}).get(rid, {}), *(face or {}).get(rid, {})}) for rid, _ in ids}
        finally:
            now['gather'] = {'busy': False, 'why': why}


def learn_soon():
    def go():
        try:
            learn()
        except Exception as e:
            log(e)
    if now['rewards'] and not learning.locked():
        threading.Thread(target=go, daemon=True).start()


def who_does(b):
    """DungeonClips takes over a part of one reward or of all of them, or gives it back to Twitch or VTube Studio."""
    parts = [p for p in b['parts'] if p in PARTS]

    def go(d):
        for rid in [b['id']] if b.get('id') else list(d['rows']):
            r = d['rows'].get(rid)
            for p in parts if r else ():
                if b['me'] and r['by'].get(p) in THEIRS:
                    r['by'][p] = 'me'
                elif not b['me'] and p in now['there'].get(rid, ()):
                    r.update({k: ROW[k] for k in PARTS[p]}, **{p: False})
                    r['by'].pop(p, None)
    change(go)
    if not b['me']:
        learn()


def main_switch(b):
    old = load()
    new = {k: bool(b[k]) for k in ('sound', 'picture', 'avatar', 'bot', 'weather') if k in b}
    if 'vol' in b:
        new['vol'] = min(100, max(0, float(b['vol'])))
    if b.get('look') in LOOKS:
        new['look'] = b['look']
    change(lambda d: d.update(new))
    if old['avatar'] and new.get('avatar') is False:
        for r in old['rows'].values():
            if r['aon'] and r['hotkey']:
                moves.undo(r['hotkey'])


line, bell, skip = collections.deque(maxlen=100), threading.Condition(), threading.Event()
shown, look = {'n': 0, 'what': None}, threading.Condition()   # what's on stream right now. The page in OBS waits for the next one
watching = {'obs': 0, 'here': 0}
playing = threading.Event()   # on while a redeem is on stream
numbers = itertools.count(1)


def redeemed(e, mid=''):
    """A viewer spent points."""
    if mid and mid in seen_ids or e['id'] in seen_ids:
        return
    seen_ids.extend(x for x in (mid, e['id']) if x)
    r = e.get('reward') or {}
    item = {'id': e['id'], 'reward': r.get('id') or '', 'title': r.get('title') or 'a reward', 'cost': r.get('cost') or 0, 'name': e.get('user_name') or 'Somebody', 'said': str(e.get('user_input') or '')[:500], 'state': str(e.get('status') or '').lower(), 't': time.time(), 'note': ''}
    recent.appendleft(item)
    in_line(item)


def came(kind, e, mid):
    """Somebody followed, subbed, cheered or raided. It always goes in the list, and only plays when you switched that alert on."""
    if mid in seen_ids:
        return
    seen_ids.append(mid)
    got = alerts.read(kind, e)
    if not got:
        return
    rid = got['reward']
    item = {'id': mid, 'title': alerts.ALL[rid]['title'], 'cost': 0, 'state': 'alert', 't': time.time(), 'note': '', 'amount': 0, 'tier': '', **got, 'said': got.get('said', '')[:500]}
    others.appendleft(item)
    on = load()['alerts'].get(rid)
    if not on:   # so a sub that shows nothing doesn't keep the resub quiet that comes with it
        alerts.subbed.pop(str(e.get('user_id')), None)
    if on and not (rid == 'ev:follow' and sum(x['reward'] == rid for x in list(line)) >= alerts.CROWD):
        in_line(item)


def flip_alert(rid, on):
    if rid not in alerts.ALL:
        raise ValueError(rid)
    r = load()['rows'].get(rid) or fresh(rid)
    if on and not (r['son'] and (r['sound'] or moving(r['pic'])) or r['pon'] or r['aon'] and r['hotkey'] or r['bon'] and r['bot'] or r['won'] and r['weather']):
        raise Oops('Pick a sound, a picture, an avatar move, some weather or a Streamer.bot action for it first.')

    def go(d):
        d['alerts'].pop(rid, None)
        if on:
            d['alerts'][rid] = True
    change(go)


def in_line(item):
    with bell:
        line.append(item)
        bell.notify()


def try_it(rid):
    r, d = thing(rid), load()
    w = d['rows'].get(rid) or ROW
    does = [k for k, on in (('sound', w['son'] and (w['sound'] or moving(w['pic']))), ('picture', w['pon']), ('avatar', w['aon'] and w['hotkey']), ('bot', w['bon'] and w['bot']), ('weather', w['won'] and w['weather'])) if on]
    if not does:
        raise Oops(f'DungeonClips has nothing to play for "{r["title"]}" yet. Pick a sound or a picture, or press Refresh if it already does something on Twitch.')
    if not any(d[k] for k in does):
        raise Oops('The switches at the top are off, so nothing plays. Turn them on first.')
    if rid in alerts.ALL:
        return in_line({'id': '', 'cost': 0, 'state': 'test', 't': time.time(), 'note': '', **alerts.sample(rid, (d['user'] or {}).get('name') or 'StarCat')})
    in_line({'id': '', 'reward': rid, 'title': r['title'], 'cost': r['cost'], 'name': (d['user'] or {}).get('name') or 'You', 'said': 'This is what a viewer typed' if r['asks'] else '', 'state': 'test', 't': time.time(), 'note': ''})


def try_obs():
    """Shows something on stream, only to see that OBS gets it."""
    if not obs_there():
        raise Oops("OBS isn't showing your redeems yet. Is the source in the scene that's on right now?")
    in_line({'id': '', 'reward': '', 'title': 'OBS test', 'cost': 0, 'name': (load()['user'] or {}).get('name') or 'You', 'said': '', 'state': 'obs', 't': time.time(), 'note': ''})


def again(eid):
    item = next((x for x in [*recent, *others] if x['id'] == eid), None)
    if not item:
        raise Oops("That redeem isn't in the list anymore.")
    in_line({**item, 'again': True})


def quiet():
    """Stops what's playing, and everything that waits behind it."""
    with bell:
        line.clear()
    skip.set()
    stage.clear()
    threading.Thread(target=moves.stop, daemon=True).start()   # your avatar goes back to normal too


def tell(what):
    with look:
        shown.update(n=next(numbers), what=what)
        look.notify_all()


def next_show(after, who):
    """The page in OBS asks this all the time. It gets an answer when there's something new, or after 20 seconds."""
    watching[who] = time.time()
    with look:
        if after >= 0:
            look.wait_for(lambda: shown['n'] != after, 20)
        watching[who] = time.time()
        return {'n': shown['n'], 'what': shown['what'] if after >= 0 and shown['n'] != after else None}


def obs_there():
    return time.time() - watching['obs'] < 30


def start_bot(action, item):
    try:
        streamerbot.run(action, item, item['state'] == 'test')
    except Exception as e:
        if not isinstance(e, Oops):
            log(e)
        for x in [*recent, *others]:
            if x['id'] and x['id'] == item['id']:
                x['note'] = str(e) if isinstance(e, Oops) else 'Streamer.bot did nothing.'


def start_weather(kind, item):
    try:
        stage.weather(kind, viewer=True)
        why = '' if stage.seen('weather') else "The weather page isn't in OBS yet, so nobody saw it."
    except Exception as e:
        why = str(e) if isinstance(e, Oops) else 'The weather did nothing.'
        if not isinstance(e, Oops):
            log(e)
    for x in list(recent) + list(others) if why else []:
        if x['id'] and x['id'] == item['id']:
            x['note'] = x['note'] or why


def play(item):
    d = load()
    r = d['rows'].get(item['reward'])
    if item['state'] == 'obs':
        r = {**ROW, 'son': True, 'pon': True, 'sound': 'Ding.mp3', 'words': 'It works! Hi {name}', 'secs': 4}
        d = {**d, 'sound': True, 'picture': True}
    if not r:
        return
    if item['state'] not in ('test', 'obs') and not item.get('again'):   # Twitch or VTube Studio does these by itself, so DungeonClips stays quiet
        r = {**r, **{p: False for p in PARTS if r['by'].get(p) in THEIRS}}
    if r['bon'] and d['bot'] and r['bot'] and (item['state'] == 'test' or item.get('again') or all(a['id'] != r['bot']['id'] for a in streamerbot.does(item['reward']))):   # what Streamer.bot starts by itself doesn't start two times
        threading.Thread(target=start_bot, args=(r['bot'], item), daemon=True).start()
    if r['won'] and d['weather'] and r['weather']:   # next to everything else, so it never holds up your avatar
        threading.Thread(target=start_weather, args=(r['weather'], item), daemon=True).start()
    show, secs = {}, 0
    if r['pon'] and d['picture']:
        if r['pic'] and path(r['pic']):
            show.update(pic=r['pic'], film=moving(r['pic']))
        show.update(look=d['look'], words=r['words'], name=item['name'], reward=item['title'], cost=f"{item['cost']:,}")
        if item['reward'] in alerts.ALL:
            show.update(words=alerts.words(r['words'], item), reward=item['tier'], cost=f"{item['amount']:,}")
        if r['say']:
            show['said'] = item['said'][:200]
        secs = r['secs']
    if r['son'] and d['sound'] and not r['sound'] and show.get('film'):   # a video that plays with its own sound
        show['own'] = round(min(1, r['vol'] / 100 * d['vol'] / 100), 3)
    if r['son'] and d['sound'] and r['sound'] and sounds.path(r['sound']):
        i = sounds.about(r['sound']) or {}
        show.update(sound=r['sound'], gain=round(min(4, float(i.get('gain') or 1) * .8) * r['vol'] / 100 * d['vol'] / 100, 4))
        secs = max(secs, min(LONGEST, float(i.get('len') or 5)))
    fast = bool(show) and 'words' not in show and bool(r['aon'] and r['hotkey']) and r['hotkey']['id'] in moves.FAST and d['avatar']   # eggs: the next one doesn't wait until this one is over
    if show:
        show.update(secs=secs, pics=r['secs'] if 'words' in show else 0, here=not obs_there())   # here: nobody shows it in OBS, so DungeonClips's own window plays the sound
        if fast:
            show['mix'] = True   # the sound of the one before plays on
        skip.clear()
        tell(show)
    if r['aon'] and d['avatar'] and r['hotkey']:
        item['note'] = moves.fire(r['hotkey'], r['back'], item['said']) or ''
        for x in [*recent, *others]:
            if x['id'] and x['id'] == item['id']:
                x['note'] = item['note']
    if show:
        end = time.time() + secs + .6
        soon = time.time() + .75
        while fast and time.time() < end and not skip.is_set() and not (time.time() > soon and any(x['reward'] == item['reward'] for x in list(line)[:1])):
            time.sleep(.03)
        if skip.wait(0 if fast else secs + .6):
            tell({'stop': True})
            skip.clear()


def player():
    while True:
        with bell:
            bell.wait_for(lambda: line)
            playing.set()
            item = line.popleft()
        try:
            play(item)
        except Exception as e:
            log(e)
        finally:
            playing.clear()


def settle(eid, back):
    """Gives the points back, or says that it's done. Twitch only lets this happen with DungeonClips's own rewards."""
    item = next((x for x in recent if x['id'] == eid), None)
    if not item:
        raise Oops("That redeem isn't in the list anymore.")
    d = call('PATCH', '/channel_points/custom_rewards/redemptions', {'broadcaster_id': me(), 'reward_id': item['reward'], 'id': eid}, {'status': 'CANCELED' if back else 'FULFILLED'})
    if not d.get('data'):
        raise Oops("Twitch says that one was already done, so the points can't go back.")
    item['state'] = 'canceled' if back else 'fulfilled'


# ---------- THE LINE TO TWITCH ----------
ring, sock = threading.Event(), {'ws': None}


def hang_up():
    now['live'] = ''
    ws = sock['ws']
    if ws:
        threading.Thread(target=ws.close, daemon=True).start()


def dial(url, new=True):
    ws = connect(url, open_timeout=15, close_timeout=2, user_agent_header='ClipLine/1.0')
    try:
        s = json.loads(ws.recv(timeout=15))['payload']['session']
        if new:   # after a move to another server, Twitch keeps what you asked for
            call('POST', '/eventsub/subscriptions', None, {'type': 'channel.channel_points_custom_reward_redemption.add', 'version': '1', 'condition': {'broadcaster_user_id': me()}, 'transport': {'method': 'websocket', 'session_id': s['id']}})
            now['deaf'] = {}
            for a in alerts.asks(me(), may()):   # when Twitch doesn't want to send one of these, the redeems still work
                try:
                    call('POST', '/eventsub/subscriptions', None, {**a, 'transport': {'method': 'websocket', 'session_id': s['id']}})
                except Oops as e:
                    if not keys():
                        raise
                    now['deaf'][a['type']] = str(e)
                    log(e)
        return ws, float(s.get('keepalive_timeout_seconds') or 10)
    except BaseException:
        ws.close()
        raise


def hear(ws, m):
    if m['metadata']['message_type'] != 'notification':
        return
    kind = m['metadata'].get('subscription_type') or (m['payload'].get('subscription') or {}).get('type')
    if kind in alerts.KINDS:
        came(kind, m['payload']['event'], m['metadata'].get('message_id') or f'{time.time()}')
    else:
        redeemed(m['payload']['event'], m['metadata'].get('message_id') or '')


def stay_on():
    ws, beat = dial(LIVE)
    try:
        sock['ws'], now['live'] = ws, 'on'
        while keys():
            m = json.loads(ws.recv(timeout=beat + 10))
            kind = m['metadata']['message_type']
            if kind == 'session_reconnect':
                url = m['payload']['session']['reconnect_url']
                if not re.match(r'wss://([\w-]+\.)*twitch\.tv[:/?]', url) and 'CLIPLINE_TWITCH_LIVE' not in os.environ:
                    raise ValueError('a strange address to move to')
                old, (ws, beat) = ws, dial(url, False)
                sock['ws'] = ws
                with contextlib.suppress(TimeoutError, WebSocketException):   # what still came in on the old one
                    while True:
                        hear(old, json.loads(old.recv(timeout=.2)))
                old.close()
            elif kind == 'revocation':
                raise Oops('Twitch stopped sending your redeems. Log in again.')
            else:
                hear(ws, m)
    finally:
        sock['ws'] = None
        now['live'] = ''
        ws.close()


def listen():
    """Keeps the line open, and calls again when it drops."""
    rest = 2
    while True:
        if not (keys() and load()['user']):
            ring.wait(3600)
            ring.clear()
            rest = 2
            continue
        began = time.time()
        try:
            stay_on()
        except (Oops, OSError, WebSocketException, ValueError, KeyError, TypeError) as e:
            if keys():
                now['live'] = str(e) if isinstance(e, Oops) else 'The line to Twitch dropped. Trying again...'
                if not isinstance(e, (OSError, WebSocketException)):
                    log(e)
        except Exception as e:
            log(e)
        rest = 2 if time.time() - began > 60 else min(60, rest * 2)
        ring.wait(rest)
        ring.clear()


# ---------- FOR THE PAGE ----------
def events(d):
    """The alerts for follows, subs, bits and raids, and if Twitch sends them."""
    have, k = may(), keys()
    return {'events': [{'id': i, 'cost': 0, 'mine': False, **{x: a[x] for x in ('title', 'color', 'fills', 'asks', 'tip')}, 'on': bool(d['alerts'].get(i)), 'ready': bool(k) and (not a['need'] or a['need'] in have)} for i, a in alerts.ALL.items()],
            'need': bool(k) and not set(alerts.MAY) <= set(have), 'deaf': len(now['deaf'])}


def state():
    d = load()
    p = now['login']
    return {'client': d['client'], 'user': d['user'] if keys() else None, 'login': {k: p[k] for k in ('code', 'url')} if p else None, 'why': now['why'], 'live': now['live'], 'rewards': now['rewards'], 'got': now['got'], 'rows': {**{k: fresh(k) for k in alerts.ALL}, **d['rows']}, 'there': now['there'], 'gather': now['gather'], 'moving': list(d['moving']), 'hidden': d['hidden'], **events(d),
            'sb': streamerbot.state(), 'on': {k: d[k] for k in ('sound', 'picture', 'avatar', 'bot', 'weather')}, 'skies': stage.WEATHER, 'sky': stage.seen('weather'), 'vol': d['vol'], 'look': d['look'], 'row': ROW, 'pics': pictures(), 'recent': sorted([*recent, *others], key=lambda x: -x['t']), 'waiting': len(line), 'avatar': {**avatar.state(), **moves.state()}, 'obs': obs_there(), 'file': os.path.join(store.HERE, 'Redeems for OBS.html')}


def open_page():
    u = load()['user']
    webbrowser.open(f"https://dashboard.twitch.tv/u/{u['login']}/viewer-rewards/channel-points/rewards" if u and re.fullmatch(r'\w{2,25}', u['login']) else 'https://dashboard.twitch.tv/')


def open_alerts():
    u = load()['user']
    webbrowser.open(f"https://dashboard.twitch.tv/u/{u['login']}/stream-alerts" if u and re.fullmatch(r'\w{2,25}', u['login']) else 'https://dashboard.twitch.tv/')


def do(b):
    """Everything the Rewards page can ask for."""
    what, out = b['do'], None
    if what == 'login':
        login(b.get('client'))
    elif what == 'cancel':
        now['login'] = None
    elif what == 'logout':
        logout()
    elif what == 'refresh':
        refresh()
        learn_soon()
    elif what == 'save':
        out = save(b)
    elif what == 'flip':
        flip(b['id'], b['on'])
    elif what == 'alert':
        flip_alert(b['id'], bool(b['on']))
    elif what == 'hide':
        hide(b['ids'], b['on'])
    elif what == 'all':
        out = flip_all(b['on'])
    elif what == 'drop':
        drop(b['id'])
    elif what == 'take':
        out = take(b['id'])
    elif what == 'moved':
        out = moved(b['id'])
    elif what == 'stay':
        stay(b['id'])
    elif what == 'row':
        out = {'note': row(thing(b['id'])['id'], dict(b['row']))}
    elif what == 'who':
        who_does(b)
    elif what == 'alerts':
        open_alerts()
    elif what == 'main':
        main_switch(b)
    elif what == 'try':
        try_it(b['id'])
    elif what == 'try obs':
        try_obs()
    elif what == 'again':
        again(b['id'])
    elif what == 'quiet':
        quiet()
    elif what == 'settle':
        settle(b['id'], bool(b['back']))
    elif what == 'droppic':
        drop_picture(str(b['name']))
    elif what == 'page':
        open_page()
    elif what == 'folder':
        os.makedirs(OWN, exist_ok=True)
        os.startfile(OWN)
    elif what == 'avatar':
        avatar.start_asking()
    elif what == 'avatar off':
        avatar.forget()
    elif what == 'bot open':
        streamerbot.open_it()
    elif what == 'bot look':
        streamerbot.refresh()
    elif what == 'bot run':
        a = next((a for a in streamerbot.now['actions'] if a['id'] == b['id']), None)
        if not a:
            raise Oops("That action isn't in Streamer.bot anymore.")
        streamerbot.run(a, {'name': (load()['user'] or {}).get('name') or 'You', 'title': 'Test'}, True)
    elif what == 'hotkey':
        out = {'note': moves.fire({k: str(b['hotkey'].get(k) or '') for k in ('id', 'name', 'type', 'file')}, min(20, float(b.get('back') or 0)), str(b.get('said') or '')[:200])}
    elif what == 'nose':
        moves.ask_nose()
    elif what == 'face':
        avatar.express(str(b['file']), bool(b['on']))
    elif what == 'plain':
        moves.stop()
        avatar.plain()
    elif what != 'look':
        raise ValueError(what)
    return {**state(), **(out or {})}


def start(logger):
    global log
    log = logger
    avatar.log = moves.log = logger
    moves.spots.update(get=lambda: load()['spots'], set=lambda m, v: change(lambda d: d['spots'].update({m: v})))
    avatar.more[:] = [moves.look]
    streamerbot.log, streamerbot.wanted = logger, lambda: load()['bot']
    streamerbot.where['exe'], streamerbot.found = load()['botexe'], lambda exe: change(lambda d: d.update(botexe=exe))
    for job in (listen, player, avatar.keep, streamerbot.keep):
        threading.Thread(target=job, daemon=True).start()
    if keys():
        threading.Thread(target=first, daemon=True).start()


def first():
    try:
        refresh()
        learn_soon()
    except Oops:
        pass
    except Exception as e:
        log(e)


def on_stream():
    """Are your redeems on for real? OBS shows them, or VTube Studio is open."""
    return working() and (obs_there() or avatar.now['state'] == 'on' or streamerbot.now['state'] == 'on' and any(r['bon'] for r in load()['rows'].values()) or stage.seen('weather') and any(r['won'] for r in load()['rows'].values()))


def working():
    """Is somebody counting on it right now? Then the window asks before it closes for good."""
    d = load()
    return bool(now['live'] == 'on' and any(r['son'] or r['pon'] or r['aon'] or r['bon'] or r['won'] for i, r in d['rows'].items() if i not in alerts.ALL or d['alerts'].get(i)))
