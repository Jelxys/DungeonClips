"""The little server behind DungeonClips's window. Only this computer can reach it."""
import base64, contextlib, ctypes, datetime, hashlib, http.server, json, os, re, shutil, subprocess, sys, threading, time, traceback, urllib.parse, urllib.request, webbrowser
from . import avatar, chat, deck, editors, faces, feel, fetch, files, film, find, forai, fx, learn, livechat, lively, mash, mirror, moves, phone, post, render, respell, rewards, sharper, sounds, source, speak, stage, stats, store, story, studio, suite, taskbar, thumbs, tiktok, tricks, tube, update, voices, whole, window, youtube

PORT = int(os.environ.get('CLIPLINE_PORT', 8793))
ORIGIN = f'http://localhost:{PORT}'
VIDEO = ('.mp4', '.mkv', '.mov', '.flv', '.ts', '.webm', '.avi')
Oops = find.Oops
VERSION = 1235         # the same number is in page.html, as MINE. When both go up, DungeonClips puts the new version to work by itself (update.py)

# ---------- WORK ----------
# VODs go one at a time, because each one keeps half of the processor busy. Making and posting has its own line.
work = {}            # vod id -> {'say', 'part'}
queue, wake = [], threading.Condition()
making = threading.Lock()
busy = set()         # clips that are being made or posted right now
jobs = {}            # vod id -> the work on it, so Stop can end it
adding = threading.Lock()
doing = {}           # (vod id, clip id) -> what's happening with that clip
telling = set()      # clips that get a story put in them right now, so nothing else can touch their files


@contextlib.contextmanager
def awake():
    """Keeps the PC from going to sleep while something is being made. The screen can still turn off."""
    keep = lambda n: ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | n)
    keep(1)
    try:
        yield
    finally:
        keep(0)


def log(e):
    try:   # keeps it from growing forever
        p = os.path.join(store.SAVES, 'problems.txt')
        if os.path.getsize(p) > 500_000:
            os.replace(p, p + '.old')
    except OSError:
        pass
    try:
        with open(os.path.join(store.SAVES, 'problems.txt'), 'a', encoding='utf-8') as f:
            f.write(f'{datetime.datetime.now():%Y-%m-%d %H:%M:%S}\n{"".join(traceback.format_exception(e))}\n')
    except (OSError, ValueError):   # a full disk
        pass


def had(src):
    """The VOD in your list that comes from the same place, if there is one."""
    def key(s):
        m = re.search(r'twitch\.tv/(?:videos/|\w+/v(?:ideo)?/)(\d+)', s, re.I)
        if youtube.number_of(s):
            return 'youtube ' + youtube.number_of(s)
        return m[1] if m else s if find.is_link(s) else os.path.normcase(os.path.abspath(s))
    return next((v['id'] for v in store.vods() if key(v.get('src') or '') == key(src)), None)


def neat(src):
    """The link or the file, without what came along with it."""
    src = src.strip().strip('"')
    if re.match(r'((www|m)\.)?(twitch\.tv|youtube\.com|youtu\.be|kick\.com)/', src, re.I):   # typed over, without the first bit
        src = 'https://' + src
    if len(re.findall(r'https?://', src, re.I)) > 1:
        raise Oops('Those are two links. Add them one at a time.')
    return src


def add_vod(src, look=True, one=None):
    with adding:   # two clicks in a row are still one VOD
        return _add_vod(neat(src), look, one)


def _add_vod(src, look=True, one=None):
    """Without look it only goes into the Archive, to edit the whole stream. You can find its moments later.
    one is for a video that is a clip already. It has the title and the game."""
    if (old := had(src)):
        return old
    info = find.about(src)
    if one is not None:
        if not 1 <= info['length'] <= 125:
            raise Oops('That is too long for one clip. Add it as a VOD.')
        info.update({k: v for k, v in one.items() if v}, one=True)
    elif info['length'] and info['length'] < 60:
        raise Oops('That video is under a minute, so there is nothing to look through.')
    if info['length'] > 14 * 3600:
        raise Oops('That one is longer than 14 hours, which is too much at once.')
    vid = f'v{int(time.time() * 1000):x}'
    store.save({'id': vid, 'src': src, 'made': time.time(), 'state': 'waiting' if look else 'ready', 'note': '', 'clips': [], **info})
    if not look:
        return vid
    with wake:
        queue.append(vid)
        wake.notify()
    return vid


def worker():
    while True:
        with wake:
            while not queue:
                wake.wait()
            vid = queue[0]
            job = jobs[vid] = find.mine.job = find.Job()

        def tell(say, part):
            if job.off:
                raise find.Stopped
            work[vid] = {'say': say, 'part': round(part, 3)}
        sleepy = awake()
        sleepy.__enter__()
        try:
            want = store.load(vid).get('want')
            if want:   # a resample only adds moments. The ones you have stay
                store.change(vid, lambda v: v.update(state='working', tip=''))
                try:
                    find.exact(vid, store.load(vid).get('picks') or [], tell) if want == '=' else find.tales(vid, tell, want[1:]) if want[0] == '~' else find.resample(vid, want, tell)
                except find.Stopped:
                    store.change(vid, lambda v: v.update(tip='You stopped it. The moments you have are all still here.'))
                except Exception as e:
                    log(e)
                    why = str(e) if isinstance(e, Oops) else 'Something broke while I was looking. Try it again.'
                    store.change(vid, lambda v: v.update(tip=why))
                store.change(vid, lambda v: v.update(state='ready', want=''))
                continue
            store.change(vid, lambda v: v.update(state='working', clips=[], note='', tip='', top=0, gone=[]))
            one = store.load(vid).get('one')
            (find.single if one else find.process)(vid, tell)
            store.change(vid, lambda v: v.update(state='ready'))
            if store.settings()['autopost'] and not job.off and not one:
                auto(vid)
        except find.Stopped:
            with contextlib.suppress(OSError, ValueError):
                store.change(vid, lambda v: halted(v))
        except Exception as e:
            log(e)
            say = str(e) if isinstance(e, (Oops, post.Unsure)) else 'Something broke while I was working on this one. Press Try again, and if it happens twice, ask Claude to look at problems.txt.'
            try:
                store.change(vid, lambda v: v.update(state='ready' if v['clips'] and v['state'] == 'ready' else 'broken', note=say))
            except (OSError, ValueError):
                pass   # it was taken off the list while it was working
        finally:
            sleepy.__exit__(None, None, None)
            work.pop(vid, None)
            with wake:
                jobs.pop(vid, None)
                find.mine.job = None
                queue.remove(vid)


def halted(v):
    """What a VOD looks like after you stop it. Moments that were done already stay."""
    n = len(v['clips'])
    v.update(state='ready' if n else 'broken', want='', note=f"You stopped this one, so it only has the first {n} {'moment' if n == 1 else 'moments'}." if n else 'You stopped this one. Press Try again to start over.')


def tidy_up(v):
    """Files of moments you deleted, that Windows was still holding on to."""
    for cid in v.get('gone') or []:
        if re.fullmatch(r'c\d{1,4}', str(cid)) and not any(c['id'] == cid for c in v['clips']):
            d = store.folder(v['id'])
            for n in [cid + end for end in ENDS] + [n for n in os.listdir(d) if re.fullmatch(cid + r'-b\d+(-new)?\.(mp4|jpg)', n)]:   # with its cutaways
                with contextlib.suppress(OSError):
                    os.remove(os.path.join(d, n))


ENDS = ('-voice.mp4', '-voice.mp4.same', '-thumb.jpg', '-thumb.same', '-post.mp4', '.mp4', '.jpg', '-film.jpg', '-film-new.jpg', '-done.mp4', '-part.mp4', '-even.mkv', '.graph', '.ass', '.same')


def auto(vid):
    """Posts the best clips without asking. Anything with a warning on it waits for you."""
    s = store.settings()
    if not s['use']:
        raise Oops('Auto-post is on, but no places are picked in Settings. The clips are ready for you here.')
    if not s['claude'] or store.load(vid)['note']:
        raise Oops('Auto-post waited, because Claude did not check these clips. Have a look and post the ones you like.')
    best = sorted((c for c in store.load(vid)['clips'] if not c['warn']), key=lambda c: -c['score'])[:s['autocount']]
    for i, c in enumerate(best):
        work[vid] = {'say': f'Posting clip {i + 1} of {len(best)}', 'part': .99}
        make_and_send(vid, c['id'], s['use'], 'addToQueue')


def download(vid, cid, path, pic=None, to=''):
    """Puts a copy in your save folder, named after the title, or where you picked with Save as. The thumbnail goes next to it."""
    out, note = files.save(path, files.good_name(store.clip_of(store.load(vid), cid)['title']), to)
    if pic:
        thumbs.beside(pic, out)
    store.change_clip(vid, cid, saved=out, problem=note)


def make_and_send(vid, cid, channels, mode, due=None, to='', who='public'):
    """Gives back True when the clip is really out: in your save folder, or on its way to at least one place."""
    out, direct = mode == 'download', tube.ID in channels
    channels = [c for c in channels if c != tube.ID]
    doing[vid, cid] = 'Waiting for its turn'
    with making, awake():
        doing[vid, cid] = 'Making it'
        name = render.make(vid, cid, lambda say: doing.__setitem__((vid, cid), say))
        doing[vid, cid] = 'Drawing the thumbnail'
        pic, full = thumbs.ready(vid, cid), os.path.join(store.folder(vid), name)
        store.change_clip(vid, cid, done=time.time())
        if mode == 'download':
            doing[vid, cid] = 'Saving it'
            download(vid, cid, full, pic, to)
        if channels:
            s, front = store.settings(), None
            if pic and s['cover'] and any(c['id'] in channels and c['site'] in thumbs.SITES for c in s['channels']):
                doing[vid, cid] = 'Putting the thumbnail on it'
                front = thumbs.cover(pic, full)
            doing[vid, cid] = 'Sending it to Buffer'
            try:
                sent = post.swap(vid, cid, full, front) if mode == 'swap' else post.send(vid, cid, full, channels, mode, due, front)
            finally:
                if front:
                    thumbs.clear(front[0])
            if not direct and all(p['state'] == 'sent' for p in sent):   # it's on its way, so it doesn't have to wait on your list anymore
                store.change_clip(vid, cid, later=None)
            out = out or any(p['state'] == 'sent' for p in sent)
    if direct:   # out here, because it can be waiting for OBS, and the next clip doesn't have to
        with awake():
            sent = tube.send(vid, cid, full, mode, due, who, lambda say: doing.__setitem__((vid, cid), say))
        if all(p['state'] == 'sent' for p in sent):
            store.change_clip(vid, cid, later=None)
        out = out or any(p['state'] == 'sent' and not p.get('test') for p in sent)
    return out


