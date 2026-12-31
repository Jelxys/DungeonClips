# DungeonClips

Double-click **DungeonClips** on the desktop.

Want it in your taskbar? Open DungeonClips, right-click it in the taskbar, and choose **Pin to taskbar**.

## One time: connect your accounts

1. Make a free account at buffer.com. Free holds 3 accounts, so TikTok, Instagram and YouTube fit.
2. Connect all three in Buffer. Instagram has to be a creator or business account, or Buffer can only remind you to post.
3. In Buffer, set the times you want posts to go out. DungeonClips fills those spots in order.
4. Open https://publish.buffer.com/settings/api and make a key with every permission ticked.
5. In DungeonClips, open **Settings**, paste the key and press **Connect**.

### YouTube without Buffer

Clips can also go straight to your YouTube channel. TikTok and Instagram still need Buffer, because they don't approve small personal programs.

1. Open **Settings** and go to **YouTube without Buffer**. The steps are there with links. You make a free Google project one time, and paste its Client ID and Client secret.
2. Press **Log in with YouTube** and say yes on the page from Google. Google can warn that it didn't check this app. That's your own project, so press **Advanced** and go on.
3. Under **My open times**, type when your clips should go out, like 12 PM, 6 PM. **Next open time in my schedule** fills those in order.

- Don't skip **Publish app** in the steps, or Google logs you out every 7 days.
- YouTube holds the video and puts it out at its time, also when this PC is off.
- Uploads wait while OBS is open, so they don't slow down your stream. Leave DungeonClips open. **Upload it now anyway** in the **Post** tab doesn't wait, and you can turn the waiting off in Settings.
- To try it first, pick **Right now** and then **Only me, to try it**. Only you can see that video, and you can still post the clip for real after it.
- A clip goes to YouTube one way, through Buffer or straight, so it's never there twice.
- YouTube can't swap the video of a post. Changed the clip? Take the old one off the schedule in the Calendar, and post it again. The old video stays on YouTube as private, and you can delete it in YouTube Studio.

Do you stream on YouTube too? Type your YouTube name in Settings, for **My YouTube VODs**.

Also type your Twitch name in Settings, so **My Twitch VODs** works.

You can skip all of this if you only want to **Download** your clips.

## One time: tell it about you

Everything here is in **Settings**, and all of it can stay empty.

- **Your name**, and how the captions get it wrong. Then it's always spelled right.
- **What Claude should know about your stream**, like "horror games with a webcam, a text to speech bot reads chat".
- **Your folders** with reaction pictures and sound effects. DungeonClips only reads them.
- **Where your camera or avatar is:** open a clip, go to **Look**, pick **Camera on top**, and drag a box around it. Press **Same for all my clips**. From then on new clips get you on top and the game below. Until you do that, they show the game on the full screen.

## What needs Claude

Picking the best moments, titles, emotes, sounds and whole stories need **Claude Code** on this PC, signed in to your own plan. You can get it at https://claude.com/claude-code. Without it, DungeonClips still finds the loud and excited moments, writes the captions, and lets you edit everything by hand.

### Other AIs can work here too

Claude Code, Codex, Claude desktop, Cursor and other AIs can use DungeonClips as a tool. Go to **Settings**, **Other AIs**.

1. Press **Connect** next to Claude Code or Codex. For another one, press **Copy the settings** and paste that in its MCP settings.
2. Open a new chat there, and keep DungeonClips open.
3. Ask for what you want, like "find the three funniest moments of my last stream and make clips of them", or "put slow motion on the fall in the second clip and read the best chat message out loud".

- It can read what was said, cut exact moments, change every part of an edit, look at pictures of a clip, and make the finished video.
- It can't post, delete anything, or change your settings and accounts. You do that yourself.
- **Undo** takes back what it did to a clip.
- While you're live, it has to ask you before it does something heavy.
- **Take it off** disconnects it again.
- An AI that can only run commands works too: press **Copy the command**, and put `tools` behind it to see everything it can do.

The first VOD takes longer, because DungeonClips downloads its two listening programs then (about 2 GB, from Hugging Face). After that it listens on your own PC.

## Every stream

1. **Import**: paste a Twitch or YouTube link, or pick one with **My Twitch VODs**, **My YouTube VODs** or **Videos on this PC**.
2. Wait for the moments. An hour and a half of stream takes about 4 minutes. **Stop** next to a VOD ends the work on it, and your PC doesn't go to sleep while it's busy.
3. **Edit**: click a moment to watch it. Change the look, captions or title, or drag the edges on the timeline.
4. Tick the ones you like and press **Post all**, or **Download** if you want to post them yourself. Downloads go in `Downloads\DungeonClips`, or in the folder you picked in Settings. You see how far it is while it makes the video. If nothing changed since the last time, it's there right away.
5. Don't want a moment? Right-click it and pick **Delete this moment**, or tick a few and press **Delete**. That's for good, and it frees up space.

## YouTube streams

- **My YouTube VODs** shows your newest streams and videos. If two have the same title, it says which one is tall and which one is wide.
- A tall stream fills the whole screen of the clip. For a wide one you pick the layout like always.
- YouTube doesn't say which game you played. DungeonClips looks for the same stream on your Twitch, and otherwise Claude works it out from what you said. You can always type it in the **Post** tab.
- There's no chat from YouTube. If the same stream is still on Twitch, paste that link in the **Chat** tab.
- A private video doesn't open. Set it to Unlisted, or download it in YouTube Studio and pick the file.
- YouTube says no to a download now and then. DungeonClips tries again by itself. If it still doesn't work, wait a few minutes.

## The bar on the left

Everything sits in four folders:

- **Make**: Import, Edit, Mash, Video and Archive.
- **Post**: Calendar and Later.
- **Stream**: Studio, Live chat, Rewards, Music, Overlays and Suite.
- **My stuff**: Voices, People and My style.

Click the name of a folder to close or open it. **Smaller bar**, at the bottom, leaves only the four folders, and a click on one shows what's in it. In a small window the bar gets small by itself, until you pick a size.

## The Studio: OBS in DungeonClips

Click **Studio** in the bar on the left, under **Stream**. It's your own OBS, with your scenes and your plugins, and you control it from here.

- **Open OBS** starts it hidden, next to the clock. If OBS is open already, the Studio finds it. If OBS asks about safe mode, pick **Normal Mode**, or your plugins stay off.
- **Scenes**: click one to switch to it. With **Studio mode** on, you pick the next one first, and **Show it** puts it on your stream.
- Scenes with a **-** in front of their name are helpers for other scenes. They're folded away under **Show helper scenes**.
- **Go live** and **End stream** always ask first. **Record** starts right away.
- **Sound**: the bar shows how loud something is. The slider and **Mute** change it in OBS too.
- **Too late** means that your PC is too busy. **Lost** means that your internet is too slow. They turn red above 1%.
- **Big preview** opens OBS's own preview, which is smoother than the one in here.
- **Show OBS** brings up OBS itself, for what isn't in here yet: sources, filters, settings and the windows of plugins.
- Your stream doesn't need DungeonClips. When DungeonClips closes, OBS goes on, and the Studio finds it again later.
- The preview only runs while you look at this tab.

