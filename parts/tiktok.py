"""Your TikTok LIVE chat, for the chat window, the phone and the recorder.

TikTok gives other programs no way to read a chat. So this opens the page of your live the way any viewer can, in Edge or Chrome without a window, and reads what that page gets.
It's a guest: no login, no key, no other company in between, and it can't write anything. The video never loads and nothing gets drawn, so it costs about 270 MB of memory and 5% of one processor core.
That browser only runs while you're live on TikTok and something shows your chat. Before that it's one small question a minute: are you live?
What TikTok sends is protobuf. Only the few numbers of it that are used here are written down in here, next to where they're used.
"""
import base64, collections, gzip, json, msvcrt, os, queue, re, subprocess, threading, time, urllib.error, urllib.request
from . import find, store
from .find import Oops

SITE = os.environ.get('CLIPLINE_TIKTOK', 'https://www.tiktok.com')   # only changed when testing
WAIT = float(os.environ.get('CLIPLINE_TIKTOK_WAIT', 60))   # seconds between two looks if you're live
FRESH = 2 * 3600   # a page that's open for hours only gets bigger, so it starts over now and then. It gets the last messages again, so nothing is lost
NAME = re.compile(r'[\w.]{2,24}', re.A)
PICS = re.compile(r'https://[\w.-]+\.(?:tiktokcdn|tiktokcdn-us|tiktokcdn-eu|ibyteimg)\.com/[^\s"\'<>\\]{1,500}')
# What's not needed for the chat: the video, pictures and fonts
SKIP = ['*player-worker*', *(f'*.{x}*' for x in ('flv', 'm3u8', 'mp4', 'webp', 'jpeg', 'jpg', 'png', 'avif', 'image', 'woff2'))]
# This runs before the page does. A browser that can't play video doesn't load any, and a page that's not displayed doesn't get drawn. That's what makes it cheap
LIGHT = """for (const k of ['MediaSource', 'ManagedMediaSource', 'WebKitMediaSource', 'RTCPeerConnection', 'webkitRTCPeerConnection', 'VideoDecoder', 'AudioDecoder', 'WebTransport']) try { delete window[k]; } catch {}
HTMLMediaElement.prototype.play = () => Promise.reject(new DOMException('off', 'NotAllowedError'));
const none = new CSSStyleSheet(); none.replaceSync('html{display:none!important}'); const hide = () => { if (!document.adoptedStyleSheets.includes(none)) document.adoptedStyleSheets = [...document.adoptedStyleSheets, none]; }; hide(); setInterval(hide, 3000);"""
FLAGS = ('--headless=new', '--no-first-run', '--no-default-browser-check', '--mute-audio', '--window-size=320,240', '--disable-gpu', '--disable-software-rasterizer', '--disable-extensions',
         '--disable-component-extensions-with-background-pages', '--disable-background-networking', '--disable-component-update', '--disable-sync', '--disable-default-apps', '--disable-breakpad', '--no-pings',
         '--renderer-process-limit=1', '--disable-features=Translate,MediaRouter,OptimizationHints,msEdgeSidebarV2', '--js-flags=--max-old-space-size=160', '--disk-cache-size=60000000')
# TikTok's own little faces come as words, like [laughcry]
FACES = {'smile': '🙂', 'happy': '😄', 'angry': '😠', 'cry': '😢', 'embarrassed': '😳', 'surprised': '😮', 'wronged': '🥺', 'shout': '😫', 'flushed': '😳', 'yummy': '😋', 'complacent': '😌', 'drool': '🤤', 'scream': '😱', 'weep': '😭',
         'speechless': '😶', 'funnyface': '🤪', 'laughwithtears': '😂', 'wicked': '😈', 'facewithrollingeyes': '🙄', 'sulk': '😒', 'thinking': '🤔', 'lovely': '🥰', 'greedy': '🤑', 'wow': '🤩', 'joyful': '😆', 'hehe': '😁', 'slap': '🤚',
         'tears': '😿', 'stun': '😵', 'cute': '🥹', 'blink': '😉', 'disdain': '😏', 'astonish': '😲', 'rage': '😡', 'cool': '😎', 'excited': '🥳', 'proud': '😤', 'smileface': '😊', 'evil': '👿', 'angel': '😇', 'laugh': '😆', 'pride': '😎',
         'nap': '😴', 'loveface': '😍', 'awkward': '😬', 'shock': '😨', 'laughcry': '😂', 'heart': '❤️', 'rose': '🌹', 'thumb': '👍', 'ok': '👌'}
