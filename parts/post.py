"""Sends finished clips to Buffer, and Buffer posts them on TikTok, Instagram and YouTube.

TikTok doesn't approve small personal programs for posting, so it has to go through a service that's already approved.
Buffer holds the waiting posts, so they still go out when this PC is off.
"""
import base64, datetime, http.client, json, os, re, urllib.error, urllib.parse, urllib.request
from . import store
from .find import Oops

API = os.environ.get('CLIPLINE_API', 'https://api.buffer.com')            # only changed when testing
UP = os.environ.get('CLIPLINE_UP', 'https://uploads.buffer.com/uploads')
PART = 48 * 1024 * 1024
SITES = {'tiktok': 'TikTok', 'instagram': 'Instagram', 'youtube': 'YouTube'}


class Unsure(Exception):
    """The answer got lost, so the post could be there or not. Never try these again by itself."""


def call(url, data, headers, method='POST'):
    key = store.get_key()
    if not key:
        raise Oops('Buffer is not connected yet. Open Settings to connect it.')
    req = urllib.request.Request(url, data=data, method=method, headers={'Authorization': 'Bearer ' + key, 'User-Agent': 'ClipLine/1.0', **headers})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return r.status, dict((k.lower(), v) for k, v in r.headers.items()), r.read()
    except urllib.error.HTTPError as e:
        body = e.read().decode('utf-8', 'replace')
        if e.code == 401:
            raise Oops('Buffer says the key is wrong or was turned off. Make a new one and put it in Settings.')
        if e.code == 403:
            raise Oops("The Buffer key isn't allowed to do that. Make a new key with every permission ticked.")
        if e.code == 429:
            raise Oops('Buffer says that was too many requests for now. Try again later.')
        if e.code >= 500:
            raise Unsure(f'Buffer had a problem ({e.code})')
        try:
            body = json.loads(body)
            body = body.get('error') or body['errors'][0]['message']
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            pass
        raise Oops(f'Buffer said no: {str(body)[:300]}')
    except (OSError, http.client.HTTPException) as e:
        raise Unsure(f"Buffer didn't answer ({type(e).__name__})")


def ask(query, variables=None):
    _, _, raw = call(API, json.dumps({'query': query, 'variables': variables or {}}).encode(), {'Content-Type': 'application/json'})
    try:
        d = json.loads(raw)
    except ValueError:
        raise Unsure("Buffer's answer didn't make sense")
    if not isinstance(d, dict):
        raise Unsure("Buffer's answer didn't make sense")
    if d.get('errors'):
        e = d['errors'][0] if isinstance(d['errors'], list) and isinstance(d['errors'][0], dict) else {}
        if (e.get('extensions') or {}).get('code') in ('UNEXPECTED', 'INTERNAL_SERVER_ERROR'):   # Buffer broke halfway, with a 200
            raise Unsure(f"Buffer had a problem ({str(e.get('message'))[:200]})")
        raise Oops('Buffer said no: ' + str(e.get('message'))[:300])
    if not isinstance(d.get('data'), dict) or not d['data'] or None in d['data'].values():
        raise Unsure("Buffer's answer didn't make sense")
    return d['data']


def connect():
    """Finds your TikTok, Instagram and YouTube in Buffer."""
    try:
        orgs = ask('query { account { organizations { id } } }')['account']['organizations']
        found, org = [], ''
        for o in orgs:
            chans = ask('query C($i: ChannelsInput!) { channels(input: $i) { id name displayName service type isDisconnected isLocked } }', {'i': {'organizationId': o['id']}})['channels']
            chans = [c for c in chans if c['service'] in SITES]
            if len(chans) > len(found):
                found, org = chans, o['id']
    except Unsure as e:
        raise Oops(f'{e}. Try again in a bit.')
    out = [{'id': c['id'], 'site': c['service'], 'name': c.get('displayName') or c['name'], 'type': c['type'], 'off': bool(c['isDisconnected'] or c['isLocked']),
            'remind': c['service'] == 'instagram' and c['type'] == 'profile'} for c in found]
    old = store.settings()['use']
    ids = [c['id'] for c in out]
    direct = [c for c in store.settings()['channels'] if c['id'] == store.TUBE]   # that one isn't in Buffer
    use = [i for i in old if i in ids or direct and i == store.TUBE]
    store.save_settings(channels=out + direct, org=org, use=use or [c['id'] for c in out if not direct or c['site'] != 'youtube'] + [c['id'] for c in direct])
    return out + direct


