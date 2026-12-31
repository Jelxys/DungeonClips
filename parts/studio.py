"""The Studio: OBS inside DungeonClips. The real OBS does all of the work, and DungeonClips is its remote control.

It uses the remote control that OBS has built in (obs-websocket, OBS 28 or newer). It only listens while the Studio tab is open, or while a phone uses the remote. Your stream doesn't need
DungeonClips: when it closes, OBS just goes on.
"""
import base64, collections, contextlib, ctypes, hashlib, itertools, json, os, queue, subprocess, threading, time
from ctypes import wintypes
from websockets.exceptions import WebSocketException
from websockets.sync.client import connect
from . import store
from .find import Oops

HOME = os.environ.get('CLIPLINE_OBSHOME') or os.path.join(os.environ.get('APPDATA', ''), 'obs-studio')   # only changed when testing
EXE = os.environ.get('CLIPLINE_OBSBIN', '')                                                             # this too
ARGS = os.environ.get('CLIPLINE_OBSARGS', '')
EVENTS, METERS = (1 << 11) - 1, 1 << 16   # everything that changes now and then, and how loud it is 20 times a second
log = lambda e: None
bell, numbers = threading.Condition(), itertools.count(1)
line = {'ws': None, 'wait': {}, 'end': True, 'pid': 0, 'film': ''}
lately = collections.deque(maxlen=30)   # how many pictures were late, for the last half minute
seen = {'at': 0.0, 'here': 0, 'thread': None}
BLANK = {'state': 'closed', 'why': '', 'collection': '', 'scenes': [], 'program': '', 'preview': '', 'studio': False, 'transitions': [], 'transition': '', 'sounds': [], 'stream': False, 'starting': '', 'streamed': 0, 'record': False, 'paused': False, 'cam': None, 'stats': {}, 'size': [1920, 1080], 'version': '', 'trouble': None, 'trans': {}, 'move': None, 'shown': False}
now, tick, levels = dict(BLANK), {'n': 0, 'l': 0}, {}
todo = threading.Event()   # something changed that needs a fresh look


class No(Oops):
    """OBS said no to one question."""


def say(**k):
    with bell:
        now.update(k)
        tick['n'] += 1
        bell.notify_all()


# ---------- TALKING TO OBS ----------
def way_in():
    """The port and the password that OBS wrote down on this PC. The password only goes back to OBS."""
    try:
        with open(os.path.join(HOME, 'plugin_config', 'obs-websocket', 'config.json'), encoding='utf-8-sig') as f:
            c = json.load(f)
    except (OSError, ValueError):
        return None
    return c


