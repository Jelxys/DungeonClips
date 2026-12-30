"""Captions that sound like they look. Words you drag out get more letters, words you trip over get written down the way you said them, and both of them move.

A word in a clip is [start, end, text, who says it, picked by you, how it moves, what it said before it was changed]. The last two are only there if it's a lively one.
The movement is the same in page.html. If you change a number here, change it there too.
"""
import difflib, math, re
import numpy as np

MOVES = ('shake', 'wave', 'grow', 'trip', 'mock')
STEP = .05            # the letters go from one spot to the next this often
LONGEST = 13          # letters
# the listener writes things down like the example it gets, so this one has cut off and dragged out words in it
EXAMPLE = "I- I- you gotta- a- li- like, wh- what? Nooooooo! Whaaaaat! I, uh, w- wait, wait, pleeeease! B- but- the- the thing..."


# ---------- HOW THE LETTERS MOVE ----------
def noise(k, i, axis):
    j = k * 73 + i * 151 + axis * 37 + 11
    return j * j * j % 997 / 498 - 1


def sizes(text, move):
    """How big each letter is, in percent."""
    n = len(text)
    if move == 'grow':   # louder and louder
        return [math.floor(100 + 40 * k / max(1, n - 1) + .5) for k in range(n)]
    if move == 'mock':   # bIg AnD sMaLl
        return [112 if k % 2 else 78 for k in range(n)]
    return [100] * n


def wide(text, move):
    return sum(sizes(text, move)) / 100


def dragged(text):
    return bool(re.search(r'([^\W\d_])\1\1', text, re.I))


def hold(w):
    return min(2.5, max(.3, w[1] - w[0]))


def rest(w):
    """When the letters stop moving, counted from the start of the word."""
    return hold(w) + .25


def ease(p):
    p = min(1, max(0, p))
    return p * p * (3 - 2 * p)


def state(text, move, long, k, i, typed):
    """Letter k at step i: how far it is from its place (1 is the size of the letters), how big it is, and if it's there yet."""
    n, u = len(text), i * STEP
    a = (.8 * long * k / n if dragged(text) else min(.03 * k, .5 * long * k / n)) if typed else 0
    big = 1 + .5 * max(0, 1 - (u - a) / .12) if typed else 1
    calm = 1 if u <= long else max(0, 1 - (u - long) / .25)
    x = y = 0
    if move == 'shake':
        x, y = .05 * noise(k, i, 0) * calm, .07 * noise(k, i, 1) * calm
    elif move == 'wave':
        y = -.14 * math.sin(2 * math.pi * (1.7 * u - .13 * k)) * calm
    elif move == 'grow':
        x, y = .04 * noise(k, i, 0) * calm * k / n, .05 * noise(k, i, 1) * calm * k / n
    elif move == 'mock':
        y = .08 * math.sin(2 * math.pi * (2.4 * u + k % 2 / 2)) * calm
    elif move == 'trip':   # it falls over at the end, and stays that way
        v = u - .4 * long
        down = ease(v / .16) + .35 * math.sin(math.pi * min(1, max(0, (v - .16) / .2)))
        x, y = .03 * noise(k, i, 0) * calm, .34 * ((k + 1) / n) ** 1.6 * down + .02 * noise(k, i, 1) * calm
    return x, y, big, u >= a - 1e-6


def steps(w, move, typed, splits, until):
    """Everything the letters of one word do, as [from, to, letter, spot, next spot, size, next size]. Until when it moves is given back too."""
    text, long, out = w[2], hold(w), []
    end = min(until, w[0] + rest(w))
    cuts = {round(w[0] + i * STEP, 3) for i in range(int(rest(w) / STEP + 1.001))}
    cuts = sorted({x for x in cuts | {round(x, 3) for x in splits} if w[0] - 1e-6 <= x < end - .004} | {round(end, 3)})
    for p, q in zip(cuts, cuts[1:]):
        i = int((p - w[0]) / STEP + 1e-6)
        f, g = (p - w[0]) / STEP - i, (q - w[0]) / STEP - i
        for k in range(len(text)):
            a, b = state(text, move, long, k, i, typed), state(text, move, long, k, i + 1, typed)
            if a[3]:
                mix = lambda t: [x + (y - x) * t for x, y in zip(a[:3], b[:3])]
                s, e = mix(f), mix(g)
                out.append((p, q, k, s[:2], e[:2], s[2], e[2]))
    if move == 'trip' and until > end + .004:
        last = [state(text, move, long, k, 10_000, False) for k in range(len(text))]
        cuts = sorted({round(end, 3), round(until, 3), *(round(x, 3) for x in splits if end < x < until)})
        out += [(p, q, k, last[k][:2], last[k][:2], 1, 1) for p, q in zip(cuts, cuts[1:]) for k in range(len(text))]
    return out, end