## Your phone as a remote

Change scenes, play your music, make it snow, move your avatar, read your chat, turn effects on and off, mute sounds and start Streamer.bot actions from your phone, also while you stream. It's off until you turn it on.

1. Click **Studio**, and then **Phone remote**. Turn the switch on.
2. The first time, Windows can ask if **Python** may use your network. That's DungeonClips. Tick **Private networks** and press **Allow access**.
3. Put your phone on the same Wi-Fi as your PC, and scan the code with its camera. Your phone warns you one time, because your PC made its own certificate. On Android, tap **Advanced** and then **Proceed**. On iPhone, tap **Show Details** and then **visit this website**.
4. On the right, tick what your phone may do. The first time, all your scenes are ticked, and nothing else. For those, OBS has to be open. **My music**, **Weather over my stream**, **My avatar**, **Read my chat** and **See my newest alerts** work without it.

There are two ways to open it on your phone:

- **Browser** works on every phone, and you install nothing. On an iPhone, Safari can forget your phone when you don't use it for a week. Then you scan a new code.
- **App** is for Clip Remote on an iPhone, and for Stream Remote on Android, the app that The DM made. An app checks the certificate of your PC by itself, so there's no warning, and it remembers your PC. Clip Remote isn't in the App Store. How to put it on your iPhone is at https://github.com/Jelxys/DungeonClips/tree/main/iphone.

Good to know:

- A code works one time, for five minutes. You can connect 8 phones.
- **Take off**, next to a phone, stops it right away. So does the switch.
- Your phone only gets what you ticked. It can't start or stop your stream, and it never gets a password. Every scene collection in OBS has its own ticks.
- When you rename something in OBS, tick it again.
- The palette at the top changes how it looks on that phone: **Nebula clouds** and **Nebbi nebula** in Nebbi's style, Jelx purple, Misty valley, and the blue and dark ones. **Like my PC** takes the look of DungeonClips. In the iPhone app, the icon changes with it.
- It only works at home, on a network that Windows calls **Private**. Nothing goes over the internet.
- **My avatar** moves your model in VTube Studio when that's connected, or else your avatar of pictures. In VTube Studio, a mood is one of your expressions. The phone only takes off what the phone put on, so your glasses stay on, and so does what a viewer just redeemed.
- **Read my chat** shows Twitch and TikTok together, each with its logo. It's only for reading. Your phone can't write in it, and messages that a moderator took away are gone there too.
- **coming up** on a scene means that the transition is playing.
- It doesn't use your graphics card, and next to nothing of your processor.

## Music for your stream

Click **Music** in the bar on the left, under **Stream**. DungeonClips plays the songs from a folder on your PC, and OBS sends them to your viewers.

1. Press **Pick my music folder**. Folders in it become playlists, like `Synthwave` or `Lo-Fi`. A folder in a folder is a playlist inside a playlist: `Fantasy`, with `Tavern` and `Battle` in it.
2. Open OBS, pick the scene, and press **Put it in OBS**. It gets its own slider in OBS. For another scene, pick that one and press it again: it's the same player, so a song never plays two times.
3. Press play. You don't hear it yourself until you press **I want to hear it too**.

- **Playlists**: click one, and only its songs play. When a song ends, and with next, previous and shuffle, it stays in that playlist until you pick another one. **All music** mixes everything. For a playlist with others in it you can take **All of it**, or only one, like **Tavern**. Your playlist is still on after a restart, and it's the same one on your phone.
- **Up next** shows the next songs, also with shuffle on. Shuffle plays every song of the playlist once before one comes back.
- **Search all songs** only looks. It doesn't change what plays. Click a song that you found, and it goes on with the playlist of that song.
- **What a song needs**: DungeonClips has no music in it, and it can't check what you may use. Look that up, and pick it next to the song or for a whole folder: **No credit needed**, **I have to name the maker** or **Not on stream**. A song that needs a credit shows it the whole time it plays, and it doesn't play before you wrote the credit. **Not on stream** never plays.
- **Fill in credits from the files** reads what's in the songs themselves. A file `credits.txt` in a folder works too.
- **The card with the title** has the look of your alert box. You can show it always, for the first 15 seconds, or only when a song needs its credit.
- **Credits for your video** has every song that played in your last stream, with the time and the credit. Copy it, and put it under your YouTube video.
- **Play it on this PC** is for trying it out. When OBS takes over, the music pauses first, so nothing starts on stream by surprise.

## Overlays: weather, and an avatar of pictures

Click **Overlays** in the bar on the left, under **Stream**.

**Weather** goes over your whole stream: snow, rain, fire, starlight, northern lights, a blizzard, a thunderstorm, a wildfire or confetti. Press **Put it in OBS** one time, and put it at the top of your sources. Click one to start it. It stops by itself after 30 seconds, or how long you want. Viewers can start one with a channel point reward: see **Weather** in the Rewards tab. The lightning is soft and never quick, because hard flashes make some people ill.

**Avatar of pictures** is for when you don't have a model. One picture is enough. With a second one where your mouth is open, it talks when you talk, and with two more it blinks. Pick your microphone, and pull the line to where talking starts. It uses the sound meter of OBS, so DungeonClips never listens to your microphone. It has moods, looks and moves, and you can have more outfits.

**Do you use VTube Studio?** Nothing changes there. This avatar is a separate one, and it never touches your model.

**What it costs:** in a test with OBS, the music and the weather together took at most a fifth of one processor core, and OBS needed the same time for every frame as before. Weather only draws while there is some.

## The Suite: all your streaming tools

Click **Suite** in the bar on the left, under **Stream**. Every tool is a tile, and a click opens it.

To add one, press **Add a tool** and put a shortcut in the folder that opens. The comment in the shortcut's properties is the text under the name. To take one off, delete its shortcut there. That never removes the program.

### Sharper pictures

The first tile in the Suite. It makes small or blurry pictures bigger and clean: emotes, logos, overlays, screenshots and GIFs.

