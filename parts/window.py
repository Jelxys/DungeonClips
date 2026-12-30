"""The window that OBS, Discord and screenshots can't see. Windows only lets a program hide its own windows, so this can't be a Chrome window.
The page in it is drawn by Edge's WebView2, which is a part of Windows 11. app.py starts this as its own program: window.py <address> <folder for its data>.
It ends with 0 when you close the window, and with 3 if the window couldn't be made or couldn't be hidden. Then nothing was shown."""
import ctypes, json, os, sys, traceback, urllib.parse, webbrowser, winreg
from ctypes import POINTER, WINFUNCTYPE, byref, c_int, c_long, c_longlong, c_ulonglong, c_void_p, c_wchar_p, wintypes as w
try:
    from . import taskbar
except ImportError:   # it was started as its own program. The Python from the setup doesn't look in this folder by itself
    sys.path.append(os.path.dirname(os.path.abspath(__file__)))
    import taskbar

user, dwm, ole = ctypes.WinDLL('user32', use_last_error=True), ctypes.WinDLL('dwmapi'), ctypes.WinDLL('ole32')
HIDDEN = 0x11   # WDA_EXCLUDEFROMCAPTURE: a capture shows what's behind this window
CLOSE, TIMER, SIZE, MOVE, FOCUS, DESTROY, DPI, ACTIVE = 0x10, 0x113, 5, 3, 7, 2, 0x2E0, 6
PROC = WINFUNCTYPE(c_longlong, w.HWND, w.UINT, c_ulonglong, c_longlong)
user.DefWindowProcW.argtypes, user.DefWindowProcW.restype = [w.HWND, w.UINT, c_ulonglong, c_longlong], c_longlong
user.CreateWindowExW.argtypes, user.CreateWindowExW.restype = [w.DWORD, c_wchar_p, c_wchar_p, w.DWORD, c_int, c_int, c_int, c_int, w.HWND, w.HMENU, w.HINSTANCE, c_void_p], w.HWND
user.LoadImageW.argtypes, user.LoadImageW.restype = [w.HINSTANCE, c_wchar_p, w.UINT, c_int, c_int, w.UINT], w.HANDLE
user.FindWindowW.argtypes, user.FindWindowW.restype = [c_wchar_p, c_wchar_p], w.HWND
user.SendMessageW.argtypes = user.PostMessageW.argtypes = [w.HWND, w.UINT, c_ulonglong, c_longlong]
user.SetTimer.argtypes = [w.HWND, c_ulonglong, w.UINT, c_void_p]


def name(address):
    """Every address has its own kind of window, so a test copy can't find the real one."""
    return f'DungeonClips {urllib.parse.urlsplit(address).port}'


def find(address):
    return user.FindWindowW(name(address), None)


def close(address):
    h = find(address)
    return bool(h and user.PostMessageW(h, CLOSE, 0, 0))


class Class(ctypes.Structure):
    _fields_ = [('size', w.UINT), ('style', w.UINT), ('proc', PROC), ('a', c_int), ('b', c_int), ('inst', w.HINSTANCE), ('icon', w.HANDLE), ('cursor', w.HANDLE), ('back', w.HANDLE), ('menu', c_wchar_p), ('name', c_wchar_p), ('small', w.HANDLE)]


class Place(ctypes.Structure):
    _fields_ = [('size', w.UINT), ('flags', w.UINT), ('show', w.UINT), ('min', w.POINT), ('max', w.POINT), ('rect', w.RECT)]


# ---------- talking to WebView2. Its things are lists of functions, and the number says which one ----------
def call(it, number, *args, kinds=()):
    fn = ctypes.cast(ctypes.cast(it, POINTER(c_void_p))[0], POINTER(c_void_p))[number]
    r = WINFUNCTYPE(c_long, c_void_p, *kinds)(fn)(it, *args)
    if r < 0:
        raise OSError(f'WebView2 {number}: {r & 0xffffffff:08x}')
    return r


kept = []   # Python would throw these away while WebView2 still uses them
UNKNOWN = bytes.fromhex('0000000000000000c000000000000046')


