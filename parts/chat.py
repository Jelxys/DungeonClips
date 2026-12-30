"""The chat of your streams, and the quotes from it that you put on a clip.

Twitch keeps the chat of a VOD as long as the VOD is there, so DungeonClips saves it next to the clips right away.
A quote is a picture, just like an emote. Its name starts with quote: and the words in it are saved next to the picture, so it can always be drawn again.
"""
import base64, colorsys, datetime, difflib, hashlib, html, json, math, os, re, struct, subprocess, threading, time, urllib.error, urllib.request
import numpy as np
from . import find, store

QUOTES = os.path.join(store.DATA, 'quotes')
EMOTES = os.path.join(QUOTES, 'emotes')
Oops = find.Oops
CLIENT = 'kimne78kx3ncx6brgo4mv6wki5h1ko'   # what Twitch's own website uses. It isn't anybody's key
ASK = '''query($id: ID!, $at: Int) { video(id: $id) { lengthSeconds comments(contentOffsetSeconds: $at) { pageInfo { hasNextPage }
 edges { node { id contentOffsetSeconds createdAt commenter { login displayName } message { userColor fragments { text emote { emoteID } } } } } } } }'''
COLORS = ['#ff0000', '#0000ff', '#008000', '#b22222', '#ff7f50', '#9acd32', '#ff4500', '#2e8b57', '#daa520', '#d2691e', '#5f9ea0', '#1e90ff', '#ff69b4', '#8a2be2', '#00ff7f']
STYLES = ('card', 'bubble', 'big', 'note', 'say')   # say is a second layer of captions, for when two people talk at once
PLAIN = '#5b99ff'    # the color of a name when there isn't one
MOST = 80_000        # messages. More than any stream of yours has
_have, one, drawing = {}, threading.RLock(), threading.Lock()


# ---------- GETTING IT FROM TWITCH ----------
def newest_vods(name):
    if not re.fullmatch(r'\w{2,25}', name or ''):
        raise Oops("Put your Twitch name in Settings first. It's the part after twitch.tv/")
    try:
        raw = find.ytdlp('-J', '--flat-playlist', '--playlist-end', '12', '--', f'https://www.twitch.tv/{name}/videos?filter=archives&sort=time', timeout=90)
        rows = json.loads(raw).get('entries') or []
    except (Oops, ValueError, subprocess.TimeoutExpired):
        raise Oops(f"I couldn't look up {name} on Twitch. Is the name spelled right?")
    return [{'src': r['url'], 'title': r.get('title') or 'VOD', 'length': r.get('duration') or 0, 'pic': r.get('thumbnail') or ''} for r in rows if r.get('url')]


def number_of(link):
    m = re.match(r'https?://(?:(?:www|m)\.)?twitch\.tv/(?:videos|\w+/v(?:ideo)?)/(\d{5,15})\b', str(link), re.I)
    return m[1] if m else ''


def page(tid, at):
    """The messages around one moment. Twitch gives about 60 at a time."""
    r = urllib.request.Request('https://gql.twitch.tv/gql', data=json.dumps({'query': ASK, 'variables': {'id': tid, 'at': int(at)}}).encode(), headers={'Client-ID': CLIENT, 'Content-Type': 'application/json'})
    for tries in range(4):
        try:
            with urllib.request.urlopen(r, timeout=30) as x:
                d = json.load(x)
            if d.get('errors') and not (d.get('data') or {}).get('video'):
                raise ValueError(str(d['errors'])[:300])
            v = d['data']['video']
            break
        except (OSError, ValueError, KeyError, TypeError) as e:
            if tries == 3:
                raise Oops("Twitch didn't give me the chat of that stream. Try it again in a bit.") from e
            time.sleep(1 + tries * 2)
    if not v:
        raise Oops("That VOD isn't on Twitch anymore, and its chat went away with it.")
    c = v.get('comments') or {}
    return [e['node'] for e in c.get('edges') or [] if e.get('node')], bool((c.get('pageInfo') or {}).get('hasNextPage')), v.get('lengthSeconds') or 0


