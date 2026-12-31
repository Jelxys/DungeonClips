# Clip Remote for iPhone

Control OBS on your PC from your iPhone: change scenes, play music, turn effects on and off, mute sounds and start Streamer.bot actions. It works on your own Wi-Fi, with JelxClips, DungeonClips, and a Clip Line that has **Phone remote** in the Studio.

| Nebula clouds, from Nebbi | Nebbi nebula | Misty valley |
|---|---|---|
| ![](pictures/clouds.png) | ![](pictures/nebbi.png) | ![](pictures/valley.png) |

Tap the palette to pick a look. The icon on your home screen goes along with it. Without a pick, it looks like your PC.

## You may not need the app

The remote also works in Safari, without installing anything. On your PC, open **Studio**, **Phone remote**, and scan the code under **Browser** with your camera. Safari warns you one time about the certificate, because your PC made it itself. The app adds this:

- It knows the exact certificate of your PC, so there is no warning.
- It stays connected. Safari can forget your PC when you don't use it for a week.
- Small taps you can feel, and the screen stays on.

## Put the app on your iPhone

Apple only lets apps from the App Store go on an iPhone just like that. This one isn't in there, because that needs a paid Apple developer account. With a free Apple ID it works like this:

1. Download **Clip Remote.ipa** from the [releases](https://github.com/Jelxys/DungeonClips/releases/tag/clip-remote-1.0).
2. Get [Sideloadly](https://sideloadly.io/) for your PC. It's a program from somebody else, and it asks for your Apple ID, because Apple has to sign the app for you.
3. Connect your iPhone with a cable, put the file in Sideloadly, and press **Start**.
4. On your iPhone, turn on **Settings**, **Privacy & Security**, **Developer Mode**. Then go to **Settings**, **General**, **VPN & Device Management**, and trust your own Apple ID there.

With a free Apple ID, the app works for 7 days. After that, do step 3 again, and your PC still knows your phone. You can have three of these apps at a time.

## Connect your PC

1. Put your iPhone on the same Wi-Fi as your PC.
2. On your PC, open **Studio**, click **Phone remote** and turn it on. Tick what your phone may do.
3. Click **App** there, and scan the code with Clip Remote. Tap **Allow** when it asks about your local network.

## Good to know

- It's tested in Apple's pretend iPhone, with iOS 18 and iOS 26, and not on a real one yet. Does something go wrong on yours? Tell Jelxys.
- Nothing leaves your home network. The app only talks to your PC, and only when the certificate is the one from your code.
- It can't start or stop your stream.
- The idea and the calls come from Stream Remote, the Android app of [The DM](https://www.twitch.tv/the_dungeon_master_). The clouds and the cat are from [Nebbi](https://github.com/Nebbi086/clip-line).

## For developers

`project.yml` makes the project with [XcodeGen](https://github.com/yonaskolb/XcodeGen), and `.github/workflows/iphone.yml` builds and tests it on a Mac of GitHub. The remote itself is `parts/remote.html`, and your PC sends it. So a new version on your PC is a new version on your phone. `test/pc.py` is a pretend PC for the test.
