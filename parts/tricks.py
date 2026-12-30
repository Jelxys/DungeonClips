"""What Claude, or any other AI, can do with the newer tools: slow motion, a frozen picture, funny voices, bleeps, a voice that reads chat out loud, colors, a cleaner voice, and sharper emotes.

faces.py asks for the edit. What gets told about these tools, and what happens with the answer, is in here. The switches for the edit that happens by itself are in Settings.
"""
import contextlib, os, re
from . import fx, sounds, store

NUM = lambda x, lo, hi, d=0.: min(hi, max(lo, float(x))) if isinstance(x, (int, float)) and not isinstance(x, bool) and x == x else d
SWITCHES = ('aispeed', 'aifun', 'airead', 'aicolor', 'aisharp')
N, T, I, B = {'type': 'number'}, {'type': 'string'}, {'type': 'integer'}, {'type': 'boolean'}
_obj = lambda **p: {'type': 'object', 'required': list(p), 'properties': p}
_list = lambda x: {'type': 'array', 'items': x}
_one = lambda *x: {'type': 'string', 'enum': list(x)}
HUSH = ('bleep', 'mute')
VOICES = ', '.join(f'{k} ({f[0].lower()})' if f[0].lower() != k else k for k, f in fx.FUN.items())

# ---------- THE EDIT THAT HAPPENS BY ITSELF ----------
LEAD = """moment: the biggest moment of the clip, and which of the next ones shows it best, in at most 15 words. Like "falls off right after bragging: freeze on the word after". Every clip has one, so decide on it first, and then really do it. The next ones make a clip look like a person edited it. One or two for each clip is right, and three for a loud or silly one. Give a clip none only when nothing happens in it at all. When you edit more than one clip, mix them, so the clips don't all have the same trick.
"""
SPEED = """speeds: 1 or 2 spots that go slower, faster, or stand still. None when a funny voice already does it, or when there is no moment for it.
how: freeze lets the picture stand still for a second, right when word from starts. It fits nearly every joke: on the word right after somebody says something silly or wrong, when somebody realizes what just happened, or right before the punchline. It's quiet then, so one sound on the same word works well. slow plays the words from to to at half speed, 1 to 3 seconds: a scream, a fall, a fail, a threat, a reveal, or a line that is said way too seriously. fast goes from the end of word from to the start of word to, and only when nobody talks there for 2 seconds or more and it has to stay in. If it doesn't have to stay in, make a cut.
"""
FUN = f"""voices: 0 to 2 spots where the sound of the clip changes, from word from to word to. how: {VOICES}. Use it where it makes the joke bigger: a chipmunk on something whiny or on a complaint, a monster on a threat or on rage, a cave or an echo on the last word of something dramatic, a robot on something said without any feeling, a phone when somebody reads out a message. At most 4 seconds, not on the punch word itself if somebody has to understand it, and not on words that are hard to understand already.
bleep is for one or two words. Always use it when somebody says a home address, a phone number, a password or the full name of somebody private. You can also use it as a joke, when a word that isn't a swear word sounds a lot worse with a bleep on it.
"""
READ = 'read: true lets a voice read the message out loud while everything else gets quieter. Viewers love that, so do it for the best message of a clip, and then word is the last word before a pause, right before somebody reacts to it. false when somebody reads it out in the clip already, when it would talk over the punchline, and for all other messages.\n'
COLOR = """color: how the whole clip looks. Pick one when the clip has a clear mood, and none when it's an ordinary funny moment. old (old tape) or mono (black and white) for a flashback or a sad and silly ending, night or cold for something scary, film for a calm story, vivid or pop for something loud and colorful, jelx for purple. amount is how strong it is, .4 to 1.
"""
CLEAN = "clean_voice: true only when <notes> ask for a cleaner voice or less noise. You can't hear the clip.\n"
FIRST = {'moment': T, 'speeds': _list({**_obj(how=_one('slow', 'fast', 'freeze'), **{'from': I, 'to': I})}), 'voices': _list(_obj(how=_one(*fx.FUN), **{'from': I, 'to': I})),
         'color': _obj(look=_one('none', *fx.LOOKS), amount=N), 'clean_voice': B}


def on(k):
    return bool(store.settings().get(k, True))


