"""Puts clips on your YouTube channel without Buffer in between. YouTube holds a scheduled video itself, so it still goes out when this PC is off.

Google wants every program that uploads to have a project of its own. You make that one time, and log in with your own channel.
In a clip's list of posts these have the channel ID below, and their number starts with yt: so they never get mixed up with the ones in Buffer.
"""
import base64, contextlib, ctypes, datetime, hashlib, http.client, http.server, json, os, re, secrets, threading, time, urllib.error, urllib.parse, urllib.request, webbrowser
from ctypes import wintypes
from . import store
from .find import Oops
from .post import Unsure, clean, words_for

AUTH = os.environ.get('CLIPLINE_GOOGLE_AUTH', 'https://accounts.google.com/o/oauth2/v2/auth')   # these are only changed when testing
LOGIN = os.environ.get('CLIPLINE_GOOGLE_LOGIN', 'https://oauth2.googleapis.com')
API = os.environ.get('CLIPLINE_GOOGLE', 'https://www.googleapis.com')
OBS = os.environ.get('CLIPLINE_OBSEXE', 'obs64.exe')
MAY = 'https://www.googleapis.com/auth/youtube'   # to upload, and to look at and change what's scheduled
ID, KEY = store.TUBE, 'google.key'
PART = 8 * 1024 * 1024   # has to be a multiple of 256 KB
now = {'login': None, 'why': ''}
lock, sending = threading.RLock(), threading.Lock()   # one upload at a time, so two clips can't get the same open time
hurry = set()   # clips that don't wait for OBS anymore


class Lost(Exception):
    """No answer, so it could have worked or not."""


# ---------- THE LOGIN ----------
def keys():
    try:
        k = json.loads(store.open_up(KEY))
        return k if isinstance(k, dict) else {}
    except ValueError:
        return {}


def on():
    return bool(keys().get('refresh'))


def state():
    """What the page may know. The login itself never goes there."""
    s, c = store.settings(), place()
    return {'on': bool(c and not c['off']), 'name': c['name'] if c else '', 'client': bool(keys().get('client')), 'waiting': bool(now['login']), 'why': now['why'], 'at': ', '.join(s['tubeat']), 'wait': s['tubewait']}


def place():
    return next((c for c in store.settings()['channels'] if c['id'] == ID), None)


def web(method, url, data=None, head=None, wait=60):
    """Gives back the number it answers with, the headers and what it says."""
    r = urllib.request.Request(url, data=data, method=method, headers={'User-Agent': 'ClipLine/1.0', **(head or {})})
    try:
        with urllib.request.urlopen(r, timeout=wait) as x:
            return x.status, {k.lower(): v for k, v in x.headers.items()}, x.read()
    except urllib.error.HTTPError as e:
        try:
            raw = e.read()
        except (OSError, http.client.HTTPException):
            raw = b''
        return e.code, {k.lower(): v for k, v in e.headers.items()}, raw
    except (OSError, http.client.HTTPException) as e:
        raise Lost(type(e).__name__)


def form(what, **q):
    st, _, raw = web('POST', LOGIN + what, urllib.parse.urlencode(q).encode(), wait=20)
    try:
        d = json.loads(raw)
    except ValueError:
        d = {}
    return st, d if isinstance(d, dict) else {}


def off(why):
    """The login doesn't work anymore. Your project's ID stays, so you only have to log in again."""
    with lock:
        k = keys()
        store.lock_up(KEY, json.dumps({x: k[x] for x in ('client', 'secret') if k.get(x)}))
        now['why'] = why
        store.save_settings(channels=[{**c, 'off': True} if c['id'] == ID else c for c in store.settings()['channels']])


