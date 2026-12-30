"""Getting files in and out in one piece.

Coming in: a file that you drop on DungeonClips arrives in pieces, and every piece has its own check number. A piece that's wrong gets sent again. Your own
file never changes and never moves. Going out: a finished video is written next to where it has to go under a .part name, gets read back from the disk,
and only gets its real name when it's exactly the same. So a half file never looks like a good one.
"""
import ctypes, errno, hashlib, json, mmap, os, re, shutil, subprocess, sys, threading, time
from . import store
from .find import QUIET, Oops, tool

BIT = 8 << 20                        # how big a piece is
MOST = 8_000_000_000                 # the biggest file that goes on a timeline
coming, door, window = {}, threading.Lock(), threading.Lock()


# ---------- WHERE YOUR VIDEOS GO ----------
def home():
    return os.path.join(os.path.expanduser('~'), 'Downloads', 'DungeonClips') if store.DATA == store.HERE else os.path.join(store.DATA, 'Downloads')


def folder():
    return store.settings().get('folder') or home()


def state():
    p = folder()
    return {'path': p, 'own': bool(store.settings().get('folder')), 'name': os.path.basename(p.rstrip('\\/')) or p}


def ready(top=None):
    """The folder where videos go, or it says why that doesn't work. This runs before a video gets made, so you don't wait for nothing."""
    top = top or folder()
    try:
        os.makedirs(top, exist_ok=True)
        test = os.path.join(top, f'~clipline{threading.get_ident()}')
        with open(test, 'wb'):
            pass
        os.remove(test)
    except OSError as e:
        if e.errno == errno.ENOSPC:
            raise Oops(f'The disk of your save folder is full: {top}')
        raise Oops(f"I can't save in {top} right now. Is that drive plugged in? You can pick another folder in Settings.")
    return top


def good_name(title, or_='Stream clip'):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', title)[:80].strip(' .') or or_
    return 'Clip ' + name if re.fullmatch(r'(con|prn|aux|nul|com\d|lpt\d)', name.split('.')[0], re.I) else name   # names that Windows keeps for itself