def answer(iid, fn):
    """Something that WebView2 can call back. fn gets the last two values."""
    import uuid
    mine = uuid.UUID(iid).bytes_le

    @WINFUNCTYPE(c_long, c_void_p, POINTER(ctypes.c_ubyte * 16), POINTER(c_void_p))
    def query(me, want, out):
        ok = bytes(want[0]) in (UNKNOWN, mine)
        out[0] = me if ok else None
        return 0 if ok else -2147467262

    @WINFUNCTYPE(c_long, c_void_p)
    def count(me):
        return 1

    @WINFUNCTYPE(c_long, c_void_p, c_void_p, c_void_p)
    def invoke(me, a, b):
        try:
            fn(a, b)
        except Exception:
            fail()
        return 0
    table = (c_void_p * 4)(*(ctypes.cast(f, c_void_p).value for f in (query, count, count, invoke)))
    it = (c_void_p * 1)(ctypes.addressof(table))
    kept.append((query, count, invoke, table, it))
    return ctypes.addressof(it)


def runtime():
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for soft in ('SOFTWARE\\WOW6432Node', 'SOFTWARE'):
            try:
                with winreg.OpenKey(root, soft + r'\Microsoft\EdgeUpdate\ClientState\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}') as k:
                    p = os.path.join(winreg.QueryValueEx(k, 'EBWebView')[0], 'EBWebView', 'x64', 'EmbeddedBrowserWebView.dll')
                if os.path.exists(p):
                    return p
            except OSError:
                pass
    raise OSError('WebView2 is not on this computer')


state = {'control': None, 'page': None, 'shown': False, 'code': 0, 'closing': False}


def fail():
    """Something went wrong. Before the window is on the screen that ends it, so app.py can say so."""
    traceback.print_exc()
    if not state['shown']:
        state['code'] = 3
        user.PostQuitMessage(3)


