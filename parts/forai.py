"""For other AIs. They start ai.py, and that one gets everything from here.

An AI can look at everything, cut, edit, and make the video file. It can't post, delete, or change your settings and accounts, and Undo takes back what it did to a clip.
"""
import base64, contextlib, itertools, json, os, re, subprocess, sys, threading, time, tomllib
from . import chat, faces, feel, files, find, fx, render, sharper, sounds, speak, store, story, thumbs, tricks, voices

Oops = find.Oops
WAIT = 40          # seconds that an answer can take. Some AIs give up after a minute, so what takes longer goes on by itself, and they ask again
MANY = 60_000      # letters of a transcript in one go
NAME = 'dungeonclips'
AI = os.path.join(store.HERE, 'parts', 'ai.py')
jobs, count, log = {}, itertools.count(1), lambda e: None


def app():
    from . import app as a   # it reads this file first
    return a


def clip(b):
    if b['clip'] == store.FULL:
        raise Oops('That only works on clips, not on the whole stream.')
    v = store.load(b['vod'])
    c = next((c for c in v['clips'] if c['id'] == b['clip']), None)
    if not c:
        raise Oops(f"There is no clip {b['clip']} in that VOD. It has: {', '.join(c['id'] for c in v['clips']) or 'none'}.")
    return v, c


def vod(vid):
    try:
        return store.load(str(vid))
    except (OSError, ValueError, KeyError):
        raise Oops(f'There is no VOD {vid}. Get the ids with list_vods.')


# ---------- LOOKING ----------
def about():
    a, s = app(), store.settings()
    return {'version': a.VERSION, 'streamer': store.me(), 'live_now': speak.live(), 'claude_is_on_this_pc': bool(find.find_claude()), 'claude_picks_moments': s['claude'], 'posts_the_best_clips_by_itself': s['autopost'],
            'new_clips_may_get': {k[2:]: s[k] for k in tricks.SWITCHES}, 'rules_of_the_streamer': s['notes'], 'ai_voices': bool(speak.model_of('ready') or speak.model_of('copy')), 'makes_pictures_sharper': sharper.program(),
            'videos_go_to': files.folder(), 'working_on': [{'vod': v, 'what': (a.work.get(v) or {}).get('say') or 'waiting'} for v in list(a.queue)]}


def state(v):
    w = app().work.get(v['id']) or {}
    here = lambda n: os.path.exists(os.path.join(store.folder(v['id']), n))
    return {'id': v['id'], 'title': v['title'], 'game': v.get('game') or '', 'length': story.clock(v['length'] or 0), 'seconds': round(v['length'] or 0), 'state': 'working' if v['id'] in app().queue else v['state'], **({'doing': w['say'], 'part_done': w.get('part', 0)} if w.get('say') else {}),
            **{k: v[k] for k in ('note', 'tip') if v.get(k)}, 'has_transcript': here('said.json'), 'has_chat': chat.load(v['id']) is not None, 'clips': len(v['clips'])}


def short(v, c):
    a, key = app(), (v['id'], c['id'])
    return {'id': c['id'], 'title': c['title'], **({'hook': c['hook']} if c.get('hook') and c['look'].get('opener') else {}), 'seconds': round(faces.fx_size(render.keeps(c)), 1), 'in_the_stream_at': story.clock(story.in_vod(c, c['in'])), 'why': c.get('why') or '', **{k: c[k] for k in ('warn', 'problem') if c.get(k)},
            'last_change': c.get('say') or '', **({'busy': a.doing.get(key) or 'working'} if key in a.busy or key in a.telling else {}), **({'video': c['saved']} if c.get('saved') and os.path.exists(c['saved']) else {}), 'posted': any(p.get('state') == 'sent' for p in c.get('posts') or [])}


def seconds(x, other):
    """83.5, "83.5" or "1:02:30"."""
    if x is None or x == '':
        return other
    with contextlib.suppress(ValueError, TypeError):
        t = 0.
        for part in str(x).strip().split(':'):
            t = t * 60 + float(part)
        if 0 <= t < 1e6:
            return t
    raise Oops(f'{x} is not a time. Use seconds, like 83.5, or a time like 1:02:30.')


