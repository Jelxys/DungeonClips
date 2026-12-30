"""A small copy of the whole stream, like a proxy in Premiere. The Source view jumps around in it. What ends up in a clip still comes from the big one.

Twitch already has a small size of every VOD, so that one gets copied the way it is. Your own recording gets made smaller here.
"""
import os, re, shutil, subprocess, threading
from . import find, store, youtube
from .find import Oops

FILE, WIDTH, TALL = 'source.mp4', 640, 540
going, wrong = {}, {}    # the VODs that get a copy right now, and what went wrong with the last try
door, one = threading.Lock(), threading.Lock()


def path(vid):
    return os.path.join(store.folder(vid), FILE)


def guess(v):
    """About how big the copy gets, in bytes."""
    return round((v['length'] or 3600) * (79_000 if find.is_link(str(v.get('src') or '')) else 50_000))


def state(v):
    """What the page needs to know: how far it is, or how big it is, or how big it's going to be."""
    g = going.get(v['id'])
    if g:
        return {'say': g['say'], 'part': round(g['part'], 3), 'off': g['job'].off}
    try:
        f = os.stat(path(v['id']))
        return {'size': f.st_size, 'made': int(f.st_mtime)}
    except OSError:
        return {'guess': guess(v), 'e': wrong.get(v['id'], '')}


def tidy(vid):
    """Takes away half of a copy."""
    d = store.folder(vid)
    for n in os.listdir(d):
        if re.match(r'source-(raw|new)\b', n):
            try:
                os.remove(os.path.join(d, n))
            except OSError:
                pass


def smaller(src, out, length, tell):
    """Makes a small video out of a big one. It goes easy on the computer, so you can keep working."""
    def line(x):
        if x.startswith('out_time_us=') and x[12:].isdigit():
            tell(int(x[12:]) / 1e6 / max(1, length))
    r = find.start([find.tool('ffmpeg'), '-v', 'error', '-y', '-i', src, '-map', '0:v:0', '-map', '0:a:0', '-vf', f'fps=30,scale={WIDTH}:-2', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '28', '-pix_fmt', 'yuv420p', '-g', '60',
                    '-c:a', 'aac', '-ac', '2', '-b:a', '96k', '-movflags', '+faststart', '-progress', 'pipe:1', '-nostats', out], line=line, creationflags=find.QUIET | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
    if r.returncode:
        raise Oops('I could not make a small copy of that recording. ' + ((r.stderr or '').strip().splitlines() or [''])[-1][:200])


def fetch(src, raw, tell):
    """Gets the smallest size that you can still see things in."""
    def line(x):
        m = re.match(r'~(\d+|NA) (\d+|NA) (\d+|NA) ([\d.]+|NA)$', x)
        if m:
            a, b = (m[1], m[2]) if m[2] not in ('NA', '0') and m[1] != 'NA' else (m[3], m[4])
            if 'NA' not in (a, b) and float(b):
                tell(min(1, float(a) / float(b)))
    py = os.path.join(os.path.dirname(find.sys.executable), 'python.exe')
    get = lambda: find.start([py, '-m', 'yt_dlp', '--ignore-config', '--no-warnings', '--socket-timeout', '30', *find.login([src]), '-f', youtube.SMALL if youtube.is_it(src) else 'w[height>=300]/wv[height>=300]+wa/b', '-N', '8', '--fixup', 'never', '--no-playlist', '--newline',
                    '--progress-template', 'download:~%(progress.fragment_index)s %(progress.fragment_count)s %(progress.downloaded_bytes)s %(progress.total_bytes,progress.total_bytes_estimate)s', '-o', raw + '.%(ext)s', '--', src], line=line)
    r = get()
    if r.returncode and youtube.again(r.stderr, [src]):
        r = get()
    d, n = os.path.split(raw)
    got = [os.path.join(d, x) for x in os.listdir(d) if re.fullmatch(re.escape(n) + r'\.\w{2,4}', x) and not x.endswith(('.part', '.ytdl'))]
    if r.returncode or not got:
        print('source:', (r.stderr or '').strip()[-400:])
        if youtube.is_it(src):
            raise Oops(youtube.why(r.stderr or ''))
        raise Oops("I couldn't get that VOD. Twitch deletes them after a while, and some are only for subscribers.")
    return got[0]


def make(vid):
    """The whole job. It takes a minute or two."""
    v, d = store.load(vid), store.folder(vid)
    new, raw = os.path.join(d, 'source-new.mp4'), os.path.join(d, 'source-raw')

    def tell(say, a, b):
        def go(p):
            going[vid].update(say=say, part=a + (b - a) * max(0, min(1, p)))
        go(0)
        return go
    if shutil.disk_usage(d).free < guess(v) * 2.2 + 2e9:   # for a moment there are two of them
        raise Oops(f'There is not enough room on your disk for a small copy. It needs about {guess(v) * 2.2 / 1e9 + 2:.0f} GB free while it works.')
    tidy(vid)
    try:
        if not find.is_link(v['src']):
            if not os.path.exists(v['src']):
                raise Oops("I can't find that recording anymore.")
            smaller(v['src'], new, v['length'], tell('Making the small copy', 0, 1))
        else:
            got = fetch(v['src'], raw, tell('Getting the small copy', 0, .93))
            if min((int(x) for x in re.findall(r'\d+', find.run([find.tool('ffprobe'), '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height', '-of', 'csv=p=0', got]))), default=0) > TALL:   # there was only a big one
                smaller(got, new, v['length'], tell('Making it smaller', .5, 1))
            else:
                tell('Getting it ready', .93, 1)
                find.run([find.tool('ffmpeg'), '-v', 'error', '-y', '-i', got, '-map', '0:v:0', '-map', '0:a:0', '-c', 'copy', '-movflags', '+faststart', new])
        store.put(new, path(vid))
    finally:
        tidy(vid)


def get(vid, awake, log):
    """Starts on a copy, and doesn't wait for it."""
    store.load(vid)
    with door:
        if vid in going or os.path.exists(path(vid)):
            return
        wrong.pop(vid, None)
        going[vid] = {'say': 'Waiting for the other copy' if going else 'Starting', 'part': 0, 'job': find.Job()}

    def work():
        find.mine.job = going[vid]['job']
        try:
            with one, awake():
                if not find.mine.job.off:
                    make(vid)
        except find.Stopped:
            pass
        except Oops as e:
            wrong[vid] = str(e)
        except Exception as e:
            log(e)
            wrong[vid] = "The small copy didn't work. Try it again."
        finally:
            going.pop(vid, None)
    threading.Thread(target=work, daemon=True).start()


def stop(vid):
    """Stops the copy, and waits until it let go of its files."""
    g = going.get(vid)
    if g:
        g['say'] = 'Stopping it'
        g['job'].stop()
        for _ in range(100):
            if vid not in going:
                break
            threading.Event().wait(.1)


def drop(vid):
    """Takes the copy away again, to make room. The clips don't need it."""
    stop(vid)
    for tries in range(30):   # the page can be reading it for a moment
        try:
            os.remove(path(vid))
        except FileNotFoundError:
            pass
        except PermissionError:
            if tries == 29:
                raise Oops("Windows is still using that file. Try it again in a moment.")
            threading.Event().wait(.1)
            continue
        return