def how(only=()):
    """What Claude gets told about them for a new edit. What's switched off in Settings stays out."""
    off = lambda k, name, none: f'{name}: {none}.\n'
    out = [LEAD if on('aispeed') or on('aifun') or on('aicolor') else '', SPEED if on('aispeed') else off('aispeed', 'speeds', 'always none'), FUN if on('aifun') else off('aifun', 'voices', 'always none')]
    if not only:
        out += [READ if on('airead') else off('airead', 'read', 'always false'), COLOR if on('aicolor') else off('aicolor', 'color', 'always none'), CLEAN]
    return ''.join(out)


def own(k, key):
    """The ones that you put in yourself."""
    was = (k.get('made') or {}).get(key) or []
    return [r for r in k.get(key) or [] if r not in was]


def first(p, k, ws, a, b, cuts, glue=()):
    """Claude's word numbers as times. Gives back what's new on the clip, and which words get a bleep. What doesn't fit is left out, and what you did yourself stays."""
    ok, near = lambda i: 0 <= i < len(ws), lambda s, e, rows: any(s < r['at'] + r['len'] + .04 and e > r['at'] - .04 for r in rows)
    out, stars = {}, set()
    speeds, mine = own(k, 'speeds'), len(own(k, 'speeds'))
    for x in p.get('speeds') or [] if on('aispeed') else []:
        i, j, v = x['from'], x['to'], x['how']
        if not ok(i) or len(speeds) - mine >= 2:
            continue
        if v == 'freeze':
            s = ws[i][0] - .03
            r = {'at': s, 'len': fx.STOP, 'hold': 1.}
        elif not ok(j):
            continue
        elif v == 'slow':
            s = ws[i][0] - .05
            r = {'at': s, 'len': min(3, ws[j][1] + .08 - s), 'x': .5}
        else:
            s, e = ws[i][1] + .12, ws[j][0] - .12
            if any(s < (w[0] + w[1]) / 2 < e for w in ws):   # somebody talks there
                continue
            r = {'at': s, 'len': e - s, 'x': round(min(4, max(2, (e - s) / 2)), 1)}
        if r['len'] < {'freeze': 0, 'slow': .4, 'fast': 1.7}[v] or s < a + .2 or s + r['len'] > b - .1 or near(s, s + r['len'], [*speeds, *cuts, *glue]):
            continue
        speeds.append(r)
    out['speeds'] = fx.clean_speeds(speeds, k['len'])
    funs, n = own(k, 'funs'), 0
    for x in p.get('voices') or [] if on('aifun') else []:
        i, j, v = x['from'], x['to'], x['how']
        if not ok(i) or not ok(j) or j < i or j - i > 40:
            continue
        hush = v in HUSH
        s, e = max(0, ws[i][0] - .02), ws[j][1] + .03
        e = min(e, s + (2.5 if v == 'mute' else 2 if hush else 5))
        if s < a - .1 or e > b + .1 or near(s, e, funs) or not hush and n >= 2 or len(funs) > 20:
            continue
        funs.append({'at': s, 'len': e - s, 'k': v})
        n += not hush
        if v == 'bleep':
            stars |= {q for q in range(i, j + 1) if ws[q][0] < e}
    out['funs'] = fx.clean_funs(funs, k['len'])
    return out, stars


def hidden(ws, stars, look):
    """A word with a bleep on it can't be readable in the captions. Swear words get their stars from the switch for that. Gives back the text for all the others."""
    from .render import SWEARS
    if any(SWEARS.search(ws[i][2]) for i in stars):
        look['censor'] = True
    return {i: '*' * min(8, max(3, len(ws[i][2]))) for i in stars if not SWEARS.search(ws[i][2])}


def star(ws, stars, look):
    for i, text in hidden(ws, stars, look).items():
        ws[i][2] = text
    return ws


def dressed(p, look, k):
    """The colors and the cleaner voice of a new edit. The ones that you picked yourself stay."""
    was = ((k.get('made') or {}).get('look') or {}).get('grade') or {}
    usual = store.settings()['look'].get('grade') or {}
    if on('aicolor') and (look.get('grade') or {}) in ({}, was, usual):
        g = p.get('color') or {}
        look['grade'] = fx.clean_color({'look': g['look'], 'amt': NUM(g.get('amount'), .3, 1, 1.)}) if g.get('look') in fx.LOOKS else dict(usual)
    if p.get('clean_voice') and not look.get('voice'):
        look['voice'] = {'noise': .5, 'even': True}
    return look


