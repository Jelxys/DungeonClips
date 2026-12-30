"""Windows' own window to pick a folder or a file, in a little program of its own. It prints what you picked, and nothing else.

It talks to Windows directly and not through tkinter, because the Python that comes with DungeonClips doesn't have tkinter."""
import ctypes, json, os, sys, threading, uuid
from ctypes import POINTER, WINFUNCTYPE, byref, c_long, c_uint, c_void_p, c_wchar_p, wintypes as w

want = json.loads(sys.argv[1])
threading.Thread(target=lambda: (sys.stdin.buffer.read(), os._exit(0)), daemon=True).start()   # DungeonClips closed, so this goes too
user, ole, shell = ctypes.WinDLL('user32', use_last_error=True), ctypes.WinDLL('ole32'), ctypes.WinDLL('shell32')
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)   # sharp letters on a big screen
except OSError:
    pass
HOOK = WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, ctypes.c_size_t, ctypes.c_ssize_t)
user.CallNextHookEx.argtypes, user.CallNextHookEx.restype = [c_void_p, ctypes.c_int, ctypes.c_size_t, ctypes.c_ssize_t], ctypes.c_ssize_t
user.SetWindowsHookExW.argtypes, user.SetWindowsHookExW.restype = [ctypes.c_int, HOOK, c_void_p, w.DWORD], c_void_p
user.SetWindowDisplayAffinity.argtypes = [c_void_p, w.DWORD]
user.CreateWindowExW.argtypes, user.CreateWindowExW.restype = [w.DWORD, c_wchar_p, c_wchar_p, w.DWORD, *[ctypes.c_int] * 4, c_void_p, c_void_p, c_void_p, c_void_p], c_void_p
user.SetForegroundWindow.argtypes = [c_void_p]
ole.CoCreateInstance.argtypes = [c_void_p, c_void_p, w.DWORD, c_void_p, c_void_p]
ole.CoTaskMemFree.argtypes = [c_void_p]
shell.SHCreateItemFromParsingName.argtypes, shell.SHCreateItemFromParsingName.restype = [c_wchar_p, c_void_p, c_void_p, c_void_p], c_long
iid = lambda x: uuid.UUID(x).bytes_le
ITEM = iid('43826d1e-e718-42ee-bc55-a1e261c37bfe')
CANCEL = 0x800704C7


class Kind(ctypes.Structure):
    _fields_ = [('name', c_wchar_p), ('spec', c_wchar_p)]


@HOOK
def shy(code, h, more):   # right before a window of ours shows up, it gets hidden from screen capture
    if code == 5:
        user.SetWindowDisplayAffinity(h, 0x11)
    return user.CallNextHookEx(None, code, h, more)


def call(it, number, *args, kinds=()):
    """Windows' things are lists of functions, and the number says which one."""
    fn = ctypes.cast(ctypes.cast(it, POINTER(c_void_p))[0], POINTER(c_void_p))[number]
    r = WINFUNCTYPE(c_long, c_void_p, *kinds)(fn)(it, *args) & 0xffffffff
    if r >> 31 and r != CANCEL:
        raise OSError(f'window to pick in, {number}: {r:08x}')
    return r


def ask():
    end = os.path.splitext(want.get('name') or '')[1][1:].lower()
    end = end if end in ('mp3', 'wav') else 'mp4'
    save, folder, many = want['kind'] == 'save', want['kind'] == 'folder', want['kind'] == 'files'
    box = c_void_p()
    ids = ('c0b4e2f3-ba21-4773-8dba-335ec946eb8b', '84bccd23-5fde-4cdb-aea4-af64b83d78ab') if save else ('dc1c5a9c-e88a-4dde-a5a1-60f82a20aef7', 'd57c7288-d4ad-4768-be02-9d969532d960')
    r = ole.CoCreateInstance(iid(ids[0]), None, 1, iid(ids[1]), byref(box))
    if r < 0:
        raise OSError(f'no window to pick in: {r & 0xffffffff:08x}')
    # only real files and folders. When saving, it asks before it goes over a file that's there
    call(box, 9, 0x40 | 8 | (2 if save else 0x20 | 0x800 if folder else 0x1000 | 0x800 | (0x200 if many else 0)), kinds=(w.DWORD,))
    call(box, 17, want['title'], kinds=(c_wchar_p,))
    start, item = want['start'] if os.path.isdir(want['start'] or '') else os.path.expanduser('~'), c_void_p()
    if shell.SHCreateItemFromParsingName(os.path.normpath(start), None, ITEM, byref(item)) >= 0:
        call(box, 12, item, kinds=(c_void_p,))
    if not folder:
        kinds = (Kind * 1)(Kind('Video' if end == 'mp4' else 'Sound', '*.' + end)) if save else (Kind * 2)(Kind('Videos, pictures and sounds', '*.mp4;*.mkv;*.mov;*.webm;*.flv;*.ts;*.avi;*.m4v;*.wmv;*.mpg;*.png;*.jpg;*.jpeg;*.webp;*.bmp;*.gif;*.mp3;*.wav;*.m4a;*.ogg;*.flac;*.aac;*.opus') if want['kind'] in ('file', 'files') else Kind('Videos', '*.mp4;*.mkv;*.mov;*.webm;*.flv;*.ts;*.avi;*.m4v'), Kind('All files', '*.*'))
        call(box, 4, len(kinds), kinds, kinds=(c_uint, c_void_p))
    if save:
        call(box, 15, want['name'], kinds=(c_wchar_p,))
        call(box, 22, end, kinds=(c_wchar_p,))
    # a window that you don't see, so the real one lands in front and in the middle of DungeonClips
    x, y = [int(n) for n in want['at'] or (user.GetSystemMetrics(0) // 2, user.GetSystemMetrics(1) // 2)]
    top = user.CreateWindowExW(0x80088, 'Static', want['title'], 0x90000000, x, y, 1, 1, None, None, None, None)   # layered, and nothing drawn on it
    user.SetForegroundWindow(top)
    if call(box, 3, top, kinds=(c_void_p,)) == CANCEL:
        return ''
    got = c_void_p()
    if many:
        call(box, 27, byref(got), kinds=(c_void_p,))
        n, out = w.DWORD(), []
        call(got, 7, byref(n), kinds=(c_void_p,))
        for i in range(n.value):
            one = c_void_p()
            call(got, 8, i, byref(one), kinds=(w.DWORD, c_void_p))
            out.append(name_of(one))
        return out
    call(box, 20, byref(got), kinds=(c_void_p,))
    return name_of(got)


def name_of(it):
    text = c_void_p()
    call(it, 5, 0x80058000, byref(text), kinds=(w.DWORD, c_void_p))
    path = ctypes.wstring_at(text)
    ole.CoTaskMemFree(text)
    return path


ole.CoInitializeEx(None, 2)
if want['hide']:
    user.SetWindowsHookExW(5, shy, None, ctypes.windll.kernel32.GetCurrentThreadId())
sys.stdout.buffer.write(json.dumps(ask()).encode('ascii'))
sys.stdout.flush()
os._exit(0)
