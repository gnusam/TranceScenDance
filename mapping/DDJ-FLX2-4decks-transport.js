// DDJ-FLX2-4decks-transport.js
// ****************************************************************************
// * Mapping Mixxx « DDJ-FLX2 4 decks (perso) », fichier transport : play, cue,
// * sync, tempo et jogs sur le deck actif du côté, avec leurs LED.
// * Dérivé de Pioneer-DDJ-FLX4-script.js et Pioneer-DDJ-FLX4.midi.xml de Mixxx
// * Authors: Warker, nschloe, dj3730, jusko, Robert904
// * Licence : GPL version 2 ou ultérieure.
// ****************************************************************************
//
//  Contrat : CONTRAT.md. Ce fichier n'écrit aucun groupe de deck : tout passe par l'API du core
//  (DDJFLX2.deck, deckNumber, momentary, absolute, watch, led). Handlers : play, cue, cueShift, sync,
//  syncLong, tempo, jogTurn, jogSearch, jogTouch. Pas de syncShift ni de playShift (CONTRAT.md).

// Constantes des jogs, reprises du script FLX4.
DDJFLX2.vinylMode = true;
DDJFLX2.jogAlpha = 1.0 / 8;
DDJFLX2.jogBeta = DDJFLX2.jogAlpha / 32;
DDJFLX2.fastSeekScale = 150;  // shift + jog : recherche rapide
DDJFLX2.bendScale = 0.8;      // jog sans toucher : pitch bend

// Jog touché, par côté : remis à zéro à la bascule, le relâchement qui suit n'écrit alors rien.
DDJFLX2.jogTouched = [false, false];

//
// Play, cue
//

DDJFLX2.play = function(_channel, _control, value, _status, group) {
    if (value === 0) {
        return;
    }
    const deck = DDJFLX2.deck(group);
    engine.setValue(deck, "play", engine.getValue(deck, "play") ? 0 : 1);
};

DDJFLX2.cue = function(_channel, _control, value, _status, group) {
    DDJFLX2.momentary(group, "cue_default", value);
};

DDJFLX2.cueShift = function(_channel, _control, value, _status, group) {
    DDJFLX2.momentary(group, "start_stop", value);
};

//
// Beat sync
//
// Le contrôleur envoie un message différent pour un appui court (sync) et un appui long (syncLong)
// du même bouton.
//

DDJFLX2.sync = function(_channel, _control, value, _status, group) {
    const deck = DDJFLX2.deck(group);
    if (value > 0 && engine.getValue(deck, "sync_enabled")) {
        engine.setValue(deck, "sync_enabled", 0);
        return;
    }
    DDJFLX2.momentary(group, "beatsync", value);
};

DDJFLX2.syncLong = function(_channel, _control, value, _status, group) {
    if (value && DDJFLX2.decisions.syncLong === "sync_lock") {
        engine.setValue(DDJFLX2.deck(group), "sync_enabled", 1);
    }
};

//
// Tempo
//
// L'option de tempo des préférences de deck de Mixxx décide du sens haut/bas de rate : le fader est
// donc inversé ici (comme le script FLX4) pour que l'écran et le fader bougent dans le même sens.
//

DDJFLX2.declareAbsolute("rate");

DDJFLX2.tempo = function(_channel, control, value, status, group) {
    const v = DDJFLX2.hires(status, control, value);
    if (v !== null) {
        // Centre exact : 0x2000 sur 0x3FFF donne 0.49997, on ramène à 0.5 pour que rate vaille 0.
        const centered = Math.abs(v - 0.5) < 1 / 0x3FFF ? 0.5 : v;
        DDJFLX2.absolute(group, "rate", 1 - centered);
    }
};

//
// Jogs
//

DDJFLX2.jogTurn = function(_channel, _control, value, _status, group) {
    // Centre à 64 : < 64 recule, > 64 avance.
    const newVal = value - 64;
    const deckNum = DDJFLX2.deckNumber(group);
    if (engine.isScratching(deckNum)) {
        engine.scratchTick(deckNum, newVal);
    } else {
        engine.setValue(DDJFLX2.deck(group), "jog", newVal * DDJFLX2.bendScale);
    }
};

DDJFLX2.jogSearch = function(_channel, _control, value, _status, group) {
    engine.setValue(DDJFLX2.deck(group), "jog", (value - 64) * DDJFLX2.fastSeekScale);
};

DDJFLX2.jogTouch = function(_channel, _control, value, _status, group) {
    const side = DDJFLX2.side(group);
    const deckNum = DDJFLX2.deckNumber(side);
    if (value !== 0 && DDJFLX2.vinylMode) {
        DDJFLX2.jogTouched[side.index] = true;
        engine.scratchEnable(deckNum, 720, 33 + 1 / 3, DDJFLX2.jogAlpha, DDJFLX2.jogBeta);
        return;
    }
    // Relâchement : sans appui mémorisé du côté (bascule entre-temps) ou hors scratch, rien à couper.
    if (DDJFLX2.jogTouched[side.index] && engine.isScratching(deckNum)) {
        engine.scratchDisable(deckNum);
    }
    DDJFLX2.jogTouched[side.index] = false;
};

//
// LED et bascule
//

DDJFLX2.watch("play_indicator", function(value, side) {
    DDJFLX2.led(side, "play", value);
});

DDJFLX2.watch("cue_indicator", function(value, side) {
    DDJFLX2.led(side, "cue", value);
});

DDJFLX2.watch("sync_enabled", function(value, side) {
    DDJFLX2.led(side, "sync", value);
});

// Le core coupe déjà le scratch du deck quitté ; l'état de jog du côté repart de zéro.
DDJFLX2.onToggle.push(function(side) {
    DDJFLX2.jogTouched[side.index] = false;
});
