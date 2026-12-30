"""Opens DungeonClips in its own window. Double-click this.

It finds the best moments in a VOD, writes the captions, makes tall videos and posts them.
Your own recordings are only read. They never get changed.
"""
import os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = next((p for p in (os.path.join(HERE, 'engine', *x, 'pythonw.exe') for x in ((), ('Scripts',))) if os.path.exists(p)), '')   # from the setup, or a venv that you made yourself

if os.path.normcase(sys.prefix) != os.path.normcase(os.path.join(HERE, 'engine')) and ENGINE:
    subprocess.Popen([ENGINE, os.path.abspath(__file__), *sys.argv[1:]], cwd=HERE)   # the engine folder has the speech program in it
else:
    sys.path.insert(0, HERE)
    from parts import app
    app.main()
