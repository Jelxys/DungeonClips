# DungeonClips, for Claude

A Windows program for streamers: VOD in, edited vertical clips out. A small Python server (standard library) on `localhost:8793`, and one HTML page that opens as an app window in Chrome or Edge. There is no build step.

The person you're helping is probably a streamer and maybe not a programmer. Explain things in plain words.

**Is this about setting it up or using it?** Read `SETUP FOR YOUR AI.md` first. The rules on top of it count for everything here. For using it together with what The DM had already (Stream Remote, OBS, bots, alerts), read `BRING YOUR OWN SETUP.md`.

## This version

This is a version for one streamer, The DM (twitch.tv/the_dungeon_master_). Nebbi made the program, and Jelxys added to it. Updates come from the repo Jelxys/DungeonClips by themselves (`parts/fetch.py`), and they put new files in `parts`. The old ones are kept in `saves`. So a change that's only made on The DM's PC is gone after an update: tell them to ask Jelxys for it too, or to turn off **Updates** in Settings.

- What it starts with is in `parts/start.json`: the name, the channel, the place of the portrait, and how new clips look. What The DM saved in the program wins.
- The look is the theme `dungeon` in `parts/page.html` and the alert look `dungeon` in `parts/onstream.html`. `parts/dungeon.jpg` is the picture behind it.
- The stream has a stone frame around the game. `gz`, `gy` and `gh` in `look` cut it off.
- The version number is in `parts/app.py` (`VERSION`) and `parts/page.html` (`MINE`), and they have to be the same.

**In the repo, for Jelxys and their AI:** a push to `main` with a higher number goes to The DM's PC by itself, so test it first. A push without a higher number doesn't go out.

- A change that's only for The DM: change it here on `main`, raise both numbers, commit and push.
- New things from DungeonClips: in the clip-line repo, run `tools/make_edition.py DungeonClips --repo "<this folder>" "What's new"`. It puts them on `from-dungeonclips`, raises the number, and merges that into `main`. Then push both. Never change `from-dungeonclips` by hand.
- When `requirements.txt` or the engine changes, the copy on The DM's PC asks for the new setup. Make one with `--setup`, and put it on the release page as `DungeonClips-Setup.exe`.

## Where things are

