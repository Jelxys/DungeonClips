"""Puts a new version to work while the window stays open.

When there are new files in this folder, DungeonClips sees the new number in app.py and tries them out. Then the new version starts next to the
old one, and the old one only stops when the new one answers. If the new one doesn't start, the old one just goes on.
Nothing gets downloaded here. It only looks at the files that are in this folder already. fetch.py can put them there.
"""
import contextlib, ctypes, filecmp, glob, json, os, re, shutil, subprocess, sys, threading, time, urllib.request
from . import store

PARTS = os.path.join(store.HERE, 'parts')
PROGRAM = os.path.join(store.HERE, 'DungeonClips.pyw')
NEXT = 5            # seconds that the files have to stay the same, so it never starts with half of them
ALWAYS = {'serve_forever', 'worker', 'watcher', 'look', 'newer', 'swap', 'measure', 'keep_all', 'listen', 'hear', 'player', 'keep', 'first', '<lambda>', 'process_request_thread', 'recv_events', 'keepalive'}   # these run the whole time, or start over by themselves
new = {'to': 0, 'fine': False, 'bad': None}   # the version in the folder, if it works, and the files that didn't
leaving = threading.Event()                   # on while the new version takes over
_asks, _door = [0], threading.Lock()


# ---------- IS THERE A NEW ONE? ----------
def in_folder(parts=PARTS):
    """The version of the files, or 0 when app.py and page.html don't have the same number yet."""
    n = []
    for name, mark in (('app.py', r'(?m)^VERSION = (\d+)'), ('page.html', r'(?:const MINE = |S\.version !== )(\d+)')):
        with open(os.path.join(parts, name), encoding='utf-8') as f:
            m = re.search(mark, f.read())
        n.append(int(m[1]) if m else 0)
    return n[0] if n[0] == n[1] else 0


def files():
    return [(p, os.stat(p).st_mtime_ns, os.stat(p).st_size) for p in sorted([PROGRAM, *glob.glob(os.path.join(PARTS, '*.py')), *glob.glob(os.path.join(PARTS, '*.html')), *glob.glob(os.path.join(PARTS, '*.js'))])]


def works(here=store.HERE, env=None):
    """Reads every file and starts the new version for a moment without letting it do anything."""
    for p in glob.glob(os.path.join(glob.escape(here), 'parts', '*.py')):
        with open(p, encoding='utf-8') as f:
            compile(f.read(), p, 'exec')
    return subprocess.run([sys.executable, os.path.join(here, os.path.basename(PROGRAM)), '--check'], cwd=here, env=env, timeout=90, creationflags=0x08000000).returncode == 0


def keep_settings(version):
    """A copy of all your settings from right before this version, in saves/before 1235 for example. An update never changes them, and this is there in case something goes wrong anyway.
    It happens one time for each version. fetch.py tries a new version in saves/new version before it replaces anything, so then the papers in the folder are still the old ones, and those get kept too."""
    trying = os.path.basename(store.HERE) == 'new version' and os.path.basename(os.path.dirname(store.HERE)) == 'saves'
    saves = os.path.dirname(store.HERE) if trying else store.SAVES
    to = os.path.join(saves, f'before {version}')
    if os.path.exists(to) or not os.path.exists(os.path.join(saves, 'settings.json')):   # it's there already, or there's nothing to keep yet
        return
    try:
        shutil.rmtree(to + '.new', ignore_errors=True)
        os.makedirs(to + '.new')
        for p in glob.glob(os.path.join(glob.escape(saves), '*.json')):
            shutil.copy2(p, to + '.new')
        for p in glob.glob(os.path.join(glob.escape(store.HERE), '*.md')) if trying else ():   # somebody's AI can have written in these
            old = os.path.join(os.path.dirname(saves), os.path.basename(p))
            if os.path.exists(old) and not filecmp.cmp(p, old, shallow=False):
                shutil.copy2(old, to + '.new')
        os.replace(to + '.new', to)
    except OSError:   # a full disk is no reason not to start
        pass


def look(version, log):
    was, since = None, 0
    while True:
        time.sleep(2)
        if leaving.is_set():
            continue
        try:
            to = in_folder()
            if to == version:
                new.update(to=0, fine=False)
                was = None
                continue
            now = files()
            if now != was or not to:
                was, since = now, time.time()
                new.update(to=to, fine=False)
            elif not new['fine'] and now != new['bad'] and time.time() - since >= NEXT:
                try:
                    fine = works()
                except (SyntaxError, ValueError, subprocess.SubprocessError) as e:
                    log(e)
                    fine = False
                if files() == now:
                    new.update(fine=fine, bad=None if fine else now)
        except OSError:   # a file that's being written right now
            was = None


# ---------- IS IT A GOOD MOMENT? ----------
@contextlib.contextmanager
def asking():
    """Around everything that the page asks for, so nothing gets cut off halfway."""
    with _door:
        _asks[0] += 1
    try:
        yield
    finally:
        with _door:
            _asks[0] -= 1


def at_work():
    """Is there something in the background that has to finish first? What I don't know counts too."""
    names = (re.fullmatch(r'.*\((.+)\)', t.name) for t in threading.enumerate() if t is not threading.main_thread() and not t.name.startswith('asyncio'))
    return any(not m or m[1] not in ALWAYS for m in names)


def answers(address):
    try:
        with urllib.request.urlopen(address + '/version', timeout=2) as r:
            return json.load(r)['version']
    except (OSError, ValueError, KeyError, TypeError):
        return None


# ---------- THE OLD ONE LETS GO ----------
def swap(server, serve, address, pid, busy, bye, log):
    """server is what listens now, serve makes a new one for when it goes wrong, pid is the window, and busy says if something is going on."""
    to, p = new['to'], None
    try:
        time.sleep(.3)   # so the page still gets its answer
        end = time.time() + 10
        while _asks[0] or busy():
            if time.time() > end:
                return leaving.clear()
            time.sleep(.05)
        server.shutdown()
        server.server_close()
        try:
            p = subprocess.Popen([sys.executable, PROGRAM, '--take', str(pid), str(os.getpid()), *(['--quiet'] if '--quiet' in sys.argv else [])], cwd=store.HERE)
            end = time.time() + 60
            while time.time() < end and p.poll() is None:
                if answers(address) == to:
                    bye()
                    os._exit(0)
                time.sleep(.1)
        except OSError as e:
            log(e)
        if p and p.poll() is None:
            p.kill()
            p.wait(10)
        log(RuntimeError(f"Version {to} didn't start, so the old one went on"))
        new.update(fine=False, bad=files())
        serve()
    except Exception as e:
        log(e)
        serve()
    leaving.clear()


# ---------- THE NEW ONE TAKES OVER ----------
def taken():
    """The window that's open already and the program that had it, or nothing on a normal start."""
    if '--take' not in sys.argv:
        return None
    i = sys.argv.index('--take')
    return int(sys.argv[i + 1]), int(sys.argv[i + 2])


class Window:
    """The window that the old version opened. It works like the one you get from subprocess."""
    def __init__(self, pid):
        self.pid, self.k = pid, ctypes.windll.kernel32
        self.k.OpenProcess.restype = ctypes.c_void_p
        self.h = self.k.OpenProcess(0x100000, False, pid) if pid else None

    def wait(self, ms=0xffffffff):
        """Until it's closed. True when it is."""
        return not self.h or self.k.WaitForSingleObject(ctypes.c_void_p(self.h), ctypes.c_uint(ms)) == 0
