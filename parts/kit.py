"""What the phone remote gets besides OBS: your music, your avatar, the weather, your chat and the latest alerts. phone.py lets the phones in, and this answers them.

Everything is off until you tick it on this PC. The four addresses and the words in them are the ones that The DM's Stream Remote 1.1 asks for, so his Android app works with it. Don't change those.
Chat and alerts are only for reading. Chat gets followed without a login, and only while a phone looks at it. It's Twitch and TikTok together, and site says which one a message is from.
"""
import collections, os, random, re, threading, time
from websockets.exceptions import WebSocketException
from websockets.sync.client import connect
from . import alerts, avatar, deck, moves, rewards, stage, store, tiktok
from .find import Oops

IRC = os.environ.get('CLIPLINE_IRC', 'wss://irc-ws.chat.twitch.tv:443')   # only changed when testing
MAY = {'music': False, 'avatar': False, 'weather': False, 'chat': False, 'alerts': False}
TYPES = {'ev:follow': 'Follow', 'ev:sub': 'Subscription', 'ev:resub': 'Resubscription', 'ev:gift': 'Gift', 'ev:bits': 'Cheer', 'ev:raid': 'Raid'}
VOICE = {'auto': 'Auto', 'off': 'Off', 'talking': 'Talking'}
log = lambda e: None


class Nope(Exception):
    def __init__(self, status, words):
        super().__init__(words)
        self.status = status


# ---------- YOUR CHAT ----------
ears = {'thread': None, 'asked': 0.0, 'channel': '', 'on': False}
lines, turn = collections.deque(maxlen=80), threading.Condition()


def plain(t):
    return ''.join(c for c in str(t) if c.isprintable()).strip()


def one(row):
    """One line from Twitch, as its command, its tags, who it's from and its words."""
    tags, who = {}, ''
    if row[:1] == '@':
        t, _, row = row[1:].partition(' ')
        for x in t.split(';'):
            k, _, v = x.partition('=')
            tags[k] = re.sub(r'\\(.)', lambda m: {'s': ' ', ':': ';', 'n': ' ', 'r': ' '}.get(m[1], m[1]), v)
    if row[:1] == ':':
        who, _, row = row[1:].partition(' ')
    head, colon, text = row.partition(' :')
    p = head.split()
    return (p[0] if p else ''), tags, who.partition('!')[0], text if colon else (p[2] if len(p) > 2 else '')


def took(row):
    what, tags, who, text = one(row)
    if what == 'PRIVMSG':
        act = re.fullmatch('\x01ACTION (.*)\x01', text)
        text = plain(act[1] if act else text)[:500]
        if who and text:
            lines.append({'id': tags.get('id') or f'{time.time():.3f}', 'login': who.lower(), 'user': plain(tags.get('display-name') or who)[:60] or who, 'text': text, 'time': time.strftime('%H:%M'), 't': time.time(), 'site': 'twitch'})
    elif what == 'CLEARCHAT':   # somebody was timed out, or a mod cleared the chat
        keep = [x for x in lines if text and x['login'] != text.lower()]
        lines.clear()
        lines.extend(keep)
    elif what == 'CLEARMSG':
        keep = [x for x in lines if x['id'] != tags.get('target-msg-id')]
        lines.clear()
        lines.extend(keep)
    return what


