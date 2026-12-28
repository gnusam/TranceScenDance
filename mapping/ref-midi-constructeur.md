# Référence MIDI constructeur du DDJ-FLX2

Source : « DDJ-FLX2 List of MIDI Messages » (AlphaTheta, 2 pages, fichier `DDJ-FLX2_MIDI_Message_List_E1.pdf`, PDF créé le 2024-10-04, copyright 2024 AlphaTheta Corporation), consulté le 2026-11-29. URL officielle : `https://downloads.support.alphatheta.com/software_info/dj-controllers/DDJ-FLX2/DDJ-FLX2_MIDI_Message_List_E1.pdf` (HTTP 200, `application/pdf`). Le même fichier (même sha256 `cccd405d9470382b58ab5d4e421678288448e1209e127d40c60f5228590b0e21`) a d'abord été trouvé sur le miroir `https://assets.pioneerdjhub.com/DDJ-FLX2_MIDI_Message_List_E1.pdf`, puis confirmé identique à l'URL officielle. Copie locale : `docs/ref/DDJ-FLX2_MIDI_Message_List_E1.pdf`. Les tableaux ci-dessous sont recopiés de la page 1 et de la page 2 du PDF (lues sur le rendu image, le texte extrait étant mélangé) ; rien n'est déduit de la FLX4. Les rares hypothèses sont marquées « Hypothèse ».

```mermaid
flowchart LR
    A[DDJ-FLX2] -->|MIDI-IN vers Mixxx| B[Boutons, faders, jog, pads]
    C[Mixxx] -->|MIDI-OUT vers la platine| D[LED des boutons et des pads]
    C -->|ch 16 notes 0 et 1| E[LOADED deck 1 et 2]
    C -->|9n 17| F[Vinyl mode]
    style A fill:#1f3a5f,color:#ffffff
    style C fill:#1f3a5f,color:#ffffff
    style B fill:#e8eef6,color:#1f3a5f
    style D fill:#e8eef6,color:#1f3a5f
    style E fill:#e8eef6,color:#1f3a5f
    style F fill:#e8eef6,color:#1f3a5f
```

## Conventions du document constructeur

Le PDF numérote les canaux à partir de 1 ; le nibble du status est ce numéro moins 1, comme dans `aseqdump` et dans le relevé de l'auteur. Canal 1 et 2 : decks 1 et 2 (hors pads), status `9n` (note) ou `Bn` (CC) avec n = 0 ou 1. Canal 7 : section globale (status `96` ou `B6`). Canal 8 : pads du deck 1 sans shift (`97`), canal 9 : pads du deck 1 avec shift (`98`), canal 10 : pads du deck 2 sans shift (`99`), canal 11 : pads du deck 2 avec shift (`9A`). Canaux 3 à 6 et 12 à 15 : non utilisés. Canal 16 (`9F`) : communication MIDI-OUT. Toutes les notes : OFF = 0x00, ON = 0x7F (le tableau écrit `hh`). Les données du deck de droite sont identiques à celles du deck de gauche, seul le canal change. Les contrôles 14 bits sont une paire MSB puis LSB = MSB + 32 (CC 0 et 32 pour le tempo, etc.).

Le document ne contient aucun sysex, aucune notion de keep-alive ni de message d'initialisation (voir la section dédiée).

## Messages entrants et sortants des decks et du mixer

Colonne « OUT » : message que la platine accepte depuis l'ordinateur (LED), tel que listé dans la colonne MIDI-OUT du PDF ; « - » : le PDF n'indique aucun message sortant. Notes en décimal, hex entre parenthèses. `n` = canal 0 ou 1 (deck 1 ou 2).