def tidy(x):
    """One message: when, who, the color of the name, what it says, and the login if that's written differently."""
    who, m = x.get('commenter') or {}, x.get('message') or {}
    parts = []
    for f in m.get('fragments') or []:
        t = re.sub(r'[\x00-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069\U000e0000-\U000e007f]', '', f.get('text') or '')
        e = (f.get('emote') or {}).get('emoteID')
        if e and re.fullmatch(r'[\w-]{1,90}', e):
            parts.append([t, e])
        elif t and parts and isinstance(parts[-1], str):
            parts[-1] += t
        elif t:
            parts.append(t)
    name, login = who.get('displayName') or who.get('login') or 'Somebody', who.get('login') or ''
    c = (m.get('userColor') or '').lower()
    if not re.fullmatch('#[0-9a-f]{6}', c):
        c = COLORS[(ord(name[0]) + ord(name[-1])) % 15]
    return [x['contentOffsetSeconds'], name, c, parts, login if login.lower() != name.lower() else '']


def get(tid, tell=lambda part: None):
    """The whole chat of a VOD."""
    seen, rows, at = set(), [], 0
    while len(rows) < MOST:
        got, more, total = page(tid, at)
        for x in got:
            if x['id'] not in seen:
                seen.add(x['id'])
                rows.append(tidy(x))
        last = max((x['contentOffsetSeconds'] for x in got), default=-1)
        if not more or at > total + 60:
            break
        at = last if last > at else at + (1 if last == at else 30)   # quiet for a while, so look a bit further
        tell(min(1, at / max(1, total)))
    return sorted((r for r in rows if r[3]), key=lambda r: r[0])


def recorded(vod):
    """When a recording on this PC was started. OBS puts that in the name."""
    m = re.search(r'(20\d\d)[-_.](\d\d)[-_.](\d\d)[ _T-]+(\d\d)[-_.:](\d\d)[-_.:](\d\d)', os.path.basename(vod['src']))
    try:
        if m:
            return datetime.datetime(*map(int, m.groups())).timestamp()
        return os.path.getmtime(vod['src']) - vod['length']
    except (OSError, ValueError):
        return 0


def began(tid):
    """When a VOD started, and how long it is. The first message knows."""
    got, _, total = page(tid, 0)
    if not got:
        return 0, total
    x = got[0]
    return datetime.datetime.fromisoformat(x['createdAt'].replace('Z', '+00:00')).timestamp() - x['contentOffsetSeconds'], total


def same_stream(vod):
    """The stream that was live while you made this recording, and how far into it the recording starts."""
    a = recorded(vod)
    if a:
        for r in newest_vods(store.settings()['channel']):
            tid = number_of(r['src'])
            if not tid:
                continue
            start, total = began(tid)
            if start and min(start + total, a + vod['length']) - max(start, a) > 60:
                return tid, round(a - start, 1)
    raise Oops("I couldn't find a stream on your Twitch from the time of this recording. Twitch takes old VODs away after a while, and the chat goes with them.")


def where(vid):
    return os.path.join(store.folder(vid), 'chat.json')


def fetch(vid, link='', tell=lambda part: None):
    """Gets the chat for a VOD and saves it. A recording from your PC uses the stream that was live at the same time, or a link you give it."""
    vod, shift = store.load(vid), 0
    tid = number_of(link or vod['src'])
    if link and not tid:
        raise Oops('That link is not a Twitch VOD. It looks like twitch.tv/videos/ and then a number.')
    if not tid and find.is_link(vod['src']):
        raise Oops("I can only get chat from Twitch, and this VOD isn't from there. Paste the link of the same stream on Twitch.")
    if not tid:
        tid, shift = same_stream(vod)
    elif link and not find.is_link(vod['src']):
        a, (start, total) = recorded(vod), began(tid)
        if a and start and start - vod['length'] < a < start + total:
            shift = round(a - start, 1)
    rows = get(tid, tell)
    with one:
        store.write_json(where(vid), {'from': tid, 'shift': shift, 'got': round(time.time()), 'rows': rows})
        _have.pop(vid, None)
    return len(rows)


def load(vid):
    """The saved chat, or None if there isn't any yet."""
    p = where(vid)
    try:
        t = os.path.getmtime(p)
    except OSError:
        return None
    with one:
        if vid not in _have or _have[vid][0] != t:
            def check(d):
                if not isinstance(d.get('rows'), list) or not all(isinstance(r, list) and len(r) > 4 and isinstance(r[3], list) for r in d['rows']):
                    raise ValueError('not a chat')
                return d
            try:
                _have[vid] = t, store.read_json(p, check)
            except (OSError, ValueError):
                return None
            for k in list(_have)[:-4]:   # the last few are enough to keep in memory
                _have.pop(k)
        return _have[vid][1]