def running():
    """The number of the OBS that is open, or 0."""
    want = os.path.normcase(os.path.abspath(EXE)) if EXE else ''
    k = ctypes.windll.kernel32
    ids, got = (wintypes.DWORD * 4096)(), wintypes.DWORD()
    ctypes.windll.psapi.EnumProcesses(ids, ctypes.sizeof(ids), ctypes.byref(got))
    for pid in ids[:got.value // 4]:
        h = k.OpenProcess(0x1000, False, pid)
        if not h:
            continue
        name, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        ok = k.QueryFullProcessImageNameW(ctypes.c_void_p(h), 0, name, ctypes.byref(n))
        k.CloseHandle(ctypes.c_void_p(h))
        if ok and (os.path.normcase(name.value) == want if want else name.value.lower().endswith('\\obs64.exe')):
            return pid
    return 0


def dial():
    c = way_in()
    if not c or not c.get('server_enabled'):
        raise Oops('off')
    ws = connect(f"ws://127.0.0.1:{int(c.get('server_port') or 4455)}", open_timeout=2, close_timeout=1, proxy=None, max_size=32_000_000, compression=None)
    try:
        hello = json.loads(ws.recv(timeout=4))['d']
        me = {'rpcVersion': 1, 'eventSubscriptions': EVENTS | METERS}
        if 'authentication' in hello:
            h, a = lambda t: base64.b64encode(hashlib.sha256(t.encode()).digest()).decode(), hello['authentication']
            me['authentication'] = h(h(str(c.get('server_password') or '') + a['salt']) + a['challenge'])
        ws.send(json.dumps({'op': 1, 'd': me}))
        if json.loads(ws.recv(timeout=4)).get('op') != 2:
            raise ValueError
        return ws
    except BaseException:
        ws.close()
        raise


def ask(kind, wait=6, **data):
    ws = line['ws']
    if not ws:
        raise Oops("OBS isn't open.")
    rid, box = str(next(numbers)), queue.Queue(1)
    line['wait'][rid] = box
    try:
        ws.send(json.dumps({'op': 6, 'd': {'requestType': kind, 'requestId': rid, 'requestData': data}}))
        d = box.get(timeout=wait)
    except queue.Empty:
        raise Oops("OBS didn't answer. Is a window of it waiting for you?")
    except (OSError, WebSocketException):
        raise Oops('OBS just closed.')
    finally:
        line['wait'].pop(rid, None)
    if d is None:
        raise Oops('OBS just closed.')
    if not d['requestStatus']['result']:
        raise No(f"OBS said no: {d['requestStatus'].get('comment') or 'no reason'}"[:220])
    return d.get('responseData') or {}


def hear(ws):
    """Everything that OBS sends: answers, and what changed. This may never wait for an answer itself."""
    try:
        for text in ws:
            m = json.loads(text)
            d = m['d']
            if m['op'] == 7:
                box = line['wait'].get(d['requestId'])
                if box:
                    with contextlib.suppress(queue.Full):
                        box.put_nowait(d)
            elif m['op'] == 5:
                happened(d['eventType'], d.get('eventData') or {})
    except (OSError, WebSocketException, ValueError, KeyError):
        pass
    finally:
        if line['ws'] is ws:
            hang_up()


def hang_up():
    ws, line['ws'] = line['ws'], None
    for box in list(line['wait'].values()):
        with contextlib.suppress(queue.Full):
            box.put_nowait(None)
    levels.clear()
    if ws:
        with contextlib.suppress(Exception):
            ws.close()
        say(**{**BLANK, 'why': now['why']})


def happened(what, d):
    if what == 'InputVolumeMeters':
        with bell:
            levels.clear()
            for x in d['inputs']:
                levels[x['inputName']] = round(max((c[1] for c in x['inputLevelsMul']), default=0), 4)
            tick['l'] += 1
            bell.notify_all()
    elif what == 'CurrentProgramSceneChanged':
        say(program=d['sceneName'])
    elif what == 'CurrentPreviewSceneChanged':
        say(preview=d['sceneName'])
    elif what == 'CurrentSceneTransitionChanged':
        say(transition=d['transitionName'])
        todo.set()
    elif what == 'CurrentSceneTransitionDurationChanged':
        todo.set()
    elif what == 'SceneTransitionStarted':
        threading.Thread(target=moved, args=(next(numbers),), daemon=True).start()
    elif what in ('InputMuteStateChanged', 'InputVolumeChanged'):
        new = {'mute': d['inputMuted']} if 'inputMuted' in d else {'db': round(d['inputVolumeDb'], 1)}
        say(sounds=[{**s, **new} if s['name'] == d['inputName'] else s for s in now['sounds']])
    elif what == 'StreamStateChanged':
        state = d['outputState'].rsplit('_', 1)[-1].lower()   # starting, started, stopping, stopped, reconnecting, reconnected
        if state == 'stopped' and line['end'] is False:   # nobody asked for that
            say(trouble={'n': next(numbers), 'say': "Your stream didn't start. OBS couldn't reach it. Check your internet, and the stream key in OBS." if now['starting'] == 'starting' else 'Your stream stopped by itself. OBS lost the connection.'})
        if state in ('starting', 'stopping'):
            line['end'] = state == 'stopping'
        say(stream=d['outputActive'], starting=state if state in ('starting', 'stopping', 'reconnecting') else '')
    elif what == 'RecordStateChanged':
        state = d['outputState'].rsplit('_', 1)[-1].lower()
        say(record=d['outputActive'] or state == 'paused', paused=state == 'paused', **({'saved': os.path.basename(d['outputPath'])} if d.get('outputPath') and state == 'stopped' else {}))
    elif what == 'VirtualcamStateChanged':
        say(cam=d['outputActive'])
    elif what == 'ExitStarted':
        say(why='')
    elif what in ('SceneListChanged', 'SceneNameChanged', 'SceneCreated', 'SceneRemoved', 'StudioModeStateChanged', 'InputCreated', 'InputRemoved', 'InputNameChanged', 'CurrentSceneCollectionChanged', 'CurrentProfileChanged'):
        todo.set()


def moved(n):
    """OBS goes to another scene. The pictures here are of a scene and not of what goes out, so the page plays the transition itself."""
    try:
        t, to = now['trans'], ask('GetCurrentProgramScene')['currentProgramSceneName']
        if not t.get('ms'):
            return
        say(move={'n': n, **t})
        if t['film']:
            time.sleep(t['point'] / 1000)
        if now['move'] and now['move']['n'] == n:
            say(program=to)
    except Oops:
        pass   # the scene still changes when OBS says that it's done


def transition():
    """What the transition looks like: a film with its moment to switch, or how long it takes."""
    t = ask('GetCurrentSceneTransition')
    c, film = t.get('transitionSettings') or {}, ''
    if t.get('transitionKind') == 'obs_stinger_transition':
        p = str(c.get('path') or '')
        if p.lower().endswith(('.webm', '.mp4', '.mov')) and not c.get('track_matte_enabled') and os.path.isfile(p) and os.path.getsize(p) < 200_000_000:
            film = p
    line['film'] = film
    point = float(c.get('transition_point') or 0)
    if c.get('tp_type') == 1:   # it's a frame
        point *= 1000 / 60
    ms = 0 if t.get('transitionKind') == 'cut_transition' else int(t.get('transitionDuration') or 300)
    return {'film': f'{os.stat(film).st_mtime_ns:x}{len(film)}' if film else '', 'point': min(20000, max(0, point)), 'ms': min(20000, ms)}


def look():
    """All of it again. For after connecting, and when the scenes or sounds aren't the same ones anymore."""
    s, v, tr = ask('GetSceneList'), ask('GetVideoSettings'), ask('GetSceneTransitionList')
    st, rec = ask('GetStreamStatus'), ask('GetRecordStatus')
    try:
        cam = ask('GetVirtualCamStatus')['outputActive']
    except No:
        cam = None   # it isn't installed
    out = []
    for i in ask('GetInputList')['inputs']:
        with contextlib.suppress(No):   # a picture has no sound
            out.append({'name': i['inputName'], 'mute': ask('GetInputMute', inputName=i['inputName'])['inputMuted'], 'db': round(ask('GetInputVolume', inputName=i['inputName'])['inputVolumeDb'], 1)})
    say(trans=transition())
    say(state='on', why='', collection=ask('GetSceneCollectionList')['currentSceneCollectionName'], scenes=[x['sceneName'] for x in reversed(s['scenes'])], program=s.get('currentProgramSceneName') or '', preview=s.get('currentPreviewSceneName') or '', studio=ask('GetStudioModeEnabled')['studioModeEnabled'],
        transitions=[t['transitionName'] for t in tr['transitions']], transition=tr.get('currentSceneTransitionName') or '', sounds=out, size=[v['baseWidth'], v['baseHeight']],
        stream=st['outputActive'], streamed=st['outputDuration'], record=rec['outputActive'], paused=rec['outputPaused'], cam=cam)


def numbers_now():
    s, st, rec = ask('GetStats'), ask('GetStreamStatus'), ask('GetRecordStatus')
    late, whole = s['renderSkippedFrames'], s['renderTotalFrames']
    if lately and (whole < lately[-1][1] or late < lately[-1][0]):
        lately.clear()
    lately.append((late, whole))   # OBS counts from its start, and starting is always a bit slow
    say(streamed=st['outputDuration'], recorded=rec['outputDuration'], shown=visible(), stats={
        'cpu': round(s['cpuUsage'], 1), 'fps': round(s['activeFps']), 'late': late - lately[0][0], 'all': whole - lately[0][1], 'lost': st['outputSkippedFrames'], 'sent': st['outputTotalFrames'], 'bytes': st['outputBytes'],
        'busy': round(st.get('outputCongestion') or 0, 2), 'room': round(s['availableDiskSpace'] / 1024, 1), 'took': round(s['averageFrameRenderTime'], 1)})


def keep():
    """Runs while somebody looks at the Studio, and a few seconds longer."""
    while True:
        with bell:
            if not seen['here'] and time.time() - seen['at'] > 8:
                hang_up()
                seen['thread'] = None
                return
        try:
            if not line['ws']:
                if not running():
                    if now['state'] != 'closed' or now['why']:
                        say(**BLANK)
                    time.sleep(1)
                    continue
                try:
                    line['ws'] = ws = dial()
                except Oops:
                    say(**{**BLANK, 'state': 'off'})
                    time.sleep(2)
                    continue
                except (OSError, WebSocketException, ValueError, KeyError):
                    if now['state'] != 'waiting':
                        say(**{**BLANK, 'state': 'waiting'})
                    time.sleep(1)
                    continue
                line['pid'] = running()
                lately.clear()
                threading.Thread(target=hear, args=(ws,), daemon=True).start()
                v = ask('GetVersion')
                say(version=v['obsVersion'])
                todo.set()
            if todo.is_set():
                todo.clear()
                look()
            numbers_now()
            todo.wait(1)
        except No:   # OBS is busy with something, like loading other scenes
            todo.set()
            time.sleep(.5)
        except Oops:
            time.sleep(1)
        except Exception as e:
            log(e)
            time.sleep(2)


def wake():
    """Somebody wants to know about OBS. It stays on the line for as long as they keep asking. True means that it only starts now."""
    with bell:
        seen['at'], new = time.time(), not seen['thread']
        if new:
            seen['thread'] = threading.Thread(target=keep, daemon=True)
            seen['thread'].start()
        return new


def watch(send, leaving):
    """One open Studio tab. It gets everything one time, and after that only what's new."""
    with bell:
        seen['here'] += 1
        wake()
    n = l = -1
    last = 0
    try:
        while not leaving.is_set():
            with bell:
                bell.wait_for(lambda: tick['n'] != n or tick['l'] != l, 5)
                full, l, loud = tick['n'] != n, tick['l'], dict(levels)
                n = tick['n']
                out = json.dumps(now) if full else ''
            send(f'data: {out}\n\n' if full else f'event: l\ndata: {json.dumps(loud)}\n\n')
            if not full:   # 15 times a second is enough for a meter
                time.sleep(max(0, .066 - (time.time() - last)))
                last = time.time()
    finally:
        with bell:
            seen['here'] -= 1
            seen['at'] = time.time()


def shot(which, wide):
    """What a scene looks like right now, as a small JPEG."""
    name = now['preview'] if which == 'preview' else now['program']
    if not name or now['state'] != 'on':
        return None
    w, h = now['size']
    wide = min(1280, w, max(160, wide))
    try:
        d = ask('GetSourceScreenshot', wait=3, sourceName=name, imageFormat='jpg', imageWidth=wide, imageHeight=max(8, round(wide * h / w)), imageCompressionQuality=70)
        return base64.b64decode(d['imageData'].split(',', 1)[1])
    except Oops:
        return None


# ---------- THE BUTTONS ----------
def find_it():
    if EXE:
        return EXE
    import winreg
    places = [os.path.join(os.environ.get(p, ''), 'obs-studio') for p in ('ProgramFiles', 'ProgramW6432')]
    with contextlib.suppress(OSError), winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\OBS Studio') as k:
        places.insert(0, winreg.QueryValue(k, None))
    with contextlib.suppress(OSError), winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'SOFTWARE\Valve\Steam') as k:
        places.append(os.path.join(winreg.QueryValueEx(k, 'SteamPath')[0], 'steamapps', 'common', 'OBS Studio'))
    return next((f for f in (os.path.join(p, 'bin', '64bit', 'obs64.exe') for p in places if p) if os.path.exists(f)), '')