def start_job(vid, cid, *args):
    if (vid, cid) in busy:
        raise Oops('That clip is already being worked on.')
    if (vid, cid) in telling:
        raise Oops("The story in that clip isn't done yet. Wait a moment.")
    busy.add((vid, cid))
    try:
        store.change_clip(vid, cid, problem='')
    except BaseException:   # the clip is gone, or the disk is full. Then nothing is working on it
        busy.discard((vid, cid))
        raise

    def go():
        try:
            c = learn.finish(vid, cid)
            if make_and_send(vid, cid, *args):
                learn.published(c)
        except Exception as e:
            log(e)
            try:
                store.change_clip(vid, cid, problem=str(e) if isinstance(e, Oops) else 'Something broke while making this clip. Try it again.')
            except (OSError, ValueError, StopIteration):
                pass
        finally:
            doing.pop((vid, cid), None)
            busy.discard((vid, cid))
    threading.Thread(target=go, daemon=True).start()


def recordings():
    """Big videos on this PC, and the folders they are in: Downloads, Videos, what's inside those, and the folders that you added yourself."""
    home, save, s = os.path.expanduser('~'), os.path.normcase(files.folder()), store.settings()
    norm, tops, own = os.path.normcase, [os.path.join(home, t) for t in ('Downloads', 'Videos')], s['pcown']
    out, seen, places = [], set(), {}

    def look(top, mine):
        stop = time.time() + 6   # a whole drive can take long
        for d, dirs, names in os.walk(top):
            dirs[:] = [x for x in dirs if x[0] not in '$.' and x != 'System Volume Information' and norm(os.path.join(d, x)) != save and (mine or norm(os.path.join(d, x)) not in mines)]
            if d == tops[0]:   # the clips that came from here aren't streams
                dirs[:] = [x for x in dirs if x != 'DungeonClips']
            if d.count(os.sep) - top.rstrip(os.sep).count(os.sep) >= 3 or time.time() > stop:
                dirs[:] = []
            for n in names:
                p = os.path.join(d, n)
                if n.lower().endswith(VIDEO) and norm(p) not in seen:
                    try:
                        st = os.stat(p)
                    except OSError:
                        continue
                    if st.st_size > 30e6:
                        seen.add(norm(p))
                        at = top if mine else d
                        out.append({'src': p, 'title': n if d == at else os.path.join(os.path.relpath(d, at), n), 'size': st.st_size, 'when': st.st_mtime, 'in': at})
                        places.setdefault(at, None)
    mines = {norm(p) for p in own}
    for top in tops:
        if norm(top) not in mines:
            places[top] = None
            look(top, False)
    for top in own:   # one that you added is one group, with everything that's inside it
        places[top] = None
        look(top, True)
    on = s['pcon'] if s['pcon'] is not None else [*tops, *own]
    on, rows = {norm(p) for p in on}, []
    for p in places:
        mine = [f for f in out if f['in'] == p]
        where = os.path.dirname(p)
        inside = where[len(home) + 1:] if norm(where).startswith(norm(home) + os.sep) else '' if norm(where) == norm(home) else where
        parts = inside.split(os.sep)
        if parts[-1] == os.path.basename(p):   # zips often come out as a folder in a folder with the same name
            parts.pop()
        inside = ' \u203a '.join(x for x in parts if x) if p not in own else where
        rows.append({'path': p, 'name': os.path.basename(p.rstrip(os.sep)) or p, 'where': inside, 'own': p in own, 'on': norm(p) in on, 'gone': not os.path.isdir(p),
                     'n': len(mine), 'size': sum(f['size'] for f in mine), 'when': max((f['when'] for f in mine), default=0)})
    rows = [r for r in rows if r['n'] or r['own']]
    rows.sort(key=lambda r: (r['path'] not in tops, not r['own'], -r['when']))
    return {'folders': rows, 'files': sorted(out, key=lambda f: -f['when'])[:3000]}


def do_files(b):
    s = store.settings()
    if 'on' in b:   # the folders that you ticked
        store.save_settings(pcon=[str(p) for p in b['on']][:300])
        return {}
    if b.get('add'):
        p = files.pick('folder', 'Which folder are your videos in?', (s['pcown'] or [os.path.join(os.path.expanduser('~'), 'Videos')])[-1], '', spot_of(b))
        if p:
            p = os.path.normpath(p)
            if files.inside(p):
                raise Oops('That folder is where DungeonClips keeps its own files. Pick another one.')
            now = recordings()['folders']
            on = [f['path'] for f in now if f['on']]
            if not any(os.path.normcase(f['path']) == os.path.normcase(p) for f in now):
                s['pcown'] = (s['pcown'] + [p])[-30:]
            store.save_settings(pcown=s['pcown'], pcon=[x for x in on if os.path.normcase(x) != os.path.normcase(p)] + [p])
    if 'drop' in b:
        gone = os.path.normcase(str(b['drop']))
        store.save_settings(pcown=[p for p in s['pcown'] if os.path.normcase(p) != gone], pcon=s['pcon'] and [p for p in s['pcon'] if os.path.normcase(p) != gone])
    return recordings()


def watcher():
    """Looks for new VODs every 15 minutes, if that's turned on."""
    while True:
        time.sleep(20)
        s = store.settings()
        if s['watch'] and s['channel']:
            try:
                rows = chat.newest_vods(s['channel'])
                fresh = [r for r in rows if r['src'] not in s['seen']]
                # the first look only remembers what's there, so it doesn't start on a pile of old streams
                for r in (reversed(fresh[:3]) if s['seen'] else []):
                    try:
                        add_vod(r['src'])
                    except Oops as e:
                        if 'still live' in str(e):   # come back for it later
                            fresh.remove(r)
                store.save_settings(seen=(store.settings()['seen'] + [r['src'] for r in fresh])[-200:])
            except Exception as e:
                log(e)
        time.sleep(880)


# ---------- A NEW VERSION ----------
def put_avatar_back():
    moves.stop()
    avatar.stop()
    deck.stop()


def going_on():
    """What DungeonClips has to finish before an update can go in, in words. Empty when it's a good moment."""
    if queue or any(v.get('say') for v in work.values()):
        return 'looking for moments'
    if whole.going or film.going():
        return 'making a whole video'
    if busy or mash_job[0]:
        return 'working on a clip'
    if source.going:
        return 'getting the small copy of a stream'
    if rewards.playing.is_set() or rewards.line or avatar.timers or moves.running or moves.body.on:
        return 'busy with a redeem'
    if deck.now['real'] and deck.alive():
        return 'playing your music'
    if stage.showing():
        return 'showing the weather'
    if update.at_work():
        return 'finishing something'
    return ''


def update_state():
    """There's a new version in the folder. fine means that it works, why is what it waits for, and stream means that your redeems are on."""
    n = update.new
    return {'to': n['to'], 'fine': n['fine'], 'bad': bool(n['bad']), 'why': going_on() if n['fine'] else '', 'stream': rewards.on_stream()} if n['to'] or n['bad'] else None


def do_update(b):
    if not update.new['fine'] or update.leaving.is_set():
        return {}
    why = going_on()
    if why:
        raise Oops(f'DungeonClips is still {why}. The update goes in after that.')
    update.leaving.set()
    threading.Thread(target=update.swap, args=(opened['server'], serve, ORIGIN, opened['is'].pid if opened['is'] else 0, going_on, put_avatar_back, log), daemon=True).start()
    return {'to': update.new['to']}


# ---------- WHAT THE PAGE CAN ASK FOR ----------
def number(x, a, b):
    return min(b, max(a, float(x)))


def clean_look(k):
    old = store.DEFAULTS['look']
    if 'fw' not in k:
        k = {**k, 'fw': .52 if k.get('font') == 'Showcard Gothic' else .76}
    k = {**old, **{a: b for a, b in k.items() if a in old}}
    if k['layout'] not in (*render.CAPY, 'bars') or k['style'] not in ('mine', 'pop', 'one', 'line', 'off') or not re.fullmatch(r'#[0-9a-fA-F]{6}', str(k['color'])):
        raise ValueError
    cx, cy = number(k['cam'][0], 0, .95), number(k['cam'][1], 0, .95)
    return {'grade': fx.clean_color(k['grade']), 'voice': fx.clean_voice(k['voice']), 'layout': k['layout'], 'cam': [cx, cy, number(k['cam'][2], .03, 1 - cx), number(k['cam'][3], .03, 1 - cy)], 'pos': number(k['pos'], 0, 1), 'zoom': number(k['zoom'], 1, 6),
            'camh': render.even(number(k['camh'], 300, 1500)), 'gz': number(k['gz'], 1, 8), 'gy': number(k['gy'], 0, 1), 'gh': number(k['gh'], .1, 1),
            'bub': (bub := render.even(number(k['bub'], 120, 900))), 'bx': int(number(k['bx'], 0, render.W - bub)), 'by': int(number(k['by'], 0, render.H - bub)),
            'style': k['style'], 'color': k['color'], 'font': str(k['font'])[:60], 'size': int(number(k['size'], 40, 160)), 'y': None if k['y'] is None else number(k['y'], .05, .92),
            'titleon': bool(k['titleon']), 'opener': bool(k['opener']), 'censor': bool(k['censor']), 'tag': bool(k['tag']), 'sign': bool(k['sign']), **({'signx': None, 'signy': None} if k['signx'] is None or k['signy'] is None else {'signx': number(k['signx'], 0, 1), 'signy': number(k['signy'], 0, 1)}), 'signw': render.even(number(k['signw'], 240, 1080)), 'alive': bool(k['alive']), 'fw': number(k['fw'] or .76, .25, 1.4)}