def keep_all(log):
    """Saves the chat of every VOD that doesn't have it yet, before Twitch takes it away."""
    for v in store.vods():
        if number_of(v['src']) and not os.path.exists(where(v['id'])):
            try:
                fetch(v['id'])
            except Exception as e:   # that VOD can be gone already
                if not isinstance(e, Oops):
                    log(e)


# ---------- LOOKING FOR A MESSAGE ----------
def plain(parts):
    return ''.join(p if isinstance(p, str) else p[0] for p in parts)


def near(vid, c, before=0, after=0):
    """The messages that came in during a clip, with their time in the clip's file."""
    d = load(vid)
    if not d:
        return []
    from . import story
    more, parts = d.get('shift') or 0, story.spans(c)
    if len(parts) > 1:   # a story: every piece has its own bit of the chat
        rows = [[round(r[0] - more - p['vod'] + p['at'], 1), *r[1:]] for p in parts for r in d['rows'] if (-before if p is parts[0] else 0) <= r[0] - more - p['vod'] <= p['len']]
        return sorted(rows, key=lambda r: r[0])
    a = parts[0]['vod'] + more
    return [[round(r[0] - a, 1), *r[1:]] for r in d['rows'] if -before <= r[0] - a <= c['len'] + after]


def search(vid, cid, q, most=80):
    """By name, by words, or both. What was said during the clip comes first."""
    d = load(vid)
    if not d:
        return {'none': True}
    c = store.clip_of(store.load(vid), cid)
    from . import story
    parts, more = story.spans(c), d.get('shift') or 0
    a, ws = parts[0]['vod'] + more, [w.strip('@:,') for w in str(q).lower().split()[:8]]
    ws = [w for w in ws if w]
    rows, names = [], {}
    for r in d['rows']:
        t = r[0] - a
        p = next((p for p in parts if 0 <= r[0] - more - p['vod'] <= p['len']), None)
        inside = bool(p)
        if p:
            t = r[0] - more - p['vod'] + p['at']
        elif t > 0 and len(parts) > 1:   # it wasn't in any of the pieces, so it goes after everything
            t += c['len']
        x = names.setdefault(r[1], [r[1], r[2], 0, 0])
        x[2] += 1
        x[3] += inside
        name, text = f'{r[1]} {r[4]}'.lower(), plain(r[3]).lower() if ws else ''
        if ws and not all(w in name or w in text for w in ws):
            continue
        said = 0 if not ws or all(w in name for w in ws) else 1   # somebody's own messages come before the ones that only mention them
        rows.append((not inside, said, t if inside else abs(t - c['len'] / 2), [round(t, 1), *r[1:4]]))
    out = {'rows': [r[3] for r in sorted(rows, key=lambda r: r[:3])[:most]], 'total': len(rows), 'all': len(d['rows']), 'from': d['from'], 'people': []}
    if ws and not rows:   # a name that you only heard is easy to spell wrong
        low = {re.sub(r'[\W_]|\d+$', '', n.lower()): n for n in names}
        want = re.sub(r'[\W_]', '', ''.join(ws))
        close = difflib.get_close_matches(want, list(low), 6, .55) + [k for k in low if len(want) > 2 and (want[:3] in k)]
        out['people'] = [names[low[k]] for k in dict.fromkeys(close)][:6]
    elif not ws:
        out['people'] = sorted(names.values(), key=lambda x: (-x[3], -x[2]))[:12]
    return out


# ---------- QUOTES ----------
def emote(eid):
    """The picture of one Twitch emote. It's saved, so it only has to come from Twitch once."""
    if not re.fullmatch(r'[\w-]{1,90}', eid):
        return None
    p = os.path.join(EMOTES, eid + '.png')
    if not os.path.exists(p):
        for size in ('3.0', '2.0', '1.0'):
            try:
                with urllib.request.urlopen(f'https://static-cdn.jtvnw.net/emoticons/v2/{eid}/static/dark/{size}', timeout=15) as r:
                    data = r.read(2_000_000)
                break
            except urllib.error.HTTPError:   # not every emote comes in every size
                continue
            except OSError:
                return None
        else:
            return None
        if data[:8] != b'\x89PNG\r\n\x1a\n':
            return None
        os.makedirs(EMOTES, exist_ok=True)
        tmp = f'{p}.{threading.get_ident()}'
        with open(tmp, 'wb') as f:
            f.write(data)
        store.put(tmp, p)
    return p