def transcript(b):
    vod(b['vod'])
    a, z, out, n, more = seconds(b.get('start'), 0), seconds(b.get('end'), 1e6), [], 0, None
    for s, e, text in story.said(b['vod']):
        if e <= a or s >= z:
            continue
        row = f'{s:.0f}s {story.clock(s)} {text.strip()}'
        n += len(row) + 1
        if n > MANY:
            more = round(s)
            break
        out.append(row)
    return {'words': '\n'.join(out), **({'goes_on_at': more} if more else {})}


def whole(b):
    """Everything about one clip, and its edit in the same shape that edit_clip takes."""
    v, c = clip(b)
    who, here = {p['id']: p['name'] for p in voices.people()}, faces.heard(v['id'], c)
    said = {f['f']: q for f in c.get('fx') or [] if f['kind'] == 'face' and (q := chat.about(f['f']))}
    return {**short(v, c), 'vod': v['id'], 'file_seconds': c['len'], 'words': faces.told(c, -1, c['len'] + 1, who, True), 'how_to_read_the_words': 'number|second it starts|word. The seconds are the ones in the file, the same as in edit.',
            'chat': [f"{i}|{r[0]:.0f}s|{r[1]}: {' '.join(chat.plain(r[3]).split())[:240]}" for i, r in enumerate(here)], 'messages_on_the_clip': {f: f"{q['n'] or q['s']}: {chat.plain(q['p'])}" for f, q in said.items()}, 'edit': faces.now_of(c)[0]}


def helped():
    """What everything in an edit means. It's what the app tells Claude too."""
    text = find.personal(faces.CHANGE)
    a, z = text.index('All times are seconds'), text.index('story: you can use')
    return {'edit': text[a:z].replace('QUOTEY', '.2 to .65').replace("You can't make new ones here.", 'add_from_stream makes new ones.'), 'say': 'one or two short sentences for the streamer about what you changed. They see it under the clip.',
            'how_it_works': 'Give edit_clip only the parts that have to change. In edit, a list takes the place of the whole old list, so give back the ones that have to stay, exactly the way get_clip gave them. In add, the things go in next to what is there. Parts like captions, colors and voice only change what you name.',
            'can_be_left_out': USUAL, 'emote_height': 'y is .74 in stack, .33 in bubble, .42 in fill and .84 in blur, so an emote is not on top of the captions.'}


def choices(b):
    kind = b['kind']
    if kind == 'emotes':
        have = faces.names() + faces.own()
        feel.learn(have, faces.path)
        return {'emotes': {n: t or os.path.splitext(n.removeprefix('my:'))[0] for n, t in feel.every(have).items()}}
    if kind == 'sounds':
        sounds.measure()
        return {'sounds': sounds.shelf(True)}
    if kind == 'voices':
        return {'voices': tricks.cast(), 'empty': 'Leave voice empty, and every name in chat gets its own voice.'}
    raise Oops('kind can be emotes, sounds or voices. The rest is in edit_help.')


def see(b):
    """Pictures of a clip, for an AI that can look at them."""
    v, c = clip(b)
    d, at = store.folder(v['id']), [seconds(x, 0) for x in (b.get('at') or [])[:6]]
    if b.get('finished'):
        src = os.path.join(d, c['id'] + '-done.mp4')
        if not os.path.exists(src) or os.path.getmtime(src) < (c.get('edited') or 0):
            raise Oops('There is no finished video of this version yet. Use make_video first.')
        size, long = 'scale=-2:960', faces.lasts(src)
        at = at or [long * (i + .5) / 4 for i in range(4)]
    else:
        src, size, long = os.path.join(d, c['id'] + '.mp4'), 'scale=960:-2', c['len']
        if not at:
            return {'pictures': [{'what': 'The kept part from start to end. The number on every picture is its second in the finished video.', 'jpg': p['source']['data']} for p in story.pictures(v['id'], c)]}
    out = []
    for t in at:
        t = min(t, max(0, long - .1))
        r = find.start([find.tool('ffmpeg'), '-v', 'error', '-ss', f'{t:.2f}', '-i', src, '-an', '-frames:v', '1', '-vf', size, '-q:v', '5', '-f', 'mjpeg', '-'], encoding=None, errors=None, creationflags=speak.soft, timeout=60).stdout
        if r:
            out.append({'what': f"{t:.1f}s in the {'finished video' if b.get('finished') else 'file'}", 'jpg': base64.b64encode(r).decode()})
    return {'pictures': out}


