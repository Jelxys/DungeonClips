# Bringing your own setup into DungeonClips: notes for an AI

You're helping The DM (twitch.tv/the_dungeon_master_) use DungeonClips together with what they had already: Stream Remote, their scenes and music in OBS, their overlays, their chat bot and their alerts. The program itself has to be installed first. That's in `SETUP FOR YOUR AI.md`, and **the rules on top of that file count here too**.

The goal: everything that worked on stream keeps working, and nothing happens twice.

## The short version

1. Their OBS stays the way it is. DungeonClips controls it, and doesn't replace it.
2. **Phone remote** in DungeonClips is built after Stream Remote, and it speaks the same language. So the Android app of The DM works with it, and the Windows part of Stream Remote isn't needed anymore.
3. Something special that isn't a scene, music or a source in OBS becomes an action in **Streamer.bot**, and then the phone can start that too.
4. The chat bot with the Septims stays where it is.

## More rules, for this part

- **First look, then make a plan, then ask.** Show The DM the list of step 1 and what you want to do with each thing. Change things only after a yes, one at a time.
- **Never while they're live or recording.** The buttons on the phone are real.
- **Make a way back first:** in OBS, **Scene Collection**, **Export**, and **Profile**, **Export**. Copy the folder of Stream Remote too. Don't delete or uninstall anything of the old setup. It can stay there, closed.
- **The files of OBS have secrets in them.** The address of an alert box or a chat overlay works like a password, and so does the stream key. Read names, not settings, and never paste those files in a chat.
- **Never open a port on the router, and never turn the firewall off.** Everything here stays on the home network.
- The pairing code is a key for five minutes. Don't put it in a chat or a screenshot.

## 1. See what there is

This only reads. It shows the names and kinds of everything in OBS, and none of the settings:

```powershell
Get-ChildItem "$env:APPDATA\obs-studio\basic\scenes\*.json" | ForEach-Object { "== " + $_.BaseName; (Get-Content $_.FullName -Raw -Encoding UTF8 | ConvertFrom-Json).sources | Sort-Object id, name | ForEach-Object { $_.id + "  |  " + $_.name } }
```

`scene` is a scene, `ffmpeg_source` is a Media Source, `vlc_source` is a VLC playlist, and `browser_source` is an overlay. Nothing there? Then their OBS is a portable one in another folder. Ask where.

Then ask The DM about the rest, and make a list like this:

| What | Ask |
| --- | --- |
| Stream Remote | Which one do they use: the portable one they shared, or a personal one with more in it? On which phone? |
| Buttons on the phone | Which ones do they really use on stream? Those have to work on the first evening |
| Special things | A character that changes, weather, sounds, a playlist of their own: which program does it, and how does it get its orders? |
| Alerts | Which program shows follows, subs and raids now? |
| Chat bot | Which program has the Septims, and what does it answer to? |
| Streamer.bot | Is it on this PC? Which actions are in it? |
| Other remotes | A Stream Deck, hotkeys, Touch Portal? Those can stay. They don't get in the way |

Jelxys's AI has read the source of **Stream Remote Portable** (Windows 1.0 and 1.1, Android 1.0.1 and 1.1), and nothing of a personal version. So for that one, trust its own source and The DM, and not these notes.

## 2. Where everything goes

| In Stream Remote | In DungeonClips | What's different |
| --- | --- | --- |
| Scenes that you approve | **Studio**, **Phone remote**, **Scenes** | It remembers them, for every scene collection. You don't approve them again after a restart |
| Music: Media Sources and VLC | **Music and videos**, same window | Same buttons. Next and previous only for VLC, like before |
| Effects in the scene that's on now | **Effects**, same window | Pick them in all scenes at once, also when another scene is on. The Android app still shows only the ones of the scene that's on |
| Main, only when you're not live | One switch, and ticks | You can also change it while you're live. So take care |
| Review, to practice | Isn't there | Practice with OBS open and not live |
| A new code for every start | A phone stays connected | Until you press **Take off**, or the phone doesn't come for 60 days |
| One phone | 8 phones | Every phone can do the same |
| The WebSocket password, typed every time | Not needed | DungeonClips reads it from OBS on the same PC. It never goes to a phone |
| .NET 8, two runtimes | Not needed | Leave them. Other programs can use them |
| | **Sound** | New: mute the microphone or the game from the phone |
| | **Streamer.bot actions** | New: start any action from the phone |
| 1.1: Music Deck, with your own folder, groups and credits | **Stream**, **Music** | Same idea. Pick the same folder. Every folder with songs is a playlist, and what plays stays in it. A song without a rule plays, but the app says that it isn't filled in. What needs a credit doesn't play without one |
| 1.1: the credits of each song | Next to the song, for a whole folder, from the file itself, or in a `credits.txt` | Credits for your video: a list of what played, for under a YouTube video |
| 1.1: Avatar Studio, with two wardrobes | **Stream**, **Overlays**, **Avatar of pictures** | As many outfits as you like. Each one has four pictures: normal, talking, eyes closed, and both. One is enough |
| 1.1: nine weather effects of 30 seconds | **Overlays**, **Weather** | Same nine kinds, 5 to 120 seconds, and a viewer can start one with channel points |
| 1.1: chat and alerts on the phone, only to read | **Phone remote**, tick **Read my chat** and **See my newest alerts** | Alerts need the Twitch login in **Rewards**. For TikTok chat, their TikTok name goes in **Live chat** |
| No way to start or stop the stream | The same | That was a good rule, so it stayed |