| Contrôle | Shift | Message IN (vers Mixxx) | Message OUT (LED) | Remarque du PDF |
|---|---|---|---|---|
| JOG platter, rotation, vinyl on | non | `Bn` CC 34 (0x22) | - | relatif, horaire : croît à partir de 0x41, antihoraire : décroît à partir de 0x3F |
| JOG platter, rotation, vinyl off | non | `Bn` CC 35 (0x23) | - | idem |
| JOG platter, rotation | oui | `Bn` CC 41 (0x29) | - | idem |
| JOG platter, toucher | non | `9n` note 54 (0x36) | - | |
| JOG platter, toucher | oui | `9n` note 103 (0x67) | - | |
| JOG wheel side, rotation | non et oui | `Bn` CC 33 (0x21) | - | même CC avec et sans shift |
| BEAT SYNC, press | non | `9n` note 88 (0x58) | `9n` 0x58 | |
| BEAT SYNC, long press | non | `9n` note 42 (0x2A) | `9n` 0x78 | adresse OUT différente de l'adresse IN |
| BEAT SYNC, press | oui | `9n` note 92 (0x5C) | - | |
| TEMPO, slide | non et oui | `Bn` CC 0 + CC 32 | - | min côté « - » : 0x00, max côté « + » : 0x7F |
| PLAY/PAUSE | non | `9n` note 11 (0x0B) | `9n` 0x0B | |
| PLAY/PAUSE | oui | `9n` note 71 (0x47) | `9n` 0x47 | |
| CUE | non | `9n` note 12 (0x0C) | `9n` 0x0C | |
| CUE | oui | `9n` note 72 (0x48) | `9n` 0x48 | |
| SHIFT, press | - | `9n` note 63 (0x3F) | - | pas de LED listée |
| SMART FADER (F1) | non | `96` note 1 (0x01) | `96` 0x01 | |
| SMART FADER (F1) | oui | `96` note 9 (0x09) | `96` 0x09 | |
| HEADPHONE CUE (MASTER) (M5), press | non | `96` note 99 (0x63) | `96` 0x63 | |
| HEADPHONE CUE (MASTER) (M5), press | oui | `96` note 0 (0x00) | `96` 0x00 | |
| HEADPHONE CUE (CH) (M6), press | non | `9n` note 84 (0x54) | `9n` 0x54 | |
| HEADPHONE CUE (CH) (M6), press | oui | `9n` note 8 (0x08) | `9n` 0x39 | adresse OUT différente de l'adresse IN |
| EQ HI (M1) | - | `Bn` CC 7 + CC 39 | - | rotation |
| EQ MID (M2) | - | `Bn` CC 11 + CC 43 | - | rotation |
| EQ LOW (M3) | - | `Bn` CC 15 + CC 47 | - | rotation |
| CFX (CH 1) (M4) | - | `B6` CC 23 + CC 55 | - | rotation |
| CFX (CH 2) (M4) | - | `B6` CC 24 + CC 56 | - | rotation |
| CH FADER (M7), slide | non | `Bn` CC 19 + CC 51 | - | min en bas, max en haut |
| CH FADER, quitte le bas | oui | `9n` note 102 (0x66) puis note 93 (0x5D) | - | 102 : « PLAY message only for CH fader start » ; 93 : « SYNC message only for CH fader start » |
| CH FADER, revient en bas | oui | `9n` note 82 (0x52) | - | « CUE message only for CH fader start » |
| CROSSFADER (M8), slide | non | `B6` CC 31 + CC 63 | - | min à gauche, max à droite |
| CROSSFADER, côté droit vers autre position | oui | `90` note 102 puis note 93 | - | canal 1 ; PLAY et SYNC « only for Crossfader start » |
| CROSSFADER, autre position vers côté droit | oui | `90` note 82 | - | canal 1 ; le PDF écrit « PLAY message » pour cette ligne |
| CROSSFADER, côté gauche vers autre position | oui | `91` note 102 puis note 93 | - | canal 2 ; SYNC et CUE « only for Crossfader start » |
| CROSSFADER, autre position vers côté gauche | oui | `91` note 82 | - | canal 2 ; CUE « only for Crossfader start » |
| MASTER LEVEL (M9) | - | `B6` CC 8 + CC 40 | - | rotation |
| HEADPHONES LEVEL (M10) | - | `B6` CC 13 + CC 45 | - | rotation |

Pour les lignes de fader et de crossfader avec shift, le PDF ne donne que les messages « fader start » ; la valeur de ces notes dans le relevé de l'auteur (102 et 82 aux deux bouts de course) est discutée dans la section des contradictions.

## SMART CFX, SMART FADER et MASTER

