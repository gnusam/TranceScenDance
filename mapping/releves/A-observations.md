# Relevés MIDI MT4 : synthèse des captures

Captures brutes horodatées (`<epoch> <ligne aseqdump>`) du port 24:0 DDJ-FLX2 MIDI 1, faites le 2026-11-29. Les LED n'ont pas été observées : les observations de l'auteur sur les LED et le son restent à recueillir.

## A-bascule-brut.txt : boutons de bascule candidats

- MASTER seul : canal 6, note 99 (note on 127, puis note off).
- Shift gauche ou droit + MASTER (Smart CFX) : canal 6, note 0. Le côté se lit sur le Shift tenu : canal 0 pour la gauche, canal 1 pour la droite, note 63.
- SMART FADER seul : canal 6, note 1.
- Shift + SMART FADER : canal 6, note 9.
- Un seul appui enregistré par geste : l'alternance d'un appui à l'autre n'est pas établie.

## B-contradictions-brut.txt : lectures contradictoires du PDF constructeur

- Shift gauche + sync court : canal 0, note 42 (confirme le relevé gzyk, contredit le PDF).
- Sync seul en appui long : canal 0, note 92 (le PDF inverse la 42 et la 92).
- Shift gauche + casque deck 1 : canal 0, note 8. Shift droit + casque deck 2 : canal 1, note 7 (confirme le relevé gzyk, le PDF donne la 8 pour les deux).
- Le bouton de volume casque émet les CC 13 et 45 du canal 6 (MSB et LSB).
- Les gestes de pads de cette capture sont inexploitables (Shift tenu pendant le pad, étape finale manquante) : voir C-A et C-B.

## C-A-modes-pads-brut.txt : sélection du mode de pads

- Shift gauche + sync court (note 42), tout relâché, puis pad 2 : canal 0, note 5, note on sans note off (sélection du mode 2).
- Pad 1 ensuite : canal 7, note 16 (plage 16 à 23, mode 2) au lieu de la note 0.
- Conclusion : la platine gère le mode, qui se lit dans la note du pad (cas H de R2). L'hypothèse `9n` du PDF pour les notes de sélection est confirmée pour le pad 2.

## C-B-shift-pad-brut.txt : Shift + pad

- Shift gauche + pad 2 : canal 8, note 17, sans changement de mode. Le pad 1 seul ensuite reste canal 7, note 16.

## C-C-shift-fader-brut.txt : Shift + fader de voie

- Shift gauche + fader de voie 1 : canal 0, note 82 une fois, et les CC 19 et 51 du canal 0 (MSB et LSB). Les notes 102 et 93 du PDF n'ont pas été vues dans ce sens de course.

## D-modes-134-brut.txt : sélection des modes 1, 3 et 4

- Shift gauche + sync court (note 42), puis pad 3 : canal 0, note 1 ; le pad 1 émet ensuite la note 96 (canal 7, plage 96 à 103, mode 3).
- Même geste avec pad 4 : canal 0, note 3 ; le pad 1 émet ensuite la note 48 (canal 7, plage 48 à 55, mode 4).
- Même geste avec pad 1 : canal 0, note 0 ; le pad 1 émet ensuite la note 0 (canal 7, plage 0 à 7, mode 1).
- Table complète de sélection, canal 0, vérifiée au matériel : pad 1 note 0 (mode 1, notes 0 à 7), pad 2 note 5 (mode 2, notes 16 à 23), pad 3 note 1 (mode 3, notes 96 à 103), pad 4 note 3 (mode 4, notes 48 à 55). L'hypothèse du PDF est confirmée.

## Observations de l'auteur (2026-11-29)

- Aucun nom de mode n'est lisible sur la platine : le seul retour est visuel, sur les pads.
- Les pads clignotent pendant la manipulation de sélection de mode (Shift + sync court puis pad).
- Avec Mixxx lancé et le mapping FLX4 actuel (MT5, partiel) : un appui sur un pad pose un hot cue et allume le pad où il est posé. Les LED de pads fonctionnent donc avec les adresses FLX4 ; play, cue, sync et la rafale au démarrage restent à relever.
- Observations LED et son des six gestes de bascule : pas encore recueillies.

## Reste à relever

- Les notes du pad droit (canaux 9 et 10) dans chaque mode.
- Les observations de l'auteur sur les LED et le son pour les six gestes de bascule.
- Les LED de play, cue et sync, et la rafale au démarrage de Mixxx (micro-tâche 5, suite).
