"""How your TikToks and YouTube Shorts are doing right now, for Stats in the Calendar.

The numbers come from your own public pages, so clips that you posted without DungeonClips are in here too. Buffer has numbers as well, but it only
looks once a day, so it's just the second choice. This only looks when Stats is open, and it never uses a login.
"""
import datetime, http.client, json, os, re, threading, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from . import find, post, store, youtube

Oops = find.Oops
FILE = os.path.join(store.SAVES, 'stats.json')
PAGE = {'tiktok': re.compile(r'https://(?:www\.)?tiktok\.com/@[\w.]{2,40}'), 'youtube': re.compile(r"https://(?:www\.)?youtube\.com/(?:channel/UC[\w-]{22}|@[\w.·'-]{2,60})")}
MOST = 100      # the newest ones of each
CLOSER = 8      # YouTube tells likes, comments and the day one Short at a time. So: the newest ones every time, and this many that it never asked about
lock, looking = threading.Lock(), {k: threading.Lock() for k in PAGE}


def saved():
    def check(x):
        if not isinstance(x, dict):
            raise ValueError
        return x
    try:
        return store.read_json(FILE, check)
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        return {}   # they're only numbers that it can get again


def places():
    """Your two pages. Buffer knows the links. Without Buffer it's the YouTube name from Settings."""
    s, out = store.settings(), {}
    mine = next((c.get('page') for c in s['channels'] if c['id'] == store.TUBE), '')
    if mine and (m := PAGE['youtube'].fullmatch(f'https://www.youtube.com/channel/{mine}')):   # the channel that you logged in with
        out['youtube'] = m[0]
    if store.get_key() and s['org']:
        try:
            got = post.ask('query C($i: ChannelsInput!) { channels(input: $i) { id service externalLink } }', {'i': {'organizationId': s['org']}})['channels']
            for c in sorted(got, key=lambda c: c['id'] not in s['use']):   # the ones that you post to go first
                m = c['service'] in PAGE and PAGE[c['service']].match(str(c.get('externalLink')))
                if m:
                    out.setdefault(c['service'], m[0])
        except (Oops, post.Unsure):
            pass
    name = youtube.handle(s['youtube'])
    if 'youtube' not in out and name:
        m = PAGE['youtube'].fullmatch('https://www.youtube.com/' + (f'channel/{name}' if re.fullmatch(r'UC[\w-]{22}', name) else f'@{name}'))
        if m:
            out['youtube'] = m[0]
    return out


def row(id_, title, at=None, views=None, likes=None, comments=None, shares=None, link='', about=False):
    return {'id': str(id_), 'title': str(title or '')[:300], 'at': at, 'views': views, 'likes': likes, 'comments': comments, 'shares': shares, 'link': link, 'about': about}


def listed(url):
    return [e for e in json.loads(find.ytdlp('-J', '--flat-playlist', '--playlist-end', str(MOST), '--', url, timeout=90)).get('entries') or [] if e and e.get('id')]


def tiktok(url, old):
    return [row(e['id'], e.get('title'), e.get('timestamp'), e.get('view_count'), e.get('like_count'), e.get('comment_count'), e.get('repost_count'), f"{url}/video/{e['id']}",
                (e.get('view_count') or 0) >= 10000 and e['view_count'] % 100 == 0)   # TikTok rounds the big ones
            for e in listed(url) if re.fullmatch(r'\d+', str(e['id']))], None


def count(text):
    """'1.1K views' is 1100. Over a thousand it's rounded down, so the second one says if it's exact."""
    m = re.match(r'([\d.,]+)\s*([KMB]?)\b', str(text), re.I)
    if not m:
        return (0, True) if re.match('no views', str(text), re.I) else (None, False)
    big = {'': 1, 'K': 1e3, 'M': 1e6, 'B': 1e9}[m[2].upper()]
    try:
        return round(float(m[1].replace(',', '')) * big), big == 1
    except ValueError:
        return None, False


def rounded(url):
    """The views under every Short on your page, all in one go."""
    out = {}

    def walk(x):
        if isinstance(x, list):
            for y in x:
                walk(y)
        elif isinstance(x, dict):
            k = x.get('shortsLockupViewModel')
            if isinstance(k, dict):
                m = re.search(r'([\w-]{11})$', str(k.get('entityId')))
                said = next(iter(re.findall(r'"content": "([^"]*views?)"', json.dumps(k.get('overlayMetadata')), re.I)[::-1]), '')   # YouTube moves it around, but it's always the last one that ends in views
                if m and said:
                    out[m[1]] = count(said)
            for y in x.values():
                walk(y)
    try:
        req = urllib.request.Request(url + '/shorts?hl=en', headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)', 'Accept-Language': 'en-US,en;q=0.9'})
        with urllib.request.urlopen(req, timeout=30) as r:
            m = re.search(r'var ytInitialData = (\{.*?\});</script>', r.read(12_000_000).decode('utf-8', 'replace'), re.S)
        walk(json.loads(m[1]) if m else {})
    except (OSError, ValueError, RecursionError, http.client.HTTPException):
        pass   # then only the ones that it asks about one by one have views
    return out