# ---------- WORDS THAT GET DRAGGED OUT ----------
def held(words, sound):
    """How many seconds every word is really held, and where in the word that is. It looks for a voice that stays on the same sound."""
    from faster_whisper.vad import get_vad_model
    from . import voices
    if len(sound) < 1600 or not words:
        return [(0, 0)] * len(words)
    b = voices.bands(sound)[:, :56]
    n, v = len(b), np.asarray(get_vad_model()(np.pad(sound, (0, -len(sound) % 512)))).reshape(-1)
    talk = np.interp(np.arange(n) * .01 + .0125, np.arange(len(v)) * .032 + .016, v)
    x, size = np.pad(sound.astype(np.float32), (0, 640)), 640
    win = np.hanning(size).astype(np.float32)
    flat = np.fft.irfft(np.abs(np.fft.rfft(win, 2048)) ** 2)[:300]
    tone = np.zeros(n)
    for i in range(0, n, 2000):   # a voice repeats itself 70 to 420 times a second
        f = x[(np.arange(i, min(n, i + 2000)) * 160)[:, None] + np.arange(size)[None]]
        ac = np.fft.irfft(np.abs(np.fft.rfft((f - f.mean(1, keepdims=True)) * win, 2048)) ** 2)[:, :300]
        tone[i:i + 2000] = (ac / np.maximum(ac[:, :1], 1e-9) / (flat / flat[0]))[:, 38:229].max(1)
    c = b - b.mean(1, keepdims=True)
    c /= np.linalg.norm(c, axis=1, keepdims=True) + 1e-6
    same = np.zeros(n)
    same[6:] = (c[6:] * c[:-6]).sum(1)   # the same as 60 ms ago
    ok = (talk > .5) & (tone > .5) & (same > .55)
    out = []
    for w in words:
        a, z = int(w[0] * 100), min(n, int(w[1] * 100) + 1)
        best, i = (0, 0), a
        while i < z:
            if not ok[i]:
                i += 1
                continue
            j = last = i
            while j + 1 < z and j - last < 4:
                j += 1
                if ok[j]:
                    last = j
            if (last - i + 1) * .01 > best[0]:
                best = (last - i + 1) * .01, ((i + last) / 2 - a) / max(1, z - a)
            i = last + 1
        out.append(best)
    return out


def stretch(text, secs, spot=1):
    """Writes a word the way it sounds when you drag it out, like nooooo or whaaaat."""
    m = re.fullmatch(r"([^\w]*)([\w'’]+?)([^\w]*)", text)
    if not m or dragged(text) or re.search(r'\d', text):
        return text
    a, word, z = m.groups()
    low = word.lower().replace('’', "'")
    if len(word) > 11 or low == 'i':
        return text
    if low[:2] == "i'":   # I'mmmm
        return text[:m.end(2)] + low[-1] * min(LONGEST - len(word), max(3, round((secs - .16) / .08))) + z
    more = min(LONGEST - len(word), max(3, round((secs - .16) / .08)))
    if more < 2:
        return text
    stem = low.split("'")[0]
    spots = [x for x in re.finditer('[aeiouy]+', stem) if not (x[0] == 'y' and x.start() == 0)]
    if len(spots) > 1 and spots[-1][0] == 'e' and spots[-1].end() == len(stem) and len(stem) > 2:
        spots.pop()   # you don't hear that one
    if not spots:
        at = len(stem) - 1   # hmm, shh
    else:
        s = min(reversed(spots), key=lambda x: abs((x.start() + x.end()) / 2 / len(low) - spot)) if len(spots) > 1 else spots[0]
        if s.end() == len(stem):
            at = s.end() - 1
        elif re.fullmatch('[aeou]h', stem):
            at = 1
        else:
            at = s.end() - 1 if s[0] in ('ou', 'io', 'ye', 'yo', 'you') else s.start()
    twice = at > 1 and low[at - 1] == low[at - 2] and low[at - 1] not in 'aeiouy'   # whaaaat
    ch = word[at].lower() if not word.isupper() else word[at]
    return a + word[:at] + (word[at - 1] if twice else '') + word[at] + ch * (more - twice) + word[at + 1:] + z


