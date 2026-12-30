"""Streamer.bot: a reward or an alert can start one of its actions, and DungeonClips knows which ones it starts by itself.

It goes over Streamer.bot's own WebSocket server, on this PC. There's nothing to fill in: the port, and the password if there is one,
come from Streamer.bot's own settings file. The password never goes to the page or to a log. DungeonClips changes nothing in Streamer.bot.
"""
import base64, contextlib, ctypes, hashlib, itertools, json, os, queue, threading, time
from ctypes import wintypes
from websockets.exceptions import WebSocketException
from websockets.sync.client import connect
from .find import Oops

EXE = os.environ.get('CLIPLINE_BOTEXE', '')   # only changed when testing
# the number of a trigger in Streamer.bot, for each alert here
EVENTS = {101: 'ev:follow', 102: 'ev:bits', 103: 'ev:sub', 104: 'ev:resub', 105: 'ev:gift', 106: 'ev:gift', 107: 'ev:raid'}
REDEEM, NONE = 112, '00000000-0000-0000-0000-000000000000'
now = {'state': 'off', 'why': '', 'version': '', 'actions': [], 'on': [], 'off': []}   # state: off, closed (Streamer.bot isn't open), no server, locked or on
line, numbers = {'ws': None, 'wait': {}}, itertools.count(1)
seen = {'stamp': None, 'does': {}}
wanted, bell = lambda: False, threading.Event()
found = lambda exe: None      # tells rewards.py where Streamer.bot is, so it can be opened later
log = lambda e: None