- The first time, it asks to download Upscayl, a free program (45 MB). After that it works without internet, and your pictures never leave your PC.
- Press **Pick pictures** or drop them in. Say if it's a drawing or a photo and how big it has to be, and press **Make it sharper**. Drag the line to see before and after, and **Look closer** zooms in.
- **Save it** puts it in the folder where your videos go. **Add it to my emotes** puts it with your emotes.
- **My emotes and logos**, in the same window, shows every emote, reaction picture, reward picture and logo you have, with a switch on each one. Switch it on and the sharper one gets used everywhere: in clips, thumbnails and alerts. Switch it off and your old one is back right away. **Switch all on** does them all, one after another, and **Stop** stops that.
- **Use my sharper pictures**, at the top, is the main switch. Off means that everything uses your old pictures again, and each picture remembers its own switch for later.
- **Drawing** and **Photo** are two ways to do it. DungeonClips picks one by itself. Does a face look like a cartoon? Click **Photo**. **New ones are** sets it for all new ones.
- The same switch is right where you use a small picture: on an emote in a clip, on a picture in the Video tab, on the picture of a reward, and under the logo of a thumbnail.
- The first time takes 5 to 20 seconds for a picture. After that, switching is instant.
- It can't read what isn't there: tiny text that you can't read comes out as nonsense letters.
- Your own file never changes.
- It uses your graphics card for a few seconds, so it doesn't work while you're live.

## Thumbnails

Every clip you download or post gets a thumbnail by itself: the logo of the game and the title, over a blurred picture from the clip.

- It has its own **Thumbnail** tab, on the right. Click the picture to see it big. It changes along when you change the title.
- **Words on it**: type your own if you don't want the title there. Leave it empty and the title comes back.
- **Blurred** or **Clear** is how the picture behind it looks.
- **Use this picture** takes the picture at the yellow line. **Pick one for me** goes back to the automatic one.
- **Game** is where the logo comes from. Type another one if it's wrong. Logos come from Steam. A game that isn't there gets its Twitch cover.
- **Use my own logo** takes a picture from your PC, and it counts for every clip of that game.
- **Download** puts the thumbnail next to the video, with the same name.
- **TikTok and Instagram** only take a picture from the video itself as the cover. So the thumbnail is also on the last half second of the video there, and it gets picked as the cover.
- **YouTube** picks its own picture for Shorts that come from Buffer. The video there stays clean. If your YouTube lets you pick a thumbnail for a Short, use the one from **Download**.
- Both switches are in **Settings**, under **Thumbnails**.

## The Archive: edit whole streams

**Archive**, on the left, has every VOD you put in DungeonClips, whole. You edit it with the same timeline and the same tools as a clip, and then you make one long video of it for YouTube, or just for yourself.

- Add one with a link, **Twitch VODs**, **YouTube VODs** or **On this PC**, or drop a recording on it. Your recording stays where it is and never changes.
- **On this PC** shows your videos by folder. Tick the folders you want to see, as many as you like. **Add a folder** puts another one in the list, with everything that's inside it. You can also search, change the order, and close a folder with a click on its name. DungeonClips remembers your ticks.
- **Get the small copy**: a long stream needs one to play smoothly. The finished video always comes from the big one.
- **Size** is how big the video gets. It starts as big as your stream. You can also pick 1080p, 1440p, 4K, tall, square, or type your own. If the shape is different, pick **Fill it**, **Black bars** or **Blurred edges**.
- **Length**: with **+15 s**, **+1 min** or your own time, the video gets longer than your stream. That part is black, and you can put emotes, pictures and sounds on it, like an end screen. **Back to the video** takes it off again.
- **Captions**: DungeonClips can listen to the whole stream. An hour takes a few minutes. Show or hide them under **Look**.
- **Cut out every pause** is in the right-click menu of an empty spot on the timeline. It works for the whole stream too.
- **Thumbnail** makes a wide one for YouTube.
- **Make the video** saves it with the thumbnail next to it. Don't do that while you stream, it's a lot of work for your PC. If you did a lot in it, count on 15 to 30 minutes for every hour.
- For YouTube, press **Upload on YouTube** and drag the video in. Videos over 15 minutes only work after you gave YouTube your phone number, one time, at youtube.com/verify.
- **Find moments** looks for clips in it, like on Import.
- One stream holds 400 emotes and zooms, 400 sounds and 2,000 cuts.

## Where your videos go, and Save as

- **Settings**, **Where your videos go**: press **Change it** and pick a folder. All your finished videos and thumbnails go there from then on. **Back to Downloads** puts it back.
- **Save as** gives one video its own name and folder. It's in the **Post** tab, in the Archive, in the **Later** window, and when you right-click a moment.
- Is there no room left, or is the drive gone? Then DungeonClips says so. A finished video only shows up once all of it is there.

## Drop files on the timeline

Drag pictures, GIFs, videos and sounds from a folder right onto the timeline. They land at the time and on the track where you let go. On the picture works too: then they land on that spot.

- DungeonClips copies them in, and checks that the copy is exactly the same as yours. If something goes wrong on the way, it sends that piece again.
- Is a file broken, or still downloading? Then it says so, and nothing damaged ends up in your video.
- You can move or delete your own file after that. Your edit has its own copy.
- Whole recordings are too big for that. Drop those on **Import** or **Archive**, and DungeonClips uses them where they are. So leave those in their folder.

## Save clips for later, and pick when they go out

- Right-click a moment and pick **Save for later**, tick a few and press **Later**, or use the button in the **Post** tab. They wait under **Later** on the left, from all your VODs together.
- On top you see the next two weeks. A yellow dot is a clip that you planned, a green one is scheduled.
- **Pick a time** opens the days and times for that clip. Or drag the clip onto a day.
- **Spread them out** gives all of them a time, like one a day at 6 PM. It skips times that already have a clip waiting.
- The **Send** button shows how many clips have a time, like **Send 3 to Buffer**. It asks once more, and then sends them all. They go out at those times, also when this PC is off. Nothing goes out before you press it.
- After that they move to **Scheduled**. To change the time of one of those, open the **Calendar**.
- Did you change a clip that's already waiting? Open it, go to **Post** and press **Update it in Buffer**. The waiting posts get the new video, title and words, and keep their day and time. One that you deleted in Buffer comes back at the time that it had.
- Sometimes DungeonClips can't tell if Buffer got a clip, like when the internet drops in the middle. Then it asks you to look in Buffer first. If it isn't there, press **I looked, it isn't there** in the **Post** tab, and you can post it again.
- For just one clip, you can also pick a time in the **Post** tab, under **When**.

## See everything that is scheduled

**Calendar**, on the left, shows a whole month with everything that goes out and everything that already did.

- Green is scheduled in Buffer or on YouTube, yellow is planned under **Later** but not sent yet, grey is posted, and red needs a look.
- Next to it you see what's **coming up**. Click a day to see only that day, with the time, where it goes and a button to open the clip.
- The times come from Buffer and YouTube, so posts that you made or moved over there are in it too. It asks again when you open it, and every 5 minutes while it's open. **Refresh** asks right now.
- **Edit post** on a green one changes its title, words, day and time, right in Buffer or on YouTube. The video stays the same. This works for TikTok and YouTube.
- **Take it off the schedule**, in that same window, is for videos that went straight to YouTube. The video stays there as private.
- Did a post fail? It turns red and says why. **Try again** sends the same post again at a time that you pick. Look on TikTok or YouTube first, to be sure that it isn't there already.
- **Dismiss** takes a failed post out of the calendar. It stays in Buffer, and **Show it** under the list brings it back.
- **Open Buffer** opens Buffer in your browser, for everything else.
- Change the time of a yellow one with **Change the time**.
- The little picture in front of the time is the platform, like TikTok or YouTube. A clip that you only planned has none, because you pick the platform when you post it.

