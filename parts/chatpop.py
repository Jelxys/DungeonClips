"""Your chat in a small see-through window that stays on top of the game. OBS, Discord and screenshots can't see it, just like window.py.
app.py starts this as its own program: chatpop.py <address> <folder for its data> --parent <pid> [--lock]. The folder can't be the one of window.py. --quiet is fine too, but it's always quiet.
It ends with 0 when it was closed, with 3 if it couldn't be made or couldn't be hidden (then nothing was shown), and with 1 if Edge's part of it crashed later on.
It never takes the keyboard away from your game. That's why Edge only paints the page in here (window.py gives Edge a window of its own, and that one takes the keyboard when you click it), and why you can't type in it.
It works over games in a window and in borderless fullscreen. Nothing can be on top of a game in real (exclusive) fullscreen without breaking into the game, and anti-cheat bans you for that."""
import ctypes, http.client, json, os, sys, threading, time, traceback, urllib.parse, uuid, webbrowser
from ctypes import POINTER, WINFUNCTYPE, byref, c_int, c_longlong, c_ssize_t, c_ulonglong, c_void_p, c_wchar_p, wintypes as w
try:
    from . import window
except ImportError:   # it was started as its own program. The Python from the setup doesn't look in this folder by itself
    sys.path.append(os.path.dirname(os.path.abspath(__file__)))
    import window
HIDDEN, PROC, Class, answer, call, state = window.HIDDEN, window.PROC, window.Class, window.answer, window.call, window.state

user = ctypes.WinDLL('user32', use_last_error=True)   # our own copy, so window.py keeps its own rules
for fn, gives, takes in (
        ('DefWindowProcW', c_longlong, (w.HWND, w.UINT, c_ulonglong, c_longlong)), ('FindWindowW', w.HWND, (c_wchar_p, c_wchar_p)), ('PostMessageW', w.BOOL, (w.HWND, w.UINT, c_ulonglong, c_longlong)),
        ('CreateWindowExW', w.HWND, (w.DWORD, c_wchar_p, c_wchar_p, w.DWORD, c_int, c_int, c_int, c_int, w.HWND, w.HMENU, w.HINSTANCE, c_void_p)), ('DestroyWindow', w.BOOL, (w.HWND,)),
        ('SetWindowPos', w.BOOL, (w.HWND, w.HWND, c_int, c_int, c_int, c_int, w.UINT)), ('ShowWindow', w.BOOL, (w.HWND, c_int)), ('GetWindowRect', w.BOOL, (w.HWND, c_void_p)),
        ('GetWindowLongPtrW', c_ssize_t, (w.HWND, c_int)), ('SetWindowLongPtrW', c_ssize_t, (w.HWND, c_int, c_ssize_t)), ('SetLayeredWindowAttributes', w.BOOL, (w.HWND, w.DWORD, ctypes.c_ubyte, w.DWORD)),
        ('SetWindowDisplayAffinity', w.BOOL, (w.HWND, w.DWORD)), ('GetWindowDisplayAffinity', w.BOOL, (w.HWND, c_void_p)), ('SetTimer', c_ulonglong, (w.HWND, c_ulonglong, w.UINT, c_void_p)), ('KillTimer', w.BOOL, (w.HWND, c_ulonglong)),
        ('RegisterHotKey', w.BOOL, (w.HWND, c_int, w.UINT, w.UINT)), ('GetDpiForWindow', w.UINT, (w.HWND,)), ('SetCapture', w.HWND, (w.HWND,)), ('ClientToScreen', w.BOOL, (w.HWND, c_void_p)),
        ('MonitorFromRect', w.HANDLE, (c_void_p, w.DWORD)), ('MonitorFromPoint', w.HANDLE, (w.POINT, w.DWORD)), ('GetMonitorInfoW', w.BOOL, (w.HANDLE, c_void_p)), ('GetForegroundWindow', w.HWND, ()), ('SetForegroundWindow', w.BOOL, (w.HWND,)),
        ('EnumChildWindows', w.BOOL, (w.HWND, c_void_p, c_void_p)), ('ScreenToClient', w.BOOL, (w.HWND, c_void_p)), ('IsWindowEnabled', w.BOOL, (w.HWND,)), ('EnableWindow', w.BOOL, (w.HWND, w.BOOL)), ('EnumWindows', w.BOOL, (c_void_p, c_void_p)), ('GetWindowThreadProcessId', w.DWORD, (w.HWND, c_void_p)), ('IsWindowVisible', w.BOOL, (w.HWND,)), ('GetWindowTextLengthW', c_int, (w.HWND,)), ('SetPropW', w.BOOL, (w.HWND, c_wchar_p, w.HANDLE)), ('GetPropW', w.HANDLE, (w.HWND, c_wchar_p)), ('LoadCursorW', w.HANDLE, (c_void_p, c_void_p)), ('SetCursor', w.HANDLE, (w.HANDLE,)), ('GetAsyncKeyState', ctypes.c_short, (c_int,))):
    getattr(user, fn).restype, getattr(user, fn).argtypes = gives, takes
