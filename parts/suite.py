"""The Suite: a folder with shortcuts to your other streaming tools. Whatever is in the folder is a tile in DungeonClips."""
import base64, hashlib, json, os, subprocess, threading
from . import store
from .find import Oops

FOLDER = os.path.join(store.DATA, 'suite')
PICS = os.path.join(store.SAVES, 'suite')
KINDS = ('.lnk', '.url')
lock = threading.Lock()

# Windows is the one who can read a shortcut and take the picture out of a program
ASK = r'''
$ErrorActionPreference = 'Stop'; [Console]::OutputEncoding = New-Object Text.UTF8Encoding $false
Add-Type -AssemblyName System.Drawing
Add-Type -Namespace W -Name Ico -MemberDefinition '[DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern uint PrivateExtractIconsW(string f, int i, int w, int h, IntPtr[] o, uint[] n, uint c, uint g); [DllImport("user32.dll")] public static extern bool DestroyIcon(IntPtr h);'
$sh = New-Object -ComObject WScript.Shell
$out = foreach ($l in ([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($env:SUITE_LIST)) | ConvertFrom-Json)) {
  $say = ''; $to = ''; $from = ''; $n = 0
  try {
    $s = $sh.CreateShortcut($l.file); $to = $s.TargetPath; $line = ''
    if ($l.file -like '*.url') { foreach ($x in [IO.File]::ReadAllLines($l.file)) { if ($x -match '^IconFile=(.+)') { $from = $matches[1] } elseif ($x -match '^IconIndex=(\d+)') { $n = [int]$matches[1] } } }
    else { $say = $s.Description; $line = $s.Arguments; if ($s.IconLocation -match '^(.+),(-?\d+)$') { $from = $matches[1]; $n = [int]$matches[2] } else { $from = $to } }
    $from = [Environment]::ExpandEnvironmentVariables($from); $h = New-Object IntPtr[] 1
    if ($from -and [W.Ico]::PrivateExtractIconsW($from, $n, 128, 128, $h, (New-Object uint32[] 1), 1, 0) -ge 1 -and $h[0] -ne [IntPtr]::Zero) {
      $i = [Drawing.Icon]::FromHandle($h[0]); $b = $i.ToBitmap(); $b.Save($l.pic, [Drawing.Imaging.ImageFormat]::Png); $b.Dispose(); [void][W.Ico]::DestroyIcon($h[0])
    }
  } catch { }
  [pscustomobject]@{ id = $l.id; say = "$say"; to = "$to"; line = "$line" }
}
ConvertTo-Json @($out) -Compress
'''


def listed():
    """The shortcuts in the folder. The id changes when a shortcut changes, so its picture gets made again."""
    try:
        with os.scandir(FOLDER) as d:
            all_ = [(f.name, f.path, f.stat()) for f in d if f.is_file() and f.name.lower().endswith(KINDS)]
    except OSError:
        return []
    return [{'id': hashlib.sha1(f'{n}|{s.st_mtime_ns}|{s.st_size}'.encode()).hexdigest()[:16], 'name': os.path.splitext(n)[0], 'file': p} for n, p, s in sorted(all_, key=lambda x: x[0].lower())][:60]


def look():
    items, book = listed(), os.path.join(PICS, 'known.json')
    with lock:
        try:
            with open(book, encoding='utf8') as f:
                known = json.load(f)
        except (OSError, ValueError):
            known = {}
        new = [x for x in items if x['id'] not in known]
        if new:
            os.makedirs(PICS, exist_ok=True)
            want = json.dumps([{'id': x['id'], 'file': x['file'], 'pic': pic(x['id'])} for x in new])
            try:
                r = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-EncodedCommand', base64.b64encode(ASK.encode('utf-16-le')).decode()], capture_output=True, timeout=40, creationflags=0x08000000,
                                   env={**os.environ, 'SUITE_LIST': base64.b64encode(want.encode()).decode()})
                got = json.loads(r.stdout.decode('utf8', 'replace') or '[]')
                for x in got if isinstance(got, list) else [got]:
                    known[x['id']] = {k: str(x.get(k) or '')[:1000] for k in ('say', 'to', 'line')}
            except (OSError, ValueError, KeyError, subprocess.SubprocessError):
                pass   # the tiles are there without a picture then, and it tries again next time
            here = {x['id'] for x in items}
            for i in set(known) - here:
                known.pop(i)
                try:
                    os.remove(pic(i))
                except OSError:
                    pass
            with open(book, 'w', encoding='utf8') as f:
                json.dump(known, f)
    me = os.path.normcase(store.HERE + os.sep)
    out = []
    for x in items:
        k = known.get(x['id'], {})
        if me in os.path.normcase(k.get('to', '') + '|' + k.get('line', '')):
            continue   # that's DungeonClips, and you're in it already
        out.append({'id': x['id'], 'name': x['name'], 'say': k.get('say', ''), 'pic': os.path.exists(pic(x['id']))})
    return {'items': out}


def pic(i):
    return os.path.join(PICS, i + '.png')


def do(b):
    if b.get('do') == 'folder':
        os.makedirs(FOLDER, exist_ok=True)
        os.startfile(FOLDER)
        return {}
    if b.get('do') == 'open':   # only what is in the folder, never a path from the page
        x = next((x for x in listed() if x['id'] == b.get('id')), None)
        if not x:
            raise Oops('That shortcut changed or is gone. Try it again.')
        try:
            os.startfile(x['file'])
        except OSError:
            raise Oops(f"{x['name']} didn't open. Is it still on this PC?")
        return {}
    return look()
