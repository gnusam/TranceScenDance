// DDJ-FLX2-4decks-core.js
// ****************************************************************************
// * Mapping Mixxx « DDJ-FLX2 4 decks (perso) », fichier core : état par côté,
// * API commune aux fichiers transport, mixer et pads, bascule 4 decks, LED.
// * Dérivé de Pioneer-DDJ-FLX4-script.js et Pioneer-DDJ-FLX4.midi.xml de Mixxx
// * Authors: Warker, nschloe, dj3730, jusko, Robert904
// * Licence : GPL version 2 ou ultérieure.
// ****************************************************************************
//
//  Contrat : CONTRAT.md (API du core, règles R1 à R5). Table de vérité : controls.toml.
//  Le groupe XML ne dit que le côté : [Channel1] = platine gauche, [Channel2] = platine
//  droite. Le deck visé est [Channel1] ou [Channel3] à gauche, [Channel2] ou [Channel4]
//  à droite, selon side.layer.
//
//  Précisions hors contrat (à reporter dans CONTRAT.md si elles sont retenues) :
//      * DDJFLX2.sides : les deux objets côté, [gauche, droit].
//      * side, deck, deckNumber, led, padLed, sideTimer, stopSideTimers acceptent un
//        objet côté, son index (0 ou 1), "L" ou "R", ou un groupe ; undefined pour [Master].
//      * watch : mixxxGroup est le groupe de la connexion (groupOfDeck(n) ou le deck).
//      * padLed : padIndex de 0 à 7 (control & 0x07), écrit dans la plage du mode courant.
//      * sideTimer : timer répété ; fn rend false (ou lève une exception) pour s'arrêter ; un timer du même nom sur
//        le même côté est arrêté avant ; DDJFLX2.stopSideTimer(side, name) en arrête un seul.
//      * momentary : un relâchement sans appui mémorisé (appui avant init, ou relâché par
//        la bascule) n'écrit rien.
//      * absolute : v null (MSB seul d'un 14 bits) est ignoré. declareAbsolute(key, groupOfDeck),
//        appelé au chargement par les fichiers qui utilisent absolute, fait poser par init le soft
//        takeover des quatre decks pour chaque clé déclarée (sinon le premier absolute() le pose).
//      * Pendant le clignotement R4, led et padLed n'écrivent rien sur le côté : toutes ses
//        LED sont redessinées à la fin du clignotement. Hors du core, arrêter un timer par
//        stopSideTimer(side, name) : stopSideTimers pendant le clignotement saute ce redessin.

var DDJFLX2 = {};

// [decisions] de controls.toml (micro-tâche 6) : changer les deux ensemble.
DDJFLX2.decisions = {
    toggle: "shift_master",  // R1 : "shift_master", "shift_smart_fader" ou "smart_fader_both"
    padModes: "H",           // R2 : mode des pads lu dans la plage de notes (fichier pads)
    leds: "full",            // R3 : "full", "pads" ou "none"
    keepalive: false,        // R5 : sysex keep-alive du FLX4 et son timer de 200 ms
    syncLong: "sync_lock",   // sync seul maintenu (fichier transport)
};

// Renvoi de l'état des LED après init, en ms : la sortie MIDI n'est pas encore ouverte
// pendant init (mixxx.log du 2026-11-29 : « not open for output »). Délai à confirmer en MT10.
DDJFLX2.ledDelay = 500;

// R4 : période d'un clignotement des pads à la bascule (allumé puis éteint), en ms.
DDJFLX2.blinkPeriod = 150;

// LED de deck, recopiées de controls.toml (champ led) : [status, midino], jumeau shift compris.
DDJFLX2.ledTable = [
    {play: [[0x90, 0x0B], [0x90, 0x47]], cue: [[0x90, 0x0C], [0x90, 0x48]], sync: [[0x90, 0x58]], pfl: [[0x90, 0x54]]},
    {play: [[0x91, 0x0B], [0x91, 0x47]], cue: [[0x91, 0x0C], [0x91, 0x48]], sync: [[0x91, 0x58]], pfl: [[0x91, 0x54]]},
];