kernel = ctypes.WinDLL('kernel32', use_last_error=True)
kernel.OpenProcess.restype, kernel.WaitForSingleObject.argtypes = w.HANDLE, (w.HANDLE, w.DWORD)
shcore = ctypes.WinDLL('shcore')
shcore.GetDpiForMonitor.argtypes = (w.HANDLE, c_int, c_void_p, c_void_p)

CLOSE, TIMER, SIZE, MOVE, DESTROY, DPI, ACTIVE = window.CLOSE, window.TIMER, window.SIZE, window.MOVE, window.DESTROY, window.DPI, window.ACTIVE
CURSOR, ASK, SCREENS, HIT, PRESS, PRESS2, HOTKEY = 0x20, 0x21, 0x7E, 0x84, 0xA1, 0xA3, 0x312   # ASK: Windows asks if a click makes this the active window. PRESS: on the header or an edge
MOUSE, DOWN, UP, DOWN2, WHEEL, WHEEL2, AWAY = 0x200, 0x201, 0x202, 0x203, 0x20A, 0x20E, 0x2A3
LOCK, VIEW, BACK = 0x8001, 0x8002, 0x8003   # our own messages (WM_APP + 1, 2, 3)
TOP = -1   # HWND_TOPMOST
QUIET, STILL, SAME = 0x10, 0x3, 0x4   # for SetWindowPos: don't make it active, don't move or resize it, don't change what's on top
THROUGH = 0x80020   # layered + transparent: the mouse goes to whatever is behind the window
EDGE, SMALL = 7, (180, 120)   # the strip around the page that you can pull, and how small the window can get
SIDES = ((13, 12, 14), (10, 1, 11), (16, 15, 17))   # what Windows calls every edge and corner
ARROWS = {13: 32642, 17: 32642, 14: 32643, 16: 32643, 10: 32644, 11: 32644, 12: 32645, 15: 32645}
# The hint that pops up from title="" is a window of Edge's own, and only Edge could hide that one. So viewers would see it. This takes the hint away before it comes
HINTS = "addEventListener('mouseover',e=>{for(let n=e.target;n&&n.getAttribute;n=n.parentElement){const t=n.getAttribute('title');if(t){n.ariaLabel||(n.ariaLabel=t);n.removeAttribute('title')}}},true)"


def name(address):
    return f'DungeonClips chat {urllib.parse.urlsplit(address).port}'


def find(address):
    return user.FindWindowW(name(address), None)


def close(address):
    h = find(address)
    return bool(h and user.PostMessageW(h, CLOSE, 0, 0))


def lock(address, on):
    """Locked means that the mouse goes straight through it to the game."""
    h = find(address)
    return bool(h and user.PostMessageW(h, LOCK, 1 if on else 0, 0))


