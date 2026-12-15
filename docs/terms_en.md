# NetWiimote Terms of Use

*Last updated: December 15, 2026*

## What NetWiimote is

NetWiimote is free software for Windows. It lets several people play Wii U games together remotely, with real
Wiimotes (or other controllers), in a modified version of the Cemu emulator.

- One player, the **host**, runs the game in « Cemu NetWiimote » on their PC.
- **Friends** send their controllers to the host and watch the game's picture and sound streamed by the host.
- The PCs talk to each other directly, on a local network or a private network (VPN, for example WireGuard).
  NetWiimote does not use any central server.

## What NetWiimote does not provide

- **No games, no keys, no console files.** NetWiimote does not contain or download Wii U games, encryption keys
  (`keys.txt`), firmware or Nintendo files. You must use your own games and files, obtained legally.
- NetWiimote is **not** a product of Nintendo, the Cemu team or Discord, and is not endorsed by them. « Wii U »,
  « Wiimote » and « Nintendo » are trademarks of Nintendo; « Discord » is a trademark of Discord.

## Beta software, provided "as is"

- NetWiimote is in **beta**: it may contain bugs, crash, disconnect or not work with some games or controllers.
- It is provided **"as is", without any warranty**, including of working or of fitness for a particular purpose.
  Keep your own backups (for example your game saves in Cemu).
- It has been tested with up to 3 players.

## License

- NetWiimote's code (launcher and installer) is released under the **Mozilla Public License 2.0 (MPL 2.0)**:
  https://www.mozilla.org/MPL/2.0/
- NetWiimote uses or installs software by other authors (Cemu, Python, pywebview, hidapi, sc2dsu, ffmpeg, MediaMTX,
  Inno Setup…). Each keeps its own license: see `LICENCES_TIERCES.txt`.

## Your responsibility

- **Your games and files**: you are responsible for the games, keys and saves you use with Cemu NetWiimote.
- **Who you play with**: the session code (6 digits) and Discord invites let someone join your game and see and hear
  the streamed game. Only give them to people you want to play with. The host can kick or ban a player and change the
  code at any time.
- **Your network**: the launcher can offer to create Windows Firewall rules (with your permission). They only open
  NetWiimote's ports to the private networks you choose (local network, VPN).
- **Discord** (optional): if you turn on Discord invites, you also use the Discord app, under Discord's own terms and
  privacy policy.

## Personal data

See the **Privacy Policy** (`privacy_en.md`). In short: NetWiimote has no server, no account, no ads and no
telemetry; no data is sent to the project or sold.

## Uninstall

Windows Settings → Apps → NetWiimote → Uninstall. The uninstaller asks whether to also delete your settings. Your
Cemu data (`%APPDATA%\Cemu`) is never touched. Details in the README.

## Changes

These terms may change with new versions of NetWiimote. The last update date is shown at the top.

## Contact

- Discord: https://discord.gg/9UeS8X3ucY
- GitHub (Issues): https://github.com/Mat60000000000/NetWiimote/issues