def open_obs():
    if running():
        return {'say': 'OBS is open already.'}
    f = find_it()
    if not f:
        raise Oops("I can't find OBS on this PC. Get it from obsproject.com first.")
    os.startfile(f, 'open', f'--minimize-to-tray {ARGS}'.strip(), os.path.dirname(f))   # it looks for its own files in the folder where it starts
    return {'say': 'OBS is starting. That takes a few seconds.'}


def window(icon=False):
    """OBS's big window, also when it's hidden next to the clock. Or the one behind its icon there."""
    u, pid, got = ctypes.windll.user32, line['pid'] if line['ws'] else running(), []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def one(h, _):
        p, t, c = wintypes.DWORD(), ctypes.create_unicode_buffer(200), ctypes.create_unicode_buffer(100)
        u.GetWindowThreadProcessId(wintypes.HWND(h), ctypes.byref(p))
        if p.value == pid:
            u.GetWindowTextW(wintypes.HWND(h), t, 200)
            u.GetClassNameW(wintypes.HWND(h), c, 100)
            if 'TrayIconMessageWindow' in c.value if icon else t.value.startswith('OBS ') and c.value.startswith('Qt') and 'Tray' not in c.value:
                got.append(h)
        return True
    if pid:
        u.EnumWindows(one, 0)
    return got[0] if got else 0