def access(old=None):
    """A pass that works for an hour. old is one that YouTube just refused."""
    with lock:
        k = keys()
        if not k.get('refresh'):
            raise Oops(now['why'] or 'Log in with YouTube first. That is in Settings.')
        if k.get('access') and k['access'] != old and k.get('until', 0) > time.time() + 120:
            return k['access']
        st, d = form('/token', client_id=k['client'], client_secret=k['secret'], refresh_token=k['refresh'], grant_type='refresh_token')
        if st == 200 and d.get('access_token'):
            k.update(access=d['access_token'], until=time.time() + int(d.get('expires_in') or 3600), refresh=d.get('refresh_token') or k['refresh'])
            store.lock_up(KEY, json.dumps(k))
            return k['access']
        if d.get('error') in ('invalid_grant', 'invalid_client', 'unauthorized_client'):
            off('Your YouTube login ran out. Log in again in Settings. If that happens every week, your Google project is still in Testing: open its Audience page and press Publish app.')
            raise Oops(now['why'])
        raise Oops("Google didn't answer right. Try it again in a bit.")


def human(code, reason, said):
    if reason in ('quotaExceeded', 'dailyLimitExceeded'):
        return "YouTube's limit for today is used up. It starts over at midnight Pacific time."
    if reason == 'uploadLimitExceeded':
        return "YouTube says that your channel can't upload more videos for now. Try it again tomorrow."
    if reason in ('rateLimitExceeded', 'userRateLimitExceeded') or code == 429:
        return 'That was too much at once for YouTube. Wait a minute and try it again.'
    if reason == 'accessNotConfigured' or 'has not been used in project' in said:
        return 'YouTube uploads are not turned on in your Google project yet. Open the YouTube Data API page from Settings, press Enable, and wait a few minutes.'
    if reason == 'youtubeSignupRequired':
        return "That Google account doesn't have a YouTube channel. Disconnect in Settings, and log in with the one that does."
    if reason in ('insufficientPermissions', 'ACCESS_TOKEN_SCOPE_INSUFFICIENT'):
        return "The login isn't allowed to do that. Log in again in Settings, and leave the box for YouTube ticked."
    if code == 404:
        return "That video isn't on YouTube anymore."
    if code >= 500:
        return 'YouTube has a problem right now. Try it again in a bit.'
    return f"YouTube said no: {said[:250] or code}"


def no(st, raw):
    try:
        e = json.loads(raw)['error']
        why = (e.get('errors') or [{}])[0].get('reason') or ''
        return human(st, why, re.sub(r'<[^>]+>', '', str(e.get('message') or '')))
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        return human(st, '', '')


def call(method, what, q, body=None):
    data, pas = None if body is None else json.dumps(body).encode(), access()
    for last in (False, True):
        st, _, raw = web(method, f'{API}/youtube/v3/{what}?{urllib.parse.urlencode(q)}', data, {'Authorization': 'Bearer ' + pas, **({'Content-Type': 'application/json; charset=UTF-8'} if data else {})})
        if st == 401 and not last:
            pas = access(pas)
            continue
        if st >= 300:
            raise Oops(no(st, raw))
        try:
            return json.loads(raw) if raw else {}
        except ValueError:
            raise Lost('strange answer')


def calm(fn, *a):
    """For things that can be asked again without harm."""
    try:
        return fn(*a)
    except Lost:
        raise Oops("I couldn't reach YouTube. Is your internet working?")


DONE = '<!doctype html><meta charset="utf-8"><title>DungeonClips</title><body style="font:18px system-ui;background:#17121f;color:#eee;display:grid;place-items:center;height:90vh"><p>{}</p>'


