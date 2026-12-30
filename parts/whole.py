"""Whole VODs, for the Archive tab: one long video out of a stream, with everything you did to it on the timeline, ready for YouTube.

The stream is one long clip, called full, and it has the same tracks as any other clip. You edit in the small copy of the stream, and the finished video
comes from the big one. It gets made in pieces, two at a time. A piece without emotes, zooms or captions goes much faster, so those get pieces of their
own. At the end they're put behind each other without making them again, and the sound gets mixed in one go. Every piece has its exact number of pictures
and just as much sound, so nothing can drift.
"""
import importlib.util, json, os, re, shutil, subprocess, threading, time
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from . import chat, files, find, render, sounds, store, thumbs, voices, youtube

_as = importlib.util.spec_from_file_location('parts.render_wide', render.__file__)   # the same code as for clips, but in any size
wide = importlib.util.module_from_spec(_as)
_as.loader.exec_module(wide)

Oops, FULL = find.Oops, store.FULL
LONG, ROOM, RATE = 300, 40, 48000     # seconds in a piece, how much has to be plain before that's worth a piece of its own, and the sound
MOST = {'fx': 400, 'sfx': 400, 'cuts': 2000, 'words': 90_000}
SOFT = find.QUIET | subprocess.BELOW_NORMAL_PRIORITY_CLASS
going, wrong = {}, {}                 # the VODs that are being made right now, and what went wrong with the last try
door, one, _brief = threading.Lock(), threading.Lock(), {}


# ---------- WHAT YOU DID WITH IT ----------
def of(v):
    """The things that belong to the finished video. Anything that can't be right is left out."""
    w = v.get('whole') if isinstance(v.get('whole'), dict) else {}
    return {'thumb': w['thumb'] if isinstance(w.get('thumb'), dict) else {}, 'saved': str(w.get('saved') or ''), 'note': str(w.get('note') or ''), 'dims': w['dims'] if isinstance(w.get('dims'), list) and len(w['dims']) == 2 else None}


def change(vid, **new):
    def go(v):
        v['whole'] = {**of(v), **new}
        return v
    return store.change(vid, go)


def brief(v):
    """The few things about the edit that the lists show. Reading all of it every second would be a waste."""
    try:
        f = os.stat(store.full_file(v['id']))
        key = (f.st_mtime_ns, f.st_size, v['length'])
    except OSError:
        key = None
    old = _brief.get(v['id'])
    if not old or old[0] != key or key is None:
        c = store.clip_of(dict(v), FULL)
        keep = render.keeps(c)
        name = c['title'] if c['title'].strip() else v['title']
        old = _brief[v['id']] = key, {'title': name, 'edited': c.get('edited') or 0, 'cuts': len(c['cuts'] if 'cuts' in c else []) + (c['in'] > .05) + (c['out'] < c['len'] - .05), 'long': round(sum(b - a for a, b in keep), 2),
                                      'undos': len(c.get('past') or []) + bool(c.get('before')), 'redos': len(c.get('future') or []), 'saves': len(c.get('versions') or []), 'said': chat.used([{'clips': [c]}])}
    return old[1]


def state(v):
    """What the page needs to know about it."""
    w, g = of(v), going.get(v['id'])
    out = {**brief(v), 'saved': w['saved'] if w['saved'] and os.path.exists(w['saved']) else '', 'note': w['note'], 'e': wrong.get(v['id'], '')}
    try:
        out['pic'] = os.stat(thumbs.wide(v['id'])).st_mtime_ns // 1_000_000
    except OSError:
        out['pic'] = 0
    if g:
        out['now'] = {'ears': bool(g.get('ears')), 'say': g['say'], 'part': round(g['part'], 4), 'left': g['left'], 'off': g['job'].off}
    return out


def size(v):
    """How big the picture of the video itself is. For one that's still on Twitch, it goes by the shape of the small copy until you make the video."""
    if (got := of(v)['dims']):
        return got
    from . import source
    for p, sure in ((v['src'], True), (source.path(v['id']), False)):
        if not find.is_link(p) and os.path.exists(p):
            try:
                w, h = render.size_of(p)
            except (Oops, KeyError, IndexError, ValueError):
                continue
            got = [w, h] if sure else [render.even(1080 * w / h), 1080] if w >= h else [1080, render.even(1080 * h / w)]
            if sure:
                change(v['id'], dims=got)
            return got
    return [1920, 1080]