# ---------- AN EDIT FROM ANOTHER AI ----------
USUAL = {'cuts': {'transition': 'none'}, 'emotes': {'len': 1.7, 'x': .5, 'size': 500, 'track': 2, 'pop': True, 'keys': []}, 'zooms': {'len': 2}, 'zoom_ins': {'len': 2, 'on': 'all', 'x': .5, 'y': .5, 'size': 1.3, 'in_time': .2, 'out_time': .2},
         'sounds': {'len': 0, 'volume': 100, 'fade_in': 0, 'fade_out': 0, 'track': 2}, 'quotes': {'line': -1, 'name': '', 'text': '', 'style': 'card', 'len': 0, 'x': .5, 'read': False}, 'freezes': {'seconds': 1},
         'read_aloud': {'voice': '', 'volume': 100}, 'voice_lines': {'id': '', 'voice': '', 'volume': 100}, 'sharper': {'on': True, 'kind': 'auto'}}   # what an AI can leave out
SHAPE = {k: s for k, s in faces.CHANGED['properties']['clips']['items']['properties'].items() if k not in ('story', 'remember')}


def fits(x, s, where):
    """Checks what an AI sent, and says exactly what's wrong with it."""
    kind = s['type']
    good = {'number': isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and abs(x) < 1e7, 'integer': isinstance(x, int) and not isinstance(x, bool), 'string': isinstance(x, str), 'boolean': isinstance(x, bool), 'array': isinstance(x, list), 'object': isinstance(x, dict)}[kind]
    if not good:
        raise Oops(f"{where} has to be a {'list' if kind == 'array' else kind}.")
    if 'enum' in s and x not in s['enum']:
        raise Oops(f"{where} can be: {', '.join(s['enum'])}.")
    if kind == 'array':
        for i, y in enumerate(x):
            fits(y, s['items'], f'{where}[{i}]')
    if kind == 'object':
        if (no := [k for k in x if k not in s['properties'] and k != 'shows']):
            raise Oops(f"{where} has no {no[0]}. It has: {', '.join(s['properties'])}.")
        if (no := [k for k in s['required'] if k not in x]):
            raise Oops(f"{where} still needs {', '.join(no)}.")
        for k, y in x.items():
            if k in s['properties']:
                fits(y, s['properties'][k], f'{where}.{k}')


def changed(vid, cid, new, add, clean_look, tell=lambda say: None):
    """Another AI edits a clip. new are the parts of the edit that it gives back, and add are things that go in next to what's there. The rest stays."""
    c = store.clip_of(store.load(vid), cid)
    sounds.measure()
    have = faces.now_of(c)[0]
    p = {**have, 'fixes': [], 'lively': [], 'quotes': [], 'story': '', 'say': '', 'remember': ''}
    low = {'emotes': faces.FACEY[c['look']['layout']], 'quotes': faces.QUOTEY[c['look']['layout']]}
    for more, parts in ((False, new), (True, add)):
        for k, x in parts.items():
            if k not in SHAPE:
                raise Oops(f"An edit has no {k}. It has: {', '.join(SHAPE)}.")
            if SHAPE[k]['type'] == 'array' and isinstance(x, list):
                x = [{**USUAL.get(k, {}), **({'y': low[k]} if k in low else {}), **y} if isinstance(y, dict) else y for y in x]
            elif SHAPE[k]['type'] == 'object' and isinstance(x, dict):
                x = {**p[k], **x}
            fits(x, SHAPE[k], k)
            p[k] = p[k] + x if more and SHAPE[k]['type'] == 'array' else x
    all_, there = faces.names() + faces.own(), [f.get('f') for f in c.get('fx') or []]
    if (no := next((f['name'] for f in p['emotes'] if f['name'] not in all_ and f['name'] not in there), None)):
        raise Oops(f'There is no emote called {no}. Use the exact name from the list of emotes.')
    if (no := next((s['name'] for s in p['sounds'] if not sounds.about(s['name']) and s['name'] not in [y['name'] for y in have['sounds']]), None)):
        raise Oops(f'There is no sound called {no}. Use the exact name from the list of sounds.')
    if (no := next((x['quote'] for x in p['read_aloud'] if x['quote'] not in there), None)):
        raise Oops(f'There is no message called {no} on this clip. Use the name from emotes, or put it in quotes with read on true.')
    if (no := next((x['voice'] for x in (*p['read_aloud'], *p['voice_lines']) if x['voice'] and not tricks.who_talks(x['voice'])), None)):
        raise Oops(f'There is no voice called {no}. Use an id from the list of voices, or leave it empty.')
    return faces.put(vid, cid, c, p, faces.heard(vid, c), clean_look, tell)