def login(client, secret):
    """Opens Google's own page, where you log in and say yes. Google then sends your browser to a little address on this PC, and that's how the answer gets here. Your password never does."""
    k = keys()
    client, secret = str(client or '').strip() or k.get('client', ''), str(secret or '').strip() or k.get('secret', '')
    if not re.fullmatch(r'[\w.-]{10,200}\.apps\.googleusercontent\.com', client):
        raise Oops("That doesn't look like a Client ID. It ends in .apps.googleusercontent.com")
    if not re.fullmatch(r'[\x21-\x7e]{10,200}', secret):
        raise Oops("That doesn't look like a Client secret. It's on the same page as the Client ID.")
    cancel()
    mine = {'state': secrets.token_urlsafe(24), 'proof': secrets.token_urlsafe(60), 'got': None}

    class Back(http.server.BaseHTTPRequestHandler):
        timeout = 10

        def do_GET(self):
            q = {a: b[0] for a, b in urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).items()}
            ok = secrets.compare_digest(q.get('state', '').encode(), mine['state'].encode()) and bool(q.get('code') or q.get('error'))   # anything else on this PC can knock here too
            out = DONE.format('All done here. You can close this and go back to DungeonClips.' if ok and q.get('code') else 'Nothing was connected. You can close this and go back to DungeonClips.').encode()
            self.send_response(200 if ok else 400)
            for a, b in (('Content-Type', 'text/html; charset=utf-8'), ('Content-Length', str(len(out))), ('Connection', 'close')):
                self.send_header(a, b)
            self.end_headers()
            self.wfile.write(out)
            if ok and not mine['got']:
                mine['got'] = q

        def log_message(self, *a):
            pass
    srv = http.server.HTTPServer(('127.0.0.1', 0), Back)
    srv.timeout = 1
    mine['back'] = f'http://127.0.0.1:{srv.server_port}'
    dare = base64.urlsafe_b64encode(hashlib.sha256(mine['proof'].encode()).digest()).rstrip(b'=').decode()
    mine['url'] = AUTH + '?' + urllib.parse.urlencode({'client_id': client, 'redirect_uri': mine['back'], 'response_type': 'code', 'scope': MAY, 'state': mine['state'], 'code_challenge': dare, 'code_challenge_method': 'S256', 'access_type': 'offline', 'prompt': 'consent'})
    now.update(login=mine, why='')
    threading.Thread(target=wait_for, args=(mine, srv, client, secret), daemon=True).start()
    show(mine)


def show(mine):
    if 'CLIPLINE_GOOGLE_AUTH' in os.environ:   # a test looks here instead of in a browser
        print('LOGIN PAGE', mine['url'], flush=True)
    else:
        webbrowser.open(mine['url'])


def cancel():
    now['login'] = None


def wait_for(mine, srv, client, secret):
    why = ''
    try:
        with srv:
            end = time.time() + 900
            while now['login'] is mine and not mine['got'] and time.time() < end:
                srv.handle_request()
        if now['login'] is not mine:
            return
        got = mine['got']
        if not got:
            raise Oops('That took too long. Press the button to start again.')
        if not got.get('code'):
            raise Oops('You said no on the page from Google, so nothing was connected.')
        st, d = form('/token', client_id=client, client_secret=secret, code=got['code'], code_verifier=mine['proof'], redirect_uri=mine['back'], grant_type='authorization_code')
        if st != 200 or not d.get('access_token') or not d.get('refresh_token'):
            raise Oops('Google said that the Client ID or the secret is wrong. Copy both again.' if d.get('error') in ('invalid_client', 'unauthorized_client') else "Google didn't finish the login. Press the button to try again.")
        if MAY not in str(d.get('scope', MAY)).split():
            raise Oops('The box for YouTube was not ticked on the page from Google. Log in again and tick it.')
        with lock:
            was = store.open_up(KEY)
            store.lock_up(KEY, json.dumps({'client': client, 'secret': secret, 'access': d['access_token'], 'until': time.time() + int(d.get('expires_in') or 3600), 'refresh': d['refresh_token']}))
            try:
                me = call('GET', 'channels', {'part': 'snippet,contentDetails', 'mine': 'true'}).get('items') or []
                if not me:
                    raise Oops(human(0, 'youtubeSignupRequired', ''))
                put_in(me[0])
            except BaseException:   # it isn't any use without a channel, so what was there comes back. The ID and the secret stay for the next try
                old = json.loads(was) if was else {}
                store.lock_up(KEY, was if old.get('refresh') else json.dumps({'client': client, 'secret': secret}))
                raise
    except Lost:
        why = "I couldn't reach Google. Is your internet working? Then press the button again."
    except Oops as e:
        why = str(e)
    except Exception as e:
        print('google login:', type(e).__name__)   # without the message, because that could have the login in it
        why = "The login didn't work. Try it again."
    finally:
        if now['login'] is mine:
            now.update(login=None, why=why)


