"""A pretend PC for the test of the iPhone app. The phone server is the real one, parts/phone.py. Only OBS, Streamer.bot and Windows are made up.

    python3 iphone/test/pc.py 192.168.64.3
It listens there on 8392 for the app, and on localhost:8500 for the test: /code, /wrong, /did, /off, /on and /renew.
"""
import hashlib, http.server, json, os, pathlib, socket, ssl, subprocess, sys, tempfile, threading, time, types

ROOT, IP, HOME = pathlib.Path(__file__).resolve().parents[2], sys.argv[1], tempfile.mkdtemp()
sys.path.insert(0, str(ROOT))
did = []


class Oops(Exception):
    pass


class No(Oops):
    pass


def ask(k, **d):
    if k == 'GetInputList':
        return {'inputs': [{'inputName': 'Song', 'inputKind': 'ffmpeg_source'}]}
    if k == 'GetSceneItemList':
        return {'sceneItems': [{'sceneItemId': 5, 'sourceName': 'Snow', 'sceneItemEnabled': fx['on']}] if d['sceneName'] == 'Gameplay' else []}
    if k == 'GetMediaInputStatus':
        return {'mediaState': 'OBS_MEDIA_STATE_PLAYING'}
    if k == 'GetSceneCollectionList':
        return {'currentSceneCollectionName': 'Test'}
    did.append([k, d])
    if k == 'SetCurrentProgramScene':
        now['program'] = d['sceneName']
    if k == 'SetSceneItemEnabled':
        fx['on'] = d['sceneItemEnabled']
    if k == 'SetInputMute':
        now['sounds'][0]['mute'] = d['inputMuted']
    return {}


fx = {'on': True}
now = {'state': 'on', 'collection': 'Test', 'scenes': ['Starting soon', 'Gameplay', 'Be right back'], 'program': 'Starting soon', 'sounds': [{'name': 'Microphone', 'mute': False}], 'stream': True, 'streamed': 754000, 'record': False}


def put(a, b):
    os.replace(a, b)


# what the PC shares besides OBS, in the same words as parts/kit.py
class Nope(Exception):
    def __init__(self, status, words):
        super().__init__(words)
        self.status = status


kits = {'music': {'success': True, 'currentId': 't1', 'currentTitle': 'Tavern night', 'currentCredit': 'Somebody, CC BY', 'playing': True, 'requestedPlaying': True, 'shuffle': False, 'repeat': True, 'playerConnected': True, 'volume': 60, 'category': '', 'categories': ['Calm', 'Fights'],
                  'tracks': [{'id': 't1', 'title': 'Tavern night', 'category': 'Calm', 'credit': 'Somebody, CC BY'}, {'id': 't2', 'title': 'Dragon', 'category': 'Fights', 'credit': ''}], 'message': '', 'why': '', 'lists': [{'name': 'Calm', 'of': '', 'n': 1}, {'name': 'Fights', 'of': '', 'n': 1}], 'next': [{'id': 't2', 'title': 'Dragon', 'cat': 'Fights'}]},
        'avatar': {'success': True, 'mood': 'Happy', 'look': '', 'wardrobe': '', 'gesture': '', 'gesturing': False, 'voiceActive': False, 'moods': ['Neutral', 'Happy', 'Angry'], 'gestures': ['Wave', 'Jump'], 'looks': [], 'wardrobes': [], 'effects': ['Rain', 'Fog'], 'effect': '', 'effectActive': False,
                   'effectRemainingMs': 0, 'kind': 'pictures', 'message': ''},
        'chat': {'success': True, 'enabled': True, 'connected': True, 'channel': 'test', 'message': '', 'messages': [{'id': '1', 'time': '20:01', 'user': 'Ann', 'text': 'Hello from Twitch', 'site': 'twitch'}, {'id': '2', 'time': '20:02', 'user': 'Bob', 'text': 'Hello from TikTok', 'site': 'tiktok'}]},
        'alerts': {'success': True, 'enabled': True, 'message': '', 'events': [{'id': '1', 'time': '20:00', 'type': 'Follow', 'text': 'Ann'}]}}


def tap(path, b, may):
    did.append(['kit', path, b])
    if b['action'] == 'effect':
        kits['avatar'].update(effect=b['value'], effectActive=True)