| File | What it does |
| --- | --- |
| `DungeonClips.pyw` | Starts it with the Python in `engine/` |
| `parts/app.py` | The server, the work queue, and every command the page can ask for (`DO`) |
| `parts/page.html` | The whole window: layout, timeline, preview, panels, settings |
| `parts/find.py` | Opens VODs, listens (faster-whisper), finds moments, and asks Claude (`claude()`) |
| `parts/faces.py` | Emotes, and how Claude edits a clip (`RULES`, `CHANGE`) |
| `parts/tricks.py` | What an AI can do with the newer tools: speed, funny voices, bleeps, colors, a cleaner voice, voices that read, sharper emotes. What it gets told about them, and what happens with the answer |
| `parts/forai.py`, `parts/ai.py` | For other AIs. `ai.py` is the MCP server and the command line that they start, `forai.py` does the work in the app. No tool for posting or deleting, on purpose |
| `parts/feel.py` | What every emote feels like |
| `parts/sounds.py` | Sound effects, and measuring them |
| `parts/sharper.py` | Makes small and blurry pictures bigger and sharper, with the program of Upscayl. `of()` says which picture to use, `turn()` is the switch on one picture, and the settings `sharp` and `sharpas` count for all of them |
| `parts/speak.py` | Voices that read chat and anything you type: the ones of Windows, your own, and getting the AI voices. `ai()` says where those are: next to the app, or in `DungeonClips AI voices` on the drive in the setting `aihome` |
| `parts/speak_ai.py` | The AI voices themselves (Qwen3-TTS), in a process of their own |
| `parts/voicefiles.py` | Every file the AI voices need: address, size and checksum |
| `parts/story.py` | Whole stories, with pieces from anywhere in the VOD |
| `parts/mash.py` | Clip Mash: clips and saved videos behind each other, as one new clip |
| `parts/respell.py` | Replaces a word that the captions keep getting wrong, in one clip, in all of them, and in new ones |
| `parts/chat.py` | Twitch chat and the quotes on the video |
| `parts/lively.py` | Captions that stretch and shake |
| `parts/voices.py` | Who is talking, and everybody's caption template |
| `parts/render.py` | Makes the finished 1080x1920 video with FFmpeg |
| `parts/fx.py`, `parts/fx.js` | Speed, color, a cleaner voice and movement. The same math twice: for the finished video and for the preview |
| `parts/editors.py` | The folder with a timeline for Premiere and other editors |
| `parts/film.py` | The Video tab: projects, getting files ready, mixing the sound, and making the finished video |
| `parts/video.html`, `parts/video-ui.js`, `parts/video.js` | The Video tab's own page: the layout, everything you click, and the drawing. `video.js` has the same math as `film.py` |
| `parts/smooth.py` | New in-between pictures where the game skipped (AMD cards only, skipped on others) |
| `parts/source.py` | The small copy of the whole stream |
| `parts/youtube.py` | YouTube streams: the list of your own ones, links in full quality, and which game it was |
| `parts/thumbs.py` | Game logos, and the thumbnail of a clip |
| `parts/learn.py` | Remembers how the streamer edits |
| `parts/post.py` | Posting through Buffer, and what the Calendar shows (`plan()`) and changes (`edit()`) |
| `parts/tube.py` | YouTube without Buffer: the Google login, uploading, and what waits there |
| `parts/streamerbot.py` | Streamer.bot: starts its actions from a reward or an alert, and reads which ones it starts by itself. It never changes anything in Streamer.bot |
| `parts/phone.py` | The phone remote: an HTTPS server on your own network, off until you turn it on. Pairing, what each phone may do, and its own certificate. Its calls are the ones of The DM's Stream Remote, so his Android app works too: don't change those |
| `parts/remote.html` | The page on the phone. `phone.py` puts the colors from `page.html` in |
| `parts/kit.py` | What the phone gets besides OBS: music, avatar, weather, chat and alerts. Same calls as Stream Remote 1.1, `/api/toolkit/...`: don't change those. In VTube Studio it only takes off expressions that a phone put on |
| `parts/qr.py` | Makes the QR codes |
| `parts/deck.py`, `parts/deck.html`, `Music for OBS.html` | The Music tab: the songs, what each one needs, whose turn it is, and the page that plays. Only one page makes sound, and OBS goes first. What plays next always comes from `turns()`, the songs of the playlist that's on. Take `line` before `lock` or `bell`, never after |
| `parts/stage.py`, `parts/weather.html`, `parts/puppet.html`, `Weather for OBS.html`, `Picture avatar for OBS.html` | The Overlays tab: the weather, and the avatar of pictures. It has nothing to do with VTube Studio, and never talks to it |
| `parts/stage.js` | The windows of the Music and Overlays tabs. It loads after `page.html` |
| `tools/left bar in folders.py` | Puts the bar on the left in folders, in any version of `page.html`. Done here already. A new button goes in one of the folders in `#rail` |
| `iphone/` | Clip Remote, the iPhone app around that page. GitHub's Mac builds and tests it, see its README |
| `parts/studio.py` | The Studio: remote control for the real OBS, over its own WebSocket server. It only connects while the tab is open. The password stays in OBS's file, and never goes to the page or a log |
| `parts/suite.py` | The Suite: every shortcut in `suite/` is a tile. The page only sends a number, never a path |
| `parts/stats.py` | Views and likes of the TikToks and YouTube Shorts, for Stats in the Calendar |
| `parts/whole.py` | Whole VODs: one long video for YouTube, in the Archive tab |
| `parts/files.py`, `parts/pick.py` | Files in and out in one piece, and Windows' own window to pick a folder |
| `parts/rewards.py` | Channel point rewards on Twitch, with a sound, a picture and an avatar move |
| `parts/alerts.py` | Follows, subs, gifted subs, bits and raids. They work like a reward |
| `parts/avatar.py`, `parts/moves.py`, `parts/mirror.py` | VTube Studio: its hotkeys, DungeonClips's own moves, and the live picture of the model |
| `parts/gather.py` | What redeems already do in Twitch's alert box and VTube Studio |
| `parts/onstream.html`, `Redeems for OBS.html` | What viewers see of a reward or an alert. OBS opens the second one, and that one opens the first |
| `parts/window.py` | DungeonClips's own window that screen capture can't see |
| `parts/taskbar.py` | DungeonClips's own name and logo in the taskbar, also when it's pinned |
| `parts/chatpop.py`, `parts/livechat.py`, `parts/livechat.html` | The live chat on top of the game: the window, what steers it, and the chat |
| `parts/tiktok.py` | The chat of a TikTok LIVE, for the live chat, the phone and Jelx Recorder. It opens the public page without a window and reads the messages that the page gets |
| `parts/update.py` | Puts a new version to work while the window stays open |
| `parts/fetch.py` | Gets new versions from the internet. Only in a version for one streamer, that has an address in `parts/start.json` |
| `parts/store.py` | Settings and saving. `DEFAULTS` has every setting |
| `tools/stress.js` | A stress test for the editor |
| `tools/make_setup.py`, `tools/setup.cs` | Make the setup exe |
| `tools/make_edition.py`, `editions/` | Make a version for one other streamer, with their name, look, channel and papers: a setup exe, or an update in their own repo |

