"""Clip Mash: puts clips and videos you saved behind each other, in your order, as one new clip.

Clips from the same VOD go in the way they are, so you can still change everything on them. A finished video, or a clip from another VOD, goes in as a whole video, with its captions already on it.
After that, Claude can look through the VOD for what's missing in the story. The clips you started with always stay.
"""
import json, math, os, re, shutil, time
from . import faces, files, find, fx as extra, learn, render, sounds, store, story, voices
from .find import Oops

FILE = os.path.join(store.SAVES, 'mash.json')   # what's in the Clip Mash section right now
MOST = 8     # clips in one mash
GAP = .2     # a finished video gets a bit of black on both sides, that a cut hides


def folders():
    """Where finished videos are: your save folder, and Downloads for the ones from before you picked another one."""
    return list(dict.fromkeys(os.path.normpath(p) for p in (files.folder(), files.home())))


def found(name):
    """Where a finished video with this name is."""
    all_ = [os.path.join(t, os.path.basename(str(name))) for t in folders()]
    return next((p for p in all_ if os.path.exists(p)), all_[0])


def load():
    try:
        return store.read_json(FILE, lambda d: {'items': [x for x in d['items'] if isinstance(x, dict)], 'want': str(d.get('want') or '')})
    except (OSError, ValueError, KeyError, TypeError):
        return {'items': [], 'want': ''}


def keep(items, want=None):
    """Saves what's in it, in your order."""
    out = []
    for x in items[:MOST]:
        out.append({'file': os.path.basename(str(x['file']))} if x.get('file') else {'vod': str(x['vod']), 'clip': str(x['clip'])})
    with store.lock:   # two clicks at once can't save on top of each other
        store.write_json(FILE, {'items': out, 'want': load()['want'] if want is None else ' '.join(str(want).split())[:600]})


_long = {}


def length(path):
    """How long a video is. Only looked up one time."""
    k = (path, os.path.getmtime(path))
    if k not in _long:
        _long[k] = float(json.loads(find.run([find.tool('ffprobe'), '-v', 'error', '-show_entries', 'format=duration', '-of', 'json', path], timeout=60))['format']['duration'])
    return _long[k]


def state(vs):
    """What's in the section, and the videos you can still put in it."""
    from_ = {os.path.normcase(c['saved']): (v, c) for v in vs for c in v['clips'] if c.get('saved')}
    got, rows, d, all_ = [], [], load(), {}
    for top in folders():
        try:
            for f in os.scandir(top):
                if f.name.lower().endswith('.mp4'):
                    all_.setdefault(f.name.lower(), (-f.stat().st_mtime, f))
        except OSError:
            pass
    for _, f in sorted(all_.values(), key=lambda x: x[0])[:100]:
        v, c = from_.get(os.path.normcase(f.path), (None, None))
        got.append({'file': f.name, 'title': f.name[:-4], **({'vod': v['id'], 'clip': c['id']} if c else {})})
    for x in d['items']:
        if x.get('file'):
            p = found(x['file'])
            try:
                rows.append({**x, 'title': x['file'][:-4], 'long': round(length(p), 2), 'from': 'A video you saved'})
            except (Oops, OSError, ValueError, KeyError):
                rows.append({**x, 'title': x['file'][:-4], 'long': 0, 'from': "This video isn't in your DungeonClips folder anymore", 'gone': 1})
            continue
        v = next((v for v in vs if v['id'] == x.get('vod')), None)
        c = next((c for c in v['clips'] if c['id'] == x.get('clip')), None) if v else None
        rows.append({**x, 'title': c['title'], 'long': round(extra.size(render.keeps(c)), 2), 'len': c['len'], 'from': v['title']} if c else {**x, 'title': 'A clip you deleted', 'long': 0, 'from': 'It is gone from DungeonClips', 'gone': 1})
    return {'items': rows, 'want': d['want'], 'saved': got, 'most': MOST}


def words_in(c):
    ks = render.keeps(c)
    return ' '.join(w[2] for w in c['words'] if any(a <= (w[0] + w[1]) / 2 <= b for a, b in ks))


def words_of(path, base):
    """What's said in a finished video, so Claude knows. Its captions are in the picture already."""
    wav = base + '.wav'
    try:
        find.run([find.tool('ffmpeg'), '-v', 'error', '-y', '-i', path, '-map', '0:a:0', '-ac', '1', '-ar', '16000', '-c:a', 'pcm_s16le', wav])
        return ' '.join(w[2] for w in find.words_of(find.read_sound(wav)))
    finally:
        if os.path.exists(wav):
            os.remove(wav)