def drag(words, sound, loud=lambda a, b: False):
    """Marks the words that get dragged out, and writes them longer."""
    n = 0
    for w, (secs, spot) in zip(words, held(words, sound)):
        if secs < .42 or (len(w) > 5 and w[5]):
            continue
        new = stretch(w[2], secs, spot)
        if new == w[2]:
            continue
        w[:] = [*w[:3], *(w[3:5] if len(w) > 4 else ['', 0]), 'shake' if loud(w[0], w[1]) else 'wave', w[2]]
        w[2], n = new, n + 1
    return n


# ---------- WORDS YOU TRIP OVER ----------
# words that a sentence doesn't stop on, so a dash after one of these means it got cut off
UNDONE = set("a an the i i'm i'll i'd i've you you're u we we're they they're he's she's it's that's there's this my your our his her their its in on at to of for from with and but or so if when because cause like just is are was were wasn't isn't "
             "do does did didn't don't can can't could would should will gonna gotta wanna want have has had let me let's what what's how why who w wh th b li uh um".split())


def bare(t):
    return re.sub(r"[^\w']", '', t.lower().replace('’', "'"))


def pieces(raw):
    """The listener writes a cut off word as a word with a dash after it. This puts them together: [start, end, text, how sure, cut off]."""
    out = []
    for s, e, t, p in raw:
        if re.fullmatch(r'[-\u2013\u2014]+', t):
            if out:
                out[-1][4] = True
            continue
        cut = bool(re.search(r'\w[-\u2013\u2014]+$', t))
        t = t.rstrip('-\u2013\u2014') if cut else t
        if t.startswith('-') and out and s - out[-1][1] < .1:   # auto -snap is one word
            out[-1][1], out[-1][2] = e, out[-1][2] + t
            continue
        if bare(t):
            out.append([s, e, t, p, cut])
    return out


def weave(words, new):
    """Puts the cut off words, and words that were missing, in between the ones that are there. Your own words stay the way they are."""
    a, b = [bare(w[2]) for w in words], [bare(w[2]) for w in new]
    out, n = [], [0, 0]
    used = {}
    ops = difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    for x, (kind, i, j, p, q) in enumerate(ops):
        if kind == 'equal':
            for k in range(j - i):
                w, v = list(words[i + k]), new[p + k]
                then = bare(words[i + k + 1][2]) if i + k + 1 < len(words) else ''
                follows = k + 1 < j - i or p + k + 1 >= len(new) or b[p + k + 1] != then and x + 1 < len(ops) and ops[x + 1][0] == 'insert'
                if v[4] and not (len(w) > 5 and w[5]) and (w[2].endswith('...') or follows and (b[p + k] in UNDONE or b[p + k] in b[p + k + 1:p + k + 4])):   # it's there already, but it got cut off
                    w = [*w[:3], *(w[3:5] if len(w) > 4 else ['', 0]), 'trip', w[2]]
                    w[2], n[0] = w[2].rstrip('.,!?') + '-', n[0] + 1
                used[len(out)] = v
                out.append(w)
            continue
        run, old = new[p:q], [list(w) for w in words[i:j]]
        last = max((k for k, v in enumerate(run) if v[4]), default=-1)
        if last < 0 and kind == 'insert' and 0 < len(run) <= 6:   # the same words again, like let me let me try, or words that just weren't written down
            again = b[q:q + len(run)] == b[p:q] or b[max(0, p - len(run)):p] == b[p:q]
            if not (again or (0 < x < len(ops) - 1 and np.mean([v[3] for v in run]) >= .7)):
                run = []
        elif last < 0:
            run = []
        else:
            run = run[:last + 1]
        if run and len(run) <= 9 and np.mean([v[3] for v in run]) >= .3:
            who = words[min(i, len(words) - 1)][3:5] if words else []
            who = [*who, *['', 0][len(who):]]
            for v in run:
                n[1] += 1
                out.append([v[0], v[1], v[2].rstrip('.,') + '-', *who, 'trip', ''] if v[4] else [v[0], v[1], v[2], *who])
                used[len(out) - 1] = v
                out[-1].append(None)   # marks it as new for a moment
        out += old
    fresh = [w and w[-1] is None for w in out]
    for k, w in enumerate(out):
        if fresh[k]:
            w.pop()
    for k, w in enumerate(out):   # the words right next to the new ones get their time from the same listen
        if not fresh[k] and k in used and (k and fresh[k - 1] or k + 1 < len(out) and fresh[k + 1]):
            w[0], w[1] = used[k][0], used[k][1]
    return space(out), n


