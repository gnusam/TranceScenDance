// Launch Control XL 4 decks (perso) : boutons Track Focus et Track Control, template usine 9 (canal 9).
// Track Focus : choisit le deck piloté par la DDJ-FLX2 ; Track Control : play/pause du deck ; LED Focus
// allumée sur les decks actifs de la FLX2, LED Control allumée sur les decks en lecture.
// Colonnes dans l'ordre d'affichage de la skin : decks 3, 1, 2, 4.
// Les deux contrôleurs ont chacun leur moteur de script : l'état actif de la FLX2 arrive par une unité
// d'effet inutilisée (voir le pont dans DDJ-FLX2-4decks-core.js).
// Licence : GNU General Public License version 2 ou ultérieure.
var LCXL = {};

LCXL.focusDeck = {41: 3, 42: 1, 43: 2, 44: 4};
LCXL.playDeck = {73: 3, 74: 1, 75: 2, 76: 4};
LCXL.state = {group: "[EffectRack1_EffectUnit4]", key: "super1"};
LCXL.request = {group: "[EffectRack1_EffectUnit3]", key: "super1"};
LCXL.NOTE_ON = 0x98;
LCXL.GREEN = 0x3C;
LCXL.RED = 0x0F;
LCXL.OFF = 0x0C;
LCXL.ledDelay = 500;

LCXL.active = {};   // deck -> vrai s'il est actif sur la FLX2

LCXL.led = function(note, colour) {
    midi.sendShortMsg(LCXL.NOTE_ON, note, colour);
};

LCXL.paint = function() {
    Object.keys(LCXL.focusDeck).forEach(function(note) {
        LCXL.led(Number(note), LCXL.active[LCXL.focusDeck[note]] ? LCXL.GREEN : LCXL.OFF);
    });
    Object.keys(LCXL.playDeck).forEach(function(note) {
        const playing = engine.getValue("[Channel" + LCXL.playDeck[note] + "]", "play");
        LCXL.led(Number(note), playing ? LCXL.RED : LCXL.OFF);
    });
};

LCXL.onState = function(value) {
    const layers = Math.round(value * 3);
    LCXL.active = {};
    LCXL.active[1 + 2 * (layers & 1)] = true;
    LCXL.active[2 + 2 * ((layers >> 1) & 1)] = true;
    LCXL.paint();
};

// Boutons des colonnes 5-8 : Track Focus double la boucle, Track Control la divise par 2 (de 1/32 à 32
// temps) ; sans boucle en cours, l'un ou l'autre en lance une de 4 temps ; les deux ensemble en sortent.
LCXL.loopUp = {57: 3, 58: 1, 59: 2, 60: 4};
LCXL.loopDown = {89: 3, 90: 1, 91: 2, 92: 4};
LCXL.loopHeld = {};   // note -> vrai tant que le bouton est enfoncé

LCXL.loopButton = function(_channel, control, value, status) {
    const up = LCXL.loopUp[control] !== undefined;
    const deck = up ? LCXL.loopUp[control] : LCXL.loopDown[control];
    if (!deck) {
        return;
    }
    const pressed = (status & 0xF0) === 0x90 && value > 0;
    LCXL.loopHeld[control] = pressed;
    if (!pressed) {
        return;
    }
    const group = "[Channel" + deck + "]";
    const pulse = function(key) {
        engine.setValue(group, key, 1);
        engine.setValue(group, key, 0);
    };
    const looping = engine.getValue(group, "loop_enabled");
    if (LCXL.loopHeld[up ? control + 32 : control - 32]) {
        if (looping) {
            pulse("reloop_toggle");
        }
        return;
    }
    if (!looping) {
        engine.setValue(group, "beatloop_size", 4);
        pulse("beatloop_activate");
        return;
    }
    const size = engine.getValue(group, "beatloop_size") * (up ? 2 : 0.5);
    engine.setValue(group, "beatloop_size", Math.max(0.03125, Math.min(32, size)));
};

LCXL.focus = function(_channel, control, value) {
    const deck = LCXL.focusDeck[control];
    if (deck && value > 0) {
        // 0 puis n/4 : une même demande répétée doit quand même changer la valeur.
        engine.setValue(LCXL.request.group, LCXL.request.key, 0);
        engine.setValue(LCXL.request.group, LCXL.request.key, deck / 4);
    }
};

LCXL.play = function(_channel, control, value) {
    const deck = LCXL.playDeck[control];
    if (deck && value > 0) {
        const group = "[Channel" + deck + "]";
        engine.setValue(group, "play", !engine.getValue(group, "play"));
    }
};

LCXL.init = function() {
    for (let n = 1; n <= 4; n++) {
        engine.makeConnection("[Channel" + n + "]", "play", LCXL.paint);
    }
    engine.makeConnection(LCXL.state.group, LCXL.state.key, LCXL.onState);
    LCXL.onState(engine.getValue(LCXL.state.group, LCXL.state.key));
    // Les LED écrites pendant init sont perdues : état renvoyé une fois la sortie ouverte.
    LCXL.initTimer = engine.beginTimer(LCXL.ledDelay, function() {
        LCXL.initTimer = 0;
        LCXL.paint();
    }, true);
};

LCXL.shutdown = function() {
    if (LCXL.initTimer) {
        engine.stopTimer(LCXL.initTimer);
    }
    Object.keys(LCXL.focusDeck).concat(Object.keys(LCXL.playDeck)).forEach(function(note) {
        LCXL.led(Number(note), LCXL.OFF);
    });
};
