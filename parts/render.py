"""Makes the finished tall video: the layout, the captions and the sound level.

page.html draws the same layouts and captions in its preview. If you change a number here, change it there too.
"""
import hashlib, json, math, os, re, subprocess
from . import faces, fx as tune, lively, smooth, sounds, store, voices
from .find import QUIET, Oops, run, start, tool

WIDE = __name__.endswith('_wide')   # whole.py opens this file a second time under another name, for whole streams
W, H, K = 1080, 1920, 1            # K is how much bigger than 1080 the short side of the picture is
ROW = 940                        # how wide a line of the captions gets
CAPY = {'blur': .735, 'fill': .68, 'stack': .47, 'bubble': .56}   # where captions sit in each layout
ZOOMY = .74                      # and where they go while your face fills the screen


def shape(w, h, k=1):
    """The size of the sequence, for whole streams. page.html has the same thing."""
    global W, H, K, ROW, CAPY, ZOOMY
    W, H, K, ROW, ZOOMY = w, h, k, min(1400, w - 140), .86 if h < w * 1.1 else .74
    CAPY = dict.fromkeys(('fill', 'blur', 'bars'), .86 if h < w * 1.1 else .68)


TILT = (4, -5, 0, -4, 5)         # your captions lean a little, a different way each time
DYE = {'#3fb0fa': ((63, 151, 255), (20, 205, 205), '#0b1a3d'), '#e0b36a': ((248, 230, 187), (213, 156, 70), '#1d140a')}   # colors with their own second color and edge. page.html has the same ones
SWEARS = re.compile(r'\b(\w*?f)(u+)(c+k\w*)|\b(s+)h+(i+)(t\w*)|\b(b+)(i+)t+(ch\w*)|\b(c+)(u+)n+(t\w*)', re.I)


def star(t):
    def go(m):
        a, b, c = [g for g in m.groups() if g is not None]
        return a + '*' * len(b) + c
    return SWEARS.sub(go, t)


def even(n):
    return max(2, int(round(n / 2)) * 2)


def size_of(path):
    s = json.loads(run([tool('ffprobe'), '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height', '-of', 'json', path]))['streams'][0]
    return s['width'], s['height']


def rate_of(path):
    """How many pictures a second, like 60/1."""
    r = json.loads(run([tool('ffprobe'), '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=r_frame_rate', '-of', 'json', path]))['streams'][0]['r_frame_rate']
    a, b = (int(x) for x in r.split('/'))
    return r if b and 10 <= a / b <= 60 else '60/1'


def cover(x, y, w, h, tw, th, pos=.5):
    """The biggest piece of a box that has the right shape."""
    if w / h > tw / th:
        nw = h * tw / th
        return x + (w - nw) * pos, y, nw, h
    nh = w * th / tw
    return x, y + (h - nh) / 2, w, nh


def crop(box, tw, th):
    x, y, w, h = box
    return f'crop={even(w)}:{even(h)}:{int(x)}:{int(y)},scale={tw}:{th}:flags=lanczos,setsar=1'


def boxes(look, w, h):
    """The parts of the raw picture that get used, and where each one goes. page.html has the same thing."""
    kind, pos, gy, gz = look['layout'], min(1, max(0, look['pos'])), look['gy'], look['gz']
    cx, cy, cw, ch = look['cam']
    cam = (cx * w, cy * h, max(16, min(cw, 1 - cx) * w), max(16, min(ch, 1 - cy) * h))

    def game(tw, th):
        _, _, a, b = cover(0, 0, w, h, tw, th)
        a, b = a / gz, b / gz
        return (w - a) * pos, (h - b) * gy, a, b
    if kind == 'fill':
        return {'game': (game(W, H), W, H)}
    if WIDE:   # the whole picture, as big as it fits
        s = min(W / w, H / h)
        return {'game': ((0, 0, w, h), min(W, even(w * s)), min(H, even(h * s)))}
    if kind == 'stack':
        top = look['camh']
        return {'camera': (cover(*cam, W, top), W, top), 'game': (game(W, H - top), W, H - top)}
    if kind == 'bubble':
        n = look['bub']
        return {'camera': (cover(*cam, n, n), n, n), 'game': (game(W, H), W, H)}
    a = w / look['zoom']
    b = min(h * look['gh'], a * H / W)
    return {'game': (((w - a) * pos, (h - b) * gy, a, b), W, min(H, even(W * b / a)))}


def home(look, on, w, h):
    """The piece of the raw picture that a part shows when nothing zooms, and the size of that part. No piece if it isn't one piece that fills it."""
    box, two = boxes(look, w, h), look['layout'] in ('stack', 'bubble')
    if on == 'all' and two or look['layout'] in ('blur', 'bars'):
        return None, W, H
    return box['camera' if two and on == 'me' else 'game']


def spot(src, tw, th, w, h):
    """The piece of the raw picture that you picked: its middle and its width, all from 0 to 1. It always fits, and it always has the right shape."""
    a = min(src[2] * w, w, h * tw / th)
    b = a * th / tw
    return min(w - a, max(0, src[0] * w - a / 2)), min(h - b, max(0, src[1] * h - b / 2)), a, b