# ---------- VOICES THAT READ ----------
def cast():
    """The voices to pick from, for an AI."""
    from . import speak
    return [{'id': v['id'], 'name': v['name'], 'what': v.get('desc') or v.get('say') or 'a copied voice'} for v in speak.every() if not v.get('off')]


def who_talks(want):
    """An AI can also give the name of a voice."""
    from . import speak
    want = str(want or '').strip()
    if not want or speak.find_voice(want):
        return want
    return next((v['id'] for v in speak.every() if v['name'].lower() == want.lower()), '')


def spoken(text, who='', voice='', star_=False, chat_=False):
    """Lets a voice say it. Gives back the start of a sound for the timeline. While you're live or in a big game, a Windows voice does it, unless you asked for a voice yourself."""
    from . import find, speak
    voice = who_talks(voice)
    first_ = who if chat_ and speak.load()['first'] else ''
    v = speak.voice_of(who, voice)
    try:
        f = speak.say(text, v, first_, 0, star_)
    except find.Oops:
        w = next((x for x in speak.every() if x['kind'] == 'win' and 'English' in x['say']), None)
        if voice or v['kind'] == 'win' or not w or not re.search(r'\w', speak.readable(text, star_)):
            raise
        f, voice = speak.say(text, w, first_, 0, star_), w['id']
    i = sounds.about(f)
    return {'f': f, 'from': i['lead'], 'len': max(.05, i['end'] - i['lead']), 'vol': 100, 'fin': 0, 'fout': .03, 'v': voice, 'k': 0, **({'low': 1} if speak.load()['low'] else {})}


def reads(k, new, got, sure=False):
    """Puts the voices under the messages that they read, one after the other. got is which message gets which sound. A message stays up until its voice is done.
    With sure, somebody asked for it, so it also goes in when the clip ends before the voice does."""
    from . import render
    c = {**k, **new}
    segs = render.keeps(c)
    m, back = render.mapper(segs), render.unmapper(segs)
    end, all_, n = m(c['out']), new['sfx'], 0
    for f in sorted((f for f in new['fx'] if f['kind'] == 'face' and f['f'] in got), key=lambda f: f['at']):
        s = got[f['f']]
        if any(x.get('q') == f['f'] for x in all_) or len(all_) >= sounds.MOST:
            continue
        u = m(f['at'] + .15)
        for x in sorted((x for x in all_ if x.get('low')), key=lambda x: x['at']):   # two voices never talk at the same time
            if u < m(x['at']) + x['len'] + .1 and u + s['len'] > m(x['at']) - .05:
                u = m(x['at']) + x['len'] + .15
        if u + s['len'] > end + (99 if sure else .1) or u > end - .3 or u - m(f['at']) > 6:
            continue
        at = back(u)
        all_.append({**s, 'at': at, 'q': f['f'], 'qa': at - f['at'], 'tr': sounds.lane(all_, m, c, u, s['len'])})
        stay = back(min(end, u + s['len'] + .3)) - f['at']
        if stay > f['len']:
            f['len'] = min(20, stay)
            free(f, new['fx'])
        n += 1
    new['sfx'] = sounds.clean(all_, k['len'])
    return n


def free(f, all_):
    """A picture that stays longer goes to a track where nothing else is by then."""
    taken = {g.get('tr', 'v2') for g in all_ if g is not f and g['kind'] == 'face' and g['at'] < f['at'] + f['len'] and g['at'] + g['len'] > f['at']}
    if f.get('tr', 'v2') in taken:
        f['tr'] = next((v for v in ('v2', 'v3', 'v4', 'v5', 'v6') if v not in taken), f.get('tr', 'v2'))


def tied(new):
    """A voice that reads a message goes where the message goes, and it's gone when the message is gone."""
    out = []
    for s in new.get('sfx') or []:
        if s.get('q'):
            f = min((f for f in new.get('fx') or [] if f.get('f') == s['q']), key=lambda f: abs(f['at'] + s.get('qa', 0) - s['at']), default=None)
            if not f:
                continue
            s = {**s, 'at': max(0, f['at'] + s.get('qa', 0))}
        out.append(s)
    new['sfx'] = out