def hear():
    """Follows your chat, for as long as a phone wants to see it."""
    try:
        while time.time() - ears['asked'] < 45:
            name = store.settings()['channel'].lower()
            if not re.fullmatch(r'\w{2,25}', name):
                return
            if ears['channel'] != name:
                lines.clear()
                ears['channel'] = name
            try:
                with connect(IRC, open_timeout=8, close_timeout=1, max_size=1 << 20) as ws:
                    for x in ('CAP REQ :twitch.tv/tags twitch.tv/commands', f'NICK justinfan{random.randint(10000, 89999)}', f'JOIN #{name}'):
                        ws.send(x)
                    last = time.time()
                    while time.time() - ears['asked'] < 45 and store.settings()['channel'].lower() == name:
                        try:
                            got = ws.recv(timeout=5)
                        except TimeoutError:
                            if time.time() - last > 360:   # Twitch says something every five minutes
                                break
                            continue
                        last = time.time()
                        for row in (got if isinstance(got, str) else got.decode('utf-8', 'replace')).split('\r\n'):
                            if row.startswith('PING'):
                                ws.send('PONG' + row[4:])
                            elif row:
                                what = took(row)
                                if what in ('JOIN', '366', 'ROOMSTATE'):
                                    ears['on'] = True
                                elif what == 'RECONNECT':
                                    raise OSError('Twitch moves this line')
            except (OSError, WebSocketException, ValueError):
                pass
            except Exception as e:
                log(e)
            ears['on'] = False
            time.sleep(3)
    finally:
        ears.update(on=False, thread=None)


def chat():
    name, other = store.settings()['channel'], tiktok.want()
    if not name and not other:
        return {'success': True, 'enabled': False, 'connected': False, 'channel': '', 'message': 'Put your Twitch name in the settings of DungeonClips first.', 'messages': []}
    if name:
        with turn:
            ears['asked'] = time.time()
            if not ears['thread']:
                ears['thread'] = threading.Thread(target=hear, daemon=True)
                ears['thread'].start()
    all_ = list(lines) if name else []
    if other:
        with tiktok.turn:
            theirs = list(tiktok.lines)
        all_ = sorted(all_ + [{'id': f"t{x['id'] or x['n']}", 'user': x['user'], 'text': x.get('what') or x['text'] or '(an emote)', 'time': time.strftime('%H:%M', time.localtime(x['t'])), 't': x['t'], 'site': 'tiktok'} for x in theirs], key=lambda x: x['t'])[-80:]
    t = tiktok.state()
    words = '' if name and ears['on'] or t['is'] == 'on' else 'Connecting to your chat.' if name else t['say']
    return {'success': True, 'enabled': True, 'connected': bool(name and ears['on'] or t['is'] == 'on'), 'channel': name or t['name'], 'message': words, 'messages': [{k: x[k] for k in ('id', 'time', 'user', 'text', 'site')} for x in all_]}


def events():
    d, on = rewards.load(), bool(rewards.now['live'] == 'on')
    return {'success': True, 'enabled': bool(d['user']), 'message': '' if on else 'DungeonClips isn\'t connected to Twitch right now.' if d['user'] else 'Log in with Twitch in the Rewards tab of DungeonClips first.',
            'events': [{'id': x['id'], 'time': time.strftime('%H:%M', time.localtime(x['t'])), 'type': TYPES[x['reward']], 'text': plain(f"{x['name']} {x.get('what') or ''}")[:200]} for x in reversed(list(rewards.others)) if x['reward'] in TYPES and x['id']]}


# ---------- YOUR MUSIC ----------
ALL = 'All music'


def buttons(s):
    """The genres for his Android app: that one only knows a flat list. A name that starts with All is for its button Use selected category, and it's never the genre of a song."""
    over = {x['of'] for x in s['lists'] if x['of']}
    return {ALL: '', **{f'All {k}': k for k in sorted(over)}, **{c['name']: c['name'] for c in s['cats']}}


def music():
    s = deck.state(True)
    n, why, nxt = s['now'], s['why'] or ('' if s['folder'] else 'Pick a music folder in DungeonClips first.'), s['next'][:1]
    return {'success': True, 'currentId': n['id'] if n else '', 'currentTitle': n['title'] if n else '', 'currentCredit': n['credit'] if n else '', 'playing': bool(n and n['real']), 'requestedPlaying': bool(n and n['want']), 'shuffle': s['shuffle'], 'repeat': s['repeat'],
            'playerConnected': bool(s['on']), 'volume': s['vol'], 'category': s['category'], 'categories': list(buttons(s))[:100], 'lists': s['lists'], 'next': s['next'], 'why': why, 'tracks': [{'id': x['id'], 'title': x['title'], 'category': x['cat'], 'credit': x['credit']} for x in s['songs'] if deck.fine(x)],
            'message': why or (f"Playlist: {s['category'] or ALL}. Next: {nxt[0]['title']}"[:200] if nxt else '')}