# ---------- GOING OUT ----------
def number(path, straight=False):
    """The check number of a file. straight reads it from the disk itself, and not from what Windows still remembers of it."""
    h, f = hashlib.sha256(), None
    if straight and os.name == 'nt':
        import msvcrt
        k = ctypes.WinDLL('kernel32', use_last_error=True)
        k.CreateFileW.restype, k.CreateFileW.argtypes = ctypes.c_void_p, [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
        got = k.CreateFileW(path, 0x80000000, 7, None, 3, 0x28000000, None)   # reading, and skip the memory of Windows
        if got and got != ctypes.c_void_p(-1).value:
            f = open(msvcrt.open_osfhandle(got, os.O_RDONLY), 'rb', buffering=0)
    f = f or open(path, 'rb', buffering=0)
    with f, mmap.mmap(-1, BIT) as page:   # this kind of memory starts at a round address, and reading straight from the disk needs that
        view = memoryview(page)
        try:
            while n := f.readinto(view):
                h.update(view[:n])
        finally:
            view.release()
    return h.hexdigest()


def fits(size, top):
    if shutil.disk_usage(top).free < size + 100e6:
        raise Oops(f'There is not enough room in {top}. This needs {size / 1e9:.1f} GB.')
    if size >= 1 << 32 and os.name == 'nt':
        kind = ctypes.create_unicode_buffer(32)
        root = os.path.splitdrive(os.path.abspath(top))[0] + '\\'
        if ctypes.windll.kernel32.GetVolumeInformationW(root, None, 0, None, None, None, kind, 32) and kind.value in ('FAT', 'FAT32'):
            raise Oops(f"The drive {root} can't hold files over 4 GB, and this one is {size / 1e9:.1f} GB. Pick another folder.")


def carry(src, out, move=False, over=False, tell=None):
    """Copies or moves a file, and checks it. Without over it never writes over a file that's already there."""
    top, name = os.path.split(os.path.abspath(out))
    was = os.stat(src)
    done = os.replace if over else os.rename   # on Windows a rename stops when the name is taken
    if move and was.st_dev == os.stat(top).st_dev:
        done(src, out)   # on the same disk only the name changes, so nothing can go wrong with what's in it
        return out
    fits(was.st_size, top)
    part, h, n = os.path.join(top, name + '.part'), hashlib.sha256(), 0
    try:
        for tries in range(2):
            h, n = hashlib.sha256(), 0
            with open(src, 'rb', buffering=0) as a, open(part, 'wb', buffering=0) as b:
                while data := a.read(BIT):
                    h.update(data)
                    if b.write(data) != len(data):
                        raise OSError(errno.ENOSPC, 'Not everything fit', part)
                    n += len(data)
                    if tell:
                        tell(n / max(1, was.st_size) * .8)
                os.fsync(b.fileno())
            now = os.stat(src)
            if (now.st_size, now.st_mtime_ns) != (was.st_size, was.st_mtime_ns) or n != was.st_size:
                raise Oops('That file changed while it was being copied. Try it again.')
            if number(part, True) == h.hexdigest():
                break
            if tries:
                raise Oops(f'The copy in {top} came out different two times, so I threw it away. That drive may be going bad. Pick another folder.')
        done(part, out)
    finally:
        if os.path.exists(part):
            os.remove(part)
    if move:
        try:
            os.remove(src)   # only now, because the copy is good
        except OSError:
            pass
    return out


def save(src, title, to='', move=False, tell=None, end='.mp4'):
    """Puts a finished video in your save folder, or exactly where you picked with Save as. Gives back where it is, and what to say when that's not where you wanted it."""
    note = ''
    for last in (False, True):
        try:
            if to and not last:
                ready(os.path.dirname(to))
                return carry(src, to, move, True, tell), ''
            top = ready(home() if last else None)
            n = 1
            while True:
                out = os.path.join(top, title + ('' if n == 1 else f' ({n})') + end)
                n += 1
                if not os.path.exists(out):
                    try:
                        return carry(src, out, move, False, tell), note
                    except FileExistsError:   # something else took that name just now
                        pass
        except (Oops, OSError) as e:   # the drive is gone or full. The video is made, so it goes in Downloads instead of getting lost
            if last or not to and os.path.normcase(folder()) == os.path.normcase(home()):
                raise e if isinstance(e, Oops) else Oops("The video is made, but I couldn't save it. " + ('The disk is full.' if e.errno == errno.ENOSPC else 'Is the disk full, or is another program holding that file?'))
            note = f'Saving where you wanted didn\'t work, so the video is in Downloads, in the DungeonClips folder. {e if isinstance(e, Oops) else ""}'.strip()


# ---------- WINDOWS' OWN WINDOWS ----------
def pick(kind, title, start='', name='', where=None):
    """Lets you pick a folder, a file, or where to save something. Gives back nothing when you press Cancel."""
    if (test := os.environ.get('CLIPLINE_PICK')) is not None:
        if test.startswith('@'):   # a file with the answer in it, so a test can change it
            with open(test[1:], encoding='utf-8') as f:
                test = f.read().strip()
        return test.split('|') if kind == 'files' else test.replace('*', name)
    if not window.acquire(blocking=False):
        raise Oops('There is already a window open where you pick a file or a folder. Look for it on your taskbar.')
    try:
        exe = os.path.join(os.path.dirname(sys.executable), 'python.exe')
        p = subprocess.Popen([exe if os.path.exists(exe) else sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pick.py'), json.dumps({'kind': kind, 'title': title, 'start': start, 'name': name, 'at': where, 'hide': bool(store.settings().get('hide'))})],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=QUIET)   # it closes by itself when DungeonClips closes, because then stdin ends
        out = p.stdout.read()
        err = p.stderr.read()
        p.stdin.close()
        if p.wait():
            print('pick:', err.decode('utf-8', 'replace')[-600:])
            raise Oops("Windows didn't open the window to pick in. Try it again.")
        got = json.loads(out)
        return [os.path.normpath(x) for x in got] if isinstance(got, list) else os.path.normpath(got) if got else ''
    finally:
        window.release()


def inside(p):
    """Is it in one of the folders that DungeonClips itself needs?"""
    p = os.path.normcase(os.path.abspath(p)) + os.sep
    return any(p.startswith(os.path.normcase(os.path.abspath(x)) + os.sep) for x in (store.CLIPS, store.SAVES, os.path.join(store.HERE, 'parts'), os.path.join(store.HERE, 'engine')))


def save_as(title, where=None, end='.mp4'):
    """Asks where a video has to go. It can't land on one of your recordings."""
    s = store.settings()
    start = next((p for p in (s.get('lastas'), folder()) if p and os.path.isdir(p)), os.path.expanduser('~'))
    to = pick('save', 'Save the video as' if end == '.mp4' else 'Save the sound as', start, title + end, where)
    if not to:
        return ''
    if not to.lower().endswith(end):
        to += end
    for v in store.vods():
        if os.path.normcase(os.path.abspath(v['src'])) == os.path.normcase(to):
            raise Oops("That's your recording itself, so I won't save over it. Pick another name.")
    if inside(to):
        raise Oops('That folder is where DungeonClips keeps its own files. Pick another one.')
    ready(os.path.dirname(to))
    store.save_settings(lastas=os.path.dirname(to))
    return to


# ---------- COMING IN ----------
def begin(b):
    """A file is on its way. Gives back its number, and how big the pieces have to be."""
    name, size = os.path.basename(str(b['name']))[:200], int(b['size'])
    if re.search(r'\.(crdownload|part|partial|tmp|download|opdownload)$', name, re.I):
        raise Oops(f"{name} isn't done downloading yet. Wait until it's finished and drop it again.")
    if size <= 0:
        raise Oops(f'{name} is empty.')
    if size > MOST:
        raise Oops(f'{name} is too big for the timeline. Open it in the Archive or in Import, then DungeonClips uses it right where it is.')
    os.makedirs(store.SAVES, exist_ok=True)
    fits(size * 1.2, store.SAVES)
    with door:
        for k, x in list(coming.items()):   # ones that never got finished
            if time.time() - x['t'] > 1800 and not x['busy']:
                forget(k)
        i = os.urandom(8).hex()
        coming[i] = {'name': name, 'size': size, 'as': str(b.get('as') or ''), 'game': str(b.get('game') or ''), 'at': 0, 't': time.time(), 'busy': False, 'off': False, 'lock': threading.Lock(), 'tmp': os.path.join(store.SAVES, f'~in-{i}'), 'now': None}
    return {'id': i, 'bit': BIT}


def forget(i):
    x = coming.pop(i, None)
    if x:
        x['off'] = True
        try:
            os.remove(x['tmp'])
        except OSError:
            pass


def piece(i, at, sum_, data):
    """Writes one piece, if it's the next one and it came through right. at is how much is there now, so the page knows where to go on."""
    x = coming.get(i)
    if not x or x['busy']:
        raise Oops("That file didn't come through. Try it again.")
    with x['lock']:
        x['t'] = time.time()
        if at != x['at'] or hashlib.sha256(data).hexdigest() != sum_ or at + len(data) > x['size']:
            return {'at': x['at'], 'bad': 1}
        with open(x['tmp'], 'r+b' if at else 'wb') as f:
            f.seek(at)
            f.write(data)
            f.truncate()
            if at + len(data) == x['size']:
                f.flush()
                os.fsync(f.fileno())
        x['at'] += len(data)
        return {'at': x['at']}


def finish(i, put, log):
    """Everything is there. Checking it and getting it ready can take a while, so that goes on by itself. put(x, tell) does the work and gives back what the page gets."""
    x = coming.get(i)
    if not x or x['at'] != x['size'] or os.path.getsize(x['tmp']) != x['size']:
        forget(i)
        raise Oops("That file didn't come through. Try it again.")
    if x['busy']:
        return
    x.update(busy=True, now={'say': 'Checking it', 'part': 0})

    def work():
        try:
            out = put(x, lambda say, part: x.update(now={'say': say, 'part': round(part, 3)}))
        except Oops as e:
            out = {'e': str(e)}
        except (OSError, subprocess.SubprocessError, ValueError) as e:
            log(e)
            out = {'e': "I couldn't save that file. " + ('Your disk is full.' if isinstance(e, OSError) and e.errno == errno.ENOSPC else 'Try it again.')}
        except Exception as e:
            log(e)
            out = {'e': 'Something broke while getting that file ready. Try it again.'}
        x.update(now=out, t=time.time(), busy=False, done=True)
        try:
            os.remove(x['tmp'])
        except OSError:
            pass
    threading.Thread(target=work, daemon=True).start()


def look(i):
    """How far it is. Once it's done, this gives the answer one time."""
    x = coming.get(i)
    if not x:
        raise Oops("That file didn't come through. Try it again.")
    if x.get('done'):
        coming.pop(i, None)
        if 'e' in x['now']:
            raise Oops(x['now']['e'])
    return x['now'] or {'say': 'Copying it', 'part': 0}


def tidy():
    """Leftovers of files that never got finished, from a time before this one."""
    try:
        for f in os.scandir(store.SAVES):
            if f.name.startswith(('~in-', '~bring')) and f.is_file():
                os.remove(f.path)
    except OSError:
        pass


def broken(p, kind):
    """Why a file that came through fine can't be used: it was already broken, or not finished, before you dropped it. Empty is good."""
    r = subprocess.run([tool('ffmpeg'), '-v', 'error', '-err_detect', 'explode', '-i', p, *(('-map', '0:a:0', '-t', '600') if kind == 'a' else ('-map', '0:v:0', '-frames:v', '1')), '-f', 'null', '-'], capture_output=True, creationflags=QUIET, timeout=120)
    return (r.stderr or b'').decode('utf-8', 'replace').strip()[:300] or ('no picture or sound' if r.returncode else '')


def whereis(name, size, when):
    """You dropped a whole recording on Import or the Archive. The page can't see where it came from, so this looks for that exact file in the usual places. Then it's used right where it is, without copying 20 GB."""
    size, when, h = int(size), float(when), os.path.expanduser('~')
    name = os.path.basename(str(name))
    tops = [os.path.join(h, x) for x in ('Videos', 'Downloads', 'Desktop', 'Documents')] + [os.path.dirname(v['src']) for v in store.vods() if re.match(r'[a-zA-Z]:[\\/]', v['src'])] + [folder()]
    if os.name == 'nt':
        tops += [f'{d}:\\' for d in 'DEFGHIJKLMNOPQRSTUVWXYZ' if os.path.exists(f'{d}:\\')]
    end, seen, todo = time.time() + 4, set(), [(t, 0) for t in dict.fromkeys(tops)]
    while todo and time.time() < end:   # the shallow folders first
        d, deep = todo.pop(0)
        if os.path.normcase(d) in seen:
            continue
        seen.add(os.path.normcase(d))
        try:
            for f in os.scandir(d):
                if f.is_dir(follow_symlinks=False):
                    if deep < 4 and not f.name.startswith(('.', '$')) and f.name.lower() not in ('node_modules', 'windows', 'appdata', 'steamapps', 'site-packages'):
                        todo.append((f.path, deep + 1))
                elif f.name.lower() == name.lower() and (s := f.stat()).st_size == size and abs(s.st_mtime - when) < 2.5:
                    return f.path
        except OSError:
            pass
    return ''
