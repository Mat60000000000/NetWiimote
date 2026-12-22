<p align="center"><img src="docs/logo.png" width="128" alt="NetWiimote logo"></p>

# NetWiimote

**Play Wii U games together, remotely, with real Wiimotes.**

One player (the **host**) runs the game on a modified version of the Cemu emulator. Friends play from home,
each with their own Wiimote on their own PC: to the game, every Wiimote is in the host's living room
(like Dolphin netplay, for the Wii U). The launcher is in French for now.

> **Beta.** Tested with up to **3 players**. Windows 10 / 11 (64-bit) only.

![Host page: two friends, Alex and Sam, connected (demo data)](docs/captures/page_hote.png)

## What it does
- **Xbox controller** (360, One or Series, USB or Bluetooth): it can take the GamePad, for a friend or for the host,
  with nothing to set up in Cemu (buttons, sticks, triggers). It has no gyroscope, so aiming by moving the controller
  does not work with it. A Steam Controller, if you have one, still comes first. **Rumble** (new): the Xbox controller
  rumbles when the game asks for it, for a friend or for the host. The « Rumble » slider of the GamePad's DSU controller
  is now at 100 % by default for new profiles; you can lower it in Cemu (a setting you already made, even 0, is kept).
- **Touch the GamePad screen**: the friend holding the GamePad clicks or drags in their GamePad video window.
- **Clean screen** (the friend's TV and GamePad video windows): **F3** hides everything over the picture (buttons,
  stats) and the whole picture becomes the GamePad touch screen, corners included; **F3** brings the buttons back.
  **Esc** minimizes the window to the taskbar (it never closes it), **F11** toggles full screen, **Alt+F4** closes it.
- **Move a player**: the host drags a Wiimote to another player number (or swaps it with another player), during the
  game, without changing Cemu's controller settings or restarting it. The Wiimote changes place in 2 to 4 seconds.
  The host can also move **their own** Wiimote (plugged into their PC, read directly by Cemu) or another controller
  plugged into Cemu: Cemu does the swap for the current game only, without changing its saved controller settings
  (the next time Cemu starts, everything is as before). The same goes for a friend with an old launcher. The LED of
  the host's Wiimote follows its place (Wiimote 2: LED 2).

## What you need
- A **Wiimote**. Recommended: a **Wiimote Plus** (MotionPlus inside) or a Wiimote with the MotionPlus accessory;
  some games (e.g. Nintendo Land) need MotionPlus. Optional: Nunchuk.
- A **Dolphin Bar** (in **mode 4**) or the PC's **Bluetooth**. A Dolphin Bar or sensor bar to point at the screen.
- The host needs **their own Wii U games and keys** in Cemu. **NetWiimote provides no games, no keys and no
  console files.**
- Not in the same home? A **private network** between host and friends (for example **WireGuard**), set up beforehand.
- Not sure about your hardware? The launcher has a **hardware guide** (« Guide du matériel ») and a
  « Mon matériel » page where you tick what you own; it then tells you what is missing.

![Hardware guide (in French)](docs/captures/guide_du_materiel.png)

## Install
One installer for everyone: `NetWiimote_Setup.exe` (from **Releases**). Choose your role on first launch.

**Windows shows a blue SmartScreen screen.** This is expected: the installer is not signed with a (paid)
code-signing certificate, so Windows shows **Unknown publisher**. NetWiimote's code is public and the installer is
rebuilt from this repository. Click **More info** (« Informations complémentaires »), then **Run anyway**
(« Exécuter quand même »). Before running it, compare the downloaded file's **SHA-256** with the one on the
**Release** page (command below); if it differs, do not run it. A browser may rename a second download
`NetWiimote_Setup (1).exe`: it is the same installer.

![SmartScreen: « Windows a protégé votre ordinateur » with the « Informations complémentaires » link](docs/smartscreen_1.png)
![SmartScreen after the click: « Éditeur inconnu », « Exécuter quand même » and « Ne pas exécuter »](docs/smartscreen_2.png)

