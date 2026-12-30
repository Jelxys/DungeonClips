"""Voices that read out loud: the chat on your clips, and anything you type.

There are two kinds. The voices of Windows are always there. The AI ones (Qwen3-TTS) can copy a voice from a few seconds, or make one from a description. They're a
big download that only starts when you press the button, and they run on this PC in a process of their own, see speak_ai.py. Nothing gets sent anywhere.

What a voice says is a normal sound on the timeline. Its name starts with tts: and the words are saved next to it.
"""
import atexit, base64, contextlib, ctypes, glob, hashlib, json, os, queue, re, shutil, struct, subprocess, sys, tempfile, threading, time, urllib.request, wave, zipfile
import numpy as np
from . import chat, find, fx, sounds, store, voicefiles

Oops = find.Oops
SAID = os.path.join(store.DATA, 'spoken')        # what they said
OWN = os.path.join(store.DATA, 'voices')         # the few seconds that a voice gets copied from
NEAR = os.path.join(store.DATA, 'ai voices')     # the programs and the models, when they're not on another drive
FAR = 'DungeonClips AI voices'                       # what their folder is called over there. Only this folder ever gets emptied
FILE = os.path.join(store.SAVES, 'speak.json')
READY = {'ryan': ('Ryan', 'a lively man, English'), 'aiden': ('Aiden', 'a sunny American man, English'), 'vivian': ('Vivian', 'a bright young woman, Chinese'), 'serena': ('Serena', 'a warm young woman, Chinese'),
         'uncle_fu': ('Uncle Fu', 'a low older man, Chinese'), 'dylan': ('Dylan', 'a young man from Beijing'), 'eric': ('Eric', 'a husky man from Chengdu'), 'ono_anna': ('Ono Anna', 'a playful woman, Japanese'), 'sohee': ('Sohee', 'a warm woman, Korean')}
LANGS = ('English', 'German', 'French', 'Spanish', 'Italian', 'Portuguese', 'Russian', 'Japanese', 'Korean', 'Chinese')
HELLO = "Hey chat, what's going on? No way, did that really just happen? Okay okay, let me try that one more time."
SHORT = {'idk': "I don't know", 'omg': 'oh my god', 'btw': 'by the way', 'brb': 'be right back', 'ngl': 'not gonna lie', 'tbh': 'to be honest', 'imo': 'in my opinion', 'rn': 'right now', 'ty': 'thank you', 'pls': 'please', 'plz': 'please',
         'u': 'you', 'ur': 'your', 'r': 'are', 'bc': 'because', 'cuz': 'because', 'smh': 'shaking my head', 'fr': 'for real', 'irl': 'in real life', 'afk': 'away from keyboard', 'gg': 'good game', 'ggs': 'good games', 'wtf': 'what the fuck',
         'wth': 'what the hell', 'nvm': 'never mind', 'ikr': 'I know right', 'jk': 'just kidding', 'dm': 'D M', 'pog': 'pogg', 'thx': 'thanks', 'w/': 'with'}
MOST = 400   # letters in one go
LOUD = -14.5   # clips are at -14
VER = 3      # goes up when the same words have to be made again
one, busy = threading.RLock(), threading.Lock()   # one for the settings, busy while a voice talks
log = lambda e: None
soft = find.QUIET | subprocess.BELOW_NORMAL_PRIORITY_CLASS
NUM = lambda x, a, b, other=0.: min(b, max(a, float(x))) if isinstance(x, (int, float)) and not isinstance(x, bool) and x == x else other
text1 = lambda x, n: ' '.join(re.sub(r'[\x00-\x1f\x7f]', ' ', str(x or '')).split())[:n]


# ---------- YOUR SETTINGS ----------
def blank():
    return {'voices': [], 'people': {}, 'other': 'mix', 'first': False, 'auto': False, 'low': True}


def clean_voice(v):
    if v.get('kind') not in ('win', 'copy', 'words', 'ready'):
        raise ValueError
    out = {'id': str(v.get('id') or ''), 'name': text1(v.get('name'), 30) or 'My voice', 'kind': v['kind'], 'rate': round(NUM(v.get('rate'), .5, 2, 1.), 2), 'pitch': round(NUM(v.get('pitch'), -12, 12), 1),
           'fun': v['fun'] if v.get('fun') in fx.FUN and not fx.FUN[v['fun']][3] else '', 'lang': v['lang'] if v.get('lang') in LANGS else ''}
    if not re.fullmatch('v[a-z0-9]{4,20}', out['id']):
        raise ValueError
    if v['kind'] == 'win':
        out['win'] = text1(v.get('win'), 80)
    if v['kind'] in ('copy', 'words'):
        if not re.fullmatch('[a-f0-9]{12}', str(v.get('sample'))):
            raise ValueError
        out.update(sample=v['sample'], words=text1(v.get('words'), 600))
    if v['kind'] == 'words':
        out['desc'] = text1(v.get('desc'), 400)
    if v['kind'] == 'ready':
        out.update(speaker=v['speaker'] if v.get('speaker') in READY else 'ryan', mood=text1(v.get('mood'), 200))
    return out


def checked(d):
    out = blank()
    for v in d['voices'][:60]:
        with contextlib.suppress(ValueError, KeyError, TypeError):
            out['voices'].append(clean_voice(v))
    for k, p in list(d['people'].items())[:400]:
        if isinstance(p, dict) and k and p.get('v'):
            out['people'][str(k)[:40]] = {'n': text1(p.get('n') or k, 40), 'v': str(p['v'])[:90]}
    out['other'] = str(d.get('other') or 'mix')[:90]
    out.update({k: bool(d.get(k, out[k])) for k in ('first', 'auto', 'low')})
    return out


_set = None


def load():
    global _set
    with one:
        if _set is None:
            try:
                _set = store.read_json(FILE, checked)
            except OSError:
                _set = blank()
            except ValueError:
                _set = blank()
        return _set


def keep(new):
    global _set
    with one:
        d = checked({**load(), **{k: v for k, v in new.items() if k in blank()}})
        store.write_json(FILE, d)
        _set = d
        return d