## 3. Change over

Do this when The DM isn't live, with OBS open.

1. **Close the old one.** Right-click Stream Remote in the taskbar corner, and choose **Exit**. Closing its window only hides it. Both use port 8392, so only one of them can be on.
2. In OBS: **Tools**, **WebSocket Server Settings**. **Enable WebSocket server** was on already, for Stream Remote. Leave **Enable Authentication** on.
3. In DungeonClips: **Stream**, **Studio**. The scenes and the preview should be there now.
4. Click **Phone remote** and turn the switch on. Windows can ask about **Python**: that's DungeonClips. The DM ticks **Private networks** only.
5. On the right, tick the same things as in Stream Remote, from the list of step 1. Leave out sources that show something private.
6. Connect the phone. There are three ways, and they can use more than one:
   - **The Android app of The DM.** In the app: **Home**, **Disconnect / forget PC**. On the PC: **App** above the code, scan it with the camera of the phone, copy the text, and paste it in the app. **Pair**.
   - **The browser of any phone.** **Browser** above the code, and scan it. This one also has Sound, Streamer.bot actions and the looks. The phone warns one time, because the PC made its own certificate.
   - **An iPhone:** use the browser way, in Safari. There is a real iPhone app too, Clip Remote. This page has the download and how to put it on: https://github.com/Jelxys/DungeonClips/tree/main/iphone. Nobody tried either way on a real iPhone yet, so tell Jelxys how it goes.
7. Do the test in step 7 before the next stream.

**Did they use the new things of Stream Remote 1.1?** Then do these too. Nothing in the old folders changes.

1. **Music:** **Stream**, **Music**, **Pick my music folder**, and take the folder that Music Deck used. Go through the songs with The DM and pick what each one needs. Don't guess a license: when nobody knows, pick **Not on stream**. Then open OBS, pick the scene, and press **Put it in OBS**. Hide the old player and the old card in OBS, or every song plays two times.
   - **Playlists are folders**, two deep: `Synthwave`, `Lo-Fi`, `Fantasy/Tavern`, `Fantasy/Battle`. When the songs are in folders already, there's nothing to do.
   - **Did another program know the genres, the credits or how loud each song has to be?** Then don't move or copy any songs. Write one file, `songs.json`, in the music folder, made from the list of that program. Take the genre from that list, and never guess it from a title:
     ```json
     {"songs": [
       {"file": "Fantasy/song 12.mp3", "genre": "Fantasy/Tavern", "title": "The Old Inn", "credit": "The Old Inn by Somebody, CC BY 4.0, https://example.com", "gain": -3.5}
     ]}
     ```
     `file` is the path inside the music folder. The rest can be left out. `gain` is in decibels, from -30 to 12, and at full volume it only makes songs softer. Songs that aren't in the list keep the genre of their folder. Then press **Look again**. What's typed in the app goes before what's in the file.
   - **Test it:** pick `Synthwave` and press next about ten times, with shuffle on and off. **Up next** shows what comes. Nothing from another genre may come by.
2. **Avatar:** **Stream**, **Overlays**, **Make my avatar**. Drop the same PNG files on the four squares, one outfit for each wardrobe. Pick the microphone, press **Put it in OBS**, and hide the old one.
3. **Weather:** same window, **Put it in OBS**, and at the top of the sources. Did Streamer.bot start the weather for a reward? DungeonClips can do that by itself: **Rewards**, pick the reward, **Weather**. Switch the old action off then, or it comes two times.
4. **Phone:** tick **My music**, **Weather over my stream**, **My avatar**, **Read my chat** and **See my newest alerts**. The tabs of the Android app 1.1 get their things from here.

