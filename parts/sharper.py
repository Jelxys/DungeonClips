"""Makes small and blurry pictures bigger and sharper: emotes, logos, pictures in a video, and any other picture you have.
It works with the free program and the models of Upscayl (upscayl.org). They're not part of DungeonClips: a button downloads them, once.
Your own files never change. What comes out is a new file, and a switch goes back to the old one."""
import concurrent.futures, glob, hashlib, json, os, re, shutil, subprocess, threading, time, zipfile
import numpy as np
from . import find, store   # find can still be half loaded here, so nothing in it gets used before the first function runs

HOME = os.path.join(store.DATA, 'sharper')
TOOL = os.path.join(HOME, 'program')
MODELS = os.path.join(HOME, 'models')   # the program looks for the word "models" in this name. Without it you'd see lines where the tiles meet
KEPT = os.path.join(HOME, 'pictures')   # the sharper ones of your emotes and logos
NEW = os.path.join(HOME, 'new')         # what you're trying out
BOOK = os.path.join(store.SAVES, 'sharper.json')   # which of your pictures have a sharper one, and which of those are switched off
FROM = 'https://raw.githubusercontent.com/upscayl/upscayl/a00d55fee90e0f9435d5eaa86e76700df8199af8/resources/models/'   # always exactly these files
FILES = [('program.zip', 'https://github.com/upscayl/upscayl-ncnn/releases/download/20251207-174704/upscayl-bin-20251207-174704-windows.zip', 2421760, '1f0f65c5d2ade866555e2ac467d35952c35a47080a4060fe56a1ab028f67258a'),
         ('digital-art-4x.bin', FROM + 'digital-art-4x.bin', 8943500, '95201b7beeefaa2de45bc80f77f879f51d2fc534'),
         ('digital-art-4x.param', FROM + 'digital-art-4x.param', 30290, '6c98f9a1932603688683a6f0108cbdfcd6b3e680'),
         ('upscayl-standard-4x.bin', FROM + 'upscayl-standard-4x.bin', 33424520, '5cea94783710c25d6fffa9fe9b59999498aec3d4'),
         ('upscayl-standard-4x.param', FROM + 'upscayl-standard-4x.param', 116029, 'd14d62ebb815bdd522ed112e67695b3377f86ca0')]
KINDS = {'draw': 'digital-art-4x', 'photo': 'upscayl-standard-4x'}
EXE = 'upscayl-bin.exe'
SEES = ('.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp')
BIG = 4_200_000      # pixels. A picture that already has more doesn't need this
MOST = 8192          # as wide or high as it gets
LOW = 0x08000000 | 0x4000   # without a window, and after everything else on your PC
job = {'on': False, 'say': '', 'got': 0, 'of': 0, 'err': '', 'stop': False}   # the download
now = {'say': '', 'part': 0., 'stop': False, 'p': None}   # the picture it's busy with
door, one = threading.Lock(), threading.RLock()
log = print


# ---------- WHICH PICTURES HAVE A SHARPER ONE ----------
_book = {}
PART = ('file', 'w', 'h', 'kind')
NAME = re.compile(r'[0-9a-f]{16}\.(png|gif)')


def book():
    try:
        t = os.stat(BOOK).st_mtime_ns
    except OSError:
        return {}
    if _book.get('t') != t:
        try:
            pics = store.read_json(BOOK, lambda b: {str(k): {**e, 'off': bool(e.get('off')), 'two': e['two'] if isinstance(e.get('two'), dict) and NAME.fullmatch(str(e['two'].get('file'))) else None} for k, e in b.items() if NAME.fullmatch(e['file']) and len(e['was']) == 2})
        except (OSError, ValueError):
            pics = {}
        _book.update(t=t, pics=pics)
    return _book['pics']


def key(p):
    return os.path.normcase(os.path.abspath(p))


def entry(p):
    """What's known about the sharper one, if there is one and the picture itself is still the same."""
    e = book().get(key(p))
    if e:
        try:
            s = os.stat(p)
            if [s.st_size, int(s.st_mtime)] == e['was'] and os.path.exists(os.path.join(KEPT, e['file'])):
                return e
        except (OSError, KeyError, TypeError):
            pass
    return None