def running():
    """Where the Streamer.bot is that's open right now, or nothing."""
    k = ctypes.windll.kernel32
    k.OpenProcess.restype, k.OpenProcess.argtypes = wintypes.HANDLE, (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    ids, got = (wintypes.DWORD * 4096)(), wintypes.DWORD()
    ctypes.windll.psapi.EnumProcesses(ids, ctypes.sizeof(ids), ctypes.byref(got))
    for pid in ids[:got.value // 4]:
        h = k.OpenProcess(0x1000, False, pid)
        if not h:
            continue
        name, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        ok = k.QueryFullProcessImageNameW(ctypes.c_void_p(h), 0, name, ctypes.byref(n))
        k.CloseHandle(ctypes.c_void_p(h))
        if ok and os.path.basename(name.value).lower() == 'streamer.bot.exe':
            return name.value
    return ''


def data(exe, name):
    try:
        with open(os.path.join(os.path.dirname(exe), 'data', name), encoding='utf-8-sig') as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):   # it's saving right now
        return {}


def dial(exe):
    c = data(exe, 'settings.json').get('websockets') or {}
    host = str(c.get('address') or '127.0.0.1')
    host = '127.0.0.1' if host in ('0.0.0.0', 'localhost', '*', '+') else host
    end = str(c.get('endpoint') or '/')
    ws = connect(f"ws://{host}:{int(c.get('port') or 8080)}/{end.strip('/')}", open_timeout=3, close_timeout=1, proxy=None, max_size=32_000_000, compression=None)
    try:
        hello = json.loads(ws.recv(timeout=4))
        now['version'] = str((hello.get('info') or {}).get('version') or '')
        a = hello.get('authentication')
        if a:
            h = lambda t: base64.b64encode(hashlib.sha256(t.encode()).digest()).decode()
            ws.send(json.dumps({'request': 'Authenticate', 'id': 'in', 'authentication': h(h(str(c.get('authPassword') or '') + a['salt']) + a['challenge'])}))
            if json.loads(ws.recv(timeout=4)).get('status') != 'ok':
                raise PermissionError
        return ws
    except BaseException:
        ws.close()
        raise


def ask(kind, wait=6, **more):
    ws = line['ws']
    if not ws:
        raise Oops("Streamer.bot isn't connected right now.")
    rid, box = f'clipline-{next(numbers)}', queue.Queue(1)
    line['wait'][rid] = box
    try:
        ws.send(json.dumps({'request': kind, 'id': rid, **more}))
        d = box.get(timeout=wait)
    except queue.Empty:
        raise Oops("Streamer.bot didn't answer.")
    except (OSError, WebSocketException):
        raise Oops('Streamer.bot just closed.')
    finally:
        line['wait'].pop(rid, None)
    if d is None:
        raise Oops('Streamer.bot just closed.')
    if d.get('status') != 'ok':
        raise Oops(f"Streamer.bot said no: {d.get('error') or 'no reason'}"[:220])
    return d


def refresh():
    d = ask('GetActions')
    now['actions'] = sorted(({'id': str(a.get('id')), 'name': str(a.get('name') or '')[:120], 'group': str(a.get('group') or '')[:80], 'on': bool(a.get('enabled'))} for a in d.get('actions') or []), key=lambda a: (a['group'].lower(), a['name'].lower()))
    with contextlib.suppress(Oops):
        who = ask('GetBroadcaster')
        now.update({k: [str(x) for x in who.get(j) or []] for k, j in (('on', 'connected'), ('off', 'disconnected'))})


def own(exe=None):
    """What Streamer.bot starts by itself: the reward or the alert -> its actions. Its file has it, its server doesn't tell."""
    p = os.path.join(os.path.dirname(exe or EXE or where['exe']), 'data', 'actions.json')
    try:
        stamp = p, os.stat(p).st_mtime_ns
    except OSError:
        return seen['does']
    if stamp != seen['stamp']:
        out, d = {}, data(exe or EXE or where['exe'], 'actions.json')
        if not d:
            return seen['does']
        for a in d.get('actions') or []:
            for t in a.get('triggers') or [] if a.get('enabled') else []:
                if not t.get('enabled'):
                    continue
                rid = EVENTS.get(t.get('type')) or (str(t.get('rewardId') or '') if t.get('type') == REDEEM else '')
                if rid == NONE:   # every reward
                    rid = '*'
                if rid and all(x['id'] != a.get('id') for x in out.get(rid, [])):
                    out.setdefault(rid, []).append({'id': str(a.get('id')), 'name': str(a.get('name') or '')[:120]})
        seen.update(stamp=stamp, does=out)
    return seen['does']


where = {'exe': ''}


def does(rid):
    """The actions that Streamer.bot starts by itself for this reward or alert."""
    d = own()
    return [*d.get(rid, []), *([] if rid.startswith('ev:') else d.get('*', []))]


def run(action, item, test=False):
    """Starts an action, with the same words that Streamer.bot fills in for its own redeems."""
    n = int(item.get('amount') or 0)
    kind = str(item.get('reward') or '')
    args = {'user': item.get('name') or '', 'userName': (item.get('name') or '').lower(), 'rewardName': item.get('title') or '', 'rewardId': '' if kind.startswith('ev:') else kind, 'rewardCost': int(item.get('cost') or 0),
            'rawInput': item.get('said') or '', 'message': item.get('said') or '', 'amount': n, 'tier': item.get('tier') or '', 'isTest': bool(test), 'fromDungeonClips': True}
    more = {'ev:bits': 'bits', 'ev:raid': 'viewers', 'ev:gift': 'gifts', 'ev:resub': 'cumulative'}.get(kind)
    if more:
        args[more] = n
    if now['state'] == 'on' and all(a['id'] != action['id'] for a in now['actions']):
        refresh()
        if all(a['id'] != action['id'] for a in now['actions']):
            raise Oops(f'"{action["name"]}" isn\'t in Streamer.bot anymore.')
    ask('DoAction', action={'id': action['id']}, args=args)


def state():
    return {**{k: now[k] for k in ('state', 'why', 'version', 'actions', 'on', 'off')}, 'does': own() if where['exe'] or EXE else {}, 'can': bool(where['exe'])}


def hang_up():
    ws, line['ws'] = line['ws'], None
    for box in list(line['wait'].values()):
        with contextlib.suppress(queue.Full):
            box.put_nowait(None)
    if ws:
        with contextlib.suppress(Exception):
            ws.close()


def hear(ws):
    try:
        for text in ws:
            m = json.loads(text)
            box = line['wait'].get(m.get('id'))
            if box:
                with contextlib.suppress(queue.Full):
                    box.put_nowait(m)
            elif (m.get('event') or {}).get('source') == 'Application':   # you changed an action over there
                threading.Thread(target=quietly, args=(refresh,), daemon=True).start()
    except (OSError, ValueError, WebSocketException):
        pass
    finally:
        if line['ws'] is ws:
            hang_up()
        bell.set()


def quietly(fn, *a):
    try:
        fn(*a)
    except Oops:
        pass
    except Exception as e:
        log(e)


def keep():
    """Stays connected for as long as Streamer.bot is open. Without it, this only looks every few seconds if it's there."""
    while True:
        try:
            if not wanted():
                if line['ws']:
                    hang_up()
                now.update(state='off', why='')
            elif not line['ws']:
                exe = EXE or running()
                if not exe:
                    now.update(state='closed', why='')
                else:
                    if exe != where['exe']:
                        where['exe'] = exe
                        found(exe)
                    ws = dial(exe)
                    line['ws'] = ws
                    threading.Thread(target=hear, args=(ws,), daemon=True).start()
                    refresh()
                    with contextlib.suppress(Oops):
                        ask('Subscribe', events={'Application': ['ActionAdded', 'ActionUpdated', 'ActionDeleted']})
                    now.update(state='on', why='')
        except PermissionError:
            now.update(state='locked', why="Streamer.bot didn't take its own password. Close it and open it again.")
        except (OSError, WebSocketException, Oops):
            hang_up()
            now.update(state='no server', why='')
        except Exception as e:
            hang_up()
            now.update(state='no server', why='')
            log(e)
        bell.wait(5)
        bell.clear()


def open_it():
    if running():
        raise Oops('Streamer.bot is open already. Look next to the clock.')
    if not where['exe'] or os.path.basename(where['exe']).lower() != 'streamer.bot.exe' or not os.path.isfile(where['exe']):
        raise Oops("DungeonClips doesn't know where Streamer.bot is yet. Open it yourself one time.")
    os.startfile(where['exe'], cwd=os.path.dirname(where['exe']))
    bell.set()