`saves/` (settings, Buffer key, voices), `clips/`, `emotes/`, `sounds/`, `quotes/`, `rewards/`, `logos/`, `avatars/` and `films/` belong to the streamer. Don't change or share them. `saves/buffer.key`, `saves/twitch.key`, `saves/google.key` and `saves/avatar.key` are secrets, so never open them.

## Easy things to change

- **How Claude edits:** the texts in capitals, like `RULES` in `find.py` and `faces.py`. `@ME@`, `@CALLED@` and `@SPELL@` get filled in with the streamer's name by `personal()` in `find.py`.
- **How new clips look:** `look` in `DEFAULTS` in `store.py`. What the streamer saved in the program wins.
- **Colors of the window:** the first lines of the style in `page.html`.
- **What emotes and sounds mean:** `MEANS` in `feel.py` and `LIST` in `sounds.py`. Both start empty, and the program also lets you type them in.
- **A moving logo at the end:** put three files in `parts/sign/`. `sign.mov`: 880x228, 60 fps, see-through (PNG codec, rgba), 72 pictures that end on the finished logo. `sheet.png`: the first 71 pictures at 440x114, 8 next to each other, 9 rows (3520x1026). `full.png`: the last picture, 880x228. Then **Moving logo** shows up by itself.

## Rules that keep it working

- The preview in `page.html` and the video from `render.py` and `sounds.py` have to match. If you change how something is drawn in one, change it in the other.
- Times: a clip's `in`, `out`, words and effects are seconds in the clip's own file. A clip can be made of pieces, so use `story.in_vod` to get the time in the stream.
- `VERSION` in `app.py` and `MINE` in `page.html` go up together, for every new version.
- From 1203 on, a running DungeonClips puts a new version to work by itself. It waits until `VERSION` in `app.py` and `MINE` in `page.html` are the same new number and no file changed for 5 seconds. So copy those two last.
- With VTube Studio open, redeems are live, and then it waits for **Update now**.
- Save with `store.change()` or `store.change_clip()`, so two things can't overwrite each other.
- Only this PC can reach the server. Keep the checks in `Page.ours()`.
- Long FFmpeg sums need brackets, see `add()` in `smooth.py`.

## YouTube, thumbnails and the Twitch login