SAY = {'': '', 'look': 'Looking if you\'re live on TikTok.', 'wait': 'You\'re not live on TikTok right now. The chat comes by itself when you are.', 'dial': 'Connecting to your TikTok chat.', 'on': 'Your TikTok chat is connected.',
       'nobody': 'TikTok knows nobody with that name. Check your TikTok name.', 'quiet': 'You\'re live on TikTok, but it shows no chat. Are comments turned on for this live? It tries again by itself.',
       'busy': 'TikTok doesn\'t answer right now. It tries again by itself.', 'browser': 'This needs Edge or Chrome, and neither is on this PC.'}
log = lambda e: None
now = {'thread': None, 'asked': 0.0, 'name': '', 'is': '', 'page': None}
turn = threading.Condition()
lines, gone, seen, count = collections.deque(maxlen=200), collections.deque(maxlen=200), collections.OrderedDict(), [0]


# ---------- READING WHAT TIKTOK SENDS ----------
def pb(b):
    """A protobuf message as {number: [values]}. A value is a whole number, or bytes that can be a text or another message."""
    i, n, out = 0, len(b), {}

    def whole():
        nonlocal i
        r = s = 0
        while True:
            c = b[i]
            i += 1
            r |= (c & 127) << s
            s += 7
            if c < 128:
                return r
            if s > 70:
                raise ValueError('not a number')
    while i < n:
        k = whole()
        kind = k & 7
        if kind == 0:
            v = whole()
        elif kind in (1, 5):
            v = b[i:i + (8 if kind == 1 else 4)]
            i += len(v)
        elif kind == 2:
            size = whole()
            v = b[i:i + size]
            i += size
        else:
            raise ValueError('not protobuf')
        if i > n:
            raise ValueError('cut off')
        out.setdefault(k >> 3, []).append(v)
    return out


def sub(m, k):
    v = m.get(k, [b''])[0]
    return pb(v) if isinstance(v, bytes) else {}


def num(m, k):
    v = m.get(k, [0])[0]
    return v if isinstance(v, int) else 0


def text(m, k, most=500):
    v = m.get(k, [b''])[0]
    return ''.join(c for c in v.decode('utf-8', 'replace') if c.isprintable()).strip()[:most] if isinstance(v, bytes) else ''


def numbers(m, k):   # a list of numbers comes one by one, or all of them in one piece
    out = []
    for v in m.get(k, []):
        if isinstance(v, int):
            out.append(v)
        else:
            r = s = 0
            for c in v:
                r |= (c & 127) << s
                s += 7
                if c < 128:
                    out.append(r)
                    r = s = 0
    return out


def who(m, k):
    """1 is the number of the account, 3 the name that people see, and 38 the one after the @."""
    u = sub(m, k)
    login = text(u, 38, 40).lower()
    return {'login': login or str(num(u, 1)), 'user': text(u, 3, 60) or login or 'Somebody', 'uid': num(u, 1)}


def badges(m, k):   # 2, 5 and 6: a subscriber, a moderator, and you
    i = sub(m, k)
    return [n for n, on in (('broadcaster', num(i, 6)), ('moderator', num(i, 5)), ('subscriber', num(i, 2))) if on]


def pictures(m):   # an emote: 1 is its name, 2 the picture, and in there 1 is the address
    for x in sub(m, 2).get(1, []):
        u = x.decode('utf-8', 'replace') if isinstance(x, bytes) else ''
        if PICS.fullmatch(u):
            return u
    return ''