**Stats**, at the top of the Calendar, shows how your TikToks and YouTube Shorts are doing right now: views, likes, comments and shares.

- It has the newest 100 of each, also the ones that you posted without DungeonClips. Click **Views** or **Likes** to put the best ones first, and a title to open it.
- It looks again when you open it and the last look was over 15 minutes ago. **Refresh** looks right now. YouTube can take half a minute.
- **~** means that the number is rounded by TikTok or YouTube. The likes and days of older Shorts fill in a few more each time, because YouTube only tells those one by one.
- DungeonClips finds your two pages through Buffer. It only reads what everybody can see there, and never logs in.

## Channel point rewards and alerts

The **Rewards** tab has all your channel point rewards from Twitch: the price, the name, the sound, the picture and what your avatar does. It also has your alerts for follows, subs, bits and raids. DungeonClips has to be open while you stream, or redeems and alerts do nothing.

**Connect Twitch, one time.** The tab shows the steps. You make a free app page at dev.twitch.tv, copy its Client ID into DungeonClips and press **Log in with Twitch**. After 30 days without opening DungeonClips, Twitch asks you to log in again.

**Connect VTube Studio, one time.** Open VTube Studio, press **Connect** in the Rewards tab, and press **Allow** in VTube Studio.

**Connect OBS, one time.** Add a Browser source, tick **Local file** and pick `Redeems for OBS.html` from DungeonClips's folder. Make it 800 wide and 600 high, and tick **Control audio via OBS**. Press **Test OBS** in the Rewards tab to see if it works.

- **The switches**: every reward has one for Twitch and one for VTube Studio. Off on Twitch means that viewers can't see it. Off on VTube Studio means that your avatar does nothing, and the sound and picture still play. The switches at the top turn all sounds, pictures or avatar moves off at once.
- **Hide some**: the eye next to a reward takes it out of this list. **Hide the ones that are off** does it for all of those at once. **Show hidden** shows them again, and the eye puts one back. This only changes the list: a hidden reward keeps working, and viewers still see it when it's on. **Turn on** for all rewards skips the hidden ones.
- **Follows, subs, bits and raids** are at the top of the list: New follower, New sub, Resub, Gift subs, Bits and Raid. Each one has a sound, a picture, words and an avatar move, just like a reward. They start switched off. Pick what they do, try them, and switch them on with **On**.
- **Log in again, one time**: a login from before version 1206 can't see follows, subs and bits yet. Press **Log in again** in the list and say yes on Twitch. DungeonClips can only look at them.
- **Words for alerts**: `{name}` always works. `{amount}` is the number of bits, gifted subs or viewers, `{months}` is how long somebody is a sub, and `{tier}` is the tier of the sub.
- **No alert two times**: if StreamElements or Twitch's alert box does one of these too, switch it off there. DungeonClips can't see tips, so those stay in StreamElements.
- Alerts and redeems wait for each other, so two never play at once. The same person following again only counts one time a day, and when a follow bot comes by, only 5 follows wait in line. All of them are under **Latest**.
- **Try one**: press the play button next to a reward. It plays on OBS, and nobody pays points. If OBS isn't showing redeems, it plays in DungeonClips.
- **Sound**: any sound from your sound list, or one from your PC. Every reward has its own volume.
- **Picture**: an emote, or your own picture, GIF or video. In the words, `{name}`, `{reward}` and `{cost}` get filled in.
- **VTube Studio**: pick one of DungeonClips's moves, one of your hotkeys, a face, one of your VTube Studio effects, or an item. Most of them stop by themselves after a number of seconds, and you can change that number. Your avatar always goes back to where it was. You can also turn expressions on and off yourself, under **Your avatar right now**.
- **Weather**: snow, rain, fire and more over your whole stream. Put the weather in OBS first, in the **Overlays** tab. When two viewers pick one, the second one waits for the first.
- **Made on Twitch**: Twitch only lets a program change rewards that it made itself. The older ones can have a sound, a picture and your avatar right away. For the price, the name and the Twitch switch, press **Move it to DungeonClips**. You delete the old one on Twitch, and DungeonClips makes the same one again.
- **Let me give the points back**: with this on, redeems wait until you press **Done** or **Give the points back** under **Latest**.
- The little icon of a reward can only be changed on Twitch. **Change its icon** opens that page.
- **DungeonClips's moves**: Barrel roll, Upside down, Boing, Earthquake, Tiny me, Giant me, Hide, Raptured, Windy, Disco, Paint me, Bonk, Throw snacks, Throw an egg, Pick my drink, Deal with it, Clown nose, Moustache, Blankie and Mystery box. The goose ones only show up on a model that has the goose: Goose honk, Goose flaps, Goose carries you away and Goose talks for you.
- **Paint me and Pick my drink** use what the viewer types, like "hot pink" or "boba". Tick that viewers have to type something with that reward. Without it, it's a surprise.
- **Sounds that fit the moves** are in your sound list: Goose honk, Goose flaps, Goose takes off, Bonk, Boing, Slide whistle and Egg splat.
- **Throw an egg** is small and made to be spammed. Lots of eggs can fly at the same time, and each one lands on another spot of your face. After 6 splats, the oldest one goes away.
- **Things on your face**, like the sunglasses, need to know where your face is. For a new model, press **Show it with 5 clicks** and click the spots in VTube Studio.
- **My model**, above the preview, shows your live model there, without the background. So you see right away which expression is on. VTube Studio has to be open and not minimized, but it can stay behind other windows.
- **Stop what's playing** also stops the moves and puts your avatar back.
- **What your rewards already do** shows up by itself: the sounds, pictures and words from Twitch's alert box, and the avatar moves from VTube Studio. OBS needs Twitch's alert box in one of your scenes for that. Press **Refresh** if you changed something there.
- **Changes go to Twitch by themselves.** A new name, price or text is on Twitch a moment after you save it. That works for rewards that DungeonClips made, or that you moved to it.
- **Change a sound or picture**: no program can change what's in Twitch's own alert box. So press **Use DungeonClips's** and let DungeonClips do the alerts for redeems. It starts with everything Twitch's box has now. Then switch off the alerts for Channel Points on Twitch, or you get them two times. **Back to Twitch's** goes back.

**The look of the alert box**: on the Rewards page, pick **Old gold**, **Jelx purple dots** or **Nebula clouds**. In Old gold, your emotes go on a coin.

