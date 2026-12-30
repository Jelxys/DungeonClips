"""The phone remote: your phone changes scenes, plays music, turns effects on and off, mutes sounds, moves your avatar, shows your chat and starts Streamer.bot actions.

The idea and the way they talk come from Stream Remote, the app that The DM made (twitch.tv/the_dungeon_master_). His Android app works with this one too.
Every other phone gets a page in its browser, remote.html.

The rules, and most of them are his:
- It's off until you turn it on, and it only listens on your own private network. It changes nothing in Windows, the firewall or your router.
- A phone needs a code from your PC. That works one time, for five minutes.
- A phone can only do what you ticked. It can never start or stop your stream, and it never gets a password.
- Everything goes over HTTPS with a certificate that this PC made for itself. His app checks that it's exactly that one. A browser asks you one time.
- When it isn't sure that something worked, it says so. It never tries again by itself.
"""
import base64, collections, contextlib, copy, hashlib, hmac, http.server, ipaddress, json, os, re, secrets, socket, ssl, subprocess, threading, time
from . import kit, qr, store, streamerbot, studio
from .find import Oops

PORT = int(os.environ.get('CLIPLINE_PHONE_PORT') or 8392)   # his app only knows this one
TEST = os.environ.get('CLIPLINE_PHONE_IP', '')              # only for testing
FILE = os.path.join(store.SAVES, 'phone.json')
FIVE, FORGET, MOST = 300, 60 * 86400, 8                      # seconds that a code works, seconds until a phone that never comes has to pair again, and how many phones
MEDIA = {'ffmpeg_source': ('play', 'pause', 'stop', 'restart'), 'vlc_source': ('play', 'pause', 'stop', 'restart', 'previous', 'next')}
NONE = {'scenes': [], 'media': {}, 'fx': [], 'sounds': []}
log = lambda e: None
now = {'state': 'off', 'why': '', 'nets': []}                # state: off, starting, on, no network, busy (another program has the port) or broken
code = {'is': '', 'until': 0.0, 'who': ''}       # who is the phone that just used it
here, door, bell, lock, seeing = {}, {'is': None, 'net': None, 'mark': ''}, threading.Event(), threading.RLock(), threading.Lock()   # seeing: one phone at a time asks OBS, the others get the same answer
last, kept, going, tried = {'at': 0.0, 'is': None}, {'is': None}, {'to': '', 'was': '', 'until': 0.0},  {'obs': 0.0, 'net': 0.0, 'shut': time.time()}


# ---------- WHAT IT REMEMBERS ----------
def load():
    """Only for looking. It reads the file one time, and after that this program is the only one that changes it."""
    with lock:
        if kept['is'] is None:
            d = {}
            for n in range(40):
                try:
                    with open(FILE, encoding='utf-8') as f:
                        d = json.load(f)
                    break
                except (FileNotFoundError, ValueError):
                    break
                except OSError:   # something else has it open. An empty list would take all your phones off, so it waits
                    if n == 39:
                        raise
                    time.sleep(.05)
            kept['is'] = {'on': False, 'net': '', 'phones': [], 'may': {}, 'kit': {}, 'bot': [], 'certs': {}, **(d if isinstance(d, dict) else {})}
        return kept['is']


