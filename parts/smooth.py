"""When a game skips frames while you stream, the recording shows the same picture twice and then jumps. That looks laggy.
This finds those doubles and puts a new in-between picture in their place. The graphics card makes it. All the other pictures stay."""
import json, os, subprocess
import numpy as np
from . import store

W, H = 128, 72


def doubles(path, cam, at=0, span=9999):
    """Which pictures are a repeat of the one before, while things move. Your avatar moves by itself, so it only counts while the game stands still."""
    from .find import QUIET, tool
    r = subprocess.run([tool('ffmpeg'), '-v', 'error', '-ss', f'{at:.3f}', '-t', f'{span:.3f}', '-i', path, '-an', '-vf', f'scale={W}:{H}:flags=area,format=gray', '-fps_mode', 'passthrough', '-f', 'rawvideo', '-'], capture_output=True, creationflags=QUIET).stdout
    a = np.frombuffer(r[:len(r) // (W * H) * W * H], np.uint8).reshape(-1, H, W).astype(np.int16)
    if len(a) < 60:
        return len(a), []
    x, y, w, h = cam
    on = np.ones((H, W), bool)
    on[max(0, int(y * H)):int((y + h) * H) + 1, max(0, int(x * W)):int((x + w) * W) + 1] = False
    on[:H // 9] = on[:, :W // 5] = False   # chat and the like
    if on.sum() < W * H * .1:
        on[:] = True
    you = np.zeros((H, W), bool)
    you[max(0, int(y * H)):int((y + h) * H) + 1, max(0, int(x * W)):int((x + w) * W) + 1] = True

    def look(part):
        d = np.concatenate([np.abs(a[i + 1:i + 1201] - a[i:i + 1200][:len(a[i + 1:i + 1201])])[:, part].mean(1) for i in range(0, len(a) - 1, 1200)])
        usual = np.median(np.lib.stride_tricks.sliding_window_view(np.pad(d, 7, mode='edge'), 15), axis=1)
        return usual > .4, d < .4 * usual, d
    moves, still, d = look(on)
    rep = moves & still
    if you.any():
        moves2, still2, _ = look(you)
        rep |= ~moves & (d < .4) & moves2 & still2
    out, run = [], []
    for i in range(len(rep) + 1):
        if i < len(rep) and rep[i]:
            run.append(i + 1)
        else:
            if len(run) in (1, 2) and run[-1] < len(a) - 1:   # a longer stop is a real freeze. Guessing that would look odd
                out.append(run)
            run = []
    return len(a), out


def probe(path):
    from .find import run, tool
    s = json.loads(run([tool('ffprobe'), '-v', 'error', '-select_streams', 'v:0', '-count_packets', '-show_entries', 'stream=nb_read_packets,r_frame_rate,avg_frame_rate,start_time,pix_fmt,color_range,color_space,color_transfer,color_primaries', '-of', 'json', path]))['streams'][0]
    return int(s['nb_read_packets']), s['r_frame_rate'], s['avg_frame_rate'], float(s.get('start_time') or 0), s


def add(xs):
    """a+b+c+... with brackets around halves, because ffmpeg can't read one long sum."""
    if len(xs) < 2:
        return xs[0] if xs else '0'
    return f'({add(xs[:len(xs) // 2])}+{add(xs[len(xs) // 2:])})'


def near(runs, n, want):
    """The card only needs to see a few pictures around every hole that we want to fill. Gives back those as [first, last], and which of its guesses to keep."""
    gone = {i for r in runs for i in r}
    good = [i for i in range(n) if i not in gone]
    at = {g: k for k, g in enumerate(good)}
    see = sorted({k for r in want for k in range(max(0, at[r[0] - 1] - 8), min(len(good), at[r[0] - 1] + 4))})
    place = {k: j for j, k in enumerate(see)}
    parts = []
    for k in see:
        g = good[k]
        if parts and parts[-1][1] == g - 1:
            parts[-1][1] = g
        else:
            parts.append([g, g])
    return parts, [place[at[r[0] - 1]] for r in want]


def smooth(path, cam, out, at=0, span=9999, keep=None):
    """Makes the missing pictures and saves only those in out. keep is a list of (start, end) in seconds, for the pieces that end up in the video.
    Gives back the filter that puts them in, with {n} where the number of that file goes and [src] at the end. '' means there was nothing to do, None means that it doesn't work here."""
    from .find import encoder, start as run_it, tool
    if not encoder():
        return None
    _, rate, avg, start, about = probe(path)
    if rate != avg or start > .001:   # only for videos where every picture lasts equally long
        return None
    n, runs = doubles(path, cam, at, span)
    x, y = map(int, rate.split('/'))
    runs_ = [r for r in runs if keep is None or any(s * x / y - 2 <= r[-1] and r[0] <= e * x / y + 2 for s, e in keep)]
    if not runs_:
        return ''
    # the card gives back every picture and a guess between each two, two pictures late. So picture u comes out as number 4 + 2u, and the guess after it as the next one
    parts, after = near(runs, n, runs_)
    want = [4 + 2 * u + 1 for u in after]
    same = ':'.join(f"{k}={about.get(v) or 'unknown'}" for k, v in (('range', 'color_range'), ('color_primaries', 'color_primaries'), ('color_trc', 'color_transfer'), ('colorspace', 'color_space')))
    kind = about.get('pix_fmt') or 'yuv420p'
    graph = (f"[0:v]select='{add([f'between(n,{a},{b})' for a, b in parts])}',setpts=N/({rate})/TB,tpad=stop=4:stop_mode=clone,format=nv12,hwupload=extra_hw_frames=16,frc_amf,"
             f"select='{add([f'eq(n,{u})' for u in want])}',hwdownload,format=nv12,format=yuv420p,setpts=N/({rate})/TB[v]")
    part = out + '.part.mkv'
    with open(out + '.graph', 'w', encoding='utf-8') as f:
        f.write(graph)
    try:
        r = run_it([tool('ffmpeg'), '-v', 'error', '-y', '-init_hw_device', 'amf=a', '-filter_hw_device', 'a', '-ss', f'{at:.3f}', '-t', f'{span:.3f}', '-i', path, '-/filter_complex', out + '.graph', '-map', '[v]', '-fps_mode', 'passthrough',
                    '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '4', '-g', '1', part], timeout=900)
        if r.returncode or probe(part)[0] != len(runs_):
            return None
        store.put(part, out)
    except (OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError):
        return None
    finally:
        for p in (part, out + '.graph'):
            if os.path.exists(p):
                os.remove(p)
    firsts = [r[0] for r in runs_]
    spot = add([f'gte(N,{j})*{b - a}' for j, (a, b) in enumerate(zip([0] + firsts, firsts))])   # where the picture goes. If two are missing, it stays for both
    gone = add([f'between(n,{r[0]},{r[-1]})' for r in runs_])
    return (f"[0:v]tpad=stop=1:stop_mode=clone,settb=AVTB,setpts=N/({rate})/TB,select='not({gone})'[za];[{{n}}:v]settb=AVTB,setpts='{spot}/({rate})/TB',format={kind},setparams={same}[zb];"
            f"[za][zb]interleave,fps={rate}:start_time=0,settb=AVTB[src]")   # settb, because cuts would round to whole pictures otherwise. tpad, because fps leaves out the last picture