def shade(c, dark):
    """The color of the name, made lighter or darker until you can read it."""
    r, g, b = (int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))
    for _ in range(30):
        lum = sum(k * (x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4) for k, x in ((.2126, r), (.7152, g), (.0722, b)))
        if (lum >= .24 if dark else lum <= .18):
            break
        r, g, b = ((x + (1 - x) * .12) if dark else x * .9 for x in (r, g, b))
    return '#' + ''.join(f'{round(x * 255):02x}' for x in (r, g, b))


def said(q):
    """Words that somebody says over somebody else. d is how they look: the colors, the letters, and if swears get stars."""
    text = plain(q['p']) if isinstance(q['p'], list) else str(q['p'])
    text, d = ' '.join(re.sub(r'[\x00-\x1f\x7f]', ' ', text).split())[:120], q.get('d') or {}
    if not text:
        raise Oops('Type what they say first.')
    ink = lambda c, other: c.lower() if re.fullmatch('#[0-9a-fA-F]{6}', str(c)) else other
    a, num = ink(d.get('a'), '#ffb02e'), lambda v, low, high, other: min(high, max(low, v)) if isinstance(v, (int, float)) and v == v else other
    return {'n': '', 'c': a, 'p': [text], 's': 'say', 'who': str(q.get('who') or '')[:24],
            'd': {'a': a, 'b': ink(d.get('b'), a), 'edge': ink(d.get('edge'), '#0b1a3d'), 'font': re.sub(r"[^\w .&-]", '', str(d.get('font') or ''))[:60] or 'Segoe UI Black',
                  'caps': bool(d.get('caps')), 'tilt': int(num(d.get('tilt'), -9, 9, 0)), 'px': int(num(d.get('px'), 20, 100, 100)), 'star': bool(d.get('star'))}}


def starred(name, on):
    """The same words with or without stars in the swears, for a look that got changed later."""
    q = about(name)
    return quote({**q, 'd': {**q['d'], 'star': on}}) if q and q['s'] == 'say' and q['d']['star'] != on else name


def clean(q):
    """Only lets through a quote that makes sense."""
    s = q['s'] if q.get('s') in STYLES else 'card'
    if s == 'say':
        return said(q)
    parts, left = [], 500
    for p in (q['p'] if isinstance(q['p'], list) else [str(q['p'])])[:120]:
        if isinstance(p, str):
            p = ' '.join(re.sub(r'[\x00-\x1f\x7f]', ' ', p)[:left].split(' '))
            left -= len(p)
            if p:
                parts.append(p)
        elif left > 0 and re.fullmatch(r'[\w-]{1,90}', str(p[1])):
            parts.append([str(p[0])[:60], str(p[1])])
            left -= 2
    if not plain(parts).strip():
        raise Oops('Type what the quote should say first.')
    c, f = str(q.get('c') or '').lower(), str(q.get('f') or '')
    return {'n': '' if s == 'note' else ' '.join(str(q.get('n') or '').split())[:40], 'c': c if re.fullmatch('#[0-9a-f]{6}', c) else PLAIN, 'p': parts, 's': s, **({'f': f} if s != 'note' and re.fullmatch(r'[^"\\\\<>{};]{1,60}', f) else {})}


def dressed(q):
    """Somebody from People writes in their own font, also in chat. Names there are often longer, like Sam_Plays for Sam, so only the start has to be the same."""
    from . import voices
    q.pop('f', None)
    for p in sorted(voices.people(), key=lambda p: -len(p['name'])):
        n, rest = p['name'].strip().lower(), q['n'][len(p['name'].strip()):]
        if len(n) >= 4 and q['n'].lower().startswith(n) and not rest[:1].islower():
            if p['font'] != voices.SHOW and q['s'] != 'note':
                q['f'] = p['font']
                if q['c'] == PLAIN:   # nobody picked a color
                    q['c'] = p['c1'].lower()
            break
    return clean(q)


NAME = re.compile(r'quote:([0-9a-f]{14})\.png')
_known = {}


def quote(q):
    """Makes the picture for a quote. The same words in the same style are the same picture."""
    q = dressed(clean(q))
    key = hashlib.sha1(json.dumps(q, sort_keys=True).encode()).hexdigest()[:14]
    os.makedirs(QUOTES, exist_ok=True)
    note = os.path.join(QUOTES, key + '.json')
    with one:   # two at the same time would get in each other's way
        if not os.path.exists(note):
            store.write_json(note, q)
    name = f'quote:{key}.png'
    draw(key)
    return name


