"""Follows, subs, gifted subs, bits and raids: what Twitch sends for each one, and what DungeonClips makes of it.

Each one has a sound, a picture and an avatar move, just like a channel point reward. They start switched off.
DungeonClips may only look at these. It can't follow, sub or change anything.
"""
import re, time

# fills: what gets filled in between { and }. asks: the viewer can type something with it. need: what Twitch wants you to say yes to first
ALL = {
    'ev:follow': {'title': 'New follower', 'color': '#ff8fc7', 'words': '{name} just followed!', 'fills': ['name'], 'asks': False, 'need': 'moderator:read:followers', 'tip': 'Somebody follows you. The same person only counts one time a day.'},
    'ev:sub': {'title': 'New sub', 'color': '#a78bff', 'words': '{name} just subscribed!', 'fills': ['name', 'tier'], 'asks': False, 'need': 'channel:read:subscriptions', 'tip': 'Somebody starts a sub, also with Prime. A sub that somebody gets as a gift is under Gift subs.'},
    'ev:resub': {'title': 'Resub', 'color': '#7f8dff', 'words': '{name} subscribed for {months} months!', 'fills': ['name', 'months', 'tier'], 'asks': True, 'need': 'channel:read:subscriptions', 'tip': 'Somebody shares in chat how long they have been a sub.'},
    'ev:gift': {'title': 'Gift subs', 'color': '#5fc8ff', 'words': '{name} gifted {amount} subs!', 'fills': ['name', 'amount', 'tier'], 'asks': False, 'need': 'channel:read:subscriptions', 'tip': "Somebody gifts subs. It's one alert, also for 50 at once."},
    'ev:bits': {'title': 'Bits', 'color': '#ffd35c', 'words': '{name} cheered {amount} bits!', 'fills': ['name', 'amount'], 'asks': True, 'need': 'bits:read', 'tip': 'Somebody cheers with bits.'},
    'ev:raid': {'title': 'Raid', 'color': '#7deaff', 'words': '{name} is raiding with {amount} viewers!', 'fills': ['name', 'amount'], 'asks': False, 'need': '', 'tip': 'Another streamer sends their viewers to you.'},
}
MAY = sorted({a['need'] for a in ALL.values() if a['need']})
# what DungeonClips asks Twitch to send: the version, who it's about, and what you have to have said yes to
KINDS = {'channel.follow': ('2', ('broadcaster_user_id', 'moderator_user_id'), 'moderator:read:followers'), 'channel.subscribe': ('1', ('broadcaster_user_id',), 'channel:read:subscriptions'), 'channel.subscription.message': ('1', ('broadcaster_user_id',), 'channel:read:subscriptions'),
         'channel.subscription.gift': ('1', ('broadcaster_user_id',), 'channel:read:subscriptions'), 'channel.cheer': ('1', ('broadcaster_user_id',), 'bits:read'), 'channel.raid': ('1', ('to_broadcaster_user_id',), '')}
DAY, SOON, CROWD = 86400, 300, 5   # CROWD: a follow bot can send hundreds, and only this many wait to be shown
followed, subbed = {}, {}


def asks(me, may):
    """What to ask Twitch for, with what this login is allowed to see."""
    return [{'type': k, 'version': v, 'condition': dict.fromkeys(who, me)} for k, (v, who, need) in KINDS.items() if not need or need in may]


def many(n, one, more):
    return f'{n:,} {one if n == 1 else more}'


def read(kind, e):
    """One alert from what Twitch sent, or None when it isn't one."""
    n = lambda k: max(0, int(e.get(k) or 0))
    name, uid, t = (None if e.get('is_anonymous') else e.get('user_name')) or 'Somebody', str(e.get('user_id') or ''), time.time()
    tier = {'2000': 'Tier 2', '3000': 'Tier 3'}.get(str(e.get('tier')), 'Tier 1')
    if kind == 'channel.follow':
        if t - followed.get(uid, 0) < DAY:   # they pressed unfollow and follow again
            return None
        followed[uid] = t
        return {'reward': 'ev:follow', 'name': name, 'what': 'followed you'}
    if kind == 'channel.subscribe':
        if e.get('is_gift') or uid and t - subbed.get(uid, 0) < SOON:   # a gift has its own alert already
            return None
        subbed[uid] = t
        return {'reward': 'ev:sub', 'name': name, 'tier': tier, 'what': 'subscribed' + (f', {tier}' if tier != 'Tier 1' else '')}
    if kind == 'channel.subscription.message':
        said = str((e.get('message') or {}).get('text') or '').strip()
        if not said and uid and t - subbed.get(uid, 0) < SOON:   # Twitch sends this along by itself when somebody comes back
            return None
        subbed[uid] = t
        months = max(1, n('cumulative_months'))
        return {'reward': 'ev:resub', 'name': name, 'amount': months, 'tier': tier, 'said': said, 'what': f"subscribed for {many(months, 'month', 'months')}"}
    if kind == 'channel.subscription.gift':
        return {'reward': 'ev:gift', 'name': name, 'amount': max(1, n('total')), 'tier': tier, 'what': f"gifted {many(max(1, n('total')), 'sub', 'subs')}"}
    if kind == 'channel.cheer':
        return {'reward': 'ev:bits', 'name': name, 'amount': n('bits'), 'said': plain(str(e.get('message') or ''), n('bits')), 'what': f"cheered {many(n('bits'), 'bit', 'bits')}"}
    if kind == 'channel.raid':
        return {'reward': 'ev:raid', 'name': e.get('from_broadcaster_user_name') or 'Somebody', 'amount': n('viewers'), 'what': f"raided you with {many(n('viewers'), 'viewer', 'viewers')}"}
    return None


def plain(said, bits):
    """The message without the words that stand for bits, like Cheer100."""
    words = said.split()
    coins = [w for w in words if re.fullmatch(r'[A-Za-z]+\d+', w)]
    if sum(int(re.search(r'\d+$', w)[0]) for w in coins) != bits:   # one of them is just a word, so only take out the sure ones
        coins = [w for w in coins if re.fullmatch(r'(?i)cheer\d+', w)]
    return ' '.join(w for w in words if w not in coins)


def sample(rid, name):
    """What you see when you try one."""
    n = {'ev:resub': 6, 'ev:gift': 5, 'ev:bits': 100, 'ev:raid': 12}.get(rid, 0)
    return {'reward': rid, 'title': ALL[rid]['title'], 'name': name, 'amount': n, 'tier': 'Tier 1', 'said': 'This is what a viewer typed' if ALL[rid]['asks'] else ''}


def words(text, item):
    """Puts the amount and the tier where the page in OBS already fills something in. 1 months becomes 1 month."""
    if item.get('amount') == 1:
        text = re.sub(r'(\{(?:amount|months)\}\s+(?:gift(?:ed)?\s+)?(?:sub|month|bit|viewer))s\b', r'\1', text, flags=re.I)
    return text.replace('{reward}', item['title']).replace('{cost}', '{amount}').replace('{amount}', '{cost}').replace('{months}', '{cost}').replace('{tier}', '{reward}')