- **YouTube links are two links**, the picture and the sound. They travel as one text with a line break in between, and `youtube.inputs()` turns that into what FFmpeg needs. Check `youtube.apart(url)` before you give a link to FFmpeg yourself.
- It takes the small HLS pieces, because YouTube slows down one long download. FFmpeg needs `-extension_picky 0` for those. The FFmpeg from the setup knows it, older ones say "Option not found". A copy from git has no `tools/ffmpeg`, so it uses the FFmpeg of the PC. Put a new one first on the PATH there.
- YouTube answers 403 now and then. `find.ytdlp()` and `source.fetch()` try one more time, and `find.cut()` checks that no piece is missing.
- **The Twitch login** (setting `login`, off when empty) adds `--cookies-from-browser` for Twitch links only, never for YouTube. It's there because Twitch only gives the sound of some past broadcasts to a download that isn't logged in.
- **Thumbnails:** `thumbs.py` draws `cN-thumb.jpg` with the browser, like the titles. Raise `DRAWN` in it when you change the look, so old ones get drawn again. `thumbs` and `cover` in the settings are the switches.
- Buffer has no way to send a thumbnail. It only takes `thumbnailOffset`, a time in the video, for TikTok, Instagram and Pinterest. So `thumbs.cover()` makes a second video with the thumbnail on the last 0.6 seconds for those. YouTube gets the clean one.
- `post.swap()` puts a new version in posts that still wait in Buffer, with `editPost`. Leave `mode` and `dueAt` out of it, then the post keeps its place in the schedule. It looks at every post first, and only makes a new one when Buffer doesn't have the old one anymore.
- YouTube without Buffer is the place `youtube-direct` in `channels` (`store.TUBE`), and its posts have a number that starts with `yt:`. Buffer's code leaves those alone. A clip goes to YouTube one way only, or it's there twice.
- `tube.put()` sends back everything that was there, because YouTube empties what isn't in a change. `tube.upload()` asks how far it got after a lost connection, and never starts over when there could be a video already.
- A video on YouTube can't be swapped for a new version, so **Update it in Buffer** skips it. Nothing in `tube.py` deletes a video.
- The sound of a finished video is the sound of the preview, only louder. `sounds.lift()` measures one number for the whole clip. Don't put `loudnorm` back in one go: it turns the volume up and down while you talk (up to 9 dB in a real clip, measured 2026-12-28).
- `sounds.edges()` keeps scraps silent: a bit of the sound before a cut, then nothing, then the first word. That sounds like a glitch.
- **Quotes from People:** `chat.dressed()` gives a quote their font (`f`) and color. The start of the chat name has to be the name in People, at least 4 letters.

## Testing without touching real clips

Always use a separate data folder. It has to be a full path.

```powershell
$env:CLIPLINE_DATA = "$env:TEMP\clipline-test"; $env:CLIPLINE_PORT = "8850"
& .\engine\python.exe "DungeonClips.pyw" --quiet
```

Then open `http://localhost:8850`. If the streamer made their own venv, Python is in `engine\Scripts\`. For the editor, paste `tools/stress.js` in the console and run `await stress(25000, 1)`. If something breaks, look in `saves/problems.txt` of the folder you used.

Don't post to Buffer or YouTube as a test. Those posts are real. For a test copy, set `CLIPLINE_GOOGLE`, `CLIPLINE_GOOGLE_LOGIN` and `CLIPLINE_GOOGLE_AUTH` to a fake one on this PC, and never copy `saves/google.key`. `CLIPLINE_OBSEXE` is the program that uploads wait for.

Twitch and VTube Studio are real too. For a test copy, set `CLIPLINE_TWITCH`, `CLIPLINE_TWITCH_LOGIN`, `CLIPLINE_TWITCH_LIVE`, `CLIPLINE_ALERTS` and `CLIPLINE_VTS` to an address that nobody answers, like `http://127.0.0.1:1`. `CLIPLINE_SEE=1` lets a capture see the chat window of a test copy. `CLIPLINE_TIKTOK` is the address of a pretend TikTok, and `CLIPLINE_TIKTOK_WAIT` the seconds between two looks at it. TikTok answers 403 for a while when it gets asked a lot, so don't test with the real one more than you need.