// Pads, recopiés de controls.toml ([[pad_range]]) : status sans et avec shift par côté, première
// note de chaque mode. La LED d'un pad est à l'adresse de sa note dans le mode courant (R2, R3).
DDJFLX2.padStatus = [[0x97, 0x98], [0x99, 0x9A]];
DDJFLX2.padFirst = {hotcue: 0x00, padfx: 0x10, loop: 0x60, sampler: 0x30};

// 14 bits : les deux CFX sont sur le status 0xB6 (controls.toml, cfx_l et cfx_r) ; les autres
// contrôles de deck sont sur 0xB0 (gauche) et 0xB1 (droit).
DDJFLX2.cfxSide = {0x17: 0, 0x18: 1};

// État par côté. shift et padMode sont l'état physique de la platine : la bascule n'y touche pas.
DDJFLX2.makeSide = function(index) {
    return {
        index: index,
        name: index === 0 ? "L" : "R",
        layer: 0,           // 0 : decks 1 et 2, 1 : decks 3 et 4
        shift: false,
        padMode: "hotcue",  // supposé au démarrage (CONTRAT.md, R2), non vérifié
        held: {},           // momentary : clé -> deck qui a reçu l'appui
        msb: {},            // hires : MSB mémorisés du côté
        timers: {},         // sideTimer : nom -> id de timer
    };
};

DDJFLX2.sides = [DDJFLX2.makeSide(0), DDJFLX2.makeSide(1)];
DDJFLX2.mixerMsb = {};  // hires des contrôles du mixer global

// Les fichiers transport, mixer et pads s'inscrivent ici au chargement, avant init.
DDJFLX2.onInit = [];
DDJFLX2.onToggle = [];
DDJFLX2.onRefresh = [];
DDJFLX2.onShutdown = [];

DDJFLX2.watches = [];      // {key, fn, groupOf}
DDJFLX2.absolutes = [];    // {key, groupOf}, soft takeover posé sur les quatre decks
DDJFLX2.absoluteIds = {};  // groupe du deck 1 + " " + clé -> entrée de absolutes
DDJFLX2.started = false;       // init a posé les connexions watch
DDJFLX2.outputReady = false;   // sortie MIDI ouverte : vrai au renvoi des LED après init
DDJFLX2.initTimer = 0;
DDJFLX2.keepAliveTimer = 0;
DDJFLX2.blinkTimer = "core.deckBlink";
DDJFLX2.unknownLeds = {};

//
// Côtés et decks
//

DDJFLX2.deckGroup = function(n) {
    return "[Channel" + n + "]";
};

// Numéro de deck (1 à 4) d'un groupe Mixxx, [EqualizerRack1_[ChannelN]_Effect1] et
// [QuickEffectRack1_[ChannelN]] compris ; 0 pour un groupe sans deck.
DDJFLX2.groupDeck = function(group) {
    for (let n = 1; n <= 4; n++) {
        if (String(group).indexOf(DDJFLX2.deckGroup(n)) !== -1) {
            return n;
        }
    }
    return 0;
};

DDJFLX2.side = function(group) {
    if (group !== null && typeof group === "object") {
        return group;
    }
    if (group === 0 || group === 1) {
        return DDJFLX2.sides[group];
    }
    if (group === "L" || group === "R") {
        return DDJFLX2.sides[group === "L" ? 0 : 1];
    }
    const n = DDJFLX2.groupDeck(group);
    return n ? DDJFLX2.sides[(n - 1) % 2] : undefined;
};

DDJFLX2.deckNumber = function(group) {
    const side = DDJFLX2.side(group);
    return side ? side.index + 1 + 2 * side.layer : 0;
};

DDJFLX2.deck = function(group) {
    const n = DDJFLX2.deckNumber(group);
    return n ? DDJFLX2.deckGroup(n) : undefined;
};

DDJFLX2.isActive = function(mixxxGroup) {
    const n = DDJFLX2.groupDeck(mixxxGroup);
    return n > 0 && DDJFLX2.deckNumber((n - 1) % 2) === n;
};

// Groupe d'une entrée watch ou absolute pour le deck n.
DDJFLX2.groupOf = function(entry, n) {
    return entry.groupOf ? entry.groupOf(n) : DDJFLX2.deckGroup(n);
};