def visible():
    h, u = window(), ctypes.windll.user32
    return bool(h and u.IsWindowVisible(wintypes.HWND(h)) and not u.IsIconic(wintypes.HWND(h)))


def show(on):
    """Clicks OBS's own icon next to the clock. OBS has to open its window itself: when somebody else does it, OBS thinks that it's still hidden, and it stays white."""
    u, h, icon = ctypes.windll.user32, window(), window(True)
    if not h:
        raise Oops('Click the OBS icon next to the clock to see it.')
    was = bool(u.IsWindowVisible(wintypes.HWND(h)))
    if was != on:
        if not icon:
            raise Oops('OBS has no icon next to the clock. In OBS, open Settings, General, and tick Enable under System Tray.')
        u.PostMessageW(wintypes.HWND(icon), 0x8000 + 101, 0, 0x400)   # the message that Qt gets for a click on its icon
        end = time.time() + 3
        while time.time() < end and bool(u.IsWindowVisible(wintypes.HWND(h))) == was:
            time.sleep(.05)
    if on:
        if u.IsIconic(wintypes.HWND(h)):
            u.ShowWindow(wintypes.HWND(h), 9)
        u.SetForegroundWindow(wintypes.HWND(h))
    say(shown=visible())


# ---------- A PAGE OF OURS IN OBS ----------
# name in OBS, the file, how wide, how high, where it goes, and if it makes sound. Weather fills the screen, and it's made smaller first because that's a lot less work for the PC
PAGES = {'music': ('DungeonClips Music', 'Music for OBS.html', 640, 300, 'left', True), 'weather': ('DungeonClips Weather', 'Weather for OBS.html', 1280, 720, 'full', False), 'puppet': ('DungeonClips Picture avatar', 'Picture avatar for OBS.html', 800, 800, 'right', False)}