### Streamer.bot

Is Streamer.bot open on this PC? Then DungeonClips connects to it by itself. You see it on the Rewards page, under Connections.

- **Start an action with a reward or an alert**: pick it in the list, go down to **Streamer.bot**, and pick the action.
- **What already works keeps working.** If Streamer.bot starts an action for that reward by itself, it says so there, and DungeonClips doesn't start it a second time.
- **See them all** has every action, what starts it, and a button to run it. That runs it for real.
- Actions get the same words as with Streamer.bot's own redeems: `%user%`, `%rewardName%`, `%rewardCost%` and `%rawInput%`. Bits have `%bits%` and raids have `%viewers%`.
- **Try** starts the action too, with `%isTest%` on True.
- Not connected? In Streamer.bot, open **Servers/Clients**, then **WebSocket Server**, and press **Start Server**.
- Do you hear two sounds? Then the action plays one too. Switch off **Sound** for that reward.

## Live chat on top of your game

**Live chat**, on the left, opens your chat from Twitch and TikTok together, in its own small window. It stays on top of your game, and it never takes the mouse or keyboard away from it.

- **Viewers never see it.** OBS, Discord and screenshots can't record this window, so your chat isn't on stream twice.
- **Move and size it**: drag the top bar, and pull any edge to make it bigger or smaller. **A-** and **A+** change the size of the text. It remembers its place.
- **Lock it** before you play. Then the mouse goes right through it to your game. **Ctrl+Alt+C** locks and unlocks it, also in the middle of a game.
- **Background** goes from only text to a solid dark box. You can also let messages fade away, and show the time or hide the badges.
- **Can't see it over a game?** Set the game to **Borderless** or **Windowed fullscreen** in its video settings. A game in real Fullscreen can take over the whole screen, and then no window can be on top.
- **Logos**: every message starts with the logo of Twitch or TikTok, so you see where somebody is. You can switch the logos off.
- **TikTok**: type your TikTok name in **Live chat**, once. When you go live there, the chat comes by itself, with gifts and new followers. It needs no login and no other program or website. The note in the top bar of the chat window is bright when TikTok is connected.
- For that, DungeonClips opens the page of your live as a guest, without a window. Only while you're live and look at your chat, that takes about 270 MB of memory and very little of your processor. It plays no video.
- TikTok has no official way for this. When they change their page, the TikTok chat can stop until there's a new version. Your Twitch chat goes on.
- It only shows chat. You can't type in it. It needs DungeonClips to stay open, and it comes back by itself if it was open when you closed DungeonClips.

## The editor

- **Drag the lines** between the panels to make them wider or smaller, in Import, Edit, Archive and Rewards. They keep their share when the window changes size. Double-click a line to put it back.
- **Side by side** shows the raw clip next to your edit. **My edit** and **Raw clip** show just one of them.
- In **Side by side**, the left side is also the Source view. It shows where every piece comes from in the stream. More about it below.
- **Border** draws a frame on the raw clip around the parts that end up in your edit, with their size.
- Drag those boxes on the raw clip to pick what your edit shows. Drag the middle to move one, or a corner to size it.
- With **Camera on top** and **Blurred edges**, pull a side to change the shape. A taller camera box gets more of the video, and the game gets the rest.
- On the edit itself you can drag the line between camera and game, and the avatar bubble with its bottom right corner.
- The **Look** tab has the same sizes as numbers, and **Put the boxes back** resets them.
- A new clip gets the camera on top if you showed DungeonClips where your camera is, and full screen if you didn't. It only does that one time, so a layout you pick stays.
- **Start over from raw** takes every edit off. Undo brings them back.
- **Change this clip**, at the bottom: type what's wrong, like "cut the dead air", and Claude changes it. If you say "from now on", it remembers it as a rule. Your rules are in **My style**.
- That box can use the **whole VOD** too. Ask for a moment, a length, an exact time or a spot, like "add the part where I win at the end", "start it 10 seconds earlier" or "put 1:02:30 to 1:02:45 right here". Here means the yellow line. If it has to look through the VOD, it takes a minute or two. **Undo** takes it out again.
- Everything saves by itself. **Save** also keeps a version, and **Versions** takes you back to one. It holds the newest 20 for each clip.
- The preview is live. The video only gets rendered when you press **Download** or post it.

- **Right-click anything** for a menu with what you can do with it: an emote, a sound, a cut, a caption, a track name, a moment in the list, or a spot on the picture.
- **Ctrl+K** searches everything DungeonClips can do. Type a word like "pause" or "zoom" and press Enter.

- When your game skipped frames on stream, the finished video gets new in-between pictures there, so it moves smoother. The preview still shows the skips.

### The Source view: where a piece comes from

It's the left side of **Side by side**, like the source monitor in Premiere.

- Click a piece or a cut on the timeline, and the left side shows where that piece starts and ends in the stream. The piece gets a yellow edge on the timeline. Double-click a piece to open the Source view if it's closed.
- The blue part of the bar is what's in your clip. Drag its edges to start or end the piece somewhere else, or drag the strip on top of it to pick another moment with the same length.
- The thin bar below it is the **whole stream**. Click anywhere in it to go there, and press play to watch it. Scroll with the mouse wheel to zoom the bar in and out.
- To look around in the whole stream, it needs a small copy of it. Press **Get the small copy** one time for each VOD. For a 4 hour Twitch VOD that's about 1.1 GB, and it takes a few minutes. You can keep working. Your finished clip still gets made from the full size.
- After you click in the Source view, **Space, I, O, Home, End and the arrows** work on that side. Click the timeline or your edit to switch back.
- An **orange** part isn't in your clip yet. Then you pick what to do with it: **Swap this piece**, **At the yellow line**, **After the clip**, or **Show it while I talk**. **Never mind** or Esc goes back.
- It works for cutaways too. Click one on the timeline first.
- To make room on your disk, right-click the Source view and pick **Delete the small copy**. Your clips stay the same.

### The timeline and its tracks