def slim(vid, c):
    """A clip the way the page gets it, without everything that Undo and the saved versions need."""
    c['telling'] = (vid, c['id']) in telling
    c['busy'], c['doing'] = (vid, c['id']) in busy, doing.get((vid, c['id']), '')
    for x in ('marked', 'made', 'asked', 'first', 'hand'):
        c.pop(x, None)
    c['saves'] = len(c.pop('versions', None) or [])
    c['undos'], c['redos'] = len(c.pop('past', None) or []) + bool(c.pop('before', None)), len(c.pop('future', None) or [])
    return c


def do_state(b):
    vs = store.vods()
    quotes, mashed = chat.used(vs), {**mash.state(vs), 'now': mashing}
    for v in vs:
        v['work'] = work.get(v['id'])
        v['dress'] = (v['id'], '*') in busy
        v.pop('gone', None)
        v['source'] = source.state(v)
        v['whole'] = whole.state(v)
        quotes.update(v['whole'].pop('said'))   # what the quotes on whole streams say
        with contextlib.suppress(OSError):
            v['size'] = sum(f.stat().st_size for f in os.scandir(store.folder(v['id'])))
        for c in v['clips']:
            slim(v['id'], c)
    s = store.settings()
    s.pop('seen')
    return {'version': VERSION, 'update': update_state(), 'fetch': fetch.state(), 'folder': files.state(), 'news': learn.taste()['news'], 'mash': mashed, 'pad': find.PAD, 'most': story.MOST, 'sign': render.signs(), 'sounds': sounds.stamp(), 'films': faces.videos(), 'quotes': quotes, 'vods': vs, 'settings': s, 'faces': faces.names(), 'own': faces.own(), 'people': voices.people(), 'known': voices.known(), 'key': bool(store.get_key()), 'tube': tube.state(), 'claude': bool(find.find_claude())}


def do_add(b):
    src = neat(str(b['src'])[:1000])
    old = had(src)
    one = {'named': ' '.join(str(b.get('title') or '').split())[:100], 'game': ' '.join(str(b.get('game') or '').split())[:200]} if b.get('clip') else None   # from Jelx Recorder
    if one is not None and (find.is_link(src) or b.get('whole')):
        raise Oops('Only a file on this PC can be one clip.')
    vid = add_vod(src, not b.get('whole'), one)
    if b.get('whole') and not old:
        source.get(vid, awake, log)
    return {'had': bool(old), 'id': vid}


def do_stop(b):
    """Stops the work on a VOD, or takes it out of the line."""
    vid = b['vod']
    with wake:
        if vid in jobs:
            work[vid] = {'part': 0, **work.get(vid, {}), 'say': 'Stopping it', 'off': True}
            threading.Thread(target=jobs[vid].stop, daemon=True).start()
            return
        if vid not in queue:
            return
        queue.remove(vid)
    store.change(vid, lambda v: v.update(state='ready', want='') if v['clips'] else halted(v))


def do_drop(b):
    """Deletes moments that you don't want."""
    vid, cids = b['vod'], {str(c) for c in b['clips']}
    if vid in queue or (vid, '*') in busy or any((vid, c) in busy or (vid, c) in telling for c in cids):
        raise Oops("It's still working on that one. Wait until it's done.")

    def go(v):
        v['top'] = max([v.get('top') or 0] + [int(c['id'][1:]) for c in v['clips']])   # so a new moment never gets an old number
        v['gone'] = sorted({*(v.get('gone') or []), *(c['id'] for c in v['clips'] if c['id'] in cids)})[-300:]
        v['clips'] = [c for c in v['clips'] if c['id'] not in cids]
        return v
    tidy_up(store.change(vid, go))


WEB = {'pixabay': 'https://pixabay.com/sound-effects/search/{}/', 'mixkit': 'https://mixkit.co/free-sound-effects/discover/{}/', 'freesound': 'https://freesound.org/search/?q={}&f=license%3A%22Creative+Commons+0%22'}


def do_web(b):
    """Opens a site with free sounds in your own browser, with your word already filled in."""
    q = ' '.join(re.sub(r'[^\w ]', ' ', str(b.get('q') or '')).split())[:60] or 'meme'
    webbrowser.open(WEB[b['site']].format(urllib.parse.quote(q.replace(' ', '-') if b['site'] == 'mixkit' else q)))


def do_link(b):
    """Opens a link in your own browser, where you're logged in. The window of DungeonClips is a browser of its own."""
    if not re.fullmatch(r'https://[\w.-]+(/[\w./?=&%+~@-]*)?', str(b['url'])):
        raise ValueError
    webbrowser.open(b['url'])


def do_again(b):
    store.change(b['vod'], lambda v: v.update(state='waiting', note='', want=''))
    with wake:
        if b['vod'] not in queue:
            queue.append(b['vod'])
            wake.notify()


def do_resample(b):
    want = ' '.join(str(b['want']).split())[:600]
    if len(want) < 3:
        raise Oops('Type what you want from this VOD first.')
    if b['vod'] in queue:
        raise Oops("It's still working on that one. Wait until it's done.")
    if not os.path.exists(os.path.join(store.folder(b['vod']), 'said.json')):
        raise Oops("DungeonClips hasn't listened to this VOD yet, so there's nothing to look through.")
    store.change(b['vod'], lambda v: v.update(state='waiting', want=want, tip=''))
    learn.add(f'From a VOD, {store.me()} wanted these moments: "{want}"')
    with wake:
        queue.append(b['vod'])
        wake.notify()


def do_stories(b):
    """Goes through the whole VOD again for stories that need more than one moment."""
    want = ' '.join(str(b.get('want') or '').split())[:600]
    if b['vod'] in queue:
        raise Oops("It's still working on that one. Wait until it's done.")
    story.said(b['vod'])
    store.change(b['vod'], lambda v: v.update(state='waiting', want='~' + want, tip=''))   # with a ~ in front it's only for stories
    if want:
        learn.add(f'From a VOD, {store.me()} wanted stories like this: "{want}"')
    with wake:
        queue.append(b['vod'])
        wake.notify()


@contextlib.contextmanager
def one_story(vid, cid):
    """While this is on, nothing else touches the clip. Gives back a function that says how far it is."""
    if (vid, '*') in busy or vid in queue:
        raise Oops("It's already working on that.")
    if (vid, cid) in busy:
        raise Oops('That clip is being made into a video right now. Wait until it is done.')
    busy.add((vid, '*'))
    telling.add((vid, cid))
    try:
        with awake():
            yield lambda say: doing.__setitem__((vid, cid), say)
    finally:
        busy.discard((vid, '*'))
        telling.discard((vid, cid))
        doing.pop((vid, cid), None)


def do_story(b):
    """Claude makes a whole story out of one clip, with pieces from anywhere in the VOD."""
    want = ' '.join(str(b.get('want') or '').split())[:500]
    with one_story(b['vod'], b['clip']) as tell:
        r = story.build(b['vod'], b['clip'], want, tell)
        if r['parts'] and not want:
            with contextlib.suppress(Oops):   # it's still a good story without this
                tell('Claude is reading it out loud')
                story.aloud(b['vod'], b['clip'])
    if want:
        learn.add(f'For a story, {store.me()} asked: "{want}"')
    return r


mashing = {}   # what Clip Mash is doing: say and part while it works, and after that done or e


def do_mash(b):
    """The Clip Mash section: set saves what's in it, go makes one clip of it, and stop stops that."""
    if b['how'] == 'set':
        return mash.keep(b['items'], b.get('want'))
    if b['how'] == 'stop':
        if mash_job[0]:
            mashing['say'] = 'Stopping it'
            threading.Thread(target=mash_job[0].stop, daemon=True).start()
        return
    if b['how'] != 'go':
        raise ValueError
    items, want, fill, vid = mash.load()['items'], ' '.join(str(b.get('want') or '').split())[:600], bool(b['fill']), str(b['vod'])
    with mash_lock:
        if mash_job[0]:
            raise Oops("It's already mashing clips. Wait until that's done.")
        if (vid, '*') in busy or vid in queue:
            raise Oops("It's still working on that VOD. Wait until it's done.")
        if any((x.get('vod'), x.get('clip')) in busy | telling for x in items):
            raise Oops('One of those clips is still being worked on. Wait a moment.')
        store.load(vid)
        busy.add((vid, '*'))
        job = mash_job[0] = find.Job()
    mashing.clear()
    mashing.update(say='Getting your clips ready')

    def tell(say):
        if job.off:
            raise find.Stopped
        mashing['say'] = say

    def finished(v, c):
        with making:
            return os.path.join(store.folder(v), render.make(v, c, tell))

    def go():
        find.mine.job = job
        end = {'e': 'Something broke while I was mashing them. Try it again.'}
        try:
            with awake():
                cid, say = mash.make(items, want, fill, vid, tell, finished)
            end = {'done': [vid, cid], 'say': say}
            if want and fill:
                learn.add(f'For a clip mash, {store.me()} asked: "{want}"')
        except find.Stopped:
            end = {'e': 'You stopped it. Your clips are still the same.'}
        except Oops as e:
            end = {'e': str(e)}
        except Exception as e:
            log(e)
        finally:
            busy.discard((vid, '*'))
            mash_job[0] = None
            mashing.clear()
            mashing.update(end, t=time.time())
    threading.Thread(target=go, daemon=True).start()


mash_job, mash_lock = [None], threading.Lock()


def do_part(b):
    """You picked a piece of the VOD yourself."""
    if b['how'] not in ('end', 'start', 'here', 'over'):
        raise ValueError
    start, long = number(b['start'], 0, 1e6), number(b['len'], 1.2, 20 if b['how'] == 'over' else 40)
    with one_story(b['vod'], b['clip']) as tell:
        return story.add(b['vod'], b['clip'], b['how'], start, long, number(b.get('at') or 0, 0, 1e4), tell)


def do_swap(b):
    """You picked another in and out point for a piece of the clip, and it needs something that isn't in its file yet."""
    a, c = number(b['a'], 0, 1e6), number(b['b'], 0, 1e6)
    if not .3 < c - a <= (20.05 if b.get('away') else 60.05):
        raise Oops('That is too long for one piece. Bring the start and the end closer together.' if c > a else 'The end has to be after the start.')
    with one_story(b['vod'], b['clip']) as tell:
        if b.get('away'):
            return story.swap_away(b['vod'], b['clip'], str(b['away']), a, c, tell)
        return story.swap(b['vod'], b['clip'], number(b['s'], 0, 1e4), number(b['e'], 0, 1e4), a, c, tell)