def sizes(seq, w, h):
    """The size of the finished picture, and the size you draw in: that one always has a short side of 1080, so an emote is as big in 4K as it is in HD."""
    a, b = (seq['w'], seq['h']) if seq.get('w') and seq.get('h') else (w, h)
    if max(a, b) > 3840:
        a, b = a * 3840 / max(a, b), b * 3840 / max(a, b)
    a, b = render.even(a), render.even(b)
    k = min(a, b) / 1080
    return a, b, round(a / k), round(b / k), k


# ---------- MAKING THE VIDEO ----------
def tidy(vid):
    """Takes away the pieces of a video that didn't get finished."""
    d = store.folder(vid)
    for n in os.listdir(d):
        if re.match(r'full-(\d+|done|look|parts|\d+-\w+)\b.*\.(mp4|mov|txt|ass|graph|m3u8|mkv|part)$', n):
            try:
                os.remove(os.path.join(d, n))
            except OSError:
                pass


def shape(args):
    """How big the picture is, how many there are in a second, and how much data that is. args is what ffmpeg opens."""
    i = args.index('-i')
    skip = {k for n, x in enumerate(args[:i]) if x in ('-ss', '-t', '-itsoffset') for k in (n, n + 1)}
    d = json.loads(find.run([find.tool('ffprobe'), '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=r_frame_rate,width,height:format=bit_rate', '-of', 'json',
                             *(x for n, x in enumerate(args[:i]) if n not in skip), '-i', args[i + 1]], timeout=120))
    s = (d.get('streams') or [{}])[0]
    a, b = (int(x) for x in str(s.get('r_frame_rate') or '60/1').split('/'))
    rate = (a, b) if b and 10 <= a / b <= 60.5 else (60, 1)
    bits = str((d.get('format') or {}).get('bit_rate') or '')
    return int(s.get('width') or 1920), int(s.get('height') or 1080), rate, int(bits) if bits.isdigit() and not find.is_link(args[i + 1]) and not args[i + 1].endswith('.m3u8') else 7_000_000


def enough(w, h, rate, bits):
    """How much data the finished video gets. More than the stream had, because it gets squeezed a second time, but not more than YouTube wants for that size."""
    top = 12e6 * w * h * rate[0] / rate[1] / (1920 * 1080 * 60)
    return round(max(min(bits * 1.5, top), top * .5, 1.5e6))


def split(c, segs, fps, plain):
    """The pieces that get made, as [first picture, how many, whether something is on it, and whether a cut is right before and right after it].
    segs is what stays, in pictures. plain is True if there's nothing on it anywhere but sounds."""
    busy = []   # in seconds of the stream
    if not plain:
        for f in c.get('fx') or []:
            busy.append((f['at'] - (.3 if f['kind'] == 'move' else .1), f['at'] + f.get('len', 0) + (.3 if f['kind'] == 'move' else .1)))
        for q in c.get('cuts') or []:
            if q.get('t', 'none') != 'none':
                busy += [(q['at'] - .3, q['at'] + .001), (q['at'] + q['len'] - .001, q['at'] + q['len'] + .3)]
        if c['look']['style'] != 'off':
            busy += [(w[0] - .1, w[1] + .6) for w in c['words']]
    M = render.mapper([(a / fps, b / fps) for a, b in segs])
    if busy:   # an emote can go on over a cut, so this looks at where things are in the finished video
        busy = [(M(a), M(b)) for a, b in busy]
    on, out = [], []
    for a, b in sorted(busy):
        if b - a < .001:
            continue
        if on and a - on[-1][1] < ROOM:
            on[-1][1] = max(on[-1][1], b)
        else:
            on.append([a, b])
    done = 0
    for a, b in segs:
        at, marks = a, set()
        for x, y in on:
            for t in (x, y):
                p = a + round(t * fps) - done
                if a + fps * 5 < p < b - fps * 5:
                    marks.add(p)
        marks = sorted(marks) + [b]
        while at < b:
            end = next(m for m in marks if m > at)
            if end - at > LONG * 1.25 * fps:
                end = at + round(LONG * fps)
            u, w = (done + at - a) / fps, (done + end - a) / fps
            out.append([at, end - at, any(x < w - .001 and y > u + .001 for x, y in on), at == a, end == b])
            at = end
        done += b - a
    return out, M