def room(x, r, ws):
    """If a voice can read this message there: nobody says it in the clip already, and there's not much talking while it's read."""
    from . import chat
    if not 0 <= x['word'] < len(ws):
        return False
    bare = lambda t: re.findall(r"[^\W_]{3,}", t.lower())
    text, at = chat.plain(r[3]), ws[x['word']][0]
    want, near = bare(text), {q for w in ws if at - 15 < w[0] < at + 15 for q in bare(w[2])}
    if not want or len(text) > 90 or sum(q in near for q in want) >= .6 * len(want):
        return False
    long = .4 + len(text) / 14   # about how long a voice needs
    return sum(at < (w[0] + w[1]) / 2 < at + long for w in ws) <= 2 * long


def reading(quotes, rows, look, ws=()):
    """For a new edit: the voices for the messages that Claude wants to have read. When it wants none, the first one with room for a voice gets one.
    An edit is fine without them, so nothing in here can stop it."""
    from . import chat
    out = {}
    if not on('airead'):
        return out
    good = [x for x in quotes[:4] if 0 <= x['line'] < len(rows)]
    if not any(x.get('read') for x in good) and (one := next((x for x in sorted(good, key=lambda x: x['word']) if room(x, rows[x['line']], ws)), None)):
        one['read'] = True
    for x in good:
        if x.get('read'):
            r = rows[x['line']]
            try:
                out[chat.quote({'n': r[1], 'c': r[2], 'p': r[3], 's': x['style']})] = spoken(r[3], r[1], '', bool(look.get('censor')), True)
            except Exception as e:   # no voice on this PC, or the graphics card is full
                print('voice:', repr(e))
    return out


# ---------- SHARPER EMOTES ----------
def sharpen(fx_):
    """Emotes that are a lot smaller than how big they're shown get a sharper version. Not one that you switched off, not while you're live, and only if that tool is there."""
    from . import sharper, speak
    if not on('aisharp') or not store.settings()['sharp'] or not sharper.program() or speak.live():
        return []
    done = []
    for f in fx_:
        n = f.get('f') or ''
        if f['kind'] != 'face' or n.startswith('quote:') or n in done or len(done) >= 4:
            continue
        try:
            p, a = sharper.named(n), sharper.about(n)
            if a.get('no') or a['made'] or p.lower().endswith('.gif') or a['was'][0] >= f['size'] * .6 or max(a['was']) < 24:
                continue
            sharper.turn(p, True)
            done.append(n)
        except Exception as e:
            print('sharper:', repr(e))
            break
    return done


# ---------- WHEN YOU ASK FOR SOMETHING ----------
PARTS = {'b': 'brightness', 'c': 'contrast', 's': 'saturation', 'w': 'warmth', 't': 'tint', 'f': 'faded', 'v': 'dark_edges'}
CLEANER = {'even': 'even', 'clear': 'clear', 'ess': 'soft_s', 'hum': 'no_hum', 'click': 'no_clicks', 'duck': 'duck_music'}
ASK = f"""speeds: pieces of the clip that go slower or faster, from and to in seconds. speed .5 is slow motion, .25 is very slow, 2 is twice as fast, and it goes from .1 to 8. The voice keeps its normal pitch. They can't lie on top of each other, so for the whole clip use one piece from start to end.
freezes: the picture stands still at that second, for .2 to 10 seconds. The stream is quiet then, and emotes, captions and sounds go on.
voice_effects: pieces where the sound of the stream changes, from and to in seconds. how: {VOICES}. They can't lie on top of each other.
bleep_words: the numbers of words that get a bleep over them. Their captions get stars by themselves. Always empty in what you get, the ones that are there already are in voice_effects.
colors: what the video looks like. look is a ready one: none, {', '.join(f"{k} ({v['n'].lower()})" for k, v in fx.LOOKS.items())}, and amount is how strong that is, 0 to 1. brightness, contrast, saturation, warmth (below 0 is colder) and tint (below 0 is greener, above 0 is pinker) go from -1 to 1. faded and dark_edges go from 0 to 1. 0 is normal, and .2 is a clear difference already. Emotes and captions keep their own colors.
voice: a cleaner sound for the stream. less_noise 0 to 1, .5 is normal for a fan or hiss. even makes quiet words louder, clear is less boomy, soft_s is for a sharp s, no_hum is for a buzz from the power, no_clicks is for crackle, duck_music makes music on the sound tracks quieter while somebody talks. funny is one of the voices from voice_effects for the whole clip, or none.
read_aloud: messages that a voice reads out loud. quote is the name of a message in emotes, voice is the id of one from <voices>, or empty to pick one that fits the name. A new message from quotes gets read when its read is true.
voice_lines: a voice that says something. text is what it says, at is when it starts, voice is the id of one from <voices>, or empty. id is empty for a new one, and stays the same for one that's there already.
sharper: only when @ME@ asks for a sharper or less blurry emote. name is the emote, on is true, or false to get the old one back. kind is draw for a drawing, photo for a photo, or auto. It takes a few seconds, and that emote gets sharper in every clip.
"""
FULL = {'speeds': _list(_obj(**{'from': N, 'to': N, 'speed': N})), 'freezes': _list(_obj(at=N, seconds=N)), 'voice_effects': _list(_obj(**{'from': N, 'to': N, 'how': _one(*fx.FUN)})), 'bleep_words': _list(I),
        'colors': _obj(look=_one('none', *fx.LOOKS), amount=N, **{n: N for n in PARTS.values()}), 'voice': _obj(less_noise=N, **{n: B for n in CLEANER.values()}, funny=_one('none', *(k for k, f in fx.FUN.items() if not f[3]))),
        'read_aloud': _list(_obj(quote=T, voice=T, volume=N)), 'voice_lines': _list(_obj(id=T, text=T, voice=T, at=N, volume=N)), 'sharper': _list(_obj(name=T, on=B, kind=_one('auto', 'draw', 'photo')))}