- The buttons on top of the timeline cut, split, copy and delete, and add zooms, emotes, sounds and tracks.
- **Video track** and **Sound track** add one more. You can have 5 for emotes, pictures and videos, and 7 for sounds. A higher video track goes on top of the others.
- Drag things to another time or another track, and pull their edges to make them longer or shorter. **Snap** makes their edges line up exactly with the edges of everything else: emotes, captions, zooms, sounds, cuts and the yellow line. A thin line shows what it's lining up with. Hold Alt to turn that off for a moment.
- **Ctrl+click** picks more than one thing: emotes, zooms, sounds, cuts, transitions, cutaways and captions. Ctrl+click one again to let go of it. Drag one and they all move together. Delete, D, Ctrl+C, Ctrl+X, Ctrl+V, S, E and the right-click menu work on all of them. Esc lets go of them.
- The yellow line stays where it was while you drag, so you can line things up with it. The picture shows the edge you're dragging.
- Captions can be dragged too, and you can pull their edges. A caption stays between the ones next to it. Click one to change the words.
- Zoom the timeline in with **+** or the slider. You get more pictures and a finer sound wave. The first time on a clip that takes about 5 seconds.
- On the left of each track, the eye hides it, the speaker mutes it, and the lock keeps it from changing. Right-click it for the volume, or double-click the name to change it.
- **A1** is your stream. Turn it down there if a sound has to stand out.
- **+15s**, at both ends of the timeline, gets 15 more seconds of the stream. You can also pull the edge of the clip past the end and let go. Right-click the timeline and pick **Get more of the stream** for 30 or 60 seconds. It takes about 20 seconds.
- A finished clip can be **2 minutes** long at most. For longer videos, use the **Archive**.
- Drag the top edge of the timeline to make it bigger. Double-click that edge to put it back.
- **Cut out every pause** is in the right-click menu of an empty spot.

### Whole stories

One moment isn't always the whole story. DungeonClips can put in parts from anywhere in the VOD.

- A new VOD gets its single moments, and 2 to 4 whole stories if they're in there. Claude goes through everything that was said and looks at pictures of the whole stream. Then it reads every finished story out loud, and takes out the ones that don't make sense.
- For a VOD you already have, press **Resample** and then **Find stories**.
- For one clip, open the **Story** tab and press **Build the whole story**. You can say what should be in it, like "show my other character while I say that". You can also type that under the clip, in **Change this clip**.
- There are two kinds. A **part** is another moment with its own sound, before or after the clip. A **cutaway** only shows the picture while you keep talking in the clip. It isn't in sync, so your avatar is never in it.
- With **Find a part yourself** you search for something you said, or type a time like `1:02:30`. Click the picture where it should start, and pick where it goes.
- Cutaways are on their own row in the timeline. Drag them, pull their edges, or click one to change what part of the picture you see. A part starts and stops at a cut, so pull the edges of that cut to make it longer or shorter.
- **Undo** takes it all out again.
- You can turn the automatic ones off in **Settings**.

### Clip Mash: two clips that belong together

Put clips behind each other in your own order, and Claude looks for the rest of the story in the VOD.

1. Right-click a moment and pick **Clip mash this with another**, or tick a few and press **Mash**. You can also open **Mash** on the left and pick them there. Videos you saved with DungeonClips are in that list too.
2. Drag them in the order you want, or use **Up** and **Down**.
3. Type what else Claude should look for in the VOD, like "how I found that boss, and the moment I finally beat it". You can leave it empty, or turn that part off if you only want the clips behind each other.
4. Press **Mash them together**. You get a new clip, and the ones you started with stay the way they are.

- Clips from the same VOD keep their captions, emotes and sounds, and you can change all of it. The new clip gets the layout and caption style of the first one.
- A clip from another VOD, or a saved video whose clip is gone, goes in as a finished video with its captions on it. You can move and shorten it, but not change its captions.
- Claude never changes your order. It only adds in front, behind or in between.
- The result can be 2 minutes at most, so make long clips shorter first.

### Sounds

- The **Sounds** tab has everything from the sounds folder you picked in **Settings**. New files you put in there show up by themselves. The folder is only read, never changed. You can also drag sounds in.
- Click a sound to hear it. Press **+** to add it at the yellow line, or drag it to the timeline.
- The loudest bit of a whoosh or a hit lands right on the yellow line, so you don't have to line it up.
- **Let Claude add sounds** picks a few that fit what you say. Click one to see why. The ones you put in yourself stay.
- Claude can't hear your sounds, so it goes by what's written under each name. Right-click a sound and pick **Tell Claude what it sounds like** to change that.
- You hear all of it in the preview, at the same volume as in the finished video.
- **Free ones online**, at the bottom of that tab, opens Pixabay, Mixkit or Freesound in your browser with the word you typed. Download what you like and drag it into DungeonClips. They're free, also for videos that earn money. On Mixkit, skip the few that say Restricted License. Freesound needs a free account.

### Quote your chat

- Open the **Chat** tab (or press **Q**) and type a name, or a word they said. What was said during the clip comes first.
- Click a message to put it at the yellow line. It can look like a chat box, a speech bubble or big letters. Twitch emotes show up as pictures.
- Click the time next to a message to go there in the clip. Right-click a message for more, like putting it where it was sent.
- A quote works like an emote: drag it, size it, pull its edges, or give it keyframes. Click it to change the look, the name or the words.
- **Let Claude pick** reads the chat and puts in the best messages.
- **Write one yourself** makes a quote with your own words, or a yellow note without a name. Everybody from **People** has a button there, and their quote comes in their own font and color.
- A real chat message from somebody in **People** gets their font by itself, if you gave them one.
- DungeonClips saves the chat of every VOD by itself, because Twitch takes it away together with the VOD. It can't get the chat of a VOD that's already gone.
- For a recording from your PC, it looks for the stream from the same time. If it can't find it, paste the link of the VOD in the **Chat** tab.

### Voices that read chat out loud

- Click a message on your clip and press **Read it out loud**, in the **Chat** tab. **Read every message out loud** does all of them at once.
- Everybody in chat gets a different voice, and the same person always sounds the same. In **Voices**, on the left, you can give somebody their own voice, or let one voice read everything.
- The voice stays with its message: move the message and it moves along, change the words and it says the new ones, take the message out and it's gone too. The video gets quieter while it talks.
- It skips emotes and links, and says short words like **idk** and **pls** in full. When the clip hides swear words, it says bleep.
- **Let a voice say something**, in the **Sounds** tab, reads anything you type. The Video tab has it too, also under **Sounds**.
- **New voice** in **Voices** makes your own: a Windows voice that's higher, lower, faster or a robot. That always works, and it needs nothing extra.
- **AI voices** sound a lot more real. They can copy your voice from about 10 seconds, or make one up from a description like "an old wizard with a deep voice". It's a big download, one time, and the button says how big. After that they work without internet, for free, and nothing gets sent anywhere.
- **Put them on**, before you download, picks the drive for the AI voices. A slow, big hard drive is fine: the first line after a while takes a minute or two there, and after that it's just as quick. **They are on** moves them to another drive later. If that drive isn't plugged in, DungeonClips says so, and the Windows voices still work.
- In a new clip, Claude lets a voice read one message when it fits and nobody says it in the clip already. The switch is in **Settings**, under **What Claude may use by itself**.
- Only copy your own voice, or the voice of somebody who said yes.
- AI voices use your graphics card while they talk, so they don't work while you're live. A download also waits until your stream is over.

### Captions that sound like you