def itself(c, w, h):
    """Is the picture of the sequence just the picture of the video? Then nothing has to happen with it."""
    (x, y, a, b), _, _ = wide.boxes(c['look'], w, h)['game']
    return (w, h) == (wide.W, wide.H) and a >= w - 1 and b >= h - 1


def nothing(w, h, rate):
    """What comes after the end of the video, when your sequence is longer: black and silent, so you can put things on it."""
    return lambda a, b, out: (['-f', 'lavfi', '-t', f'{b - a:.4f}', '-i', f'color=black:s={w}x{h}:r={rate[0]}/{rate[1]}', '-f', 'lavfi', '-t', f'{b - a:.4f}', '-i', f'anullsrc=r={RATE}:cl=stereo'], 0, '1:a:0', [])


def rich(c, M, o, long, w, h, rate, last):
    """The filters for everything that's on one piece: zooms, emotes, pictures, videos and transitions. Gives back the extra inputs and the filters, from [0:v] to [last]."""
    m = lambda t: M(t) - o   # times in this piece
    fx = [f for f in c.get('fx') or [] if (-.4 < m(f['at']) < long + .4 if f['kind'] == 'move' else m(f['at'] + f['len']) > .01 and m(f['at']) < long - .001)]
    part = {**c, 'fx': [f for f in fx if f['kind'] != 'away'], 'span': (-.4, long + .4), 'cuts': [q for q in c.get('cuts') or [] if q.get('t', 'none') != 'none' and -.4 < m(q['at']) < long + .4 and .05 < M(q['at']) < last - .05]}
    more, graph, out = wide.effects(part, w, h, m, rate)
    base = '[0:v]null[v]' if itself(c, w, h) else wide.layout(c['look'], w, h)
    return more, base + graph, out


def piece(open_, a, n, rate, bits, out, tell, cuts=(False, False), extra=None, words=None):
    """Makes n pictures from second a on, and just as much sound. extra is what rich() gave back, and words is the captions: a file and where this piece starts in them."""
    fps = rate[0] / rate[1]
    long = n / fps
    much = ['-b:v', str(bits), '-maxrate', str(round(bits * 1.5)), '-bufsize', str(bits * 2)]
    enc = ['-c:v', 'h264_amf', '-quality', 'balanced', '-rc', 'vbr_peak'] if find.encoder() else ['-c:v', 'libx264', '-preset', 'veryfast']

    def line(x):
        if x.startswith('frame=') and x[6:].strip().isdigit():
            tell(min(n, int(x[6:])))
    a = max(0, a - .25 / fps)   # a tiny bit early, or rounding can lose the first picture
    where, first, voice, made = open_(a, a + long + .5, out[:-4])
    plan = out[:-4] + '.graph'
    try:
        cut = lambda t: f'{t}rim=start={first:.4f}:end={first + long + .4:.4f},{"a" if t == "at" else ""}setpts=PTS-{first:.4f}/TB'
        clock_, more = f'{cut("t")},fps={rate[0]}/{rate[1]}:start_time=0,tpad=stop_mode=clone:stop_duration=1.5,setsar=1', []
        hear = f'{cut("at")},aresample={RATE}:async=1:first_pts=0,apad,atrim=end_sample={round(n * RATE / fps)}'
        if cuts[0]:   # soft edges at a cut, or it ticks
            hear += ',afade=t=in:d=0.012'
        if cuts[1]:
            hear += f',afade=t=out:st={max(0, long - .012):.4f}:d=0.012'
        if extra or words:
            free = where.count('-i')
            more, graph, last = extra or ([], '[0:v]null[v]', 'v')
            for k in range(more.count('-i'), 0, -1):   # the stream itself can be two inputs
                graph = graph.replace(f'[{k}:v]', f'[{k + free - 1}:v]')
            k = graph.count('[0:v]')
            for i in range(k):
                graph = graph.replace('[0:v]', f'[u{i}]', 1)
            graph = f'[0:v:0]{clock_},split={k}' + ''.join(f'[u{i}]' for i in range(k)) + ';' + graph
            if words:
                graph += f";[{last}]setpts=PTS+{words[1]:.4f}/TB,ass={os.path.basename(words[0])},setpts=PTS-{words[1]:.4f}/TB[w]"
                last = 'w'
            graph += f';[{last}]format=yuv420p[o];[{voice}]{hear}[s]'
            with open(plan, 'w', encoding='utf-8') as f:   # in a file, because lots of keyframes don't fit in a command
                f.write(graph)
            how = [*more, '-/filter_complex', os.path.basename(plan), '-map', '[o]', '-map', '[s]']
        else:
            how = ['-map', '0:v:0', '-map', voice, '-vf', clock_, '-af', hear]
        r = find.start([find.tool('ffmpeg'), '-v', 'error', '-y', *where, *how, '-frames:v', str(n), *enc, *much, '-pix_fmt', 'yuv420p', '-g', str(round(fps * 2)), '-bf', '0', '-ac', '2', '-c:a', 'pcm_s16le', '-progress', 'pipe:1', '-nostats', out],
                       line=line, creationflags=SOFT, cwd=os.path.dirname(out))
    finally:
        youtube.clear(made)
        if os.path.exists(plan):
            os.remove(plan)
    if r.returncode:
        raise Oops('That part of the stream did not work. ' + ((r.stderr or '').strip().splitlines() or [''])[-1][:200])
    got = json.loads(find.run([find.tool('ffprobe'), '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=nb_frames', '-of', 'json', out], timeout=60)).get('streams') or [{}]
    if int(got[0].get('nb_frames') or 0) < n - fps * 1.5:   # a hole in the stream. The very end can be a tiny bit shorter than it says
        raise Oops(f"The stream didn't give all of the part around {clock(a)}. Try it again in a few minutes.")