def push(rows, rate, part=(None, W, H), w=0, h=0, name='all'):
    """The filters that zoom in on a spot and out again. The spot itself stays where it is. page.html has the same thing."""
    out, (own, tw, th) = f',fps={rate}:start_time=0' if rows else '', part
    for i, f in enumerate(rows):
        n, u = f['end'] - f['at'], f"((in-1)/({rate})-{f['at']:.4f})"
        way = []
        for long, v in ((f['tin'], u), (f['tout'], f'({n:.4f}-{u})')):
            if long > .02:
                p = f'clip({v}/{min(long, n):.4f},0,1)'
                way.append(p if long >= 1 and not f.get('soft') else f'({p}*{p}*(3-2*{p}))')   # the quick ones start and stop softly
        p = f'min({way[0]},{way[1]})' if len(way) == 2 else way[0] if way else '1'
        on = f"enable='between(t,{f['at']:.4f},{f['end'] - .004:.4f})'"
        if f.get('src'):   # a spot anywhere on the raw picture. It goes over this part, and the zoom starts from what the part shows by itself
            to = spot(f['src'], tw, th, w, h)
            a = own or spot([(to[0] + to[2] / 2) / w, (to[1] + to[3] / 2) / h, 1], tw, th, w, h)
            big = a[2] / to[2]
            k = '1' if p == '1' else f'({p}*{big:.5f}/(1+{big - 1:.5f}*{p}))'
            x0, y0, x1, y1 = (f'{s:.3f}+{e - s:.3f}*{k}' for s, e in ((a[0], to[0]), (a[1], to[1]), (a[0] + a[2], to[0] + to[2]), (a[1] + a[3], to[1] + to[3])))
            out += (f"[{name}{i}a];[0:v]fps={rate}:start_time=0,perspective=x0='{x0}':y0='{y0}':x1='{x1}':y1='{y0}':x2='{x0}':y2='{y1}':x3='{x1}':y3='{y1}':sense=source:interpolation=cubic:eval=frame:{on},"
                    f"scale={tw}:{th}:flags=lanczos,setsar=1[{name}{i}b];[{name}{i}a][{name}{i}b]overlay={on}")
            continue
        a, b = (f"({side}-{side}/(1+{f['big'] - 1:.4f}*{p}))*{f[k]:.4f}" for side, k in (('W', 'x'), ('H', 'y')))
        c, d = (f"{x}+{side}/(1+{f['big'] - 1:.4f}*{p})" for side, x in (('W', a), ('H', b)))
        out += f",perspective=x0='{a}':y0='{b}':x1='{c}':y1='{b}':x2='{a}':y2='{d}':x3='{c}':y3='{d}':sense=source:interpolation=cubic:eval=frame:{on}"
    return out


def aways(clip, d, m, rate, tint=''):
    """The cutaways: other pieces of the stream over the picture, while you keep talking. With you in your own box they only go over the game.
    Gives back the extra inputs, and filters that go right behind the picture they belong on. page.html has the same thing."""
    args, out, (_, tw, th) = [], '', boxes(clip['look'], 1920, 1080)['game'] if clip['look']['layout'] == 'stack' else (None, W, H)
    for i, f in enumerate(f for f in shown(clip, m) if f['kind'] == 'away'):
        p = os.path.join(d, f['f'] + '.mp4')
        a, b = f['at'], f['end'] - .004
        args += ['-ss', f"{f['from']:.3f}", '-t', f"{f['end'] - a:.3f}", '-i', p]
        out += (f"[c{i}a];[{i + 1}:v]setpts=PTS-STARTPTS+{a:.4f}/TB,{tint and tint + ','}{crop(spot(f['src'], tw, th, *size_of(p)), tw, th)}[c{i}b];"
                f"[c{i}a][c{i}b]overlay=eof_action=repeat:enable='between(t,{a:.4f},{b:.4f})'")
    return args, out


def pushes(clip, m, on):
    """The zooms on one part of the picture. Only the layouts with you in them have parts."""
    two = clip['look']['layout'] in ('stack', 'bubble')
    return [f for f in shown(clip, m) if f['kind'] == 'push' and (f['on'] if two else 'all') == on]


def layout(look, w, h, me='', it=''):
    """me and it are extra filters for only you and only the game."""
    kind, box = look['layout'], boxes(look, w, h)
    game = crop(*box['game']) + it
    if kind == 'fill':
        return f'[0:v]{game}[v]'
    if kind == 'bars':
        return f'[0:v]{game},pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black,setsar=1[v]'
    if WIDE:
        a, b = even(270 * W / min(W, H)), even(270 * H / min(W, H))
        return (f'[0:v]split[a][b];[a]scale={a}:{b}:force_original_aspect_ratio=increase,crop={a}:{b},gblur=sigma=11,lutyuv=y=16+(val-16)*.8:u=128+(val-128)*.8:v=128+(val-128)*.8,scale={W}:{H},setsar=1[k];'
                f'[b]{game}[f];[k][f]overlay=(W-w)/2:(H-h)/2[v]')
    if kind == 'stack':
        return f"[0:v]split[a][b];[a]{crop(*box['camera'])}{me}[c];[b]{game}[g];[c][g]vstack[v]"
    if kind == 'bubble':
        n = look['bub']
        r = round(n * 60 / 340)
        mask = (f"color=white:s={n}x{n}:d=1,format=gray,geq=lum='255*lte(hypot(max(abs(X-{n / 2})-{n / 2 - r},0),max(abs(Y-{n / 2})-{n / 2 - r},0)),{r})',"
                'loop=-1:1,setpts=N/60/TB')
        return (f"[0:v]split[a][b];[b]{game}[g];[a]{crop(*box['camera'])}{me},format=yuva420p[c];"
                f"{mask}[m];[c][m]alphamerge[r];[g][r]overlay={look['bx']}:{look['by']}:shortest=1[v]")
    return (f'[0:v]split[a][b];[a]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,gblur=sigma=11,lutyuv=y=16+(val-16)*.8:u=128+(val-128)*.8:v=128+(val-128)*.8,scale={W}:{H},setsar=1[k];'
            f'[b]{game}[f];[k][f]overlay=0:(H-h)/2[v]')


SIGN, BYE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sign', 'sign.mov'), 3   # your own moving Twitch name, 880 x 228 and see-through, if you make one. CLAUDE.md says how


def signs():
    return os.path.exists(SIGN)


def goodbye(look, dur):
    """Where the moving Twitch name sits at the end: left, top, how wide and how tall, or None without it. If you didn't put it somewhere yourself, it stays off your face and off the captions. The same as byeAt in page.html."""
    if not look.get('tag') or not look.get('sign', True) or dur <= 8 or not signs():
        return None
    c, k, top = capy(look) * H, look['camh'], 600 if look['titleon'] else 304
    spots = [k + (H - k) * .45, k + (H - k) * .75, top] if look['layout'] == 'stack' else [top, 700, 1330]
    n = look.get('signw') or 880
    t = n * 228 / 880
    x, y = (W / 2, int(min(1780, next((y for y in spots if abs(y - c) > 270), spots[0])))) if look.get('signy') is None or look.get('signx') is None else (look['signx'] * W, look['signy'] * H)
    return math.floor(x - n / 2 + .5), math.floor(y - t / 2 + .5), int(n), math.floor(t + .5)