# ---------- DOING ----------
def calm(b, what):
    if speak.live() and not b.get('while_live'):
        raise Oops(f"The streamer is live right now, and {what} makes this PC work hard. Ask them first. If they're fine with it, do it again with while_live on true.")


@contextlib.contextmanager
def alone(b):
    """Nothing else works on the clip while this is on, and the page shows that it's busy."""
    a, key = app(), (b['vod'], b['clip'])
    if (b['vod'], '*') in a.busy or b['vod'] in a.queue:
        raise Oops("DungeonClips is still working on that VOD. Wait until that's done.")
    if key in a.busy:
        raise Oops('That clip is being made into a video right now. Wait until it is done.')
    a.busy.add((b['vod'], '*'))
    a.telling.add(key)
    try:
        yield lambda say: a.doing.__setitem__(key, say)
    finally:
        a.busy.discard((b['vod'], '*'))
        a.telling.discard(key)
        a.doing.pop(key, None)


def edited(b, **more):
    v, c = clip(b)
    return {**more, 'clip': short(v, c), 'edit': faces.now_of(c)[0]}


def edit(b):
    clip(b)
    new, add = dict(b.get('edit') or {}), dict(b.get('add') or {})
    if b.get('say'):
        new['say'] = str(b['say'])
    if not {*new, *add} - {'say'}:
        raise Oops('There is nothing in that edit. edit_help tells what can be in it.')
    with alone(b) as tell:
        r = changed(b['vod'], b['clip'], new, add, app().clean_look, tell)
    return edited(b, **({'did_not_work': r['trouble']} if r['trouble'] else {}))


def ask(b):
    clip(b)
    r = app().do_ask({'vod': b['vod'], 'clip': b['clip'], 'want': b['want']})
    return edited(b, answer=r['say'], **({'new_rule_for_all_clips': r['rule']} if r.get('rule') else {}))


def extras(b):
    clip(b)
    what, a = b['what'], app()
    if what == 'emotes':
        n = a.do_match(b)['n']
    elif what == 'captions':
        n = sum(x for x in a.do_lively(b).values() if isinstance(x, int))
    elif what in ('sounds', 'zooms', 'chat', 'effects'):
        n = a.do_spice(b)['n']
    else:
        raise Oops('what can be sounds, zooms, chat, effects, emotes or captions.')
    return edited(b, put_in=n)


def dress(b):
    v = vod(b['vod'])
    if b.get('clip'):
        clip(b)
    n = app().do_dress(b)['n']
    return edited(b, edited=n) if b.get('clip') else {'edited': n, 'clips': [short(v, c) for v in [vod(b['vod'])] for c in v['clips']]}


def part(b):
    clip(b)
    app().do_part({**b, 'start': seconds(b['start'], 0), 'len': b['length'], 'at': b.get('at') or 0})
    return edited(b)


def line(vid, go):
    """Puts work on a VOD in the line, waits for it, and gives back the clips that are new."""
    a, had = app(), {c['id'] for c in vod(vid)['clips']}
    go()
    while vid in a.queue:
        time.sleep(.4)
    v = vod(vid)
    return {'new_clips': [short(v, c) for c in v['clips'] if c['id'] not in had], **({'note': v['tip']} if v.get('tip') else {}), **({'problem': v['note']} if v['state'] == 'broken' else {})}


def cut(b):
    a, v, picks = app(), vod(b['vod']), []
    calm(b, 'cutting clips')
    if b['vod'] in a.queue or v['state'] in ('waiting', 'working'):
        raise Oops("It's still working on that one. Wait until it's done.")
    for i, m in enumerate(b['moments'][:20]):
        s, e = seconds(m.get('start'), None), seconds(m.get('end'), None)
        if s is None or e is None or not 3 <= e - s <= story.MOST:
            raise Oops(f'Moment {i + 1} needs a start and an end that are 3 to {story.MOST} seconds apart.')
        if v['length'] and e > v['length'] + 1:
            raise Oops(f"Moment {i + 1} is past the end. The stream is {story.clock(v['length'])} long.")
        picks.append({'start': s, 'end': e, 'title': ' '.join(str(m.get('title') or '').split())[:100], 'caption': str(m.get('caption') or '')[:300], 'hashtags': [str(h) for h in (m.get('hashtags') or [])[:6]], 'why': ' '.join(str(m.get('why') or '').split())[:240], 'edit': bool(b.get('edit', True))})
    if not picks:
        raise Oops('Give at least one moment.')

    def go():
        store.change(b['vod'], lambda v: v.update(state='waiting', want='=', picks=picks, tip=''))
        with a.wake:
            a.queue.append(b['vod'])
            a.wake.notify()
    return line(b['vod'], go)


