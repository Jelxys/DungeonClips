"""Your avatar in VTube Studio. DungeonClips can press its hotkeys, and turn an expression off again.

VTube Studio asks you one time if DungeonClips may do this. After that it knows DungeonClips by a token, which gets locked like the Buffer key.
"""
import base64, contextlib, itertools, json, os, threading, time
from websockets.exceptions import WebSocketException
from websockets.sync.client import connect
from . import store
from .find import Oops

WHERE = os.environ.get('CLIPLINE_VTS', 'ws://127.0.0.1:8001')   # only changed when testing
KEY = 'avatar.key'
ME = {'pluginName': 'DungeonClips', 'pluginDeveloper': 'Nebbi and Jelxys'}
CLOSED = "VTube Studio isn't answering. Is it open, and is Start API on in its settings?"
lock, numbers = threading.RLock(), itertools.count(1)
line = {'ws': None}
now = {'state': 'off', 'why': '', 'model': '', 'hotkeys': [], 'faces': []}   # state: off, asking, on or closed
timers = {}     # expression file -> the timer that turns it off again
log = lambda e: None
hidden = set()  # expressions that only do something as part of a move
more = []       # what else gets looked at every few seconds


class Gone(Oops):
    """VTube Studio is closed."""


def close():
    ws, line['ws'] = line['ws'], None
    if ws:
        with contextlib.suppress(Exception):
            ws.close()


def pack(kind, data=None):
    rid = f'clipline-{next(numbers)}'
    return rid, json.dumps({'apiName': 'VTubeStudioPublicAPI', 'apiVersion': '1.0', 'requestID': rid, 'messageType': kind, 'data': data or {}})


def talk(ws, kind, data=None, wait=5):
    rid, text = pack(kind, data)
    ws.send(text)
    end = time.time() + wait
    while True:
        m = json.loads(ws.recv(timeout=max(.05, end - time.time())))
        if m.get('requestID') == rid:
            break
    if m.get('messageType') == 'APIError':
        e = m.get('data') or {}
        raise Refused(e.get('errorID'), str(e.get('message') or 'no reason'))
    return m.get('data') or {}


class Refused(Exception):
    def __init__(self, number, said):
        super().__init__(said)
        self.number = number


def dial():
    return connect(WHERE, open_timeout=3, close_timeout=1, proxy=None, max_size=8_000_000)


def ask(kind, data=None):
    """One question to VTube Studio. It connects and says who it is first, if that didn't happen yet."""
    token = store.open_up(KEY)
    if not token:
        raise Oops('Connect VTube Studio first.')
    with lock:
        try:
            if not line['ws']:
                ws = dial()
                try:
                    ok = talk(ws, 'AuthenticationRequest', {**ME, 'authenticationToken': token})
                except BaseException:
                    ws.close()
                    raise
                if not ok.get('authenticated'):
                    ws.close()
                    store.lock_up(KEY, '')
                    now.update(state='off', why="VTube Studio doesn't know DungeonClips anymore. Connect it again.", hotkeys=[], faces=[], model='')
                    raise Oops(now['why'])
                line['ws'] = ws
            return talk(line['ws'], kind, data)
        except Refused as e:
            if e.number in (8, 50):   # you took the permission away. The next question finds out for sure
                close()
            raise Oops(f'VTube Studio said no: {str(e)[:200]}')
        except (OSError, WebSocketException, ValueError) as e:   # a timeout is an OSError too
            close()
            if now['state'] != 'asking':
                now['state'] = 'closed'
            raise Gone(CLOSED) from e


def second():
    """One more line to VTube Studio, for what has to go fast. Whoever asks for it closes it."""
    try:
        ws = dial()
        try:
            ok = talk(ws, 'AuthenticationRequest', {**ME, 'authenticationToken': store.open_up(KEY) or ''})
            if not ok.get('authenticated'):
                raise Oops('Connect VTube Studio first.')
            return ws
        except BaseException:
            ws.close()
            raise
    except Refused as e:
        raise Oops(f'VTube Studio said no: {str(e)[:200]}')
    except (OSError, WebSocketException, ValueError) as e:
        raise Gone(CLOSED) from e


def start_asking():
    """Asks for permission. VTube Studio shows you a window with Allow and Deny."""
    if now['state'] == 'asking':
        return
    if store.open_up(KEY):
        look()
        return
    now.update(state='asking', why='')
    threading.Thread(target=_ask_permission, daemon=True).start()