- In **Captions**, press **Make them lively**. It listens to the clip again, which takes about half a minute:
  - Words you or your friends drag out get longer, like nooooo and whaaaat, and they shake or wave.
  - Words you cut off get written down, like "you gotta- I- be more careful", and they trip and fall over. Words that were missing get filled in.
  - Claude makes a few more words move, and teases you with a yellow note here and there.
- New moments get the long and cut off words by themselves. For clips you already have, press the button.
- Click a word to change how it moves, or press **Longer**, **Shorter** or **Cut it off**. You can also just type it, like noooo or gotta-.
- Right-click a caption for the same things, and for **Tease me here**.
- Did it miss something? Put the yellow line there and press **Write a caption**. You can type a whole sentence at once.
- **Keep them normal**, next to it, takes all of that off again and keeps it off for that clip, also when you press **Edit it in my style**. Words that were missing and got filled in stay, and so do notes you put in yourself. The blue button shows which one is on.
- To only make them stand still, but keep the long words, untick **Words you drag out or cut off shake and move** in **Look**.

### When two people talk at once

Right-click a word, or a caption on the timeline, and pick one of these:

- **Somebody talks over this**: type what the other person says and pick who it is. Their words show up at the same time as the normal captions.
- **Put this word on its own layer**: takes a word out of the normal captions and makes it a second one. Good for when the captions put two people in one sentence.

The second caption gets its own row on the timeline, called **Captions 2**. Drag it anywhere on the picture, pull a corner to make it bigger, and drag it on the timeline to change when it shows up. Click it to change the words or who says it. It gets the colors of that person's caption template, or yellow if you pick **Somebody else**.

### Replace a word everywhere

Do the captions keep getting a name wrong? Right-click the word and pick **Replace this word**. Type what it has to be and press **Replace**.

- **All my clips, and new ones too** changes it in every clip and title you have, and DungeonClips remembers it for new clips. **Only this clip** leaves the rest alone.
- Is it written in more than one way? Put commas in between, like "Jon, John".
- **Undo** puts it back in the clip that you have open. The other clips have their own Undo.
- The words it remembers are in **My style**. You can take them off there.

### Zooms

- In the **Zooms** tab, **Slow** creeps in, **Quick** goes in fast and back out, and **Jump** is there at once. They start at the yellow line.
- It can zoom in on you, on the game, or on everything.
- The orange box on the picture is what you see when it's zoomed in, with its size. Drag it to move it, pull a corner to size it, or type the numbers. It's on the raw clip too, if **Border** is on. Press play to see the zoom itself.
- On the raw clip you can put that box **anywhere**, also outside your Game and Camera boxes. Your edit shows whatever is in it. The **Any spot** button does the same.
- You can also right-click a spot on the picture and pick **Zoom in on this spot**.
- **Let Claude add zooms** puts them on the lines that need it.
- **My face fills the screen** is the hard cut to a close-up of you.

### Titles and your Twitch name

- **My Twitch name at the end** can be **Plain** or **Off**. **Title on the video** has **Off**, **First 3 seconds** and **Whole video**, and it starts off.
- Both are in the **Post** tab, right above **Download**, and in **Look**. They're for the clip you have open. **Same for all my clips**, in **Look**, does it for the whole VOD and for new clips.
- What new clips get is also on the **Import** page, under the link box.
- When your name is on the picture, **click it** to pick it. Drag it to move it, pull a corner to size it, or press Delete to take it off. **Put it back in its own place** is in **Look**. **Same for all my clips** copies the place and the size too.
- It shows for the last 3 seconds, on clips longer than 8 seconds. It stays off your captions, unless you put it there yourself.
- Do you want a moving logo there? `CLAUDE.md` says which files it needs, so your Claude can make one with you. Then **Moving logo** shows up as a third choice.

### Emotes and keyframes

- In the **Emotes** tab, press **+** to add your own pictures, GIFs and videos, or drag them in from a folder. You can drag in sounds too.
- Point at an emote to see it on the video with its size. Click it, or drag it onto the video or the timeline.
- Pull a corner to size it, or type the numbers.
- You can do all of this while the clip plays. Keep the mouse on your edit, and the emote you picked stays there see-through after its moment is over, so you can still grab it.
- **Add keyframe**, move the yellow line, then drag or size the emote. It moves between the two spots. **How it moves between keyframes** makes that gentle or bouncy.

### Emotes that match your feelings

- In **Emotes**, press **Match my emotes**. Claude reads what you say, finds the feeling, and picks the emote that goes with it. The rest of your edit stays, and **Undo** brings the old emotes back.
- Click an emote on the timeline to see why it was picked.
- **What my emotes mean** shows the feeling of every emote. Change the words if one is wrong. When you add a new emote, Claude looks at it and writes the feeling by itself.

### Cuts and transitions

- In the **Cuts** tab, **Cut out from here** takes out a piece. Pull the edges of the striped block to change it.
- **Whip**, **Flash**, **Punch in**, **Fade over**, **Slide**, **Wipe**, **Through black**, **Glitch** and **Shake** go where the yellow line is.

### Speed, colors and a cleaner voice

These are in the **Effects** tab.

- **Let Claude add effects** finds the biggest moment of the clip, and gives it slow motion, a frozen picture or a funny voice. What you put in yourself stays.
- **Speed**: slow motion, faster, or a picture that stands still for a moment. It starts at the yellow line. Pull its edges on the timeline to make it longer. Captions and sounds stay in the right place.
- **Color**: pick a look, or use the sliders. Only the video changes. Emotes and captions keep their own colors.
- **My voice**: take noise, humming, clicks and sharp S sounds away, make your voice clearer, make quiet words louder, and let the music get quieter while you talk.
- **Funny voices**: deep, high, monster, robot, phone, cave and more, for the piece that you pick on the timeline. Pull its edges to make it longer.
- **Bleep**: click a word in the captions and press **Bleep it**, or bleep all swear words with one button.

### Take a clip to Premiere

- In **Post**, **For Premiere** makes a folder with your clip as a timeline, and every sound, emote and caption next to it. In Premiere, press File, Import, and pick the .xml file.

### Caption templates

- Open **People** to give everyone their own font and color. You and a chat bot are already there, and you can add your friends.
- To teach it a voice, open **Captions** and pick the name next to a line that person says. Three lines or more works best.
- After that it finds their voice and uses their template by itself. If it gets one wrong, pick the right name and it learns from that.

- To use your own font, install it in Windows and reopen DungeonClips. Then it's in the font lists.

## The Video tab: edit normal videos

For YouTube videos and everything that isn't a clip. Your own files stay where they are and never get changed.

1. Pick a shape: **Wide** for YouTube, **Tall** for Shorts and TikTok, **Square** or **Portrait**.
2. **Add files**, or drag them in from a folder. **My clips**, **Emotes** and **Sounds** have what's in DungeonClips already.
3. Drag them onto the timeline. A track that's higher up is in front.
4. Press **Make video**.

