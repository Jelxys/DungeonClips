"""Gets new versions from the internet, for a version of DungeonClips that has an address for them: "updates" in parts/start.json, like "somebody/their-repo".

That's a public repo on GitHub with the program in it. When the number in its app.py is higher than the one here, the program comes in as one zip.
It gets tried out in a folder of its own first. Then the files here get replaced, and update.py sees that and puts them to work while the window stays open.
The parts that were here are kept in saves, because somebody may have changed them, and they go back if the new version doesn't start after all.
Without an address, nothing in here does anything. Nothing about you or your PC gets sent.
"""
import io, os, re, shutil, threading, time, urllib.error, urllib.request, zipfile
from . import speak, store, update

REPO = store.UPDATES
RAW = os.environ.get('CLIPLINE_RAW', 'https://raw.githubusercontent.com')
ZIPS = os.environ.get('CLIPLINE_ZIPS', 'https://codeload.github.com')
FIRST, EVERY = float(os.environ.get('CLIPLINE_FETCH_AFTER', 40)), 3 * 3600   # seconds
MOST = 60_000_000   # bytes, for the zip and for everything in it
OURS = re.compile(r'parts/[\w .-]+\.(py|html|js|jpg|png|json)|tools/[\w .-]+\.(py|js|cs|jpg)|[\w .-]+\.(pyw|md|txt|html|ico)|LICENSE')   # never your own folders, the engine or anything deeper
LAST = ('parts/app.py', 'parts/page.html')    # these have the number, so update.py waits until the rest is there
BAD = os.path.join(store.SAVES, 'update that failed.txt')
now = {'say': '', 'to': 0, 'at': 0}           # say: same, coming, setup, bad or off
_one, _in = threading.Lock(), {'keep': None}  # keep is the folder with the parts from before


class Setup(Exception):
    """The new version needs more than its own files, like a newer speech program."""


def read(url, most):
    with urllib.request.urlopen(url, timeout=30) as r:
        if not r.geturl().startswith((RAW + '/', ZIPS + '/')):
            raise ValueError('That came from another address')
        b = r.read(most + 1)
    if len(b) > most:
        raise ValueError('That is too big to be an update')
    return b


def same(a, b):
    with open(a, encoding='utf-8') as x, open(b, encoding='utf-8') as y:
        return x.read().split() == y.read().split()


def failed():
    try:
        with open(BAD, encoding='utf-8') as f:
            return int(f.read())
    except (OSError, ValueError):
        return 0


def unpack(data, to):
    """Only the files of the program, out of the one folder that GitHub puts around it."""
    names, size = [], 0
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for i in z.infolist():
            n = i.filename.partition('/')[2]
            if i.is_dir() or not OURS.fullmatch(n):
                continue
            size += i.file_size
            if size > MOST:
                raise ValueError('That is too big to be an update')
            p = os.path.join(to, *n.split('/'))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with z.open(i) as a, open(p, 'wb') as b:
                shutil.copyfileobj(a, b)
            names.append(n)
    return names


def put(top, names, to):
    """The two files with the number go last. Every file goes in at once, so nothing can read half of one."""
    for n in sorted(names, key=lambda n: n in LAST):
        p = os.path.join(to, *n.split('/'))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        shutil.copyfile(os.path.join(top, *n.split('/')), p + '.new')
        os.replace(p + '.new', p)


def back(keep):
    put(keep, ['parts/' + n for n in os.listdir(os.path.join(keep, 'parts'))] + [os.path.basename(update.PROGRAM)], store.HERE)


def look(version):
    """Is there a new one? Then it goes in the folder. Says what it did in now."""
    with _one:
        have = max(version, update.in_folder())
        m = re.search(r'(?m)^VERSION = (\d+)', read(f'{RAW}/{REPO}/main/parts/app.py', 5_000_000).decode('utf-8'))
        to = int(m[1]) if m else 0
        now.update(at=time.time(), to=to)
        if to <= have:
            now['say'] = 'coming' if have > version else 'same'
            return
        if to == failed():
            now['say'] = 'bad'
            return
        new = os.path.join(store.SAVES, 'new version')   # only this uses it, and it's gone again after
        shutil.rmtree(new, ignore_errors=True)
        try:
            names = unpack(read(f'{ZIPS}/{REPO}/zip/refs/heads/main', MOST), new)
            pyw = os.path.basename(update.PROGRAM)
            if pyw not in names or update.in_folder(os.path.join(new, 'parts')) != to:
                raise ValueError('The new version is not complete')   # it was pushed right now, so the next look gets it
            if not same(os.path.join(new, 'requirements.txt'), os.path.join(store.HERE, 'requirements.txt')):
                raise Setup
            try:
                fine = update.works(new, dict(os.environ, CLIPLINE_DATA=os.path.join(new, 'try')))
            except (SyntaxError, ValueError, update.subprocess.SubprocessError):
                fine = False
            if not fine:
                fail(to)
                return
            keep = os.path.join(store.SAVES, 'parts before ' + time.strftime('%Y-%m-%d %H.%M.%S'))
            shutil.copytree(update.PARTS, os.path.join(keep, 'parts'), ignore=lambda d, names: [n for n in names if not os.path.isfile(os.path.join(d, n))])
            shutil.copyfile(update.PROGRAM, os.path.join(keep, pyw))
            try:
                put(new, names, store.HERE)
            except OSError:
                back(keep)
                raise
            _in['keep'] = keep
            now['say'] = 'coming'
        except Setup:
            now['say'] = 'setup'
        finally:
            shutil.rmtree(new, ignore_errors=True)


def fail(to):
    with open(BAD, 'w', encoding='utf-8') as f:
        f.write(str(to))
    now.update(say='bad', to=to)


def newer(version, log):
    """Runs the whole time."""
    at = time.time() + FIRST
    while True:
        time.sleep(2)
        try:
            if _in['keep'] and update.new['bad']:   # it worked in its own folder, and still it didn't start
                with _one:
                    keep, _in['keep'] = _in['keep'], None
                    fail(now['to'])
                    back(keep)
                    update.new['bad'] = None
            if time.time() < at:
                continue
            at = time.time() + EVERY
            if store.settings()['fetch']:
                if speak.live():
                    at = time.time() + 600
                else:
                    look(version)
        except (OSError, ValueError, zipfile.BadZipFile) as e:   # no internet, or it's being pushed right now
            now.update(say='off', at=time.time())
            if not isinstance(e, urllib.error.URLError):
                log(e)


def state():
    return {'repo': REPO, **now} if REPO else None


def do(b, version):
    """The button in Settings."""
    try:
        look(version)
    except (OSError, ValueError, zipfile.BadZipFile):
        now.update(say='off', at=time.time())
    return state()