def of(p):
    """The sharper one, or the picture itself. Everything that shows or uses a picture asks this."""
    e = p and entry(p)
    return os.path.join(KEPT, e['file']) if e and not e['off'] and store.settings()['sharp'] else p


def forget(p):
    """The picture itself is going away, so its sharper ones go too."""
    with one:
        b = dict(book())
        e = b.pop(key(p), None)
        if e:
            store.write_json(BOOK, b)
            clear(e)


def clear(e, but=''):
    """Deletes the sharper ones that nothing uses anymore."""
    for x in (e, e.get('two')):
        if x and x['file'] != but:
            try:
                os.remove(os.path.join(KEPT, x['file']))
            except OSError:   # something still has it open. It's not used anymore
                pass


def turn(p, on=True, kind=''):
    """The switch of one picture. Off keeps the sharper one, so switching it on again takes no time. kind picks between a drawing and a photo, and both stay too."""
    if not p or not os.path.exists(p):
        raise find.Oops("That picture isn't there anymore.")
    with one:
        e = entry(p)
        if not on and not e:
            return
        if e and (not on or kind in ('', e['kind'])):
            e = {**e, 'off': not on}
        elif e and e['two'] and e['two']['kind'] == kind and os.path.exists(os.path.join(KEPT, e['two']['file'])):
            e = {**e, **e['two'], 'off': False, 'two': {k: e[k] for k in PART}}
        else:
            e = None
        if e:
            store.write_json(BOOK, {**book(), key(p): e})
            return
    keep(p, kind)


# ---------- PICTURES AS NUMBERS ----------
def ff(*a, **k):
    return subprocess.run([find.tool('ffmpeg'), '-v', 'error', '-y', *map(str, a)], capture_output=True, creationflags=LOW, timeout=600, **k)


def pams(src, one_=True):
    """Every picture in a file, with how see-through it is, one by one."""
    p = subprocess.Popen([find.tool('ffmpeg'), '-v', 'error', *(['-ignore_loop', '1'] if src.lower().endswith('.gif') else []), '-i', src, '-map', '0:v:0', *(['-frames:v', '1'] if one_ else ['-fps_mode', 'passthrough']), '-pix_fmt', 'rgba', '-c:v', 'pam', '-f', 'image2pipe', '-'],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=LOW)
    try:
        while p.stdout.readline().strip() == b'P7':
            h = {}
            while (l := p.stdout.readline().split()) and l[0] != b'ENDHDR':
                h[l[0]] = l[-1]
            w, y, d = int(h[b'WIDTH']), int(h[b'HEIGHT']), int(h[b'DEPTH'])
            data = p.stdout.read(w * y * d)
            if len(data) != w * y * d or d != 4:
                return
            yield np.frombuffer(data, np.uint8).reshape(y, w, 4)
    finally:
        p.kill()
        p.wait()


def size(p, first=None):
    """How wide and high it is, and how many pictures are in it. A GIF has more than one. It looks at the picture itself, because a photo from a phone can lie on its side."""
    h, w = (look(p) if first is None else first).shape[:2]
    return w, h, len(times(p)) or 1 if p.lower().endswith('.gif') else 1