def tell(address, what):
    """Asks app.py something, on the side, so the window never has to wait for it."""
    u = urllib.parse.urlsplit(address)

    def go():
        try:   # 127.0.0.1, because Windows first tries localhost in a way that nobody answers, and that takes 2 seconds
            c = http.client.HTTPConnection('127.0.0.1' if u.hostname == 'localhost' else u.hostname, u.port, timeout=4)
            c.request('POST', '/chatwin', json.dumps({'do': what}), {'Host': u.netloc, 'Origin': f'{u.scheme}://{u.netloc}', 'X-Clip-Line': '1', 'Content-Type': 'application/json'})
            c.getresponse().read()
            c.close()
        except (OSError, http.client.HTTPException):
            pass
    threading.Thread(target=go, daemon=True).start()


# ---------- where it is on the screen. A place is always [left, top, right, bottom] ----------
class Screen(ctypes.Structure):
    _fields_ = [('size', w.DWORD), ('all', w.RECT), ('work', w.RECT), ('flags', w.DWORD)]


class Track(ctypes.Structure):
    _fields_ = [('size', w.DWORD), ('flags', w.DWORD), ('window', w.HWND), ('time', w.DWORD)]


def usual():
    """The right side of your main screen."""
    m, s, dpi = user.MonitorFromPoint(w.POINT(0, 0), 1), Screen(size=ctypes.sizeof(Screen)), w.UINT(96)
    user.GetMonitorInfoW(m, byref(s))
    shcore.GetDpiForMonitor(m, 0, byref(dpi), byref(w.UINT()))
    k = dpi.value / 96
    wide, high = int(340 * k), min(int(560 * k), s.work.bottom - s.work.top)
    x, y = s.work.right - wide - int(24 * k), (s.work.top + s.work.bottom - high) // 2
    return [x, y, x + wide, y + high]


def seen(p):
    """Can you still grab it by its top?"""
    top = w.RECT(p[0], p[1], p[2], p[1] + 40)
    m, s = user.MonitorFromRect(byref(top), 0), Screen(size=ctypes.sizeof(Screen))
    if not m or not user.GetMonitorInfoW(m, byref(s)):
        return False
    a = s.all
    return min(p[2], a.right) - max(p[0], a.left) >= 80 and p[1] + 20 <= a.bottom and p[1] + 40 >= a.top + 20


def inside(p):
    """The same size, but pushed back onto the closest screen."""
    s = Screen(size=ctypes.sizeof(Screen))
    user.GetMonitorInfoW(user.MonitorFromRect(byref(w.RECT(*p)), 2), byref(s))
    wide, high = p[2] - p[0], p[3] - p[1]
    x = max(s.work.left, min(p[0], s.work.right - wide))
    y = max(s.work.top, min(p[1], s.work.bottom - high))
    return [x, y, x + wide, y + high]


def also(it, iid):
    """WebView2 grew over the years. This asks for the newer functions of the same thing. It also keeps it, or Edge would throw it away."""
    out = c_void_p()
    call(it, 0, uuid.UUID(iid).bytes_le, byref(out), kinds=(ctypes.c_char_p, c_void_p))
    return out.value