def now(c):
    """These parts of the edit as it is, for Claude."""
    from . import speak
    g, v, sfx = c['look'].get('grade') or {}, c['look'].get('voice') or {}, c.get('sfx') or []
    end = lambda r: round(r['at'] + r['len'], 3)
    return {'speeds': [{'from': r['at'], 'to': end(r), 'speed': r.get('x', 1)} for r in c.get('speeds') or [] if not r.get('hold')], 'freezes': [{'at': r['at'], 'seconds': r['hold']} for r in c.get('speeds') or [] if r.get('hold')],
            'voice_effects': [{'from': r['at'], 'to': end(r), 'how': r['k']} for r in c.get('funs') or []], 'bleep_words': [], 'colors': {'look': g.get('look') or 'none', 'amount': g.get('amt', 1), **{n: g.get(k, 0) for k, n in PARTS.items()}},
            'voice': {'less_noise': v.get('noise', 0), **{n: bool(v.get(k)) for k, n in CLEANER.items()}, 'funny': v.get('fun') or 'none'},
            'read_aloud': [{'quote': s['q'], 'voice': s.get('v') or '', 'volume': s['vol']} for s in sfx if s.get('q')],
            'voice_lines': [{'id': s['f'], 'text': speak.about(s['f']).get('text', ''), 'voice': s.get('v') or '', 'at': s['at'], 'volume': s['vol']} for s in sfx if s['f'].startswith('tts:') and not s.get('q')], 'sharper': []}


def carve(rows, a, b):
    """Makes room between a and b."""
    out = []
    for r in rows:
        s, e = r['at'], r['at'] + r['len']
        out += [r] if e <= a or s >= b else [{**r, 'at': x, 'len': y - x} for x, y in ((s, a), (b, e)) if y - x > .05]
    return out


def turn(p, c, look, ws):
    """The speeds, the voices, the colors and the cleaner voice that were asked for. look gets changed. Gives back what's new, and which words get a bleep."""
    was, long = now(c), c['len']
    new = {'speeds': c.get('speeds') or [], 'funs': c.get('funs') or []}
    if (p['speeds'], p['freezes']) != (was['speeds'], was['freezes']):
        stops = [{'at': x['at'], 'hold': NUM(x['seconds'], .2, 10, 1.)} for x in p['freezes']]
        rows = [{'at': NUM(x['from'], 0, long), 'len': NUM(x['to'], 0, long) - NUM(x['from'], 0, long), 'x': x['speed']} for x in p['speeds'] if x['to'] - x['from'] >= .1 and abs(x['speed'] - 1) > .005]
        for x in stops:   # a picture can also stand still in the middle of slow motion
            rows = carve(rows, x['at'], x['at'] + fx.STOP)
        new['speeds'] = fx.clean_speeds(rows + stops, long)
    if p['voice_effects'] != was['voice_effects']:
        new['funs'] = fx.clean_funs([{'at': x['from'], 'len': x['to'] - x['from'], 'k': x['how']} for x in p['voice_effects'] if x['to'] > x['from']], long)
    stars = {int(i) for i in p['bleep_words'][:80] if 0 <= i < len(ws)}
    for i in sorted(stars):
        a, b = max(0, ws[i][0] - .02), min(long, ws[i][1] + .03)
        new['funs'] = fx.clean_funs([*carve(new['funs'], a, b), {'at': a, 'len': b - a, 'k': 'bleep'}], long)
    g, v = p['colors'], p['voice']
    if g != was['colors']:
        look['grade'] = fx.clean_color({**{k: g[n] for k, n in PARTS.items()}, **({'look': g['look'], 'amt': g['amount']} if g['look'] in fx.LOOKS else {})})
    if v != was['voice']:
        look['voice'] = fx.clean_voice({'noise': v['less_noise'], **{k: v[n] for k, n in CLEANER.items()}, 'fun': v['funny']})
    return new, stars