def capy(look):
    """Where the captions sit. With the camera on top they stay right under it."""
    if look['y'] is not None:
        return look['y']
    return min(.92, (look['camh'] + 76.4) / H) if look['layout'] == 'stack' else CAPY[look['layout']]


def pieces(clip):
    """The pieces of the clip that stay, after your cuts are taken out."""
    x, b, out = clip['in'], clip['out'], []
    for c in sorted(clip.get('cuts') or [], key=lambda c: c['at']):
        s, e = max(clip['in'], c['at']), min(b, c['at'] + c['len'])
        if e <= s or e <= x:
            continue
        if s > x + .05:
            out.append((x, s))
        x = max(x, e)
    if b > x + .05:
        out.append((x, b))
    return out or [(clip['in'], b)]


def keeps(clip):
    """The same, but also cut where the speed changes."""
    return tune.split(pieces(clip), clip.get('speeds'))


def mapper(segs):
    """Turns a time in the clip's file into a time in the finished video."""
    def m(t):
        n = 0
        for p in segs:   # a piece can go faster or slower
            s, e = p
            if t <= s:
                return n
            if t < e:
                return n + (t - s) / tune.fast(p)
            n += (e - s) / tune.fast(p)
        return n
    return m


def unmapper(segs):
    """The other way around: a time in the finished video as a time in the clip's file."""
    def back(u):
        for i, p in enumerate(segs):
            (s, e), x = p, tune.fast(p)
            if u < (e - s) / x or i == len(segs) - 1:
                return s + u * x
            u -= (e - s) / x
    return back


def spoken(clip, segs, m):
    """The words that are still in it, with their new times, who says them and how they move."""
    out, alive, parts = [], clip['look'].get('alive', True), [p['at'] for p in clip.get('parts') or []]
    for w in clip['words']:
        mid = (w[0] + w[1]) / 2
        if w[2].strip() and any(s <= mid <= e for s, e in segs):
            out.append([m(w[0]), m(w[1]), star(w[2]) if clip['look']['censor'] else w[2], w[3] if len(w) > 3 else '', w[5] if alive and len(w) > 5 else '', sum(mid >= x for x in parts)])   # the last one is which part of a story it's from
    return out


def groups(words):
    """Splits the words into little pieces that fit on the screen."""
    out, now = [], []
    for w in words:
        if now and (w[5] != now[-1][5] or len(now) >= 4 or sum(len(x[2]) + 1 for x in now) + len(w[2]) > 18 or w[3] != now[-1][3] or w[0] - now[-1][1] > .7 or re.search(r'[.!?]$', now[-1][2])):
            out.append(now)
            now = []
        now.append(w)
    return out + [now] if now else out


def phrases(words):
    """Longer pieces for your own caption style, where the words pop in one by one and stay."""
    out, now = [], []
    for w in words:
        if now and (w[5] != now[-1][5] or len(now) >= 7 or sum(len(x[2]) + 1 for x in now) + len(w[2]) > 30 or w[3] != now[-1][3] or w[0] - now[-1][1] > .7 or re.search(r'[.!?]$', now[-1][2])):
            out.append(now)
            now = []
        now.append(w)
    return out + [now] if now else out


def rows_of(g, size, fw):
    most, rows, n = max(6, int(ROW / (size * fw))), [[]], 0
    for j, w in enumerate(g):
        long = lively.wide(w[2], w[4])
        if rows[-1] and n + long > most:
            rows.append([])
            n = 0
        rows[-1].append(j)
        n += long + 1
    return rows


def fit(g, size, fw):
    """One very long word gets smaller letters, so it stays on the screen."""
    long = max(lively.wide(w[2], w[4]) for w in g)
    return max(24, min(size, int((ROW + 40) / (long * fw))))


def big(text, move, paint=None):
    """One word for the subtitle file, with the size and maybe the color of every letter."""
    out, was, color = '', 100, None
    for k, (ch, s) in enumerate(zip(text, lively.sizes(text, move))):
        c = paint(k) if paint else None
        tag = (f'\\fscx{s}\\fscy{s}' if s != was else '') + (f'\\c{c}&' if c != color else '')
        out, was, color = out + (f'{{{tag}}}' if tag else '') + ch, s, c
    return out + ('{\\fscx100\\fscy100}' if was != 100 else '')


def dance(g, j, rows, size, style, where, how, typed, splits, until, paint, edge):
    """The letters of one lively word, each in a line of its own. The rest of the sentence is in that line too, but you can't see it, so every letter lands exactly where it belongs.
    The dark edges go under all the letters. where gives the spot at a time, and paint the color of a letter. Gives back the lines, and when the letters stop."""
    out, w = [], g[j]
    all_, plain = lively.sizes(w[2], w[4]), [lively.sizes(x[2], x[4]) for x in g]
    made, end = lively.steps(w, w[4], typed, splits, until)

    def unseen(text, sizes):   # these only have to be as wide as the real ones
        s, was = '', 100
        for ch, n in zip(text, sizes):
            s, was = s + (f'{{\\fscx{n}\\fscy{n}}}' if n != was else '') + ch, n
        return s + ('{\\fscx100\\fscy100}' if was != 100 else '')
    rest = {i: unseen(x[2], plain[i]) for i, x in enumerate(g)}
    for p, q, k, a, b, s, e in made:
        x, y = where(p)
        x1, y1, x2, y2 = x + a[0] * size, y + a[1] * size, x + b[0] * size, y + b[1] * size
        spot = f'\\pos({x1:.1f},{y1:.1f})' if a == b else f'\\move({x1:.1f},{y1:.1f},{x2:.1f},{y2:.1f})'
        n = all_[k]
        grow = '' if s == e == 1 and n == 100 else f'\\fscx{n * s:.0f}\\fscy{n * s:.0f}' + (f'\\t(0,{(q - p) * 1000:.0f},\\fscx{n * e:.0f}\\fscy{n * e:.0f})' if s != e else '')
        for layer, look in ((0, f'\\1c{edge}&'), (1, f'\\1c{paint(k, p)}&\\bord0\\shad0')):
            word = f"{unseen(w[2][:k], all_[:k])}{{\\alpha&H00&{look}{grow}}}{w[2][k]}{{\\alpha&HFF&{'\\fscx100\\fscy100' if grow else ''}}}{unseen(w[2][k + 1:], all_[k + 1:])}"
            text = '\\N'.join(' '.join(word if i == j else rest[i] for i in r) for r in rows)
            out.append(f'Dialogue: {layer},{t(p)},{t(q)},{style},,0,0,0,,{{{spot}{how}\\alpha&HFF&}}{text}')
    return out, end


