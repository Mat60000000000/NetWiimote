# NetWiimote Privacy Policy

*Last updated: December 15, 2026*

## Summary

- NetWiimote **has no server**: no account, no sign-up, no ads, **no telemetry**, no usage statistics, no automatic
  crash reports.
- **No data is sent to NetWiimote's author or sold** to anyone.
- Data only travels **between the PCs of the players in the same game** (on your local network or VPN), and, if you
  turn on Discord invites (beta, off by default), **through the Discord app**.
- Your settings, profile and logs stay **on your PC**, in NetWiimote's `config` folder.

## 1. What is exchanged between the players of a game

The PCs talk directly (local network or private VPN-type network; the firewall rules NetWiimote creates only accept
private networks). The friend connects to the host; the host relays some information to the other friends in the
same game.

| Data | From → to | Purpose |
|---|---|---|
| Your **IP address** (local or VPN) | friend ↔ host | needed to connect |
| **Session code** (6 digits) or **Discord invite token** | friend → host | prove you were invited |
| **Nickname** | friend → host → other players | show who holds which controller |
| **Profile** (beta): color, symbol, photo and images marked « Partagée » (shared) | friend → host → other players | shown in the game's launchers |
| **Controller state** (buttons, motion, Wiimote IR camera, DSU controller) | friend → host | playing |
| Console commands (LEDs, rumble) | host → friend | playing |
| **Game picture and sound** (Cemu NetWiimote windows only, game sound only) | host → friends | seeing and hearing the game |
| Launcher version, launcher **update** | host → friend | stay on the same version (signed update) |
| **Connection test** (test data, speed measurement) | host ↔ friend | « Tester ma connexion » button |

Ports: TCP 26792 (roles channel, profiles, updates, test), UDP 26790 (Wiimotes), UDP 26770 (DSU controller),
TCP 26793 and UDP 26794 (picture and sound stream).

Good to know:
- Your profile photo, if you set one, is sent to the host and shown to the other players. Your symbol images are
  « Privée » (private) by default: only those you mark « Partagée » (shared) leave your PC.
- Other players' profiles are kept **in memory** only, during the game (forgotten after 60 s without news from a
  player, or when the launcher closes).
- NetWiimote only captures Cemu NetWiimote's windows and the sound Cemu NetWiimote sends it: not your desktop, not
  your microphone, not other programs.
- The picture and sound stream is encrypted (WebRTC). The other exchanges (roles channel, Wiimotes, DSU controller)
  are not encrypted by NetWiimote: they stay on your local network or inside your VPN.

## 2. Discord (optional, beta)

Off by default. It requires ticking « Invitations Discord (bêta) » (host) or « Accepter les invitations Discord
(bêta) » (friend), with the Discord app open. The launcher talks to the Discord app **on your PC** (local connection,
no password and no access to your account); Discord then relays.

- **Host**: the launcher shows an « En partie » (in game), « N sur 5 » status with a join button. This status holds an
  **invite secret**: the **host's address** (local or VPN address), the port and a single-use **token** valid for
  10 minutes. The **session code is never sent to Discord**. This status goes through Discord's servers and is visible
  to people who can see your Discord status; the secret is given to the person you invite.
- **Friend**: the launcher only listens for invites. It publishes **no status**. When you accept an invite, it
  connects to the host with the token.
- The secret and token are never written to a file, not even in part.
- Your use of Discord is covered by Discord's privacy policy.

## 3. Connections to other sites

NetWiimote does not contact any server run by its author. The only Internet connections are:
- **The installer** (at install time, only for the tools you choose to download): sc2dsu, ffmpeg and MediaMTX from
  **GitHub** (github.com). Each file is checked against its SHA-256 hash.
- **Links** on the « À propos » (About) page (credits, social networks): opened in your browser, only when you click.
- **Install without the setup** (from source code): `INSTALLER_ET_JOUER.bat` and the launcher may use winget
  (Python, sc2dsu) and pip (hidapi module, from PyPI) if they are missing. The normal install (setup) already includes
  Python and its modules.
- **Cemu NetWiimote** keeps Cemu's own online features, set in Cemu (shared with official Cemu): update check if
  enabled in Cemu, graphic packs downloaded on request, online play if you set it up yourself.
- **Third-party software** installed alongside (sc2dsu, ffmpeg, MediaMTX) and Windows components (WebView2, used to
  display the launcher) follow their own rules.

## 4. What is stored on your PC

In the install folder (`%LOCALAPPDATA%\NetWiimote`), **`config`** subfolder:
- your settings (role, host address, nickname, session code, controllers, stream quality, ticked options);
- on the host: the session code, names given to players, the banned list (IP address and nickname, until
  « Readmettre » or « Nouveau code »), the networks allowed in the firewall;
- your **profile** (beta): color, symbol, photo (128 × 128) and your images;
- **logs** (`config\journaux`): technical messages from the launcher, the Wiimote bridges and the DSU agent, to
  understand a problem. In beta mode (on by default), the host's log also records, for each friend who connects, their
  **IP address**, **nickname** and whether they joined with a **code** or a **token** (no character of the code or
  token is written); the friend's log records the Wiimotes sent and the places. Each log is limited to about 1 MB,
  plus a copy from the previous launch.
- an update history (`mise_a_jour.txt`).

Elsewhere:
- **Windows registry** (your account only): start with Windows (if you tick it), the
  `discord-1579251571752050708://` link for Discord invites (if you tick it), folders added to PATH by the installer.
- **Windows Firewall**: « NetWiimote » rules (if you click « Configurer le pare-feu »).
- **Cemu** (`%APPDATA%\Cemu`): 4 controller profiles « NetWiimote pont 0 » to « NetWiimote pont 3 », the controller
  and sound output choices, and a backup copy of your controller profiles made on first launch.

**The test report** (« Copier le rapport ») is only copied to your clipboard: it is not sent anywhere. You decide
where to paste it. Checkboxes let you hide your IP and MAC addresses and nickname in it; your Windows account name is
always hidden.

## 5. How long

Everything stays on your PC until you delete it. Logs replace themselves (limited size, only the previous launch is
kept). Invite tokens expire after 10 minutes if unused.

## 6. Deleting your data

- **Uninstall**: Windows Settings → Apps → NetWiimote → Uninstall. At the end, answer **Yes** to « Supprimer aussi mes
  réglages NetWiimote (profil, journaux, configuration) ? » (also delete my settings?): the `config` folder and the
  4 « NetWiimote pont » Cemu profiles are deleted. Firewall rules, registry entries and temporary files are removed.
- **Without uninstalling**: close the launcher and delete the `config` folder (or only `config\journaux`).
- Your Cemu data (games, keys, saves) is never deleted by NetWiimote.
- Information already received by other players during a game stays on their PC only for the game, except what their
  launcher keeps in its own logs and settings (see section 4).
- To check that nothing is left: `ce_qui_reste.ps1` (see the README).

## 7. Changes

This policy may change with new versions of NetWiimote. The last update date is shown at the top.

## Contact

- Discord: https://discord.gg/9UeS8X3ucY
- GitHub (Issues): https://github.com/Mat60000000000/NetWiimote/issues