def upload(path, org):
    """Sends the video in parts, because Buffer takes at most 100 MB at a time."""
    size = os.path.getsize(path)
    b64 = lambda s: base64.b64encode(s.encode()).decode()
    head = {'Tus-Resumable': '1.0.0'}
    try:
        with open(path, 'rb') as f:
            one = size <= PART
            st, h, raw = call(UP, f.read() if one else b'', {**head, 'Upload-Length': str(size), 'Upload-Metadata': f'filename {b64(os.path.basename(path))},organizationId {b64(org)}',
                                                               **({'Content-Type': 'application/offset+octet-stream'} if one else {})})
            at = size if one else 0
            url = h.get('location', '')
            if not one:
                url = urllib.parse.urljoin(UP, url)
                if urllib.parse.urlsplit(url).netloc != urllib.parse.urlsplit(UP).netloc:
                    raise Oops('Buffer sent a strange upload address, so I stopped.')
            while at < size:
                data = f.read(PART)
                st, h, raw = call(url, data, {**head, 'Upload-Offset': str(at), 'Content-Type': 'application/offset+octet-stream'}, 'PATCH')
                at += len(data)
        return json.loads(raw)['id']
    except Unsure as e:   # nothing is posted yet at this point, so it's safe to say try again
        raise Oops(f'The upload stopped. {e}. Nothing was posted, so you can try again.')
    except (ValueError, KeyError):
        raise Oops("Buffer didn't say that the upload worked. Nothing was posted, so you can try again.")


MAKE = 'mutation P($i: CreatePostInput!) { createPost(input: $i) { __typename ... on PostActionSuccess { post { id dueAt status } } ... on MutationError { message } } }'


def words_for(clip, s):
    tags = list(dict.fromkeys(clip['hashtags'] + [h.lstrip('#') for h in s['hashtags'].replace(',', ' ').split()]))
    parts = [clip['caption'].strip() or clip['title'].strip(), s['tagline'].strip(), ' '.join('#' + h for h in tags if h)]
    return '\n\n'.join(p for p in parts if p)


LOOK = 'query L($i: PostInput!) { post(input: $i) { id status dueAt } }'
LIST = 'query Q($i: PostsInput!) { posts(first: 100, input: $i) { edges { node { id text } } } }'
EDIT = 'mutation E($i: EditPostInput!) { editPost(input: $i) { __typename ... on PostActionSuccess { post { id dueAt status } } ... on MutationError { message } } }'
clean = lambda x: x.replace('<', '').replace('>', '')


def about(clip, site):
    """What a site wants to know besides the video and the words."""
    return {'instagram': {'instagram': {'type': 'reel', 'shouldShareToFeed': True}},
            'youtube': {'youtube': {'title': clean(clip['title'])[:100].strip() or 'Stream clip', 'categoryId': '20', 'type': 'short', 'privacy': 'public', 'madeForKids': False}}}.get(site)


def waiting(clip):
    """The posts of this clip that Buffer didn't put out yet."""
    now = datetime.datetime.now(datetime.timezone.utc)
    return [p for p in clip['posts'] if p['channel'] != store.TUBE and p['state'] == 'sent' and p.get('post') and p.get('due') and datetime.datetime.fromisoformat(p['due'].replace('Z', '+00:00')) > now]


def moved(vid, cid):
    """Asks Buffer when the posts of this clip go out now, because you can move them there. When Buffer can't say, the old times stay."""
    for p in store.clip_of(store.load(vid), cid)['posts']:
        if p['channel'] == store.TUBE or p['state'] != 'sent' or not p.get('post') or not p.get('due'):
            continue
        try:
            r = ask(LOOK, {'i': {'id': p['post']}})['post']
        except (Oops, Unsure):
            continue
        if r['status'] == 'scheduled' and r.get('dueAt') and r['dueAt'] != p['due']:
            store.change(vid, lambda v: [x.update(due=r['dueAt']) for x in store.clip_of(v, cid)['posts'] if x.get('post') == p['post']])


# One status at a time: with more than one in the same question, Buffer answers with an empty list
PLAN = 'query P(' + ', '.join(f'${s}: PostsInput!' for s in ('scheduled', 'sending', 'needs_approval', 'error', 'sent')) + ') { ' + ' '.join(
    f'{s}: posts(first: 100, input: ${s}) {{ edges {{ node {{ id status dueAt sentAt externalLink channelId channelService text error {{ message }} }} }} }}' for s in ('scheduled', 'sending', 'needs_approval', 'error', 'sent')) + ' }'


