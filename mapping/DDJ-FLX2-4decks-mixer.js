// DDJ-FLX2-4decks-mixer.js
// ****************************************************************************
// * Mapping Mixxx « DDJ-FLX2 4 decks (perso) », fichier mixer : fader de voie, EQ, CFX,
// * pré-écoute et FX SELECT sur le deck actif du côté.
// * Dérivé de Pioneer-DDJ-FLX4-script.js et Pioneer-DDJ-FLX4.midi.xml de Mixxx
// * Authors: Warker, nschloe, dj3730, jusko, Robert904
// * Licence : GPL version 2 ou ultérieure.
// ****************************************************************************
//
//  Contrat : CONTRAT.md. Tout passe par l'API du core : ce fichier ne nomme aucun deck.
//  Hors de ce fichier : crossfader en binding direct du XML ; niveaux master et casque non
//  branchés (réglage matériel, confirmé par l'auteur).

// Groupes qui portent l'EQ et le quick effect d'un deck (n de 1 à 4).
DDJFLX2.eqGroup = function(n) {
    return "[EqualizerRack1_[Channel" + n + "]_Effect1]";
};

DDJFLX2.quickGroup = function(n) {
    return "[QuickEffectRack1_[Channel" + n + "]]";
};

// Numéro de CC (MSB) -> paramètre de l'EQ, repris de controls.toml : aigus 0x07, médiums 0x0B, graves 0x0F.
DDJFLX2.eqParameter = {0x07: "parameter3", 0x0B: "parameter2", 0x0F: "parameter1"};

// Soft takeover posé par init sur les quatre decks pour chacun de ces couples.
DDJFLX2.declareAbsolute("volume");
Object.keys(DDJFLX2.eqParameter).forEach(function(cc) {
    DDJFLX2.declareAbsolute(DDJFLX2.eqParameter[cc], DDJFLX2.eqGroup);
});
DDJFLX2.declareAbsolute("super1", DDJFLX2.quickGroup);

//
// Entrées
//

DDJFLX2.volume = function(_channel, control, value, status, group) {
    DDJFLX2.absolute(group, "volume", DDJFLX2.hires(status, control, value));
};

DDJFLX2.eq = function(_channel, control, value, status, group) {
    const parameter = DDJFLX2.eqParameter[control >= 0x20 ? control - 0x20 : control];
    // Le MSB est gardé par hires même pour un numéro inconnu : seul le paramètre manque.
    const v = DDJFLX2.hires(status, control, value);
    if (parameter !== undefined) {
        DDJFLX2.absolute(group, parameter, v, DDJFLX2.eqGroup);
    }
};

DDJFLX2.cfx = function(_channel, control, value, status, group) {
    DDJFLX2.absolute(group, "super1", DDJFLX2.hires(status, control, value), DDJFLX2.quickGroup);
};

// Appui seul : la pré-écoute bascule sur le deck actif du côté. La LED suit le contrôle (watch).
DDJFLX2.pfl = function(_channel, _control, value, _status, group) {
    if (value !== 0x7F) {
        return;
    }
    const deck = DDJFLX2.deck(group);
    if (deck) {
        engine.setValue(deck, "pfl", !engine.getValue(deck, "pfl"));
    }
};

// Shift + casque : flèche gauche (canal 0) = preset précédent, flèche droite (canal 1) = suivant,
// sur le quick effect des deux decks actifs.
DDJFLX2.fxSelect = function(_channel, _control, value, _status, group) {
    const side = DDJFLX2.side(group);
    if (value !== 0x7F || !side) {
        return;
    }
    const key = side.index === 0 ? "prev_chain_preset" : "next_chain_preset";
    DDJFLX2.sides.forEach(function(s) {
        engine.setValue(DDJFLX2.quickGroup(DDJFLX2.deckNumber(s)), key, 1);
    });
};

//
// LED
//

DDJFLX2.watch("pfl", function(value, side) {
    DDJFLX2.led(side, "pfl", value);
});
