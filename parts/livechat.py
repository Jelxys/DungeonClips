"""Your live chat, from Twitch and from TikTok, in a small window that stays on top of your game. chatpop.py is that window, and livechat.html is what's in it."""
import os, subprocess, sys, threading, time
from . import chatpop, store, tiktok
from .find import Oops

LOOK = {'size': 16, 'back': 55, 'lock': False, 'times': False, 'badges': True, 'logos': True, 'fade': 0}
turn = threading.Condition()
now = {'n': 1, 'why': '', 'nokey': False, 'is': None, 'address': ''}
log = lambda e: None


def look():
    s = store.settings()['livechat']
    return {**LOOK, **{k: s[k] for k in LOOK if k in s}}


def state():
    return {'open': bool(chatpop.find(now['address'])), 'channel': store.settings()['channel'], 'look': look(), 'why': now['why'], 'nokey': now['nokey'], 'tiktok': {**tiktok.state(), 'guess': tiktok.guess()}}


def save(**new):
    store.save_settings(livechat={**store.settings()['livechat'], **new})
    with turn:
        now['n'] += 1
        turn.notify_all()


def next_look(after):
    """The chat window asks this all the time. It gets an answer when something changed, or after 20 seconds."""
    with turn:
        if after >= 0:
            turn.wait_for(lambda: now['n'] != after, 20)
        n = now['n']
    return {'n': n, 'channel': store.settings()['channel'].lower(), 'tiktok': tiktok.name(), 'look': look()}


def open_it():
    if not store.settings()['channel'] and not tiktok.name():
        raise Oops('Put in your Twitch name in Settings, or your TikTok name right here, so DungeonClips knows which chat is yours.')
    now['why'] = ''
    p = subprocess.Popen([sys.executable, chatpop.__file__, now['address'], os.path.join(store.SAVES, 'window chat'), '--parent', str(os.getpid()), *(['--lock'] if look()['lock'] else [])])
    now['is'] = p
    save(open=True)

    def wait():
        code = p.wait()
        if code == 3:
            now['why'] = "The chat window couldn't be hidden from screen capture on this computer, so it stays closed."
        elif code:
            now['why'] = 'The chat window stopped by itself. Open it again.'
        if now['is'] is p:
            now['is'] = None
            save(open=False)
    threading.Thread(target=wait, daemon=True).start()
    for _ in range(80):   # until it's on the screen, or it says why not
        if chatpop.find(now['address']) or p.poll() is not None:
            break
        time.sleep(.05)


def do(b):
    what = b['do']
    if what == 'open':
        if not chatpop.find(now['address']):
            open_it()
    elif what == 'close':
        chatpop.close(now['address'])
        for _ in range(40):
            if not chatpop.find(now['address']):
                break
            time.sleep(.05)
    elif what == 'lock':
        on = bool(b['on']) if 'on' in b else not look()['lock']
        save(lock=on)
        chatpop.lock(now['address'], on)
    elif what == 'look':
        n, new = b['look'], {}
        for k, low, high in (('size', 10, 40), ('back', 0, 100), ('fade', 0, 600)):
            if k in n:
                new[k] = round(min(high, max(low, float(n[k]))))
        for k in ('times', 'badges', 'logos'):
            if k in n:
                new[k] = bool(n[k])
        save(**new)
    elif what == 'tiktok':
        name = tiktok.clean(b['name'])
        if name and not tiktok.NAME.fullmatch(name):
            raise Oops('That isn\'t a TikTok name. It\'s the part after the @, with letters, numbers, dots and underscores.')
        store.save_settings(tiktok=name)
        save()   # an open chat window hears about it right away
    elif what == 'nokey':
        now['nokey'] = True
    elif what != 'state':
        raise ValueError(what)
    return state()


def start(address, log_):
    """It was open when DungeonClips closed, or an update went in. Then it comes back."""
    global log
    now['address'], log = address, log_

    def go():
        for _ in range(200):   # the one from before the update closes first
            if not chatpop.find(address):
                break
            time.sleep(.1)
        try:
            if store.settings()['livechat'].get('open') and (store.settings()['channel'] or tiktok.name()):
                open_it()
        except Exception as e:
            log(e)
    threading.Thread(target=go, daemon=True).start()