// Appelle une fonction d'un autre fichier sans qu'une exception interrompe le core (une
// bascule à moitié faite) ; l'erreur reste dans mixxx.log, où check_mapping.py --stage log la voit.
// Une exception rend DDJFLX2.failed (marqueur distinct de tout retour de fn, undefined compris).
DDJFLX2.failed = {};
DDJFLX2.call = function(what, fn, args) {
    try {
        return fn.apply(null, args);
    } catch (e) {
        console.warn("DDJFLX2 uncaught in " + what + ": " + e);
        return DDJFLX2.failed;
    }
};

//
// Entrées
//

// Contrôles 14 bits : MSB puis LSB (MSB + 32). Le MSB est gardé, comme dans le script FLX4.
DDJFLX2.hires = function(status, control, value) {
    const base = control >= 0x20 ? control - 0x20 : control;
    const side = DDJFLX2.sides[status === 0xB6 ? DDJFLX2.cfxSide[base] : status & 0x0F];
    const store = side ? side.msb : DDJFLX2.mixerMsb;
    const key = status * 128 + base;
    if (control < 0x20) {
        store[key] = value;
        return null;
    }
    if (store[key] === undefined) {
        return null;
    }
    return ((store[key] << 7) + value) / 0x3FFF;
};

DDJFLX2.momentary = function(group, key, value) {
    const side = DDJFLX2.side(group);
    if (!side) {
        return;
    }
    if (value) {
        const deck = DDJFLX2.deck(side);
        side.held[key] = deck;
        engine.setValue(deck, key, 1);
        return;
    }
    const held = side.held[key];
    delete side.held[key];
    if (held) {
        engine.setValue(held, key, 0);
    }
};

DDJFLX2.enableSoftTakeover = function(entry) {
    for (let n = 1; n <= 4; n++) {
        engine.softTakeover(DDJFLX2.groupOf(entry, n), entry.key, true);
    }
};

// Déclare un contrôle absolu au chargement (comme watch) : init pose le soft takeover sur les quatre
// decks, avant tout message. Sans déclaration, le premier absolute() l'enregistre (repli).
DDJFLX2.declareAbsolute = function(key, groupOfDeck) {
    const entry = {key: key, groupOf: groupOfDeck};
    const id = DDJFLX2.groupOf(entry, 1) + " " + key;
    if (DDJFLX2.absoluteIds[id]) {
        return DDJFLX2.absoluteIds[id];
    }
    DDJFLX2.absoluteIds[id] = entry;
    DDJFLX2.absolutes.push(entry);
    if (DDJFLX2.started) {
        DDJFLX2.enableSoftTakeover(entry);
    }
    return entry;
};

DDJFLX2.absolute = function(group, key, v, groupOfDeck) {
    const n = DDJFLX2.deckNumber(group);
    if (!n || v === null || v === undefined) {
        return;
    }
    const entry = DDJFLX2.declareAbsolute(key, groupOfDeck);
    engine.setParameter(DDJFLX2.groupOf(entry, n), key, v);
};

//
// Sorties : connexions et LED
//

DDJFLX2.connectDeck = function(entry, n) {
    const group = DDJFLX2.groupOf(entry, n);
    const side = DDJFLX2.sides[(n - 1) % 2];
    // Une clé fausse ne doit jamais interrompre init : l'échec est signalé et le watch suivant continue.
    try {
        engine.makeConnection(group, entry.key, function(value) {
            // Filtre du core : jamais d'appel pour un deck inactif de son côté.
            if (DDJFLX2.deckNumber(side) === n) {
                DDJFLX2.call("watch " + entry.key, entry.fn, [value, side, group, entry.key]);
            }
        });
    } catch (e) {
        console.warn("DDJFLX2 connect KO " + group + " " + entry.key);
    }
};

DDJFLX2.connect = function(entry) {
    for (let n = 1; n <= 4; n++) {
        DDJFLX2.connectDeck(entry, n);
    }
};