def do_grow(b):
    """Makes the timeline longer, with more of the stream before or after the clip."""
    if b['side'] not in ('start', 'end'):
        raise ValueError
    with one_story(b['vod'], b['clip']) as tell:
        return story.grow(b['vod'], b['clip'], b['side'], number(b['secs'], 1, 60), tell)


def do_source(b):
    """The small copy of the whole stream, for the Source view."""
    if b['how'] == 'get':
        source.get(b['vod'], awake, log)
    elif b['how'] == 'stop':
        source.stop(b['vod'])
    elif b['how'] == 'drop':
        source.drop(b['vod'])
    else:
        raise ValueError
    return {'source': source.state(store.load(b['vod']))}


def do_remove(b):
    if b['vod'] in queue or any(v == b['vod'] for v, _ in busy):
        raise Oops("It's still working on that one. Wait until it's done.")
    if b['vod'] in whole.going:
        raise Oops("It's making the whole video of that one. Wait until it's done, or stop it first.")
    source.stop(b['vod'])
    store.remove(b['vod'])


def do_clip(b):
    """Saves what you changed on a clip."""
    n, new = b['new'], {}
    c = store.clip_of(store.load(b['vod']), b['clip'])
    most = whole.MOST if b['clip'] == store.FULL else {'fx': 60, 'cuts': 40, 'sfx': None, 'words': 2000}
    for k, long in (('title', 100), ('caption', 1500)):
        if k in n:
            new[k] = str(n[k])[:long]
    if 'hashtags' in n:
        new['hashtags'] = [h for h in (re.sub(r'\W', '', str(x)) for x in n['hashtags']) if h][:15]
    if 'seq' in n and b['clip'] == store.FULL:   # first, because everything else has to fit in it
        new['seq'], was = store._seq(n['seq']), c['len']
        c['len'] = new['len'] = round(was - c['seq']['tail'] + new['seq']['tail'], 3)
        if 'in' not in n and (c['out'] >= was - .05 or c['out'] > c['len']):   # the end goes along, unless you put it somewhere else
            new['out'] = c['len']
    if 'in' in n:
        new['in'] = number(n['in'], 0, c['len'] - 3)
        new['out'] = number(n['out'], new['in'] + 3, c['len'])
    if 'words' in n:
        new['words'] = sorted([number(w[0], 0, c['len']), number(w[1], 0, c['len']), str(w[2])[:60], str(w[3] or '')[:24] if len(w) > 3 else '', int(bool(w[4])) if len(w) > 4 else 0,
                               *([w[5] if w[5] in lively.MOVES else '', str(w[6])[:60] if len(w) > 6 else ''] if len(w) > 5 and (w[5] or w[6:] and w[6]) else [])] for w in n['words'][:most['words']] if str(w[2]).strip())
    if 'hook' in n:
        new['hook'] = str(n['hook'])[:60]
    if 'fx' in n:
        new['fx'] = faces.clean(n['fx'], c['len'], most['fx'])
    if 'cuts' in n:
        new['cuts'] = faces.clean_cuts(n['cuts'], c['len'], most['cuts'])
    if 'speeds' in n and b['clip'] != store.FULL:
        new['speeds'] = fx.clean_speeds(n['speeds'], c['len'])
    if 'funs' in n and b['clip'] != store.FULL:
        new['funs'] = fx.clean_funs(n['funs'], c['len'])
    if 'sfx' in n:
        new['sfx'] = sounds.clean(n['sfx'], c['len'], most['sfx'])
    if 'tracks' in n:
        new['tracks'] = sounds.clean_tracks(n['tracks'])
    if 'look' in n:
        new['look'] = clean_look(n['look'])
        if new['look']['layout'] not in (('fill', 'blur', 'bars') if b['clip'] == store.FULL else render.CAPY):
            new['look']['layout'] = 'fill'
        if b['clip'] == store.FULL:
            new['look'].update(grade={}, voice={})

    before = []

    def go(v):
        k = store.clip_of(v, b['clip'])
        before.append(k.get('edited'))
        what = [x for x in sorted(new) if x in faces.KEEP and new[x] != k.get(x)]
        if what:
            faces.remember(k, ' '.join(what))
        if 'look' in new and any(new['look'][x] != k['look'].get(x) for x in ('layout', 'cam')):
            k['fitted'] = True   # you picked it, so it stays
        k.update(new, edited=time.time())
    store.change(b['vod'], go)
    k = store.clip_of(store.load(b['vod']), b['clip'])
    back = [x for x in (*faces.KEEP, 'hashtags', 'len') if x != 'words' or b['clip'] != store.FULL]   # hours of words don't have to come back every time you move something
    return {'was': before[0], 'edited': k.get('edited'), 'clip': {x: k.get(x) for x in back}, 'undos': len(k.get('past') or []) + bool(k.get('before')), 'redos': len(k.get('future') or [])}


def do_replace(b):
    """Replaces a word in one clip or in all of them. dry only counts how many there are."""
    olds, new = respell.split(b['old']), ' '.join(str(b['new']).split())[:60]
    everywhere, dry = b['where'] == 'all', bool(b.get('dry'))
    if dry and olds:
        return respell.run(olds, new if respell.core(new) else '\u25a1', None if everywhere else b['vod'], None if everywhere else b['clip'], True)
    if not olds or not respell.core(new):
        raise Oops('Type the word it has to become.')
    if any(v.get('dress') for v in store.vods() if everywhere or v['id'] == b['vod']):
        raise Oops("Claude is still busy with your clips. Try it again when that's done.")
    r = respell.run(olds, new, None if everywhere else b['vod'], None if everywhere else b['clip'])
    if everywhere:
        respell.learn_it(olds, new)
        if any(x != new for x in olds):
            learn.add(f'In captions and titles, write "{new}" and never "{", ".join(x for x in olds if x != new)}"')
    return r


def do_look_all(b):
    look = clean_look(b['look'])
    if b.get('vod'):
        def go(v):
            for c in v['clips']:
                if c['look'] != look:
                    faces.remember(c, '')   # so Undo works on every one of them
                    c.update(look=dict(look), edited=time.time())
                c['fitted'] = True
        store.change(b['vod'], go)
    store.save_settings(look=look)


def do_ending(b):
    """Your Twitch name at the end and the title at the top, on or off. For new clips, and with a vod also for all of its clips."""
    how = {'logo': {'tag': True, 'sign': True}, 'plain': {'tag': True, 'sign': False}, 'off': {'tag': False},
           'none': {'titleon': False, 'opener': False}, 'start': {'titleon': False, 'opener': True}, 'whole': {'titleon': True, 'opener': False}}[b['how']]
    if b.get('place'):   # also where you put it, and how big it is
        how = {**how, **{k: x for k, x in clean_look({**store.settings()['look'], **{k: b['place'][k] for k in ('signx', 'signy', 'signw')}}).items() if k in ('signx', 'signy', 'signw')}}
    if b.get('vod'):
        def go(v):
            for c in v['clips']:
                if any(c['look'].get(k) != x for k, x in how.items()):
                    faces.remember(c, '')   # so Undo works on every one of them
                    c.update(look={**c['look'], **how}, edited=time.time())
        store.change(b['vod'], go)
    store.save_settings(look={**store.settings()['look'], **how})


def do_dress(b):
    if (b['vod'], '*') in busy:
        raise Oops("It's already working on that.")
    busy.add((b['vod'], '*'))
    try:
        return {'n': faces.dress(b['vod'], [b['clip']] if b.get('clip') else None)}
    finally:
        busy.discard((b['vod'], '*'))


def do_match(b):
    if (b['vod'], '*') in busy:
        raise Oops("It's already working on that.")
    busy.add((b['vod'], '*'))
    try:
        return {'n': faces.match(b['vod'], b['clip'])}
    finally:
        busy.discard((b['vod'], '*'))


def do_spice(b):
    """Claude adds only sounds, only zoom ins, only chat quotes, or only slow motion and funny voices."""
    if (b['vod'], '*') in busy:
        raise Oops("It's already working on that.")
    if b['what'] not in ('sounds', 'zooms', 'chat', 'effects'):
        raise ValueError
    busy.add((b['vod'], '*'))
    try:
        return {'n': faces.spice(b['vod'], b['clip'], b['what'])}
    finally:
        busy.discard((b['vod'], '*'))


def do_lively(b):
    """Makes the captions sound like you: words you drag out, words you trip over, and a bit of teasing."""
    if (b['vod'], '*') in busy:
        raise Oops("It's already working on that.")
    busy.add((b['vod'], '*'))
    try:
        return faces.liven(b['vod'], b['clip'])
    finally:
        busy.discard((b['vod'], '*'))


def do_chat(b):
    """Looks through the chat of the stream. With get in it, it gets the chat from Twitch first."""
    if b.get('get'):
        chat.fetch(b['vod'], str(b.get('link') or '').strip()[:300])
    return chat.search(b['vod'], b['clip'], str(b.get('q') or '')[:80])


def do_quote(b):
    """Makes the picture of a quote. The page puts it on the clip."""
    f = chat.quote(b['quote'])
    w, h = chat.size(f)
    return {'f': f, 'w': w, 'h': h, 'len': chat.long(chat.about(f)), 'quote': chat.about(f)}


def do_sounds(b):
    """All your sounds. With words in it, those get saved first."""
    if b.get('words'):
        have = sounds.names()
        sounds.keep({k: v for k, v in dict(b['words']).items() if k in have})
    if b.get('again') or not sounds.info():
        sounds.measure()
    films = [{'n': n, 't': sounds.nice(n), 'g': 'Video', **{k: v for k, v in (sounds.info().get(n) or {}).items() if k != 's'}} for n in faces.videos()]
    return {'films': films + speak.rows(), 'sounds': sounds.every(), 'groups': sounds.GROUPS, 'land': sounds.LAND, 'stamp': sounds.stamp(), 'folder': store.settings()['sfx'], 'there': os.path.isdir(store.settings()['sfx'])}