def hunt(b):
    calm(b, 'getting new clips')
    if b.get('stories'):
        return line(b['vod'], lambda: app().do_stories({'vod': b['vod'], 'want': b.get('want') or ''}))
    return line(b['vod'], lambda: app().do_resample({'vod': b['vod'], 'want': b['want']}))


def video(b):
    a, key = app(), (b['vod'], b['clip'])
    clip(b)
    calm(b, 'making a video')
    a.do_download({'vod': b['vod'], 'clip': b['clip']})
    while key in a.busy:
        time.sleep(.4)
    c = clip(b)[1]
    if c.get('problem') and not c.get('saved'):
        raise Oops(c['problem'])
    return {'video': c.get('saved') or '', **({'problem': c['problem']} if c.get('problem') else {})}


def add(b):
    calm(b, 'going through a stream')
    s = store.settings()
    if s['autopost'] and not b.get('post_anyway') and not b.get('only_archive'):
        raise Oops(f"Auto-post is on, so the best {s['autocount']} clips would go out by themselves when this one is done. Ask the streamer first. If they're fine with that, do it again with post_anyway on true, or use only_archive.")
    r = app().do_add({'src': b['src'], 'whole': bool(b.get('only_archive'))})
    return {'vod': r['id'], 'was_there_already': r['had'], 'next': 'It works on this by itself, and a long stream can take an hour or more. get_vod tells how far it is.'}


def thumb(b):
    v, c = clip(b)
    a, new = app(), {k: b[k] for k in ('at', 'words') if b.get(k) is not None}
    if new:
        store.change_clip(v['id'], c['id'], thumb=a.picked({**new, **({'at': seconds(new['at'], 0)} if 'at' in new else {})}, c.get('thumb')))
    with open(thumbs.make(v['id'], c['id'])['file'], 'rb') as f:
        return {'pictures': [{'what': 'The thumbnail', 'jpg': base64.b64encode(f.read()).decode()}]}


def undo(b):
    clip(b)
    with alone(b):
        faces.step(b['vod'], b['clip'], not b.get('redo'))
    return edited(b)


SLOW = {'edit': edit, 'ask': ask, 'extras': extras, 'dress': dress, 'part': part, 'cut': cut, 'hunt': hunt, 'video': video, 'see': see, 'thumb': thumb}


def start(b):
    i = f'j{next(count)}'
    j = jobs[i] = {'what': b['do'], 'done': threading.Event(), 'out': None, 't': time.time()}

    def go():
        try:
            j['out'] = SLOW[b['do']](b)
        except Oops as e:
            j['out'] = {'e': str(e)}
        except Exception as e:
            log(e)
            j['out'] = {'e': f"That didn't work ({type(e).__name__}: {str(e)[:160]})."}
        j['done'].set()
    for k in [k for k, x in jobs.items() if x['done'].is_set() and time.time() - x['t'] > 3600]:
        jobs.pop(k, None)
    threading.Thread(target=go, daemon=True).start()
    return wait(i)


def wait(i):
    j = jobs.get(str(i))
    if not j:
        raise Oops(f"There is no job {i}. DungeonClips was closed in between, or it's too long ago.")
    if j['done'].wait(WAIT):
        return j['out']
    return {'still_working': True, 'job': i, 'for_seconds': round(time.time() - j['t']), 'next': 'Use check_job with this job to get the answer.'}


# ---------- WHICH AIS KNOW IT ----------
def python():
    """The one with a console, because the AIs talk to it through that."""
    p = os.path.join(os.path.dirname(sys.executable), 'python.exe')
    return p if os.path.exists(p) else sys.executable


