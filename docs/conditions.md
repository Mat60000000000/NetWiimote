# Conditions d'utilisation de NetWiimote

*Dernière mise à jour : 15 décembre 2026*

## Ce qu'est NetWiimote

NetWiimote est un logiciel gratuit pour Windows. Il permet de jouer à plusieurs à des jeux Wii U, à distance,
avec de vraies Wiimotes (ou d'autres manettes), dans une version modifiée de l'émulateur Cemu.

- Un joueur, **l'hôte**, lance le jeu dans « Cemu NetWiimote » sur son PC.
- Ses **amis** envoient leurs manettes à l'hôte et regardent l'image et le son du jeu diffusés par l'hôte.
- Les PC communiquent directement entre eux, sur un réseau local ou un réseau privé (VPN, par exemple WireGuard).
  NetWiimote n'utilise aucun serveur central.

## Ce que NetWiimote ne fournit pas

- **Aucun jeu, aucune clé, aucun fichier de console.** NetWiimote ne contient ni ne télécharge de jeux Wii U, de clés
  de chiffrement (`keys.txt`), de firmware ou de fichiers de Nintendo. Tu dois utiliser tes propres jeux et fichiers,
  obtenus légalement.
- NetWiimote n'est **pas** un produit de Nintendo, de l'équipe de Cemu ni de Discord, et n'est pas approuvé par eux.
  « Wii U », « Wiimote » et « Nintendo » sont des marques de Nintendo ; « Discord » est une marque de Discord.

## Version bêta, fournie « en l'état »

- NetWiimote est en **bêta** : il peut contenir des erreurs, planter, se déconnecter ou mal fonctionner avec certains
  jeux ou certaines manettes.
- Il est fourni **« en l'état », sans aucune garantie** : ni de fonctionnement, ni d'adéquation à un usage particulier.
  Pense à garder tes propres sauvegardes (par exemple tes sauvegardes de jeux dans Cemu).
- Il a été testé jusqu'à 3 joueurs.

## Licence

- Le code de NetWiimote (lanceur et installateur) est publié sous la licence **Mozilla Public License 2.0 (MPL 2.0)** :
  https://www.mozilla.org/MPL/2.0/
- NetWiimote utilise ou installe des logiciels d'autres auteurs (Cemu, Python, pywebview, hidapi, sc2dsu, ffmpeg,
  MediaMTX, Inno Setup…). Chacun garde sa propre licence : voir le fichier `LICENCES_TIERCES.txt`.

## Ce qui dépend de toi

- **Tes jeux et tes fichiers** : tu es responsable des jeux, clés et sauvegardes que tu utilises avec Cemu NetWiimote.
- **Avec qui tu joues** : le code de session (6 chiffres) et les invitations Discord permettent à quelqu'un de
  rejoindre ta partie, de voir l'image et d'entendre le son du jeu diffusé. Ne les donne qu'aux personnes avec qui tu
  veux jouer. L'hôte peut expulser ou bannir un joueur et changer de code à tout moment.
- **Ton réseau** : le lanceur peut proposer de créer des règles dans le pare-feu de Windows (avec ton autorisation).
  Elles n'ouvrent les ports de NetWiimote qu'aux réseaux privés choisis (réseau local, VPN).
- **Discord** (facultatif) : si tu actives les invitations Discord, tu utilises aussi l'application Discord, avec
  ses propres conditions d'utilisation et sa propre politique de confidentialité.

## Données personnelles

Voir la **Politique de confidentialité** (`confidentialite.md`). En résumé : NetWiimote n'a pas de serveur, pas de
compte, pas de publicité et pas de télémétrie ; aucune donnée n'est envoyée au projet ni vendue.

## Désinstallation

Paramètres Windows → Applications → NetWiimote → Désinstaller. Le désinstalleur te demande si tu veux aussi
supprimer tes réglages. Tes données de Cemu (`%APPDATA%\Cemu`) ne sont jamais touchées. Détails dans le README.

## Changements de ces conditions

Ce texte peut changer avec les nouvelles versions de NetWiimote. La date de dernière mise à jour est indiquée en haut.

## Contact

- Discord : https://discord.gg/9UeS8X3ucY
- GitHub (Issues) : https://github.com/Mat60000000000/NetWiimote/issues