def do_open_sounds(b):
    p = sounds.OWN if b.get('own') else store.settings()['sfx']
    if not os.path.isdir(p):
        raise Oops("I can't find your sounds folder. Is the drive plugged in?")
    os.startfile(p)


def do_learned(b):
    """What DungeonClips remembers about how you edit."""
    if b.get('forget'):
        learn.forget(b['forget'])
    if b.get('unlearn'):
        learn.unlearn(int(b['unlearn']))
    return {'lessons': sorted(learn.taste()['lessons'], key=lambda x: (-x['seen'], -x['t'])), 'items': learn.every()[::-1][:60], 'vault': bool(learn.vault()), 'page': bool(learn.page())}


def do_feelings(b):
    """What every emote feels like. With new in it, that gets saved first."""
    all_ = faces.names() + faces.own()
    if b.get('new'):
        feel.keep({k: v for k, v in dict(b['new']).items() if k in all_})
    return {'feelings': feel.every(all_)}


def do_ask(b):
    want = ' '.join(str(b['want']).split())[:800]
    if len(want) < 2:
        raise Oops('Type what you want changed first.')
    if (b['vod'], '*') in busy:
        raise Oops("It's already working on that.")
    if (b['vod'], b['clip']) in busy:
        raise Oops('That clip is being made into a video right now. Wait until it is done.')
    busy.add((b['vod'], '*'))
    try:
        telling.add((b['vod'], b['clip']))
        return faces.change(b['vod'], b['clip'], want, clean_look, lambda say: doing.__setitem__((b['vod'], b['clip']), say), number(b['at'], 0, 1e4) if b.get('at') is not None else None)
    finally:
        busy.discard((b['vod'], '*'))
        telling.discard((b['vod'], b['clip']))
        doing.pop((b['vod'], b['clip']), None)


def do_who(b):
    learned = voices.teach(b['vod'], b['clip'], int(b['a']), int(b['b']), str(b['who']))
    return {'words': store.clip_of(store.load(b['vod']), b['clip'])['words'], 'learned': learned, 'known': voices.known()}


def do_voice(b):
    """The video with your cleaner voice in it, for the preview. v is a new number for every new version of that file."""
    d, c = store.folder(b['vod']), store.clip_of(store.load(b['vod']), b['clip'])
    if b['clip'] == store.FULL or (p := fx.heard(d, c)) == os.path.join(d, c['id'] + '.mp4'):
        return {'v': 0}
    return {'v': int(os.path.getmtime(p) * 1000), 'lufs': sounds.level(b['vod'], b['clip'])}


def do_editors(b):
    """A folder with the clip as a timeline for Premiere and other editors."""
    to = editors.pack(b['vod'], b['clip'])
    subprocess.Popen(['explorer', to])
    return {'to': to}


def do_download(b):
    """Makes a clip and saves it in your folder. With as in it, you pick the place and the name first."""
    to = ''
    if b.get('as'):
        to = files.save_as(files.good_name(store.clip_of(store.load(b['vod']), b['clip'])['title']), spot_of(b))
        if not to:
            return {'off': 1}
    else:
        files.ready()   # it says so now if that drive is gone, and not after making it
    start_job(b['vod'], b['clip'], [], 'download', None, to)


def spot_of(b):
    """Where the middle of DungeonClips's window is, so Windows' window lands on it."""
    try:
        x, y = b['spot']
        return [int(number(x, -20000, 20000)), int(number(y, -20000, 20000))]
    except (KeyError, TypeError, ValueError):
        return None


def do_savedir(b):
    """The folder where finished videos go."""
    if b['do'] == 'pick':
        p = files.pick('folder', 'Where should your videos go?', files.folder(), '', spot_of(b))
        if not p:
            return {'folder': files.state()}
        if files.inside(p):
            raise Oops('That folder is where DungeonClips keeps its own files. Pick another one.')
        files.ready(p)
        store.save_settings(folder='' if os.path.normcase(p) == os.path.normcase(files.home()) else p)
    elif b['do'] == 'home':
        store.save_settings(folder='')
    elif b['do'] == 'show':
        subprocess.Popen(['explorer', files.ready()])
    else:
        raise ValueError
    return {'folder': files.state()}


def do_openfile(b):
    """Pick a recording in Windows' own window. It stays where it is."""
    return {'src': files.pick('open', 'Pick a video', os.path.join(os.path.expanduser('~'), 'Videos'), '', spot_of(b))}


def do_music(b):
    if b['do'] == 'pick':
        p = files.pick('folder', 'Which folder is your music in?', deck.load()['folder'] or os.path.join(os.path.expanduser('~'), 'Music'), '', spot_of(b))
        return deck.do({'do': 'folder', 'path': p, 'songs': 1}) if p else {}
    return deck.do(b)


def do_brought(b):
    """A file that you dropped: everything came through, so check it and get it ready. Or how far that is."""
    if b.get('quit'):
        files.forget(b['id'])
        return {}
    if b.get('done'):
        files.finish(b['id'], put_in, log)
    return files.look(b['id'])


def put_in(x, tell):
    """Gets a file that came in ready for the timeline. Gives back what it is, and what's wrong with it if it was already a bit broken."""
    name, tmp, how, warn = x['name'], x['tmp'], x['as'], ''
    if how == 'sharp':   # a picture to make sharper. It stays apart from your emotes
        return {'kind': 'sharp', **sharper.add(tmp, name)}
    if how == 'puppet':   # a picture of your avatar. It says which outfit and which one of the four
        stage.add(*(x['game'].split('/') + [''])[:2], tmp)
        return {'kind': 'puppet'}
    if how == 'reward':
        return {'kind': 'reward', 'name': rewards.add_picture(name, tmp)}
    kind = sounds.kind_of(tmp)
    if how == 'sound' and 'a' in kind:
        kind = 'a'
    if not kind and re.search(r'\.(mp4|mov|m4v|mkv|webm|flv|ts|avi|mp3|wav|m4a|ogg|flac|aac|opus)$', name, re.I):
        raise Oops(f"{name} is broken, or it wasn't done yet. Is it still recording or downloading? If it plays in another program, save it again from there.")
    if kind == 'a':
        tell('Checking the sound', .3)
        says = faces.lasts(tmp)
        got = sounds.add_own(name, tmp)
        i = sounds.about(got) or {}
        if i.get('bad') or not i.get('gain'):
            sounds.drop_own(got)
            raise Oops(f"I can't hear anything in {name}. The file is empty or broken.")
        if says - i['len'] > max(.6, says * .05):
            warn = f"{name} says it's {says:.0f} seconds, but it stops after {i['len']:.0f}. The file isn't complete."
        return {'kind': 'sound', 'name': got, 'warn': warn}
    if kind in ('v', 'va', 'av'):
        about = {}
        got = faces.add_video(name, tmp, most=600, tell=lambda p: tell('Getting it ready', p), about=about)
        if about['short']:
            warn = f"{name} is broken after {round(about['long'])} seconds, so only that part is here. Your own file is still the same."
        elif about['bad']:
            warn = f'{name} has some broken spots, so look at it before you post it.'
        elif about['cut']:
            warn = f'{name} is longer than 10 minutes, so this has the first 10. For all of it, open it in the Archive.'
        return {'kind': 'film', 'name': got, 'warn': warn}
    if os.path.getsize(tmp) > 20_000_000:
        raise Oops('That picture is too big. Pick one under 20 MB.')
    if (why := files.broken(tmp, 'p')):
        print('picture:', why)
        raise Oops(f'{name} is broken, so it would look wrong in your video. Save it or download it again.')
    with open(tmp, 'rb') as f:
        if how == 'logo':
            thumbs.add_own(x['game'], f.read())
            return {'kind': 'logo'}
        return {'kind': 'face', 'name': faces.add_own(name, f.read())}