def plan():
    """Everything that waits in Buffer and the last 100 posts that went out, for the calendar. Also the posts that you made in Buffer yourself. It only looks."""
    s = store.settings()
    sites = {c['id']: c['site'] for c in s['channels']}
    if not store.get_key() or not s['org']:
        return {'posts': None, 'why': ''}
    try:
        r = ask(PLAN, {k: {'organizationId': s['org'], 'filter': {'status': [k]}, 'sort': [{'field': 'dueAt', 'direction': 'desc' if k in ('sent', 'error') else 'asc'}]}
                       for k in ('scheduled', 'sending', 'needs_approval', 'error', 'sent')})
    except (Oops, Unsure) as e:
        return {'posts': None, 'why': str(e)}
    hushed = set(s['hushed'])
    out = [{'id': n['id'], 'state': k, 'mark': f"{n['id']} {n.get('dueAt')}", 'hush': k == 'error' and f"{n['id']} {n.get('dueAt')}" in hushed, 'at': (n.get('sentAt') if k == 'sent' else None) or n.get('dueAt'), 'site': sites.get(n['channelId']) or str(n.get('channelService') or ''), 'text': (n.get('text') or '')[:300],
            'link': n['externalLink'] if str(n.get('externalLink')).startswith('https://') else '', 'say': str((n.get('error') or {}).get('message') or '')[:300]} for k, v in r.items() for n in (e['node'] for e in v['edges'])]
    now = {p['id']: p['at'] for p in out if p['state'] == 'scheduled' and p['at']}   # you can move a post in Buffer, so our own list learns the new time too
    for v in store.vods():
        for c in v['clips']:
            if any(now.get(p.get('post'), p.get('due')) != p.get('due') for p in c['posts']):
                store.change(v['id'], lambda x, cid=c['id']: [p.update(due=now[p['post']]) for p in store.clip_of(x, cid)['posts'] if p.get('post') in now])
    return {'posts': out, 'why': ''}


KNOW = ('query W($i: PostInput!) { post(input: $i) { id status dueAt text channelService metadata { __typename '
        '... on YoutubePostMetadata { title type privacy license madeForKids embeddable notifySubscribers isAiGenerated category { categoryId } } } } }')


def peek(id_, again=False):
    """One waiting post, for the Edit window of the calendar. With again it's one that failed."""
    try:
        r = ask(KNOW, {'i': {'id': id_}})['post']
    except Unsure as e:
        raise Oops(f'{e}. Try again in a bit.')
    if again and r['status'] != 'error':
        raise Oops("That post isn't a failed one anymore. Press Refresh to see what happened to it.")
    if not again and r['status'] != 'scheduled':
        raise Oops("That post isn't waiting anymore, so it can't be changed here. Press Refresh to see what happened to it.")
    if r['channelService'] not in ('tiktok', 'youtube'):
        raise Oops('Only posts for TikTok and YouTube can be changed here. Change this one in Buffer.')
    return r


def edit(id_, text, title, due, again=False):
    """Changes the words, the title or the time of one waiting post. It only sends what is different, and Buffer leaves the rest alone, also the video.
    With again it puts one that failed back in line. It's the same post, so this can't make a second one."""
    was, inp = peek(id_, again), {'id': id_}
    if again and not due:
        raise Oops('Pick a day and a time.')
    meta, same = was.get('metadata') or {}, lambda a, b: (a or '').replace('\r\n', '\n').strip() == (b or '').replace('\r\n', '\n').strip()
    if not same(text, was.get('text')):   # what you didn't touch stays exactly like it was, so clean() only gets new words
        text = clean(text).strip()[:2100]
        if not text:
            raise Oops('Write a few words for it first.')
        inp['text'] = text
    if was['channelService'] == 'youtube':
        new = not same(title, meta.get('title'))
        title = clean(title).strip()[:100] if new else meta.get('title') or ''
        if not title:
            raise Oops('A YouTube video needs a title.')
        if new or 'text' in inp:   # these belong together, so the others go along the way they are
            keep = {k: meta[k] for k in ('type', 'privacy', 'license', 'madeForKids', 'embeddable', 'notifySubscribers', 'isAiGenerated') if meta.get(k) is not None}
            inp['metadata'] = {'youtube': {**keep, 'title': title, 'categoryId': (meta.get('category') or {}).get('categoryId') or '20'}}
    at = lambda x: datetime.datetime.fromisoformat(str(x).replace('Z', '+00:00'))
    if due and (again or not was.get('dueAt') or abs((at(due) - at(was['dueAt'])).total_seconds()) >= 60):   # the window only knows whole minutes
        if at(due) < datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=5):
            raise Oops('Pick a time that is at least 5 minutes from now.')
        inp.update(mode='customScheduled', dueAt=due)
    if len(inp) == 1:
        return {'same': True}
    try:
        r = ask(EDIT, {'i': inp})['editPost']
    except Unsure as e:   # changing it again to the same thing does no harm
        raise Oops(f"{e}. Press Refresh to see if it got the change, or save it again.")
    if not r.get('post'):
        raise Oops(r.get('message') or 'Buffer said no without saying why')
    if again and r['post'].get('status') not in ('scheduled', 'sending'):
        raise Oops("Buffer didn't put that post back in line. Open Buffer and try it there.")
    return {'due': r['post'].get('dueAt')}