- **Host:** choose « Je suis l'hôte » and follow the guide. If Windows asks to allow NetWiimote through the
  **firewall**, accept (or use « Configurer le pare-feu », tab « Avancé »). **Once, by hand in Cemu** (the launcher
  does not do it): click « Installer les profils manette NetWiimote » (tab « Avancé »), then in Cemu, Options >
  input settings, for each friend's place (Controller 2, 3…) pick the profile « NetWiimote pont N » (N = that
  place's bridge number) and click « Charger » (load). **Once, so friends hear the game:** in Cemu, Options >
  General settings, tab Audio, TV part: set Device to « NetWiimote (diffusion TV + ce PC) » (not « Primary Sound
  Driver »); you still hear the game on your PC. The host's own Wiimote is set up directly in Cemu, as usual,
  not through the launcher; the « Chercher les Wiimotes » button (tab « Ma partie ») only checks that
  this PC sees your Dolphin Bar or Wiimote, without connecting or changing anything. Give friends your address, the session code and their bridge number. The
  launcher then shows who is where and can swap players (« Changer de numéro ») or hand over the GamePad (« Donner le
  GamePad »). *(Beta: the host can offer each friend the first free bridge automatically.)*
- **Friend:** choose « Je rejoins un ami », enter the host address, your nickname and the session code, set
  « Premier numéro de pont » (tab « Ma partie ») to the number the host gave you, connect your Wiimote, click
  « Tester ma connexion et mon PC », then « Rejoindre ».

![Friend test « Tester ma connexion et mon PC » (demo data)](docs/captures/test_ami.png)

## Play remotely: link the PCs with a VPN

NetWiimote has **no server**: the host's and friends' PCs talk to each other directly. So they must be on the
**same private network**:
- **in the same home** (same router, same Wi-Fi): nothing else to do;
- **remotely**: a free **VPN** links the PCs as if they were in the same home. NetWiimote works with **Tailscale**
  (the easiest for beginners), **WireGuard** and **ZeroTier**. Tailscale is recognized on its own; for WireGuard and
  ZeroTier, the VPN network must use private addresses (starting with **10.**, **172.16.** to **172.31.**, or
  **192.168.**).

1. Install **the same VPN** on the host's PC and on each friend's PC.
2. Put all PCs in **the same virtual network**. Tailscale: everyone signs in with their account, then the host
   invites friends to their Tailscale network (or shares their PC with them). ZeroTier: everyone joins the same
   network ID, then the host accepts each PC on the network's page; pick an address range in 10., 172. or
   192.168. of size /24 or /16 (not wider). WireGuard: one configuration file per PC; the PC that receives the connections must be
   reachable from the Internet.
3. Connect the VPN **before** opening NetWiimote, then note **the host PC's VPN address** (shown by the VPN; with
   Tailscale it starts with **100.**; it is not your router's address).
4. Each friend types that address in « Adresse de l'hôte » (host address), with the **session code** from the host.
5. If a friend cannot connect: on the host, tab « Avancé », click « Configurer le pare-feu » (VPN connected), then
   the friend tries again.

> VPNs are **third-party tools**: they have their own terms of use, and NetWiimote does not control them. The
> delay (latency) depends on everyone's Internet connection and on the distance between the PCs.

## Windows or antivirus warning
NetWiimote is new and not code-signed. On **SmartScreen**, click **More info**, then **Run anyway** (when the PC is
offline, the French button may be oddly translated as « Course »). Some antivirus programs may wrongly flag a new
unsigned program. Check the file against the **SHA-256** shown on the Release page:

```
Get-FileHash .\NetWiimote_Setup.exe -Algorithm SHA256
```

## Updates
Friends update in one click when the host has a newer version; settings and the previous version are kept.
*Coming soon:* **signed updates** (the launcher checks the author's signature before installing).

## Uninstall
**Windows Settings → Apps → Installed apps → NetWiimote → Uninstall.** If NetWiimote is still open, the uninstaller
offers to close it. It removes `%LOCALAPPDATA%\NetWiimote` (launcher, embedded Python, Cemu NetWiimote, sc2dsu,
ffmpeg, MediaMTX), the desktop and Start menu shortcuts, the Windows startup entry, the Discord invite link, the PATH
entries, NetWiimote's firewall rules (Windows asks for permission: answer Yes) and the update temp files. At the end
it asks « Supprimer aussi mes réglages NetWiimote (profil, journaux, configuration) ? » (also delete my settings?):
**No** (default) keeps the `config` folder; **Yes** deletes it and the 4 controller profiles « NetWiimote pont 0..3 »
added to Cemu (those 4 files only). **Never touched:** your Cemu data (`%APPDATA%\Cemu`: keys, games, saves, your
own controller profiles) and the `controllerProfiles_sauvegarde_NetWiimote_<date>` backup folders.
**Check that nothing is left:** download `installateur/ce_qui_reste.ps1` from this repository and run
`powershell -NoProfile -ExecutionPolicy Bypass -File ce_qui_reste.ps1`. It changes nothing and prints « propre »
(clean) or the list of what is left.

## Discord invites (beta)
Off by default. Host: tick **"Invitations Discord (bêta)"**; friend: tick **"Accepter les invitations Discord (bêta)"**
(Advanced tab). The Discord app must be open on both PCs. To invite: open the chat with your friend, click **+** then
**Invite to join NetWiimote**. Your session code is never shown in your Discord status (the invite holds a one-time
token, valid 10 minutes).

## Limits
Beta, tested up to 3 players; not tested with 4 players or more. Wiimote rumble is in beta and has not been tested
remotely yet. Windows only, private network needed for remote play.
Steam Controller 2 rumble: for the host, a Steam Controller 2 plugged directly into the Cemu PC rumbles if you pick it
as « SDLController » (tick « Use Motion » and « Rumble »). Steam Controller rumble also works for friends: the « Rumble »
slider of the DSU controller is now at 100 % by default for new profiles, and you can lower it in Cemu (a setting you
already made, even 0, is kept). The host launcher's « Vibrations » box does not turn this rumble off: it only applies
to Wiimotes.
Start with Windows (beta): tick « Lancer NetWiimote au démarrage de Windows » (tab « Avancé »); only the launcher
opens, not Cemu, a game or your Wiimotes.

- **Not yet tested with real hardware**: moving a **friend's** Wiimote during a real game (in simulation the place
  changes correctly, never twice).