def copy_of(r, i):
    """The video for the timeline. If the same one was in a mash before, that copy is still good."""
    name = re.sub(r'[^\w \-]', '', 'Mash ' + r['title'])[:40].strip() + (f' part {i + 1}' if i else '')
    old = os.path.join(faces.OWN, name + '.mp4')
    most = min(59, r['long'] - 59 * i)
    if os.path.exists(old) and os.path.getmtime(old) > os.path.getmtime(r['path']) and abs(length(old) - most) < .3:
        return f'my:{name}.mp4'
    return faces.add_video(name + '.mp4', r['path'], 59 * i, most)


def moved(c, a, b, by, d, cid, n, first):
    """Everything on a clip between a and b, moved along by some seconds. The files of its cutaways get copied. n counts those."""
    tr, go, out = sounds.tracks(c), lambda t: round(t + by, 3), {'fx': [], 'sfx': [], 'parts': []}
    for p in story.spans(c):
        s, e = max(a, p['at']), min(b, p['at'] + p['len'])
        if e - s > .05:
            out['parts'].append({**p, 'at': go(s), 'vod': round(p['vod'] + s - p['at'], 3), 'len': round(e - s, 3)})
    for f in c.get('fx') or []:
        if not a <= f['at'] < b - .05 or tr.get(f.get('tr', 'v2'), {}).get('off') and f['kind'] == 'face' or f['kind'] == 'move' and not first and abs(f['at'] - c['in']) < .3:
            continue
        g = {**f, 'at': go(f['at'])}
        if 'len' in g:
            g['len'] = min(g['len'], b - f['at'])
        if f['kind'] == 'away':
            n += 1
            for e in ('.mp4', '.jpg'):
                if os.path.exists(os.path.join(d, f['f'] + e)):
                    shutil.copyfile(os.path.join(d, f['f'] + e), os.path.join(d, f'{cid}-b{n}{e}'))
            g['f'] = f'{cid}-b{n}'
        out['fx'].append(g)
    for s in c.get('sfx') or []:   # every clip can have its own volume on a track, so that goes into the sounds themselves
        t = tr.get(s['tr']) or tr['a2']
        if a <= s['at'] < b and not t['off']:
            out['sfx'].append({**s, 'at': go(s['at']), 'vol': min(200, round(s['vol'] * t['vol'] / 100))})
    out['speeds'] = [{**r, 'at': go(max(a, r['at'])), 'len': round(min(b, r['at'] + r['len']) - max(a, r['at']), 3)} for r in c.get('speeds') or [] if min(b, r['at'] + r['len']) - max(a, r['at']) > .05]
    out['funs'] = [{**r, 'at': go(max(a, r['at'])), 'len': round(min(b, r['at'] + r['len']) - max(a, r['at']), 3)} for r in c.get('funs') or [] if min(b, r['at'] + r['len']) - max(a, r['at']) > .05]
    out['words'] = [[go(max(a, w[0])), go(min(b, w[1])), *w[2:]] for w in c['words'] if a - .05 <= w[0] < b - .03 and w[1] <= b + .3]
    out['cuts'] = [{'at': go(s), 'len': e - s, 't': q.get('t') or 'none'} for q in c.get('cuts') or [] for s, e in [(max(c['in'], q['at']), min(c['out'], q['at'] + q['len']))] if e - s > .05]
    return out, n