def hush(rows, on):
    """Takes failed posts out of the calendar, or puts them back. In Buffer nothing changes. If one fails again at another time, it does show up again."""
    old = [x for x in store.settings()['hushed'] if x not in rows]
    store.save_settings(hushed=(old + rows if on else old)[-300:])


def swap(vid, cid, path, front=None):
    """Puts this version of the clip in the posts that still wait in Buffer. They keep their day and time, so nothing goes out twice.
    One that you deleted in Buffer comes back at the time that it had."""
    s = store.settings()
    clip = store.clip_of(store.load(vid), cid)
    text, have, todo, bad = clean(words_for(clip, s))[:2100], {}, [], []
    try:
        for p in waiting(clip):   # look first, before anything changes
            c = next((c for c in s['channels'] if c['id'] == p['channel']), None)
            if not c:
                bad.append(f"{SITES[p['site']]}: that one isn't connected in DungeonClips anymore, so it keeps the old version.")
                continue
            try:
                how = ask(LOOK, {'i': {'id': p['post']}})['post']['status']
            except Oops as e:
                if not re.search('not.?found', str(e), re.I):
                    raise
                there = [x['node'] for x in ask(LIST, {'i': {'organizationId': s['org'], 'filter': {'status': ['scheduled'], 'channelIds': [c['id']]}}})['posts']['edges']]
                how = 'scheduled' if any(x['id'] == p['post'] for x in there) else 'twice' if any((x['text'] or '').strip() == text.strip() for x in there) else 'gone'
            if how in ('scheduled', 'gone'):
                todo.append((p, c, how))
            else:
                bad.append(f"{SITES[c['site']]}: " + ('you already put it back in Buffer yourself, so I left that one alone.' if how == 'twice' else "it isn't waiting anymore, so it stays as it is."))
        if not todo:
            raise Oops(' '.join(bad) or 'Nothing of this clip is waiting in Buffer.')
        for _, c, _ in todo:
            f = front[0] if front and front[1] and c['site'] in ('tiktok', 'instagram') else path
            if f not in have:
                have[f] = upload(f, s['org'])
    except Unsure as e:
        raise Oops(f'{e}. Nothing was changed, so you can try again.')
    for p, c, how in todo:
        cover = bool(front and front[1] and c['site'] in ('tiktok', 'instagram'))
        video = {'id': have[front[0] if cover else path], **({'metadata': {'thumbnailOffset': front[1]}} if cover and not c['remind'] else {})}
        inp = {'text': text, 'assets': [{'video': video}], **({'metadata': about(clip, c['site'])} if about(clip, c['site']) else {})}
        if how == 'scheduled':   # without a mode, Buffer leaves the time alone
            q, inp = EDIT, {'id': p['post'], **inp}
        else:
            soon = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=5) > datetime.datetime.fromisoformat(p['due'].replace('Z', '+00:00'))
            q, inp = MAKE, {'channelId': c['id'], 'schedulingType': 'notification' if c['remind'] else 'automatic', **({'mode': 'addToQueue'} if soon else {'mode': 'customScheduled', 'dueAt': p['due']}), **inp}
        new = {**p, 'when': datetime.datetime.now().isoformat(timespec='seconds')}
        try:
            r = next(iter(ask(q, {'i': inp}).values()))
            if not r.get('post') and re.search('thumbnail', r.get('message') or '', re.I):
                video.pop('metadata', None)
                r = next(iter(ask(q, {'i': inp}).values()))
            if r.get('post'):
                new.update(post=r['post']['id'], due=r['post'].get('dueAt') or p['due'], say='Buffer has the new version')
            else:
                raise Oops(r.get('message') or 'Buffer said no without saying why')
        except Oops as e:
            bad.append(f"{SITES[c['site']]}: {str(e).rstrip('.')}." + (' The old version is still waiting there.' if how == 'scheduled' else ''))
            continue
        except Unsure as e:
            bad.append(f"{SITES[c['site']]}: {e}. Look in Buffer which version is there.")
            if how == 'scheduled':   # doing this again can't make a second post
                continue
            new.update(state='unsure', say=f'{e}. Look in Buffer to see if it is there before you post it again.')
        store.change(vid, lambda v: (lambda k: k.update(posts=[x for x in k['posts'] if x['channel'] != c['id']] + [new]))(store.clip_of(v, cid)))
    if bad:
        raise Oops(' '.join(bad))
    return store.clip_of(store.load(vid), cid)['posts']


