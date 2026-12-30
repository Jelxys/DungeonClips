"""Replace a word: a name the captions keep getting wrong gets written the way you want, in one clip, in all of them, and in new ones."""
import re, time
from . import store

MOST = 200   # replacements it remembers


def core(t):
    return re.sub(r"^\W+|\W+$", '', t.replace('’', "'")).lower()


def split(text):
    """'Jon, John' are two ways the same word gets written."""
    out = []
    for x in str(text).split(','):
        x = ' '.join(x.split())[:60]
        if core(x) and core(x) not in [core(y) for y in out]:
            out.append(x)
    return out[:12]


def _same(text, want):
    """If this is the word, gives back what's around it: before, 's, and after."""
    m = re.fullmatch(r"(\W*)(.*?)((?:['’]s)?)(\W*)", text, re.S)
    if m and core(m[2]) == want:
        return m[1], m[3], m[4]
    m = re.fullmatch(r"(\W*)(.*?)(\W*)", text, re.S)   # the word itself can end in 's, like let's
    return (m[1], '', m[3]) if m and core(m[2]) == want else None


def _plain(w):
    """A word that's dragged out, like Seaaaan, counts as the word itself."""
    if len(w) > 6 and w[6]:
        return w[6]
    return re.sub(r'([^\W\d_])\1\1+', r'\1', w[2], flags=re.I)


def swap(ws, pairs):
    """Gives back the words with the replacements in them, and how many there were."""
    from . import lively
    pairs = [([core(x) for x in a.split() if core(x)], b.split()) for a, b in pairs]
    pairs = sorted((p for p in pairs if p[0] and p[1]), key=lambda p: -len(p[0]))
    out, n, i = [], 0, 0
    while i < len(ws):
        hit = None
        for a, b in pairs:
            run = ws[i:i + len(a)]
            if len(run) < len(a):
                continue
            new = [core(x) for x in b]
            if len(new) > len(a) and any(new[k:k + len(a)] == a and i >= k and [core(_plain(w)) for w in ws[i - k:i - k + len(new)]] == new for k in range(len(new) - len(a) + 1)):
                continue   # Jon is already Jon Paul here
            got = [_same(_plain(w), x) for w, x in zip(run, a)]
            if any(g is None for g in got) or any(g[1] or re.search(r'[.!?]', g[2]) for g in got[:-1]):
                continue
            hit = a, b, run, got
            break
        if not hit:
            out.append(ws[i])
            i += 1
            continue
        a, b, run, got = hit
        text = list(b)
        first = re.sub(r'^\W+', '', _plain(run[0]))
        if first[:1].isupper() and ' '.join(b).islower():   # the start of a sentence
            text[0] = text[0][:1].upper() + text[0][1:]
        text[0] = got[0][0] + text[0]
        text[-1] += got[-1][1] + got[-1][2]
        if len(text) == 1 and len(run) == 1 and _plain(run[0]) == run[0][2] == text[0]:
            out.append(run[0])
        elif len(text) == 1 and len(run) == 1:
            w = list(run[0])
            if len(w) > 5:   # it moves
                w[2] = lively.stretch(text[0], max(.6, w[1] - w[0])) if lively.dragged(w[2]) else text[0].rstrip('.,!?-') + '-' if re.search(r'\w-$', w[2]) else text[0]
                w[6:] = [text[0] if w[2] != text[0] else '']
            else:
                w[2] = lively.stretch(text[0], max(.6, w[1] - w[0])) if lively.dragged(w[2]) else text[0]
            out.append(w)
            n += 1
        else:   # a different number of words shares the time
            s, e = run[0][0], run[-1][1]
            long = [len(x) + 1 for x in text]
            at = 0
            for x, k in zip(text, long):
                out.append([round(s + (e - s) * at / sum(long), 2), round(s + (e - s) * (at + k) / sum(long), 2), x, *run[0][3:5]])
                at += k
            n += 1
        i += len(a)
    return out, n