Le PDF ne donne aucun nom fonctionnel « SMART CFX » : il liste les deux boutons du mixer central avec ces codes. MASTER (libellé du PDF : HEADPHONE CUE (MASTER), figure M5) : `96 63` seul, `96 00` avec shift. SMART FADER (figure F1) : `96 01` seul, `96 09` avec shift. Les quatre messages sont des notes du canal 7 (0-based : 6), et chacun a une LED à la même adresse (`96 63`, `96 00`, `96 01`, `96 09`, valeur 0x7F allumé et 0x00 éteint). Le PDF ne dit pas si la platine allume ces LED d'elle-même ni ce que fait la platine à l'appui : ce point reste à lire dans les relevés MT4 et MT5. Pour la règle R1 de CONTRAT.md, ces codes existent donc bien et se distinguent entre eux ; le caractère « libre et sûr » reste à établir au matériel.

## Modes de pads

Les pads sont sur quatre canaux (voir les conventions). Le PDF liste quatre « Pad mode 1 à 4 » sans leur donner de nom ; le nom des modes (HOT CUE, PAD FX, etc.) n'est pas dans ce document. Les notes par pad et par mode, identiques sur le canal sans shift et sur le canal avec shift, et identiques en entrée et en sortie (la LED d'un pad est à l'adresse de sa note, sur le canal du pad ; une note OUT sur le canal sans shift et une sur le canal avec shift sont toutes deux listées) :

| Pad | Mode 1 | Mode 2 | Mode 3 | Mode 4 |
|---|---|---|---|---|
| P1 | 0 (0x00) | 16 (0x10) | 96 (0x60) | 48 (0x30) |
| P2 | 1 (0x01) | 17 (0x11) | 97 (0x61) | 49 (0x31) |
| P3 | 2 (0x02) | 18 (0x12) | 98 (0x62) | 50 (0x32) |
| P4 | 3 (0x03) | 19 (0x13) | 99 (0x63) | 51 (0x33) |
| P5 | 4 (0x04) | 20 (0x14) | 100 (0x64) | 52 (0x34) |
| P6 | 5 (0x05) | 21 (0x15) | 101 (0x65) | 53 (0x35) |
| P7 | 6 (0x06) | 22 (0x16) | 102 (0x66) | 54 (0x36) |
| P8 | 7 (0x07) | 23 (0x17) | 103 (0x67) | 55 (0x37) |

Canaux : deck 1 sans shift `97`, avec shift `98` ; deck 2 sans shift `99`, avec shift `9A`. Les plages de notes par mode sont donc 0 à 7, 16 à 23, 96 à 103 et 48 à 55 : le mode est lisible dans la note, ce qui correspond au cas H de la règle R2 du contrat (modes gérés par la platine).

Sélection du mode : le PDF note (*3) « Press the [BEAT SYNC] button while holding the [SHIFT] button, Pad mode selection is enabled ». Dans ce mode de sélection, les pads 1 à 4 envoient (status `9n`, canal du deck 0 ou 1) : P1 note 0, P2 note 5, P3 note 1, P4 note 3, et la platine accepte les mêmes messages en OUT (`9n 00`, `9n 05`, `9n 01`, `9n 03`). Le PDF ne dit pas quel mode porte quelle paire (note de sélection, mode 1 à 4). Hypothèse, à vérifier au matériel : les notes de sélection 0, 5, 1, 3 des pads P1 à P4 correspondent aux modes 1 à 4 dans l'ordre des pads (la plage 0 à 7 étant le mode 1 par défaut).

## Messages sortants hors LED de bouton

| Message | Status | Data 1 | Data 2 | Rôle selon le PDF |
|---|---|---|---|---|
| LOADED (DECK 1) | `9F` | 0x00 (note 0) | 0x7F | Track Load Illumination |
| LOADED (DECK 2) | `9F` | 0x01 (note 1) | 0x7F | Track Load Illumination |
| Vinyl mode | `9n` (n = 0 ou 1) | 0x17 (note 23) | 0x00 off, 0x7F on | « Vinyl mode on/off », défaut : ON ; le PDF précise (*2) que le mode ne se change pas depuis la platine, seulement par ce message envoyé depuis l'application |

Le vinyl mode agit sur le CC du plateau du jog : CC 34 (0x22) quand il est actif, CC 35 (0x23) quand il est coupé. Il est actif par défaut ; un mapping qui lit CC 34 suppose donc qu'il n'a pas été coupé.

## LED : récapitulatif des adresses OUT du PDF