def moving(w):
    return w[4] in lively.MOVES


def rgb(c):
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


def heavy(font):
    return int(font in store.THIN)


def dress_of(look, who, people):
    """The font, size and colors for one line: the template of who's talking, or the look of the clip."""
    p = people.get(who)
    size = min(160, max(40, int(look['size'])))
    if p:
        return {'font': safe(p['font']).replace(',', ''), 'size': int(size * p['scale']), 'a': rgb(p['c1']), 'b': rgb(p['c2']), 'edge': p['edge'], 'caps': p['caps'], 'fw': p['fw'], 'hot': p['c1']}
    a, b, edge = DYE.get(look['color'].lower(), (None, None, '#0b1a3d'))
    if not a:   # any other color fades to a lighter one
        a = rgb(look['color'])
        b = tuple(int(x + (255 - x) * .45) for x in a)
    return {'font': safe(look['font']).replace(',', ''), 'size': size, 'a': a, 'b': b, 'edge': edge, 'caps': True, 'fw': look.get('fw') or (.52 if look['font'] == 'Showcard Gothic' else .76), 'hot': look['color']}


def mine(words, look, end, zooms, people):
    """The captions from your style: big letters, two colors, a bit crooked."""
    out, gs = [], phrases(words)
    turns = [x for z in zooms for x in (z['at'], z['end'])]
    where = lambda p: (W // 2, int(H * (ZOOMY if any(z['at'] <= p + .001 < z['end'] for z in zooms) else capy(look))))   # the words move down right when your face fills the screen
    for gi, g in enumerate(gs):
        d = dress_of(look, g[0][3], people)
        g = [[w[0], w[1], safe(w[2]).upper() if d['caps'] else safe(w[2]), w[3], w[4]] for w in g]
        stop = min(gs[gi + 1][0][0] if gi + 1 < len(gs) else end, g[-1][1] + .45, end)
        size = fit(g, d['size'], d['fw'])
        rows, colors = rows_of(g, size, d['fw']), {}
        for r in rows:
            total, k = max(1, sum(len(g[j][2]) + 1 for j in r) - 2), 0
            for j in r:
                for n in range(len(g[j][2])):
                    c = [int(p + (q - p) * min(1, (k + n) / total)) for p, q in zip(d['a'], d['b'])]
                    colors[j, n] = f'&H{c[2]:02X}{c[1]:02X}{c[0]:02X}'
                k += len(g[j][2]) + 1
        how = f"\\frz{TILT[gi % 5]}\\fn{d['font']}\\b{heavy(d['font'])}\\fs{size}\\bord{size * .11:.1f}\\3c{ass_color(d['edge'])}&"
        still = {}   # when the letters of a lively word come to rest
        for j, w in enumerate(g):
            if moving(w) and w[2] and w[0] < stop - .01:
                lines, still[j] = dance(g, j, rows, size, 'M', where, how, True, turns, stop, lambda k, p, j=j: colors[j, k], ass_color(d['edge']))
                out += lines
                if w[4] == 'trip':
                    still[j] = stop
        words_ = [big(w[2], w[4], lambda k, j=j: colors[j, k]) for j, w in enumerate(g)]
        for i, w in enumerate(g):
            till = min(stop, g[i + 1][0]) if i + 1 < len(g) else stop
            if till <= w[0]:
                continue
            edges = sorted({w[0], till, *(x for x in (*turns, *still.values()) if w[0] < x < till)})
            for p, q in zip(edges, edges[1:]):
                tags = ['\\alpha&HFF&' if j > i or p < still.get(j, 0) - .001 else '\\alpha&HA0&\\t(0,90,\\alpha&H00&)' if j == i and p == w[0] else '\\alpha&H00&' for j in range(len(g))]
                if all(x == '\\alpha&HFF&' for x in tags):
                    continue
                pop = '\\fscx80\\fscy80\\t(0,90,\\fscx100\\fscy100)' if not i and p == w[0] else ''
                x, y = where(p)
                out.append(f"Dialogue: 0,{t(p)},{t(q)},M,,0,0,0,,{{\\pos({x},{y}){how}{pop}}}" + '\\N'.join(' '.join(f'{{{tags[j]}}}{words_[j]}' for j in r) for r in rows))
    return out


def t(s):
    s = max(0, s)
    return f'{int(s // 3600)}:{int(s // 60) % 60:02}:{s % 60:05.2f}'


def ass_color(c):
    c = c if re.fullmatch(r'#[0-9a-fA-F]{6}', c) else '#ffffff'
    return f'&H00{c[5:7]}{c[3:5]}{c[1:3]}'.upper()


def safe(s):
    return re.sub(r'[{}\\\r\n]', '', s)


def captions(clip, people):
    look, a, segs = clip['look'], 0, keeps(clip)
    m = mapper(segs)
    b = m(clip['out'])   # from here on, times are in the finished video
    words = spoken(clip, segs, m)
    font, size = safe(look['font']).replace(',', ''), min(160, max(40, int(look['size'])))
    y = int(H * capy(look))
    style = look['style']
    out = ['[Script Info]', 'ScriptType: v4.00+', f'PlayResX: {W}', f'PlayResY: {H}', 'WrapStyle: 0', 'ScaledBorderAndShadow: yes', '[V4+ Styles]',
           'Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding',
           f'Style: C,{font},{size},&H00FFFFFF,&H00FFFFFF,&H00100A08,&H80000000,{-heavy(font)},0,0,0,100,100,0,0,1,{size * .085:.1f},{size * .03:.1f},5,70,70,0,1',
           f'Style: T,{font},64,&H00201008,&H00201008,&H00FFFFFF,&H00FFFFFF,{-heavy(font)},0,0,0,100,100,0,0,3,18,0,8,110,110,250,1',
           f'Style: M,{font},{size},&H00FFFFFF,&H00FFFFFF,&H003D1A0B,&H00000000,{-heavy(font)},0,0,0,100,100,0,0,1,{size * .11:.1f},0,5,40,40,0,1',
           'Style: K,Segoe UI Semibold,62,&H00403A36,&H00403A36,&H00FFFFFF,&H00FFFFFF,0,0,0,0,100,100,0,0,3,20,0,8,110,110,190,1',
           'Style: F,Segoe UI Semibold,50,&H00FFFFFF,&H00FFFFFF,&H00100A08,&H00100A08,0,0,0,0,100,100,0,0,3,18,0,8,110,110,190,1',
           '[Events]', 'Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text']
    if look['titleon'] and clip['title'].strip():
        out.append(f"Dialogue: 1,{t(0)},{t(b - a)},T,,0,0,0,,{safe(clip['title'])}")
    elif look.get('opener') and clip.get('hook', '').strip():
        out.append(f"Dialogue: 1,{t(0)},{t(min(3, b - a))},K,,0,0,0,,{safe(clip['hook'])}")
    who = store.settings()['channel']
    if look.get('tag') and who and b - a > 8 and goodbye(look, b - a) is None:
        n = (look.get('signw') or 880) / 880
        x, y = (W / 2, 600 if look['titleon'] else 215) if look.get('signy') is None or look.get('signx') is None else (look['signx'] * W, look['signy'] * H)
        out.append(f"Dialogue: 1,{t(b - a - 2.2)},{t(b - a)},F,,0,0,0,,{{\\an5\\pos({x:.1f},{y:.1f})\\fs{50 * n:.1f}\\bord{18 * n:.1f}}}twitch.tv/{safe(who)}")
    if style == 'mine':
        return '\n'.join(out + mine(words, look, b, [f for f in shown(clip, m) if f['kind'] == 'zoom'], people)) + '\n'
    if style != 'off':
        gs = [[w] for w in words] if style == 'one' else groups(words)
        for gi, g in enumerate(gs):
            d = dress_of(look, g[0][3], people)
            g = [[*w[:2], safe(w[2]), *w[3:]] for w in g]
            hot, white, n = ass_color(d['hot']), '&H00FFFFFF', fit(g, d['size'], d['fw'])
            how = (f"\\fn{d['font']}\\b{heavy(d['font'])}" if g[0][3] in people else '') + (f'\\fs{n}' if g[0][3] in people or n != size else '')
            after = gs[gi + 1][0][0] if gi + 1 < len(gs) else b - a
            end = min(after, g[-1][1] + .45, b - a)
            nexts = [g[i + 1][0] if i + 1 < len(g) else end for i in range(len(g))]
            ink = lambda j, p: hot if (style == 'pop' and g[j][0] - .001 <= p < nexts[j] - .001) or (style == 'one' and gi % 3 == 1) else white
            still = {}
            for j, w in enumerate(g):
                if moving(w) and w[2] and w[0] < end - .01:
                    lines, still[j] = dance(g, j, [range(len(g))], n, 'C', lambda p: (W // 2, y), how, style == 'one', nexts, end, lambda k, p, j=j: ink(j, p), '&H00100A08')
                    out += lines
                    if w[4] == 'trip':
                        still[j] = end
            edges = sorted({g[0][0], end, *(x for x in (*(nexts if style == 'pop' else []), *(g[j][0] for j in still), *still.values()) if g[0][0] < x < end)})
            for p, q in zip(edges, edges[1:]):
                line = []
                for j, w in enumerate(g):
                    word = big(w[2], w[4])
                    if g[j][0] - .001 <= p < still.get(j, 0) - .001:
                        word = f'{{\\alpha&HFF&}}{word}{{\\alpha&H00&}}'
                    elif ink(j, p) == hot and style == 'pop':   # the word you're saying lights up
                        grow = '' if j in still else '\\fscx92\\fscy92\\t(0,80,\\fscx108\\fscy108)' if p == w[0] else '\\fscx108\\fscy108'
                        word = f'{{\\c{hot}&{grow}}}{word}{{\\c{white}&\\fscx100\\fscy100}}'
                    line.append(word)
                pop = ('\\fscx82\\fscy82\\t(0,90,\\fscx100\\fscy100)' if p == g[0][0] else '') + (f'\\c{hot}&' if gi % 3 == 1 else '') if style == 'one' else ''
                if style == 'one' and p < still.get(0, 0) - .001:
                    continue
                out.append(f"Dialogue: 0,{t(p)},{t(q)},C,,0,0,0,,{{\\pos({W // 2},{y}){how}{pop}}}{' '.join(line)}")
    return '\n'.join(out) + '\n'


def shown(clip, m):
    """The reactions and zooms, with their times in the finished video."""
    out = [{**f, 'end': m(f['at'] + f['len']), 'was': f['at'], 'at': m(f['at'])} for f in clip.get('fx') or [] if f['kind'] in ('face', 'zoom', 'push', 'away')]
    return [f for f in out if f['end'] - f['at'] > .1]


def moves(clip, m):
    """When each kind of transition happens in the finished video."""
    out, end = {}, m(clip['out'])
    lo, hi = clip.get('span') or (.05, end - .05)
    for c in clip.get('cuts') or []:
        if c['t'] != 'none' and lo < m(c['at']) < hi:
            out.setdefault(c['t'], set()).add(round(m(c['at']), 3))
    for f in clip.get('fx') or []:
        if f['kind'] == 'move' and clip['in'] <= f['at'] < clip['out']:
            out.setdefault(f['t'], set()).add(round(m(f['at']), 3))
    return {k: sorted(v) for k, v in out.items()}


STILL = {'fade': .5, 'slide': .4, 'wipe': .45}                  # how long these transitions take. page.html has the same numbers
JUMPS = (14, -22, 30, -12, 24, -34, 10, -18)                      # and how far the colors jump in a glitch


def curve(f, k, base):
    """Follows the keyframes of one number. u is the time since the picture came in."""
    ks = f.get('keys') or []
    if not ks:
        return f'{base:.4f}'
    out = f'{ks[-1][k]:.4f}'
    for a, b in zip(ks[-2::-1], ks[:0:-1]):
        n = max(.001, b['t'] - a['t'])
        p = f"clip(((t-{f['at']:.3f})-{a['t']:.3f})/{n:.3f},0,1)"
        p = {'in': f'({p}*{p})', 'out': f'(1-(1-{p})*(1-{p}))', 'over': f'(1+2.70158*pow({p}-1,3)+1.70158*pow({p}-1,2))'}.get(f.get('ease'), f'({p}*{p}*(3-2*{p}))' if f.get('ease') else p)
        out = f"if(lt(t-{f['at']:.3f},{b['t']:.3f}),{a[k]:.4f}+{b[k] - a[k]:.4f}*{p},{out})"
    return out


def effects(clip, w, h, m, rate='60/1', n=1, over='', dark=''):
    """Your face filling the screen, the pictures that pop in, and the transitions. Gives back the extra inputs and the filters."""
    args, graph, last, fx = [], '', 'v', shown(clip, m)   # n is the first free input, and over is what aways gives back if it goes over everything
    zooms = [f for f in fx if f['kind'] == 'zoom']
    if zooms:
        cx, cy, cw, ch = clip['look']['cam']
        cam = (cx * w, cy * h, max(16, min(cw, 1 - cx) * w), max(16, min(ch, 1 - cy) * h))
        when = '+'.join(f"between(t,{f['at']:.3f},{f['end']:.3f})" for f in zooms)
        graph += f";[0:v]{crop(cover(*cam, W, H, .62), W, H)}[z];[v][z]overlay=enable='{when}'[vz]"
        last = 'vz'
    close = push(pushes(clip, m, 'all'), rate, home(clip['look'], 'all', w, h), w, h)
    if close:   # only the picture zooms. Emotes and captions stay the way they are
        graph += f';[{last}]{close[1:]}[vp]'
        last = 'vp'
    if over:
        graph += f';[{last}]fps={rate}:start_time=0{over}[va]'
        last = 'va'
    if dark:   # the dark edges. Emotes and captions stay bright
        args += ['-i', dark]
        graph += f';[{n}:v]format=rgba[dk];[{last}][dk]overlay=eof_action=repeat[vd]'
        last, n = 'vd', n + 1
    tr = sounds.tracks(clip)
    for f in sorted(fx, key=lambda f: (f.get('tr', 'v2'), f['at'])):   # a higher track goes on top
        if f['kind'] == 'face' and tr[f.get('tr', 'v2')]['off']:
            continue
        p = faces.path(f.get('f')) if f['kind'] == 'face' else None
        if not p:
            continue
        u, go = f"(t-{f['at']:.3f})", max(0, f['at'])   # in a whole stream it can already be on the screen when this part starts
        pop = f'*if(lt({u},.1),.3+8.5*{u},if(lt({u},.18),1.15-1.875*({u}-.1),1))' if f.get('pop', True) else ''
        if faces.moving(f['f']):
            args += ['-ss', f"{(f.get('from') or 0) + go - f['at']:.3f}", '-t', f"{f['end'] - go:.3f}", '-i', p]
        else:
            args += (['-ignore_loop', '0'] if p.lower().endswith('.gif') else ['-loop', '1', '-framerate', '60' if f.get('keys') else '30']) + ['-t', f"{f['end'] - go:.3f}", '-i', p]
        graph += (f";[{n}:v]format=rgba,{'fps=60,' if f.get('keys') and p.lower().endswith('.gif') else ''}setpts=PTS-STARTPTS+{go:.3f}/TB,scale=w='max(8,({curve(f, 'size', f['size'])}){pop})':h=-1:eval=frame[e{n}];"
                  f"[{last}][e{n}]overlay=x='({curve(f, 'x', f['x'])})*{W}-w/2':y='({curve(f, 'y', f['y'])})*{H}-h/2':eof_action=pass:enable='between(t,{f['at']:.3f},{f['end']:.3f})'[v{n}]")
        last, n = f'v{n}', n + 1
    mv = moves(clip, m)
    if 'whip' in mv:   # a quick sideways blur
        near = '+'.join(f'between(t,{x - .13:.3f},{x + .13:.3f})' for x in mv['whip'])
        mid = '+'.join(f'between(t,{x - .06:.3f},{x + .06:.3f})' for x in mv['whip'])
        graph += f";[{last}]avgblur=sizeX={round(28 * K)}:sizeY=1:enable='{near}',avgblur=sizeX={round(90 * K)}:sizeY=2:enable='{mid}'[mw]"
        last = 'mw'
    if 'flash' in mv:
        graph += f";[{last}]eq=eval=frame:brightness='" + '+'.join(f'.8*max(0,1-abs(t-{x:.3f})/.15)' for x in mv['flash']) + "'[mf]"
        last = 'mf'
    if 'zoom' in mv:   # a quick punch in and out
        big = '1+' + '+'.join(f'.28*max(0,1-abs(t-{x:.3f})/.17)' for x in mv['zoom'])
        near = '+'.join(f'between(t,{x - .17:.3f},{x + .17:.3f})' for x in mv['zoom'])
        graph += f";[{last}]split[ma][mb];[mb]scale=w='2*trunc({W}*({big})/2)':h='2*trunc({H}*({big})/2)':eval=frame[mc];[ma][mc]overlay=x='(W-w)/2':y='(H-h)/2':enable='{near}'[mz]"
        last = 'mz'
    for t, long in STILL.items():   # the last picture before it stays for a moment, and goes away on top of the new one. A cut only has the one side
        if t not in mv:
            continue
        on = '+'.join(f'between(t,{x - .001:.3f},{x + long:.3f})' for x in mv[t])
        p = '+'.join(f'between(PT,{x - .001:.3f},{x + long:.3f})*clip((PT-{x:.3f})/{long},0,1)' for x in mv[t])
        soft = f'({p})'
        soft = f'({soft}*{soft}*(3-2*{soft}))'
        graph += f";[{last}]split[{t}a][{t}b];[{t}b]select='not({on})'[{t}s];"
        if t == 'slide':
            graph += f"[{t}a][{t}s]overlay=x='-W*{soft.replace('PT', 't')}':enable='{on}'[{t}o]"
        elif t == 'fade':
            graph += f'[{t}s]fps={rate}:start_time=0,format=yuva420p' + ''.join(f",fade=t=out:st={x:.3f}:d={long}:alpha=1:enable='between(t,{x - .001:.3f},{x + long:.3f})'" for x in mv[t]) + f"[{t}k];[{t}a][{t}k]overlay=enable='{on}'[{t}o]"
        else:   # a picture that's black on the left and white on the right slides along, and says what you still see of the old picture
            graph += (f"color=black:s={2 * W}x{H}:r={rate}:d={max(mv[t]) + 1:.3f},drawbox=x={W}:w={W}:h={H}:color=white:t=fill,format=gray,crop={W}:{H}:x='{W}-{W}*{soft.replace('PT', 't')}':y=0[{t}m];"
                      f"[{t}s]fps={rate}:start_time=0,format=yuv420p[{t}n];[{t}n][{t}m]alphamerge[{t}k];[{t}a][{t}k]overlay=enable='{on}'[{t}o]")
        last = f'{t}o'
    if 'black' in mv:
        graph += f';[{last}]' + ','.join(f"fade=t=out:st={x - .22:.3f}:d=0.22:enable='between(t,{x - .22:.3f},{x:.3f})',fade=t=in:st={x:.3f}:d=0.22:enable='between(t,{x:.3f},{x + .22:.3f})'" for x in mv['black']) + '[mk]'
        last = 'mk'
    if 'glitch' in mv:   # red and blue jump away from each other
        graph += f';[{last}]' + tune.RGB + ''.join(f",rgbashift=rh={round(s * K)}:bh={-round(s * K)}:enable='" + '+'.join(f'between(t,{x - .12 + i * .04:.3f},{x - .121 + (i + 1) * .04:.3f})' for x in mv['glitch']) + "'" for i, s in enumerate(JUMPS)) + f',{tune.YUV}[mg]'
        last = 'mg'
    if 'shake' in mv:
        graph += f';[{last}]null'
        for x in mv['shake']:
            u = f'((in-1)/({rate})-{x:.3f})'
            a = f'(1-clip({u}/.45,0,1))'
            z, dx, dy = f'(.03*{a})', f'(.024*{a}*sin({u}*61))', f'(.017*{a}*sin({u}*47+1))'
            l, r, o, b = f'W*({z}+{dx})', f'W*(1-{z}+{dx})', f'H*({z}+{dy})', f'H*(1-{z}+{dy})'
            graph += f",perspective=x0='{l}':y0='{o}':x1='{r}':y1='{o}':x2='{l}':y2='{b}':x3='{r}':y3='{b}':sense=source:interpolation=linear:eval=frame:enable='between(t,{x:.3f},{x + .45:.3f})'"
        graph += '[mj]'
        last = 'mj'
    return args, graph, last


def same_as(*what):
    """A short name for everything that ends up in a video. If it's the same as last time, so is the video."""
    code = [os.path.getmtime(os.path.join(os.path.dirname(__file__), n)) for n in sorted(os.listdir(os.path.dirname(__file__))) if n.endswith('.py')]
    return hashlib.sha1(json.dumps([what, code], default=str).encode()).hexdigest()


def make(vid, cid, tell=lambda say: None):
    """Gives back the name of the finished file."""
    clip = store.clip_of(store.load(vid), cid)
    d, segs = store.folder(vid), keeps(clip)
    m = mapper(segs)
    there = {n[:-4] for n in os.listdir(d) if n.endswith('.mp4')}
    clip['fx'] = [{**f, 'path': os.path.join(d, f['f'] + '.mp4')} if f['kind'] == 'away' else f for f in clip.get('fx') or [] if f['kind'] != 'away' or f['f'] in there]
    from . import chat
    clip['fx'] = [{**f, 'f': chat.starred(f['f'], bool(clip['look'].get('censor')))} if faces.over(f) else f for f in clip['fx']]
    src, span, dur = os.path.join(d, cid + '.mp4'), clip['out'] - clip['in'], m(clip['out'])
    if dur < 3:
        raise Oops('The clip has to be at least 3 seconds long, and your cuts leave less than that.')
    w, h = size_of(src)
    words = captions(clip, {p['id']: p for p in voices.people()})
    with open(os.path.join(d, cid + '.ass'), 'w', encoding='utf-8') as f:
        f.write(words)
    rate = rate_of(src)
    grade, voice = clip['look'].get('grade') or {}, clip['look'].get('voice') or {}
    tint = tune.cube(d, grade)
    away, over = aways(clip, d, m, rate, tint)
    apart = clip['look']['layout'] in ('stack', 'bubble')   # then you stay in the picture, and only the game changes
    more, fx, last = effects(clip, w, h, m, rate, 1 + away.count('-i'), '' if apart else over, tune.edges(d, grade, W, H))
    more = away + more
    me, it = (push(pushes(clip, m, on), rate, home(clip['look'], on, w, h), w, h, on) for on in ('me', 'game'))
    graph, sound = layout(clip['look'], w, h, me, it + (f',fps={rate}:start_time=0' + over if over and apart else '')) + fx, '[0:a]'
    heard = tune.heard(d, clip, tell)   # the same video, with a cleaner voice in it
    calm = sounds.edges(heard, segs, clip['words'])
    def soft(i):   # every piece starts and stops softly, and without scraps
        (s, e), (x, y) = segs[i], calm[i]
        return f'afade=t=in:st={x:.3f}:d=0.012,afade=t=out:st={max(0, e - s - y - .012):.3f}:d=0.012'
    if len(segs) > 1 or segs[0] != (clip['in'], clip['out']):   # put the pieces that stay behind each other first
        n, a, pre, k = len(segs), clip['in'], '', graph.count('[0:v]')
        pre = f'[0:v]split={n}' + ''.join(f'[p{i}]' for i in range(n)) + f';[0:a]asplit={n}' + ''.join(f'[q{i}]' for i in range(n))
        x, y = map(int, rate.split('/'))
        for i, (s, e) in enumerate(segs):   # never a picture longer than the sound, or every cut moves the rest of the video a bit away from the captions
            v, still = tune.fast(segs[i]), getattr(segs[i], 'hold', 0)
            long = (e - s) / v
            film = f'trim=end_frame=1,tpad=stop_mode=clone:stop_duration={long + .2:.3f},' if still else f'setpts=PTS/{v:.5f},' if v != 1 else ''
            hush = f',volume=0,apad=whole_dur={long:.4f}' if still else tune.tempo(v)
            pre += (f';[p{i}]trim={s - a:.3f}:{e - a:.3f},setpts=PTS-STARTPTS,{film}fps={rate}:start_time=0,trim=end_frame={max(1, int(long * x / y + .001))}[s{i}];[q{i}]atrim={s - a:.3f}:{e - a:.3f},asetpts=PTS-STARTPTS,'
                    f'{soft(i)}{hush}[r{i}]')
        pre += ';' + ''.join(f'[s{i}][r{i}]' for i in range(n)) + f'concat=n={n}:v=1:a=1[all][aud];[all]fps={rate}:start_time=0,{tint and tint + ","}split={k}' + ''.join(f'[u{i}]' for i in range(k)) + ';'
        for i in range(k):
            graph = graph.replace('[0:v]', f'[u{i}]', 1)
        graph, sound = pre + graph, '[aud]'
    else:   # every part of the picture runs on the same clock. Otherwise your camera and the game drift a few pictures apart
        k = graph.count('[0:v]')
        for i in range(k):
            graph = graph.replace('[0:v]', f'[u{i}]', 1)
        graph = f'[0:v]fps={rate}:start_time=0,{tint and tint + ","}split={k}' + ''.join(f'[u{i}]' for i in range(k)) + ';' + graph
        sound = f'[0:a]{soft(0)},'
    at = goodbye(clip['look'], dur)
    if at is not None:   # your moving Twitch name, on top of everything but the captions
        size = '' if at[2] == 880 else f'premultiply=inplace=1,scale={at[2]}:{at[3]}:flags=lanczos,unpremultiply=inplace=1,'
        graph += f";[{1 + more.count('-i')}:v]format=rgba,{size}setpts=PTS-STARTPTS+{dur - BYE:.3f}/TB[bye];[{last}][bye]overlay={at[0]}:{at[1]}:eof_action=repeat:enable='gte(t,{dur - BYE:.3f})'[vb]"
        more, last = more + ['-i', SIGN], 'vb'
    noise, mix = sounds.mix(clip, m, dur, 1 + more.count('-i'), sound, sounds.lift(heard, segs), tune.talks([[m(w[0]), m(w[1])] for w in clip['words'] if w[2].strip() and any(s <= (w[0] + w[1]) / 2 <= e for s, e in segs)]) if voice.get('duck') else [])
    graph += f';[{last}]ass={cid}.ass,format=yuv420p[o];{mix}'
    with open(os.path.join(d, cid + '.graph'), 'w', encoding='utf-8') as f:   # in a file, because lots of keyframes don't fit in a command
        f.write(graph)
    # the processor makes a nicer picture than the graphics card here, in about the same time
    enc = ['-c:v', 'libx264', '-preset', 'medium', '-crf', '19', '-maxrate', '18M', '-bufsize', '30M']
    part, even_ = cid + '-part.mp4', cid + '-even.mkv'
    done, mark = os.path.join(d, cid + '-done.mp4'), os.path.join(d, cid + '.same')
    used = [src, heard] + [b for a, b in zip([*more, *noise], [*more, *noise][1:]) if a == '-i']
    now = same_as(words, graph, more, noise, enc, clip['in'], span, clip['look']['cam'], [(p, os.path.getmtime(p), os.path.getsize(p)) for p in used if os.path.exists(p)])
    try:   # nothing changed since the last time, so that video is still right
        with open(mark, encoding='utf-8') as f:
            if f.read() == f'{now} {os.path.getsize(done)} {os.path.getmtime(done)}':
                os.remove(os.path.join(d, cid + '.ass'))
                return cid + '-done.mp4'
    except OSError:
        pass
    new = smooth.smooth(src, clip['look']['cam'], os.path.join(d, even_), clip['in'], span, [(s - clip['in'], e - clip['in']) for s, e in segs])   # fill the skipped pictures
    source, extra = ['-ss', f"{clip['in']:.3f}", '-t', f'{span:.3f}', '-i', os.path.basename(heard)], []
    if new:
        extra = ['-i', even_]
        with open(os.path.join(d, cid + '.graph'), 'w', encoding='utf-8') as f:
            f.write(new.replace('{n}', str(1 + [*more, *noise].count('-i'))) + ';' + graph.replace('[0:v]', '[src]'))
    # some sounds have chapters in them. Those stay out of the video
    def line(x):
        if x.startswith('out_time_us=') and x[12:].isdigit():
            tell(f'Making it, {min(99, int(int(x[12:]) / 10000 / dur))}%')
    r = start([tool('ffmpeg'), '-v', 'error', '-progress', 'pipe:1', '-y', *source, *more, *noise, *extra, '-/filter_complex', cid + '.graph',
                        '-map', '[o]', '-map', '[snd]', '-map_metadata', '-1', '-map_chapters', '-1', '-t', f'{dur:.3f}', *enc, '-g', '120', '-fpsmax', '60', '-ar', '48000', '-c:a', 'aac', '-b:a', '192k',
                        '-movflags', '+faststart', part], line=line, cwd=d, creationflags=QUIET | subprocess.BELOW_NORMAL_PRIORITY_CLASS)   # so a stream or a game goes first
    if new:
        os.remove(os.path.join(d, even_))
    if r.returncode:
        raise Oops("The video couldn't be made. " + (r.stderr.strip().splitlines() or [''])[-1][:200])
    store.put(os.path.join(d, part), done)
    with open(mark, 'w', encoding='utf-8') as f:
        f.write(f'{now} {os.path.getsize(done)} {os.path.getmtime(done)}')
    os.remove(os.path.join(d, cid + '.ass'))
    return cid + '-done.mp4'