def line(text, pairs):
    """The same for a title or a post."""
    n = 0
    for a, b in sorted(pairs, key=lambda p: -len(p[0])):
        rx = r'(?<![\w#@/.])' + r'\s+'.join(re.escape(x) for x in a.split()) + r"(?![\w/]|\.\w)"

        def put(m):
            nonlocal n
            around = text[max(0, m.start() - len(b)):m.end() + len(b)]
            if len(b) > len(a) and b.lower() in around.lower() and a.lower() in b.lower():
                return m[0]
            new = b[:1].upper() + b[1:] if m[0][:1].isupper() and b.islower() else b
            n += new != m[0]
            return new
        text = re.sub(rx, put, text, flags=re.I)
    return text, n


def kept():
    return [(a, b) for a, b in store.settings()['swaps']]


def heard(ws):
    """For words that just got written down."""
    p = kept()
    return swap(ws, p)[0] if p else ws


def said(text):
    p = kept()
    return line(text, p)[0] if p else text


def learn_it(olds, new):
    """Remembers it for new clips. Going back to an older spelling takes the old replacement away, so two can't fight each other."""
    with store.lock:
        was = store.settings()['swaps']
        out = [[a, b] for a, b in was if core(a) not in [core(x) for x in olds] and core(a) != core(new)]
        out = [[a, new if core(b) in [core(x) for x in olds] else b] for a, b in out]
        out += [[x if core(x) != core(new) else x.lower(), new] for x in olds if core(x) != core(new) or x.lower() != new]
        store.save_settings(swaps=out[-MOST:])


def clean(v):
    return [[str(a)[:60], str(b)[:60]] for a, b in v if core(str(a)) and str(b).strip()][:MOST]


def over(clips, pairs, dry):
    """The second layer of captions, for when somebody talks over somebody. Those words are a picture, so they get a new one: the name of the old one, and the new one, how much wider it is, and how many words."""
    from . import chat
    out = {}
    for name in {f['f'] for c in clips for f in c.get('fx') or [] if f['kind'] == 'face'}:
        q = chat.about(name)
        if q and q['s'] == 'say':
            t, n = line(chat.plain(q['p']), pairs)
            if n:
                now = name if dry else chat.quote({**q, 'p': [t]})
                out[name] = now, 1 if dry else chat.size(now)[0] / chat.size(name)[0], n
    return out


def run(olds, new, vod=None, cid=None, dry=False):
    """Replaces it in one clip, or in every clip. dry only counts."""
    from . import faces
    pairs, words, clips = [(x, new) for x in olds], 0, 0
    for vid in [vod] if vod else [v['id'] for v in store.vods()]:
        said_ = over([c for c in store.load(vid)['clips'] if not cid or c['id'] == cid], pairs, dry)   # drawing takes a second, so that's done before the lock

        def go(v):
            nonlocal words, clips
            for c in v['clips']:
                if cid and c['id'] != cid:
                    continue
                now = {}
                ws, n = swap(c['words'], pairs)
                if n:
                    now['words'] = ws
                for k in ('title', 'hook', 'caption'):
                    t, m = line(c.get(k) or '', pairs)
                    if m:
                        now[k], n = t[:{'title': 100, 'hook': 60, 'caption': 1500}[k]], n + m
                hits = [f['f'] for f in c.get('fx') or [] if f['kind'] == 'face' and f['f'] in said_]
                if hits:
                    n += sum(said_[f][2] for f in hits)
                    now['fx'] = [{**f, 'f': said_[f['f']][0], 'size': round(f['size'] * said_[f['f']][1]), **({'keys': [{**k, 'size': k['size'] * said_[f['f']][1]} for k in f['keys']]} if f.get('keys') else {})} if f['kind'] == 'face' and f['f'] in said_ else f for f in c['fx']]
                if not now:
                    continue
                words, clips = words + n, clips + 1
                if not dry:
                    faces.remember(c, ' '.join(sorted(now)))
                    c.update(now, edited=time.time())
        if dry:
            go(store.load(vid))
        else:
            store.change(vid, go)
    return {'n': words, 'clips': clips}
