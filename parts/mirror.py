"""Your avatar in the preview of the Rewards tab. It's a small picture of VTube Studio's window that Windows makes, so VTube Studio doesn't notice it."""
import ctypes, struct, threading, time
from ctypes import POINTER, byref, c_int, c_void_p, wintypes as w
import numpy as np
from . import moves

user, gdi = ctypes.WinDLL('user32'), ctypes.WinDLL('gdi32')
for f, r, a in ((user.PrintWindow, w.BOOL, [w.HWND, w.HDC, w.UINT]), (user.GetClientRect, w.BOOL, [w.HWND, POINTER(w.RECT)]), (user.IsIconic, w.BOOL, [w.HWND]), (user.FindWindowW, w.HWND, [w.LPCWSTR, w.LPCWSTR]),
                (user.SetThreadDpiAwarenessContext, c_void_p, [c_void_p]), (gdi.CreateCompatibleDC, w.HDC, [w.HDC]), (gdi.DeleteDC, w.BOOL, [w.HDC]), (gdi.DeleteObject, w.BOOL, [w.HGDIOBJ]), (gdi.SelectObject, w.HGDIOBJ, [w.HDC, w.HGDIOBJ]),
                (gdi.CreateDIBSection, w.HBITMAP, [w.HDC, c_void_p, w.UINT, POINTER(c_void_p), w.HANDLE, w.DWORD]), (gdi.SetStretchBltMode, c_int, [w.HDC, c_int]), (gdi.StretchBlt, w.BOOL, [w.HDC, *[c_int] * 4, w.HDC, *[c_int] * 4, w.DWORD])):
    f.restype, f.argtypes = r, a
TALL = 600   # how high the picture is, at most
lock = threading.Lock()
pages, spot, asked = {}, {'t': 0, 'box': None}, {'t': 0, 'on': False}


class Page:
    """A picture in memory that Windows can draw on."""
    def __init__(self, wide, high):
        self.size, self.dc, at = (wide, high), gdi.CreateCompatibleDC(None), c_void_p()
        self.map = gdi.CreateDIBSection(self.dc, struct.pack('<IiiHHIIiiII', 40, wide, -high, 1, 32, 0, 0, 0, 0, 0, 0), 0, byref(at), None, 0)
        if not self.map:
            gdi.DeleteDC(self.dc)
            raise OSError('no room for the picture')
        self.was = gdi.SelectObject(self.dc, self.map)
        self.dots = np.ctypeslib.as_array(ctypes.cast(at, POINTER(ctypes.c_ubyte)), (high, wide, 4))

    def drop(self):
        self.dots = None
        gdi.SelectObject(self.dc, self.was)
        gdi.DeleteObject(self.map)
        gdi.DeleteDC(self.dc)


def page(name, wide, high):
    p = pages.get(name)
    if not p or p.size != (wide, high):
        if p:
            pages.pop(name).drop()
        p = pages[name] = Page(wide, high)
    return p


def frame():
    """Which part of the window your avatar is in, from 0 to 1. It stays the same while your avatar only moves a bit."""
    if time.time() - spot['t'] > 2 and not moves.body.on:
        spot['t'] = time.time()
        try:
            new = moves.box()
        except Exception:   # VTube Studio isn't connected. Then you see the whole window
            new = None
        old = spot['box']
        if not new or not old or max(abs(a - b) for a, b in zip(new, old)) > .05:
            spot['box'] = new
    return spot['box'] or (0, 0, 1, 1)


def shot():
    """The picture for the preview: its size, the color behind your avatar, and then the dots. Or it says in words why there isn't one."""
    asked['t'] = time.time()
    with lock:
        if not asked['on']:
            asked['on'] = True
            threading.Thread(target=rest, daemon=True).start()
        was = user.SetThreadDpiAwarenessContext(c_void_p(-4))
        try:
            h, r = user.FindWindowW('UnityWndClass', 'VTube Studio'), w.RECT()
            if not h:
                return 'Open VTube Studio to see your model here.'
            if user.IsIconic(h):
                return "VTube Studio is minimized. Open its window to see your model here. It can stay behind other windows."
            if not user.GetClientRect(h, byref(r)) or r.right < 50 or r.bottom < 50:
                return 'VTube Studio has no picture right now.'
            big = page('big', r.right, r.bottom)
            if not user.PrintWindow(h, big.dc, 3):
                return 'VTube Studio has no picture right now.'
            a, b, c, d = frame()
            x, y = int(a * r.right), int(b * r.bottom)
            wide, high = max(40, int((c - a) * r.right)), max(40, int((d - b) * r.bottom))
            k = min(1, TALL / high, TALL * 1.8 / wide)
            small = page('small', max(1, round(wide * k)), max(1, round(high * k)))
            gdi.SetStretchBltMode(small.dc, 4)
            gdi.StretchBlt(small.dc, 0, 0, *small.size, big.dc, x, y, wide, high, 0xCC0020)
            one, two = big.dots[3, 3, 2::-1].tolist(), big.dots[3, -4, 2::-1].tolist()
            flat = max(abs(p - q) for p, q in zip(one, two)) < 5   # one color behind your avatar, so the page can take it away
            dots = small.dots[..., [2, 1, 0, 3]]
            dots[..., 3] = 255
            return struct.pack('<HHBBBB', *small.size, flat, *one) + dots.tobytes()
        finally:
            user.SetThreadDpiAwarenessContext(c_void_p(was))


def rest():
    """When nobody looks at it anymore, the big picture can go."""
    while time.time() - asked['t'] < 10:
        time.sleep(3)
    with lock:
        asked['on'] = False
        while pages:
            pages.popitem()[1].drop()