// Avant init, l'inscription est seulement mémorisée : init connecte une fois les quatre decks créés.
DDJFLX2.watch = function(key, fn, groupOfDeck) {
    const entry = {key: key, fn: fn, groupOf: groupOfDeck};
    DDJFLX2.watches.push(entry);
    if (DDJFLX2.started) {
        DDJFLX2.connect(entry);
    }
};

DDJFLX2.send = function(status, midino, on) {
    if (DDJFLX2.outputReady) {
        midi.sendShortMsg(status, midino, on ? 0x7F : 0x00);
    }
};

DDJFLX2.blinking = function(side) {
    return side.timers[DDJFLX2.blinkTimer] !== undefined;
};

DDJFLX2.led = function(side, ledName, on) {
    side = DDJFLX2.side(side);
    if (!side || DDJFLX2.decisions.leds !== "full" || DDJFLX2.blinking(side)) {
        return;
    }
    const table = DDJFLX2.ledTable[side.index];
    if (!Object.prototype.hasOwnProperty.call(table, ledName)) {
        if (!DDJFLX2.unknownLeds[ledName]) {
            DDJFLX2.unknownLeds[ledName] = true;
            console.warn("DDJFLX2 LED inconnue : " + ledName);
        }
        return;
    }
    table[ledName].forEach(function(a) {
        DDJFLX2.send(a[0], a[1], on);
    });
};

DDJFLX2.padAddress = function(side, padIndex, shift) {
    const first = DDJFLX2.padFirst[side.padMode];
    return [DDJFLX2.padStatus[side.index][shift ? 1 : 0], (first === undefined ? DDJFLX2.padFirst.hotcue : first) + padIndex];
};

DDJFLX2.padLed = function(side, padIndex, shift, on) {
    side = DDJFLX2.side(side);
    if (!side || DDJFLX2.decisions.leds === "none" || DDJFLX2.blinking(side) || !(padIndex >= 0 && padIndex < 8)) {
        return;
    }
    const a = DDJFLX2.padAddress(side, padIndex, shift);
    DDJFLX2.send(a[0], a[1], on);
};

// Les 8 pads du côté, sans et avec shift (le jumeau shift s'affiche shift tenu), sans filtre.
DDJFLX2.drawPads = function(side, on) {
    for (let i = 0; i < 8; i++) {
        const plain = DDJFLX2.padAddress(side, i, false);
        const shifted = DDJFLX2.padAddress(side, i, true);
        DDJFLX2.send(plain[0], plain[1], on);
        DDJFLX2.send(shifted[0], shifted[1], on);
    }
};

// Rejoue les watch du deck actif du côté, puis onRefresh.
DDJFLX2.refresh = function(side) {
    side = DDJFLX2.side(side);
    const n = DDJFLX2.deckNumber(side);
    DDJFLX2.watches.forEach(function(entry) {
        const group = DDJFLX2.groupOf(entry, n);
        DDJFLX2.call("watch " + entry.key, entry.fn, [engine.getValue(group, entry.key), side, group, entry.key]);
    });
    DDJFLX2.onRefresh.forEach(function(fn) {
        DDJFLX2.call("onRefresh", fn, [side]);
    });
};

//
// Timers
//

DDJFLX2.stopSideTimer = function(side, name) {
    side = DDJFLX2.side(side);
    if (side && side.timers[name] !== undefined) {
        engine.stopTimer(side.timers[name]);
        delete side.timers[name];
    }
};

DDJFLX2.stopSideTimers = function(side) {
    side = DDJFLX2.side(side);
    if (side) {
        Object.keys(side.timers).forEach(function(name) {
            DDJFLX2.stopSideTimer(side, name);
        });
    }
};

DDJFLX2.sideTimer = function(side, name, ms, fn) {
    side = DDJFLX2.side(side);
    if (!side) {
        return 0;
    }
    DDJFLX2.stopSideTimer(side, name);
    const id = engine.beginTimer(ms, function() {
        // fn rend false pour s'arrêter ; une exception arrête aussi le timer (sinon elle se répéterait).
        const r = DDJFLX2.call("sideTimer " + name, fn, [side]);
        if ((r === false || r === DDJFLX2.failed) && side.timers[name] === id) {
            DDJFLX2.stopSideTimer(side, name);
        }
    });
    if (id) {
        side.timers[name] = id;
    }
    return id;
};