def send(vid, cid, path, channels, mode, due=None, front=None):
    """mode: addToQueue, shareNow or customScheduled. Saves what happened for each place as it goes."""
    s = store.settings()
    clip = store.clip_of(store.load(vid), cid)
    done = {p['channel'] for p in clip['posts'] if p['state'] in ('sent', 'unsure')}
    direct = any(p['channel'] == store.TUBE and not p.get('test') for p in clip['posts'] if p['state'] in ('sent', 'unsure'))   # it's on YouTube already, without Buffer
    todo = [c for c in s['channels'] if c['id'] in channels and c['id'] not in done and c['id'] != store.TUBE and not (direct and c['site'] == 'youtube')]
    if not todo:
        raise Oops('This clip was already sent to those places.')
    text, have = words_for(clip, s), {}

    def asset(site):
        """front is the same video with the thumbnail on the end, and where that is. Only TikTok and Instagram get that one."""
        p, at = front if front and front[1] and site in ('tiktok', 'instagram') else (path, None)
        if p not in have:
            have[p] = upload(p, s['org'])
        return have[p], at
    for c in todo:   # everything is uploaded before the first one goes out
        asset(c['site'])
    for c in todo:
        number, at = asset(c['site'])
        meta = about(clip, c['site'])
        inp = {'channelId': c['id'], 'text': clean(text)[:2100], 'schedulingType': 'notification' if c['remind'] else 'automatic', 'mode': mode, 'assets': [{'video': {'id': number, **({'metadata': {'thumbnailOffset': at}} if at and not c['remind'] else {})}}]}
        if meta:
            inp['metadata'] = meta
        if mode == 'customScheduled':
            inp['dueAt'] = due
        keep = lambda p: store.change(vid, lambda v: (lambda k: k.update(posts=[x for x in k['posts'] if x['channel'] != c['id']] + [{**p, 'channel': c['id'], 'site': c['site'], 'mode': mode, 'when': datetime.datetime.now().isoformat(timespec='seconds')}]))(store.clip_of(v, cid)))
        keep({'state': 'unsure', 'say': 'DungeonClips stopped while it was sending this one. Look in Buffer to see if it is there before you post it again.'})   # in case it closes right now
        try:
            r = ask(MAKE, {'i': inp})['createPost']
            if not r.get('post') and re.search('thumbnail', r.get('message') or '', re.I):   # nothing went out yet, so it can go without the cover
                inp['assets'][0]['video'].pop('metadata', None)
                r = ask(MAKE, {'i': inp})['createPost']
            if r.get('post'):
                p = {'state': 'sent', 'post': r['post']['id'], 'due': r['post'].get('dueAt'), 'say': 'Buffer will remind you on your phone' if c['remind'] else ''}
            else:
                p = {'state': 'no', 'say': r.get('message') or 'Buffer said no without saying why'}
        except Oops as e:
            p = {'state': 'no', 'say': str(e)}
        except Unsure as e:
            p = {'state': 'unsure', 'say': f'{e}. Look in Buffer to see if it is there before you post it again.'}
        keep(p)
    return store.clip_of(store.load(vid), cid)['posts']