def talk(p, c, new, asked, look, tell=lambda say: None):
    """Everything that gets said out loud. asked are the new messages that somebody wants to hear, as name: (who, the message). Gives back what didn't work."""
    from . import chat, find, speak
    olds = {s['q']: s for s in c.get('sfx') or [] if s.get('q')}
    lines = {}
    for s in c.get('sfx') or []:
        if s['f'].startswith('tts:') and not s.get('q'):
            lines.setdefault(s['f'], []).append(s)
    bad, got, hush = [], {}, bool(look.get('censor'))
    want = {x['quote']: x for x in p['read_aloud'][:20]}
    want.update({q: {'quote': q, 'voice': '', 'volume': 100} for q in asked if q not in want})
    for q, x in want.items():
        if not any(f.get('f') == q for f in new['fx']):
            continue
        s, voice = olds.get(q), who_talks(x['voice'])
        if s and (s.get('v') or '') == voice:   # tied() already put it where its message is
            new['sfx'].append({**s, 'vol': int(NUM(x['volume'], 0, 200, 100))})
            continue
        try:
            a = chat.about(q) or {'n': '', 'p': []}
            tell('A voice is reading it out loud')
            got[q] = {**spoken(a['p'], a['n'], voice, hush, True), 'vol': int(NUM(x['volume'], 0, 200, 100))}
        except find.Oops as e:
            bad.append(str(e))
    tied(new)
    fresh = []
    for x in p['voice_lines'][:20]:
        s = next((s for s in lines.get(x['id'], []) if speak.about(s['f']).get('text', '') == x['text'] and (s.get('v') or '') == who_talks(x['voice'])), None)
        if s:
            lines[x['id']].remove(s)
        elif x['text'].strip():
            try:
                tell('A voice is saying it')
                s = spoken(x['text'], '', x['voice'], hush)
            except find.Oops as e:
                bad.append(str(e))
        if s:
            fresh.append({**{k: v for k, v in s.items() if k not in ('q', 'qa')}, 'at': NUM(x['at'], 0, c['len'] - .1), 'vol': int(NUM(x['volume'], 0, 200, 100))})
    if fresh:
        from . import render
        m = render.mapper(render.keeps({**c, **new}))
        for s in fresh:
            new['sfx'].append({**s, 'tr': s.get('tr') or sounds.lane(new['sfx'], m, {**c, **new}, m(s['at']), s['len'])})
    new['sfx'] = sounds.clean(new['sfx'], c['len'])
    if got:
        reads(c, new, got, True)
    return list(dict.fromkeys(bad))


def sharper_now(rows, tell=lambda say: None):
    """The emotes that somebody wants sharper, or the old way. Gives back what didn't work."""
    from . import find, sharper
    bad = []
    for x in rows[:6]:
        try:
            tell('Making that emote sharper')
            sharper.turn(sharper.named(x['name']), bool(x['on']), x['kind'] if x['kind'] in sharper.KINDS else '')
        except (find.Oops, OSError, ValueError, KeyError, TypeError) as e:
            bad.append(str(e) if isinstance(e, find.Oops) else f"I can't make {os.path.splitext(str(x.get('name')))[0].removeprefix('my:')} sharper.")
    return bad


def list_voices():
    return '<voices>\n' + '\n'.join(f"{v['id']} | {v['name']} | {v['what'][:80]}" for v in cast()[:40]) + '\n</voices>\n'
