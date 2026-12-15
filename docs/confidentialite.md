# Politique de confidentialité de NetWiimote

*Dernière mise à jour : 15 décembre 2026*

## En résumé

- NetWiimote **n'a aucun serveur** : pas de compte, pas d'inscription, pas de publicité, **pas de télémétrie**, pas de
  statistiques d'utilisation, pas de rapport de plantage envoyé automatiquement.
- **Aucune donnée n'est envoyée à l'auteur de NetWiimote ni vendue** à qui que ce soit.
- Les données circulent seulement **entre les PC des joueurs d'une même partie** (sur ton réseau local ou ton VPN),
  et, si tu actives les invitations Discord (bêta, désactivées par défaut), **par l'application Discord**.
- Tes réglages, ton profil et tes journaux restent **sur ton PC**, dans le dossier `config` de NetWiimote.

## 1. Ce qui est échangé entre les joueurs d'une partie

Les PC se parlent directement (réseau local ou réseau privé de type VPN ; les règles du pare-feu créées par
NetWiimote n'acceptent que des réseaux privés). L'ami se connecte à l'hôte ; l'hôte relaie certaines informations
aux autres amis de la même partie.

| Donnée | De → vers | À quoi elle sert |
|---|---|---|
| Ton **adresse IP** (locale ou VPN) | ami ↔ hôte | indispensable pour se connecter |
| **Code de session** (6 chiffres) ou **jeton d'invitation Discord** | ami → hôte | prouver que tu es invité |
| **Pseudo** | ami → hôte → autres joueurs | afficher qui tient quelle manette |
| **Profil** (bêta) : couleur, symbole, photo et images marquées « Partagée » | ami → hôte → autres joueurs | affichage dans les lanceurs de la partie |
| **État des manettes** (boutons, mouvements, caméra IR de la Wiimote, manette DSU) | ami → hôte | jouer |
| Ordres de la console (LED, vibrations) | hôte → ami | jouer |
| **Image et son du jeu** (fenêtres de Cemu NetWiimote uniquement, son du jeu uniquement) | hôte → amis | voir et entendre la partie |
| Version du lanceur, **mise à jour** du lanceur | hôte → ami | garder la même version (mise à jour signée) |
| **Test de connexion** (données de test, mesure de débit) | hôte ↔ ami | bouton « Tester ma connexion » |

Ports utilisés : TCP 26792 (canal des rôles, profils, mises à jour, test), UDP 26790 (Wiimotes), UDP 26770
(manette DSU), TCP 26793 et UDP 26794 (diffusion de l'image et du son).

À savoir :
- Ta photo de profil, si tu en mets une, est envoyée à l'hôte et montrée aux autres joueurs. Tes images de symbole
  sont « Privée » par défaut : seules celles que tu marques « Partagée » quittent ton PC.
- Les profils des autres joueurs sont gardés **en mémoire** seulement, le temps de la partie (oubliés après 60 s sans
  nouvelles d'un joueur, ou à la fermeture du lanceur).
- NetWiimote ne capture que les fenêtres de Cemu NetWiimote et le son que Cemu NetWiimote lui envoie : ni ton bureau,
  ni ton micro, ni les autres programmes.
- La diffusion de l'image et du son est chiffrée (WebRTC). Les autres échanges (canal des rôles, Wiimotes, manette DSU)
  ne sont pas chiffrés par NetWiimote : ils restent sur ton réseau local ou dans ton VPN.

## 2. Discord (facultatif, bêta)

Désactivé par défaut. Il faut cocher « Invitations Discord (bêta) » (hôte) ou « Accepter les invitations Discord
(bêta) » (ami), et l'application Discord doit être ouverte. Le lanceur parle à l'application Discord **de ton PC**
(connexion locale, sans mot de passe ni accès à ton compte) ; c'est ensuite Discord qui transmet.

- **Hôte** : le lanceur affiche un statut « En partie », « N sur 5 », avec un bouton pour rejoindre. Ce statut contient
  un **secret d'invitation** : l'**adresse de l'hôte** (adresse locale ou VPN), le port et un **jeton** à usage unique,
  valable 10 minutes. Le **code de session n'est jamais envoyé à Discord**. Ce statut passe par les serveurs de Discord
  et est visible par les personnes qui voient ton statut Discord ; le secret est transmis à la personne que tu invites.
- **Ami** : le lanceur écoute seulement les invitations. Il ne publie **aucun statut**. Quand tu acceptes une
  invitation, il se connecte à l'hôte avec le jeton.
- Le secret et le jeton ne sont jamais écrits dans un fichier, même en partie.
- L'utilisation de Discord est soumise à la politique de confidentialité de Discord.

## 3. Connexions vers d'autres sites

NetWiimote ne contacte aucun serveur de l'auteur. Les seules connexions vers Internet sont :
- **L'installateur** (au moment de l'installation, seulement pour les outils que tu choisis de télécharger) :
  sc2dsu, ffmpeg et MediaMTX depuis **GitHub** (github.com). Chaque fichier est vérifié par son empreinte SHA-256.
- **Les liens** de la page « À propos » (crédits, réseaux sociaux) : ouverts dans ton navigateur, seulement quand tu
  cliques.
- **Installation sans le setup** (à partir du code source) : le fichier `INSTALLER_ET_JOUER.bat` et le lanceur
  peuvent utiliser winget (Python, sc2dsu) et pip (module hidapi, depuis PyPI) si ces éléments manquent.
  L'installation normale (setup) contient déjà Python et ses modules.
- **Cemu NetWiimote** garde les fonctions en ligne de Cemu, réglées dans Cemu (communes avec Cemu officiel) :
  vérification des mises à jour si elle est cochée dans Cemu, téléchargement de packs graphiques à ta demande, jeu en
  ligne si tu l'as configuré toi-même.
- Les **logiciels tiers** installés à côté (sc2dsu, ffmpeg, MediaMTX) et les composants de Windows (WebView2 pour
  l'affichage du lanceur) suivent leurs propres règles.

## 4. Ce qui est enregistré sur ton PC

Dans le dossier d'installation (`%LOCALAPPDATA%\NetWiimote`), sous-dossier **`config`** :
- tes réglages (rôle, adresse de l'hôte, pseudo, code de session, manettes, qualité de diffusion, cases cochées) ;
- côté hôte : le code de session, les noms donnés aux joueurs, la liste des joueurs bannis (adresse IP et pseudo,
  jusqu'à « Readmettre » ou « Nouveau code »), les réseaux autorisés dans le pare-feu ;
- ton **profil** (bêta) : couleur, symbole, photo (128 × 128) et tes images ;
- les **journaux** (`config\journaux`) : messages techniques du lanceur, des ponts Wiimote et de l'agent DSU, pour
  comprendre une panne. En mode bêta (activé par défaut), le journal de l'hôte note aussi, pour chaque ami qui se
  connecte, son **adresse IP**, son **pseudo** et s'il est entré avec un **code** ou un **jeton** (aucun caractère
  du code ni du jeton n'est écrit) ; le journal de l'ami note les Wiimotes envoyées et les places. Chaque journal
  est limité à environ 1 Mo, plus une copie du lancement précédent.
- un historique des mises à jour (`mise_a_jour.txt`).

Ailleurs :
- **Registre de Windows** (ton compte seulement) : lancement au démarrage de Windows (si tu coches la case), lien
  `discord-1579251571752050708://` des invitations Discord (si tu coches la case), dossiers ajoutés au PATH par
  l'installateur.
- **Pare-feu de Windows** : règles « NetWiimote » (si tu cliques « Configurer le pare-feu »).
- **Cemu** (`%APPDATA%\Cemu`) : 4 profils de manette « NetWiimote pont 0 » à « NetWiimote pont 3 », le choix des
  manettes et de la sortie son, et une copie de sauvegarde de tes profils de manette faite au premier lancement.

**Le rapport de test** (« Copier le rapport ») est seulement copié dans ton presse-papiers : il n'est envoyé nulle
part. C'est toi qui décides de le coller quelque part. Des cases permettent d'y masquer tes adresses IP et MAC et ton
pseudo ; le nom de ton compte Windows y est toujours masqué.

## 5. Combien de temps

Tout reste sur ton PC jusqu'à ce que tu le supprimes. Les journaux se remplacent d'eux-mêmes (taille limitée, un seul
lancement précédent gardé). Les jetons d'invitation expirent au bout de 10 minutes s'ils ne sont pas utilisés.

## 6. Supprimer tes données

- **Désinstaller** : Paramètres Windows → Applications → NetWiimote → Désinstaller. À la fin, réponds **Oui** à
  « Supprimer aussi mes réglages NetWiimote (profil, journaux, configuration) ? » : le dossier `config` et les
  4 profils « NetWiimote pont » de Cemu sont supprimés. Les règles du pare-feu, les entrées du registre et les fichiers
  temporaires sont retirés.
- **Sans désinstaller** : ferme le lanceur et supprime le dossier `config` (ou seulement `config\journaux`).
- Tes données de Cemu (jeux, clés, sauvegardes) ne sont jamais supprimées par NetWiimote.
- Les informations déjà reçues par les autres joueurs pendant une partie restent sur leur PC seulement le temps de la
  partie, sauf ce que leur lanceur garde dans ses propres journaux et réglages (voir point 4).
- Pour vérifier qu'il ne reste rien : `ce_qui_reste.ps1` (voir le README).

## 7. Changements

Ce texte peut changer avec les nouvelles versions de NetWiimote. La date de dernière mise à jour est indiquée en haut.

## Contact

- Discord : https://discord.gg/9UeS8X3ucY
- GitHub (Issues) : https://github.com/Mat60000000000/NetWiimote/issues
