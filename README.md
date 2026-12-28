# TranceScenDance

Mixer avec [Mixxx](https://mixxx.org) : des mappings pour Pioneer DDJ-FLX2 et Novation Launch Control XL sur 4 decks, et Setcode, qui joue un set écrit à l'avance et se pilote depuis un téléphone.

```mermaid
%%{init: {"theme": "base", "themeVariables": {"primaryColor": "#e8f0fa", "primaryBorderColor": "#1f4e79", "primaryTextColor": "#10253d", "lineColor": "#1f4e79"}}}%%
flowchart TB
    tel["Téléphone"] --> srv["serveur.py<br/>port 8766"]
    srv --> mix["set.mix<br/>le set écrit"]
    srv --> js["Setcode.js<br/>dans Mixxx"]
    js --> son["Decks 1 et 2"]
    flx["DDJ-FLX2<br/>Launch Control XL"] --> map["mapping 4 decks"] --> son
```

## Contenu

- `mapping/` : mappings Mixxx 4 decks. Installation : `python3 mapping/tools/install.py` (voir `--help`).
- `setcode/` : `Setcode.js` et `Setcode.midi.xml` (script de contrôleur sur le port « Midi Through »), `setcode.py` (compile et joue un set), `serveur.py` (page de réglage et page « Soirée »), `set.mix.demo` (exemple de set).
- `tools/` : analyse audio, tempos douteux, crates en montée d'énergie.

## Setcode

Il faut Mixxx, Python 3 et `aseqsend` (alsa-utils). Copier `Setcode.js` et `Setcode.midi.xml` dans `~/.mixxx/controllers/`, activer le contrôleur sur « Midi Through », écrire `setcode/set.mix` sur le modèle de `set.mix.demo`, puis lancer :

```sh
python3 setcode/serveur.py
```

La page s'ouvre sur `http://localhost:8766`. L'outil a été écrit pour une installation précise (Linux, i3, une playlist donnée) : des noms et des réglages sont à adapter dans le code.

## Licence

GPL version 2 ou ultérieure, voir `LICENSE`. Les mappings DDJ-FLX2 dérivent du mapping Pioneer DDJ-FLX4 de Mixxx (Warker, nschloe, dj3730, jusko, Robert904).