def times(p):
    """How long every picture in a GIF stays, in hundredths of a second."""
    r = json.loads(find.run([find.tool('ffprobe'), '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'packet=duration_time', '-of', 'json', p], timeout=60) or '{}')
    return [max(2, round(float(x.get('duration_time') or .1) * 100)) for x in r.get('packets', [])]


def look(p):
    """The first picture in a file."""
    try:
        return next(pams(p))
    except StopIteration:
        raise find.Oops("I can't read that picture. Try a PNG or a JPG.") from None


def guess(p, name=''):
    """Is it a drawing, like a logo, or a photo, like a piece of a game or an emote with a real face? A drawing has big spots of exactly one color, and a camera never makes those."""
    if name.lower().endswith(('.jpg', '.jpeg')):
        return 'photo'
    g, on = p[..., :3].astype(np.int16), p[..., 3] > 250   # only the part that you can't see through
    both = on[:, 1:] & on[:, :-1]
    if both.sum() < 200:
        return 'draw'
    return 'draw' if float((np.abs(g[:, 1:] - g[:, :-1]).max(2) == 0)[both].mean()) > .45 else 'photo'


def full(p):
    """The picture to guess by. A GIF can start with nearly nothing, so this takes the one with the most on it."""
    if not p.lower().endswith('.gif'):
        return look(p)
    best, most = None, -1
    for n, x in enumerate(pams(p, False)):
        if (m := int((x[..., 3] > 250).sum())) > most:
            best, most = x, m
        if n > 60:
            break
    return look(p) if best is None else best


def kind_of(p):
    """How it gets made sharper when you don't say it."""
    how = store.settings()['sharpas']
    return how if how in KINDS else guess(full(p), p)


def filled(p, far=24):
    """Gives the see-through part the color of what's next to it. Otherwise its old color, often black, ends up as a dark line around the picture."""
    rgb, on = p[..., :3].astype(np.float32), p[..., 3] > 8
    if on.all() or not on.any():
        return p[..., :3].copy()
    out = np.where(on[..., None], rgb, 0)
    have = on.astype(np.float32)
    for _ in range(far):
        s, n = np.zeros_like(out), np.zeros_like(have)
        for y, x in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            to = (slice(max(0, y), out.shape[0] + min(0, y)), slice(max(0, x), out.shape[1] + min(0, x)))
            at = (slice(max(0, -y), out.shape[0] + min(0, -y)), slice(max(0, -x), out.shape[1] + min(0, -x)))
            s[to] += out[at] * have[at][..., None]
            n[to] += have[at]
        new = (have == 0) & (n > 0)
        if not new.any():
            break
        out[new] = s[new] / n[new][:, None]
        have[new] = 1
    out[have == 0] = rgb[on].mean(0)
    return np.clip(out + .5, 0, 255).astype(np.uint8)


def write(d, name, pics):
    """Pictures of the same size, as PNG files with a number."""
    h, w, c = pics[0].shape
    r = ff('-f', 'rawvideo', '-pix_fmt', 'rgba' if c == 4 else 'rgb24', '-s', f'{w}x{h}', '-r', 1, '-i', '-', '-start_number', 0, '-compression_level', 3, os.path.join(d, name + '%05d.png'), input=b''.join(p.tobytes() for p in pics))
    if r.returncode:
        raise find.Oops("I couldn't save that picture. Is your disk full?")


def read(d, name, w, h):
    """The other way around, with every picture made w wide and h high."""
    r = ff('-framerate', 1, '-start_number', 0, '-i', os.path.join(d, name + '%05d.png'), '-vf', f'scale={w}:{h}:flags=lanczos+accurate_rnd+full_chroma_int', '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-')
    return np.frombuffer(r.stdout, np.uint8)[:len(r.stdout) // (w * h * 3) * (w * h * 3)].reshape(-1, h, w, 3)


# ---------- MAKING IT SHARPER ----------
def program():
    """Is everything there?"""
    return os.path.exists(os.path.join(TOOL, EXE)) and all(os.path.exists(os.path.join(MODELS, n)) for n, *_ in FILES[1:])


def run(a, b, kind, share):
    """The program makes every picture in folder a four times as big, into folder b. share says which part of the whole job this is."""
    if now['stop']:
        raise find.Stopped
    p = subprocess.Popen([os.path.join(TOOL, EXE), '-i', a, '-o', b, '-m', MODELS, '-n', KINDS[kind], '-s', '4', '-f', 'png', '-j', '1:1:2'], cwd=TOOL, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=LOW)
    now['p'], said, line, todo = p, b'', b'', len(os.listdir(a))
    done, last = 0, 0.
    while x := p.stderr.read(1):
        line += x
        if x in b'%\n\r' or len(line) > 400:
            said = (said + line)[-3000:]
            if m := re.search(rb'([\d.]+)%$', line):
                at = min(100., float(m[1]))
                done += at < last   # the next picture
                last = at
                now['part'] = share[0] + share[1] * min(1, (min(done, todo - 1) + at / 100) / todo)
            line = b''
        if now['stop']:
            p.kill()
    p.wait()
    now['p'] = None
    if now['stop']:
        raise find.Stopped
    if p.returncode or len(glob.glob(os.path.join(glob.escape(b), '*.png'))) < todo:
        t = said.decode('utf-8', 'replace')
        print('sharper:', p.returncode, t[-1500:])
        if re.search(r'memory|allocate', t, re.I):
            raise find.Oops("Your graphics card has no room left. Close your game or OBS and try it again.")
        if p.returncode in (3221225781, -1073741515):
            raise find.Oops("Windows misses something that this needs: the Visual C++ Redistributable from Microsoft. A lot of games bring it along.")
        if re.search(r'gpu|vulkan', t, re.I):
            raise find.Oops("This needs a graphics card with Vulkan, and I can't find one that works. Updating the driver of your graphics card can help.")
        raise find.Oops("That didn't work. Try it again, or try it with a smaller picture.")


def bigger(pics, kind, w, h, d, share):
    """The same pictures, w wide and h high. How see-through they are goes through the program too, so the edge gets just as sharp."""
    clear = any((p[..., 3] < 255).any() for p in pics)
    a = os.path.join(d, 'in')
    shutil.rmtree(a, ignore_errors=True)
    os.makedirs(a)
    write(a, 'c', [filled(p) if clear else p[..., :3] for p in pics])
    if clear:
        write(a, 'a', [np.repeat(p[..., 3:], 3, 2) for p in pics])
    ph, pw = pics[0].shape[:2]
    rounds = 1 if max(w / pw, h / ph) <= 4 else 2
    for n in range(rounds):
        b = os.path.join(d, f'out{n}')
        shutil.rmtree(b, ignore_errors=True)
        os.makedirs(b)
        run(a, b, kind, (share[0] + share[1] * n * .15, share[1] * ((.15 if n == 0 else .85) if rounds == 2 else 1)))
        a = b
    c = read(a, 'c', w, h)
    if len(c) != len(pics):
        raise find.Oops("That didn't work. Try it again.")
    if clear:
        al = np.clip((read(a, 'a', w, h).astype(np.float32).mean(3) - 7) * 255 / 241, 0, 255)[..., None]
    out = [np.concatenate([c[i], (al[i] + .5).astype(np.uint8) if clear else np.full((h, w, 1), 255, np.uint8)], 2) for i in range(len(pics))]
    for p, q in zip(pics[:1] + pics[-1:], out[:1] + out[-1:]):
        if far(p, q) > 20:
            print('sharper: it looks like something else', far(p, q))
            raise find.Oops("Your graphics card made something else out of it. Updating its driver can help.")
    return out


def far(p, q):
    """How different two pictures of the same thing are, however big they are."""
    def small(x):
        h, w = x.shape[:2]
        n = 16
        x = x[(np.arange(n * 8) + .5).astype(int) * h // (n * 8)][:, (np.arange(n * 8) + .5).astype(int) * w // (n * 8)].astype(np.float32)
        return (x[..., :3] * (x[..., 3:] / 255)).reshape(n, 8, n, 8, 3).mean((1, 3))
    return float(np.abs(small(p) - small(q)).mean())


def make(src, to, kind='', want=None, aim=1200):
    """The sharper one of a picture, saved as to. want is how many times as big. Without it, it gets at least twice as big, and up to aim if it can. Gives back how big it is and what kind of picture it was."""
    from . import speak
    if not program():
        raise find.Oops('Download the sharpener first. It is under Suite, Sharper pictures.')
    if speak.live():
        raise find.Oops("You're live right now, and this uses your graphics card. Do it when your stream is over.")
    if not door.acquire(blocking=False):
        raise find.Oops("It's still busy with another picture. Wait a moment.")
    d = os.path.join(HOME, f'work-{os.getpid()}')
    try:
        now.update(say='Making it sharper', part=0., stop=False)
        w, h, n = size(src)
        long = max(w, h)
        if w * h > BIG or long * 2 > MOST:
            raise find.Oops(f"That picture is {w} x {h}. It's already big, so there's nothing to win here.")
        if n > 1 and (n > 400 or w * h * n > 40_000_000):
            raise find.Oops("That GIF is too long or too big for this.")
        goal = long * want if want else max(long * 2, min(aim, long * (16 if long < 160 else 4)))
        goal = min(goal, long * 16, 1280 if want and n > 1 else 640 if n > 1 else MOST)
        if goal <= long * 1.2:
            raise find.Oops(f"That one is {w} x {h}. That's big enough already.")
        tw, th = max(1, round(w * goal / long)), max(1, round(h * goal / long))
        os.makedirs(os.path.join(d, 'done'), exist_ok=True)
        many, got, at = max(1, int(60_000_000 / (w * h * 16 * (1 if goal <= long * 4 else 4)))) if n > 1 else 1, [], 0
        kind = kind if kind in KINDS else kind_of(src)
        for p in pams(src, n == 1):
            got.append(p)
            if len(got) == many:
                at = _some(got, kind, tw, th, d, at, n)
                got = []
        if got:
            at = _some(got, kind, tw, th, d, at, n)
        if not at:
            raise find.Oops("I can't read that picture. Try a PNG or a JPG.")
        os.makedirs(os.path.dirname(to), exist_ok=True)
        tmp = f'{to}.new{os.path.splitext(to)[1]}'
        if n > 1:
            gif(os.path.join(d, 'done'), at, times(src), tmp)
        else:
            shutil.move(os.path.join(d, 'done', '00000.png'), tmp)
        store.put(tmp, to)
        return {'w': tw, 'h': th, 'was': [w, h], 'kind': kind}
    finally:
        now.update(say='', part=0., p=None)
        shutil.rmtree(d, ignore_errors=True)
        door.release()


def _some(pics, kind, w, h, d, at, n):
    out = bigger(pics, kind, w, h, d, (at / n, len(pics) / n))
    clear = any((p[..., 3] < 255).any() for p in out)
    q = os.path.join(d, 'part')
    shutil.rmtree(q, ignore_errors=True)
    os.makedirs(q)
    write(q, '', [p if clear or n > 1 else p[..., :3] for p in out])
    for i in range(len(out)):
        store.put(os.path.join(q, f'{i:05d}.png'), os.path.join(d, 'done', f'{at + i:05d}.png'))
    return at + len(out)


def gif(d, n, long, to):
    """The pictures as a GIF again, and every one stays just as long as it did."""
    long = (long + [long[-1] if long else 10] * n)[:n]
    with open(os.path.join(d, 'all.txt'), 'w', encoding='utf-8') as f:
        f.write('ffconcat version 1.0\n')
        for i in range(n):
            f.write(f'file {i:05d}.png\noption framerate 100\nduration {long[i] / 100:.2f}\n')
    r = ff('-f', 'concat', '-safe', 0, '-i', os.path.join(d, 'all.txt'), '-fps_mode', 'passthrough', '-filter_complex', '[0:v]split[a][b];[a]palettegen=reserve_transparent=1:stats_mode=diff[p];[b][p]paletteuse=dither=sierra2_4a:alpha_threshold=128', '-final_delay', long[-1], '-loop', 0, to)
    if r.returncode:
        print('sharper:', r.stderr.decode('utf-8', 'replace')[-800:])
        raise find.Oops("I couldn't save that GIF.")


def keep(p, kind=''):
    """Makes the sharper one of an emote or a logo. From now on that one gets used, everywhere."""
    s = os.stat(p)
    name = hashlib.sha1(f'{key(p)}|{s.st_size}|{s.st_mtime_ns}|{kind}|{time.time()}'.encode()).hexdigest()[:16] + ('.gif' if p.lower().endswith('.gif') and size(p)[2] > 1 else '.png')
    r = make(p, os.path.join(KEPT, name), kind)
    new = {'file': name, 'w': r['w'], 'h': r['h'], 'kind': r['kind']}
    with one:
        old, two = book().get(key(p)), None
        if old and entry(p) and old['kind'] != new['kind']:   # the other way stays, for when you like that one more
            two = {k: old[k] for k in PART}
        store.write_json(BOOK, {**book(), key(p): {**new, 'was': [s.st_size, int(s.st_mtime)], 'off': False, 'two': two}})
        if old:
            clear(old, two['file'] if two else '')


# ---------- GETTING THE PROGRAM ----------
def parts_():
    return [(url, os.path.join(TOOL if n.endswith('.zip') else MODELS, n), size_, sha) for n, url, size_, sha in FILES]


def get():
    from . import speak
    with one:
        if job['on']:
            raise find.Oops("It's already busy with that.")
        if speak.live():
            raise find.Oops("You're live right now, and a download can make your stream lag. Do this when your stream is over.")
        if shutil.disk_usage(store.DATA).free < 1e9:
            raise find.Oops('Your disk is almost full. Make some room first.')
        job.update(on=True, say='Downloading', got=0, of=sum(f[2] for f in FILES), err='', stop=False)

    def go():
        try:
            for url, to, n, sha in parts_():
                speak.fetch(url, to, n, sha, job)
            with zipfile.ZipFile(os.path.join(TOOL, 'program.zip')) as z:
                for i in z.infolist():
                    name = os.path.basename(i.filename)
                    if name == EXE or name == 'LICENSE' or re.fullmatch(r'vcomp\d+\.dll', name):   # only what it needs, and nothing outside of the folder
                        with z.open(i) as a, open(os.path.join(TOOL, name), 'wb') as b:
                            shutil.copyfileobj(a, b)
            if not program():
                raise find.Oops("Something is missing in the download. Press the button again.")
            job.update(say='done')
        except find.Stopped:
            job.update(say='', err='')
        except find.Oops as e:
            job.update(say='', err=str(e))
        except Exception as e:
            log(e)
            job.update(say='', err='Something went wrong. Press the button again.')
        finally:
            job['on'] = False
    threading.Thread(target=go, daemon=True).start()


def drop():
    """Takes the program and its models off the disk. The pictures that you made stay."""
    if job['on'] or now['say']:
        raise find.Oops("It's still busy. Wait a moment.")
    for d in (TOOL, MODELS):
        shutil.rmtree(d, ignore_errors=True)
    if program():
        raise find.Oops("Windows still has it open. Try it again in a moment.")


# ---------- FOR THE PAGE ----------
def state():
    s = store.settings()
    return {'ready': program(), 'on': s['sharp'], 'as': s['sharpas'], 'size': sum(f[2] for f in FILES), 'job': {k: job[k] for k in ('on', 'say', 'got', 'of', 'err')}, 'busy': now['say'], 'part': round(now['part'], 3)}


def named(n):
    """The picture itself behind a name from your emotes, your rewards or a game."""
    from . import faces, rewards, thumbs
    n = str(n)
    if n.startswith('game:'):
        return thumbs.logo(n[5:], plain=True)[0]
    return rewards.path(n, plain=True) if n.startswith('rw:') else faces.path(n, plain=True)


_looked = {}


def about(n):
    """What the page shows about an emote or a logo."""
    p = named(n)
    if not p or not p.lower().endswith(SEES):
        return {'no': 1}
    s, e = os.stat(p), entry(p)
    k = (key(p), s.st_size, s.st_mtime_ns, store.settings()['sharpas'])
    if k not in _looked:
        h, w = look(p).shape[:2]
        _looked[k] = [w, h], kind_of(p)
    was, kind = _looked[k]
    return {'all': store.settings()['sharp'], 'was': was, 'made': bool(e), 'on': bool(e and not e['off']), 'w': e['w'] if e else was[0], 'h': e['h'] if e else was[1], 'kind': e['kind'] if e else kind}


def every():
    """All your emotes, the pictures of your rewards and your logos, for the list with the switches. Big ones don't need this, so they're not in it."""
    from . import faces, rewards, thumbs
    try:
        logos = sorted({re.sub(r'-(mine|logo|cover)\.png$', '', f) for f in os.listdir(thumbs.LOGOS) if re.search(r'-(mine|logo|cover)\.png$', f)})
    except OSError:
        logos = []
    names = [*faces.own(), *faces.names(), *rewards.pictures(), *('game:' + g for g in logos)]

    def go(n):
        try:
            a = about(n)
            return None if a.get('no') or not a['made'] and max(a['was']) >= 1000 else {'n': n, **a}
        except (find.Oops, OSError):
            return None
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        return [a for a in pool.map(go, names[:400]) if a]


def trying(i, end=''):
    if not re.fullmatch(r'[0-9a-f]{12}', str(i)):
        raise ValueError(i)
    got = glob.glob(os.path.join(glob.escape(NEW), f'{i}{end}.*'))
    return got[0] if got else None


def add(p, name=''):
    """A picture to try out."""
    end = os.path.splitext(name or p)[1].lower()
    if end not in SEES:
        raise find.Oops(f"{os.path.basename(name or p)} isn't a picture that I can use. PNG, JPG, WEBP, GIF and BMP work.")
    os.makedirs(NEW, exist_ok=True)
    for q in glob.glob(os.path.join(glob.escape(NEW), '*')):   # from another day
        try:
            if time.time() - os.path.getmtime(q) > 2 * 86400:
                os.remove(q)
        except OSError:
            pass
    i = os.urandom(6).hex()
    to = os.path.join(NEW, i + '-was' + end)
    shutil.copyfile(p, to)
    os.utime(to)
    try:
        p = look(to)
        w, h, n = size(to, p)
        return {'id': i, 'name': os.path.splitext(os.path.basename(name or p))[0][:80], 'w': w, 'h': h, 'n': n, 'kind': kind_of(to), 'src': '/sharp/' + os.path.basename(to)}
    except find.Oops:
        os.remove(to)
        raise


def do(b):
    from . import faces, files
    what = b.get('do')
    if what in (None, 'state'):
        return state()
    if what == 'get':
        get()
        return state()
    if what == 'stop':
        job['stop'] = True
        return state()
    if what == 'quit':   # the picture it's busy with
        now['stop'] = True
        return state()
    if what == 'drop':
        drop()
        return state()
    if what == 'about':
        return about(b['n'])
    if what == 'list':
        return {'list': every()}
    if what == 'set':   # the switches for all of it
        new = b['new']
        store.save_settings(**({'sharp': bool(new['sharp'])} if 'sharp' in new else {}), **({'sharpas': new['sharpas'] if new['sharpas'] in KINDS else ''} if 'sharpas' in new else {}))
        return state()
    if what == 'name':
        turn(named(b['n']), not b.get('back'), b.get('kind') if b.get('kind') in KINDS else '')
        return about(b['n'])
    if what == 'pick':
        got, bad = [], []
        for p in files.pick('files', 'Which pictures?') or []:
            if p:
                try:
                    got.append(add(p))
                except find.Oops as e:
                    bad.append(str(e))
        return {'got': got, 'bad': bad}
    if what == 'make':
        p = trying(b['id'], '-was')
        if not p:
            raise find.Oops('That one is gone. Add the picture again.')
        old = trying(b['id'], '-new')
        to = os.path.join(NEW, b['id'] + '-new' + ('.gif' if p.endswith('.gif') and size(p)[2] > 1 else '.png'))
        r = make(p, to, b.get('kind', ''), min(16, max(2, float(b.get('x') or 4))))
        if old and os.path.normcase(old) != os.path.normcase(to):
            os.remove(old)
        return {**r, 'src': f'/sharp/{os.path.basename(to)}?v={os.stat(to).st_mtime_ns}', 'bytes': os.path.getsize(to)}
    if what in ('save', 'emote'):
        p = trying(b['id'], '-new')
        if not p:
            raise find.Oops('Make it sharper first.')
        name = files.good_name(b.get('name') or 'Picture', 'Picture')
        if what == 'emote':
            with open(p, 'rb') as f:
                return {'n': faces.add_own(name + os.path.splitext(p)[1], f.read())}
        top = files.ready()
        files.fits(os.path.getsize(p), top)
        to, n = os.path.join(top, name + ' sharper' + os.path.splitext(p)[1]), 1
        while os.path.exists(to):
            n += 1
            to = os.path.join(top, f'{name} sharper {n}{os.path.splitext(p)[1]}')
        shutil.copyfile(p, to)
        return {'saved': os.path.basename(to), 'path': to}
    if what == 'show':
        p = os.path.normpath(str(b['path']))
        if os.path.normcase(os.path.dirname(p)) != os.path.normcase(os.path.normpath(files.folder())) or not os.path.exists(p):
            raise find.Oops("That file isn't there anymore.")
        subprocess.Popen(f'explorer /select,"{p}"')
        return {}
    raise ValueError(what)