- **Cutting**: put the line somewhere and press **S** to split. **Q** and **W** trim the start or the end to the line. **Shift+Delete** closes the gap too. **Shortcuts** at the top has all keys.
- **In the picture**: drag things, pull a corner to size them, or turn them with the round handle.
- **On the right** you find everything for what you picked: position, crop and round corners, movement, speed, color, blur, sound, a cleaner voice, and transitions.
- **Movement**: press **Point here**, move the line, and change the place or the size. It moves in between.
- **Text**: titles, and **Make captions**, which writes down what's said on the whole timeline. It knows the words that you taught it. Click a caption to change it, and **Use this look and place for all captions** to give them all the same look.
- **Transitions**: put the line near a cut and press one. There are 20.
- **Music** can go quieter while someone talks: click it, and turn that on under **Sound**.
- **Record my voice** (**R**): it counts down, plays your video, and puts your voice on the timeline right where you said it. **Space** stops it.
- **Take out the pauses** under **Sound** cuts out every moment where nobody talks. **Marks on the beat** puts small marks on every beat of a song, and what you drag sticks to them.
- Right-click something on the timeline for **Freeze at the line** and **Take the sound apart**.
- Drag the line above the timeline to make it taller.
- **Make video** goes up to 4K. It can also save only the sound, as MP3 or WAV. **For Premiere** in there makes a folder with the timeline and every file.
- Did you move a file? It says **File not found**. Click the dots on it, on the left, and press **Find the file**.
- Made it before and changed one thing? Then it only makes that part again.

## Keys

| Key | What it does |
| --- | --- |
| Space or K | Play and stop. In the Source view, it plays the stream |
| I and O | Set the start and end of the clip, or of the piece in the Source view |
| X | Cut out from here |
| S | Split at the yellow line |
| D | Duplicate |
| E | End it at the yellow line |
| Z | Zoom in |
| F | My face fills the screen |
| Q | Quote somebody from chat |
| N | Snap on or off |
| + and - | Zoom the timeline |
| Left and Right | One frame back or forward |
| Up and Down | Go to the edit before or after |
| Page Up and Page Down | Go to the moment before or after |
| / | Tell Claude what to change |
| Ctrl+K | Search all commands |
| Ctrl+C, Ctrl+X, Ctrl+V | Copy, cut and paste, also to another clip |
| Home and End | Go to the start or end |
| Delete | Take out what you picked |
| Ctrl+S | Save a version |
| Ctrl+Z | Undo |
| Ctrl+Shift+Z or Ctrl+Y | Redo |

## It learns how you edit

- DungeonClips remembers what you ask for, your rules, and what you change by hand after Claude edited a clip. It looks at your changes when you download or post the clip. If you undo something you asked for, it remembers that you didn't like it.
- **Every clip you post or download teaches it something.** Claude compares its first edit with the clip you published, and looks at what you asked for on the way. What says something about your taste becomes a lesson. The more clips show it, the more it counts, and if you start doing the opposite it goes away.
- Clips that Auto-post sends by itself don't count, because you didn't look at them.
- Claude reads all of that before it edits the next clip.
- You can see it all in **My style**. **Forget** takes one thing out, and a forgotten lesson doesn't come back.
- Do you keep notes, like in Obsidian? Pick that folder in **Settings**. DungeonClips writes what it learns in `DungeonClips, how I edit.md` there. If you write a page called `My editing style.md` in that folder, Claude reads it before every edit.

## Good to know

- Does a Twitch link say that Twitch only gives the sound? Pick the browser where you're logged in to Twitch, under **Use my Twitch login for VODs** in **Settings**. It's only used for Twitch links.
- Your recordings are only read, never changed.
- Links open in your own browser.
- Buffer holds the waiting posts, so they go out even when this PC is off. Free holds 10 waiting posts per account.
- **Take this VOD off the list** clears its clips from DungeonClips, and it tells you how much space that frees up. The ones you downloaded stay.
- If you add a VOD you already have, DungeonClips opens that one. Press **Resample** for more moments from it.
- When you close DungeonClips, everything it was still doing stops too.
- **An update never changes your settings.** To be extra safe, DungeonClips copies all of them before every new version, to `saves\before` with the number of that version.
- **Updates go in by themselves, and the window stays open.** When there is a new version, DungeonClips tries it out first. It goes in when you don't touch DungeonClips for 20 seconds, and you come back to the same spot. It takes a few seconds.
- **Update now** at the bottom does it right away. **Update waits** means that DungeonClips is still busy with something, like making a video. While your redeems are on in OBS or VTube Studio, it only updates when you press the button.
- If a new version doesn't work, the one you have just goes on. New versions come from github.com/Jelxys/DungeonClips. DungeonClips looks there every 3 hours, and not while you're live. **Updates** in Settings has a switch for that, and a button to look right now.
- **Auto-post** is in Settings and starts off. Clips with a warning are never auto-posted.
- Every save has a backup next to it, and DungeonClips uses it by itself if a file gets damaged.
- If something breaks, ask Claude to look at `saves/problems.txt`.
- If a Twitch link stops working, the downloader needs an update. Run this:

```powershell
& "$HOME\DungeonClips\engine\python.exe" -m pip install -U "yt-dlp[default]"
```

## Editing in your style

- New moments come out edited: your captions, emotes, sounds, cuts and zooms, and your Twitch name at the end.
- When a moment asks for it, Claude also uses slow motion, a frozen picture, funny voices, colors, a bleep, a voice that reads chat, and sharper emotes. **Settings** has a switch for each of them, under **What Claude may use by itself**.
- You can ask for all of it in your own words too, under the clip: "make it black and white, freeze when I look confused, and clean up my voice". That also works with the switches off.
- For moments you already have, press **Edit all in my style** over the list, or **Edit it in my style** in the **Emotes** tab. **Undo** puts a clip back.
- Give your emotes a name that says what they are. That helps Claude pick.
- **Resample** looks through the whole VOD again for anything you type. It only adds moments, so the ones you have stay.

## Hide DungeonClips from screen capture

Turn on **Hide DungeonClips from screen capture** in **Settings**, and press **Open it again**. The window closes and comes right back.

- OBS, Discord and screenshots can't see the window then. They show what's behind it. You still see it yourself.
- It has its own taskbar icon while it's hidden.
- Small windows that belong to Windows still show, like the one where you pick a file, the one where you pick a color, and the right-click menu.
- Your redeems keep working in OBS. Only the window is hidden.

## Make it yours

Pick your colors at the top of **Settings**: Misty valley, Jelx purple, Nebbi nebula, Nebula clouds, Muted blue, Royal blue or Dark. The caption colors are the dots in the **Look** tab.

All of DungeonClips is open. Open this folder in Claude Code and ask for what you want changed. `CLAUDE.md` tells Claude how everything fits together.