def line_up():
    """Waits a moment until OBS is on the line, for a button that isn't in the Studio."""
    if wake() or now['state'] != 'on':
        end = time.time() + 6
        while now['state'] != 'on' and time.time() < end:
            time.sleep(.1)
    if now['state'] != 'on':
        raise Oops('Open OBS first, and look in the Studio tab if DungeonClips is connected to it.')


def put_page(which):
    """Puts one of our pages in the scene that you see in OBS now. When another scene has it already, this is the same one, so music never plays two times. Gives back what it did, in words."""
    name, file, wide, high, where, loud = PAGES[which]
    line_up()
    v = ask('GetVideoSettings')
    W, H = v['baseWidth'], v['baseHeight']
    s = ask('GetCurrentPreviewScene' if ask('GetStudioModeEnabled')['studioModeEnabled'] else 'GetCurrentProgramScene')
    scene = s.get('sceneName') or s.get('currentProgramSceneName') or s.get('currentPreviewSceneName')
    if where == 'full':
        high = round(wide * H / W / 2) * 2
    try:
        ask('GetSceneItemId', sceneName=scene, sourceName=name)
        return f'It is in your scene "{scene}" already.'
    except No:
        pass
    want = {'is_local_file': True, 'local_file': os.path.join(store.HERE, file).replace('\\', '/'), 'width': wide, 'height': high, 'fps_custom': True, 'fps': 30, 'reroute_audio': loud, 'shutdown': False, 'restart_when_active': False}
    old = next((i for i in ask('GetInputList')['inputs'] if i['inputName'] == name), None)
    if old and old.get('unversionedInputKind', old.get('inputKind')) != 'browser_source':   # something of your own with the same name stays as it is
        raise Oops(f'You have something else in OBS that is called "{name}". Give that one another name first.')
    if old:
        ask('SetInputSettings', inputName=name, inputSettings=want, overlay=True)
        i = ask('CreateSceneItem', sceneName=scene, sourceName=name, sceneItemEnabled=True)['sceneItemId']
    else:
        i = ask('CreateInput', sceneName=scene, inputName=name, inputKind='browser_source', inputSettings=want, sceneItemEnabled=True)['sceneItemId']
    big = {'full': (W, H), 'left': (W * .36, W * .36 * high / wide), 'right': (H * .5, H * .5)}[where]
    ask('SetSceneItemTransform', sceneName=scene, sceneItemId=i, sceneItemTransform={'alignment': 9 if where == 'left' else 10 if where == 'right' else 5, 'positionX': W if where == 'right' else 0, 'positionY': 0 if where == 'full' else H, 'boundsType': 'OBS_BOUNDS_SCALE_INNER', 'boundsAlignment': 0, 'boundsWidth': big[0], 'boundsHeight': big[1]})
    return f'It is in your scene "{scene}" now. For another scene, pick that one in OBS and press this again.'