def play(b):
    a = b['action']
    if a == 'select':
        if 'list' in b and (not isinstance(b['list'], str) or len(b['list']) > 256):
            raise ValueError
        only({k: v for k, v in b.items() if k != 'list'}, 'id')
        deck.press('song', {k: b[k] for k in ('id', 'list') if k in b})   # list is ours: the playlist that you picked it from
    elif a in ('category', 'volume', 'shuffle', 'repeat'):
        only(b, 'value')
        if a == 'category' and not isinstance(b['value'], str):
            raise ValueError
        if a == 'category':
            v = '' if b['value'] == '*' else b['value']   # * is all of them
            have = {x['name'] for x in deck.lists()}
            deck.press(a, {'cat': v if v in have or not v else buttons({'lists': deck.lists(), 'cats': []}).get(v, v)})
        else:
            deck.press('vol' if a == 'volume' else a, {'vol': b['value'], 'on': b['value']})
    elif a in ('play', 'pause', 'stop', 'next', 'previous', 'restart'):
        only(b)
        deck.press(a, {})
    else:
        raise ValueError


# ---------- YOUR AVATAR AND THE WEATHER ----------
def vts():
    """Which avatar the phone moves: the one in VTube Studio, or the one of pictures."""
    p = stage.load()['phone']
    return p == 'vts' or p == 'auto' and avatar.now['state'] == 'on'


own = set()   # the expressions that a phone put on. It only ever takes those off again, never your glasses, or what a viewer just redeemed


def ours(x):
    return x['on'] and x['file'] in own and x['file'] not in avatar.timers and 'face:' + x['file'] not in {i.partition('#')[0] for i in list(moves.running)}


def shows():
    """The animations that you made hotkeys for in VTube Studio."""
    return [h for h in avatar.now['hotkeys'] if h['type'] == 'TriggerAnimation' and h['name']]


def names(d):
    """What the phone sees is a name, and what comes back is one too."""
    return {v: k for k, v in d.items()}


def body(may):
    s, w = stage.load(), stage.showing()
    out = {'success': True, 'mood': '', 'look': '', 'wardrobe': '', 'gesture': '', 'gesturing': False, 'voiceActive': False, 'moods': [], 'gestures': [], 'looks': [], 'wardrobes': [], 'effects': list(stage.WEATHER.values()) if may['weather'] else [],
           'effect': stage.WEATHER[w['id']] if w else '', 'effectActive': bool(w), 'effectRemainingMs': round(w['left'] * 1000) if w else 0, 'kind': 'vts' if vts() else 'pictures', 'message': ''}
    if may['weather'] and not stage.seen('weather'):
        out['message'] = "The weather page isn't in OBS yet."
    if not may['avatar']:
        return out
    if out['kind'] == 'vts':
        if avatar.now['state'] != 'on':
            out['message'] = "VTube Studio isn't connected."
            return out
        a = avatar.state()
        on = [f['name'] for f in a['faces'] if ours(f)]
        menu = moves.menu(True)
        busy = [m['name'] for m in menu if m['id'] in {i.partition('#')[0] for i in list(moves.running)}]
        out.update(moods=['Neutral', *dict.fromkeys(f['name'] for f in a['faces'])][:60], mood=on[0] if on else 'Neutral', gestures=list(dict.fromkeys([m['name'] for m in menu] + [h['name'] for h in shows()]))[:60], gesture=busy[0] if busy else '', gesturing=bool(busy), wardrobe=a['model'][:200])
    else:
        busy = bool(stage.now['move']) and time.time() - stage.now['moved'] < stage.MOVING
        wear = {o['id']: o['name'] for o in s['outfits']}
        out.update(moods=list(stage.MOODS.values()), mood=stage.MOODS[s['mood']], looks=list(stage.LOOKS.values()), look=stage.LOOKS[s['look']], gestures=list(stage.MOVES.values()), gesture=stage.MOVES[stage.now['move']] if busy else '', gesturing=busy, wardrobes=list(dict.fromkeys(wear.values())),
                   wardrobe=wear.get(s['wear'], ''), voiceModes=list(VOICE.values()), voiceMode=VOICE[s['voice']], voiceActive=bool(stage.now['talk']) and stage.seen('puppet'))
        if not stage.seen('puppet'):
            out['message'] = "Your avatar isn't in OBS yet."
    return out