def put_in(me):
    """Your channel becomes one of the places you can post to. It takes over from the YouTube in Buffer, so a clip never goes there twice."""
    s = store.settings()
    c = {'id': ID, 'site': 'youtube', 'name': str(me['snippet']['title']), 'type': 'channel', 'off': False, 'remind': False, 'page': me['id'], 'uploads': me['contentDetails']['relatedPlaylists']['uploads']}
    new = not any(x['id'] == ID and x.get('page') == c['page'] for x in s['channels'])
    tubes = {x['id'] for x in s['channels'] if x['site'] == 'youtube'}
    store.save_settings(channels=[x for x in s['channels'] if x['id'] != ID] + [c], use=[i for i in s['use'] if i not in tubes] + [ID] if new else s['use'])


def logout():
    cancel()
    now['why'] = ''
    with lock:
        k, s = keys(), store.settings()
        store.lock_up(KEY, '')
        store.save_settings(channels=[c for c in s['channels'] if c['id'] != ID], use=[i for i in s['use'] if i != ID])
    if k.get('refresh'):   # so nobody can use the old login
        with contextlib.suppress(Lost):
            form('/revoke', token=k['refresh'])


# ---------- WHAT IS ON YOUTUBE ----------
when = lambda x: datetime.datetime.fromisoformat(str(x).replace('Z', '+00:00'))
stamp = lambda d: d.astimezone(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')
utc = lambda: datetime.datetime.now(datetime.timezone.utc)
FAIL = {'length': 'the video is too long', 'duplicate': 'it says the same video is already there', 'copyright': 'of copyright', 'claim': 'of a copyright claim', 'inappropriate': 'it thinks the video is not appropriate', 'termsOfUse': 'of its rules', 'codec': "it can't read the video", 'conversion': "it couldn't work on the video", 'invalidFile': "it can't read the file", 'emptyFile': 'the file was empty', 'uploadAborted': 'the upload stopped halfway'}


def ours():
    """The posts that DungeonClips put on YouTube itself: number, VOD, clip and post."""
    return [(p['post'][3:], v['id'], c['id'], p) for v in store.vods() for c in v['clips'] for p in c['posts'] if p.get('channel') == ID and str(p.get('post')).startswith('yt:')]


def plan():
    """What is scheduled on YouTube, and what DungeonClips put there. Videos that went there through Buffer are in Buffer's own list. It also gives our own list the times that you changed over there."""
    if not on():
        return {'tube': None, 'tubewhy': now['why']}
    try:
        return {'tube': rows(), 'tubewhy': ''}
    except (Oops, Lost) as e:
        return {'tube': None, 'tubewhy': str(e) if isinstance(e, Oops) else "YouTube didn't answer"}


def rows():
    mine = {n: (vid, cid, p) for n, vid, cid, p in ours() if not p.get('test')}
    try:
        ids = [x['contentDetails']['videoId'] for x in call('GET', 'playlistItems', {'part': 'contentDetails', 'playlistId': place()['uploads'], 'maxResults': 50}).get('items', [])]
    except Oops as e:
        if "isn't on YouTube" not in str(e):   # a channel without videos doesn't have that list yet
            raise
        ids = []
    late = sorted((n for n in mine if n not in ids), key=lambda n: mine[n][2].get('when') or '', reverse=True)[:50]
    got, out, hushed = {}, [], set(store.settings()['hushed'])
    asked = ids + late
    for i in range(0, len(asked), 50):
        for v in call('GET', 'videos', {'part': 'snippet,status', 'id': ','.join(asked[i:i + 50]), 'maxResults': 50}).get('items', []):
            got[v['id']] = v
    for n, v in got.items():
        t, p = v['status'], mine.get(n, (0, 0, {}))[2]
        bad, due = t.get('uploadStatus') in ('failed', 'rejected'), t.get('publishAt') if t.get('privacyStatus') == 'private' else None
        if not (bad or due or n in mine and t.get('privacyStatus') != 'private'):
            continue
        at = due or bad and p.get('due') or v['snippet'].get('publishedAt')
        kind, why = 'error' if bad else 'scheduled' if due else 'sent', t.get('rejectionReason') or t.get('failureReason') or ''
        mark = f'yt:{n} {at}'
        out.append({'id': 'yt:' + n, 'state': kind, 'mark': mark, 'hush': bad and mark in hushed, 'at': at, 'site': 'youtube', 'text': v['snippet'].get('title') or '',
                    'link': f'https://www.youtube.com/shorts/{n}' if kind == 'sent' else f'https://studio.youtube.com/video/{n}/edit', 'say': f"YouTube didn't take it, because {FAIL.get(why, 'something is wrong with it')}." if bad else ''})
    for n, (vid, cid, p) in mine.items():   # you can change these on YouTube too
        if n not in asked or p['state'] != 'sent' or not p.get('due') or when(p['due']) < utc() - datetime.timedelta(minutes=10):
            continue
        t = got.get(n, {}).get('status')
        if t and t.get('privacyStatus') == 'private' and t.get('publishAt'):
            if abs((when(t['publishAt']) - when(p['due'])).total_seconds()) > 1:
                note(vid, cid, due=t['publishAt'])
        elif when(p['due']) > utc() and datetime.datetime.fromisoformat(p['when']) < datetime.datetime.now() - datetime.timedelta(minutes=10):   # a new one can take a moment to show up
            if not t:
                note(vid, cid, state='no', due=None, say="It isn't on YouTube anymore, so it won't go out.")
            elif t.get('privacyStatus') == 'private':
                note(vid, cid, state='no', due=None, say='It has no time on YouTube anymore. The video is still there, as private.')
            else:
                note(vid, cid, due=got[n]['snippet'].get('publishedAt') or stamp(utc()))
    return out


def note(vid, cid, **new):
    store.change(vid, lambda v: [p.update(new) for p in store.clip_of(v, cid)['posts'] if p.get('channel') == ID])


def one(id_):
    v = (calm(call, 'GET', 'videos', {'part': 'snippet,status', 'id': id_[3:]}).get('items') or [None])[0]
    if not v:
        raise Oops("That video isn't on YouTube anymore. Press Refresh.")
    if v['status'].get('privacyStatus') != 'private' or not v['status'].get('publishAt'):
        raise Oops("That video isn't waiting anymore, so it can't be changed here. Press Refresh to see what happened to it.")
    return v


def peek(id_):
    """The same as post.peek, for a video that waits on YouTube."""
    v = one(id_)
    return {'id': id_, 'status': 'scheduled', 'dueAt': v['status']['publishAt'], 'text': v['snippet'].get('description') or '', 'channelService': 'youtube', 'metadata': {'title': v['snippet']['title']}, 'direct': True}


def put(v, part):
    """YouTube empties everything that isn't sent along with a change, so all that was there goes back too."""
    keep = {'snippet': ('title', 'description', 'tags', 'categoryId', 'defaultLanguage', 'defaultAudioLanguage'), 'status': ('privacyStatus', 'publishAt', 'license', 'embeddable', 'publicStatsViewable', 'selfDeclaredMadeForKids')}
    return calm(call, 'PUT', 'videos', {'part': ','.join(part)}, {'id': v['id'], **{p: {k: v[p][k] for k in keep[p] if v[p].get(k) is not None} for p in part}})


def edit(id_, text, title, due):
    v, part, same = one(id_), [], lambda a, b: (a or '').replace('\r\n', '\n').strip() == (b or '').replace('\r\n', '\n').strip()
    s, t = v['snippet'], v['status']
    if not same(title, s['title']):
        s['title'], part = clean(title).strip()[:100], ['snippet']
        if not s['title']:
            raise Oops('A YouTube video needs a title.')
    if not same(text, s.get('description')):
        s['description'], part = clean(text).strip()[:2100], ['snippet']
    if due and abs((when(due) - when(t['publishAt'])).total_seconds()) >= 60:
        if when(due) < utc() + datetime.timedelta(minutes=5):
            raise Oops('Pick a time that is at least 5 minutes from now.')
        t['publishAt'], part = due, part + ['status']
    if not part:
        return {'same': True}
    put(v, part)
    return {'due': t['publishAt']}


def unplan(id_):
    """Takes the time off. The video stays on YouTube as private, so nothing gets lost."""
    v = one(id_)
    v['status'].pop('publishAt')
    put(v, ['status'])
    t = (calm(call, 'GET', 'videos', {'part': 'status', 'id': v['id']}).get('items') or [{'status': {}}])[0]['status']
    if t.get('publishAt') or t.get('privacyStatus') == 'public':
        raise Oops("YouTube still has a time for it. Take it off in YouTube Studio.")
    for n, vid, cid, p in ours():
        if n == v['id']:
            note(vid, cid, state='no', due=None, say='You took it off the schedule. The video is still on YouTube, as private.')


# ---------- POSTING ----------
class Entry(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('a', wintypes.DWORD), ('pid', wintypes.DWORD), ('b', ctypes.c_size_t), ('c', wintypes.DWORD), ('d', wintypes.DWORD), ('e', wintypes.DWORD), ('f', wintypes.LONG), ('g', wintypes.DWORD), ('name', wintypes.WCHAR * 260)]


def obs():
    """If OBS is open. It only reads the names in Windows' own list of programs."""
    k = ctypes.WinDLL('kernel32')
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    h = k.CreateToolhelp32Snapshot(2, 0)
    if h in (None, wintypes.HANDLE(-1).value):
        return False
    try:
        e = Entry(size=ctypes.sizeof(Entry))
        ok = k.Process32FirstW(h, ctypes.byref(e))
        while ok:
            if e.name.lower() == OBS.lower():
                return True
            ok = k.Process32NextW(h, ctypes.byref(e))
        return False
    finally:
        k.CloseHandle(h)


def times(text):
    """The times of day in Settings, like 5 PM, 20:30."""
    out = []
    for x in re.split(r'[,;\n]+', str(text)):
        x = x.strip()
        if not x:
            continue
        m = re.fullmatch(r'(\d{1,2})(?:[:.](\d\d))?\s*([ap])?\.?(?:m\.?)?', x, re.I)
        h, mi = (int(m[1]), int(m[2] or 0)) if m else (99, 0)
        if m and m[3]:
            h = h % 12 + 12 * (m[3].lower() == 'p') if 1 <= h <= 12 else 99
        if h > 23 or mi > 59:
            raise Oops(f"I don't get the time \"{x[:20]}\". Write it like 5 PM or 17:30, with commas in between.")
        out.append(f'{h:02}:{mi:02}')
    if not out:
        raise Oops('It needs at least one time, like 5 PM.')
    return sorted(set(out))[:12]


def next_open():
    """The first of your times that has nothing on YouTube yet."""
    taken = [when(r['at']) for r in rows() if r['state'] == 'scheduled'] + [when(p['due']) for *_, p in ours() if p['state'] == 'sent' and p.get('due')]
    day = datetime.datetime.now()
    for i in range(400):
        for t in store.settings()['tubeat']:
            at = datetime.datetime.combine((day + datetime.timedelta(days=i)).date(), datetime.time.fromisoformat(t)).astimezone()
            if at > utc() + datetime.timedelta(minutes=15) and not any(abs((at - x).total_seconds()) < 1800 for x in taken):
                return stamp(at)
    raise Oops('All your times are full for more than a year.')


def upload(path, about, tell):
    """Sends the video in parts. When the internet drops, it asks YouTube how much is there and goes on from that. Before the last part is in there is no video yet, so stopping there does no harm."""
    size = os.path.getsize(path)
    body = json.dumps(about).encode()
    head = {'Content-Type': 'application/json; charset=UTF-8', 'X-Upload-Content-Length': str(size), 'X-Upload-Content-Type': 'video/mp4'}
    pas = access()
    for last in (False, True):
        st, h, raw = calm(web, 'POST', f'{API}/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status', body, {**head, 'Authorization': 'Bearer ' + pas})
        if st != 401:
            break
        pas = access(pas)
    if st >= 300:
        raise Oops(no(st, raw))
    url = urllib.parse.urljoin(API, h.get('location', ''))
    if urllib.parse.urlsplit(url)[:2] != urllib.parse.urlsplit(API)[:2] or not h.get('location'):
        raise Oops('YouTube sent a strange upload address, so I stopped.')
    at, tries, ask, end = 0, 0, False, False   # end is when all of it was sent one time, so there could be a video
    with open(path, 'rb') as f:
        while True:
            tell(f'Uploading to YouTube, {at * 100 // size}%')
            try:
                pas = access(pas if st == 401 else None)   # a long upload can take longer than the hour that one lasts
                if ask:
                    st, h, raw = web('PUT', url, b'', {'Authorization': 'Bearer ' + pas, 'Content-Range': f'bytes */{size}'})
                else:
                    f.seek(at)
                    data = f.read(PART)
                    end = end or at + len(data) >= size
                    st, h, raw = web('PUT', url, data, {'Authorization': 'Bearer ' + pas, 'Content-Type': 'video/mp4', 'Content-Range': f'bytes {at}-{at + len(data) - 1}/{size}'}, 600)
            except (Lost, Oops) as e:
                st, raw = 599, b''
                if isinstance(e, Oops) and not on():
                    if end:
                        raise Unsure(str(e).rstrip('.'))
                    raise
            if st in (200, 201):
                try:
                    v = json.loads(raw)
                    v['id'], v['status']
                    return v
                except (ValueError, KeyError, TypeError):
                    raise Unsure("YouTube's answer didn't make sense")
            if st == 308:
                m = re.fullmatch(r'(?:bytes=)?0-(\d+)', h.get('range', ''))
                new = int(m[1]) + 1 if m else 0
                tries, at, ask, end = 0 if new > at else tries + 1, new, False, False   # it isn't complete, so there's no video yet
            elif st >= 500 or st in (401, 408, 429):
                tries, ask = tries + 1, True
            elif end and st in (404, 410):   # the address is used up, and maybe that's because it worked
                raise Unsure('YouTube lost track of the upload')
            else:
                raise Oops(no(st, raw) if st not in (404, 410) else 'YouTube stopped the upload. Nothing was posted, so you can try again.')
            if tries > 7:
                if end:
                    raise Unsure("YouTube didn't answer at the end of the upload")
                raise Oops('The internet kept dropping during the upload. Nothing was posted, so you can try again.')
            if tries:
                time.sleep(min(30, 2 ** tries) if 'CLIPLINE_GOOGLE' not in os.environ else .05)


def send(vid, cid, path, mode, due, who, tell):
    """mode is the same as in post.send. who is public, unlisted or private, and only counts when it goes out right now. Saves what happened."""
    clip, s = store.clip_of(store.load(vid), cid), store.settings()
    if any(p['site'] == 'youtube' and p['state'] in ('sent', 'unsure') and not p.get('test') for p in clip['posts']):
        raise Oops('This clip was already sent to YouTube.')
    test = mode == 'shareNow' and who in ('unlisted', 'private')

    def keep(p):
        p = {**p, 'channel': ID, 'site': 'youtube', 'mode': mode, 'when': datetime.datetime.now().isoformat(timespec='seconds'), **({'test': True} if test else {})}
        store.change(vid, lambda v: (lambda k: k.update(posts=[x for x in k['posts'] if x['channel'] != ID] + [p]))(store.clip_of(v, cid)))
    hold = {'state': 'no', 'hold': True, 'say': "DungeonClips was closed before this one was on YouTube. Nothing was posted there, so you can post it again."}
    keep(hold)
    hurry.discard((vid, cid))
    try:
        tell('Waiting for its turn')
        with sending:
            while s['tubewait'] and (vid, cid) not in hurry and obs():
                tell('Waiting until OBS is closed')
                time.sleep(2)
                s = store.settings()
            clip = store.clip_of(store.load(vid), cid)
            if mode == 'customScheduled' and when(due) < utc() + datetime.timedelta(minutes=2):
                raise Oops('The time that you picked went by while it was waiting. Pick a new one.')
            if mode == 'addToQueue':
                due = calm(next_open)
            t = {'privacyStatus': 'private', 'publishAt': due} if mode != 'shareNow' else {'privacyStatus': who if test else 'public'}
            text = clean(words_for(clip, s))[:2100]
            about = {'snippet': {'title': clean(clip['title'])[:100].strip() or 'Stream clip', 'description': text, 'categoryId': '20'}, 'status': {**t, 'selfDeclaredMadeForKids': False, 'embeddable': True, 'license': 'youtube', 'publicStatsViewable': True}}

            def far(x):
                tell(x)
                if x.endswith(' 0%'):
                    keep({'state': 'unsure', 'hold': True, 'say': 'DungeonClips stopped while it was uploading this one. Look in YouTube Studio to see if it is there before you post it again.'})   # in case it closes right now
            v = upload(path, about, far)
        p = {'state': 'sent', 'post': 'yt:' + v['id'], 'link': f"https://www.youtube.com/shorts/{v['id']}", 'due': None if test else due or stamp(utc()), 'say': {'private': 'Private, so only you can see it', 'unlisted': 'Unlisted, so only people with the link can see it'}.get(who, '') if test else ''}
        keep(p)   # it's there now, whatever happens next
        got = v['status']
        if mode != 'shareNow' and not got.get('publishAt') and got.get('privacyStatus') == 'private':   # it's there, but it didn't take the time
            try:
                r = put({'id': v['id'], 'status': {**about['status']}}, ['status'])
                got = r.get('status') or {}
            except Oops:
                got = {}
            if not got.get('publishAt'):
                keep({**p, 'due': None, 'say': "It's on YouTube as private, but YouTube didn't take the time. Set the time in YouTube Studio"})
        elif mode == 'shareNow' and not test and got.get('privacyStatus') != 'public':
            keep({**p, 'say': 'YouTube kept it private. Look in YouTube Studio why'})
    except Oops as e:
        keep({'state': 'no', 'say': str(e)})
    except Unsure as e:
        keep({'state': 'unsure', 'say': f'{e}. Look in YouTube Studio to see if it is there before you post it again.'})
    except Exception:
        k = next((p for p in store.clip_of(store.load(vid), cid)['posts'] if p['channel'] == ID), {})
        if k.get('hold') and k['state'] == 'no':
            keep({'state': 'no', 'say': 'Something broke before the upload. Nothing was posted, so you can try again.'})
        raise
    finally:
        hurry.discard((vid, cid))
    return store.clip_of(store.load(vid), cid)['posts']


def do(b):
    """Everything that the YouTube part of Settings, and the clip that waits for OBS, can ask for."""
    what = b['do']
    if what == 'login':
        login(b.get('client'), b.get('secret'))
    elif what == 'page' and now['login']:
        show(now['login'])
    elif what == 'cancel':
        cancel()
    elif what == 'logout':
        logout()
    elif what == 'times':
        store.save_settings(tubeat=times(b['at']))
    elif what == 'wait':
        store.save_settings(tubewait=bool(b['on']))
    elif what == 'hurry':
        hurry.add((b['vod'], b['clip']))
    elif what == 'unplan':
        unplan(str(b['post']))
    elif what not in ('look', 'page'):
        raise ValueError(what)
    return {'tube': state()}