def closer(id_):
    try:
        return json.loads(find.ytdlp('-J', '--no-playlist', '--', youtube.link(id_), timeout=60).splitlines()[0])
    except (Oops, ValueError, IndexError, find.subprocess.TimeoutExpired):
        return None


def shorts(url, old):
    with ThreadPoolExecutor(2) as two:
        a, b = two.submit(listed, url + '/shorts'), two.submit(rounded, url)
        got, near = [e for e in a.result() if youtube.number_of(youtube.link(e['id']))], b.result()
    was, rows = {r['id']: r for r in old}, []
    for e in got:
        r = dict(was.get(e['id']) or row(e['id'], '', link='https://www.youtube.com/shorts/' + e['id']), title=str(e.get('title') or '')[:300])
        n, exact = near.get(e['id'], (None, False))
        if n is not None and (exact or r['views'] is None or not n <= r['views'] < n * 1.1):   # what it knew exactly can still be right
            r.update(views=n, about=not exact)
        rows.append(r)
    ask = rows[:CLOSER] + sorted((r for r in rows[CLOSER:] if r['at'] is None), key=lambda r: r['views'] is not None)[:CLOSER]   # the ones without any views first
    subs = None
    with ThreadPoolExecutor(3) as few:
        for r, d in zip(ask, few.map(lambda r: closer(r['id']), ask)):
            if d:
                subs = d.get('channel_follower_count') or subs
                r.update(at=d.get('timestamp') or r['at'], likes=d.get('like_count'), comments=d.get('comment_count'))
                if d.get('view_count') is not None:
                    r.update(views=d['view_count'], about=False)
    return rows, subs


def from_buffer(site):
    """What Buffer counted, for when the page itself doesn't open. Only has posts that went out with Buffer."""
    s = store.settings()
    chans = [c['id'] for c in s['channels'] if c['site'] == site and c['id'] != store.TUBE]
    if not chans or not store.get_key():
        return []
    try:
        got = post.ask('query M($i: PostsInput!) { posts(first: 100, input: $i) { edges { node { id text sentAt externalLink metrics { type value } } } } }',
                       {'i': {'organizationId': s['org'], 'filter': {'status': ['sent'], 'channelIds': chans}, 'sort': [{'field': 'dueAt', 'direction': 'desc'}]}})['posts']['edges']
    except (Oops, post.Unsure):
        return []
    out = []
    for n in (e['node'] for e in got):
        link, m = str(n.get('externalLink') or ''), {x['type']: round(x['value']) for x in n.get('metrics') or []}
        if m and link.startswith('https://') and (site != 'youtube' or '/shorts/' in link):
            at = when(n.get('sentAt'))
            out.append(row(link.rstrip('/').split('/')[-1], (n.get('text') or '').strip().split('\n')[0], at, m.get('views'), m.get('reactions'), m.get('comments'), m.get('shares'), link))
    return out


def when(text):
    try:
        return datetime.datetime.fromisoformat(str(text).replace('Z', '+00:00')).timestamp()
    except ValueError:
        return None


def look(site):
    """Gets the numbers of one site again. If that doesn't work, it keeps the last ones and says why."""
    with looking[site]:
        old = saved().get(site) or {}
        if time.time() - (old.get('t') or 0) < 60 and not old.get('why'):   # two windows, or somebody who clicks a lot
            return saved()
        url = places().get(site)
        if not url:
            new = {'rows': [], 'why': 'Connect YouTube in Buffer, or put your YouTube name in Settings.' if site == 'youtube' else 'Connect Buffer in Settings, with your TikTok in it. Then DungeonClips knows which TikTok is yours.'}
        else:
            if old.get('url') != url:
                old = {}
            try:
                rows, subs = (tiktok if site == 'tiktok' else shorts)(url, old.get('rows') or [])
                new = {'url': url, 't': time.time(), 'rows': rows, 'subs': subs or old.get('subs'), 'from': 'page', 'why': ''}
            except (Oops, ValueError, TypeError, AttributeError, find.subprocess.TimeoutExpired):
                name = post.SITES[site]
                if old.get('rows') and old.get('from') == 'page':
                    new = {**old, 'why': f"{name} didn't answer just now, so these are the numbers from before."}
                else:
                    rows = from_buffer(site)
                    new = {'url': url, 't': time.time(), 'rows': rows, 'subs': None, 'from': 'buffer',
                           'why': f"{name} didn't answer just now. " + ('These numbers are from Buffer. It counts once a day, and only knows the posts that went out with Buffer.' if rows else 'Try it again in a bit.')}
        with lock:
            d = saved()
            d[site] = new
            store.write_json(FILE, d)
        return d
