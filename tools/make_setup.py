"""Makes "DungeonClips Setup.exe": the program, Python, the speech program and FFmpeg in one file.

Run it with the Python that DungeonClips uses. The exe comes out next to this folder, or where you say:
    engine\\Scripts\\python.exe tools\\make_setup.py "C:\\some folder\\DungeonClips Setup.exe"
Only the files in PROGRAM go in, so your clips, voices, settings and Buffer key can't end up in there.
"""
import os, shutil, subprocess, sys, sysconfig, tempfile, zipfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, 'DungeonClips Setup.exe')
PROGRAM = ['DungeonClips.pyw', 'DungeonClips.ico', 'How to use DungeonClips.md', 'README.md', 'CLAUDE.md', 'LICENSE', 'Made by others.md', 'requirements.txt', '.gitignore', 'Redeems for OBS.html', 'Music for OBS.html', 'Weather for OBS.html', 'Picture avatar for OBS.html', 'models/voice.onnx', 'tools/stress.js', 'tools/make_setup.py', 'tools/setup.cs']
PROGRAM += ['parts/' + n for n in sorted(os.listdir(os.path.join(HERE, 'parts'))) if n.endswith(('.py', '.html', '.js', '.jpg', '.png')) or n == 'start.json']
PROGRAM += [n for n in ('AGENTS.md', 'SETUP FOR YOUR AI.md', 'BRING YOUR OWN SETUP.md', 'START HERE.txt', 'tools/banner.jpg') if os.path.exists(os.path.join(HERE, n))]   # only in a version for one streamer, see make_edition.py
SKIP = {'__pycache__', 'test', 'tests', 'idlelib', 'tkinter', 'turtledemo', 'ensurepip', 'lib2to3', 'site-packages'}
CSC = os.path.join(os.environ['WINDIR'], r'Microsoft.NET\Framework64\v4.0.30319')


def tree(top, to, skip):
    """Every file under a folder, with its place in the zip."""
    for d, dirs, files in os.walk(top):
        dirs[:] = sorted(x for x in dirs if x not in skip)
        for n in sorted(files):
            p = os.path.join(d, n)
            yield p, to + '/' + os.path.relpath(p, top).replace(os.sep, '/')


def everything():
    for n in PROGRAM:
        yield os.path.join(HERE, n), n
    base, packs = sys.base_prefix, sysconfig.get_paths()['purelib']
    for n in ('python.exe', 'pythonw.exe', 'python3.dll', 'python312.dll', 'vcruntime140.dll', 'vcruntime140_1.dll', 'LICENSE.txt'):
        yield os.path.join(base, n), 'engine/' + n
    yield from tree(os.path.join(base, 'DLLs'), 'engine/DLLs', {'__pycache__'})
    yield from tree(os.path.join(base, 'Lib'), 'engine/Lib', SKIP)
    for p, n in tree(packs, 'engine/Lib/site-packages', {'__pycache__'}):
        if '/tests/' not in n and not n.endswith('direct_url.json'):
            yield p, n
    ff = os.path.dirname(os.path.realpath(shutil.which('ffmpeg')))
    for n in ('ffmpeg.exe', 'ffprobe.exe'):
        yield os.path.join(ff, n), 'tools/ffmpeg/' + n
    yield next(p for p in (os.path.join(d, 'LICENSE.txt') for d in (ff, os.path.dirname(ff))) if os.path.exists(p)), 'tools/ffmpeg/LICENSE.txt'   # next to it in an installed one


def main():
    if sys.version_info[:2] != (3, 12):
        sys.exit('This needs Python 3.12.')
    with tempfile.TemporaryDirectory() as t:
        z = os.path.join(t, 'program.zip')
        with zipfile.ZipFile(z, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as f:
            for p, n in everything():
                f.write(p, n)
            f.writestr('engine/python312._pth', 'Lib\nDLLs\nLib\\site-packages\n')   # it only uses its own files, and never another Python on that PC
        part = os.path.join(t, 'setup.exe')
        banner = os.path.join(HERE, 'tools', 'banner.jpg')
        r = subprocess.run([os.path.join(CSC, 'csc.exe'), *(['/resource:' + banner + ',banner.jpg'] if os.path.exists(banner) else []), '/nologo', '/target:winexe', '/platform:x64', '/optimize+', '/win32icon:' + os.path.join(HERE, 'DungeonClips.ico'), '/reference:System.Windows.Forms.dll', '/reference:System.Drawing.dll',
                            '/reference:' + os.path.join(CSC, 'System.IO.Compression.dll'), '/resource:' + z + ',program.zip', '/out:' + part, os.path.join(HERE, 'tools', 'setup.cs')], capture_output=True, text=True)
        if r.returncode:
            sys.exit(r.stdout + r.stderr)
        shutil.move(part, OUT)
    print(f'{OUT}: {os.path.getsize(OUT) / 1e6:.0f} MB')


if __name__ == '__main__':
    main()