def change(fn):
    with lock:
        d = copy.deepcopy(load())
        out = fn(d)
        new = FILE + '.new'
        with open(new, 'w', encoding='utf-8') as f:
            json.dump(d, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        store.put(new, FILE)
        kept['is'] = d
        last['at'] = 0
        return out


# ---------- YOUR NETWORK ----------
def mine(ip):
    """Only an address that a home network gives out."""
    a = ipaddress.IPv4Address(ip)
    return any(a in ipaddress.IPv4Network(n) for n in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')) and a.packed[3] not in (0, 255)


def networks():
    """The networks that this PC is on, the one with the internet first. It only looks, it never changes them."""
    if TEST:
        return [{'ip': TEST, 'bits': 8, 'name': 'Test', 'kind': 'Private'}]
    ask = ("$k=@{}; Get-NetConnectionProfile | ForEach-Object { $k[[int]$_.InterfaceIndex]=[string]$_.NetworkCategory }; Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $k[[int]$_.InterfaceIndex] } | "
           "ForEach-Object { '{0}|{1}|{2}|{3}' -f $_.IPAddress,$_.PrefixLength,$k[[int]$_.InterfaceIndex],$_.InterfaceAlias }")
    try:
        r = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', '[Console]::OutputEncoding=[Text.Encoding]::UTF8; ' + ask], capture_output=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
    except (OSError, subprocess.TimeoutExpired):
        return None   # Windows is too busy to say it
    main, out = '', []
    with contextlib.suppress(OSError), socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(('192.0.2.1', 9))   # nothing gets sent. Windows only says which network it would take
        main = s.getsockname()[0]
    for row in r.stdout.decode('utf-8', 'replace').splitlines():
        p = row.strip().split('|', 3)
        with contextlib.suppress(ValueError, IndexError):
            if mine(p[0]):
                out.append({'ip': p[0], 'bits': int(p[1]), 'kind': p[2], 'name': p[3][:60]})
    return sorted(out, key=lambda n: n['ip'] != main) if out or not r.returncode else None


def still(ip):
    """Is this still an address of this PC?"""
    with contextlib.suppress(OSError), socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind((ip, 0))
        return True
    return False


# ---------- ITS OWN CERTIFICATE ----------
MAKE = """$ErrorActionPreference='Stop'; $n='System.Security.Cryptography'; $x="$n.X509Certificates"
$r=New-Object "$n.RSACng" 3072
$q=New-Object "$x.CertificateRequest" -ArgumentList 'CN=DungeonClips phone remote',$r,([Security.Cryptography.HashAlgorithmName]::SHA256),([Security.Cryptography.RSASignaturePadding]::Pkcs1)
$s=New-Object "$x.SubjectAlternativeNameBuilder"; $s.AddIpAddress([Net.IPAddress]::Parse($env:PHONE_IP)); $q.CertificateExtensions.Add($s.Build())
$q.CertificateExtensions.Add((New-Object "$x.X509BasicConstraintsExtension" $false,$false,0,$true))
$q.CertificateExtensions.Add((New-Object "$x.X509KeyUsageExtension" ([Security.Cryptography.X509Certificates.X509KeyUsageFlags]'DigitalSignature,KeyEncipherment'),$true))
$o=New-Object "$n.OidCollection"; [void]$o.Add((New-Object "$n.Oid" '1.3.6.1.5.5.7.3.1')); $q.CertificateExtensions.Add((New-Object "$x.X509EnhancedKeyUsageExtension" $o,$false))
$t=[DateTimeOffset]::UtcNow; $c=$q.CreateSelfSigned($t.AddDays(-1),$t.AddDays(390)); $p=$r.ExportParameters($true)
(@($c.RawData,$p.Modulus,$p.Exponent,$p.D,$p.P,$p.Q,$p.DP,$p.DQ,$p.InverseQ) | ForEach-Object { [Convert]::ToBase64String($_) }) -join '|'
"""


def der(kind, body):
    n = len(body)
    return bytes([kind]) + (bytes([n]) if n < 128 else bytes([0x80 | (n.bit_length() + 7) // 8]) + n.to_bytes((n.bit_length() + 7) // 8, 'big')) + body


def keyfile(ip):
    return os.path.join(store.SAVES, f'phone {ip}.key')


def mark(ip):
    """What the phone checks. It always comes from the certificate that is really there."""
    with open(keyfile(ip), encoding='ascii') as f:
        return hashlib.sha256(ssl.PEM_cert_to_DER_cert(f.read().split('-----BEGIN RSA')[0].strip())).hexdigest().upper()


def certificate(ip):
    """Windows makes it, and it stays on this PC. It lasts a year. Every address of your PC has its own, so a cable and Wi-Fi don't push each other out."""
    if load()['certs'].get(ip, 0) > time.time() + 14 * 86400:
        with contextlib.suppress(OSError, ValueError):
            return mark(ip)
    r = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-EncodedCommand', base64.b64encode(MAKE.encode('utf-16-le')).decode()], capture_output=True, timeout=60, env={**os.environ, 'PHONE_IP': ip}, creationflags=subprocess.CREATE_NO_WINDOW)
    got = r.stdout.decode('ascii', 'replace').strip().split('|')
    if r.returncode or len(got) != 9:
        raise Oops("Windows couldn't make the certificate that keeps this safe. It needs Windows 10 or 11 with its updates.")
    cert, *parts = (base64.b64decode(g) for g in got)
    whole = lambda b: der(2, (b'\0' if not b or b[0] > 127 else b'') + b)   # a number that isn't below zero
    key = der(0x30, der(2, b'\0') + b''.join(whole(p.lstrip(b'\0')) for p in parts))
    new = keyfile(ip) + '.new'
    with open(new, 'w', encoding='ascii') as f:
        f.write(ssl.DER_cert_to_PEM_cert(cert) + '-----BEGIN RSA PRIVATE KEY-----\n' + base64.encodebytes(key).decode() + '-----END RSA PRIVATE KEY-----\n')
    store.put(new, keyfile(ip))
    change(lambda d: d['certs'].update({ip: time.time() + 389 * 86400}))
    return mark(ip)


# ---------- WHAT THE PHONE SEES AND DOES ----------
def allowed(d, collection):
    m = d['may'].get(collection)
    return {**NONE, **m} if isinstance(m, dict) else NONE


def shared(d):
    """What a phone may use besides OBS: your music, your avatar, the weather, your chat and the alerts."""
    k = d['kit'] if isinstance(d['kit'], dict) else {}
    return {n: k.get(n) is True for n in kit.MAY}


def kinds():
    """The music and videos in OBS that can play and stop, with what they are."""
    return {i['inputName']: i['inputKind'] for i in studio.ask('GetInputList')['inputs'] if i.get('inputKind') in MEDIA}


def items(scene):
    return [{'scene': scene, 'id': i['sceneItemId'], 'name': i['sourceName'], 'enabled': i['sceneItemEnabled']} for i in reversed(studio.ask('GetSceneItemList', sceneName=scene)['sceneItems'])]


def wake():
    """Gets OBS on the line. It stays there for as long as a phone asks things."""
    if studio.wake():   # it wasn't yet
        tried['obs'] = time.time()
    while studio.now['state'] != 'on' and time.time() < tried['obs'] + 2.5:   # also for the tap that comes right after it
        time.sleep(.05)
    return studio.now['state'] == 'on'


def status():
    """Everything a phone can see. His app knows the first few, and our own page all of it."""
    with seeing:
        if last['is'] and time.time() - last['at'] < .4:
            return last['is']
        d, s, on = load(), studio.now, wake()
        out = {'success': True, 'mode': 'main', 'toolkit': True, 'kit': shared(d), 'connected': on, 'currentScene': '', 'going': '', 'scenes': [], 'media': [], 'sources': [], 'fx': [], 'sounds': [], 'live': False, 'record': False, 'time': 0,
               'message': 'DungeonClips, and OBS is connected' if on else {'off': 'OBS has to let DungeonClips in first. The Studio on your PC says how.', 'waiting': 'OBS is starting.'}.get(s['state'], "OBS isn't open on your PC."),
               'bot': [{'id': a['id'], 'name': a['name']} for a in d['bot']] if streamerbot.now['state'] == 'on' else [], 'botaway': bool(d['bot']) and streamerbot.now['state'] != 'on'}
        if on:
            try:
                m, have = allowed(d, s['collection']), kinds() if allowed(d, s['collection'])['media'] else {}
                out.update(currentScene=s['program'], scenes=[n for n in s['scenes'] if n in m['scenes']], live=s['stream'], record=s['record'], time=s['streamed'] if s['stream'] else 0,
                           going=going['to'] if time.time() < going['until'] and s['program'] == going['was'] != going['to'] else '',   # OBS only says that the scene changed after its transition
                           sounds=[{'name': x['name'], 'mute': x['mute']} for x in s['sounds'] if x['name'] in m['sounds']], picked=s['collection'] in d['may'])
                for n, k in m['media'].items():
                    if have.get(n) == k:
                        state = 'UNKNOWN'
                        with contextlib.suppress(studio.No):
                            state = str(studio.ask('GetMediaInputStatus', inputName=n)['mediaState'])
                        out['media'].append({'name': n, 'state': state, 'kind': k})
                may = {(f['scene'], f['id'], f['name']) for f in m['fx']}
                for scene in [n for n in s['scenes'] if any(f[0] == n for f in may)]:
                    with contextlib.suppress(studio.No):
                        out['fx'] += [i for i in items(scene) if (scene, i['id'], i['name']) in may]
                out['sources'] = [{'id': i['id'], 'name': i['name'], 'enabled': i['enabled']} for i in out['fx'] if i['scene'] == s['program']]
            except Oops:   # it closed right now, or it's loading other scenes
                out.update(connected=False, message='OBS is busy for a moment.')
        last.update({'is': out, 'at': time.time()})
        return out


Nope = kit.Nope


def press(path, b):
    """One button on the phone. It asks OBS again what's there, so it never does something to a thing that has the same name now."""
    if path == '/api/bot':
        a = next((a for a in load()['bot'] if a['id'] == word(b, 'id')), None)
        if not a:
            raise Nope(403, "Your PC doesn't let the phone do that one.")
        streamerbot.run(a, {'title': 'Phone remote'})
        return
    if not wake():
        raise Nope(503, "OBS isn't open on your PC. Nothing was sent.")
    m = allowed(load(), studio.ask('GetSceneCollectionList')['currentSceneCollectionName'])
    if path == '/api/scene':
        name = word(b, 'name')
        if name not in m['scenes']:
            raise Nope(403, "Your PC doesn't let the phone show that scene.")
        going.update({'to': name, 'was': studio.now['program'], 'until': time.time() + 12})
        studio.ask('SetCurrentProgramScene', sceneName=name)
    elif path == '/api/media':
        name, act = word(b, 'name'), word(b, 'action')
        kind = m['media'].get(name)
        if act not in MEDIA.get(kind, ()) or kinds().get(name) != kind:
            raise Nope(403, "Your PC doesn't let the phone do that one.")
        studio.ask('TriggerMediaInputAction', inputName=name, mediaAction='OBS_WEBSOCKET_MEDIA_INPUT_ACTION_' + act.upper())
    elif path == '/api/source':
        scene, i, on = word(b, 'scene'), b['id'], b['enabled']
        if type(i) is not int or type(on) is not bool:
            raise ValueError
        may = next((f for f in m['fx'] if f['scene'] == scene and f['id'] == i), None)
        if not may or not any(x['id'] == i and x['name'] == may['name'] for x in items(scene)):
            raise Nope(403, "Your PC doesn't let the phone do that one, or it changed in OBS.")
        studio.ask('SetSceneItemEnabled', sceneName=scene, sceneItemId=i, sceneItemEnabled=on)
    elif path == '/api/sound':
        name, mute = word(b, 'name'), b['mute']
        if type(mute) is not bool:
            raise ValueError
        if name not in m['sounds']:
            raise Nope(403, "Your PC doesn't let the phone mute that one.")
        studio.ask('SetInputMute', inputName=name, inputMuted=mute)
        end = time.time() + .5
        while time.time() < end and any(s['name'] == name and s['mute'] != mute for s in studio.now['sounds']):   # so the phone sees it right away
            time.sleep(.02)


def word(b, k):
    if not isinstance(b[k], str) or not 0 < len(b[k]) <= 512:
        raise ValueError
    return b[k]


WANTS = {'/api/pair': {'code'}, '/api/logout': set(), '/api/scene': {'name'}, '/api/media': {'name', 'action'}, '/api/source': {'id', 'enabled', 'scene'}, '/api/sound': {'name', 'mute'}, '/api/bot': {'id'}}
SAFE = "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"


def named(agent):
    """What to call a phone, from what its browser says about itself."""
    his = agent.startswith('Dalvik/')
    m = re.search(r'Android [\d.]+; ([^;)]{1,40}?)(?: Build|\)|;)', agent)
    kind = 'iPhone' if 'iPhone' in agent else 'iPad' if 'iPad' in agent else m[1].strip() if m and m[1].strip() not in ('K', 'Mobile') else 'Android phone' if 'Android' in agent else 'Mac or iPad' if 'Macintosh' in agent else 'PC' if 'Windows' in agent else 'Phone'
    return f'{kind}, with Stream Remote' if his else kind


def page():
    """The page for the phone, in the colors that you picked for DungeonClips."""
    folder = os.path.join(store.HERE, 'parts')
    with open(os.path.join(folder, 'remote.html'), encoding='utf-8') as f, open(os.path.join(folder, 'page.html'), encoding='utf-8') as g:
        looks = '\n'.join(re.findall(r'(?m)^:root(?:\[[^\]]+\])?\{[^}]*\}', g.read()))
        theme = re.sub(r'[^a-z]', '', str(store.settings().get('theme') or ''))
        return f.read().replace('/*looks*/', looks).replace('data-theme=""', f'data-theme="{theme}"').encode()


def never_twice(pairs):
    d = dict(pairs)
    if len(d) != len(pairs):
        raise ValueError
    return d


class Answer(http.server.BaseHTTPRequestHandler):
    protocol_version, server_version, sys_version = 'HTTP/1.1', 'DungeonClips', ''

    def log_message(self, *a):
        pass

    def give(self, status, data, kind='application/json'):
        data = data if isinstance(data, bytes) else json.dumps(data).encode()
        if status >= 400:
            self.close_connection = True   # there can be something left that nobody read
        self.send_response(status)
        for k, v in (('Content-Type', kind), ('Content-Length', len(data)), ('Cache-Control', 'no-store'), ('X-Content-Type-Options', 'nosniff'), ('Referrer-Policy', 'no-referrer'), ('Content-Security-Policy', SAFE), *([('Connection', 'close')] if self.close_connection else [])):
            self.send_header(k, str(v))
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(data)

    def no(self, status, words):
        self.give(status, {'success': False, 'message': words})

    def who(self):
        """The phone that asks, or nothing."""
        h = self.headers.get('Authorization') or ''
        if not re.fullmatch(r'Bearer [A-Za-z0-9_-]{43}', h):
            return None
        is_ = hashlib.sha256(h[7:].encode()).hexdigest()
        p = next((p for p in load()['phones'] if hmac.compare_digest(p['hash'], is_)), None)
        if not p or time.time() - p['seen'] > FORGET:
            return None
        if time.time() - p['seen'] > 3600:
            change(lambda d: [x.update(seen=time.time()) for x in d['phones'] if x['id'] == p['id']])
        here[p['id']] = time.time()
        return p

    def fine(self):
        if self.server is not door['is']:   # you turned it off, and this phone was still on the line
            return self.no(503, 'The phone remote is off.')
        net = door['net']
        if self.headers.get('Host') == f"{net['ip']}:{PORT}" and '?' not in self.path:   # no other website can use a phone to get in here
            return True
        self.no(403, 'Wrong address.')

    def do_GET(self):
        if not self.fine():
            return
        if self.path == '/':
            return self.give(200, page(), 'text/html; charset=utf-8')
        if self.path in ('/favicon.ico', '/icon.ico'):
            with open(os.path.join(store.HERE, 'DungeonClips.ico'), 'rb') as f:
                return self.give(200, f.read(), 'image/x-icon')
        if self.path in ('/clouds.jpg', '/dungeon.jpg'):   # behind the looks Nebula clouds and Misty valley
            with contextlib.suppress(FileNotFoundError), open(os.path.join(store.HERE, 'parts', self.path[1:]), 'rb') as f:   # not every version has both
                return self.give(200, f.read(), 'image/jpeg')
        if self.path != '/api/status' and self.path not in kit.WAYS:
            return self.no(404, "That isn't here.")
        if not self.who():
            return self.no(401, 'Pair again with your PC.')
        try:
            self.give(200, status() if self.path == '/api/status' else kit.get(self.path, shared(load())))
        except Nope as e:
            self.no(e.status, str(e))

    def do_POST(self):
        size, want = self.headers.get('Content-Length') or '', WANTS.get(self.path)
        if not size.isascii() or not size.isdigit() or len(size) > 4 or int(size) > 8192:
            return self.no(400, "That didn't come through right.")
        raw = self.rfile.read(int(size))   # also when the answer is no. Otherwise the phone never gets to see why
        if not self.fine():
            return
        if want is None and self.path not in kit.WAYS:
            return self.no(404, "That isn't here.")
        if (self.headers.get('Content-Type') or '').split(';')[0].strip() != 'application/json':
            return self.no(400, "That didn't come through right.")
        try:
            who = None if self.path == '/api/pair' else self.who()
            if self.path != '/api/pair' and not who:
                return self.no(401, 'Pair again with your PC.')
            b = json.loads(raw, object_pairs_hook=never_twice)
            if not isinstance(b, dict) or want is not None and set(b) != want:
                raise ValueError
            if want is None:
                kit.press(self.path, b, shared(load()))
                return self.give(200, {'success': True, 'message': 'Done'})
            if self.path == '/api/pair':
                token = pair(word(b, 'code'), named(self.headers.get('User-Agent') or ''))
                return self.give(200, {'success': True, 'token': token, 'message': 'Paired'})
            if self.path == '/api/logout':
                forget(who['id'])
                return self.give(200, {'success': True, 'message': 'Disconnected'})
            press(self.path, b)
            last['at'] = 0
            self.give(200, {'success': True, 'message': 'Done'})
        except Nope as e:
            self.no(e.status, str(e))
        except Oops as e:
            self.no(503, f'{e} Look at OBS on your PC to see what happened.' if self.path != '/api/bot' and want is not None else str(e))
        except (ValueError, KeyError, TypeError, RecursionError):
            self.no(400, "That didn't come through right.")


class Door(http.server.ThreadingHTTPServer):
    allow_reuse_address, daemon_threads, request_queue_size = False, True, 16

    def __init__(self, net, tls):
        self.net, self.tls, self.room, self.live, self.guard = ipaddress.IPv4Network(f"{net['ip']}/{net['bits']}", False), tls, collections.Counter(), set(), threading.Lock()
        super().__init__((net['ip'], PORT), Answer)

    def server_bind(self):   # without looking up a name for the address, that can take seconds
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        self.socket.bind(self.server_address)
        self.server_name, self.server_port = self.server_address

    def verify_request(self, request, client):
        with self.guard:   # one device can't take all the room
            fine = ipaddress.IPv4Address(client[0]) in self.net and self.room[client[0]] < 8 and self.room.total() < 24
            self.room[client[0]] += fine
        return fine

    def process_request_thread(self, request, client):
        try:
            request.settimeout(12)   # also for somebody who only opens the line and says nothing
            with self.tls.wrap_socket(request, server_side=True) as s:
                self.live.add(s)
                try:
                    self.RequestHandlerClass(s, client, self)
                finally:
                    self.live.discard(s)
        except OSError:   # it hung up, or it doesn't trust the certificate yet
            pass
        except Exception as e:
            log(e)
        finally:
            with self.guard:
                self.room[client[0]] -= 1
            self.shutdown_request(request)


# ---------- PAIRING ----------
def new_code():
    with lock:
        code.update({'is': secrets.token_urlsafe(16), 'until': time.time() + FIVE, 'who': ''})
        return code['is']


def pair(said, name):
    with lock:
        if not code['is'] or time.time() > code['until'] or not hmac.compare_digest(code['is'].encode(), said.encode()):
            raise Nope(403, 'That code is used already, or it is too old. Get a new one on your PC.')
        token = secrets.token_urlsafe(32)
        new = {'id': secrets.token_hex(6), 'name': name, 'hash': hashlib.sha256(token.encode()).hexdigest(), 'made': time.time(), 'seen': time.time()}
        change(lambda d: d.update(phones=sorted([p for p in d['phones'] if time.time() - p['seen'] < FORGET] + [new], key=lambda p: -p['seen'])[:MOST]))
        code.update({'is': '', 'who': name})
        return token


def forget(pid):
    change(lambda d: d.update(phones=[p for p in d['phones'] if p['id'] != pid and pid != 'all']))
    here.pop(pid, None)


# ---------- IT KEEPS LISTENING ----------
def close():
    is_, door['is'] = door['is'], None
    if is_:
        tried['shut'] = time.time()
        is_.shutdown()
        is_.server_close()
        for s in list(is_.live):   # also a phone that is on the line right now
            with contextlib.suppress(OSError):
                s.shutdown(socket.SHUT_RDWR)


def tend(look):
    """Listens when it should, and stops when the network isn't there or isn't private anymore."""
    d = load()
    if not d['on']:
        close()
        now.update(state='off', why='')
        return
    if look or not now['nets']:
        got = networks()
        tried['net'] = time.time()
        now['nets'] = now['nets'] if got is None else got
    fine = [n for n in now['nets'] if n['kind'] == 'Private' and still(n['ip'])]
    net = next((n for n in fine if n['name'] == d['net']), fine[0] if fine else None)
    if not net:
        close()
        public = any(n['kind'] != 'Private' and still(n['ip']) for n in now['nets'])
        now.update(state='no network', why='public' if public else '')
        now['nets'] = []   # so it looks again the next time
        return
    if door['is'] and door['net'] == net:
        now.update(state='on', why='')
        return
    close()
    if now['state'] != 'busy':
        now.update(state='starting', why='')
    its = certificate(net['ip'])
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    try:
        tls.load_cert_chain(keyfile(net['ip']))
    except (ssl.SSLError, OSError):
        change(lambda d: d['certs'].pop(net['ip'], None))   # it makes a new one the next time
        raise
    try:
        new = Door(net, tls)
    except OSError:   # Windows keeps the port for a few seconds when a phone was still on the line
        now.update(state='starting' if time.time() - tried['shut'] < 20 else 'busy', why='')
        return
    door.update({'net': net, 'mark': its, 'is': new})
    threading.Thread(target=new.serve_forever, daemon=True).start()
    now.update(state='on', why='')


def keep():
    turn, asked = 0, False
    while True:
        try:
            tend(asked or turn % 30 == 0)   # your own network gets a good look every 10 minutes, and in between only if the address is still there
        except Oops as e:
            now.update(state='broken', why=str(e))
        except Exception as e:
            log(e)
            now.update(state='broken', why="The phone remote couldn't start. DungeonClips tries it again.")
        turn += 1
        asked = bell.wait({'off': None, 'on': 20, 'busy': 5, 'starting': 1}.get(now['state'], 60))   # looking for a network costs a little, so not all the time
        bell.clear()


def start(logger):
    global log
    log = kit.log = logger
    threading.Thread(target=keep, daemon=True).start()


# ---------- ON YOUR PC ----------
def state():
    d, t = load(), time.time()
    if now['state'] in ('no network', 'broken') and t - tried['net'] > 6:   # you're looking at it right now, so it looks too
        tried['net'] = t
        bell.set()
    return {**now, 'on': d['on'], 'kit': shared(d), 'net': (door['net'] or {}).get('name', ''), 'ip': (door['net'] or {}).get('ip', '') if door['is'] else '', 'left': max(0, round(code['until'] - t)) if code['is'] else 0, 'who': code['who'],
            'phones': [{'id': p['id'], 'name': p['name'], 'made': p['made'], 'here': t - here.get(p['id'], 0) < 8} for p in d['phones'] if t - p['seen'] < FORGET], 'obs': studio.now['state'], 'collection': studio.now['collection'], 'picked': studio.now['collection'] in d['may']}


def options():
    """Everything in OBS that a phone could get, and what it may do now."""
    d, on = load(), wake()
    out = {'obs': on, 'collection': studio.now['collection'], 'scenes': [], 'media': [], 'fx': [], 'sounds': [], 'bot': [a for a in streamerbot.now['actions'] if a['on']], 'sb': streamerbot.now['state'], 'may': {**allowed(d, studio.now['collection']), 'bot': d['bot']}, 'picked': studio.now['collection'] in d['may']}
    if on:
        out.update(scenes=studio.now['scenes'], media=[{'name': n, 'kind': k} for n, k in sorted(kinds().items(), key=lambda x: x[0].lower())], sounds=[s['name'] for s in studio.now['sounds']])
        for s in out['scenes']:
            with contextlib.suppress(studio.No):
                out['fx'] += [{k: i[k] for k in ('scene', 'id', 'name')} for i in items(s)]
    return out


def may(b):
    """What you ticked. Only things that are really there get in."""
    have, want = options(), b['may']
    if not have['obs'] or b['collection'] != have['collection']:
        raise Oops('OBS closed, or it has other scenes now. Open this again.')
    kind = {m['name']: m['kind'] for m in have['media']}
    new = {'scenes': [s for s in have['scenes'] if s in want['scenes']], 'media': {n: kind[n] for n in want['media'] if n in kind}, 'sounds': [s for s in have['sounds'] if s in want['sounds']], 'fx': [f for f in have['fx'] if f in want['fx']]}
    bots = {a['id']: {'id': a['id'], 'name': a['name']} for a in have['bot']}

    def put(d):
        d['may'][have['collection']] = new
        known = {**{a['id']: a for a in d['bot']}, **bots}   # Streamer.bot can be closed, and then you can still take one off
        d['bot'] = [known[i] for i in dict.fromkeys(want['bot']) if i in known]
    change(put)


def do(b):
    what = b['do']
    if what == 'on':
        change(lambda d: d.update(on=bool(b['on'])))
        if b['on']:
            now.update(state='starting', why='')
        else:
            code['is'] = ''
        bell.set()
    elif what == 'net':
        change(lambda d: d.update(net=str(b['name'])[:60]))
        bell.set()
    elif what == 'code':
        if not door['is']:
            raise Oops("The phone remote isn't on yet.")
        c, at = new_code(), f"https://{door['net']['ip']}:{PORT}"
        web, his = f'{at}/#{c}', f"{at}|{door['mark']}|{c}"
        return {**state(), 'web': web, 'webqr': qr.path(web), 'his': his, 'hisqr': qr.path(his)}
    elif what == 'nocode':
        code['is'] = ''
    elif what == 'forget':
        forget(str(b['id']))
    elif what == 'options':
        return options()
    elif what == 'kit':   # your music, your avatar, the weather, your chat and the alerts. These have nothing to do with OBS
        if b['name'] not in kit.MAY:
            raise ValueError
        change(lambda d: d.update(kit={**shared(d), b['name']: bool(b['on'])}))
    elif what == 'may':
        may(b)
    elif what != 'state':
        raise Oops("I don't know that one.")
    return state()