def do_later(b):
    """Puts clips on your list for later, or takes them off again. due is the day and time that you want, as you typed it. Nothing goes out until you send it."""
    rows = [(r['vod'], str(r['clip']), str(r.get('due') or '')) for r in b['clips'][:200]]
    if any(due and not re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d', due) for _, _, due in rows):
        raise Oops('Pick a day and a time.')
    for vid, cid, due in rows:
        def go(v):
            k = store.clip_of(v, cid)
            k['later'] = {'t': (k.get('later') or {}).get('t') or time.time(), 'due': due} if b['on'] else None
        store.change(vid, go)


def do_repost(b):
    """Changes the words, the title or the time of a post that waits in Buffer."""
    due = datetime.datetime.fromtimestamp(float(b['due']), datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z') if b.get('due') else ''
    if str(b['post']).startswith('yt:'):
        return tube.edit(str(b['post']), str(b['text']), str(b.get('title') or ''), due)
    return post.edit(str(b['post']), str(b['text']), str(b.get('title') or ''), due, bool(b.get('again')))


def do_post(b):
    mode, due = b['mode'], None
    s = store.settings()
    if mode == 'swap':   # the new version, in the posts that are already waiting
        if (b['vod'], b['clip']) not in busy:
            post.moved(b['vod'], b['clip'])
        chans = [p['channel'] for p in post.waiting(store.clip_of(store.load(b['vod']), b['clip']))]
        if not chans:
            raise Oops('Nothing of this clip is waiting in Buffer.')
        return start_job(b['vod'], b['clip'], chans, mode)
    chans = [c['id'] for c in s['channels'] if c['id'] in b['channels']]
    if not chans:
        raise Oops('Pick at least one place to post it.')
    if tube.ID in chans:   # one way to YouTube is enough, or the clip is there two times
        chans = [c['id'] for c in s['channels'] if c['id'] in chans and (c['id'] == tube.ID or c['site'] != 'youtube')]
        if any(p['site'] == 'youtube' and p['state'] in ('sent', 'unsure') and not p.get('test') for p in store.clip_of(store.load(b['vod']), b['clip'])['posts']):
            chans.remove(tube.ID)
        if not chans:
            raise Oops('This clip was already sent to YouTube.')
    if mode not in ('addToQueue', 'shareNow', 'customScheduled'):
        raise ValueError
    if mode == 'customScheduled':
        when = datetime.datetime.fromtimestamp(float(b['due']), datetime.timezone.utc)
        if when < datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=3):
            raise Oops('Pick a time that is at least a few minutes from now.')
        due = when.strftime('%Y-%m-%dT%H:%M:%S.000Z')
    start_job(b['vod'], b['clip'], chans, mode, due, '', b.get('who') if b.get('who') in ('unlisted', 'private') else 'public')


def do_notthere(b):
    """You looked in Buffer and the post isn't there, so this place can be tried again."""
    if (b['vod'], b['clip']) in busy:
        raise Oops('That clip is already being worked on.')
    store.change(b['vod'], lambda v: (lambda k: k.update(posts=[p for p in k['posts'] if p['state'] != 'unsure']))(store.clip_of(v, b['clip'])))


def do_reopen(b):
    """Closes the window, and main opens it again. That's how it changes between hidden and normal."""
    opened['again'] = time.time()

    def go():
        time.sleep(.4)   # so the page still gets its answer
        if not window.close(ORIGIN + '/') and opened['is']:
            close_all(opened['is'].pid)
    threading.Thread(target=go, daemon=True).start()


def do_settings(b):
    n, new = b['new'], {}
    for k in ('sound', 'fetch', 'watch', 'claude', 'autopost', 'story', 'thumbs', 'cover', 'hide', *tricks.SWITCHES):
        if k in n:
            new[k] = bool(n[k])
    if 'channel' in n:
        new['channel'] = re.sub(r'^.*twitch\.tv/', '', str(n['channel']).strip()).strip('/@ ')[:25]
        if new['channel'] != store.settings()['channel']:
            new['seen'] = []
    if 'tiktok' in n:
        new['tiktok'] = tiktok.clean(n['tiktok'])
    if 'youtube' in n:
        new['youtube'] = youtube.handle(n['youtube'])
    if 'count' in n:
        new['count'] = int(number(n['count'], 1, 25))
    if 'autocount' in n:
        new['autocount'] = int(number(n['autocount'], 1, 8))
    for k in ('hashtags', 'tagline'):
        if k in n:
            new[k] = str(n[k])[:300]
    if 'notes' in n:
        new['notes'] = [str(x)[:200] for x in n['notes']][:25]
        learn.rules(store.settings()['notes'], new['notes'])
    if 'swaps' in n:
        new['swaps'] = respell.clean(n['swaps'])
    for k, most in (('name', 40), ('misheard', 200), ('about', 600)):
        if k in n:
            new[k] = ' '.join(str(n[k]).split())[:most]
    for k, what in (('faces', 'emotes'), ('sfx', 'sounds'), ('vault', 'notes')):
        if k in n:
            p = str(n[k]).strip().strip('"')[:300]
            if p and not os.path.isdir(p):
                raise Oops(f"I can't find that {what} folder. Copy it from the address bar in File Explorer.")
            new[k] = os.path.normpath(p) if p else ''
    if 'login' in n:
        new['login'] = n['login'] if n['login'] in find.LOGINS else ''
    if n.get('theme') in ('jelx', 'nebbi', 'clouds', 'dungeon', 'blue', 'bluemuted', 'dark'):
        new['theme'] = n['theme']
    if 'use' in n:
        new['use'] = [str(x) for x in n['use']][:20]
    store.save_settings(**new)
    if 'sfx' in new:
        threading.Thread(target=sounds.measure, daemon=True).start()


def do_key(b):
    key = str(b['key']).strip()
    if not key:
        store.save_key('')
        s = store.settings()
        rest = [c for c in s['channels'] if c['id'] == tube.ID]
        store.save_settings(channels=rest, org='', use=[i for i in s['use'] if i == tube.ID])
        return {'channels': rest}
    if not re.fullmatch(r'[\x21-\x7e]{8,2000}', key):
        raise Oops("That doesn't look like a Buffer key.")
    old = store.get_key()
    store.save_key(key)
    try:
        return {'channels': post.connect()}
    except Oops:
        store.save_key(old)
        raise


def do_folder(b):
    p = store.clip_of(store.load(b['vod']), b['clip']).get('saved') or ''
    if not os.path.exists(p):
        raise Oops("That file isn't there anymore. Press Download to make it again.")
    subprocess.Popen(f'explorer /select,"{p}"')


def picked(b, old):
    """What you changed on a thumbnail. None, an empty text or False takes it off again."""
    new = {}
    if 'at' in b:
        new['at'] = None if b['at'] is None else round(number(b['at'], 0, 1e5), 2)
    if 'words' in b:
        new['words'] = str(b['words'])
    if 'clear' in b:
        new['clear'] = bool(b['clear'])
    return thumbs.clean(old, new) if new else old


def drawn(t):
    return {'v': os.stat(t.pop('file')).st_mtime_ns // 1_000_000, **t, 'games': thumbs.games()}


def do_thumb(b):
    """The Thumbnail tab of a clip. It can change what's on it first."""
    vid, cid = b['vod'], b['clip']
    old = store.clip_of(store.load(vid), cid).get('thumb')
    if 'game' in b:
        thumbs.set_game(vid, cid, b['game'])
    if (new := picked(b, old)) != old:
        store.change_clip(vid, cid, thumb=new)
    if b.get('drop'):
        v = store.load(vid)
        thumbs.drop_own(thumbs.game_of(v, store.clip_of(v, cid)))
    return drawn(thumbs.make(vid, cid))


def do_whole(b):
    """Everything the Archive tab can ask for, about one whole VOD."""
    vid, what = b['vod'], b['do']
    v = store.load(vid)
    if what == 'open':
        c = store.clip_of(v, store.FULL)
        return {'clip': {k: x for k, x in slim(vid, c).items() if k not in ('later', 'posts')}, 'size': whole.size(v)}
    if what == 'pics':
        return whole.pictures(vid, b.get('k'))
    if what == 'wave':
        return whole.wave(vid)
    if what == 'listen':
        whole.listen(vid, awake, log)
    elif what == 'thumb':
        if 'game' in b:
            thumbs.set_game_whole(vid, b['game'])
        old = whole.of(store.load(vid))['thumb']
        if (new := picked(b, old) or {}) != old:
            whole.change(vid, thumb=new)
        if b.get('drop'):
            v = store.load(vid)
            thumbs.drop_own(thumbs.game_of_whole(v, whole.of(v)['thumb']))
        return drawn(thumbs.make_wide(vid))
    elif what == 'make':
        to = ''
        if b.get('as'):
            to = files.save_as(whole.file_name(whole.brief(v)['title']), spot_of(b))
            if not to:
                return {'off': 1}
        else:
            files.ready()
        whole.start(vid, awake, log, to)
    elif what == 'stop':
        whole.stop(vid)
    elif what == 'show':
        p = whole.of(v)['saved']
        if not os.path.exists(p):
            raise Oops("That file isn't there anymore. Press Make the video to make it again.")
        subprocess.Popen(f'explorer /select,"{p}"')
    elif what == 'youtube':
        webbrowser.open('https://www.youtube.com/upload')
    else:
        raise ValueError(what)
    return {'whole': whole.state(store.load(vid))}


DO = {'fetch': lambda b: fetch.do(b, VERSION), 'ai': forai.do, 'sharper': sharper.do, 'speak': speak.do, 'film': film.do, 'voice': do_voice, 'editors': do_editors, 'update': do_update, 'savedir': do_savedir, 'openfile': do_openfile, 'begin': files.begin, 'brought': do_brought, 'whereis': lambda b: {'src': files.whereis(b['name'], b['size'], b['when'])}, 'rewards': rewards.do, 'link': do_link, 'thumb': do_thumb, 'whole': do_whole, 'yours': lambda b: {'vods': youtube.mine(store.settings()['youtube'])}, 'shape': lambda b: {'shape': youtube.shape(str(b['src']))}, 'state': do_state, 'mash': do_mash, 'later': do_later, 'plan': lambda b: {**post.plan(), **tube.plan()}, 'tube': tube.do, 'peek': lambda b: tube.peek(str(b['post'])) if str(b['post']).startswith('yt:') else post.peek(str(b['post']), bool(b.get('again'))), 'hush': lambda b: post.hush([str(x)[:120] for x in b['posts'][:50]], bool(b['on'])), 'repost': do_repost, 'stats': lambda b: stats.look(b['site']) if b.get('site') in stats.PAGE else stats.saved(), 'swap': do_swap, 'replace': do_replace, 'grow': do_grow, 'source': do_source, 'ending': do_ending, 'story': do_story, 'stories': do_stories, 'part': do_part, 'findpart': lambda b: story.search(b['vod'], b['q']), 'glance': lambda b: story.glance(b['vod'], number(b['at'], 0, 1e6)), 'add': do_add, 'stop': do_stop, 'drop': do_drop, 'web': do_web, 'closer': lambda b: find.closer(b['vod'], b['clip']), 'again': do_again, 'resample': do_resample, 'remove': do_remove, 'clip': do_clip, 'lookall': do_look_all, 'download': do_download, 'dress': do_dress, 'match': do_match, 'spice': do_spice, 'lively': do_lively, 'chat': do_chat, 'quote': do_quote, 'sounds': do_sounds, 'opensounds': do_open_sounds, 'dropsound': lambda b: sounds.drop_own(str(b['name'])), 'level': lambda b: {'lufs': whole.level(b['vod']) if b['clip'] == store.FULL else sounds.level(b['vod'], b['clip'])}, 'feelings': do_feelings, 'learned': do_learned, 'undo': lambda b: faces.step(b['vod'], b['clip'], True), 'redo': lambda b: faces.step(b['vod'], b['clip'], False),
      'keep': lambda b: faces.save_version(b['vod'], b['clip']), 'versions': lambda b: faces.versions(b['vod'], b['clip']), 'goback': lambda b: faces.open_version(b['vod'], b['clip'], b['t']),
      'bare': lambda b: faces.bare(b['vod'], b['clip']), 'ask': do_ask, 'who': do_who, 'tagall': lambda b: {'n': voices.tag(b['vod'])}, 'people': lambda b: voices.save_people(b['people']),
      'forget': lambda b: voices.forget(str(b['who'])), 'fonts': lambda b: {'fonts': voices.fonts()}, 'dropown': lambda b: faces.drop_own(str(b['name'])), 'post': do_post, 'notthere': do_notthere, 'settings': do_settings, 'reopen': do_reopen,
      'key': do_key, 'refresh': lambda b: {'channels': post.connect()}, 'folder': do_folder, 'files': do_files, 'chatwin': livechat.do, 'music': do_music, 'stage': stage.do, 'suite': suite.do, 'studio': studio.do, 'phone': phone.do, 'mine': lambda b: {'vods': chat.newest_vods(store.settings()['channel'])}}


ONSTREAM = {'/onstream': 'onstream.html', '/onstream/music': 'deck.html', '/onstream/weather': 'weather.html', '/onstream/puppet': 'puppet.html'}


class Page(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def ours(self):
        # only our own window gets an answer, so no website can look in here or post for you
        return self.headers.get('Host') == f'localhost:{PORT}' and self.headers.get('Sec-Fetch-Site', 'none') in ('same-origin', 'none')

    def awake(self):
        """The file in OBS knocks here to see if DungeonClips is open. OBS only lets a file reach your PC over a WebSocket, so this says hello on one and hangs up."""
        key = self.headers.get('Sec-WebSocket-Key')
        if self.headers.get('Host') != f'localhost:{PORT}' or self.headers.get('Origin') not in ('http://absolute', 'file://', 'null') or not key:   # http://absolute is what OBS calls a file
            return self.give(403, b'')
        yes = base64.b64encode(hashlib.sha1((key + '258EAFA5-E914-47DA-95CA-C5AB0DC85B11').encode()).digest()).decode()
        self.close_connection = True
        self.wfile.write(f'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {yes}\r\n\r\n'.encode() + b'\x88\x00')

    def asks(self, k):
        return urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get(k, [''])[0]

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        if path == '/awake':
            return self.awake()
        if path in ONSTREAM and self.headers.get('Host') == f'localhost:{PORT}':   # the pages for OBS. Those sit in files, so to the browser they come from somewhere else. There's nothing private on them
            with open(os.path.join(store.HERE, 'parts', ONSTREAM[path]), 'rb') as f:
                return self.give(200, f.read(), 'text/html; charset=utf-8')
        if not self.ours():
            return self.give(403, b'')
        if path == '/':
            with open(os.path.join(store.HERE, 'parts', 'page.html'), 'rb') as f:
                return self.give(200, f.read(), 'text/html; charset=utf-8')
        if path == '/version':   # the page and the old version ask this while an update goes in
            return self.give(200, json.dumps({'version': VERSION, 'going': update.leaving.is_set()}).encode(), 'application/json')
        if path in ('/fx.js', '/stage.js'):
            with open(os.path.join(store.HERE, 'parts', path[1:]), 'rb') as f:
                return self.give(200, f.read(), 'text/javascript; charset=utf-8')
        if path in ('/video-editor', '/video.js', '/video-ui.js'):
            with open(os.path.join(store.HERE, 'parts', 'video.html' if path == '/video-editor' else path[1:]), 'rb') as f:
                return self.give(200, f.read(), 'text/html; charset=utf-8' if path == '/video-editor' else 'text/javascript; charset=utf-8')
        if path.startswith('/reel/'):
            return film.serve(self, path)
        if path in ('/clouds.jpg', '/dungeon.jpg'):   # behind everything in the themes Nebula clouds and Misty valley
            with open(os.path.join(store.HERE, 'parts', path[1:]), 'rb') as f:
                return self.give(200, f.read(), 'image/jpeg', 'max-age=86400')
        if path == '/icon.ico':
            with open(os.path.join(store.HERE, 'DungeonClips.ico'), 'rb') as f:
                return self.give(200, f.read(), 'image/x-icon')
        m = re.fullmatch(r'/video/([a-z0-9-]{1,40})/(source\.mp4|whole-thumb\.jpg|full-(?:film|pics-\d{1,4})\.jpg|full-wave\.bin|c\d{1,4}(?:-done|-voice|-film|-thumb|-b\d{1,4})?\.(?:mp4|jpg))', path)
        if m:
            return self.video(os.path.join(store.folder(m[1]), m[2]))
        m = re.fullmatch(r'/sign/((?:sheet|full)\.png)', path)   # your moving Twitch name, for the preview
        if m and os.path.exists(os.path.join(store.HERE, 'parts', 'sign', m[1])):
            with open(os.path.join(store.HERE, 'parts', 'sign', m[1]), 'rb') as f:
                return self.give(200, f.read(), 'image/png')
        if path.startswith('/sfx/'):   # one sound, or a piece of it, in a form that every browser can play
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            try:
                data = sounds.wave(urllib.parse.unquote(path[5:]), float(q.get('from', ['0'])[0]), float(q.get('len', ['0'])[0]))
            except (ValueError, OSError, subprocess.SubprocessError):
                data = None
            return self.give(200 if data else 404, data or b'', 'audio/wav')
        if path.startswith('/twitch/'):   # an emote from chat
            p = chat.emote(path[8:])
            if not p:
                return self.give(404, b'')
            with open(p, 'rb') as f:
                return self.give(200, f.read(), 'image/png', 'max-age=86400')
        if path in ('/studio/live', '/onstream/puppet/live'):   # what OBS is doing, for as long as the Studio is open, and what your avatar does
            self.close_connection = True
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            send = lambda t: (self.wfile.write(t.encode()), self.wfile.flush())
            with contextlib.suppress(OSError):   # you went to another tab
                studio.watch(send, update.leaving) if path == '/studio/live' else stage.watch(send, update.leaving, self.asks('who'))
            return
        if path == '/studio/shot.jpg':
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            wide = q.get('w', ['960'])[0]
            data = studio.shot(q.get('of', [''])[0], int(wide) if wide.isascii() and wide.isdigit() else 960)
            return self.give(200, data or b'', 'image/jpeg')   # empty when OBS has nothing to show for a moment
        if path == '/studio/stinger' and studio.line['film']:   # the film of your transition. OBS says which file, the page can't pick one
            with contextlib.suppress(OSError), open(studio.line['film'], 'rb') as f:
                return self.give(200, f.read(), {'.webm': 'video/webm'}.get(os.path.splitext(studio.line['film'])[1].lower(), 'video/mp4'))
        m = re.fullmatch(r'/sharp/([0-9a-f]{12})(-was|-new)\.\w{3,4}', path)   # a picture that you're making sharper
        if m:
            p = sharper.trying(m[1], m[2])
            if not p:
                return self.give(404, b'')
            with open(p, 'rb') as f:
                return self.give(200, f.read(), {'.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.gif': 'image/gif', '.webp': 'image/webp', '.bmp': 'image/bmp'}.get(os.path.splitext(p)[1], 'image/png'))
        if path.startswith('/shpic/'):   # an emote, a logo or a picture of a reward, the way it is now
            p = sharper.of(sharper.named(urllib.parse.unquote(path[7:])))
            if not p or not p.lower().endswith(sharper.SEES):
                return self.give(404, b'')
            with open(p, 'rb') as f:
                return self.give(200, f.read(), {'.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.gif': 'image/gif', '.webp': 'image/webp', '.bmp': 'image/bmp'}.get(os.path.splitext(p)[1].lower(), 'image/png'))
        m = re.fullmatch(r'/suite/([0-9a-f]{16})\.png', path)   # the picture of a tool in the Suite
        if m and os.path.exists(suite.pic(m[1])):
            with open(suite.pic(m[1]), 'rb') as f:
                return self.give(200, f.read(), 'image/png', 'max-age=86400')
        if path == '/livechat':   # what's in the chat window
            with open(os.path.join(store.HERE, 'parts', 'livechat.html'), 'rb') as f:
                return self.give(200, f.read(), 'text/html; charset=utf-8')
        if path == '/livechat/next':
            try:
                out = livechat.next_look(int(urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get('after', ['-1'])[0]))
            except ValueError:
                return self.give(404, b'')
            try:
                return self.give(200, json.dumps(out).encode(), 'application/json')
            except OSError:   # the window was closed while it was waiting
                self.close_connection = True
                return
        if path == '/livechat/tiktok':   # your TikTok chat, for that window and for the recorder
            try:
                out = tiktok.after(int(urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get('after', ['-1'])[0]))
            except ValueError:
                return self.give(404, b'')
            try:
                return self.give(200, json.dumps(out).encode(), 'application/json')
            except OSError:
                self.close_connection = True
                return
        if path == '/onstream/me':   # your avatar, for the preview
            if self.headers.get('Sec-Fetch-Site') not in (None, 'same-origin'):
                return self.give(403, b'')
            try:
                got = mirror.shot()
            except Exception as e:
                log(e)
                got = "DungeonClips can't get a picture of VTube Studio right now."
            try:
                return self.give(200, json.dumps({'no': got}).encode() if isinstance(got, str) else got, 'application/json' if isinstance(got, str) else 'application/octet-stream')
            except OSError:   # you went to another tab
                self.close_connection = True
                return
        if path in ('/onstream/next', '/onstream/music/next', '/onstream/weather/next'):
            after, who = self.asks('after') or '-1', self.asks('who')
            try:
                out = rewards.next_show(int(after), 'obs' if who == 'obs' else 'here') if path == '/onstream/next' else stage.next_weather(int(after), who) if 'weather' in path else deck.next_look(int(after), self.asks('me'), who, rewards.clothes)
            except ValueError:
                return self.give(404, b'')
            try:
                return self.give(200, json.dumps(out).encode(), 'application/json')
            except OSError:   # the page was closed while it was waiting
                self.close_connection = True
                return
        if path.startswith('/deck/'):   # a song, and only one that's in your music folder
            p = deck.path(path[6:])
            return self.video(p) if p else self.give(404, b'')
        m = re.fullmatch(r'/onstream/puppet/([0-9a-f]{8})/([a-z]{4,5})', path)   # one picture of your avatar
        if m:
            p = stage.picture(m[1], m[2])
            return self.video(p) if p else self.give(404, b'')
        if path.startswith('/rwpic/'):   # the picture or video of a reward
            p = rewards.path(urllib.parse.unquote(path[7:]))
            return self.video(p) if p else self.give(404, b'')
        if path.startswith('/film/'):
            p = faces.path(urllib.parse.unquote(path[6:]))
            return self.video(p) if p and faces.moving(p) else self.give(404, b'')
        if path.startswith('/face/'):
            p = faces.path(urllib.parse.unquote(path[6:]))   # only names that are in your reactions folder
            if p:
                with open(p, 'rb') as f:
                    return self.give(200, f.read(), 'image/gif' if p.lower().endswith('.gif') else 'image/webp' if p.lower().endswith('.webp') else 'image/jpeg' if p.lower().endswith('.jpg') else 'image/png')
        self.give(404, b'')

    def do_POST(self):
        size = int(self.headers.get('Content-Length') or 0)
        name = self.path.lstrip('/')
        if self.ours() and self.headers.get('Origin') == ORIGIN and self.headers.get('X-Clip-Line') == '1' and name.startswith('piece?') and 0 < size <= files.BIT:
            q = dict(urllib.parse.parse_qsl(name[6:]))
            try:
                data = self.rfile.read(size)
                with update.asking():
                    out = files.piece(q.get('id', ''), int(q.get('at', '-1')), q.get('sum', ''), data) if len(data) == size else {'at': -1, 'bad': 1}
            except Oops as e:
                out = {'e': str(e)}
            except (OSError, ValueError) as e:
                log(e)
                out = {'e': 'Your disk is full, so that file did not fit.' if getattr(e, 'errno', 0) == 28 else "That file didn't come through. Try it again."}
            return self.give(200, json.dumps(out).encode(), 'application/json')
        if not self.ours() or self.headers.get('Origin') != ORIGIN or self.headers.get('X-Clip-Line') != '1' or name not in DO or not 0 < size < (64_000_000 if name == 'film' else 2_000_000):   # the video editor sends its letters as pictures
            self.close_connection = True
            return self.give(403, b'')
        try:
            what = json.loads(self.rfile.read(size))
            if update.leaving.is_set() and name != 'state':
                return self.give(200, json.dumps({'e': 'DungeonClips is putting in an update. Try that again in a moment.', 'again': 1}).encode(), 'application/json')
            with update.asking():
                out = DO[name](what) or {}
        except Oops as e:
            out = {'e': str(e)}
        except (KeyError, ValueError, TypeError, AttributeError, IndexError, StopIteration, OSError) as e:
            log(e)
            full = isinstance(e, OSError) and e.errno == 28
            out = {'e': "Your disk is full, so that couldn't be saved. Make some room, and it saves with your next change." if full else "That didn't come through right. Try it again.", 'again': isinstance(e, OSError)}
        except Exception as e:
            log(e)
            out = {'e': 'Something broke. Try it again.'}
        self.give(200, json.dumps(out).encode(), 'application/json')

    def give(self, code, data, kind='text/plain', keep='no-store'):
        self.send_response(code)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', keep)
        self.end_headers()
        self.wfile.write(data)

    def video(self, path):
        """Sends only the piece that the player asks for, so jumping around works."""
        try:
            was = os.stat(path)
        except OSError:
            return self.give(404, b'')
        size = was.st_size
        m = re.fullmatch(r'bytes=(\d+)-(\d*)', self.headers.get('Range') or '')
        a = int(m[1]) if m else 0
        b = min(size - 1, int(m[2])) if m and m[2] else size - 1
        if a > b:
            return self.give(416, b'')
        self.send_response(206 if m else 200)
        self.send_header('Content-Type', {'.jpg': 'image/jpeg', '.png': 'image/png', '.gif': 'image/gif', '.webp': 'image/webp', '.webm': 'video/webm', '.mp3': 'audio/mpeg', '.wav': 'audio/wav', '.m4a': 'audio/mp4', '.ogg': 'audio/ogg', '.opus': 'audio/ogg', '.flac': 'audio/flac', '.aac': 'audio/aac'}.get(os.path.splitext(path)[1].lower(), 'video/mp4'))
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Content-Length', str(b - a + 1))
        self.send_header('Cache-Control', 'no-store')
        if m:
            self.send_header('Content-Range', f'bytes {a}-{b}/{size}')
        self.end_headers()
        try:
            while a <= b:   # it only holds the file for a moment, because Windows can't put a new version there while it's open
                with open(path, 'rb') as f:
                    now = os.fstat(f.fileno())
                    if (now.st_size, now.st_mtime_ns) != (size, was.st_mtime_ns):
                        raise OSError
                    f.seek(a)
                    data = f.read(min(b - a + 1, 1048576))
                self.wfile.write(data)
                a += len(data)
        except OSError:
            self.close_connection = True

    def log_message(self, *a):
        pass


class Server(http.server.ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True


def say(words, kind=0x40):
    return ctypes.windll.user32.MessageBoxW(None, words, 'DungeonClips', kind)


def retime(v):
    """Clips from before the better timing get it once. Your own changes to the words stay."""
    for c in v['clips']:
        if c.get('timed') or not c['words'] or not os.path.exists(os.path.join(store.folder(v['id']), c['id'] + '.mp4')):
            continue
        try:
            new = find.steady(c['words'], voices.sound_of(v['id'], c['id']))
            store.change_clip(v['id'], c['id'], words=new, timed=1)
        except Exception as e:   # the old timing still works
            log(e)


opened = {'is': None, 'again': 0, 'server': None}   # the window, when it was asked to come back, and what listens to it


def close_all(pid):
    """Closes the windows of a program the same way the X does."""
    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def each(h, _):
        whose = ctypes.c_ulong()
        ctypes.windll.user32.GetWindowThreadProcessId(ctypes.c_void_p(h), ctypes.byref(whose))
        if whose.value == pid and ctypes.windll.user32.IsWindowVisible(ctypes.c_void_p(h)):
            ctypes.windll.user32.PostMessageW(ctypes.c_void_p(h), 0x10, 0, 0)
        return True
    ctypes.windll.user32.EnumWindows(each, None)


def listen(tries=1):
    """Takes the address of DungeonClips. After an update that can take a moment, because the old version still has to let go of it."""
    while True:
        try:
            opened['server'] = Server(('127.0.0.1', PORT), Page)
            return opened['server']
        except OSError:
            tries -= 1
            if tries < 1:
                raise
            time.sleep(.1)


def serve():
    """Goes on with the version that was running, when the new one didn't start."""
    threading.Thread(target=listen(100).serve_forever, daemon=True).start()


def show_window(browser, have=None):
    """Opens the window and waits until it's closed. have is one that's open already. False means that you'd rather not see it than have it on a capture."""
    if have:
        opened['is'] = have
        have.wait()
        return True
    if store.settings()['hide']:
        opened['is'] = subprocess.Popen([sys.executable, window.__file__, ORIGIN + '/', os.path.join(store.SAVES, 'window hidden')])
        if opened['is'].wait() != 3:
            return True
        if say("DungeonClips couldn't hide its window on this computer, so it would show on screen capture.\n\nPress OK to open it anyway, or Cancel to leave it closed.", 0x31) != 1:
            return False
    opened['is'] = subprocess.Popen([browser, f'--app={ORIGIN}/', f'--user-data-dir={os.path.join(store.SAVES, "window")}', '--no-first-run', '--no-default-browser-check', '--window-size=1440,940'])
    opened['is'].wait()
    return True


def dress():
    """DungeonClips's logo in the taskbar, for the window that's open now. That can be Chrome's, or one from the version before this."""
    while True:
        try:
            pid = getattr(opened.get('is'), 'pid', None)
            for h in [window.find(ORIGIN + '/'), *(taskbar.windows(pid) if pid else [])]:
                if h:
                    taskbar.wear(h, ORIGIN + '/')
        except Exception as e:   # only the logo, so everything else goes on
            return log(e)
        time.sleep(3)


def main():
    if '--check' in sys.argv:   # the version that's open wants to know if this one works
        return update.keep_settings(VERSION)
    take = update.taken()
    if '--quiet' in sys.argv and store.DATA == store.HERE:
        sys.exit('A test copy needs its own folder. Set CLIPLINE_DATA first.')
    browser = find.browser()
    if not browser:
        return say('DungeonClips needs Chrome or Edge to open its window, and I could not find either one.')
    server = None
    try:
        server = listen(150 if take else 1)
    except OSError:
        if take:
            sys.exit(1)
        try:
            with urllib.request.urlopen(ORIGIN + '/', timeout=3) as r:
                ours = b'CLIP LINE' in r.read(300)
        except OSError:
            ours = False
        if not ours:
            return say(f'Another program is using the address that DungeonClips needs ({PORT}). Restarting the computer usually fixes that.')
    if server:
        update.keep_settings(VERSION)
        for v in store.vods():   # pick up what was cut off last time
            retime(v)
            tidy_up(v)
            source.tidy(v['id'])
            whole.tidy(v['id'])
            try:
                faces.fit(v['id'])
            except (OSError, ValueError) as e:
                log(e)
            if v.get('state') in ('waiting', 'working'):
                queue.append(v['id'])
        files.tidy()   # half of a file that was coming in when it closed
        threading.Thread(target=server.serve_forever, daemon=True).start()
        if take:   # the old version sees that this one answers, and stops. Until then they'd do everything twice
            update.Window(take[1]).wait(20_000)
        for job in (worker, watcher, sounds.measure, lambda: chat.keep_all(log), lambda: update.look(VERSION, log), *([lambda: fetch.newer(VERSION, log)] if fetch.REPO else [])):
            threading.Thread(target=job, daemon=True).start()
        studio.log = log
        speak.log = sharper.log = forai.log = deck.log = stage.log = tiktok.log = log
        rewards.start(log)
        phone.start(log)
        livechat.start(ORIGIN + '/', log)
    if '--quiet' in sys.argv:   # for testing: no window
        return threading.Event().wait()
    have = update.Window(take[0]) if take else None
    threading.Thread(target=dress, daemon=True).start()
    while True:
        fine = show_window(browser, have)
        have = None
        again, opened['again'] = opened['again'], 0
        if fine and time.time() - again < 10:
            continue
        if server and rewards.working() and say("Your redeems only work while DungeonClips is open.\n\nPress OK to open it again, or Cancel to stop them for now. You can make the window small while you stream.", 0x31) == 1:
            continue
        if not server or not (queue or busy or source.going or whole.going or film.going()) or say("DungeonClips is still working.\n\nPress OK to open it again and let it finish, or Cancel to stop. A VOD that isn't finished starts over next time.", 0x31) != 1:
            break
    if server:
        put_avatar_back()
        opened['server'].shutdown()