def _ask_permission():
    try:
        try:
            ws = dial()
        except TimeoutError:
            raise OSError
        try:
            icon = os.path.join(store.HERE, 'parts', 'icon128.png')
            pic = {}
            if os.path.exists(icon):
                with open(icon, 'rb') as f:
                    pic = {'pluginIcon': base64.b64encode(f.read()).decode()}
            token = talk(ws, 'AuthenticationTokenRequest', {**ME, **pic}, 180)['authenticationToken']
        finally:
            ws.close()
        if now['state'] != 'asking':   # you pressed Cancel in the meantime
            return
        store.lock_up(KEY, token)
        now['state'] = 'closed'
        look()
    except Refused as e:
        now.update(state='off', why='You pressed Deny in VTube Studio. Press Connect to be asked again.' if e.number == 50 else f'VTube Studio said no: {str(e)[:200]}')
    except TimeoutError:
        now.update(state='off', why="Nobody pressed Allow in VTube Studio. Press Connect to be asked again.")
    except (OSError, WebSocketException, ValueError, KeyError):
        now.update(state='off', why=CLOSED)
    except Oops as e:
        now.update(why=str(e))
    except Exception as e:
        log(e)
        now.update(state='off', why="That didn't work. Try it again.")


def forget():
    with lock:
        for f in list(timers):
            back(f)
        close()
        store.lock_up(KEY, '')
        now.update(state='off', why='', model='', hotkeys=[], faces=[])


def look():
    """Which model you have on, what it can do, and which expressions are on."""
    h = ask('HotkeysInCurrentModelRequest')
    keys = [{'id': str(k.get('hotkeyID') or ''), 'name': str(k.get('name') or ''), 'type': str(k.get('type') or ''), 'file': str(k.get('file') or ''), 'what': str(k.get('description') or '')} for k in h.get('availableHotkeys') or [] if k.get('type') != 'Unset']
    e = ask('ExpressionStateRequest', {'details': False})
    faces = [{'file': str(x.get('file') or ''), 'name': str(x.get('name') or ''), 'on': bool(x.get('active'))} for x in e.get('expressions') or []]
    if store.open_up(KEY):
        now.update(state='on', why='', model=str(h.get('modelName') or '') if h.get('modelLoaded') else '', hotkeys=keys, faces=faces)


def keep():
    """Looks every few seconds, so a new model or an expression that you turned on yourself shows up."""
    while True:
        if store.open_up(KEY) and now['state'] != 'asking':
            try:
                look()
                for f in more:
                    f()
            except Oops:
                pass
            except Exception as e:
                log(e)
        time.sleep(4)


def express(file, on):
    ask('ExpressionActivationRequest', {'expressionFile': file, 'fadeTime': .4, 'active': on})
    for x in now['faces']:
        if x['file'] == file:
            x['on'] = on
    if not on:
        t = timers.pop(file, None)
        if t:
            t.cancel()


def back(file):
    """Turns an expression off after its time is up."""
    t = timers.pop(file, None)
    if t:
        t.cancel()
    with contextlib.suppress(Oops):
        express(file, False)


def find(h):
    """The hotkey on the model you have on now. Another model can have one with the same name."""
    have = now['hotkeys']
    return next((k for k in have if h.get('id') and k['id'] == h['id']), None) or next((k for k in have if h.get('name') and k['name'].lower() == h['name'].lower()), None)


def fire(h, secs):
    """Presses a hotkey. With secs, an expression goes off again by itself. Gives back what went wrong, in words."""
    try:
        if not now['hotkeys']:
            look()
        k = find(h)
        if not k:
            return f'{now["model"] or "Your model"} has no hotkey called "{h.get("name") or "that"}"'
        if k['type'] == 'ToggleExpression' and k['file'] and secs:
            f = k['file']
            on = any(x.get('active') for x in ask('ExpressionStateRequest', {'details': False, 'expressionFile': f}).get('expressions') or [])
            if not on:   # it's a toggle, so pressing it twice would turn it off. A second redeem only makes it last longer
                ask('HotkeyTriggerRequest', {'hotkeyID': k['id']})
            old = timers.pop(f, None)
            if old:
                old.cancel()
            t = timers[f] = threading.Timer(secs, back, (f,))
            t.daemon = True
            t.start()
        else:
            ask('HotkeyTriggerRequest', {'hotkeyID': k['id']})
        return ''
    except Oops as e:
        return str(e)


def undo(h):
    """Your switch went off, so the expression goes off too, if it's on."""
    def go():
        with contextlib.suppress(Oops):
            k = find(h)
            if k and k['type'] == 'ToggleExpression' and k['file'] and any(x['file'] == k['file'] and x['on'] for x in now['faces']):
                express(k['file'], False)
    if now['state'] == 'on':
        threading.Thread(target=go, daemon=True).start()


def plain():
    """Every expression off."""
    look()
    for x in list(now['faces']):
        if x['on']:
            express(x['file'], False)


def stop():
    """DungeonClips closes, so nobody is there anymore to turn these off later."""
    for f in list(timers):
        back(f)
    with lock:
        close()


def state():
    return {**now, 'faces': [f for f in now['faces'] if f['file'] not in hidden], 'back': list(timers)}