If Stream Remote is still open, DungeonClips says that another program uses the port. Close that one, and it goes on by itself after a few seconds.

## 4. The special things

For something that Stream Remote Portable can't do, there are three ways. Try them in this order.

**A. It's something in OBS that you show and hide.** An overlay, a picture of the character, rain on top of the game. Then you need nothing new: give it a clear name in OBS, and tick it under **Effects**. For a character with five faces, use five sources, one for each. An effect that you want in all scenes goes in a scene of its own, and that scene goes in the others. Then one switch changes it everywhere.

**B. Another program does it.** A soundboard, a weather program, a script, VTube Studio, a message from the chat bot. Make an action for it in **Streamer.bot**, the free program for stream actions. An action can run a program, call an address on this PC, press keys, play a sound, change a filter in OBS, or say something in chat.

1. Make the action in Streamer.bot, and try it there with a right-click and **Test trigger** or **Run now**.
2. Streamer.bot: **Servers/Clients**, **WebSocket Server**, **Start Server**, and tick **Auto Start**.
3. In DungeonClips: **Phone remote**, **Streamer.bot actions**, and tick it. It's under **Actions** on the phone.
4. The same action can hang on a Twitch reward or an alert, in the **Rewards** tab. The action gets `%user%` and `%rawInput%` then, and from the phone it doesn't know who it was.

The Android app doesn't have an **Actions** page yet. Use the browser page for those, or see step 5.

**C. It has to be a part of the program.** Write down what it has to do, and give that to Jelxys. It goes in the next version, and then an update never takes it away. A change that's only made in the `parts` folder on this PC is gone after an update. More about that is in `CLAUDE.md`.

## 5. The Android app: what you can add

Nothing has to change in the app. 1.0 works with the six calls it knows, and 1.1 with its four new ones, `/api/toolkit/music`, `/api/toolkit/avatar`, `/api/toolkit/chat` and `/api/toolkit/alerts`. For more, DungeonClips has two new calls and some more words in the status. The app skips words that it doesn't know, so an old app and a new PC go together.

The chat is Twitch and TikTok together. Every message of `/api/toolkit/chat` has `site`, and that's `twitch` or `tiktok`. The app of The DM shows the messages of both, and doesn't know that word yet. To see where somebody is, show a small logo in front of the name for each `site`. The phone page of DungeonClips does that already.

Everything goes to `https://<PC>:8392`, with the same code text (`address|fingerprint|code`), the same check of the certificate, and `Authorization: Bearer <token>`.

| Call | What it sends | Good to know |
| --- | --- | --- |
| `POST /api/pair` | `{"code"}` | Same. Gives `token` |
| `GET /api/status` | | Same words as before, and the new ones under this table |
| `POST /api/scene` | `{"name"}` | Same |
| `POST /api/media` | `{"name","action"}` | Same: `play`, `pause`, `stop`, `restart`, and `next` and `previous` for VLC |
| `POST /api/source` | `{"id","enabled","scene"}` | Same. `scene` can be another scene than the one that's on |
| `POST /api/logout` | `{}` | Same |
| `POST /api/sound` | `{"name","mute"}` | **New.** `mute` is true or false |
| `POST /api/bot` | `{"id"}` | **New.** Starts an action in Streamer.bot |

New in the status:

- `fx`: all effects that are ticked, in every scene: `scene`, `id`, `name`, `enabled`. `sources` still has only the ones of the scene that's on.
- `sounds`: `name` and `mute`. `bot`: `id` and `name`. `botaway`: true when Streamer.bot is closed.
- `going`: the scene that comes up while a transition plays, or empty. `currentScene` changes after the transition.
- `live` and `record`: true or false. `time`: how long the stream is on, in milliseconds.
- `mode` is always `main`.

A body with a word too many or too few gives 400, just like in Stream Remote. 401 means pair again, 403 means that it isn't ticked, and 503 means that OBS isn't there. Never send a press again by yourself: it can have worked.

The music, `/api/toolkit/music`, has some new words too:

- `category` is the playlist that's on, and empty for all music. `lists` has all playlists with `name`, `of` (the playlist that it's in) and `n` (how many songs). `next` has the songs that come up, and `why` says what's wrong, if something is.
- `{"action":"category","value":"Synthwave"}` turns a playlist on, and `*` is all music. `categories` is the same list in plain words, with **All music** and **All Fantasy** in it, and those work as a value too.
- `{"action":"select","id":"...","list":"Synthwave"}` plays a song and says which playlist goes on after it. **`list` is new, and it can be left out.** Without it, a song picked while all music is on turns on its own genre.

That last one is why the Android app of now works right without a change. In that app, the list with genres is only a filter for what you see. It never tells the PC, so the next song came from everything. When you make a new one, let a tap on a genre send `category` right away, and show `category` and `next` under the title.

In the source of the app, `RemoteApi.request()` only lets the six old paths through, so add the two new ones there first. Raise `versionCode`, and sign it with the same key as before, or Android wants the old one off first. The key stays with The DM.

**Do they want to keep their own Windows part?** That's fine. Then leave **Phone remote** in DungeonClips off. Everything else in DungeonClips works without it. The browser page needs DungeonClips, because the page comes from there.

## 6. Alerts, music and the chat bot

- **Alerts:** one program for each kind. Do follows and subs come from another program already? Keep them there, and leave them off in the **Rewards** tab. Or turn them on here, and hide the old source in OBS. Try it with **Test OBS**.
- **Septims:** they stay with the chat bot. To let a command do something in OBS, let the bot or Streamer.bot do it. DungeonClips doesn't need to know about it.
- **Music:** the phone controls a Media Source or a VLC playlist in OBS. Does the music come from a program like Spotify? Then the phone can only mute it, or start it with an action of Streamer.bot. For clips, look at the part about music in `SETUP FOR YOUR AI.md`.
- **Clips of streams that they have already:** put the link or the file in **Import**. When the overlay has moved since then, the box of the portrait can be somewhere else. Set it one time under **Look**.
- **Clips from another tool:** leave them where they are. **Import** takes video files from every folder, and never changes them.

## 7. Test it, not live

Go through this together, with the preview of OBS in sight:

- [ ] Every scene from the list, on the phone. Look at OBS, not only at the phone
- [ ] Music: play, pause, stop. And next, when it's VLC
- [ ] Every playlist: pick it, press next ten times, once with shuffle. Only songs of that playlist
- [ ] One effect on and off, in the scene that's on and in another one
- [ ] Mute the microphone, look at the meter in OBS, and **unmute it again**
- [ ] One Streamer.bot action
- [ ] A song, and its credit on the screen. Weather. A mood of the avatar
- [ ] Close OBS: the phone has to say that OBS isn't there. Open it: it comes back by itself
- [ ] Lock the phone for a minute, and open it: still connected
- [ ] Restart the PC, open OBS and DungeonClips: the phone comes back without a new code
- [ ] A recording of two minutes with everything on, and look at it. Are the frames skipped in **View**, **Stats** in OBS still 0?
- [ ] One test alert: does it come one time, and not twice?

**What nobody has tried yet:** the real Android app with DungeonClips, on a real phone and real Wi-Fi. Jelxys's AI read its source and tested the same calls with a program. So the first time is a test. When something is off, write down what the phone said.

## 8. If it doesn't work

| What | Try this |
| --- | --- |
| DungeonClips says another program uses the port | Stream Remote is still open. Exit it in the taskbar corner |
| The phone can't find the PC | Same Wi-Fi? Not the guest one, and mobile data off. Is the network **Private** in Windows? **It doesn't open on my phone** in the window has the steps for the firewall |
| The app says that the fingerprint changed | It still knows the old PC part. **Disconnect / forget PC**, and pair again |
| The code doesn't work | It works one time, for five minutes. Get a new one |
| A button is gone after a change in OBS | Something got another name, or there's another scene collection. Tick it again |
| The Studio doesn't find OBS | It needs OBS 28 or newer, installed the normal way. A portable OBS in another folder isn't found. Tell Jelxys |
| Everything is broken and the stream starts in ten minutes | Turn **Phone remote** off, start Stream Remote again, and pair the phone with that. OBS is still the same |

## 9. Tell Jelxys

Updates come from Jelxys, so the best things for this channel go in there. Make a short list for The DM to send:

- What works, and on which phone.
- What was in the old setup and doesn't fit yet, with what it has to do. Say it in plain words, like "one button that makes it rain, turns the music down, and puts it back".
- What the phone or `saves\problems.txt` said, without names, addresses, codes or keys.

The repo is public, so nothing private goes in there or in its issues.
