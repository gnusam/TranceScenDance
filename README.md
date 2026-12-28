# TranceScenDance

Mixer avec [Mixxx](https://mixxx.org) : des mappings pour Pioneer DDJ-FLX2 et Novation Launch Control XL sur 4 decks, et Setcode, qui joue un set écrit à l'avance et se pilote depuis un téléphone.

```mermaid
%%{init: {"theme": "base", "themeVariables": {"primaryColor": "#FFF8EC", "primaryBorderColor": "#F5A623", "primaryTextColor": "#333333", "lineColor": "#F5A623"}}}%%
flowchart TB
    tel["Téléphone"] --> srv["serveur.py<br/>port 8766"]
    srv --> mix["set.mix<br/>le set écrit"]
    srv --> js["Setcode.js<br/>dans Mixxx"]
    js --> son["Decks de Mixxx"]
    flx["DDJ-FLX2<br/>Launch Control XL"] --> map["mapping 4 decks"] --> son
```

## Contenu

- `mapping/` : mappings Mixxx 4 decks. DDJ-FLX2 : `python3 mapping/tools/install.py --apply` (sans `--apply`, simulation). Launch Control XL : copier ses deux fichiers dans `~/.mixxx/controllers/`.
- `setcode/` : `Setcode.js` et `Setcode.midi.xml` (script de contrôleur sur le port « Midi Through »), `setcode.py` (compile et joue un set), `serveur.py` (page de réglage et page « Soirée »), `set.mix.demo` (exemple de set).
- `tools/` : analyse audio, tempos douteux, crates en montée d'énergie.

## Setcode

Il faut Mixxx, Python 3 avec NumPy et SciPy, `ffmpeg`, `aseqdump` et `aseqsend` (alsa-utils). Le set est la playlist Mixxx « Nouvel an » : ce nom est écrit dans le code.

1. Copier `setcode/Setcode.js` et `setcode/Setcode.midi.xml` dans `~/.mixxx/controllers/` et activer le contrôleur sur « Midi Through ».
2. Créer la playlist « Nouvel an » dans Mixxx.
3. Mesurer les morceaux : `python3 setcode/grille.py` puis `python3 setcode/onde.py`.
4. Écrire `setcode/set.mix` sur le modèle de `set.mix.demo`.
5. Lancer `python3 setcode/serveur.py`, la page s'ouvre sur `http://localhost:8766`.

L'outil a été écrit pour une installation précise (Linux, i3) : des réglages sont à adapter dans le code.

## Licence

GPL version 2 ou ultérieure, voir `LICENSE`. Les mappings DDJ-FLX2 dérivent du mapping Pioneer DDJ-FLX4 de Mixxx (Warker, nschloe, dj3730, jusko, Robert904).