def about(name):
    """What a quote says."""
    m = NAME.fullmatch(name if isinstance(name, str) else '')
    if not m:
        return None
    if m[1] not in _known:
        try:
            _known[m[1]] = clean(store.read_json(os.path.join(QUOTES, m[1] + '.json'), lambda d: d if isinstance(d, dict) else 1 / 0))
        except (OSError, ValueError, KeyError, ZeroDivisionError, Oops):
            return None
    return _known[m[1]]


def path(name):
    """The picture of a quote. It gets drawn again if the picture is gone."""
    if not about(name):
        return None
    key = NAME.fullmatch(name)[1]
    p = os.path.join(QUOTES, key + '.png')
    return p if os.path.exists(p) else draw(key)


def size(name):
    """How big it is on the video by itself. The picture is twice that, so it stays sharp when you make it bigger."""
    with open(path(name), 'rb') as f:
        w, h = struct.unpack('>II', f.read(24)[16:])
    return w / 2, h / 2


ROUND = ','.join(f'{7 * math.cos(i * math.pi / 14):.1f}px {7 * math.sin(i * math.pi / 14):.1f}px 0 #0b1a3d' for i in range(28))
RIM = ','.join(f'{.11 * math.cos(i * math.pi / 20):.4f}em {.11 * math.sin(i * math.pi / 20):.4f}em 0 var(--e)' for i in range(40))   # the dark edge around the letters
LOOKS = """html,body{margin:0;background:transparent}body{padding:40px;font:600 46px/1.26 "Segoe UI Semibold","Segoe UI","Segoe UI Emoji",sans-serif}
.q{max-width:800px;width:fit-content;overflow-wrap:anywhere;box-sizing:border-box}b{font-weight:800}img{height:1.5em;vertical-align:-.38em;margin:0 .06em}
.card{background:#18181bf4;color:#fff;border-radius:28px;padding:20px 32px 25px;border:4px solid var(--c);box-shadow:0 8px 22px #0009}.card b,.big b{color:var(--c)}
.bubble{position:relative;background:#fff;color:#18181b;border-radius:44px;padding:22px 38px 28px;margin-bottom:44px;box-shadow:0 8px 20px #0007}.bubble:after{content:"";position:absolute;left:62px;bottom:-33px;border:17px solid transparent;border-top-color:#fff;border-left-color:#fff}
.bubble b{display:block;font-size:.8em;color:var(--c)}
.big{color:#fff;font-size:1.28em;font-family:"Segoe UI Black","Segoe UI Emoji";line-height:1.12;text-shadow:SHADE}.big b{display:block;font-weight:400}
.note{background:#ffe066;color:#3a2d00;font:700 .96em/1.3 "Segoe Print","Comic Sans MS","Segoe UI Emoji";padding:12px 30px 18px;transform:rotate(-3deg);margin:24px 10px;border-radius:7px;box-shadow:0 8px 18px #0008;max-width:680px;text-align:center}
.own,.own b{font-family:var(--f),"Segoe UI Black","Segoe UI Emoji",sans-serif;font-weight:var(--w)}""".replace('SHADE', ROUND)


def sheet(q):
    """The little page that a quote gets drawn from. Nothing in it can run or load anything."""
    if q['s'] == 'say':
        return spoken(q)
    out = ''
    for p in q['p']:
        if isinstance(p, str):
            out += html.escape(p)
            continue
        pic = emote(p[1])
        if not pic:
            raise Oops("I couldn't get an emote in that message from Twitch. Is the internet working?")
        with open(pic, 'rb') as f:
            out += f'<img src="data:image/png;base64,{base64.b64encode(f.read()).decode()}">'
    n = sum(len(p) if isinstance(p, str) else 2 for p in q['p'])
    s = q['s']
    who = html.escape(q['n'])
    who = '' if not who else f'<b>{who}{":" if s == "card" else ""}</b>' + (' ' if s == 'card' else '')
    return (f"""<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:"><style>{LOOKS}</style>"""
            f'<div style="font-size:{46 if n < 130 else 38 if n < 280 else 31}px"><div class="q {s}{" own" if q.get("f") else ""}" style="--c:{shade(q["c"], s != "bubble")};--w:{700 if q.get("f") in store.THIN else 400};--f:{html.escape(json.dumps(q.get("f") or "Segoe UI", ensure_ascii=False))}">{who}{out}</div></div>')