*Coming soon:* recenter with the **Share** button, check for updates at startup.

## Known issues
These are problems we have already met and what worked for us. It may not work every time.

- **Wiimote cuts out mid-game.** It stops suddenly, and if you turn it back on it cuts out again.
  Tip: unplug and replug the Dolphin Bar (it worked for us; the cause is not found yet).
- **One D-pad direction stops responding.** Tip 1: turn the Wiimote off and on again (it worked for us).
  Tip 2: if nothing changes, open Cemu (Options → Input settings), pick the player's slot and check that the field of
  that direction is not empty; set the button again if it is (it worked for us). Change nothing else: leave
  Extensions on Auto, it detects MotionPlus and Nunchuk by itself.
- **Choppy picture in 4K for remote play.** The picture freezes now and then at 2160p.
  Tip: in « Ma qualité TV » (my TV quality), pick 1440p or 1080p (in tests: no stutter at 1080p or 1440p).
- **First load of a game is very long.** The game takes a long time to start; Cemu's log may say
  « Cached Vulkan pipeline corrupted ». Tip: wait: Cemu rebuilds its cache, then it is normal.
- **Aim or sword is off.** The gyroscope drifts: what you aim at is no longer in front of the Wiimote.
  Tip: hold the Minus button for 1 second to recenter (it worked in our tests).
- **Cursor disappears or stays stuck in a corner.** It happens after the infrared is lost, for example a hand in
  front of the Dolphin Bar. Tip: hold Minus for 1 second, the cursor comes back to the center (it worked in our tests).

If it does not help: run the test, click « Copier le rapport » (copy report) and send it to the host or on Discord
(before posting it publicly, tick « Masquer les IP », « Masquer les MAC » or « Masquer mon pseudo »: see « Help » below).

## Help
In the launcher, run the test, click **« Copier le rapport »** (copy report) and send it to the host or on Discord.
Your **Windows account name** is always hidden in file paths (`C:\Users\xxx\...`). Next to « Copier le rapport »,
three boxes (beta, off by default): **« Masquer les IP »** (IP addresses and PC name), **« Masquer les MAC »** (MAC
addresses) and **« Masquer mon pseudo »** (your nickname). Tick the ones you want before posting it anywhere public.

## License and credits
NetWiimote: **Mozilla Public License 2.0** (`LICENSE`). Third-party software and licenses: **`LICENCES_TIERCES.txt`**.
Modified Cemu (MPL 2.0) source: https://github.com/Mat60000000000/Cemu (branch `motionplus-netwiimote`);
changed files listed in `cemu\SOURCE.txt`. Not affiliated with Nintendo or the Cemu team; Wii, Wii U, Wiimote and
MotionPlus are Nintendo trademarks. Steam, Steam Deck, Steam Controller, DualShock, DualSense, Switch Pro
Controller and Xbox are trademarks of their respective owners.

## Links
Made by **Mat60** — Discord https://discord.gg/tudcxznUbJ · YouTube https://www.youtube.com/@Mat60000 ·
Twitch https://www.twitch.tv/mat6000000000 · TikTok https://www.tiktok.com/@mat60000 ·
Kick https://kick.com/mat60000000000 · X https://x.com/Mat6000000000
