"""DungeonClips's name and logo in the taskbar, also when you pin it there. Without this, Windows pins the program that the window runs in: Python or Chrome. That has the wrong logo, and it doesn't open DungeonClips."""
import ctypes, os, sys, urllib.parse, uuid
from ctypes import POINTER, WINFUNCTYPE, byref, c_long, c_void_p, c_wchar_p, wintypes as w

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
START, LOGO, NAME, ID = 2, 3, 4, 5   # Windows' own numbers for what a window can say about itself
KEYS = uuid.UUID('9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3').bytes_le


class Key(ctypes.Structure):
    _fields_ = [('group', ctypes.c_char * 16), ('number', w.DWORD)]


class Value(ctypes.Structure):
    _fields_ = [('kind', ctypes.c_ushort), ('empty', ctypes.c_ushort * 3), ('text', c_wchar_p), ('more', c_void_p)]


user = ctypes.WinDLL('user32', use_last_error=True)   # our own copy, so window.py keeps its own rules
EACH = WINFUNCTYPE(w.BOOL, w.HWND, c_void_p)
user.EnumWindows.argtypes = (EACH, c_void_p)
user.GetWindowThreadProcessId.argtypes = (w.HWND, c_void_p)
user.IsWindowVisible.argtypes = (w.HWND,)
user.GetClassNameW.argtypes = (w.HWND, c_wchar_p, ctypes.c_int)
shell = ctypes.WinDLL('shell32')
shell.SHGetPropertyStoreForWindow.argtypes, shell.SHGetPropertyStoreForWindow.restype = (w.HWND, ctypes.c_char_p, c_void_p), c_long
ole = ctypes.WinDLL('ole32')


def name(address):
    """What Windows calls DungeonClips. A test copy gets another one, or it would share a button with the real one."""
    port = urllib.parse.urlsplit(address).port
    return 'DungeonClips.App' if port == 8793 else f'DungeonClips.App.{port}'


def says(address):
    logo = next((p for p in (os.path.join(HERE, f) for f in ('DungeonClips.ico',)) if os.path.exists(p)), '')
    python = os.path.join(os.path.dirname(sys.executable), 'pythonw.exe')
    # the ID has to come last, because that's when the taskbar looks at the others
    return [(START, f'"{python}" "{os.path.join(HERE, "DungeonClips.pyw")}"'), (LOGO, logo + ',0'), (NAME, 'DungeonClips'), (ID, name(address))]


def talk(h, what):
    """Opens what Windows knows about this window, and hands it to what(). It's fine from another program too."""
    ours = ole.CoInitializeEx(None, 0) >= 0   # window.py has done this already, in its own way
    box = c_void_p()
    try:
        if shell.SHGetPropertyStoreForWindow(h, uuid.UUID('886d8eeb-8cf2-4446-8d02-cdba1dbdcf99').bytes_le, byref(box)) < 0:
            return None

        def call(number, *args, kinds=()):
            fn = ctypes.cast(ctypes.cast(box, POINTER(c_void_p))[0], POINTER(c_void_p))[number]
            return WINFUNCTYPE(c_long, c_void_p, *kinds)(fn)(box, *args)
        try:
            return what(call)
        finally:
            call(2)
    finally:
        if ours:
            ole.CoUninitialize()


def read(h):
    def look(call):
        out = {}
        for n in (START, LOGO, NAME, ID):
            v = Value()
            if call(5, byref(Key(KEYS, n)), byref(v), kinds=(c_void_p, c_void_p)) >= 0 and v.kind == 31:
                out[n] = v.text
            ole.PropVariantClear(byref(v))
        return out
    return talk(h, look) or {}


def wear(h, address):
    """True when the window has DungeonClips's name and logo."""
    want = says(address)

    def put(call):
        return all([call(6, byref(Key(KEYS, n)), byref(Value(kind=31, text=t)), kinds=(c_void_p, c_void_p)) >= 0 for n, t in want])
    return read(h) == dict(want) or bool(talk(h, put))


def bare(h):
    """Windows wants this back before the window closes."""
    def off(call):
        for n in (START, LOGO, NAME, ID):
            call(6, byref(Key(KEYS, n)), byref(Value()), kinds=(c_void_p, c_void_p))
    talk(h, off)


def windows(pid):
    """The windows of a browser that DungeonClips opened."""
    out = []

    @EACH
    def one(h, _):
        whose, kind = w.DWORD(), ctypes.create_unicode_buffer(40)
        user.GetWindowThreadProcessId(h, byref(whose))
        user.GetClassNameW(h, kind, 40)
        if whose.value == pid and user.IsWindowVisible(h) and kind.value == 'Chrome_WidgetWin_1':
            out.append(h)
        return True
    user.EnumWindows(one, None)
    return out