for name, has in {'find': {'Oops': Oops}, 'store': {'SAVES': HOME, 'HERE': str(ROOT), 'put': put, 'settings': lambda: {'theme': 'jelx'}}, 'studio': {'ask': ask, 'No': No, 'now': now, 'wake': lambda: False},
                  'streamerbot': {'now': {'state': 'on', 'actions': [{'id': 'a1', 'name': 'Confetti', 'group': 'Fun', 'on': True}]}, 'run': lambda a, x: did.append(['bot', a])},
                  'kit': {'MAY': {k: False for k in ('music', 'avatar', 'weather', 'chat', 'alerts')}, 'WAYS': {f'/api/toolkit/{k}': (k,) for k in kits}, 'Nope': Nope, 'get': lambda path, may: kits[path.rpartition('/')[2]], 'press': tap}}.items():
    m = types.ModuleType('parts.' + name)
    m.__dict__.update(has)
    sys.modules['parts.' + name] = m
import parts   # noqa: E402
for name in ('find', 'store', 'studio', 'streamerbot', 'kit'):
    setattr(parts, name, sys.modules['parts.' + name])
if not hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
    socket.SO_EXCLUSIVEADDRUSE = socket.SO_REUSEADDR
from parts import phone   # noqa: E402


def certificate(ip, new=False):
    """The same kind that Windows makes, from openssl. With settings of its own, because the ones of a Mac put basicConstraints in it one more time, and Python doesn't take that."""
    f = phone.keyfile(ip)
    if new or not os.path.exists(f):
        pathlib.Path(f + '.cnf').write_text(f'[req]\ndistinguished_name=who\nx509_extensions=more\nprompt=no\n[who]\nCN=JelxClips phone remote\n[more]\nbasicConstraints=critical,CA:FALSE\n'
                                            f'keyUsage=critical,digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\nsubjectAltName=IP:{ip}\n')
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-sha256', '-days', '390', '-config', f + '.cnf', '-keyout', f + '.k', '-out', f + '.c'], check=True, capture_output=True)
        pathlib.Path(f).write_text(pathlib.Path(f + '.c').read_text() + pathlib.Path(f + '.k').read_text())
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(pathlib.Path(f + '.c').read_text())).hexdigest().upper()


phone.networks = lambda: [{'ip': IP, 'bits': 16, 'name': 'Test', 'kind': 'Private'}]
phone.certificate = certificate


def wait(state):
    for _ in range(100):
        if phone.now['state'] == state:
            return
        time.sleep(.1)
    raise SystemExit(f"The phone server is {phone.now['state']}, {phone.now['why']}")


class Test(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        out = 'ok'
        if self.path in ('/code', '/wrong', '/browser'):
            c = phone.do({'do': 'code'})
            out = c['web'] if self.path == '/browser' else c['his']
            if self.path == '/wrong':   # the right address, and the fingerprint of another certificate
                a, b, x = out.split('|')
                out = f'{a}|{b[::-1]}|{x}'
        elif self.path == '/did':
            out = json.dumps(did)
        elif self.path in ('/off', '/on', '/renew'):
            phone.do({'do': 'on', 'on': False})
            wait('off')
            if self.path == '/renew':
                certificate(IP, True)
            if self.path != '/off':
                phone.do({'do': 'on', 'on': True})
                wait('on')
        out = out.encode()
        self.send_response(200)
        self.send_header('Content-Length', str(len(out)))
        self.end_headers()
        self.wfile.write(out)


phone.start(lambda e: print('ERROR', repr(e), flush=True))
phone.do({'do': 'on', 'on': True})
wait('on')
phone.do({'do': 'may', 'collection': 'Test', 'may': {'scenes': now['scenes'], 'media': ['Song'], 'fx': [{'scene': 'Gameplay', 'id': 5, 'name': 'Snow'}], 'sounds': ['Microphone'], 'bot': ['a1']}})
for name in ('music', 'avatar', 'weather', 'chat', 'alerts'):
    phone.do({'do': 'kit', 'name': name, 'on': True})
print('ready', IP, flush=True)
http.server.ThreadingHTTPServer(('127.0.0.1', 8500), Test).serve_forever()