//
// Bascule 4 decks
//

// R4 : les 8 pads clignotent count fois, puis toutes les LED du côté reprennent l'état du deck visé.
DDJFLX2.blink = function(side, count) {
    if (DDJFLX2.decisions.leds === "none") {
        return;
    }
    let step = 0;
    DDJFLX2.drawPads(side, true);
    DDJFLX2.sideTimer(side, DDJFLX2.blinkTimer, DDJFLX2.blinkPeriod / 2, function() {
        step++;
        if (step < 2 * count) {
            DDJFLX2.drawPads(side, step % 2 === 0);
            return true;
        }
        DDJFLX2.stopSideTimer(side, DDJFLX2.blinkTimer);
        DDJFLX2.refresh(side);
        return true;
    });
};

DDJFLX2.toggleSide = function(side) {
    const oldNumber = DDJFLX2.deckNumber(side);
    const oldGroup = DDJFLX2.deckGroup(oldNumber);
    // Un jog touché ne laisse pas le deck quitté en scratch.
    if (engine.isScratching(oldNumber)) {
        engine.scratchDisable(oldNumber);
    }
    // Un bouton maintenu est relâché ici sur le deck quitté ; son relâchement physique n'écrira rien.
    Object.keys(side.held).forEach(function(key) {
        if (side.held[key] === oldGroup) {
            engine.setValue(oldGroup, key, 0);
        }
        delete side.held[key];
    });
    DDJFLX2.stopSideTimers(side);
    side.msb = {};
    side.layer = 1 - side.layer;
    const newNumber = DDJFLX2.deckNumber(side);
    const newGroup = DDJFLX2.deckGroup(newNumber);
    DDJFLX2.absolutes.forEach(function(entry) {
        engine.softTakeoverIgnoreNextValue(DDJFLX2.groupOf(entry, newNumber), entry.key);
    });
    DDJFLX2.onToggle.forEach(function(fn) {
        DDJFLX2.call("onToggle", fn, [side, oldGroup, newGroup]);
    });
    DDJFLX2.blink(side, newNumber > 2 ? 3 : 1);
    // Pendant le clignotement led et padLed n'écrivent rien : le redessin des LED vient de la fin du
    // blink. Ce refresh ne sert donc aux LED que lorsque leds vaut "none" (pas de blink) ; il rejoue
    // aussi les effets hors LED des watch et des onRefresh sur le nouveau deck.
    DDJFLX2.refresh(side);
    console.info("DDJFLX2 side " + side.name + " -> " + newGroup);
};

// R1 : shift + MASTER (ou shift + SMART FADER) bascule chaque côté dont le shift est tenu, aucun
// sans shift ; "smart_fader_both" bascule les deux côtés.
DDJFLX2.deckToggle = function(_channel, _control, value, _status, _group) {
    if (value !== 0x7F) {
        return;
    }
    const both = DDJFLX2.decisions.toggle === "smart_fader_both";
    DDJFLX2.sides.forEach(function(side) {
        if (both || side.shift) {
            DDJFLX2.toggleSide(side);
        }
    });
};

DDJFLX2.shiftPressed = function(_channel, _control, value, _status, group) {
    const side = DDJFLX2.side(group);
    if (side) {
        side.shift = value === 0x7F;
    }
};

//
// Pont avec le Launch Control XL
//
// Chaque contrôleur a son propre moteur de script : l'état passe par deux contrôles d'unités d'effet
// inutilisées. LCXL_STATE (écrit ici) vaut (couche gauche + 2 * couche droite) / 3 ; LCXL_REQUEST
// (écrit par le LCXL) vaut n / 4 pour demander le deck n sur le côté qui le porte, puis est remis à 0.
//

DDJFLX2.bridgeState = {group: "[EffectRack1_EffectUnit4]", key: "super1"};
DDJFLX2.bridgeRequest = {group: "[EffectRack1_EffectUnit3]", key: "super1"};

DDJFLX2.publishLayers = function() {
    const value = (DDJFLX2.sides[0].layer + 2 * DDJFLX2.sides[1].layer) / 3;
    engine.setValue(DDJFLX2.bridgeState.group, DDJFLX2.bridgeState.key, value);
};