def space(ws):
    """Makes sure that every word comes after the one before it, and is there long enough to see."""
    for i, w in enumerate(ws[1:], 1):
        w[0] = max(w[0], ws[i - 1][0])
    i = 0
    while i < len(ws):
        j = i
        while j + 1 < len(ws) and ws[j + 1][0] - ws[i][0] < .13 * (j + 1 - i):   # too close together, so they share the time
            j += 1
        if j > i:
            a = ws[i][0]
            z = max(ws[j][1], a + .13 * (j - i + 1))
            z = min(z, ws[j + 1][0]) if j + 1 < len(ws) and ws[j + 1][0] > a + .05 * (j - i + 1) else z
            for k in range(i, j + 1):
                ws[k][0], ws[k][1] = round(a + (z - a) * (k - i) / (j - i + 1), 2), round(a + (z - a) * (k - i + 1) / (j - i + 1), 2)
        i = j + 1
    for i, w in enumerate(ws):
        w[1] = max(w[1], w[0] + .05)
        if i + 1 < len(ws):
            w[1] = min(w[1], max(w[0] + .05, ws[i + 1][0]))
        w[0], w[1] = round(w[0], 2), round(w[1], 2)
    return ws


def tripped(sound, a, b):
    """Listens again to one part, and writes down every uh and cut off word this time."""
    from . import find, respell
    part = sound[int(a * 16000):int(b * 16000)]
    if len(part) < 8000:
        return []
    segs, _ = find.model(find.CAREFUL).transcribe(part, language='en', word_timestamps=True, vad_filter=True, beam_size=5, condition_on_previous_text=False, initial_prompt=EXAMPLE)
    raw = [[x.start + a, x.end + a, x.word.strip(), x.probability] for g in segs for x in g.words or [] if x.word.strip()]
    new = pieces(raw)
    for v, w in zip(new, find.steady([[max(0, v[0] - a), v[1] - a, v[2]] for v in new], part)):
        v[0], v[1] = round(w[0] + a, 2), round(w[1] + a, 2)
        v[2] = find.spelled(v[2])
    return respell.heard(new)


def enliven(words, sound, a, b, loud=lambda s, e: False, listen=None):
    """Gives back the lively words, and how many were dragged out, cut off, and missing. a and b are the part that gets listened to again."""
    mid = lambda w: (w[0] + w[1]) / 2
    before, inside, after = [w for w in words if mid(w) < a], [w for w in words if a <= mid(w) <= b], [w for w in words if mid(w) > b]
    before, inside, after = ([list(w) for w in x] for x in (before, inside, after))
    new = [v for v in (listen or tripped)(sound, a, b) if a + .05 <= v[0]]
    inside, (cut, more) = weave(inside, new) if new else (inside, (0, 0))
    out = before + inside + after
    return out, {'dragged': drag(out, sound, loud), 'cut': cut, 'more': more}


TEASE = ('words are hard', 'loading...', 'brain.exe stopped', 'take your time', 'still buffering...', 'english is tough', 'try that again', 'nailed it', '404 word not found', 'so close')