def message(kind, b):
    """One thing that happened, as a line for the chat. None if it isn't one."""
    m = pb(b)
    out = {'id': str(num(sub(m, 1), 2) or ''), 'text': ''}   # 1 is about the message, and in there 2 is its number
    if kind == 'WebcastChatMessage':   # 3 the words, 13 the emotes in it, 18 what they are to you
        pics = [[num(e, 1), u] for e in map(pb, (x for x in m.get(13, []) if isinstance(x, bytes))) if (u := pictures(sub(e, 2)))][:20]
        said = text(m, 3)
        if not pics:   # with pictures in it, their places count from the words as they came
            said = re.sub(r'\[(\w{2,24})\]', lambda x: FACES.get(x[1].lower(), x[0]), said)
        return {**out, **who(m, 2), 'text': said, 'badges': badges(m, 18), 'pics': pics} if said or pics else None
    if kind == 'WebcastEmoteChatMessage':   # only an emote: 3 is which, 5 what they are to you
        pics = [[0, u] for e in map(pb, (x for x in m.get(3, []) if isinstance(x, bytes))) if (u := pictures(e))][:20]
        return {**out, **who(m, 2), 'badges': badges(m, 5), 'pics': pics} if pics else None
    if kind == 'WebcastGiftMessage':   # 5 how many, 9 if the row of them is over, 15 the gift. In there 11 is 1 for the ones you can send in a row, 12 is coins and 16 the name
        g, many = sub(m, 15), max(1, num(m, 5))
        if num(g, 11) == 1 and not num(m, 9):
            return None   # more of them are coming, and the last one says how many it were
        coins, name = num(g, 12) * many, text(g, 16, 60) or 'a gift'
        return {**out, **who(m, 7), 'news': 'gift', 'what': f"sent {f'{many}x ' if many > 1 else ''}{name}" + (f" ({coins:,} coin{'' if coins == 1 else 's'})" if coins else '')}
    if kind == 'WebcastSocialMessage':   # 4 is 1 for a new follower, and 3 when somebody shares your live
        return {**out, **who(m, 2), 'news': 'follow', 'what': 'follows you now'} if num(m, 4) == 1 else None
    if kind == 'WebcastSubNotifyMessage':   # 4 is for how many months
        n = num(m, 4)
        return {**out, **who(m, 2), 'news': 'sub', 'what': f'subscribed, for {n} months now' if n > 1 else 'subscribed'}
    return None


def add(x):
    if not x or x['id'] and x['id'] in seen:
        return
    if x['id']:
        seen[x['id']] = 1
        if len(seen) > 2000:
            seen.popitem(last=False)
    with turn:
        count[0] += 1
        lines.append({**x, 'n': count[0], 't': time.time()})
        turn.notify_all()


def away(ids=(), people=()):   # a mod took these messages away, or everything from these people
    ids, people = {str(i) for i in ids}, set(people)
    with turn:
        for x in [x for x in lines if x['id'] in ids or x.get('uid') in people]:
            lines.remove(x)
            count[0] += 1
            gone.append({'n': count[0], 'id': x['id']})
        turn.notify_all()


def took(data):
    """One packet for the page. 7 says what it is and 8 is what's in it. In there every 1 is a message, with its kind in 1 and the rest in 2. Gives True when your live is over."""
    f = pb(data)
    if f.get(7) != [b'msg']:
        return False
    b, over = f.get(8, [b''])[0], False
    for v in pb(gzip.decompress(b) if b[:2] == b'\x1f\x8b' else b).get(1, []):
        try:
            m = pb(v)
            kind, inside = text(m, 1), m.get(2, [b''])[0]
            if kind == 'WebcastControlMessage':
                over = over or num(pb(inside), 2) in (3, 4)   # it ended, or TikTok ended it
            elif kind == 'WebcastImDeleteMessage':
                d = pb(inside)
                away(numbers(d, 2), numbers(d, 3))
            else:
                add(message(kind, inside))
        except (ValueError, IndexError, TypeError, AttributeError):
            pass   # one that looks different than it did. The others still count
    return over