def main(address, folder, parent=0, locked=False):
    old = find(address)
    if old and (user.GetPropW(old, 'parent') or 0) == parent:   # it's open already
        user.PostMessageW(old, VIEW, 0, 0)
        return 0
    if old:   # it belongs to a DungeonClips that just stopped, so it's about to close. Wait for that
        close(address)
        end = time.monotonic() + 5
        while find(address) and time.monotonic() < end:
            time.sleep(.05)
    os.makedirs(folder, exist_ok=True)
    os.environ['WEBVIEW2_DEFAULT_BACKGROUND_COLOR'] = '00FFFFFF'   # see-through, the page decides how dark it is
    note = os.path.join(folder, 'place.json')
    see = os.environ.get('CLIPLINE_SEE') == '1' and 'CLIPLINE_DATA' in os.environ   # only a test copy can be on a capture
    user.SetProcessDpiAwarenessContext(c_void_p(-4))
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(c_wchar_p('DungeonClips.Chat'))
    window.ole.CoInitializeEx(None, 2)
    boss = kernel.OpenProcess(0x100000, False, parent) if parent else None
    if parent and not boss and ctypes.get_last_error() == 87:   # it's gone already
        return 0
    state.update(locked=False, drag=None, place=None, moved=0, dpi=96, busy=False, front=None, again=False, mouse=None, over=False, edge=0, ghost=None, layer=None, device=None, born=time.monotonic())
    h = None

    def hide():
        """Windows could forget it, so this looks again now and then."""
        now = w.DWORD()
        if see or user.GetWindowDisplayAffinity(h, byref(now)) and now.value == HIDDEN or user.SetWindowDisplayAffinity(h, HIDDEN):
            return
        why = ctypes.WinError(ctypes.get_last_error())
        if state['shown']:   # better no chat than a chat that everybody sees twice
            user.ShowWindow(h, 0)
            state['code'] = 3
            user.PostMessageW(h, CLOSE, 0, 0)
        raise why

    def at():
        r = w.RECT()
        user.GetWindowRect(h, byref(r))
        return [r.left, r.top, r.right, r.bottom]

    def put(p):
        user.SetWindowPos(h, TOP, p[0], p[1], p[2] - p[0], p[3] - p[1], QUIET)

    def remember():
        state.update(place=at(), moved=time.monotonic())

    def save():
        state['moved'] = 0
        try:
            with open(note + '.new', 'w', encoding='utf-8') as f:
                json.dump({'at': state['place']}, f)
            os.replace(note + '.new', note)
        except OSError:
            pass

    def fit():
        if state['control']:
            l, t, r, b = at()
            e = edge()
            call(state['control'], 6, w.RECT(e, e, max(e, r - l - e), max(e, b - t - e)), kinds=(w.RECT,))
            if state['layer']:   # Edge always paints in the corner of the layer, so the layer itself has to move inside the strip. Or every click lands next to what you see
                call(state['layer'], 4, float(e), kinds=(ctypes.c_float,))
                call(state['layer'], 6, float(e), kinds=(ctypes.c_float,))
                call(state['device'], 3)

    def edge():
        return round(EDGE * user.GetDpiForWindow(h) / 96)

    def side(x, y):
        """Which edge or corner is under the mouse."""
        l, t, r, b = at()
        e = edge()
        if state['locked']:
            return 1
        if l + e <= x < r - e and t + e <= y < b - e:
            kind = c_int()
            if state['mouse']:
                call(state['mouse'], 16, w.POINT(x - l - e, y - t - e), byref(kind), kinds=(w.POINT, c_void_p))
            return 2 if kind.value == 2 else 1   # the page's header
        c = e * 3   # a corner is easier to hit when it's a bit longer than the strip is wide
        return SIDES[0 if y < t + c else 2 if y >= b - c else 1][0 if x < l + c else 2 if x >= r - c else 1]

    def send(what, a, m):
        if not state['over'] and what != AWAY:
            state['over'] = True
            user.TrackMouseEvent(byref(Track(ctypes.sizeof(Track), 2, h, 0)))   # Windows tells us when the mouse leaves
        e = 0 if what == AWAY else edge()
        call(state['mouse'], 5, what, a & 0xffff, a >> 16 & 0xffff if what >= WHEEL else 0, w.POINT(m.x - e, m.y - e), kinds=(c_int, c_int, w.UINT, w.POINT))

    @WINFUNCTYPE(w.BOOL, w.HWND, c_void_p)
    def calm(child, _):
        """This one takes the keyboard when you click the page. A window that's turned off can't do that."""
        if user.IsWindowEnabled(child):
            user.EnableWindow(child, 0)
        return True

    @WINFUNCTYPE(w.BOOL, w.HWND, c_void_p)
    def ghost(it, _):
        pid = w.DWORD()
        user.GetWindowThreadProcessId(it, byref(pid))
        if pid.value == state['edge'] and user.IsWindowVisible(it) and user.GetWindowTextLengthW(it):
            user.SetWindowLongPtrW(it, -20, user.GetWindowLongPtrW(it, -20) | THROUGH)
            state['ghost'] = it
        return True

    def quiet():
        """Edge has two windows of its own, even when it only paints. Both are empty and no capture shows them."""
        user.EnumChildWindows(h, calm, None)
        if state['edge'] and not user.GetWindowLongPtrW(state['ghost'], -20) & 0x20:   # this one lies somewhere under the chat, as big as the page, and would catch the clicks that are for your game
            user.EnumWindows(ghost, None)

    def locking(on):
        drop()
        state['locked'] = on
        style = user.GetWindowLongPtrW(h, -20)
        user.SetWindowLongPtrW(h, -20, style | THROUGH if on else style & ~THROUGH)
        if on:
            user.SetLayeredWindowAttributes(h, 0, 255, 2)   # Windows shows nothing of a layered window before this
        user.SetWindowPos(h, TOP, 0, 0, 0, 0, QUIET | STILL | 0x20)
        hide()

    # ---------- dragging. Windows can do this by itself, but then it makes the window the active one ----------
    def held():
        return user.GetAsyncKeyState(2 if user.GetSystemMetrics(23) else 1) < 0

    def grab(what, x, y):
        if not state['locked']:
            state['drag'] = {'what': what, 'x': x, 'y': y, 'from': at(), 'real': held(), 'last': time.monotonic()}
            user.SetCapture(h)
            user.SetTimer(h, 2, 15, None)

    def pull(x, y):
        d = state['drag']
        dx, dy, (l, t, r, b), what = x - d['x'], y - d['y'], d['from'], d['what']
        d.update(last=time.monotonic(), now=(x, y))
        wide, high = (int(v * state['dpi'] / 96) for v in SMALL)
        if what == 2:
            l, t, r, b = l + dx, t + dy, r + dx, b + dy
        if what in (10, 13, 16):
            l = min(l + dx, r - wide)
        if what in (11, 14, 17):
            r = max(r + dx, l + wide)
        if what in (12, 13, 14):
            t = min(t + dy, b - high)
        if what in (15, 16, 17):
            b = max(b + dy, t + high)
        if [l, t, r, b] != at():
            user.SetWindowPos(h, None, l, t, r - l, b - t, QUIET | SAME)

    def drop():
        d, state['drag'] = state['drag'], None
        if not d:
            return
        user.KillTimer(h, 2)
        user.ReleaseCapture()
        p, dpi = at(), user.GetDpiForWindow(h)
        if p == d['from']:
            return
        state['busy'] = True
        if dpi != state['dpi']:   # the other screen has bigger or smaller letters. The spot you hold stays under the mouse
            k, state['dpi'] = dpi / state['dpi'], dpi
            x, y = d.get('now', p[:2])
            p = [round(v + (q - v) * k) for v, q in zip((x, y, x, y), p)]
            put(p)
        if not seen(p):
            put(inside(p))
        state['busy'] = False
        remember()

    def done():
        if state['shown']:
            save()
        c = state['control']
        state.update(control=None, page=None, mouse=None)
        if c:
            try:
                call(c, 24)
            except OSError:
                pass
        user.DestroyWindow(h)

    def tick():
        if boss and kernel.WaitForSingleObject(boss, 0) == 0:   # DungeonClips itself is gone
            return done()
        if not state['shown']:
            if time.monotonic() - state['born'] > 40:
                raise OSError("WebView2 didn't answer")
            return
        hide()
        front = user.GetForegroundWindow()
        if front and front != h:
            state['front'] = front
        quiet()
        if not state['drag']:
            user.SetWindowPos(h, TOP, 0, 0, 0, 0, QUIET | STILL)   # some games take the top place for themselves
        if state['moved'] and time.monotonic() - state['moved'] > 2:
            save()
        if state['again'] and state['page']:
            state['again'] = False
            call(state['page'], 5, address + 'livechat', kinds=(c_wchar_p,))

    @PROC
    def proc(me, what, a, b):
        nonlocal h
        try:
            h = h or me
            x, y = ctypes.c_short(b & 0xffff).value, ctypes.c_short(b >> 16 & 0xffff).value
            if what == HIT:
                return side(x, y)
            elif MOUSE <= what <= WHEEL2 and not state['drag'] and state['mouse']:
                m = w.POINT(x, y)
                if what in (WHEEL, WHEEL2):
                    user.ScreenToClient(h, byref(m))
                if what in (DOWN, DOWN2):
                    user.SetCapture(h)   # so you can pull the scrollbar outside of the window
                elif what == UP:
                    user.ReleaseCapture()
                send(what, a, m)
                return 0
            elif what == AWAY and state['mouse']:
                state['over'] = False
                send(what, 0, w.POINT(0, 0))
                return 0
            elif what == ASK:   # you clicked it: the click is fine, but it doesn't become the active window
                return 3
            elif what in (PRESS, PRESS2):   # the page's header (2) or an edge
                if a == 2 or a in ARROWS:
                    grab(a, x, y)
                return 0
            elif what in (0xA2, 0xA4, 0xA5):   # no menu when you click the header with the other button
                return 0
            elif what == CURSOR and b & 0xffff == 1 and state['mouse']:
                arrow = w.HANDLE()
                call(state['mouse'], 7, byref(arrow), kinds=(c_void_p,))
                user.SetCursor(arrow)
                return 1
            elif what == CURSOR and b & 0xffff in ARROWS:
                user.SetCursor(user.LoadCursorW(None, ARROWS[b & 0xffff]))
                return 1
            elif what == MOUSE and state['drag']:
                if a & 1:
                    m = w.POINT(x, y)
                    user.ClientToScreen(h, byref(m))
                    pull(m.x, m.y)
                else:
                    drop()
                return 0
            elif what == UP:
                drop()
                return 0
            elif what == SIZE:
                fit()
            elif what == MOVE and state['control']:
                call(state['control'], 23)
            elif what == ACTIVE and a & 0xffff:   # it became the active one anyway. Give the keyboard back
                user.PostMessageW(h, BACK, 0, 0)
            elif what == BACK:
                if user.GetForegroundWindow() == h and state['front']:
                    user.SetForegroundWindow(state['front'])
                return 0
            elif what == DPI:
                if not state['drag'] and not state['busy']:
                    r = ctypes.cast(c_void_p(b), POINTER(w.RECT))[0]
                    state.update(dpi=a & 0xffff, busy=True)
                    put([r.left, r.top, r.right, r.bottom])
                    state['busy'] = False
                    if state['shown']:
                        remember()
                fit()
                return 0
            elif what == SCREENS:   # a screen came or went, or a game changed it. Wait until Windows is ready with it
                user.SetTimer(h, 3, 1000, None)
            elif what == LOCK:
                locking(bool(a))
                return 0
            elif what == VIEW:
                if not seen(at()):
                    put(usual())
                    remember()
                if state['shown']:
                    user.ShowWindow(h, 4)
                    user.SetWindowPos(h, TOP, 0, 0, 0, 0, QUIET | STILL)
                return 0
            elif what == HOTKEY:
                tell(address, 'lock')
                return 0
            elif what == CLOSE:
                done()
                return 0
            elif what == TIMER:
                if a == 1:
                    tick()
                elif a == 2 and state['drag']:
                    d = state['drag']
                    if d['real'] and held():   # not only the mouse messages: those can stop when the mouse is outside of a window that isn't active
                        m = w.POINT()
                        user.GetCursorPos(byref(m))
                        pull(m.x, m.y)
                    elif d['real'] or time.monotonic() - d['last'] > .4:
                        drop()
                elif a == 3:
                    user.KillTimer(h, 3)
                    state['busy'] = True
                    put(state['place'] if seen(state['place']) else usual())   # your own place isn't forgotten, it goes back there when the screen is back
                    state.update(busy=False, dpi=user.GetDpiForWindow(h))
                return 0
            elif what == DESTROY:
                user.PostQuitMessage(state['code'])
                return 0
        except Exception:
            window.fail()
        return user.DefWindowProcW(me, what, a, b)

    place = None
    try:
        with open(note, encoding='utf-8') as f:
            l, t, r, b = map(int, json.load(f)['at'])
        if SMALL[0] <= r - l < 20000 and SMALL[1] <= b - t < 20000 and max(map(abs, (l, t))) < 100000:
            place = [l, t, r, b]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    start = place if place and seen(place) else usual()   # that screen may be gone
    state['place'] = place or start
    k = Class(size=ctypes.sizeof(Class), style=8, proc=proc, cursor=user.LoadCursorW(None, 32512), name=name(address))
    user.RegisterClassExW(byref(k))
    # on top, no button in the taskbar, never the active window, and with nothing of its own to draw: where the page is see-through, you look at the game
    h = user.CreateWindowExW(0x08200088, name(address), 'DungeonClips chat', 0x82000000, start[0], start[1], start[2] - start[0], start[3] - start[1], None, None, None, None)
    if not h:
        raise ctypes.WinError(ctypes.get_last_error())
    hide()   # before it's on the screen, so it never shows for a moment
    user.SetPropW(h, 'parent', parent)
    state['dpi'] = user.GetDpiForWindow(h)
    user.SetTimer(h, 1, 1500, None)

    def got_control(r, picture):
        if not picture:
            raise OSError(f'WebView2 gave no picture: {(r or 0) & 0xffffffff:08x}')
        control = also(picture, '4d00c0d1-9434-4eb6-8078-8697a560334f')
        state['mouse'] = also(picture, '7c367b9b-3d2b-450f-9e58-d61a20f486aa')
        # Windows' own way to put layers in a window: device > target > layer, and WebView2 draws in the layer
        device, target, layer = c_void_p(), c_void_p(), c_void_p()
        make = ctypes.WinDLL('dcomp').DCompositionCreateDevice
        make.argtypes = (c_void_p, ctypes.c_char_p, c_void_p)
        r = make(None, uuid.UUID('c37ea93a-e7aa-450d-b16f-9746cb0407f3').bytes_le, byref(device))
        if r < 0:
            raise OSError(f'DirectComposition: {r & 0xffffffff:08x}')
        call(device.value, 6, h, 1, byref(target), kinds=(w.HWND, w.BOOL, c_void_p))
        call(device.value, 7, byref(layer), kinds=(c_void_p,))
        call(target.value, 3, layer, kinds=(c_void_p,))
        call(picture, 4, layer, kinds=(c_void_p,))
        state.update(layer=layer.value, device=device.value)
        call(device.value, 3)
        page, options, mark = c_void_p(), c_void_p(), c_longlong()
        call(control, 25, byref(page), kinds=(POINTER(c_void_p),))
        page, pid = page.value, w.DWORD()
        call(page, 37, byref(pid), kinds=(c_void_p,))
        state.update(control=control, page=page, edge=pid.value)
        call(page, 3, byref(options), kinds=(POINTER(c_void_p),))
        for number in (8, 10, 12, 14, 18, 20):   # no alert(), status bar, dev tools, menu, zoom or error page. Some of those are windows of their own, and a capture would show them
            call(options.value, number, 0, kinds=(w.BOOL,))
        for iid, number, on in (('fdb5ab74-af33-4854-84f0-0a631deb5eba', 24, 0), ('183e7052-1d03-43a0-ab99-98e043b66b39', 30, 0), ('0528a73b-e92d-49f4-927a-e547dddaa37d', 38, 1)):   # no browser keys, no zoom with fingers, and the page's header can move the window
            call(also(options.value, iid), number, on, kinds=(w.BOOL,))

        def text(it, number):
            uri = c_wchar_p()
            call(it, number, byref(uri), kinds=(POINTER(c_wchar_p),))
            return uri.value or ''

        def outside(uri):
            if uri.startswith(('https://', 'http://')):
                webbrowser.open(uri)

        def going(sender, args):   # a link to another website opens in your normal browser
            uri = text(args, 3)
            if not uri.startswith((address, 'about:')):
                call(args, 8, 1, kinds=(w.BOOL,))
                outside(uri)

        def another(sender, args):
            call(args, 6, 1, kinds=(w.BOOL,))
            outside(text(args, 3))

        def there(sender, args):
            ok, why = w.BOOL(), c_int()
            call(args, 3, byref(ok), kinds=(c_void_p,))
            call(args, 4, byref(why), kinds=(c_void_p,))
            if not ok.value and why.value != 14:   # 14: that was a link that we stopped. Anything else: app.py didn't answer, and an empty see-through window is no use, so it tries again
                state['again'] = True
            quiet()

        def broke(sender, args):
            kind = c_int()
            call(args, 3, byref(kind), kinds=(c_void_p,))
            if kind.value == 0:   # all of Edge's part is gone
                state.update(control=None, page=None, mouse=None, code=1)
                user.PostMessageW(h, CLOSE, 0, 0)
            elif kind.value == 1:   # only the page
                state['again'] = True
        for number, iid, fn in ((7, '9adbe429-f36d-432b-9ddc-f8881fbd76e3', going), (15, 'd33a35bf-1c49-4f98-93ab-006e0533fe1c', there), (25, '79e0aea4-990b-42d9-aa1d-0fcc2e5bc7f1', broke), (44, 'd4c185fe-c81c-4989-97af-2d3fa7ab5651', another)):
            call(page, number, answer(iid, fn), byref(mark), kinds=(c_void_p, c_void_p))
        call(page, 27, HINTS, None, kinds=(c_wchar_p, c_void_p))
        call(page, 5, address + 'livechat', kinds=(c_wchar_p,))
        fit()
        quiet()
        if locked:
            locking(True)
        front = user.GetForegroundWindow()
        state.update(front=front, shown=True)
        call(control, 4, 1, kinds=(w.BOOL,))
        user.ShowWindow(h, 4)   # shows it, but doesn't make it the active window
        if not user.RegisterHotKey(h, 1, 0x4003, 0x43):   # Ctrl+Alt+C, once for every press
            tell(address, 'nokey')

    def got_engine(r, engine):
        if not engine:
            raise OSError(f"WebView2 didn't start: {(r or 0) & 0xffffffff:08x}")
        call(also(engine, '80a22ae3-be7c-4ce2-afe1-5a50056cdeeb'), 9, h, answer('02fab84b-1428-4fb7-ad45-1b2e64736184', got_control), kinds=(w.HWND, c_void_p))
    make = ctypes.WinDLL(window.runtime()).CreateWebViewEnvironmentWithOptionsInternal
    make.argtypes, make.restype = [ctypes.c_bool, c_int, c_wchar_p, c_void_p, c_void_p], ctypes.c_long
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
        code = main(sys.argv[1], sys.argv[2], int(sys.argv[sys.argv.index('--parent') + 1]) if '--parent' in sys.argv else 0, '--lock' in sys.argv)
    except Exception:
        traceback.print_exc()
        code = 3
    if sys.stderr:
        sys.stderr.flush()
    os._exit(code)   # WebView2 has threads of its own that can keep Python open