CODEX = lambda: os.path.join(os.environ.get('CODEX_HOME') or os.path.join(os.path.expanduser('~'), '.codex'), 'config.toml')
CLAUDE = lambda: os.path.join(os.environ.get('CLAUDE_CONFIG_DIR') or os.path.expanduser('~'), '.claude.json')
BLOCK = re.compile(r'(?ms)^\[mcp_servers\.' + NAME + r'(?:\.[^\]]*)?\][^\n]*\n(?:(?!^\s*\[).*\n?)*')


def linked():
    out = {'claude': None, 'codex': None}   # None when that AI isn't on this PC
    if find.find_claude():
        out['claude'] = False
        with contextlib.suppress(OSError, ValueError, AttributeError), open(CLAUDE(), encoding='utf-8') as f:
            out['claude'] = NAME in (json.load(f).get('mcpServers') or {})
    if os.path.isdir(os.path.dirname(CODEX())):
        out['codex'] = False
        with contextlib.suppress(OSError, ValueError), open(CODEX(), 'rb') as f:
            out['codex'] = NAME in (tomllib.load(f).get('mcp_servers') or {})
    return {**out, 'copy': json.dumps({'mcpServers': {NAME: {'command': python(), 'args': [AI]}}}, indent=2), 'line': f'"{python()}" "{AI}"'}


def link(which, on):
    """Tells an AI on this PC about DungeonClips, or takes that back. Only when you press the button."""
    if which == 'claude':
        exe = find.find_claude()
        if not exe:
            raise Oops("Claude Code isn't on this computer.")
        how = lambda *x: subprocess.run([exe, 'mcp', *x], capture_output=True, encoding='utf-8', errors='replace', timeout=60, creationflags=find.QUIET, cwd=store.SAVES)
        how('remove', '--scope', 'user', NAME)
        if on:
            r = how('add', '--scope', 'user', NAME, '--', python(), AI)
            if r.returncode:
                raise Oops(f"Claude Code didn't take it: {(r.stderr or r.stdout).strip()[:200]}")
    elif which == 'codex':
        p, text = CODEX(), ''
        if not os.path.isdir(os.path.dirname(p)):
            raise Oops("Codex isn't on this computer.")
        try:
            with open(p, encoding='utf-8', newline='') as f:
                text = f.read()
            tomllib.loads(text)
        except FileNotFoundError:
            pass
        except (OSError, ValueError):
            raise Oops("I can't read the settings of Codex, so I left them alone.")
        end = '\r\n' if '\r\n' in text else '\n'
        new = BLOCK.sub('', text.replace('\r\n', '\n'))
        if on:
            new = new.rstrip('\n') + ('\n\n' if new.strip() else '') + f'[mcp_servers.{NAME}]\ncommand = {json.dumps(python())}\nargs = [{json.dumps(AI)}]\ntool_timeout_sec = 120\n'
        have = lambda t: {k: v for k, v in (tomllib.loads(t).get('mcp_servers') or {}).items() if k != NAME}
        if have(new) != have(text) or {k: v for k, v in tomllib.loads(new).items() if k != 'mcp_servers'} != {k: v for k, v in tomllib.loads(text).items() if k != 'mcp_servers'}:
            raise Oops("I couldn't put it in the settings of Codex without touching something else, so I left them alone.")
        if text:
            with open(p + '.before-' + NAME, 'w', encoding='utf-8', newline='') as f:
                f.write(text)
        with open(p + '.new', 'w', encoding='utf-8', newline='') as f:
            f.write(new.replace('\n', end))
        store.put(p + '.new', p)
    else:
        raise ValueError(which)
    return linked()


def do(b):
    what = b['do']
    if what in SLOW:
        return start(b)
    if what == 'job':
        return wait(b['job'])
    if what == 'about':
        return about()
    if what == 'vods':
        return {'vods': [state(v) for v in store.vods()]}
    if what == 'vod':
        v = vod(b['vod'])
        return {**state(v), 'clips': [short(v, c) for c in v['clips']]}
    if what == 'said':
        return transcript(b)
    if what == 'search':
        vod(b['vod'])
        return {'found': [{'second': r[0], 'at': story.clock(r[0]), 'words': r[1]} for r in story.search(b['vod'], b['words'])['rows']]}
    if what == 'clip':
        return whole(b)
    if what == 'help':
        return helped()
    if what == 'choices':
        return choices(b)
    if what == 'add':
        return add(b)
    if what == 'undo':
        return undo(b)
    if what == 'linked':
        return linked()
    if what == 'link':
        return link(str(b['which']), bool(b['on']))
    raise ValueError(what)
