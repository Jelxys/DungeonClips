"""What your redeems already do in other programs, so DungeonClips knows it too.

Twitch's own alert box has the sounds, pictures and words. Its link is in OBS, and Twitch only answers whoever has that link. It goes to Twitch and nowhere else, and it never gets saved or shown.
VTube Studio keeps which redeem moves your avatar in the files of your models, on this PC.
DungeonClips only reads here. It never changes anything in OBS, Twitch or VTube Studio.
"""
import glob, http.client, json, os, re, urllib.error, urllib.parse, urllib.request
from . import chat, rewards, sounds
from .find import Oops

SCENES = os.environ.get('CLIPLINE_OBS') or os.path.join(os.environ.get('APPDATA', ''), 'obs-studio', 'basic', 'scenes')   # only changed when testing
TWITCH = os.environ.get('CLIPLINE_ALERTS') or 'https://gql.twitch.tv/gql'
LINK = re.compile(r'https://(?:dashboard|www)\.twitch\.tv/widgets/alert(?:box/?#|/)([\w.~%+=-]{8,2000})')
ASK = '''query AlertWidget_AlertSet($alertSetToken:Token!){alertSetByToken(token:$alertSetToken){id state ownerID variations{id name state category duration
image{id url volume assetType assetMimeType} sound{id url volume isMuted assetType assetMimeType} primaryMessage{message} videoPlayback{startSeconds durationSeconds isAudioIncluded}
condition{type trigger{...on AlertChannelPointsRedemptionCondition{rewards{id title}}}}}}}'''


def link():
    """The code in the link of Twitch's alert box, from the scenes you used last."""
    for p in sorted(glob.glob(os.path.join(glob.escape(SCENES), '*.json')), key=os.path.getmtime, reverse=True):
        try:
            with open(p, encoding='utf-8') as f:
                have = json.load(f).get('sources') or []
        except (OSError, ValueError, AttributeError):
            continue
        for s in have:
            m = LINK.match(str((s.get('settings') or {}).get('url') or '')) if isinstance(s, dict) else None
            if m:
                return m[1]
    return ''


def alerts():
    """Every alert in Twitch's alert box, or None when there's no alert box in OBS."""
    token = link()
    if not token:
        return None
    r = urllib.request.Request(TWITCH, json.dumps({'query': ASK, 'variables': {'alertSetToken': token}}).encode(), {'Client-ID': chat.CLIENT, 'Content-Type': 'application/json', 'User-Agent': 'Mozilla/5.0'})
    try:
        with urllib.request.urlopen(r, timeout=20) as a:
            got = json.loads(a.read(20_000_000))
    except (OSError, ValueError) as e:
        raise Oops("Twitch didn't tell me what's in your alert box. Check your internet and press Refresh.") from e
    box = ((got.get('data') if isinstance(got, dict) else None) or {}).get('alertSetByToken')
    if not box:
        raise Oops("Twitch doesn't know the alert box that's in OBS anymore. Copy its link from Twitch again.")
    return box


def fetch(a, name, have):
    """Gets a sound or picture of the alert box one time, and gives back its name in DungeonClips. have remembers which ones are here already."""
    old, sound = have.get(str(a['id'])), a.get('assetType') == 'AUDIO'
    if old and (sounds.path(old) if sound else rewards.path(old)):
        return old
    u = urllib.parse.urlsplit(str(a.get('url') or ''))
    if not (u.scheme == 'https' and re.search(r'(^|\.)(jtvnw\.net|twitch\.tv|twitchcdn\.net)$', u.hostname or '') or 'CLIPLINE_ALERTS' in os.environ):   # only from Twitch
        return ''
    os.makedirs(rewards.OWN, exist_ok=True)
    kind = os.path.splitext(u.path)[1].lower()
    tmp, n = os.path.join(rewards.OWN, '~gather'), 0
    try:
        with urllib.request.urlopen(urllib.request.Request(a['url'], headers={'User-Agent': 'Mozilla/5.0'}), timeout=30) as r, open(tmp, 'wb') as f:
            while more := r.read(1 << 20):
                n += len(more)
                if n > 100_000_000:
                    return ''
                f.write(more)
        if sound:
            if 'a' not in sounds.kind_of(tmp):
                return ''
            have[str(a['id'])] = sounds.add_own(name + (kind or '.mp3'), tmp)
        else:
            have[str(a['id'])] = rewards.add_picture(name + kind, tmp)
        return have[str(a['id'])]
    except (OSError, ValueError, http.client.HTTPException):
        return ''
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def said(t):
    """Twitch's words with DungeonClips's names in them."""
    for a, b in (('{username}', '{name}'), ('{reward_title}', '{reward}'), ('{points_spent}', '{cost}')):
        t = t.replace(a, b)
    return ' '.join(re.sub(r'\{(?!name\}|reward\}|cost\})\w*\}', '', t).split())