def main(address, folder, quiet=False):
    old = find(address)
    if old:   # it's open already
        if user.IsIconic(w.HWND(old)):
            user.ShowWindow(w.HWND(old), 9)
        user.SetForegroundWindow(w.HWND(old))
        return 0
    os.makedirs(folder, exist_ok=True)
    os.environ['WEBVIEW2_DEFAULT_BACKGROUND_COLOR'] = 'FF10143F'
    note = os.path.join(folder, 'place.json')
    user.SetProcessDpiAwarenessContext(c_void_p(-4))
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(c_wchar_p(taskbar.name(address)))
    ole.CoInitializeEx(None, 2)
    icon = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'DungeonClips.ico')

    def fit(h):
        if state['control']:
            r = w.RECT()
            user.GetClientRect(w.HWND(h), byref(r))
            call(state['control'], 6, r, kinds=(w.RECT,))

    def done(h):
        p = Place(size=ctypes.sizeof(Place))
        if state['shown'] and user.GetWindowPlacement(w.HWND(h), byref(p)):
            try:
                with open(note, 'w', encoding='utf-8') as f:
                    json.dump({'at': [p.rect.left, p.rect.top, p.rect.right, p.rect.bottom], 'big': p.show == 3 or p.flags == 2}, f)
            except OSError:
                pass
        taskbar.bare(h)
        c, state['control'], state['page'] = state['control'], None, None
        if c:
            try:
                call(c, 24)
            except OSError:
                pass
        user.DestroyWindow(w.HWND(h))

    @PROC
    def proc(h, what, a, b):
        try:
            if what == SIZE:
                if state['control']:
                    call(state['control'], 4, a != 1, kinds=(w.BOOL,))   # the page rests while the window is small
                fit(h)
            elif what == MOVE and state['control']:
                call(state['control'], 23)
            elif what == FOCUS and state['control']:
                call(state['control'], 12, 0, kinds=(c_int,))
            elif what == DPI:
                r = ctypes.cast(c_void_p(b), POINTER(w.RECT))[0]
                user.SetWindowPos(w.HWND(h), None, r.left, r.top, r.right - r.left, r.bottom - r.top, 0x14)
            elif what == CLOSE:
                if state['page'] and not state['closing']:   # the page saves what you were typing when it leaves
                    state['closing'] = True
                    user.SetTimer(h, 1, 1500, None)
                    call(state['page'], 5, 'about:blank', kinds=(c_wchar_p,))
                elif not state['closing']:
                    done(h)
                return 0
            elif what == TIMER and a == 1:
                user.KillTimer(w.HWND(h), c_ulonglong(1))
                done(h)
                return 0
            elif what == DESTROY:
                user.PostQuitMessage(state['code'])
                return 0
        except Exception:
            fail()
        return user.DefWindowProcW(h, what, a, b)
    dpi = user.GetDpiForSystem() / 96
    k = Class(size=ctypes.sizeof(Class), proc=proc, icon=user.LoadImageW(None, icon, 1, 0, 0, 0x50), small=user.LoadImageW(None, icon, 1, 16, 16, 0x10), cursor=user.LoadImageW(None, ctypes.cast(c_void_p(32512), c_wchar_p), 2, 0, 0, 0x8040), back=ctypes.windll.gdi32.CreateSolidBrush(0x3f1410), name=name(address))
    user.RegisterClassExW(byref(k))
    place = [-2147483648, 0, int(1440 * dpi), int(940 * dpi)]   # Windows picks the spot
    big = False
    try:
        with open(note, encoding='utf-8') as f:
            old = json.load(f)
        x, y, r, b = map(int, old['at'])
        if user.MonitorFromRect(byref(w.RECT(x, y, r, b)), 0) and r - x > 300 and b - y > 200:   # that screen is still there
            place, big = [x, y, r - x, b - y], bool(old['big'])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    h = user.CreateWindowExW(0x08000000 if quiet else 0, name(address), 'DungeonClips', 0x00CF0000, *place, None, None, None, None)
    if not h:
        raise ctypes.WinError(ctypes.get_last_error())
    if not user.SetWindowDisplayAffinity(w.HWND(h), w.DWORD(HIDDEN)):   # before it's on the screen, so it never shows for a moment
        raise ctypes.WinError(ctypes.get_last_error())
    dwm.DwmSetWindowAttribute(w.HWND(h), 20, byref(c_int(1)), 4)   # a dark bar at the top
    taskbar.wear(h, address)

    def got_control(r, control):
        if not control:
            raise OSError(f'WebView2 gave no window: {(r or 0) & 0xffffffff:08x}')
        call(control, 1)
        page = c_void_p()
        call(control, 25, byref(page), kinds=(POINTER(c_void_p),))
        state.update(control=control, page=page.value)
        mark = c_longlong()

        def left(sender, args):
            if state['closing']:
                user.PostMessageW(h, TIMER, 1, 0)

        def outside(sender, args):   # a link to another website opens in your normal browser
            uri = c_wchar_p()
            call(args, 3, byref(uri), kinds=(POINTER(c_wchar_p),))
            call(args, 6, 1, kinds=(w.BOOL,))
            if uri.value and uri.value.startswith(('https://', 'http://')):
                webbrowser.open(uri.value)
        for number, iid, fn in ((15, 'd33a35bf-1c49-4f98-93ab-006e0533fe1c', left), (44, 'd4c185fe-c81c-4989-97af-2d3fa7ab5651', outside)):
            call(page.value, number, answer(iid, fn), byref(mark), kinds=(c_void_p, c_void_p))
        call(page.value, 5, address + '?hidden', kinds=(c_wchar_p,))
        fit(h)
        state['shown'] = True
        user.ShowWindow(w.HWND(h), 4 if quiet else 3 if big else 1)
        if not quiet:
            user.SetForegroundWindow(w.HWND(h))

    def got_engine(r, engine):
        if not engine:
            raise OSError(f"WebView2 didn't start: {(r or 0) & 0xffffffff:08x}")
        call(engine, 3, h, answer('6c4819f3-c9b7-4260-8127-c9f5bde7f68c', got_control), kinds=(w.HWND, c_void_p))
    make = ctypes.WinDLL(runtime()).CreateWebViewEnvironmentWithOptionsInternal
    make.argtypes, make.restype = [ctypes.c_bool, c_int, c_wchar_p, c_void_p, c_void_p], c_long
    r = make(True, 0, folder, None, answer('4e8a3389-c9d8-4bd2-b6b5-124fee6cc14d', got_engine))
    if r < 0:
        raise OSError(f'WebView2: {r & 0xffffffff:08x}')
    m = w.MSG()
    while user.GetMessageW(byref(m), None, 0, 0) > 0:
        user.TranslateMessage(byref(m))
        user.DispatchMessageW(byref(m))
    return state['code'] or m.wParam


if __name__ == '__main__':
    try:
        code = main(sys.argv[1], sys.argv[2], '--quiet' in sys.argv)
    except Exception:
        traceback.print_exc()
        code = 3
    if sys.stderr:
        sys.stderr.flush()
    os._exit(code)   # WebView2 has threads of its own that can keep Python open