# ---------- WHO SAYS IT ----------
def every():
    """Every voice that can be picked: yours first, then the ready ones, and the ones of Windows."""
    out = [{**v, 'mine': 1, 'off': '' if can(v) else 'Needs the AI voices'} for v in load()['voices']]
    if model_of('ready'):
        out += [{'id': 'ai:' + k, 'name': n, 'kind': 'ready', 'speaker': k, 'say': say_, 'rate': 1., 'pitch': 0., 'fun': '', 'lang': '', 'mood': ''} for k, (n, say_) in READY.items()]
    return out + [{'id': 'win:' + n, 'name': n.replace('Microsoft ', ''), 'kind': 'win', 'win': n, 'say': f'Windows, {lang}', 'rate': 1., 'pitch': 0., 'fun': '', 'lang': ''} for n, lang in windows()]


def can(v):
    return v['kind'] == 'win' or bool(model_of(v['kind']) or v['kind'] == 'words' and model_of('copy'))


def find_voice(vid):
    return next((v for v in every() if v['id'] == vid), None)


def mixed(name):
    """Everybody in chat sounds different, and the same person always sounds the same."""
    n = int(hashlib.sha1(name.strip().lower().encode()).hexdigest()[:12], 16)
    row = [v for v in every() if v['id'].startswith('ai:') and v['speaker'] in ('ryan', 'aiden', 'serena', 'vivian', 'uncle_fu', 'eric')] or [v for v in every() if v['id'].startswith('win:') and 'English' in v['say']] or [v for v in every() if v['id'].startswith('win:')]
    if not row:
        return None
    v = dict(row[n % len(row)])
    v['pitch'], v['rate'] = (-3., -1.5, 0., 1.5, 3.)[n // 97 % 5], (.95, 1., 1.06, 1.12)[n // 1013 % 4]
    return v


def voice_of(name, want=''):
    """The voice for a name in chat. want is one you picked yourself."""
    s = load()
    pick = want or (s['people'].get(name.strip().lower()) or {}).get('v') or s['other']
    v = mixed(name or 'chat') if pick == 'mix' else find_voice(pick)
    if v and not can(v):
        if want:
            raise Oops(f'{v["name"]} needs the AI voices. Get them in Voices.')
        v = None
    v = v or mixed(name or 'chat')
    if not v:
        raise Oops("I can't find a voice on this PC. Get the AI voices in Voices, or add one in the Windows settings under Speech.")
    return v


# ---------- WHAT IT SAYS ----------
def readable(p, star=False):
    """A chat message the way you'd say it. p is text, or the parts of a message with emotes in between."""
    from .render import SWEARS
    t = p if isinstance(p, str) else ' '.join(x for x in p if isinstance(x, str))
    t = re.sub(r'(?i)\b(?:https?://|www\.)\S+', ' a link ', t)
    t = chat.EMOJI.sub(' ', t)
    t = re.sub(r'(?<![\w.])@(\w+)', lambda m: m[1].replace('_', ' '), t)
    t = re.sub(r'<3+', ' love ', t).replace('_', ' ')
    t = re.sub(r'(?i)([a-z])\1{3,}', r'\1\1\1', t)
    t = re.sub(r'([!?.,])\1{2,}', r'\1\1', t)
    t = re.sub(r'(?<![\w/\'])(?:w/|[A-Za-z]{1,3})(?![\w\'])', lambda m: SHORT.get(m[0].lower(), m[0]), t)
    if star:
        t = SWEARS.sub('bleep', t)
    if len(t) > 12 and sum(c.isupper() for c in t) > .8 * sum(c.isalpha() for c in t):   # all caps gets spelled out letter by letter sometimes
        t = t[0] + t[1:].lower()
    return ' '.join(t.split())[:MOST]


# ---------- MAKING IT ----------
def path(name):
    m = re.fullmatch(r'tts:([0-9a-f]{14})\.wav', str(name))
    p = m and os.path.join(SAID, m[1] + '.wav')
    return p if p and os.path.exists(p) else None


def about(name):
    try:
        with open(path(name)[:-4] + '.json', encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError, TypeError):
        return {}


def row(name):
    """One of them for the page, the same as the other sounds."""
    a, i = about(name), sounds.about(name)
    if not i:
        return None
    return {'n': name, 't': f'{a.get("by") or "Voice"}: {a.get("text", "")}'[:70], 'g': 'Voice', 'd': '', 'x': a.get('text', ''), 'by': a.get('by', ''), 'ai': bool(a.get('ai')), **{k: v for k, v in i.items() if k != 's'}}


def rows():
    """All of them that were made before."""
    try:
        return [r for n in os.listdir(SAID) if n.endswith('.wav') and ('tts:' + n) in sounds.info() and (r := row('tts:' + n))][-3000:]
    except OSError:
        return []


def say(text, v, who='', take=0, star=False, spoken=False):
    """Says something with a voice. Gives back the name of the sound. The same words with the same voice are only made one time."""
    if not spoken:
        text = readable(text, star)
    text = text1(text, MOST)
    if not re.search(r'\w', text):
        raise Oops("There are no words in this message, so there's nothing to read.")
    if who:
        text = f"{who.replace('_', ' ')} says: {text}"
    how = {k: v.get(k) for k in ('kind', 'win', 'speaker', 'mood', 'sample', 'words', 'desc', 'rate', 'pitch', 'fun', 'lang')}
    key = hashlib.sha1(json.dumps([VER, text, how, int(take)], sort_keys=True).encode()).hexdigest()[:14]
    name = f'tts:{key}.wav'
    with busy:
        if not path(name):
            os.makedirs(SAID, exist_ok=True)
            tmp = os.path.join(SAID, f'~{key}.wav')
            try:
                if v['kind'] == 'win':
                    by_windows(text, v['win'], tmp)
                else:
                    by_ai(text, v, tmp, int(key[:7], 16))
                finish(tmp, os.path.join(SAID, key + '.wav'), v)
                store.write_json(os.path.join(SAID, key + '.json'), {'text': text, 'by': v['name'], 'ai': v['kind'] != 'win'})
            finally:
                with contextlib.suppress(OSError):
                    os.remove(tmp)
    sounds.measure([name])
    if not sounds.about(name):
        raise Oops("The voice didn't say anything. Try it again, or pick another voice.")
    return name


def finish(src, to, v):
    """No silence around it, the speed, the pitch and the effect, and just as loud as all the others."""
    chain = 'aresample=48000'
    if v['pitch']:
        chain += f",rubberband=pitch={2 ** (v['pitch'] / 12):.5f}:pitchq=quality"
    chain += fx.tempo(v['rate'])
    raw = subprocess.run([find.tool('ffmpeg'), '-v', 'error', '-i', src, '-af', chain, '-ac', '2', '-ar', '48000', '-f', 'f32le', '-'], capture_output=True, creationflags=soft).stdout
    a = np.nan_to_num(np.frombuffer(raw[:len(raw) // 8 * 8], np.float32).reshape(-1, 2)).copy()
    a = trimmed(a)
    if len(a) < 2400:
        raise Oops("The voice didn't say anything. Try it again, or pick another voice.")
    if v['fun']:
        ring = fx.FUN[v['fun']][2]
        a = fx.funny(np.concatenate([a, np.zeros((int(ring * 48000), 2), np.float32)]), [{'at': 0, 'len': len(a) / 48000, 'k': v['fun']}])
        a = trimmed(a, -55)
    a = a.mean(1)
    a = a * (.5 / float(np.abs(a).max() + 1e-6))
    for _ in range(2):   # the peaks get lower the first time, so it needs a second look
        a = limited(a * 10 ** ((LOUD - lufs(a)) / 20), .84)
    n = min(240, len(a) // 4)
    a[:n] *= np.linspace(0, 1, n)
    a[-n:] *= np.linspace(1, 0, n)
    with wave.open(to + '~', 'wb') as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(48000)
        w.writeframes((a * 32767).astype('<i2').tobytes())
    store.put(to + '~', to)


def lufs(a):
    """How loud it is for your ears. A short one goes round a few times, because there's nothing to measure in half a second."""
    x = np.tile(a, max(1, int(np.ceil(96000 / len(a))))).astype('<f4').tobytes()
    say = subprocess.run([find.tool('ffmpeg'), '-hide_banner', '-nostats', '-f', 'f32le', '-ar', '48000', '-ac', '1', '-i', '-', '-af', 'ebur128', '-f', 'null', '-'], input=x, capture_output=True, creationflags=soft).stderr.decode('utf-8', 'replace')
    got = re.findall(r'I:\s+(-?[\d.]+) LUFS', say)
    return max(-50., float(got[-1])) if got else -20.


def limited(a, most):
    """Turns the volume down for a moment at every peak, so nothing gets cut off."""
    k = 48   # a millisecond
    top = np.abs(np.concatenate([a, np.zeros(-len(a) % k)])).reshape(-1, k).max(1)
    need = np.minimum(1, most / np.maximum(top, 1e-6))
    pad = np.concatenate([np.ones(6), need, np.ones(6)])
    need = np.lib.stride_tricks.sliding_window_view(pad, 13).min(1)   # a bit before and after the peak too
    pad = np.concatenate([np.full(6, need[0]), need, np.full(6, need[-1])])
    soft_ = np.convolve(pad, np.ones(13) / 13, 'valid')
    at = np.arange(len(a)) / k - .5
    return np.clip(a * np.interp(at, np.arange(len(soft_)), soft_), -most, most)


def trimmed(a, under=-42):
    k = 480
    db = 20 * np.log10(np.sqrt((a[:len(a) // k * k].reshape(-1, k * 2) ** 2).mean(1)) + 1e-7) if len(a) >= k else np.zeros(0)
    on = np.flatnonzero(db > max(-70, db.max() + under)) if len(db) else []
    return a[max(0, on[0] * k - 1440):on[-1] * k + k + 4800] if len(on) else a[:0]


# ---------- THE VOICES OF WINDOWS ----------
PS = r'''$ErrorActionPreference='Stop'
[Console]::OutputEncoding=New-Object System.Text.UTF8Encoding $false
$job=[IO.File]::ReadAllText($env:JELX_SAY)|ConvertFrom-Json
function New-Talk { Add-Type -AssemblyName System.Speech; New-Object System.Speech.Synthesis.SpeechSynthesizer }
$new=$false
try { Add-Type -AssemblyName System.Runtime.WindowsRuntime; [void][Windows.Media.SpeechSynthesis.SpeechSynthesizer,Windows.Media.SpeechSynthesis,ContentType=WindowsRuntime]; $all=[Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices; $new=$all.Count -gt 0 } catch { }
if ($job.do -eq 'list') {
  $out=@(); if ($new) { $all|ForEach-Object { $out+=@{n=$_.DisplayName;l=$_.Language} } }
  try { $s=New-Talk; $s.GetInstalledVoices()|Where-Object { $_.Enabled }|ForEach-Object { $out+=@{n=$_.VoiceInfo.Name;l=$_.VoiceInfo.Culture.Name} } } catch { }
  ConvertTo-Json -Compress -InputObject @($out); exit
}
$v=$null; if ($new) { $v=$all|Where-Object { $_.DisplayName -eq $job.voice }|Select-Object -First 1 }
if ($v) {
  $s=New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer; $s.Voice=$v
  $m=([System.WindowsRuntimeSystemExtensions].GetMethods()|Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
  $t=$m.MakeGenericMethod([Windows.Media.SpeechSynthesis.SpeechSynthesisStream]).Invoke($null,@($s.SynthesizeTextToStreamAsync($job.text))); [void]$t.Wait(30000)
  $in=[System.IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($t.Result); $f=[IO.File]::Create($job.out); $in.CopyTo($f); $f.Close()
} else { $s=New-Talk; $s.SelectVoice($job.voice); $s.SetOutputToWaveFile($job.out); $s.Speak([string]$job.text); $s.Dispose() }
'ok'
'''


def powershell(job, wait=60):
    f = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
    try:
        with f:
            json.dump(job, f, ensure_ascii=False)
        r = subprocess.run([os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), r'System32\WindowsPowerShell\v1.0\powershell.exe'), '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-Command', PS],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=wait, creationflags=soft, env={**os.environ, 'JELX_SAY': f.name})
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Oops("The voice of Windows didn't answer. Try it again.") from e
    finally:
        with contextlib.suppress(OSError):
            os.remove(f.name)
    if r.returncode:
        print('voice:', r.stderr.decode('utf-8', 'replace')[-600:])
        raise Oops("The voice of Windows didn't work. Pick another one, and try it again.")
    return r.stdout.decode('utf-8', 'replace')


_win, NAMES = None, {'en': 'English', 'de': 'German', 'nl': 'Dutch', 'fr': 'French', 'es': 'Spanish', 'it': 'Italian', 'pt': 'Portuguese', 'ru': 'Russian', 'ja': 'Japanese', 'ko': 'Korean', 'zh': 'Chinese', 'pl': 'Polish', 'sv': 'Swedish', 'da': 'Danish', 'nb': 'Norwegian', 'fi': 'Finnish', 'tr': 'Turkish'}


def windows():
    """The names of the voices that Windows has, and their language. A few are in there twice under almost the same name, and then the newer one stays."""
    global _win
    if _win is None:
        try:
            got = json.loads(powershell({'do': 'list'}, 40).strip() or '[]')
        except (Oops, ValueError):
            return []
        out = {}
        for v in got:
            out.setdefault(v['n'].removesuffix(' Desktop').lower(), (v['n'], NAMES.get(v['l'][:2].lower(), v['l'])))
        _win = list(out.values())
    return _win


def by_windows(text, voice, to):
    powershell({'do': 'say', 'voice': voice, 'text': text, 'out': to})
    if not os.path.exists(to) or os.path.getsize(to) < 1000:
        raise Oops("The voice of Windows didn't say anything. Pick another one, and try it again.")


# ---------- WHERE THE AI VOICES ARE ----------
def ai():
    """The folder with the programs and the models. You can put it on a bigger drive."""
    h = store.settings()['aihome']
    return os.path.join(h, FAR) if h else NEAR


def away():
    """The drive that they're on, if that one isn't there right now."""
    h = store.settings()['aihome']
    return '' if not h or os.path.isdir(h) else os.path.splitdrive(h)[0] or h


def spins(letter):
    """Is it a hard drive with a disk that turns? Those are big and slow. None when Windows doesn't say."""
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.CreateFileW.restype = ctypes.c_void_p
    h = k.CreateFileW(f'\\\\.\\{letter}:', 0, 3, None, 3, 0, None)   # it only asks something about the drive, so it needs no rights to read it
    if h in (None, ctypes.c_void_p(-1).value):
        return None
    try:
        ask, got, n = struct.pack('<IIB3x', 7, 0, 0), ctypes.create_string_buffer(12), ctypes.c_ulong()
        ok = k.DeviceIoControl(ctypes.c_void_p(h), 0x2D1400, ask, len(ask), got, 12, ctypes.byref(n), None)
        return bool(got.raw[8]) if ok and n.value >= 9 else None
    finally:
        k.CloseHandle(ctypes.c_void_p(h))


def drives():
    """The drives that they can go on: where, how much is free, and if it's a slow one."""
    out, own = [], os.path.splitdrive(os.path.abspath(NEAR))[0].upper()
    k = ctypes.WinDLL('kernel32')
    for i in range(26):
        d = f'{chr(65 + i)}:'
        if not k.GetLogicalDrives() >> i & 1 or k.GetDriveTypeW(d + '\\') != 3:   # only the ones that are built in, because a USB stick isn't always there
            continue
        try:
            u = shutil.disk_usage(d + '\\')
        except OSError:
            continue
        if u.total > 3e10:
            out.append({'at': '' if d == own else d + '\\', 'name': d, 'free': u.free, 'slow': spins(d[0])})
    h = store.settings()['aihome']
    if h and h not in [x['at'] for x in out]:
        out.append({'at': h, 'name': h, 'free': shutil.disk_usage(h).free if os.path.isdir(h) else 0, 'slow': None})
    return out


def room():
    """How much is free where they go."""
    h = store.settings()['aihome']
    return shutil.disk_usage(h or store.DATA).free


def go_to(at):
    """Puts them on another drive. What's there already moves along, and the old one only goes away when every file made it."""
    if at not in [x['at'] for x in drives()]:
        raise Oops("That drive isn't there anymore.")
    with one:
        if job['on']:
            raise Oops("It's still busy with the AI voices. Wait until that's done.")
        old, was = ai(), store.settings()['aihome']
        if at == was:
            return
        if away():
            raise Oops(f"They're on {away()}, and that drive isn't there right now.")
        new = os.path.join(at, FAR) if at else NEAR
        if os.path.isdir(new) and os.listdir(new):
            if model_at(new) or not (os.path.isdir(old) and os.listdir(old)):   # they're over there already
                if model_at(new) and all(os.path.exists(os.path.join(new, os.path.relpath(p, old))) for p in glob.glob(os.path.join(glob.escape(old), 'models', '*', 'ready.json'))):
                    empty(old)
                store.save_settings(aihome=at)
                return
        todo = [(os.path.join(d, f), os.path.relpath(os.path.join(d, f), old)) for d, _, fs in os.walk(old) for f in fs]
        of = sum(os.path.getsize(long(a)) for a, _ in todo)
        if shutil.disk_usage(at or store.DATA).free < of + 1e9:
            raise Oops(f"There isn't enough room on that drive. They need {of / 1e9 + 1:.0f} GB.")
        if not todo:   # there's nothing to move yet, and the folder comes with the download
            store.save_settings(aihome=at)
            return
        job.update(on=True, say='Moving the AI voices', got=0, of=of, err='', stop=False)

    def go():
        try:
            with busy:
                talker.stop()
                for a, r in todo:
                    b = os.path.join(new, r)
                    os.makedirs(long(os.path.dirname(b)), exist_ok=True)
                    with open(long(a), 'rb') as x, open(long(b), 'wb') as y:
                        while z := x.read(1 << 22):
                            if job['stop']:
                                raise find.Stopped
                            y.write(z)
                            job['got'] += len(z)
                    if os.path.getsize(long(a)) != os.path.getsize(long(b)):
                        raise OSError(f'not all of {r}')
                store.save_settings(aihome=at)
                empty(old)
            job.update(say='moved')
        except find.Stopped:
            empty(new)
            job.update(say='')
        except Exception as e:
            log(e)
            empty(new)
            job.update(say='', err="Moving didn't work, so they're still where they were.")
        finally:
            job['on'] = False
    threading.Thread(target=go, daemon=True).start()


def long(p):
    return '\\\\?\\' + os.path.abspath(p)   # some names in there are longer than Windows normally likes


def empty(d):
    """Only takes away what DungeonClips put there itself."""
    for n in ('lib', 'lib-new', 'programs', 'models'):
        shutil.rmtree(long(os.path.join(d, n)), ignore_errors=True)
    with contextlib.suppress(OSError):
        os.rmdir(d)


def model_at(d):
    return os.path.exists(os.path.join(d, 'lib', 'ready.json')) and bool(glob.glob(os.path.join(glob.escape(d), 'models', '*', 'ready.json')))


# ---------- THE AI VOICES ----------
class Talker:
    """The process with the AI in it. It starts when it's needed, and stops when nobody asked for anything for a while."""
    p, q, last = None, None, 0.

    def start(self):
        log_ = open(os.path.join(store.SAVES, 'ai-voices.log'), 'w', encoding='utf-8', errors='replace')
        self.p = subprocess.Popen([python(), '-X', 'utf8', '-u', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'speak_ai.py'), os.path.join(ai(), 'lib')],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log_, text=True, encoding='utf-8', creationflags=soft, cwd=ai())
        log_.close()
        self.q = queue.Queue()
        threading.Thread(target=lambda p, q: [q.put(x) for x in p.stdout] + [q.put('')], args=(self.p, self.q), daemon=True).start()
        r = self.read(240)
        if not r.get('ok'):
            self.stop()
            raise Oops(why(r))
        threading.Thread(target=self.watch, args=(self.p,), daemon=True).start()
        return r

    def read(self, wait):
        end = time.time() + wait
        while time.time() < end:
            try:
                x = self.q.get(timeout=1)
            except queue.Empty:
                continue
            if not x:
                return {'err': 'it stopped'}
            with contextlib.suppress(ValueError):
                return json.loads(x)
        return {'err': 'it took too long'}

    def ask(self, wait=300, **k):
        if not self.p or self.p.poll() is not None:
            self.start()
        self.last = time.time() + wait
        try:
            self.p.stdin.write(json.dumps(k) + '\n')
            self.p.stdin.flush()
            r = self.read(wait)
        except OSError:
            r = {'err': 'it stopped'}
        self.last = time.time()
        if not r.get('ok'):
            if r.get('err', '').startswith('it '):
                self.stop()
            raise Oops(why(r))
        return r

    def watch(self, p):
        while p.poll() is None:
            time.sleep(3)
            if time.time() - self.last > 120 and self.last and busy.acquire(blocking=False):
                try:
                    if self.p is p and time.time() - self.last > 120:
                        return self.stop()
                finally:
                    busy.release()

    def stop(self):
        p, self.p = self.p, None
        if p and p.poll() is None:
            with contextlib.suppress(OSError):
                p.stdin.close()
            try:
                p.wait(3)
            except subprocess.TimeoutExpired:
                p.kill()


talker = Talker()
atexit.register(talker.stop)


def why(r):
    e = r.get('err') or ''
    if r.get('full'):
        return 'Your graphics card is full. Close a game or another program, and try it again.'
    if 'took too long' in e:
        return 'The AI voice took too long, so I stopped it. Try a shorter text.'
    if 'DLL' in e or 'WinError 126' in e or 'WinError 1114' in e:
        return "The AI voices can't start on this PC. Most of the time the Visual C++ Redistributable from Microsoft fixes it."
    return "The AI voice didn't work. Try it again. " + (f'It said: {e[:160]}' if e and not e.startswith('it ') else '')


def python():
    p = os.path.join(os.path.dirname(sys.executable), 'python.exe')
    return p if os.path.exists(p) else sys.executable


def nvidia():
    """The name of the graphics card, its driver, and how much memory it has and has free, in MB."""
    if (t := os.environ.get('CLIPLINE_CARD')) is not None:   # only when testing
        t = t.strip()
    else:
        try:
            t = subprocess.run(['nvidia-smi', '--query-gpu=name,driver_version,memory.total,memory.free', '--format=csv,noheader,nounits'], capture_output=True, text=True, timeout=15, creationflags=find.QUIET).stdout.strip().splitlines()[0]
        except (OSError, IndexError, subprocess.SubprocessError):
            t = ''
    try:
        n, d, a, b = [x.strip() for x in t.split(',')]
        return {'name': n, 'driver': float('.'.join(d.split('.')[:2])), 'all': int(a), 'free': int(b)}
    except ValueError:
        return None


_card = [0]


def card():
    """What to get for this PC. It doesn't change, so it only looks one time."""
    if _card == [0]:
        g = nvidia()
        torch = 'cu130' if g and g['driver'] >= 580 and not re.search(r'\b(GTX (9|10)\d\d|TITAN|Quadro [PMK])', g['name']) else 'cu126' if g and g['driver'] >= 560 else 'cpu'
        _card[0] = {'torch': torch, 'name': g['name'] if g else '', 'size': 'big' if g and torch != 'cpu' and g['all'] >= 7500 else 'small', 'old': bool(g and torch == 'cpu')}
    return _card[0]


def folder(kind, size):
    return os.path.join(ai(), 'models', f'{kind}-{size}')


def model_of(kind):
    """The folder with a model that's completely there."""
    if not os.path.exists(os.path.join(ai(), 'lib', 'ready.json')):
        return ''
    return next((folder(kind, s) for s in ('big', 'small') if os.path.exists(os.path.join(folder(kind, s), 'ready.json'))), '')


def by_ai(text, v, to, seed):
    kind = v['kind']
    if kind == 'words' and model_of('copy'):   # a voice you described gets copied from what it said first, so it stays the same person
        kind = 'copy'
    run_ai(kind, text, v, to, seed)


def run_ai(kind, text, v, to, seed):
    at = model_of(kind)
    if not at:
        raise Oops(f"Your AI voices are on {away()}, and that drive isn't there right now." if away() else 'This voice needs the AI voices. Get them in Voices.')
    if live():
        raise Oops("You're live right now, and AI voices use your graphics card. Pick a Windows voice, or wait until your stream is over.")
    if talker.p is None or talker.p.poll() is not None:
        g, need = nvidia(), 5000 if at.endswith('big') else 3000
        if g and card()['torch'] != 'cpu' and g['free'] < need:
            raise Oops(f"Your graphics card only has {g['free'] / 1000:.1f} GB free, and this voice needs {need / 1000:.0f}. Close a game or another program first.")
    talker.ask(300 if card()['torch'] != 'cpu' else 900, kind=kind, model=at, text=text, lang=v.get('lang') or '', seed=seed, out=to, sample=sample_path(v['sample']) if v.get('sample') else '', words=v.get('words') or '',
               desc=v.get('desc') or '', speaker=v.get('speaker') or '', mood=v.get('mood') or '')


# ---------- A VOICE TO COPY ----------
def sample_path(k):
    return os.path.join(OWN, k + '.wav')


def sample(src, start=0., long=0.):
    """Gets the best few seconds out of a file: no silence around it, and it stops at the end of a word. It also writes down what's said, because the copy gets better with that."""
    os.makedirs(OWN, exist_ok=True)
    tmp = os.path.join(OWN, f'~{os.getpid()}-{threading.get_ident()}.wav')
    try:
        r = subprocess.run([find.tool('ffmpeg'), '-v', 'error', '-y', *(['-ss', f'{start:.3f}'] if start else []), '-t', f'{min(24, long or 24):.3f}', '-i', src, '-map', '0:a:0', '-vn', '-af', 'highpass=f=60,aresample=16000', '-ac', '1', '-c:a', 'pcm_s16le', tmp],
                           capture_output=True, creationflags=soft)
        if r.returncode or not os.path.exists(tmp):
            raise Oops("I can't find any sound in that file.")
        ws = find.words_of(find.read_sound(tmp))
        if not ws or ws[-1][1] - ws[0][0] < 2.5:
            raise Oops('I need at least 3 seconds of somebody talking, without music. 10 seconds is even better.')
        a, n = max(0, ws[0][0] - .1), len(ws)
        while n > 1 and ws[n - 1][1] - a > 15:   # up to 15 seconds, and not in the middle of a word
            n -= 1
        ends = [i for i in range(n) if re.search(r'(?<!\.)[.!?]$', str(ws[i][2])) and ws[i][1] - a > 6]
        n = ends[-1] + 1 if ends else n
        b = min(ws[n - 1][1] + .2, (ws[n - 1][1] + ws[n][0]) / 2 if n < len(ws) else 1e9)
        raw = subprocess.run([find.tool('ffmpeg'), '-v', 'error', '-ss', f'{start + a:.3f}', '-t', f'{b - a:.3f}', '-i', src, '-map', '0:a:0', '-vn', '-af', 'highpass=f=60,aresample=24000', '-ac', '1', '-f', 'f32le', '-'], capture_output=True, creationflags=soft).stdout
        x = np.frombuffer(raw[:len(raw) // 4 * 4], np.float32)
        x = x * min(20, .8 / max(1e-4, float(np.abs(x).max())))
        return kept(x, 24000, ' '.join(w[2] for w in ws[:n]))
    finally:
        with contextlib.suppress(OSError):
            os.remove(tmp)


def kept(x, rate, words):
    data = (np.clip(x, -1, 1) * 32767).astype('<i2').tobytes()
    k = hashlib.sha1(data).hexdigest()[:12]
    os.makedirs(OWN, exist_ok=True)
    with wave.open(sample_path(k), 'wb') as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(rate)
        w.writeframes(data)
    return {'sample': k, 'words': words, 'len': round(len(x) / rate, 1)}


def design(desc, lang=''):
    """Makes a new voice from a description. The first thing it says is what gets copied after that."""
    desc = text1(desc, 400)
    if len(desc) < 8:
        raise Oops('Describe the voice first. Like: an old wizard with a deep, slow voice.')
    os.makedirs(OWN, exist_ok=True)
    tmp = os.path.join(OWN, f'~new-{os.getpid()}.wav')
    with busy:
        try:
            run_ai('words', HELLO, {'desc': desc, 'lang': lang}, tmp, int(time.time()) % 1000003)   # something else every time you press it
            raw = subprocess.run([find.tool('ffmpeg'), '-v', 'error', '-i', tmp, '-ac', '1', '-ar', '24000', '-f', 'f32le', '-'], capture_output=True, creationflags=soft).stdout
        finally:
            with contextlib.suppress(OSError):
                os.remove(tmp)
    a = trimmed(np.repeat(np.frombuffer(raw[:len(raw) // 4 * 4], np.float32)[:, None], 2, 1))
    return kept(a[:, 0], 24000, HELLO)


# ---------- GETTING THE AI VOICES ----------
job = {'on': False, 'say': '', 'got': 0, 'of': 0, 'err': '', 'stop': False}


def to_get(kinds):
    """The files that aren't there yet: (what, where it goes, address, size, checksum)."""
    out, c = [], card()
    if not os.path.exists(os.path.join(ai(), 'lib', 'ready.json')):
        out += [('the programs', os.path.join(ai(), 'programs', n), u, size, sha) for n, u, size, sha in voicefiles.TORCH[c['torch']] + voicefiles.PROGRAMS]
    for k in kinds:
        size = c['size'] if (k, c['size']) in voicefiles.MODELS else 'big'
        if not model_of(k) and not os.path.exists(os.path.join(folder(k, size), 'ready.json')):
            repo, rev, files = voicefiles.MODELS[k, size]
            out += [(repo.split('/')[-1], os.path.join(folder(k, size), *n.split('/')), f'https://huggingface.co/{repo}/resolve/{rev}/{n}', n_, sha) for n, n_, sha in files]
    return out


def sizes():
    """How big every part is, in bytes, so the page can say it before you press anything."""
    c = card()
    return {'programs': 0 if os.path.exists(os.path.join(ai(), 'lib', 'ready.json')) else sum(r[2] for r in voicefiles.TORCH[c['torch']] + voicefiles.PROGRAMS),
            **{k: sum(r[1] for r in voicefiles.MODELS[k, c['size'] if (k, c['size']) in voicefiles.MODELS else 'big'][2]) for k in ('copy', 'words', 'ready')}}


def live():
    from . import studio
    return bool(studio.now.get('stream'))


def fetch(url, to, size, sha, job=job):
    """One file. It goes on where it stopped, and it only counts when it's exactly the right one. A short sha is one from GitHub, and those also count how big it is."""
    new = lambda: hashlib.sha256() if len(sha) != 40 else hashlib.sha1(b'blob %d\0' % size)
    if os.path.exists(to) and os.path.getsize(to) == size:
        job['got'] += size
        return
    if (t := os.environ.get('CLIPLINE_VOICES')):   # only when testing
        url = t + url.split('://', 1)[1]
    os.makedirs(os.path.dirname(to), exist_ok=True)
    part, base = to + '.part', job['got']
    tries = 0
    while (tries := tries + 1) < 7:
        h, n = new(), 0
        if os.path.exists(part):
            if os.path.getsize(part) > size:
                os.remove(part)
            else:
                with open(part, 'rb') as f:
                    while x := f.read(1 << 22):
                        h.update(x)
                        n += len(x)
        try:
            if n < size:
                q = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0', **({'Range': f'bytes={n}-'} if n else {})})
                with urllib.request.urlopen(q, timeout=60) as r:
                    if n and r.status != 206:   # it starts all over
                        h, n = new(), 0
                    with open(part, 'ab' if n else 'wb') as f:
                        while x := r.read(1 << 20):
                            if job['stop']:
                                raise find.Stopped
                            if live():   # it would take the internet away from your stream
                                raise OSError('waiting for the end of the stream')
                            f.write(x)
                            h.update(x)
                            n += len(x)
                            job['got'] = base + n
            if n == size and (not sha or h.hexdigest() == sha):
                store.put(part, to)
                job['got'] = base + size
                return
            if n >= size:   # the wrong file, so there's no use in going on with it
                os.remove(part)
        except OSError as e:
            print('download:', to, e)
            if getattr(e, 'errno', 0) == 28 or shutil.disk_usage(os.path.dirname(to)).free < 5e8:
                raise Oops('Your disk is full. Make some room and press the button again. It goes on where it stopped.') from e
        job['got'] = base
        if live():
            say, job['say'] = job['say'], 'Waiting until your stream is over'
            while live() and not job['stop']:
                time.sleep(1)
            job['say'], tries = say, 0
        for _ in range(min(20, 2 ** tries) * 5):
            if job['stop']:
                raise find.Stopped
            time.sleep(.2)
    raise Oops(f"I couldn't download {os.path.basename(to)}. Press the button again in a bit. It goes on where it stopped.")


def unpack():
    """Puts the programs in a folder of their own. The Python of DungeonClips itself doesn't change."""
    new, lib = os.path.join(ai(), 'lib-new'), os.path.join(ai(), 'lib')
    shutil.rmtree(long(new), ignore_errors=True)
    todo = [os.path.join(ai(), 'programs', r[0]) for r in voicefiles.TORCH[card()['torch']] + voicefiles.PROGRAMS]
    for i, w in enumerate(todo):
        job['say'] = f'Unpacking {i + 1} of {len(todo)}'
        with zipfile.ZipFile(w) as z:
            for x in z.infolist():
                if job['stop']:
                    raise find.Stopped
                n = x.filename
                if m := re.match(r'[^/]+\.data/(purelib|platlib)/(.+)', n):
                    n = m[2]
                elif re.match(r'[^/]+\.data/', n) or n.startswith('torch/include/') or n.endswith('/'):
                    continue
                to = os.path.abspath(os.path.join(new, *n.split('/')))
                if not to.startswith(os.path.abspath(new) + os.sep):
                    raise Oops('One of the files is damaged. Press the button again.')
                os.makedirs(long(os.path.dirname(to)), exist_ok=True)
                with z.open(x) as a, open(long(to), 'wb') as b:
                    shutil.copyfileobj(a, b, 1 << 20)
    talker.stop()
    shutil.rmtree(long(lib), ignore_errors=True)
    os.rename(new, lib)
    job['say'] = 'Trying if it works'
    try:
        r = talker.start()
    finally:
        talker.stop()
    if card()['torch'] != 'cpu' and not r.get('card'):
        raise Oops("The programs are there, but they can't use your graphics card. Update its driver, and press the button again.")
    store.write_json(os.path.join(lib, 'ready.json'), {'torch': r.get('torch'), 'card': r.get('card')})
    shutil.rmtree(os.path.join(ai(), 'programs'), ignore_errors=True)


def get(kinds):
    kinds = [k for k in ('copy', 'words', 'ready') if k in kinds]
    with one:
        if job['on']:
            raise Oops("It's already busy with that.")
        if live():
            raise Oops("You're live right now, and a big download can make your stream lag. Do this when your stream is over.")
        if away():
            raise Oops(f"The AI voices go on {away()}, and that drive isn't there right now. Pick another one.")
        files = to_get(kinds)
        of = sum(f[3] for f in files)
        have = sum(os.path.getsize(p) for f in files for p in (f[1], f[1] + '.part') if os.path.exists(p))
        programs = any(f[0] == 'the programs' for f in files)
        free = room()
        if free < of - have + (6e9 if programs else 1e9):
            raise Oops(f"There isn't enough room on your disk. You need {(of - have + (6e9 if programs else 1e9)) / 1e9:.0f} GB, and there's {free / 1e9:.0f} GB free.")
        job.update(on=True, say='Starting', got=0, of=of, err='', stop=False)

    def go():
        try:
            for what, to, url, size, sha in files:
                job['say'] = f'Downloading {what}'
                fetch(url, to, size, sha)
            if programs:
                unpack()
            for k in {os.path.dirname(f[1]) for f in files if f'{os.sep}models{os.sep}' in f[1] and os.path.basename(f[1]) == 'config.json' and 'speech_tokenizer' not in f[1]}:
                store.write_json(os.path.join(k, 'ready.json'), {'ok': 1})
            job.update(say='done')
        except find.Stopped:
            job.update(say='', err='')
        except Oops as e:
            job.update(say='', err=str(e))
        except Exception as e:
            log(e)
            job.update(say='', err="Something went wrong. Press the button again. It goes on where it stopped.")
        finally:
            job['on'] = False
    threading.Thread(target=go, daemon=True).start()


def drop_ai():
    """Takes the programs and the models off the disk. Your own voices stay."""
    if job['on']:
        raise Oops('Stop the download first.')
    with busy:
        talker.stop()
        empty(ai())


def disk():
    n = 0
    for d, _, files in os.walk(ai()):
        for f in files:
            with contextlib.suppress(OSError):
                n += os.path.getsize(os.path.join(d, f))
    return n


# ---------- FOR THE PAGE ----------
def state(all_=True):
    s = load()
    out = {'job': {k: job[k] for k in ('on', 'say', 'got', 'of', 'err')}, 'has': {k: bool(model_of(k)) for k in ('copy', 'words', 'ready')}, 'lib': os.path.exists(os.path.join(ai(), 'lib', 'ready.json')), 'at': store.settings()['aihome'], 'away': away()}
    if all_:
        out.update(voices=every(), people=s['people'], other=s['other'], first=s['first'], auto=s['auto'], low=s['low'], card=card(), sizes=sizes(), drives=drives(), funs={k: f[0] for k, f in fx.FUN.items() if not f[3]}, langs=LANGS, ready={k: v for k, v in READY.items()}, hello=HELLO)
    return out


def do(b):
    from . import files
    what = b.get('do')
    if what == 'state':
        return state(not b.get('short'))
    if what == 'keep':
        keep(b['new'])
        return state()
    if what == 'voice':   # a new one, or a change
        v = clean_voice(b['voice'])
        with one:
            vs = [dict(x) for x in load()['voices']]
            at = next((i for i, x in enumerate(vs) if x['id'] == v['id']), None)
            if at is None:
                vs.append(v)
            else:
                vs[at] = v
            keep({'voices': vs})
        return state()
    if what == 'gone':
        with one:
            s = load()
            keep({'voices': [v for v in s['voices'] if v['id'] != b['id']], 'people': {k: p for k, p in s['people'].items() if p['v'] != b['id']}, 'other': 'mix' if s['other'] == b['id'] else s['other']})
        return state()
    if what == 'try':   # a voice that isn't saved yet can talk too
        v = clean_voice({'id': 'vtrying', 'name': 'x', **b['voice']}) if isinstance(b['voice'], dict) else find_voice(b['voice'])
        if not v:
            raise Oops("That voice isn't there anymore.")
        n = say(b.get('text') or HELLO, v, take=int(NUM(b.get('take'), 0, 999)))
        return {'f': n, 'sound': row(n)}
    if what == 'say':
        who = text1(b.get('who'), 40)
        v = voice_of(who, str(b.get('voice') or ''))
        n = say(b['text'], v, who if load()['first'] and b.get('chat') else '', int(NUM(b.get('take'), 0, 999)), bool(b.get('star')))
        return {'f': n, 'sound': row(n), 'voice': v['id'], 'by': v['name'], 'path': path(n) if b.get('path') else ''}
    if what == 'mine':   # keeps it with your own sounds
        p, a = path(b['f']), about(b['f'])
        if not p:
            raise Oops("That sound isn't there anymore.")
        tmp = os.path.join(SAID, f'~mine-{threading.get_ident()}.wav')
        shutil.copyfile(p, tmp)
        return {'f': sounds.add_own(f'{a.get("by") or "Voice"} {a.get("text", "")}'[:48].strip() + '.wav', tmp)}
    if what == 'person':
        k = text1(b['name'], 40)
        if not k:
            raise Oops('Type a name first.')
        with one:
            ps = dict(load()['people'])
            ps.pop(k.lower(), None)
            if b.get('v'):
                ps[k.lower()] = {'n': k, 'v': b['v']}
            keep({'people': ps})
        return state()
    if what == 'file':
        p = files.pick('file', 'Pick a sound or a video with the voice in it')
        return sample(p) if p else {'no': 1}
    if what == 'rec':   # what you just said into your microphone
        os.makedirs(OWN, exist_ok=True)
        tmp = os.path.join(OWN, f'~rec-{threading.get_ident()}.wav')
        try:
            with open(tmp, 'wb') as f:
                f.write(base64.b64decode(b['data'].split(',', 1)[-1]))
            return sample(tmp)
        finally:
            with contextlib.suppress(OSError):
                os.remove(tmp)
    if what == 'clip':   # a piece of the clip that's open
        c = store.clip_of(store.load(b['vod']), b['clip'])
        a = NUM(b['at'], 0, c['len'])
        return sample(os.path.join(store.folder(b['vod']), c['id'] + '.mp4'), a, NUM(b['len'], 3, 24, 20.))
    if what == 'design':
        return design(b['desc'], b.get('lang') if b.get('lang') in LANGS else '')
    if what == 'get':
        get(b['kinds'])
        return state(False)
    if what == 'stop':
        job['stop'] = True
        return state(False)
    if what == 'to':
        go_to(str(b['at']))
        return state()
    if what == 'drop':
        drop_ai()
        return state()
    if what == 'disk':
        return {'n': disk()}
    raise ValueError