EMOJI = re.compile('(?:[\U0001F000-\U0001FAFF\u231A\u231B\u23E9-\u23F3\u2614\u2615\u2648-\u2653\u2693\u26A1\u26AA\u26AB\u26BD\u26BE\u26C4\u26C5\u26CE\u26D4\u26EA\u26F2\u26F3\u26F5\u26FA\u26FD\u2705\u270A\u270B\u2728\u274C\u274E\u2753-\u2755\u2757\u2795-\u2797\u27B0\u27BF\u2B1B\u2B1C\u2B50\u2B55]|[\u203C-\u3299](?=\uFE0F))[\uFE0F\u200D\u2640\u2642\u2764\U0001F000-\U0001FAFF]*')   # only the ones with their own colors. A plain star or heart takes the caption color


def spoken(q):
    """Words in the look of your captions. The bottom layer is the edge, and the top one has the colors."""
    from .render import star
    d, text = q['d'], q['p'][0]
    text = star(text) if d['star'] else text
    text = html.escape(text.upper() if d['caps'] else text)
    ink = EMOJI.sub(r'<i>\g<0></i>', text)
    return (f"""<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'"><style>html,body{{margin:0;background:transparent}}body{{padding:90px 40px}}
.say{{display:grid;width:fit-content;max-width:810px;text-align:center;overflow-wrap:anywhere;--e:{d['edge']};font:{700 if d['font'] in store.THIN else 400} {d['px']}px/1.04 "{d['font']}","Segoe UI Black","Segoe UI Emoji",sans-serif;transform:rotate({d['tilt']}deg)}}
.say span{{grid-area:1/1;padding:0 .06em}}.rim{{color:var(--e);text-shadow:{RIM}}}.ink{{background:linear-gradient(90deg,{d['a']},{d['b']});-webkit-background-clip:text;background-clip:text;color:transparent}}.ink i{{font-style:normal;color:#000}}</style>"""
            f'<div class="say"><span class="rim">{text}</span><span class="ink">{ink}</span></div>')


def draw(key):
    """A browser without a window draws it, so emoji and emotes look like they should."""
    out = os.path.join(QUOTES, key + '.png')
    with drawing:
        if os.path.exists(out):
            return out
        q = about(f'quote:{key}.png')
        web = find.browser()
        if not q or not web:
            return None
        src, shot = os.path.join(QUOTES, f'~{key}.html'), os.path.join(QUOTES, f'~{key}.png')
        try:
            with open(src, 'w', encoding='utf-8') as f:
                f.write(sheet(q))
            subprocess.run([web, '--headless=new', '--disable-gpu', '--hide-scrollbars', '--default-background-color=00000000', '--force-device-scale-factor=2', '--window-size=900,1500', '--no-first-run', '--no-default-browser-check', '--disable-extensions',
                            '--disable-background-networking', f'--user-data-dir={os.path.join(store.SAVES, "drawing")}', f'--screenshot={shot}', 'file:///' + urllib.request.pathname2url(src).lstrip('/')],
                           capture_output=True, creationflags=find.QUIET, timeout=40)
            ff = [find.tool('ffmpeg'), '-v', 'error', '-y']
            raw = subprocess.run([*ff, '-i', shot, '-f', 'rawvideo', '-pix_fmt', 'rgba', '-'], capture_output=True, creationflags=find.QUIET, timeout=40).stdout
            p = np.frombuffer(raw, np.uint8).reshape(-1, 1800, 4)
            on = p[..., 3] > 3
            y, x = np.flatnonzero(on.any(1)), np.flatnonzero(on.any(0))
            p = p[y[0]:y[-1] + 1, x[0]:x[-1] + 1]
            tmp = os.path.join(QUOTES, f'~{key}-cut.png')
            subprocess.run([*ff, '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', f'{p.shape[1]}x{p.shape[0]}', '-i', '-', '-frames:v', '1', tmp], input=p.tobytes(), capture_output=True, creationflags=find.QUIET, timeout=40, check=True)
            store.put(tmp, out)
            return out
        except (OSError, ValueError, IndexError, subprocess.SubprocessError) as e:
            raise Oops("I couldn't draw that quote. Try it again.") from e
        finally:
            for f in (src, shot, os.path.join(QUOTES, f'~{key}-cut.png')):
                if os.path.exists(f):
                    os.remove(f)


def long(q):
    """How many seconds it takes to read."""
    return round(min(6, max(2.2, 1.4 + .05 * (len(q['n']) + sum(len(p) if isinstance(p, str) else 3 for p in q['p'])))), 1)


def used(vods):
    """What every quote in your clips says, for the page."""
    return {f['f']: about(f['f']) for v in vods for c in v['clips'] for f in c.get('fx') or [] if f.get('kind') == 'face' and str(f.get('f')).startswith('quote:') and about(f['f'])}