def act(b, may):
    a = b['action']
    if a in ('effect', 'clearEffect'):
        if not may['weather']:
            raise Nope(403, "Your PC doesn't let the phone do that.")
        if a == 'clearEffect':
            only(b)
            return stage.clear()
        only(b, 'value')
        return stage.weather(names(stage.WEATHER)[b['value']])
    if a not in ('mood', 'gesture', 'look', 'wardrobe', 'voiceMode'):
        raise ValueError
    only(b, 'value')
    if not may['avatar']:
        raise Nope(403, "Your PC doesn't let the phone do that.")
    v = b['value']
    if vts():
        if a == 'gesture':
            m, h = next((m for m in moves.menu(True) if m['name'] == v), None), next((h for h in shows() if h['name'] == v), None)
            why = moves.fire({'id': m['id'], 'name': m['name'], 'type': 'ClipLine'}, min(20, m['secs'])) if m else moves.fire(h, 0) if h else 'Your avatar can\'t do that one right now.'
            if why:
                raise Oops(why)
        elif a == 'mood':
            faces = avatar.state()['faces']
            f = next((f for f in faces if f['name'] == v), None)
            if not f and v != 'Neutral':
                raise Oops("Your avatar doesn't have that one right now.")
            if f and f['on'] and not ours(f):
                raise Oops("That one is on already. The phone didn't put it on, so it leaves it alone.")
            again = bool(f and f['on'])   # you pressed the one that's on, so it goes off
            for x in [x for x in faces if ours(x)]:   # one mood at a time
                avatar.express(x['file'], False)
            own.clear()
            if f and not again:
                avatar.express(f['file'], True)
                own.add(f['file'])
        else:
            raise Oops('Only the avatar of pictures can do that.')
    elif a == 'gesture':
        stage.move(names(stage.MOVES)[v])
    elif a == 'wardrobe':
        stage.do({'do': 'wear', 'id': next(o['id'] for o in stage.load()['outfits'] if o['name'] == v)})
    else:
        stage.do({'do': 'voice' if a == 'voiceMode' else a, 'id': names({'mood': stage.MOODS, 'look': stage.LOOKS, 'voiceMode': VOICE}[a])[v]})


def only(b, k=''):
    """Exactly the fields that belong to this button, and a word that isn't too long."""
    if set(b) != {'action', *([k] if k else [])} or k and isinstance(b[k], str) and not 0 < len(b[k]) <= 256:
        raise ValueError


# ---------- FOR phone.py ----------
WAYS = {'/api/toolkit/music': ('music',), '/api/toolkit/avatar': ('avatar', 'weather'), '/api/toolkit/chat': ('chat',), '/api/toolkit/alerts': ('alerts',)}
OFF = "Your PC doesn't share this yet. In DungeonClips, go to Studio, click Phone remote, and tick it there."


def get(path, may):
    if any(may[k] for k in WAYS[path]):
        return music() if path.endswith('music') else body(may) if path.endswith('avatar') else chat() if path.endswith('chat') else events()
    if path.endswith('chat'):
        return {'success': True, 'enabled': False, 'connected': False, 'channel': '', 'message': OFF, 'messages': []}
    if path.endswith('alerts'):
        return {'success': True, 'enabled': False, 'message': OFF, 'events': []}
    raise Nope(403, OFF)


def press(path, b, may):
    if path.endswith(('chat', 'alerts')):
        raise Nope(405, 'That one is only for reading.')
    if not any(may[k] for k in WAYS[path]):
        raise Nope(403, OFF)
    if not isinstance(b.get('action'), str):
        raise ValueError
    try:
        play(b) if path.endswith('music') else act(b, may)
    except StopIteration:
        raise ValueError