def clock(t):
    t = int(t)
    return f'{t // 3600}:{t // 60 % 60:02}:{t % 60:02}'


def file_name(title):
    """The title as the name of a file. YouTube takes it over as the title of the video."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', title)[:100].strip(' .') or 'Stream'
    return 'Stream ' + name if re.fullmatch(r'(con|prn|aux|nul|com\d|lpt\d)', name.split('.')[0], re.I) else name


def source_of(v):
    """Something that opens any part of the stream, at its full size."""
    if not find.is_link(v['src']) and not os.path.exists(v['src']):
        raise Oops("I can't find that recording anymore. Did it move, or did it get deleted?")
    url = {}

    def fresh():
        try:
            url['now'] = find.stream_url(v['src'])
        except find.Stopped:
            raise
        except Oops as e:
            if youtube.is_it(v['src']):
                raise
            raise Oops("Twitch doesn't have that VOD anymore, or it's only for subscribers. Twitch deletes them after a while, so for old ones use your own recording.") from e
    fresh()
    return (lambda a, b, out: find.opening(url['now'], a, b, out)), fresh


def make(vid, tell):
    """The whole job. Gives back the finished file, in the folder of the VOD."""
    v, d = store.load(vid), store.folder(vid)
    c = store.clip_of(v, FULL)
    off = {i for i, t in sounds.tracks(c).items() if t['off']}
    from . import chat
    c['fx'] = [f for f in c.get('fx') or [] if f['kind'] != 'away']   # those are for the clips
    c['fx'] = [{**f, 'f': chat.starred(f['f'], bool(c['look'].get('censor')))} if f['kind'] == 'face' and render.faces.over(f) else f for f in c.get('fx') or [] if f['kind'] != 'face' or f.get('tr', 'v2') not in off]
    stay = render.keeps(c)
    if sum(b - a for a, b in stay) < 1:
        raise Oops('Everything is cut out, so there is nothing left to make a video of.')
    tidy(vid)
    tell('Opening the stream', 0)
    open_, fresh = source_of(v)
    args, _, _, made = open_(stay[0][0], stay[0][0] + 1, os.path.join(d, 'full-look'))
    try:
        w, h, rate, had = shape(args)
    finally:
        youtube.clear(made)
    fps = rate[0] / rate[1]
    segs = [(round(a * fps), round(b * fps)) for a, b in stay]
    over = int(v['length'] * fps)   # what's after this has no video, only what you put on it
    segs = [(a, b) for x, y in segs for a, b in ((x, min(y, over)), (max(x, over), y)) if b > a]
    change(vid, dims=[w, h])
    W, H, DW, DH, k = sizes(c['seq'], w, h)
    speak = c['look']['style'] != 'off' and any(x[2].strip() for x in c['words'])
    look = c['look']
    plain = not speak and not c['fx'] and all(q.get('t', 'none') == 'none' for q in c.get('cuts') or [])
    jobs, M = split(c, segs, fps, plain)
    bits, total = enough(W, H, rate, had * max(1, W * H / (w * h))), sum(j[1] for j in jobs)
    end, need = total / fps, total / fps * (bits + 1.2e6) / 8
    if shutil.disk_usage(d).free < need * 2.1 + 2e9:   # for a moment there are the pieces and the finished one
        raise Oops(f'There is not enough room on your disk. It needs about {need * 2.1 / 1e9 + 2:.0f} GB free while it works.')
    script = os.path.join(d, 'full-look.ass')
    wide.shape(DW, DH)
    if speak:
        with open(script, 'w', encoding='utf-8') as f:
            f.write(wide.captions({**c, 'look': {**look, 'titleon': False, 'opener': False, 'tag': False}}, {p['id']: p for p in voices.people()}))
    wide.shape(W, H, k)
    c['fx'] = [{**f, 'size': f['size'] * k, **({'keys': [{**q, 'size': q['size'] * k} for q in f['keys']]} if f.get('keys') else {})} if f['kind'] == 'face' else f for f in c['fx']]
    same, after = itself(c, w, h), nothing(w, h, rate)
    did, job, names = [0] * len(jobs), find.mine.job, [os.path.join(d, f'full-{i}.mov') for i in range(len(jobs))]
    starts = np.cumsum([0] + [j[1] for j in jobs]).tolist()
    bad = threading.Event()

    def work(i):
        find.mine.job = job
        at, n, on, c0, c1 = jobs[i]
        o = starts[i] / fps

        def here(k):
            did[i] = k
            tell('Making the video', sum(did) / total * .93)
        extra = rich(c, M, o, n / fps, w, h, f'{rate[0]}/{rate[1]}', end) if on else None if same else ([], wide.layout(look, w, h), 'v')
        for tries in range(3):
            if bad.is_set():
                return
            try:
                return piece(after if at >= over else open_, at / fps, n, rate, bits, names[i], here, (c0 and i > 0, c1 and i < len(jobs) - 1), extra, (script, o) if on and speak else None)
            except find.Stopped:
                raise
            except Oops:
                if tries == 2 or not find.is_link(v['src']):
                    bad.set()
                    raise
                time.sleep(3 + 5 * tries)
                fresh()   # the addresses only work for a few hours
    with ThreadPoolExecutor(2) as two:
        list(two.map(work, range(len(jobs))))
    list_, done = os.path.join(d, 'full-parts.txt'), os.path.join(d, 'full-done.mp4')
    with open(list_, 'w', encoding='utf-8') as f:
        f.writelines(f"file 'full-{i}.mov'\n" for i in range(len(jobs)))
    together(c, M, end, list_, done, tell)
    return done


def hold(args, **kw):
    """A program that others get sound from or give sound to. Stop ends it too."""
    job = getattr(find.mine, 'job', None)
    if job and job.off:
        raise find.Stopped
    p = subprocess.Popen(args, creationflags=SOFT, **kw)
    try:
        find.together(p)
    except (OSError, AttributeError):
        pass
    if job:
        job.busy.add(p)
    return p


def loud(list_, tell):
    """How loud your stream is, all of it together. Gives back how many dB it has to go up or down."""
    r = find.start([find.tool('ffmpeg'), '-hide_banner', '-nostats', '-f', 'concat', '-safe', '0', '-i', list_, '-map', '0:a:0', '-vn', '-af', 'ebur128=peak=sample:framelog=quiet', '-f', 'null', '-'], creationflags=SOFT)
    top, all_ = re.findall(r'Peak:\s+(-?[\d.]+) dBFS', r.stderr or ''), re.findall(r'I:\s+(-?[\d.]+) LUFS', r.stderr or '')
    if not all_ or not top or float(all_[-1]) < -60:
        return 0.
    return round(max(-20., min(24., -14 - float(all_[-1]), 6.5 - float(top[-1]))), 2)   # the same as lift in sounds.py


def one_sound(s):
    """One of your sounds, the way it goes under the voice: cut, faded and at its volume."""
    r = find.start([find.tool('ffmpeg'), '-v', 'error', '-ss', f"{s['from']:.3f}", '-t', f"{s['len']:.3f}", '-i', s['path'], '-map', '0:a:0', '-vn', '-ac', '2', '-ar', str(RATE), '-f', 'f32le', '-'], encoding=None, errors=None, creationflags=SOFT)
    x = np.frombuffer(r.stdout or b'', np.float32)
    x = x[:len(x) // 2 * 2].reshape(-1, 2) * s['vol']
    n = len(x)
    a, b = min(n, round(min(s['fin'], s['len']) * RATE)), min(n, round(max(.008, min(s['fout'], s['len'])) * RATE))
    if a:
        x[:a] *= np.linspace(0, 1, a, dtype=np.float32)[:, None]
    if b:
        x[n - b:] *= np.linspace(1, 0, b, dtype=np.float32)[:, None]
    return x


def together(c, M, end, list_, done, tell):
    """Puts the pieces behind each other, and your sounds under the voice. The picture isn't made again."""
    tell('Listening to how loud it is', .93)
    up, t = loud(list_, tell), sounds.tracks(c)['a1']
    vol = 0 if t['off'] else t['vol'] / 100
    voice = f'aformat=sample_fmts=fltp:channel_layouts=stereo,volume={up:.2f}dB,alimiter=limit=.84:level=0:attack=5:release=80:latency=1' + (f',volume={vol:.3f}' if vol != 1 else '')
    ss = sorted(sounds.heard(c, M, end), key=lambda s: s['at'])

    def line(x):
        if x.startswith('out_time_us=') and x[12:].isdigit():
            tell('Putting it together', .95 + .04 * min(1, int(x[12:]) / 1e6 / end))
    tail = ['-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-ar', str(RATE), '-map_metadata', '-1', '-movflags', '+faststart', '-progress', 'pipe:1' if not ss else 'pipe:2', '-nostats', done]
    head = [find.tool('ffmpeg'), '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', list_]
    tell('Putting it together', .95)
    if not ss:
        r = find.start([*head, '-map', '0:v:0', '-map', '0:a:0', '-af', voice, *tail], line=line, creationflags=SOFT)
        if r.returncode:
            raise Oops("I couldn't put the video together. " + ((r.stderr or '').strip().splitlines() or [''])[-1][:200])
        return
    talk = hold([*head[:3], *head[4:], '-map', '0:a:0', '-vn', '-af', voice, '-ar', str(RATE), '-ac', '2', '-f', 'f32le', '-'], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    out = hold([*head, '-f', 'f32le', '-ar', str(RATE), '-ac', '2', '-i', 'pipe:0', '-map', '0:v:0', '-map', '1:a:0', '-af', 'alimiter=limit=.84:level=0:attack=2:release=60:latency=1', *tail], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    said = []

    def read():
        for x in out.stderr:
            x = x.decode('utf-8', 'replace').strip()
            line(x)
            if x and '=' not in x.split(' ')[0]:
                said.append(x)
    ear = threading.Thread(target=read, daemon=True)
    ear.start()
    try:
        at, all_, step, now, todo = 0, round(end * RATE), RATE * 10, [], list(ss)
        while at < all_:
            n = min(step, all_ - at)
            raw = talk.stdout.read(n * 8)
            x = np.zeros((n, 2), np.float32)
            got = np.frombuffer(raw[:len(raw) // 8 * 8], np.float32).reshape(-1, 2)
            x[:len(got)] = got
            while todo and round(todo[0]['at'] * RATE) < at + n:
                s = todo.pop(0)
                now.append((round(s['at'] * RATE), one_sound(s)))
            for p, y in now:
                a, b = max(at, p), min(at + n, p + len(y))
                if b > a:
                    x[a - at:b - at] += y[a - p:b - p]
            now = [(p, y) for p, y in now if p + len(y) > at + n]
            out.stdin.write(x.tobytes())
            at += n
        out.stdin.close()
        out.wait()
    except (BrokenPipeError, OSError):
        out.wait()
    finally:
        job = getattr(find.mine, 'job', None)
        for p in (talk, out):
            if p.poll() is None:
                p.kill()
            if job:
                job.busy.discard(p)
        ear.join(5)
    if job and job.off:
        raise find.Stopped
    if out.returncode:
        raise Oops("I couldn't put the video together. " + (said or [''])[-1][:200])


def finish(vid, tell, to=''):
    """Makes it, and puts it in your save folder or where you picked, with the thumbnail next to it."""
    done = make(vid, tell)
    tell('Drawing the thumbnail', .99)
    v = store.load(vid)
    try:
        pic = thumbs.make_wide(vid)['file']
    except find.Stopped:
        raise
    except Exception as e:   # the video is the important part
        print('thumbnail:', repr(e))
        pic = None
    tell('Saving it', .995)
    out, note = files.save(done, file_name(brief(v)['title']), to, move=True)   # it can be 20 GB. On the same disk that's instant, and to another one it gets checked
    if pic:
        thumbs.beside(pic, out)
    change(vid, saved=out, note=note)


def start(vid, awake, log, to=''):
    """Starts on the video, and doesn't wait for it."""
    store.load(vid)
    with door:
        if vid in going:
            return
        wrong.pop(vid, None)
        going[vid] = {'say': 'Waiting for the other video' if going else 'Starting', 'part': 0, 'left': None, 'job': find.Job()}
    g, since = going[vid], {}

    def tell(say, part):
        now = time.time()
        g.update(say=say, part=max(part, g['part']) if say == g['say'] else part)
        if part > .004:
            since.setdefault('t', (now, part))
            t, p = since['t']
            if now - t > 8 and part > p:
                g['left'] = round((now - t) / (part - p) * (1 - part))

    def work():
        find.mine.job = g['job']
        try:
            with one, awake():
                if not g['job'].off:
                    finish(vid, tell, to)
        except find.Stopped:
            pass
        except Oops as e:
            wrong[vid] = str(e)
        except Exception as e:
            log(e)
            wrong[vid] = "Making the video didn't work. Try it again."
        finally:
            try:
                tidy(vid)
            except OSError:
                pass
            going.pop(vid, None)
    threading.Thread(target=work, daemon=True).start()


# ---------- WHAT THE TIMELINE SHOWS ----------
CELLS, EVERY, TALL = 2500, 100, 63     # little pictures for the whole stream, and how many seconds one sheet of the closer ones covers
looking = threading.Lock()


def small(vid):
    from . import source
    p = source.path(vid)
    if not os.path.exists(p):
        raise Oops('It needs the small copy first.')
    return p


def fresh_(out, src):
    try:
        return os.path.getmtime(out) >= os.path.getmtime(src) and os.path.getsize(out) > 0
    except OSError:
        return False


def pictures(vid, k=None):
    """Little pictures for the timeline. Without k it's the whole stream on one sheet, and with k it's two a second for one part of it."""
    src, d, long = small(vid), store.folder(vid), store.load(vid)['length']
    if k is None:
        n = max(1, min(CELLS, int(long / 2) + 1))
        side, out = int(np.ceil(np.sqrt(n))), os.path.join(d, 'full-film.jpg')
        args = ['-skip_frame', 'nokey', '-i', src, '-an', '-vf', f'fps={n}/{long:.3f},scale=112:{TALL}:force_original_aspect_ratio=increase:flags=fast_bilinear,crop=112:{TALL},tile={side}x{side}']   # only the pictures that are complete by themselves, or this takes minutes
    else:
        k = int(k)
        if not 0 <= k * EVERY < long:
            raise Oops('That part is not in the stream.')
        n, side, out = EVERY * 2, 20, os.path.join(d, f'full-pics-{k}.jpg')
        args = ['-ss', str(k * EVERY), '-t', str(EVERY), '-i', src, '-an', '-vf', f'fps=2,scale=112:{TALL}:force_original_aspect_ratio=increase:flags=fast_bilinear,crop=112:{TALL},tile={side}x10']
    with looking:
        if not fresh_(out, src):
            new = out[:-4] + '-new.jpg'
            find.run([find.tool('ffmpeg'), '-v', 'error', '-y', *args, '-frames:v', '1', '-q:v', '4', new], timeout=600)
            store.put(new, out)
    return {'n': n, 'wide': side, 'v': os.stat(out).st_mtime_ns // 1_000_000}


def wave(vid):
    """The sound wave of the whole stream, 25 numbers for every second, as one file. Next to it goes how loud you are."""
    src, d = small(vid), store.folder(vid)
    out = os.path.join(d, 'full-wave.bin')
    with looking:
        if not fresh_(out, src):
            p = hold([find.tool('ffmpeg'), '-v', 'error', '-i', src, '-map', '0:a:0', '-vn', '-ac', '1', '-ar', '8000', '-f', 's16le', '-'], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            tops = []
            while raw := p.stdout.read(640 * 25 * 60):   # a minute at a time, or a long stream needs a lot of memory
                x = np.abs(np.frombuffer(raw[:len(raw) // 2 * 2], np.int16).astype(np.float32))
                x = np.pad(x, (0, -len(x) % 320))
                tops.append(x.reshape(-1, 320).max(1))
            p.wait()
            tops = np.concatenate(tops) if tops else np.zeros(1, np.float32)
            top = max(float(np.percentile(tops, 99.9)), 1600)   # one loud bang doesn't make everything else flat
            with open(out + '.part', 'wb') as f:
                f.write(np.minimum(99, tops / top * 99).astype(np.uint8).tobytes())
            store.put(out + '.part', out)
    return {'v': os.stat(out).st_mtime_ns // 1_000_000, 'rate': 25}


def level(vid):
    """How loud your voice is, for the preview. The finished video gets evened out, and the preview doesn't."""
    try:
        src = small(vid)
    except Oops:
        return None
    note = os.path.join(store.folder(vid), 'full-loud.json')
    with looking:
        if fresh_(note, src):
            with open(note, encoding='utf-8') as f:
                return json.load(f)
        r = subprocess.run([find.tool('ffmpeg'), '-hide_banner', '-nostats', '-i', src, '-map', '0:a:0', '-vn', '-af', 'ebur128=peak=sample:framelog=quiet', '-f', 'null', '-'], capture_output=True, encoding='utf-8', errors='replace', creationflags=SOFT).stderr
        i, top = re.findall(r'I:\s+(-?[\d.]+) LUFS', r), re.findall(r'Peak:\s+(-?[\d.]+) dBFS', r)
        up = 0. if not i or not top or float(i[-1]) < -60 else max(-20., min(24., -14 - float(i[-1]), 6.5 - float(top[-1])))
        store.write_json(note, round(-14 - up, 2))
        return round(-14 - up, 2)


# ---------- CAPTIONS FOR ALL OF IT ----------
def listen(vid, awake, log):
    """Writes down every word of the stream, and puts them on the captions track. That takes a while for a long one."""
    src = small(vid)
    with door:
        if vid in going:
            raise Oops('This stream is already being worked on. Wait until that is done.')
        wrong.pop(vid, None)
        going[vid] = {'say': 'Listening to the stream', 'part': 0, 'left': None, 'job': find.Job(), 'ears': True}
    g, since = going[vid], time.time()

    def work():
        find.mine.job = g['job']
        wav = os.path.join(store.folder(vid), 'full-ears.wav')
        try:
            with one, awake():
                find.run([find.tool('ffmpeg'), '-v', 'error', '-y', '-i', src, '-map', '0:a:0', '-vn', '-ac', '1', '-ar', '16000', wav], timeout=1800)
                sound = find.read_sound(wav)
                from faster_whisper import BatchedInferencePipeline
                total, words = max(1, len(sound) / 16000), []
                got, _ = BatchedInferencePipeline(find.model(find.FAST)).transcribe(sound, batch_size=16, language='en', beam_size=1, vad_filter=True, word_timestamps=True)
                for s in got:
                    if g['job'].off:
                        raise find.Stopped
                    words += [[round(w.start, 2), round(w.end, 2), find.spelled(w.word.strip())] for w in s.words or [] if w.word.strip()]
                    p = min(1, s.end / total)
                    g['part'] = p
                    if p > .02:
                        g['left'] = round((time.time() - since) / p * (1 - p))
                words = find.respell.heard(words)[:MOST['words']]
                if not words:
                    raise Oops("I couldn't hear anybody talking in this one.")

                def put(v):
                    k = store.clip_of(v, FULL)
                    render.faces.remember(k, 'words look')
                    k.update(words=words, edited=time.time())
                    if k['look']['style'] == 'off':
                        k['look']['style'] = 'line'
                store.change(vid, put)
        except find.Stopped:
            pass
        except Oops as e:
            wrong[vid] = str(e)
        except Exception as e:
            log(e)
            wrong[vid] = "Writing down the captions didn't work. Try it again."
        finally:
            if os.path.exists(wav):
                os.remove(wav)
            going.pop(vid, None)
    threading.Thread(target=work, daemon=True).start()


def stop(vid):
    g = going.get(vid)
    if g:
        g['say'] = 'Stopping it'
        g['job'].stop()