# ---------- THE PAGE ----------
class Page:
    """A browser without a window, with one page in it. It's steered through a pipe, so no other program can get at it, and it ends by itself when DungeonClips does."""

    def __init__(self, address, came):
        exe = find.browser()
        if not exe:
            raise Oops(SAY['browser'])
        self.came, self.n, self.answers, self.lock, self.up = came, 0, {}, threading.Lock(), True
        a, self.w = os.pipe()   # what we say
        self.r, b = os.pipe()   # what it says
        theirs = [msvcrt.get_osfhandle(a), msvcrt.get_osfhandle(b)]
        for h in theirs:
            os.set_handle_inheritable(h, True)
        try:
            self.p = subprocess.Popen([exe, *FLAGS, f"--user-data-dir={os.path.join(store.SAVES, 'tiktok page')}", '--remote-debugging-pipe', f'--remote-debugging-io-pipes={theirs[0]},{theirs[1]}', 'about:blank'],
                                      startupinfo=subprocess.STARTUPINFO(lpAttributeList={'handle_list': theirs}), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except BaseException:
            os.close(self.w)
            os.close(self.r)
            raise
        finally:
            os.close(a)
            os.close(b)
        try:
            find.together(self.p)
        except (OSError, AttributeError):   # then the pipe is what ends it
            pass
        threading.Thread(target=self.listen, daemon=True).start()
        try:
            tab = next(t for t in self.ask('Target.getTargets')['targetInfos'] if t['type'] == 'page')
            self.session = self.ask('Target.attachToTarget', targetId=tab['targetId'], flatten=True)['sessionId']
            self.ask('Browser.setDownloadBehavior', behavior='deny')
            self.tell('Network.enable', maxTotalBufferSize=2_000_000, maxResourceBufferSize=1_000_000)
            self.tell('Network.setBlockedURLs', urls=SKIP)
            self.tell('Page.enable')
            self.tell('Page.addScriptToEvaluateOnNewDocument', source=LIGHT)
            self.tell('Page.navigate', url=address)
        except BaseException:
            self.end()
            raise

    def listen(self):
        rest = b''
        try:
            while got := os.read(self.r, 1 << 16):
                *whole, rest = (rest + got).split(b'\0')
                for x in whole:
                    d = json.loads(x)
                    if 'id' in d:
                        q = self.answers.pop(d['id'], None)
                        if q:
                            q.put(d)
                    else:
                        self.came(d['method'], d.get('params') or {})
        except (OSError, ValueError):
            pass
        except Exception as e:
            log(e)
        self.up = False
        for q in list(self.answers.values()):
            q.put({'error': 'it closed'})

    def ask(self, what, session=None, **k):
        with self.lock:
            self.n += 1
            q = self.answers[self.n] = queue.Queue()
            os.write(self.w, json.dumps({'id': self.n, 'method': what, 'params': k, **({'sessionId': session} if session else {})}).encode() + b'\0')
        try:
            d = q.get(timeout=30)
        except queue.Empty:
            raise OSError('The browser doesn\'t answer.')
        if 'error' in d:
            raise OSError(f"{what}: {d['error']}")
        return d['result']

    def tell(self, what, **k):
        return self.ask(what, self.session, **k)

    def end(self):
        if self.w is not None:
            w, self.w = self.w, None
            try:
                os.write(w, b'{"id":0,"method":"Browser.close"}\0')
            except OSError:
                pass
            try:
                self.p.wait(5)
            except subprocess.TimeoutExpired:
                find.end(self.p)
            os.close(w)
            for _ in range(20):   # its last words
                if not self.up:
                    break
                time.sleep(.05)
            os.close(self.r)


def live(name):
    """If they're live right now, from the public page. True, False, or None when nobody has that name."""
    q = urllib.request.Request(f'{SITE}/@{name}/live', headers={'User-Agent': 'DungeonClips', 'Accept-Encoding': 'gzip', 'Accept-Language': 'en'})
    with urllib.request.urlopen(q, timeout=20) as r:
        b = r.read(8 << 20)
    m = re.search(r'<script id="SIGI_STATE"[^>]*>(.*?)</script>', (gzip.decompress(b) if b[:2] == b'\x1f\x8b' else b).decode('utf-8', 'replace'), re.S)
    if not m:
        raise ValueError('TikTok sent a page without the usual things in it')
    u = ((json.loads(m[1]).get('LiveRoom') or {}).get('liveRoomUserInfo') or {}).get('user') or {}
    return u.get('status') == 2 if u.get('id') or u.get('uniqueId') else None


# ---------- FOLLOWING IT ----------
def name():
    return store.settings()['tiktok'].lower()


def wanted(n):
    return time.time() - now['asked'] < 45 and name() == n


def be(what):
    if now['is'] != what:
        with turn:
            now['is'] = what
            count[0] += 1
            turn.notify_all()


def rest(n, secs):
    end = time.time() + secs
    while time.time() < end and wanted(n):
        time.sleep(.5)


def follow(n):
    """Has the page open for as long as your live goes on."""
    socks, at = set(), {'heard': 0.0, 'over': False}

    def came(what, p):
        if what == 'Network.webSocketCreated' and '/webcast/im/' in p['url']:
            socks.add(p['requestId'])
        elif what == 'Network.webSocketFrameReceived' and p['requestId'] in socks:
            at['heard'] = time.time()
            if p['response'].get('opcode') == 2:
                try:
                    if took(base64.b64decode(p['response']['payloadData'])):
                        at['over'] = True
                except (ValueError, IndexError, OSError, EOFError):
                    pass
            if now['is'] != 'on' and now['page'] is page:
                be('on')
    be('dial')
    page, start = None, time.time()
    try:
        page = now['page'] = Page(f'{SITE}/@{n}/live', came)
        while wanted(n) and page.up and not at['over'] and time.time() - start < FRESH:
            time.sleep(.5)
            if time.time() - (at['heard'] or start) > (75 if at['heard'] else 45):   # it says something every ten seconds or so
                if not at['heard']:
                    be('quiet')
                return bool(at['heard'])
        return True
    finally:
        now['page'] = None
        if page:
            page.end()


def run():
    bad = 0
    try:
        while time.time() - now['asked'] < 45 and (n := name()):
            if now['name'] != n:
                with turn:
                    now['name'] = n
                    gone.extend({'n': count[0] + 1, 'id': x['id']} for x in lines)
                    lines.clear()
                    seen.clear()
                    count[0] += 1
            try:
                if not NAME.fullmatch(n):
                    is_live = None
                else:
                    if now['is'] not in ('wait', 'on', 'quiet', 'busy'):
                        be('look')
                    is_live = live(n)
                bad = 0
                if is_live:
                    if not follow(n):
                        rest(n, WAIT)   # it has no chat. Comments can be off
                    else:
                        rest(n, min(3, WAIT))
                else:
                    be('nobody' if is_live is None else 'wait')
                    rest(n, WAIT)
            except Oops:
                be('browser')
                rest(n, 600)
            except urllib.error.HTTPError as e:
                bad += 1
                be('nobody' if e.code == 404 else 'busy')
                rest(n, WAIT * min(5, 1 + bad))   # it says no more often when you ask too much
            except (OSError, ValueError) as e:
                bad += 1
                if bad == 3:
                    log(e)
                be('busy')
                rest(n, WAIT * min(5, bad))
    except Exception as e:
        log(e)
    finally:
        be('')
        with turn:
            now['thread'] = None


def want():
    """Somebody looks at your chat. It follows it until 45 seconds after the last time."""
    if not name():
        return False
    with turn:
        now['asked'] = time.time()
        if not now['thread']:
            now['thread'] = threading.Thread(target=run, daemon=True, name='tiktok')
            now['thread'].start()
    return True


def state():
    return {'name': name(), 'is': now['is'] if name() else '', 'say': SAY[now['is']] if name() else ''}


def after(n, secs=20):
    """What's new since number n. It waits until there is something, or for 20 seconds. The first time (-1) gives the last 30 messages."""
    on = want()
    with turn:
        if on and 0 <= n <= count[0]:
            turn.wait_for(lambda: count[0] != n or not name(), secs)
        first = not 0 <= n <= count[0]   # it's new here, or DungeonClips started again
        new = [x for x in lines if first or x['n'] > n]
        return {'n': count[0], 'first': first, 'new': [{k: v for k, v in x.items() if k not in ('n', 'uid')} for x in (new[-30:] if first else new)], 'gone': [] if first else [x['id'] for x in gone if x['n'] > n], **state()}


def clean(v):
    """What somebody types as their TikTok name, or pastes as a link."""
    return re.sub(r'^.*tiktok\.com/', '', str(v or '').strip()).strip('/@ ').split('/')[0].split('?')[0].lower()[:24]


def guess():
    """The TikTok that you post to through Buffer, for the button that fills in your name."""
    n = next((clean(c.get('name')) for c in store.settings()['channels'] if c.get('site') == 'tiktok'), '')
    return n if NAME.fullmatch(n) else ''