def twitch(ids, have):
    """What the alert box does with each reward. An alert for one reward wins from the one for all of them. None: there's no alert box."""
    box = alerts()
    if box is None:
        return None
    own, rest = {}, None
    for v in box.get('variations') or []:
        c = v.get('condition') or {}
        if v.get('category') != 'CHANNELPOINTS' or v.get('state') != 'ENABLED' or box.get('state') == 'DISABLED':
            continue
        if c.get('type') == 'CHANNEL_POINTS_REDEMPTION_ANY':
            rest = rest or v
        for r in (c.get('trigger') or {}).get('rewards') or []:
            own.setdefault(r['id'], v)
    done, out = {}, {}

    def does(v, name):
        if v['id'] not in done:
            a, p, got = v.get('sound') or {}, v.get('image') or {}, {}
            n = fetch(a, f'Twitch {name} sound', have) if a.get('id') and a.get('volume') != 0 and not a.get('isMuted') else ''
            if n:
                got['son'] = {'sound': n, 'son': True}
            words, n = (v.get('primaryMessage') or {}).get('message'), fetch(p, f'Twitch {name}', have) if p.get('id') else ''
            if n or words:
                got['pon'] = {'pic': n, 'words': said(words) if words is not None else rewards.WORDS, 'secs': v.get('duration') or 6, 'pon': True}
            done[v['id']] = got
        return done[v['id']]
    for rid, title in ids:
        v = own.get(rid) or rest
        if v:
            out[rid] = does(v, 'redeem' if v is rest else re.sub(r'[^\w \-]', '', title).strip()[:30] or 'redeem')
    now['any'] = bool(rest)
    return out


# ---------- YOUR AVATAR ----------
now = {'any': False}


def models():
    """The folder with your models in VTube Studio."""
    if os.environ.get('CLIPLINE_MODELS'):   # only when testing
        return os.environ['CLIPLINE_MODELS']
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam') as k:
            steam = winreg.QueryValueEx(k, 'SteamPath')[0]
        with open(os.path.join(steam, 'steamapps', 'libraryfolders.vdf'), encoding='utf-8') as f:
            tops = [steam] + [p.replace('\\\\', '\\') for p in re.findall(r'"path"\s+"([^"]+)"', f.read())]
    except OSError:
        return ''
    return next((p for t in tops if os.path.isdir(p := os.path.join(t, 'steamapps', 'common', 'VTube Studio', 'VTube Studio_Data', 'StreamingAssets', 'Live2DModels'))), '')


def read(p):
    with open(p, encoding='utf-8-sig') as f:
        return json.load(f)


def vts(ids, model):
    """Which hotkey VTube Studio presses by itself for each reward. The model you have on counts first, then the one you changed last. None: I can't tell."""
    top = models()
    if not top:
        return None
    try:
        on = {x.get('Key'): x.get('Value') for x in read(os.path.join(top, '..', 'Config', 'vts_config.json')).get('BoolData') or [] if isinstance(x, dict)}
        if on.get('Config_TwitchInteractionOn') is False or on.get('Config_TwitchTriggers_OnOff') is False:   # you switched it off there
            return {}
    except (OSError, ValueError, AttributeError):
        pass
    want, out, all_ = {rid for rid, _ in ids}, {}, []
    for p in glob.glob(os.path.join(glob.escape(top), '**', '*.vtube.json'), recursive=True):
        try:
            o = read(p)
            all_.append((o.get('Name') == model, os.path.getmtime(p), o))
        except (OSError, ValueError, AttributeError):
            continue
    for _, _, o in sorted(all_, key=lambda x: x[:2], reverse=True):
        for h in o.get('Hotkeys') or []:
            t = h.get('TwitchTriggers') or {}
            rid = t.get('Trigger_Redeem_ID')
            if rid in want and rid not in out and t.get('Active') is not False and t.get('Active_RedeemTrigger') and h.get('IsActive') is not False:
                secs = h.get('DeactivateAfterSecondsAmount') if h.get('DeactivateAfterSeconds') else 0
                out[rid] = {'aon': {'hotkey': {'id': h.get('HotkeyID'), 'name': h.get('Name') or h.get('File'), 'type': h.get('Action'), 'file': h.get('File'), 'model': o.get('Name')}, 'back': secs or 0, 'aon': True}}
    return out