def do(b):
    what, on = b['do'], bool(b.get('on'))
    if what == 'page':
        return {'say': put_page(str(b['which']))}
    if what == 'hear':   # viewers hear the music from OBS, and with this you hear it too
        line_up()
        ask('SetInputAudioMonitorType', inputName=PAGES['music'][0], monitorType='OBS_MONITORING_TYPE_MONITOR_AND_OUTPUT' if on else 'OBS_MONITORING_TYPE_NONE')
        return {}
    if what == 'open':
        return open_obs()
    if what == 'show':
        show(on)
    elif what == 'scene':
        ask('SetCurrentPreviewScene' if now['studio'] else 'SetCurrentProgramScene', sceneName=str(b['name']))
    elif what == 'studio':
        ask('SetStudioModeEnabled', studioModeEnabled=on)
    elif what == 'cut':
        ask('TriggerStudioModeTransition')
    elif what == 'transition':
        ask('SetCurrentSceneTransition', transitionName=str(b['name']))
    elif what == 'stream':
        if on != ask('GetStreamStatus')['outputActive']:   # two quick clicks can't stop what just started
            ask('StartStream' if on else 'StopStream')
    elif what == 'record':
        if on != ask('GetRecordStatus')['outputActive']:
            ask('StartRecord' if on else 'StopRecord')
    elif what == 'pause':
        ask('PauseRecord' if on else 'ResumeRecord')
        time.sleep(.4)
        if on and not ask('GetRecordStatus')['outputPaused']:   # OBS doesn't say why, it just goes on
            raise Oops("OBS can't pause this recording. That happens when its recording quality is the same as the stream. You can change that in OBS, under Settings, Output.")
    elif what == 'cam':
        if on != ask('GetVirtualCamStatus')['outputActive']:
            ask('StartVirtualCam' if on else 'StopVirtualCam')
    elif what == 'mute':
        ask('SetInputMute', inputName=str(b['name']), inputMuted=on)
    elif what == 'vol':
        ask('SetInputVolume', inputName=str(b['name']), inputVolumeDb=min(0., max(-100., float(b['db']))))
    elif what == 'big':
        ask('OpenVideoMixProjector', videoMixType='OBS_WEBSOCKET_VIDEO_MIX_TYPE_PROGRAM', monitorIndex=-1)
    else:
        raise Oops("I don't know that one.")
    return {}