DDJFLX2.onBridgeRequest = function(value) {
    const n = Math.round(value * 4);
    if (n < 1 || n > 4) {
        return;
    }
    const side = DDJFLX2.sides[(n - 1) % 2];
    if (side.layer !== (n > 2 ? 1 : 0)) {
        DDJFLX2.toggleSide(side);
    }
    engine.setValue(DDJFLX2.bridgeRequest.group, DDJFLX2.bridgeRequest.key, 0);
};

DDJFLX2.onToggle.push(DDJFLX2.publishLayers);
DDJFLX2.onInit.push(function() {
    engine.setValue(DDJFLX2.bridgeRequest.group, DDJFLX2.bridgeRequest.key, 0);
    DDJFLX2.publishLayers();
    engine.makeConnection(DDJFLX2.bridgeRequest.group, DDJFLX2.bridgeRequest.key, DDJFLX2.onBridgeRequest);
});

//
// Init et shutdown
//

// R5 : sysex du script FLX4 (rétro-ingénierie Wireshark), envoyé seulement si decisions.keepalive.
DDJFLX2.sendKeepAlive = function() {
    midi.sendSysexMsg([0xF0, 0x00, 0x40, 0x05, 0x00, 0x00, 0x04, 0x05, 0x00, 0x50, 0x02, 0xf7], 12);
};

DDJFLX2.init = function() {
    if (engine.getValue("[App]", "num_decks") < 4) {
        engine.setValue("[App]", "num_decks", 4);
    }
    engine.setValue("[Skin]", "show_4decks", 1);
    engine.setValue("[Channel3]", "orientation", 0);
    engine.setValue("[Channel4]", "orientation", 2);

    DDJFLX2.absolutes.forEach(DDJFLX2.enableSoftTakeover);
    DDJFLX2.watches.forEach(DDJFLX2.connect);
    DDJFLX2.started = true;

    if (DDJFLX2.decisions.keepalive) {
        DDJFLX2.keepAliveTimer = engine.beginTimer(200, DDJFLX2.sendKeepAlive);
        DDJFLX2.sendKeepAlive();
    }

    DDJFLX2.onInit.forEach(function(fn) {
        DDJFLX2.call("onInit", fn, []);
    });
    DDJFLX2.sides.forEach(DDJFLX2.refresh);

    // Les LED écrites pendant init sont perdues : l'état est renvoyé une fois la sortie ouverte.
    DDJFLX2.initTimer = engine.beginTimer(DDJFLX2.ledDelay, function() {
        DDJFLX2.initTimer = 0;
        DDJFLX2.outputReady = true;
        DDJFLX2.sides.forEach(DDJFLX2.refresh);
    }, true);

    console.info("DDJFLX2 init ok");
};

DDJFLX2.shutdown = function() {
    DDJFLX2.onShutdown.forEach(function(fn) {
        DDJFLX2.call("onShutdown", fn, []);
    });
    DDJFLX2.sides.forEach(DDJFLX2.stopSideTimers);
    if (DDJFLX2.initTimer) {
        engine.stopTimer(DDJFLX2.initTimer);
        DDJFLX2.initTimer = 0;
    }
    if (DDJFLX2.keepAliveTimer) {
        engine.stopTimer(DDJFLX2.keepAliveTimer);
        DDJFLX2.keepAliveTimer = 0;
    }

    // Toutes les LED connues éteintes : LED de deck et pads des quatre modes, sans et avec shift.
    DDJFLX2.outputReady = true;
    DDJFLX2.sides.forEach(function(side) {
        const table = DDJFLX2.ledTable[side.index];
        Object.keys(table).forEach(function(name) {
            table[name].forEach(function(a) {
                DDJFLX2.send(a[0], a[1], false);
            });
        });
        DDJFLX2.padStatus[side.index].forEach(function(status) {
            Object.keys(DDJFLX2.padFirst).forEach(function(mode) {
                for (let i = 0; i < 8; i++) {
                    DDJFLX2.send(status, DDJFLX2.padFirst[mode] + i, false);
                }
            });
        });
    });
};
