"""Puts a clip in a folder that other video editors can open: the cuts, speeds, sounds and emotes as a timeline (.xml), the captions (.srt), and every file it uses."""
import json, os, re, shutil
from . import faces, files, find, fx, render, sounds, speak, store

PICS = ('.png', '.jpg', '.jpeg', '.gif', '.mp4', '.mov', '.webm')


def look_at(path):
    """How big a file is, how long, how many pictures a second, and if it has sound."""
    out = {'w': 0, 'h': 0, 'fps': 0, 'long': 0, 'sound': False}
    got = json.loads(find.run([find.tool('ffprobe'), '-v', 'error', '-show_entries', 'stream=codec_type,width,height,avg_frame_rate:format=duration', '-of', 'json', path]))
    for s in got.get('streams') or []:
        if s['codec_type'] == 'video' and not out['w']:
            a, b = (s.get('avg_frame_rate') or '0/1').split('/')
            out.update(w=s['width'], h=s['height'], fps=float(a) / float(b) if float(b) else 0)
        out['sound'] = out['sound'] or s['codec_type'] == 'audio'
    out['long'] = float((got.get('format') or {}).get('duration') or 0)
    return out


def fresh(top, name):
    """A new folder. It never goes over one that's there already."""
    n, to = 1, os.path.join(top, name)
    while os.path.exists(to):
        n += 1
        to = os.path.join(top, f'{name} {n}')
    os.makedirs(to)
    return to


def lines(words, most=7):
    """The captions as (from, to, words)."""
    out, now = [], []
    for w in words:
        if now and (len(now) >= most or w[0] - now[-1][1] > .35 or now[-1][2][-1:] in '.!?'):
            out.append(now)
            now = []
        now.append(w)
    out += [now] if now else []
    ends = [q[0][0] for q in out[1:]] + [1e9]
    return [(q[0][0], min(max(q[-1][1], q[0][0] + .3), n), ' '.join(w[2] for w in q)) for q, n in zip(out, ends)]


def rows(things):
    """Things that are on at the same time go on tracks of their own."""
    out = []
    for c in sorted(things, key=lambda c: c['at']):
        t = next((t for t in out if t[-1]['at'] + t[-1]['len'] <= c['at'] + .001), None)
        if t is None:
            out.append(t := [])
        t.append(c)
    return out


def voice_name(s):   # what a voice said, and not only a number
    a = speak.about(s['f']) if s['f'].startswith('tts:') else None
    return files.good_name(f"{a.get('by', 'Voice')} {a.get('text', '')}"[:48]) + '.wav' if a else ''


def pack(vid, cid):
    v = store.load(vid)
    c, d = store.clip_of(v, cid), store.folder(vid)
    to = fresh(files.ready(), files.good_name(c['title']) + ' for Premiere')
    have = {}

    def bring(src, name=''):   # copies a file one time, and says what's in it
        if src not in have:
            base, end = os.path.splitext(name or os.path.basename(src))
            n, p = 1, os.path.join(to, base + end)
            while os.path.exists(p):
                n += 1
                p = os.path.join(to, f'{base} {n}{end}')
            shutil.copyfile(src, p)
            have[src] = {'path': p, **look_at(p)}
        return have[src]
    raw = os.path.join(d, cid + '.mp4')
    film = bring(fx.heard(d, c), 'Raw clip.mp4')
    segs = render.keeps(c)
    m, W, H = render.mapper(segs), render.W, render.H
    end, w, h = m(c['out']), film['w'], film['h']
    lay, two = render.boxes(c['look'], w, h), c['look']['layout'] in ('stack', 'bubble')
    kind, camh, k = c['look']['layout'], c['look']['camh'], c['look']
    if kind == 'stack':
        parts = [(lay['game'], (0, H - lay['game'][2], W, lay['game'][2])), (lay['camera'], (0, 0, W, lay['camera'][2]))]
    elif kind == 'bubble':
        parts = [(lay['game'], (0, 0, W, H)), (lay['camera'], (k['bx'], k['by'], k['bub'], k['bub']))]
    else:
        g = lay['game']
        parts = [(g, ((W - g[1]) / 2, (H - g[2]) / 2, g[1], g[2]))]
    vids, voice = [[] for _ in parts], []
    for p in segs:
        (s, e), x = p, fx.fast(p)
        one = {**film, 'name': c['title'], 'at': m(s), 'len': (e - s) / x, 'from': s, 'x': x, 'still': bool(getattr(p, 'hold', 0))}
        for i, ((src, *_), (dx, dy, dw, dh)) in enumerate(parts):
            x0, y0, a, b = src
            big = dw / a
            row = {**one, 'scale': big * 100, 'px': (dx + dw / 2 - W / 2 - (x0 + a / 2 - w / 2) * big) / w, 'py': (dy + dh / 2 - H / 2 - (y0 + b / 2 - h / 2) * big) / h,
                   'crop': [x0 / w * 100, y0 / h * 100, max(0, 1 - (x0 + a) / w) * 100, max(0, 1 - (y0 + b) / h) * 100]}
            vids[i].append(row)
        if not one['still']:
            voice.append({**one, 'vol': (0 if sounds.tracks(c)['a1']['off'] else sounds.tracks(c)['a1']['vol'] / 100)})
    more, tr = [], sounds.tracks(c)
    for f in render.shown(c, m):
        p = faces.path(f['f']) if f['kind'] == 'face' and not (tr.get(f.get('tr', 'v2')) or {}).get('off') and not str(f['f']).startswith('quote:') else None
        if p and p.lower().endswith(PICS):
            q = bring(p, re.sub(r'^my:|\.\w+$', '', f['f']) + os.path.splitext(p)[1])   # a sharper one has a number for a name
            if q['w']:
                more.append({**q, 'fps': q['fps'] or 60, 'long': max(q['long'], f['end']), 'at': f['at'], 'len': min(f['end'], end) - f['at'], 'from': f.get('from') or 0, 'scale': f['size'] / q['w'] * 100, 'px': (f['x'] * W - W / 2) / q['w'], 'py': (f['y'] * H - H / 2) / q['h']})
    loud = []
    for s in sounds.heard(c, m, end):
        q = bring(s['path'], voice_name(s))
        loud.append({**q, 'at': s['at'], 'len': s['len'], 'from': s['from'], 'vol': s['vol']})
    name = files.good_name(c['title'])
    fps = film['fps'] or 60
    with open(os.path.join(to, name + '.xml'), 'w', encoding='utf-8') as f:
        f.write(fx.xmeml(c['title'], W, H, fps, vids + rows(more), [voice] + rows(loud)))
    said = render.spoken(c, segs, m)
    if said:
        with open(os.path.join(to, name + '.srt'), 'w', encoding='utf-8-sig') as f:
            f.write(fx.srt(lines(said)))
    return to