Les LED listées sont exactement celles de la colonne OUT des tableaux précédents : PLAY/PAUSE (0x0B ; 0x47 avec shift), CUE (0x0C ; 0x48 avec shift), BEAT SYNC (0x58 ; 0x78 pour l'appui long), HEADPHONE CUE CH (0x54 ; 0x39 avec shift), SMART FADER (`96` 0x01 ; `96` 0x09), MASTER (`96` 0x63 ; `96` 0x00), les 8 pads de chaque deck dans les quatre modes (mêmes notes que les entrées, sur le canal sans shift et sur le canal avec shift), les quatre messages de sélection de mode de pad, et LOADED. Aucune LED n'est listée pour SHIFT, les jogs, le tempo, les faders, l'EQ et le CFX. La valeur est 0x7F pour allumer et 0x00 pour éteindre. Le PDF ne décrit ni clignotement, ni luminosité intermédiaire, ni couleur de pad.

## Sysex, initialisation, keep-alive

Non trouvé avec : lecture complète des deux pages du PDF officiel (texte et rendu image), qui ne contiennent aucune section sysex, aucun message d'initialisation et aucune notion de keep-alive ; recherches web « DDJ-FLX2 List of MIDI Messages pdf », « "DDJ-FLX2" MIDI message list alphatheta software-info controller », « alphatheta DDJ-FLX2 support downloads "List of MIDI Messages" ». Le silence du PDF ne prouve pas que la platine n'attend pas de sysex : la décision R5 du contrat se prend sur le relevé MT5 (rafale de CC au démarrage de Mixxx).

## Contradictions et écarts avec le relevé de l'auteur

Comparaison avec un relevé antérieur (relevé du 2026-11-25).

1. Shift + BEAT SYNC. Le relevé note « shift + beat sync : note 42 ». Le PDF attribue la note 42 (0x2A) à l'appui long de BEAT SYNC sans shift, et donne la note 92 (0x5C) à shift + appui court. Le relevé a donc peut-être capté un appui long pendant que shift était tenu, ou la platine envoie la note 42 dans ce cas ; à trancher par le geste 14 de MT4 (beat sync maintenu) et un geste shift + beat sync bref. Conséquence : la règle R1c et `syncShift` du contrat reposent sur la note 42, alors que le PDF place le shift + appui court sur la note 92.
2. Shift + casque du deck 2. Le relevé note note 8 pour le deck 1 et note 7 pour le deck 2. Le PDF donne la note 8 pour les deux decks (canaux 0 et 1) et ne liste aucune note 7 sur les canaux de deck. La note 7 est, dans le PDF, la note du pad 8 en mode 1 sur un canal de pad : à revérifier au matériel.
3. Réserve sur la note 0 des canaux 0 et 1. Le relevé les attribue vraisemblablement au mode HOT CUE des pads. Le PDF les place dans la sélection de mode de pad (shift + beat sync tenus, puis pad 1 : status `9n`, note 0), pas dans un message de pad. Les gestes 08 à 11 de MT4 (shift + pad seul) ne sont donc peut-être pas ceux qui changent de mode : le PDF dit shift + beat sync + pad.
4. Shift + fader de voie. Le relevé note les notes 102 et 82 « aux deux bouts de course ». Le PDF distingue le départ du bas (notes 102 puis 93) et le retour en bas (note 82) ; la note 93 manque au relevé.
5. Jog, rotation du plateau. Le relevé donne le CC 34 seul ; le PDF ajoute le CC 35 quand le vinyl mode est coupé. Complément, pas contradiction.
6. Jog bord extérieur. Le relevé le dit « sans la note 54 » ; le PDF donne le CC 33 avec et sans shift. Accord.
7. Smart fader et Master, « à confirmer » dans le relevé. Confirmés par le PDF : canal 6 (0-based), SMART FADER note 1, MASTER note 99 ; le PDF ajoute les codes avec shift (9 et 0).
8. Pads. Le relevé ne couvre que la plage 0 à 7 (mode 1). Le PDF ajoute les plages des modes 2 à 4 (16 à 23, 96 à 103, 48 à 55). Accord sur les canaux (7, 8, 9, 10 en 0-based) et l'ordre des pads.

Tous les autres contrôles du relevé (play 11, cue 12, shift 63, shift + play 71, shift + cue 72, tempo CC 0 + 32, jog toucher 54 et 103, fader CC 19 + 51, EQ, CFX, crossfader CC 31 + 63, casque note 84, niveau master CC 8 + 40, niveau casque CC 13 + 45) sont identiques à ceux du PDF.