def make(items, want, fill, vid, tell, finished):
    """Puts them behind each other as a new clip in this VOD. finished makes the finished video of a clip. Gives back the clip, and what to say about it."""
    rows, vods = [], {}
    vod = store.load(vid)
    known = {os.path.normcase(c['saved']): (v['id'], c['id']) for v in store.vods() for c in v['clips'] if c.get('saved')}
    for x in items:
        p = found(x['file']) if x.get('file') else None
        if p and os.path.normcase(p) in known:   # it's still in DungeonClips, so then it can stay editable
            x, p = dict(zip(('vod', 'clip'), known[os.path.normcase(p)])), None
        if p:
            if not os.path.exists(p):
                raise Oops(f'"{x["file"][:-4]}" isn\'t in your DungeonClips folder anymore. Take it out of the list.')
            rows.append({'path': p, 'title': os.path.basename(p)[:-4], 'long': length(p)})
            continue
        v = vods.setdefault(x['vod'], store.load(x['vod']))
        c = store.clip_of(v, x['clip'])
        rows.append({'c': c, 'vod': x['vod'], 'title': c['title'], 'long': extra.size(render.keeps(c))})
    if len(rows) < 2:
        raise Oops('Put at least two clips in it first.')
    whole = sum(r['long'] for r in rows)
    if whole > story.MOST + .5:
        raise Oops(f'Together they are {story.clock(whole)} long, and {story.MOST // 60} minutes is the most. Make one of them shorter first.')
    films = [r for r in rows if r.get('vod') != vid]
    for i, r in enumerate(films):
        if 'c' in r:
            tell(f'Making "{r["title"][:40]}" first, because it is from another VOD')
            r.update(path=finished(r['vod'], r['c']['id']), says=words_in(r['c']))
            r['long'] = length(r['path'])
        elif fill:
            tell('Listening to the video you saved')
            r['says'] = words_of(r['path'], os.path.join(store.folder(vid), '~mash'))
    tell('Putting them behind each other')
    own = [r for r in rows if r.get('vod') == vid]
    d, s = store.folder(vid), store.settings()
    rate, w, h = story.size_of(os.path.join(d, own[0]['c']['id'] + '.mp4'))[1:] if own else ('60/1', 1920, 1080)
    x_, y_ = map(int, rate.split('/'))
    grid = lambda t: round(t * x_ / y_) * y_ / x_   # whole pictures, so nothing gets out of step
    inside = sum(r['c']['out'] - r['c']['in'] for r in own) + sum(r['long'] + 2 * GAP + .1 for r in films)
    spare = min(6, (story.LONGEST - 1 - inside) / 2 / max(1, len(own)))
    if spare < .3:
        raise Oops('There is too much cut out of these clips to put them behind each other. Download them first, and then mash the videos you saved.')
    names = {}
    for r in films:   # a video on the timeline is at most a minute, so a longer one goes in as two
        names[id(r)] = [copy_of(r, i) for i in range(math.ceil((r['long'] - .5) / 59))]
    args, graph, off, n, clip, was = [], [], 0, 0, {'fx': [], 'sfx': [], 'parts': [], 'words': [], 'cuts': [], 'speeds': [], 'funs': []}, None
    top_ = max([int(c['id'][1:]) for c in store.load(vid)['clips']] + [store.load(vid).get('top') or 0]) + 1
    cid = f'c{top_}'
    store.change(vid, lambda v: v.update(top=max(v.get('top') or 0, top_)))   # nothing else gets this number now
    out = os.path.join(d, cid + '.mp4')
    try:
        for i, r in enumerate(rows):
            if r in own:
                c = r['c']
                p = os.path.join(d, c['id'] + '.mp4')
                a, b = grid(max(0, c['in'] - spare)), grid(min(c['len'], c['out'] + spare))
                b = min(b, story.size_of(p)[0])
                new, n = moved(c, a, b, off - a, d, cid, n, not i)
                s_, e_ = off + c['in'] - a, off + min(b, c['out']) - a
                if i and s_ - was < .12:   # there always has to be a cut between two
                    s_ = was + .12
                k = len([z for z in args if z == '-i'])
                args += ['-i', p]
                graph.append(f'[{k}:v]trim={a:.6f}:{b:.6f},setpts=PTS-STARTPTS,fps={rate},scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:-1:-1,setsar=1,format=yuv420p[v{i}];'
                             f'[{k}:a]atrim={a:.6f}:{b:.6f},asetpts=PTS-STARTPTS,aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,apad=whole_dur={b - a:.6f}[a{i}]')
                size = b - a
            else:
                size = grid(r['long'] + 2 * GAP + .05)
                s_, e_ = off + GAP, off + GAP + r['long']
                graph.append(f'color=black:s={w}x{h}:r={rate}:d={size:.6f},setsar=1,format=yuv420p[v{i}];anullsrc=r=48000:cl=stereo,atrim=0:{size:.6f},aformat=sample_fmts=fltp:channel_layouts=stereo[a{i}]')
                fx = []
                for j, f in enumerate(names[id(r)]):
                    loud = (sounds.about(f) or {}).get('gain') or 1
                    fx.append({'kind': 'face', 'at': round(s_ + 59 * j, 3), 'len': round(min(59, r['long'] - 59 * j), 3), 'f': f, 'x': .5, 'y': .5, 'size': render.W, 'pop': False, 'from': 0, 'vol': min(200, round(100 / loud)), 'tr': 'v2', 'whole': 1})
                new = {'fx': fx, 'sfx': [], 'words': [], 'cuts': [], 'speeds': [], 'funs': [], 'parts': [{'at': round(off, 3), 'vod': 0, 'len': round(size, 3), 'film': 1, 'name': r['title'][:100], 'says': r.get('says', '')[:3000]}]}
            for key in clip:
                clip[key] += new[key]
            if i:
                clip['cuts'].append({'at': was, 'len': s_ - was, 't': 'whip', 'join': 1})
            else:
                first = s_
            was, off = e_, off + size
        enc = ['-c:v', 'h264_amf', '-quality', 'quality', '-rc', 'cqp', '-qp_i', '20', '-qp_p', '22'] if find.encoder() else ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '17']
        code = ';'.join(graph) + ';' + ''.join(f'[v{i}][a{i}]' for i in range(len(rows))) + f'concat=n={len(rows)}:v=1:a=1[v][a]'
        find.run([find.tool('ffmpeg'), '-v', 'error', '-y', *args, '-filter_complex', code, '-map', '[v]', '-map', '[a]', *enc, '-pix_fmt', 'yuv420p', '-g', '60', '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-movflags', '+faststart', out], timeout=600)
        long = round(min(off, story.size_of(out)[0]), 3)
        find.run([find.tool('ffmpeg'), '-v', 'error', '-y', '-skip_frame', 'nokey', '-i', out, '-vf', f'fps=16/{long:.3f},scale=112:63,tile=16x1', '-frames:v', '1', '-q:v', '4', out[:-4] + '.jpg'])
        peaks = find.bumps(voices.sound_of(vid, cid))
        lead = own[0]['c'] if own else None
        look = dict(lead['look'] if lead else s['look'])
        if films:   # those have a title on them already
            look['titleon'] = False
        if rows[-1] in films:
            look['tag'] = False
        joins, rest = [q for q in clip['cuts'] if q.get('join')], sorted((q for q in clip['cuts'] if not q.get('join')), key=lambda q: -q['len'])
        fx = sorted(clip['fx'], key=lambda f: not (f['kind'] == 'away' or f.get('whole')))[:60]   # if it's too much, the pieces of video stay
        said = [r['title'] for r in rows]
        some = [r['c'] for r in rows if 'c' in r]
        new = {'id': cid, 'peaks': peaks, 'at': lead['at'] if lead else 0, 'len': long, 'in': round(first, 2), 'out': round(min(long, was), 2), 'parts': clip['parts'], 'words': sorted(clip['words'], key=lambda q: q[0]), 'timed': 1,
               'speeds': extra.clean_speeds(clip['speeds'], long), 'funs': extra.clean_funs(clip['funs'], long), 'fx': faces.clean(faces.lanes(fx), long), 'sfx': sounds.clean(clip['sfx'], long), 'cuts': faces.clean_cuts(sorted((joins + rest)[:40], key=lambda q: q['at']), long),
               'tracks': sounds.clean_tracks([t for t in sounds.tracks(lead).values() if t['id'] == 'a1']) if lead else [], 'hook': (lead.get('hook') or '') if rows[0] in own else '', 'title': said[0][:100], 'caption': next((c['caption'] for c in some if c.get('caption')), ''),
               'hashtags': list(dict.fromkeys(h for c in some for h in c.get('hashtags') or []))[:6], 'why': ('Clip Mash of ' + ', then '.join(f'"{t[:60]}"' for t in said))[:300], 'warn': ' '.join(dict.fromkeys(c['warn'] for c in some if c.get('warn')))[:240],
               'score': max([c.get('score') or 0 for c in some] or [70]), 'look': look, 'fitted': True, 'posts': [], 'mash': len(rows), 'edited': time.time()}
        learn.made(new, True)
        store.change(vid, lambda v: v['clips'].append(new))
    except BaseException:
        for x in os.listdir(d):
            if re.match(cid + r'[.\-]', x):
                os.remove(os.path.join(d, x))
        raise
    if not fill:
        return cid, 'Your clips are one clip now. You can change everything on it, and the ones you started with are still there.'
    try:
        r = story.weave(vid, cid, want, tell)
        return cid, r['say']
    except find.Stopped:
        return cid, "You stopped Claude, so it's only your clips behind each other."
    except Oops as e:
        return cid, f"Your clips are one clip now, but looking for the rest didn't work. {e}"
