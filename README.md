<p align="center"><img src="docs/logo.png" width="128" alt="Logo NetWiimote"></p>

# NetWiimote

**Jouer à plusieurs, à distance, à des jeux Wii U, avec de vraies Wiimotes.**

Un joueur (l'**hôte**) fait tourner le jeu sur son PC avec une version modifiée de l'émulateur Cemu.
Ses amis jouent depuis chez eux avec leur propre Wiimote, branchée sur leur propre PC : pour le jeu,
c'est comme si toutes les Wiimotes étaient dans le salon de l'hôte. C'est l'idée du « netplay » de Dolphin,
mais pour la Wii U.

![Page de l'hôte : deux amis, Alex et Sam, connectés (données de démonstration)](docs/captures/page_hote.png)

> **Bêta.** NetWiimote est jeune : il a été testé jusqu'à **3 joueurs**. Des choses peuvent encore mal marcher.

---

## Ce que ça fait

- Chaque ami utilise **sa vraie Wiimote** chez lui : boutons, secouements, inclinaison.
- **MotionPlus** (gyroscope) : avec une Wiimote Plus ou l'accessoire MotionPlus, avec ou sans Nunchuk.
- **Nunchuk** : stick et boutons C / Z.
- **Pointeur** (viser l'écran) : avec une Dolphin Bar ou une barre de capteur.
- **Vibrations** (bêta, pas encore testé à distance) : la Wiimote de l'ami vibre quand le jeu le demande (case « Vibrations » de l'hôte,
  onglet Avancé).
- **GamePad Wii U** : un joueur peut le remplacer par une manette avec gyroscope (Switch Pro, DualShock 4,
  DualSense, Steam Controller…). Pour la recentrer, tiens le bouton Moins une seconde.
- **Manette Xbox** (360, One ou Series, en USB ou en Bluetooth) : elle peut tenir le GamePad, chez un ami ou chez
  l'hôte, sans rien régler dans Cemu (boutons, sticks, gâchettes). Elle n'a pas de gyroscope : viser en bougeant la
  manette ne marche pas avec elle. Une Steam Controller, si tu en as une, reste prioritaire. **Vibration** (nouveau) :
  la manette Xbox vibre quand le jeu le demande, chez un ami comme chez l'hôte. Le curseur « Rumble » de la manette DSU
  du GamePad est maintenant à 100 % par défaut pour les nouveaux profils ; tu peux le baisser dans Cemu (un réglage déjà
  fait, même à 0, est gardé).
- **Toucher l'écran du GamePad** : l'ami qui tient le GamePad clique ou glisse dans sa fenêtre vidéo du GamePad.
- **Écran propre** (fenêtres vidéo de l'ami, TV et GamePad) : **F3** cache tout ce qui est par-dessus l'image
  (boutons, stats) et toute l'image devient l'écran tactile du GamePad, coins compris ; **F3** ramène les boutons.
  **Échap** réduit la fenêtre dans la barre des tâches (sans la fermer), **F11** passe en plein écran, **Alt+F4** ferme.
- **Déplacer un joueur** : l'hôte fait glisser une Wiimote vers un autre numéro de joueur (ou l'échange avec un
  autre joueur), en pleine partie, sans toucher aux réglages des manettes de Cemu ni le redémarrer. La Wiimote
  change de place en 2 à 4 secondes. L'hôte peut aussi déplacer **sa** Wiimote (branchée sur son PC, lue
  directement par Cemu) ou une autre manette branchée dans Cemu : c'est Cemu qui fait l'échange, pour la partie en
  cours seulement, sans changer ses réglages des manettes enregistrés (au prochain lancement de Cemu, tout est comme
  avant). Même chose pour un ami avec un ancien lanceur. Le voyant de la Wiimote de l'hôte suit sa place
  (Wiimote 2 : voyant 2).
- Un **lanceur** simple, pour l'hôte et pour les amis, avec un test qui dit ce qui manque.
- **Démarrage avec Windows** (bêta) : case **« Lancer NetWiimote au démarrage de Windows »** (onglet **Avancé**).
  Le lanceur s'ouvre seulement : il ne lance ni Cemu, ni une partie, ni tes Wiimotes.

![Page d'un ami connecté à l'hôte (données de démonstration)](docs/captures/page_ami.png)

---

## Ce qu'il te faut

**Tout le monde**
- Un PC sous **Windows 10 ou 11** (64 bits). NetWiimote ne marche que sous Windows.
- Une **Wiimote**. Conseillé : une **Wiimote Plus** (« Wii MotionPlus INSIDE »), ou une Wiimote avec
  l'accessoire MotionPlus. Sans MotionPlus, certains jeux (comme Nintendo Land) ne sont pas jouables.
- Pour la connecter au PC : une **Dolphin Bar** (en **mode 4**), ou le **Bluetooth** du PC.
- Pour viser l'écran : une Dolphin Bar ou une barre de capteur.
- Facultatif : un Nunchuk.

**L'hôte, en plus**
- **Ses propres jeux Wii U et ses propres clés**, déjà installés dans Cemu.
  **NetWiimote ne fournit ni jeux, ni clés, ni fichiers de console.**
- Le Cemu modifié de NetWiimote utilise les mêmes jeux et les mêmes sauvegardes que ton Cemu habituel.

**Si vos PC ne sont pas dans la même maison**
- Un **réseau privé** entre l'hôte et les amis, par exemple **WireGuard**. NetWiimote ne crée pas ce réseau
  lui-même : il faut le mettre en place avant. Dans la même maison (même box), rien de plus n'est nécessaire.

**Pas sûr de ton matériel ?** Le lanceur a un **Guide du matériel** (ce qu'il te faut, et pourquoi)
et une page **« Mon matériel »** où tu coches ce que tu as ; le lanceur te dit alors ce qu'il te manque.

![Guide du matériel](docs/captures/guide_du_materiel.png)

![Page « Mon matériel »](docs/captures/mon_materiel.png)

---

## Installation

Il n'y a **qu'un seul installateur** pour l'hôte et pour les amis : `NetWiimote_Setup.exe`.
Tu choisis ton rôle au premier lancement.

### Windows affiche un écran bleu SmartScreen
Au lancement du setup, Windows peut afficher « Windows a protégé votre ordinateur ». C'est normal : l'installateur
n'est pas signé avec un certificat de signature de code (payant), donc Windows indique **« Éditeur inconnu »**.
Le code de NetWiimote est public et l'installateur est reconstruit à partir de ce dépôt.
1. Clique sur **« Informations complémentaires »**.
2. Puis sur **« Exécuter quand même »**.

![SmartScreen : « Windows a protégé votre ordinateur », lien « Informations complémentaires »](docs/smartscreen_1.png)
![SmartScreen après le clic : « Éditeur inconnu », boutons « Exécuter quand même » et « Ne pas exécuter »](docs/smartscreen_2.png)

Avant de lancer le fichier, compare son **SHA-256** avec celui indiqué sur la page de la **Release** (commande plus
bas, partie « Windows ou l'antivirus affiche un avertissement »). S'il est différent, ne lance pas le fichier.
Si ton navigateur a renommé le fichier (par exemple `NetWiimote_Setup (1).exe` après un deuxième téléchargement),
c'est le même installateur.

### Si tu es l'hôte
1. Télécharge `NetWiimote_Setup.exe` depuis la page **Releases**, puis lance-le.
2. Le setup propose d'ajouter des outils facultatifs (pour la Steam Controller et pour la diffusion d'image).
   Si tu ne sais pas, laisse le choix proposé.
3. Ouvre **NetWiimote** et choisis **« Je suis l'hôte »**. Le guide teste ton PC et te dit ce qui manque.
4. Windows peut demander d'autoriser NetWiimote dans le **pare-feu** : accepte. Sinon, utilise le bouton
   **« Configurer le pare-feu »** du lanceur (onglet **Avancé**).
5. **Une seule fois, pour les manettes des amis** : dans le lanceur, onglet **Avancé**, clique sur
   **« Installer les profils manette NetWiimote »**. Puis ouvre **Cemu NetWiimote** sans jeu, et
   **Options → Réglages des manettes**. Pour chaque place d'ami (**Controller 2**, **Controller 3**…), choisis le
   profil **« NetWiimote pont N »** (N = numéro de pont de cette place) et clique sur **« Charger »**.
   Cemu enregistre en fermant la fenêtre.
   **Ta propre Wiimote** (celle de l'hôte) se règle directement dans Cemu, comme d'habitude : elle ne passe pas
   par le lanceur.
6. **Une seule fois, pour que tes amis entendent le jeu** : dans **Cemu NetWiimote**, **Options → Paramètres
   généraux**, onglet **Audio**, partie **TV** : choisis **Device = « NetWiimote (diffusion TV + ce PC) »**
   (et pas « Primary Sound Driver »). Tu entends toujours le jeu sur ton PC.
7. Donne à tes amis **l'adresse** de ton PC, le **code de session** affiché par le lanceur, et le **numéro de pont**
   de leur place.
8. Lance ton jeu. Ensuite, le lanceur montre qui est à quelle place. Tu peux échanger deux joueurs
   (**« Changer de numéro »**) ou **« Donner le GamePad »** sans rouvrir les réglages de Cemu.
   *(Bêta : l'hôte peut aussi proposer tout seul à chaque ami le premier pont libre.)*
   Ta propre Wiimote se règle dans Cemu ; le bouton **« Chercher les Wiimotes »** (onglet **Ma partie**) vérifie
   seulement que ce PC voit ta Dolphin Bar ou ta Wiimote, sans rien connecter ni modifier.

![Premier lancement : choix du rôle, « Je suis l'hôte » ou « Je rejoins un ami »](docs/captures/choix_du_role.png)

### Si tu es un ami
1. Télécharge `NetWiimote_Setup.exe` depuis la page **Releases**, puis lance-le.
2. Ouvre **NetWiimote** et choisis **« Je rejoins un ami »**.
3. Tape l'**adresse de l'hôte**, ton **pseudo** et le **code de session** que l'hôte t'a donnés.
4. Dans **« Premier numéro de pont »** (onglet **Ma partie**, partie **Wiimotes**), mets le numéro que l'hôte t'a donné.
5. Branche ta Dolphin Bar (mode 4) ou connecte ta Wiimote en Bluetooth.
6. Clique sur **« Tester ma connexion et mon PC »**, puis sur **« Rejoindre »**.

![Résultat du test « Tester ma connexion et mon PC » (données de démonstration)](docs/captures/test_ami.png)

---

## Jouer à distance : relier les PC avec un VPN

NetWiimote n'a **aucun serveur** : les PC de l'hôte et des amis se parlent directement. Ils doivent donc être sur
le **même réseau privé** :
- **dans la même maison** (même box, même Wi-Fi) : rien de plus à faire ;
- **à distance** : un **VPN** gratuit relie les PC comme s'ils étaient dans la même maison. NetWiimote fonctionne
  avec **Tailscale** (le plus simple pour débuter), **WireGuard** et **ZeroTier**. Tailscale est reconnu tout seul ;
  pour WireGuard et ZeroTier, le réseau du VPN doit utiliser des adresses privées (qui commencent par **10.**,
  **172.16.** à **172.31.**, ou **192.168.**).

1. Installe **le même VPN** sur le PC de l'hôte et sur celui de chaque ami.
2. Mets tous les PC dans **le même réseau virtuel**. Tailscale : chacun se connecte avec son compte, puis l'hôte
   invite ses amis dans son réseau Tailscale (ou partage son PC avec eux). ZeroTier : chacun rejoint le même
   identifiant de réseau, puis l'hôte accepte chaque PC dans la page du réseau ; choisis une plage d'adresses en
   10., 172. ou 192.168. de taille /24 ou /16 (pas plus large). WireGuard : un fichier de configuration par PC ; le PC qui reçoit les
   connexions doit être joignable depuis Internet.
3. Connecte le VPN **avant** d'ouvrir NetWiimote, puis relève **l'adresse VPN du PC de l'hôte** (affichée par le
   VPN ; avec Tailscale, elle commence par **100.** ; ce n'est pas l'adresse de la box).
4. Chaque ami tape cette adresse dans **« Adresse de l'hôte »**, avec le **code de session** donné par l'hôte.
5. Si un ami n'arrive pas à se connecter : côté hôte, onglet **Avancé**, clique sur **« Configurer le pare-feu »**
   (VPN connecté), puis l'ami réessaie.

> Les VPN sont des **outils tiers** : ils ont leurs propres conditions d'utilisation, et NetWiimote ne les contrôle
> pas. Le délai (latence) dépend de la connexion Internet de chacun et de la distance entre les PC.

## Windows ou l'antivirus affiche un avertissement : c'est normal

NetWiimote est un **nouveau programme, sans signature payante de Microsoft**. Windows le montre donc comme
« inconnu » la première fois.

- **SmartScreen** (« Windows a protégé votre ordinateur ») : clique sur **« Informations complémentaires »**,
  puis sur **« Exécuter quand même »**.
  Si ton PC n'est pas connecté à Internet à ce moment-là, Windows peut afficher une traduction bizarre :
  le bouton peut s'appeler **« Course »**. C'est le même bouton.
- **Antivirus** : certains peuvent signaler à tort un nouveau programme non signé.

Les deux écrans sont montrés plus haut, dans « Windows affiche un écran bleu SmartScreen ».

**Pour vérifier que ton fichier est bien l'original** : la page de la Release indique son **SHA-256**
(une sorte d'empreinte digitale du fichier). Dans le dossier du fichier, tape dans PowerShell :

```
Get-FileHash .\NetWiimote_Setup.exe -Algorithm SHA256
```

Le résultat doit être **exactement** celui de la page de la Release. Sinon, ne lance pas le fichier.

---

## Mises à jour

Quand l'hôte a une version plus récente, le lanceur de l'ami propose **« Mettre à jour »** en un clic.
Tes réglages sont gardés, et l'ancienne version est conservée au cas où la nouvelle ne démarre pas.

*À venir :* les **mises à jour signées**. Chaque version officielle portera un cachet que seul l'auteur peut
poser, et le lanceur vérifiera ce cachet avant d'installer.

---

## Désinstaller

**Paramètres Windows → Applications → Applications installées → NetWiimote → Désinstaller.**
Si NetWiimote est encore ouvert, le désinstalleur propose de le fermer (lanceur, Cemu NetWiimote, diffusion, ponts
des Wiimotes, sc2dsu).

Ce qui est retiré :
- le dossier `%LOCALAPPDATA%\NetWiimote` : lanceur, Python embarqué, Cemu NetWiimote, sc2dsu, ffmpeg, MediaMTX ;
- les raccourcis du bureau et du menu Démarrer ;
- le lancement au démarrage de Windows, le lien des invitations Discord, les dossiers ajoutés au PATH ;
- les règles du pare-feu de NetWiimote (Windows demande une autorisation : réponds Oui) ;
- les fichiers temporaires des mises à jour.

À la fin, une question : **« Supprimer aussi mes réglages NetWiimote (profil, journaux, configuration) ? »**
- **Non** (par défaut) : le dossier `config` est gardé pour une prochaine installation ;
- **Oui** : il est supprimé, ainsi que les 4 profils manette « NetWiimote pont 0 » à « NetWiimote pont 3 » ajoutés
  dans Cemu (ces 4 fichiers seulement).

Ce qui n'est **jamais** touché : tes données de Cemu (`%APPDATA%\Cemu` : clés, jeux, sauvegardes, tes propres
profils de manette), ni les dossiers `controllerProfiles_sauvegarde_NetWiimote_<date>` (copies de tes profils faites
par NetWiimote au premier lancement : supprime-les toi-même si tu n'en veux plus).

**Vérifier qu'il ne reste rien** : télécharge `installateur/ce_qui_reste.ps1` depuis ce dépôt, puis dans
PowerShell :
```
powershell -NoProfile -ExecutionPolicy Bypass -File ce_qui_reste.ps1
```
Il ne modifie rien. Il affiche **« propre »**, ou la liste de ce qui reste (dossier, raccourci, clé du registre,
règle du pare-feu, tâche planifiée, programme encore ouvert).

---

## Invitations Discord (bêta)

Tu peux inviter un ami depuis Discord au lieu de lui donner l'adresse et le code. C'est désactivé par défaut :
- l'hôte coche **« Invitations Discord (bêta) »** (onglet Avancé de la page hôte) ;
- l'ami coche **« Accepter les invitations Discord (bêta) »** (onglet Avancé de la page « Rejoindre »).

L'application Discord doit être ouverte sur les deux PC (pas le site web). Pour inviter : ouvre la conversation avec
ton ami, clique sur **+** puis **Inviter à rejoindre NetWiimote**. L'ami clique sur « Rejoindre », confirme, et le
lanceur se connecte tout seul. Le code de session ne s'affiche jamais dans ton statut Discord : l'invitation
contient un jeton à usage unique, valable 10 minutes.

---

## Limites (honnêtement)

- **Bêta** : testé jusqu'à **3 joueurs** ; non testé à 4 joueurs ou plus.
- **Windows seulement.**
- **À distance** : il faut un réseau privé (par exemple WireGuard) entre l'hôte et les amis.
- **Vibrations du Steam Controller 2** : pour l'hôte, une Steam Controller 2 branchée directement sur le PC de Cemu
  vibre si tu la choisis en « SDLController » (coche « Use Motion » et « Rumble »). La vibration du Steam Controller
  fonctionne aussi pour les amis : le curseur « Rumble » de la manette DSU est maintenant à 100 % par défaut pour les
  nouveaux profils, et tu peux le baisser dans Cemu (un réglage déjà fait, même à 0, est gardé). La case « Vibrations »
  du lanceur hôte ne coupe pas cette vibration : elle ne concerne que les Wiimotes.
- **Pas encore testé avec du vrai matériel** : le déplacement de la Wiimote d'un **ami** pendant une vraie partie (en
  simulation : la place change bien, sans doublon).
- *À venir :* recentrer une manette avec le bouton **Share**, **vérifier les mises à jour au démarrage**.

---

## Problèmes connus

Voici les problèmes qu'on a déjà rencontrés et ce qui a marché chez nous. Ça ne marche pas forcément à chaque fois.

- **Wiimote coupée en pleine partie.** Elle s'arrête d'un coup, et si tu la rallumes elle se recoupe.
  Astuce : débranche puis rebranche la Dolphin Bar (ça a marché chez nous ; la cause n'est pas encore trouvée).
- **Une direction de la croix ne répond plus.** Astuce 1 : éteins puis rallume la Wiimote (ça a marché chez nous).
  Astuce 2 : si ça ne change rien, ouvre Cemu (Options → Réglages des manettes), choisis la place du joueur et vérifie
  que le champ de cette direction n'est pas vide ; remets la touche si elle l'est (ça a marché chez nous). Ne change
  rien d'autre : laisse l'extension sur « Auto » (c'est elle qui détecte tout seul le MotionPlus et le Nunchuk).
- **Image qui saccade en 4K à distance.** L'image se fige de temps en temps en 2160p.
  Astuce : dans « Ma qualité TV », choisis 1440p ou 1080p (en test : aucune saccade en 1080p ni en 1440p).
- **Premier chargement d'un jeu très long.** Le jeu met longtemps à démarrer ; le journal de Cemu peut dire
  « Cached Vulkan pipeline corrupted ». Astuce : attends : Cemu refait son cache, puis c'est normal.
- **Visée ou épée décalée.** Le gyroscope dérape : ce que tu vises n'est plus en face de la Wiimote.
  Astuce : maintiens le bouton Moins pendant 1 seconde pour recentrer (ça a marché en test).
- **Curseur qui disparaît ou reste dans un coin.** Ça arrive après une perte de l'infrarouge, par exemple une main
  devant la Dolphin Bar. Astuce : maintiens Moins pendant 1 seconde, le curseur revient au centre (ça a marché en test).

Si ça ne marche pas : lance le test, clique sur « Copier le rapport », et envoie-le à l'hôte ou sur le Discord
(avant de le poster en public, coche « Masquer les IP », « Masquer les MAC » ou « Masquer mon pseudo » : voir « Aide »
juste en dessous).

---

## Aide

Quelque chose ne marche pas ?

1. Fais le test :
   - **ami** : bouton **« Tester ma connexion et mon PC »** ;
   - **hôte** : le test du premier lancement, ou plus tard **« Refaire le test »** (onglet **Avancé**, section
     « Premier lancement guidé (bêta) », visible quand la bêta est activée).
2. Clique sur **« Copier le rapport »**.
3. Colle ce rapport dans un message à l'hôte, ou sur le Discord (lien plus bas).

> **Avant de partager le rapport.** Ton **nom de compte Windows** est toujours masqué dans les chemins de fichiers
> (`C:\Users\xxx\...`). À côté de « Copier le rapport », trois cases (bêta, décochées par défaut) :
> **« Masquer les IP »** (adresses de l'hôte et de ton PC, et le nom du PC), **« Masquer les MAC »** et
> **« Masquer mon pseudo »**. Coche celles que tu veux avant de coller le rapport dans un endroit public (Discord, forum).

![Le bouton « Copier le rapport », à côté de « Tester ma connexion et mon PC »](docs/captures/copier_le_rapport.png)

---

## Licence et crédits

- NetWiimote est sous licence **Mozilla Public License 2.0 (MPL 2.0)** : voir le fichier `LICENSE`.
- NetWiimote utilise et fournit d'autres logiciels libres (Cemu, Python, pywebview, hidapi…), et le setup peut
  télécharger sc2dsu, FFmpeg et MediaMTX depuis leur source officielle. La liste complète, avec chaque licence,
  est dans **`LICENCES_TIERCES.txt`**.
- **Cemu modifié** : Cemu est sous licence MPL 2.0. Le code de la version modifiée est ici :
  https://github.com/Mat60000000000/Cemu (branche `motionplus-netwiimote`).
  La liste des fichiers modifiés est dans `cemu\SOURCE.txt`, à côté de Cemu NetWiimote.
- NetWiimote n'est lié ni à Nintendo ni à l'équipe de Cemu. Wii, Wii U, Wiimote et MotionPlus sont des marques
  de Nintendo.
- Steam, Steam Deck, Steam Controller, DualShock, DualSense, Switch Pro Controller et Xbox sont des marques
  de leurs propriétaires.

---

## Me suivre

Créé par **Mat60**.

- Discord : https://discord.gg/tudcxznUbJ
- YouTube : https://www.youtube.com/@Mat60000
- Twitch : https://www.twitch.tv/mat6000000000
- TikTok : https://www.tiktok.com/@mat60000
- Kick : https://kick.com/mat60000000000
- Twitter / X : https://x.com/Mat6000000000
