# TranceScenDance

Mixer avec [Mixxx](https://mixxx.org) : des mappings pour Pioneer DDJ-FLX2 et Novation Launch Control XL sur 4 decks, et Setcode, qui joue un set écrit à l'avance et se pilote depuis un téléphone.

```mermaid
%%{init: {"theme": "base", "themeVariables": {"primaryColor": "#FFF8EC", "primaryBorderColor": "#F5A623", "primaryTextColor": "#333333", "lineColor": "#F5A623"}}}%%
flowchart TB
    tel["Téléphone"] --> srv["serveur.py<br/>port 8766"]
    srv --> mix["set.mix<br/>presets.mix"]
    srv --> js["Setcode.js<br/>dans Mixxx"]
    srv --> niv["niveaux.py<br/>gain des entrants"]
    srv --> ch["chercher.py<br/>recherche de morceaux"]
    srv --> dem["demande.py<br/>ajout au set"]
    ch --> loc["Mixxx et<br/>fichiers du PC"]
    ch -.-> dist["Bibliothèque distante<br/>facultative"]
    dem --> yt["Lien YouTube"]
    js --> son["Decks de Mixxx"]
    flx["DDJ-FLX2<br/>Launch Control XL"] --> map["mapping 4 decks"] --> son
```

## Contenu

- `mapping/` : mappings Mixxx 4 decks. DDJ-FLX2 : `python3 mapping/tools/install.py --apply` (sans `--apply`, simulation). Launch Control XL : copier ses deux fichiers dans `~/.mixxx/controllers/`.
- `setcode/` : `Setcode.js` et `Setcode.midi.xml` (script de contrôleur sur le port « Midi Through »), `setcode.py` (compile et joue un set), `serveur.py` (page de réglage et page « Soirée »), `presets.mix` (transitions types), `set.mix.demo` (exemple de set), `grille.py`, `onde.py` et `niveaux.py` (mesure des morceaux), `chercher.py` et `demande.py` (ajout de morceaux), `essais/` (banc sans son).
- `tools/` : analyse audio, tempos douteux, crates en montée d'énergie.
- `tools/flux_son.sh` : envoie la sortie principale de Mixxx à un autre PC Linux du réseau local ou Tailscale (VBAN, PipeWire), par exemple pour des visuels. Chez qui écoute : `sh tools/flux_son.sh recoit` ; chez qui joue : `sh tools/flux_son.sh envoie ADRESSE`.

## Setcode

Le set s'écrit à l'avance, en mesures, et Mixxx le joue sur les decks 1 et 2 : chargement des morceaux, départ calé sur la mesure, volumes, EQ, loops, tempo et tonalité. Les decks 3 et 4 restent libres pour jouer par-dessus.

### Installation

Il faut Mixxx, Python 3 avec NumPy et SciPy, `ffmpeg`, `aseqdump` et `aseqsend` (alsa-utils), et [Tailscale](https://tailscale.com) : le serveur l'interroge au démarrage, et c'est par lui que le téléphone accède aux pages. L'ajout de morceaux demande en plus [uv](https://docs.astral.sh/uv/) (qui installe Essentia) et `yt-dlp`. Le set est la playlist Mixxx « Nouvel an » : ce nom est écrit dans le code.

1. Copier `setcode/Setcode.js` et `setcode/Setcode.midi.xml` dans `~/.mixxx/controllers/` et activer le contrôleur sur « Midi Through ».
2. Créer la playlist « Nouvel an » dans Mixxx.
3. Mesurer les morceaux : `python3 setcode/grille.py` puis `python3 setcode/onde.py`.
4. Écrire `setcode/set.mix` sur le modèle de `set.mix.demo`, ou le faire proposer par `python3 setcode/setcode.py propose`.
5. Lancer `python3 setcode/serveur.py`, la page s'ouvre sur `http://localhost:8766`.

L'outil a été écrit pour une installation précise (Linux, i3) : des réglages sont à adapter dans le code.

### Écrire un set

Une transition part d'un preset de `presets.mix` (`bass-swap`, `blend`, `cut`, `loop-cut`, `eq-mix`, `loop-out`, `teaser-cut`, `fade`) par `comme <preset>`, et peut en remplacer chaque ligne. L'en-tête de `set.mix.demo` décrit la syntaxe.

- `sans-sync` : les deux morceaux ne sont pas calés l'un sur l'autre, chacun garde son tempo.
- `accorde` : l'entrant est transposé de quelques demi-tons (tempo inchangé) pour s'accorder au sortant, puis reprend sa tonalité.
- `rapport 4/3` : l'entrant est joué au tempo du sortant multiplié par un rapport, sans Sync ; `bpm retour` le ramène ensuite à son BPM.
- `gain` : quand l'entrant arrive sur une intro faible, son gain est monté d'après les niveaux mesurés, puis redescend tout seul.
- `teaser <nom> <volume>` : un extrait préparé à part se superpose au mélange par un sampler. Les extraits ne sont pas fournis ; sans eux, la transition se joue normalement.

Commandes : `setcode.py verifie` relit le set, `setcode.py joue 1` fait entendre la première transition, `setcode.py set 1` enchaîne le set à partir de là, `setcode.py stop` arrête.

### Page de réglage

Liste des transitions, réglage du départ, de l'entrée, de la durée et du type, loops posées sur la timeline ou choisies parmi des effets tout faits, écoute dans Mixxx et validation. Elle écrit `set.mix`.

Pour laisser le serveur tourner en fond : `systemd-run --user --unit=setcode --collect -p Restart=always -p RestartSec=2 python3 "$PWD/setcode/serveur.py"`.

### Soirée

La page `/soiree` envoie le plan complet à Mixxx, qui joue ensuite le set seul : le téléphone n'est plus nécessaire. Elle montre le morceau en cours, la transition prévue et le compte à rebours.

- Retenir le morceau en cours en boucle, puis relâcher ; passer au suivant ; sauter plus loin dans le morceau.
- Mixer à la main (la musique continue), puis reprendre le set ; couper le son.
- Passer en 4 platines : écouter au casque une transition à venir avant de la garder, ou glisser un extrait d'un autre morceau du set sur les platines 3 et 4.

Ne pas enregistrer `Setcode.js` pendant une soirée : Mixxx recharge le script et perd le plan.

### Ajouter un morceau

Le bouton « + Ajouter un morceau » de la page Soirée prend un lien YouTube, ou cherche un titre dans la bibliothèque de Mixxx, dans `~/zic`, `~/Music` et `~/Downloads`, et dans la bibliothèque distante si elle est configurée. Le morceau est analysé, sa place choisie (la recherche en propose d'après le tempo et la tonalité), sa grille vérifiée à l'oreille avec des bips, puis il entre dans le set. « Retirer du set » remet le set comme avant.

Les téléchargements et les sauvegardes faites avant chaque modification de la base Mixxx vont dans `~/zic/_demandes` (variable `DEMANDES` pour en changer). Un `yt-dlp` à jour autre que celui du système se désigne par la variable `YTDLP`. Créer le fichier `setcode/.demandes-off` coupe la fonction.

### Bibliothèque distante (facultative)

La recherche peut aussi interroger une bibliothèque de musique hébergée ailleurs : une machine jointe en ssh, avec un container docker qui exécute un script PHP. Elle reste désactivée tant que ces trois variables ne sont pas toutes définies.

| Variable | Contenu |
|---|---|
| `SETCODE_BIBLIO_HOTE` | cible ssh (`utilisateur@machine`), connexion par clé |
| `SETCODE_BIBLIO_CONTAINER` | nom du container docker |
| `SETCODE_BIBLIO_SCRIPT` | chemin, sur ce PC, du script PHP |

Avec `systemd-run`, les passer par `--setenv=NOM=valeur`.

Le script n'est pas fourni : il dépend de l'application qui héberge la musique. Il est envoyé sur l'entrée de `php`, lancé dans `/var/www/html`, et doit contenir la ligne `$seul = 0;`, que Setcode remplace par le numéro du morceau demandé.

- Avec `$seul = 0`, il écrit en JSON la liste des morceaux : `id` (entier), `artist`, `title`, `folder`, `basename`, `duration` (secondes).
- Avec le numéro d'un morceau, il écrit un objet avec `url` (téléchargement direct) ou `container_path` (chemin du fichier dans le container).

### Banc sans son

`setcode/essais/lance.sh` rejoue `Setcode.js` dans un faux Mixxx avec le moteur JavaScript de Qt (`qml6`), et `setcode/essais/test_soiree.py` vérifie le serveur. Les deux ont été écrits autour du set de l'auteur, qui n'est pas publié : ils demandent un `set.mix`, des grilles et une bibliothèque Mixxx correspondants (le banc lit `setcode/essais/set.mix`), et leurs attendus sont à adapter à un autre set.

## Licence

GPL version 2 ou ultérieure, voir `LICENSE`. Les mappings DDJ-FLX2 dérivent du mapping Pioneer DDJ-FLX4 de Mixxx (Warker, nschloe, dj3730, jusko, Robert904).
