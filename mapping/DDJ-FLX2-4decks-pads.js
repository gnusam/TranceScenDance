// DDJ-FLX2-4decks-pads.js
// ****************************************************************************
// * Mapping Mixxx « DDJ-FLX2 4 decks (perso) », fichier pads : gestion des modes
// * (R2, cas H : la platine gère le mode) et mode HOT CUE.
// * Dérivé de Pioneer-DDJ-FLX4-script.js et Pioneer-DDJ-FLX4.midi.xml de Mixxx
// * Authors: Warker, nschloe, dj3730, jusko, Robert904
// * Licence : GPL version 2 ou ultérieure.
// ****************************************************************************
//
//  Contrat : CONTRAT.md. Handlers : padPressed (entrée unique des 16 plages de pads, répartition
//  par mode) et padModeSelect (shift + sync court puis pad 1 à 4, canal du deck).
//
//  Point d'extension (MT14 : loop, sampler, padfx) : remplacer les deux entrées du mode dans
//      DDJFLX2.pads[mode]     = function(side, index, shift, value)  appui ou relâchement du pad
//      DDJFLX2.padsDraw[mode] = function(side)                       dessine les 8 pads du mode
//  et inscrire les watch et onRefresh du mode, qui n'écrivent la LED que si side.padMode vaut le mode.

// Notes de sélection du mode (canal du deck, controls.toml : padmode_*) : mode de la platine.
DDJFLX2.padModeNote = {0x00: "hotcue", 0x05: "padfx", 0x01: "loop", 0x03: "sampler"};

// Un appui de pad par mode ; side est l'objet côté, index va de 0 à 7, shift vient du statut du message.
DDJFLX2.pads = {
    hotcue: function(side, index, shift, value) {
        const n = index + 1;
        if (!value) {
            // Le relâchement lâche les deux fonctions : le shift a pu être relâché avant le pad.
            DDJFLX2.momentary(side, "hotcue_" + n + "_activate", 0);
            DDJFLX2.momentary(side, "hotcue_" + n + "_clear", 0);
            return;
        }
        DDJFLX2.momentary(side, "hotcue_" + n + (shift ? "_clear" : "_activate"), value);
    },
    padfx: function(side, index, _shift, value) {
        if (value) {
            const target = DDJFLX2.padfxTarget(side, index);
            script.toggleControl(target[0], target[1]);
        }
    },
    loop: function(side, index, shift, value) {
        const plainKey = "beatloop_" + DDJFLX2.loopSizes[index] + "_toggle";
        const shiftKey = "beatloop_" + DDJFLX2.loopSizesShift[index] + "_toggle";
        if (!value) {
            // Le relâchement lâche les deux tailles : le shift a pu être relâché avant le pad.
            DDJFLX2.momentary(side, plainKey, 0);
            DDJFLX2.momentary(side, shiftKey, 0);
            return;
        }
        DDJFLX2.momentary(side, shift ? shiftKey : plainKey, value);
    },
    sampler: function(side, index, shift, value) {
        DDJFLX2.samplerPressed(side, index, shift, value);
    },
};

// Dessin des 8 pads d'un mode, sans et avec shift (le jumeau shift s'affiche shift tenu).
DDJFLX2.padsDraw = {
    hotcue: function(side) {
        const deck = DDJFLX2.deck(side);
        for (let i = 0; i < 8; i++) {
            DDJFLX2.hotcueLed(side, i, engine.getValue(deck, "hotcue_" + (i + 1) + "_status"));
        }
    },
    padfx: function(side) {
        for (let i = 0; i < 8; i++) {
            const target = DDJFLX2.padfxTarget(side, i);
            DDJFLX2.padPair(side, i, engine.getValue(target[0], target[1]));
        }
    },
    loop: function(side) {
        const deck = DDJFLX2.deck(side);
        for (let i = 0; i < 8; i++) {
            DDJFLX2.padLed(side, i, false, !!engine.getValue(deck, "beatloop_" + DDJFLX2.loopSizes[i] + "_enabled"));
            DDJFLX2.padLed(side, i, true, !!engine.getValue(deck, "beatloop_" + DDJFLX2.loopSizesShift[i] + "_enabled"));
        }
    },
    sampler: function(side) {
        for (let i = 0; i < 8; i++) {
            DDJFLX2.samplerLed(side, i);
        }
    },
};

// Un pad et son jumeau shift, allumés ou éteints ensemble (le jumeau s'affiche shift tenu).
DDJFLX2.padPair = function(side, index, on) {
    DDJFLX2.padLed(side, index, false, !!on);
    DDJFLX2.padLed(side, index, true, !!on);
};

DDJFLX2.hotcueLed = function(side, index, status) {
    DDJFLX2.padLed(side, index, false, status > 0);
    DDJFLX2.padLed(side, index, true, status > 0);
};

// Redessine les pads du côté pour son mode courant (padLed n'écrit rien pendant le clignotement R4).
DDJFLX2.padsRedraw = function(side) {
    side = DDJFLX2.side(side);
    const draw = DDJFLX2.padsDraw[side.padMode];
    if (draw) {
        draw(side);
    }
};

// Change le mode du côté : les LED de l'ancienne plage s'éteignent, celles de la nouvelle se dessinent.
DDJFLX2.padsSetMode = function(side, mode) {
    if (side.padMode !== mode) {
        DDJFLX2.drawPads(side, false);
        side.padMode = mode;
    }
    DDJFLX2.padsRedraw(side);
};

// Mode d'une note de pad d'après sa plage (R2, cas H), undefined hors plage.
DDJFLX2.padNoteMode = function(control) {
    return Object.keys(DDJFLX2.padFirst).filter(function(mode) {
        return control >= DDJFLX2.padFirst[mode] && control < DDJFLX2.padFirst[mode] + 8;
    })[0];
};

DDJFLX2.padPressed = function(_channel, control, value, status, group) {
    // Côté et shift du statut (0x97 et 0x98 à gauche, 0x99 et 0x9A à droite), le groupe en repli.
    let side = DDJFLX2.side(group);
    let shift = false;
    DDJFLX2.padStatus.forEach(function(pair, i) {
        if (pair.indexOf(status) !== -1) {
            side = DDJFLX2.sides[i];
            shift = status === pair[1];
        }
    });
    const mode = DDJFLX2.padNoteMode(control);
    if (!side || mode === undefined) {
        return;
    }
    // La note dit le mode : le script le suit même si le mode de départ était faux.
    if (side.padMode !== mode) {
        DDJFLX2.padsSetMode(side, mode);
    }
    DDJFLX2.pads[mode](side, control & 0x07, shift, value);
};

// Shift + sync court puis pad N : la platine change de mode et le dit par cette note (note on seul).
DDJFLX2.padModeSelect = function(_channel, control, value, _status, group) {
    const side = DDJFLX2.side(group);
    const mode = DDJFLX2.padModeNote[control];
    if (!side || mode === undefined || !value) {
        return;
    }
    DDJFLX2.padsSetMode(side, mode);
};

// LED des hot cues : seulement si le mode du côté est HOT CUE.
for (let n = 1; n <= 8; n++) {
    DDJFLX2.watch("hotcue_" + n + "_status", (function(index) {
        return function(value, side) {
            if (side.padMode === "hotcue") {
                DDJFLX2.hotcueLed(side, index, value);
            }
        };
    })(n - 1));
}

//
// Mode LOOP : beatloop_X_toggle, un pad par taille ; X de 0.25 à 32, et de 1/32 à 4 avec shift
//

DDJFLX2.loopSizes = [0.25, 0.5, 1, 2, 4, 8, 16, 32];

DDJFLX2.loopSizesShift = [0.03125, 0.0625, 0.125, 0.25, 0.5, 1, 2, 4];

// Une LED par taille : le pad suit loopSizes, son jumeau shift suit loopSizesShift.
[DDJFLX2.loopSizes, DDJFLX2.loopSizesShift].forEach(function(sizes, row) {
    sizes.forEach(function(size, index) {
        DDJFLX2.watch("beatloop_" + size + "_enabled", function(value, side) {
            if (side.padMode === "loop") {
                DDJFLX2.padLed(side, index, row === 1, !!value);
            }
        });
    });
});

//
// Mode PAD FX : pads 1 à 3 et 5 à 7 = enabled des effets 1 à 3 des unités 1 et 2 ; pads 4 et 8 =
// envoi du deck actif vers l'unité 1 ou 2. Les effets sont globaux dans Mixxx : les decks 3 et 4
// pilotent les mêmes effets que les decks 1 et 2, seul l'envoi suit le deck actif du côté.
//

// [groupe, clé] du pad : le deck de l'envoi est relu à chaque appel (bascule 4 decks).
DDJFLX2.padfxTarget = function(side, index) {
    const unit = "[EffectRack1_EffectUnit" + (index < 4 ? 1 : 2);
    const slot = index % 4;
    if (slot < 3) {
        return [unit + "_Effect" + (slot + 1) + "]", "enabled"];
    }
    return [unit + "]", "group_" + DDJFLX2.deck(side) + "_enable"];
};

for (let unit = 1; unit <= 2; unit++) {
    for (let slot = 0; slot < 3; slot++) {
        DDJFLX2.watch("enabled", (function(index) {
            return function(value, side) {
                if (side.padMode === "padfx") {
                    DDJFLX2.padPair(side, index, value);
                }
            };
        })((unit - 1) * 4 + slot), (function(group) {
            return function(_n) {
                return group;
            };
        })("[EffectRack1_EffectUnit" + unit + "_Effect" + (slot + 1) + "]"));
    }
}

// Le nom de la clé d'envoi porte le deck : une connexion par couple (unité, deck), le deck de
// la connexion doit être l'actif de son côté pour que la LED soit écrite.
DDJFLX2.onInit.push(function() {
    for (let unit = 1; unit <= 2; unit++) {
        for (let n = 1; n <= 4; n++) {
            const group = "[EffectRack1_EffectUnit" + unit + "]";
            const key = "group_" + DDJFLX2.deckGroup(n) + "_enable";
            try {
                engine.makeConnection(group, key, function(value) {
                    const side = DDJFLX2.sides[(n - 1) % 2];
                    if (side.padMode === "padfx" && DDJFLX2.deckNumber(side) === n) {
                        DDJFLX2.padPair(side, (unit - 1) * 4 + 3, value);
                    }
                });
            } catch (e) {
                console.warn("DDJFLX2 connect KO " + group + " " + key);
            }
        }
    }
});

//
// Mode SAMPLER : samplers 1 à 8 sous les pads gauches, 9 à 16 sous les pads droits. Les samplers
// sont globaux dans Mixxx : le sampler d'un pad ne dépend pas du deck actif (decks 3 et 4 compris).
//

DDJFLX2.samplerCount = 16;
DDJFLX2.samplerHeld = {};  // numéro de sampler -> [groupe, clé] tenu par l'appui en cours

DDJFLX2.samplerGroup = function(side, index) {
    return "[Sampler" + (side.index * 8 + index + 1) + "]";
};

// Appui : lire ou charger (shift : arrêter ou éjecter), comme samplerPadPressed et samplerPadShiftPressed
// du script FLX4. Le relâchement remet à 0 la clé posée à l'appui, quel que soit l'état du sampler alors.
DDJFLX2.samplerPressed = function(side, index, shift, value) {
    const group = DDJFLX2.samplerGroup(side, index);
    const id = side.index * 8 + index;
    if (!value) {
        const held = DDJFLX2.samplerHeld[id];
        delete DDJFLX2.samplerHeld[id];
        if (held) {
            engine.setValue(held[0], held[1], 0);
        }
        return;
    }
    let key = "";
    if (shift) {
        key = engine.getValue(group, "play") ? "cue_gotoandstop" : (engine.getValue(group, "track_loaded") ? "eject" : "");
    } else {
        key = engine.getValue(group, "track_loaded") ? "cue_gotoandplay" : "LoadSelectedTrack";
    }
    if (key) {
        DDJFLX2.samplerHeld[id] = [group, key];
        engine.setValue(group, key, 1);
    }
};

// LED d'un pad de sampler : allumée si un morceau est chargé, clignotante (250 ms, comme le script FLX4)
// pendant la lecture. N'écrit que si le mode du côté est SAMPLER ; le timer s'arrête de lui-même sinon.
DDJFLX2.samplerLed = function(side, index) {
    side = DDJFLX2.side(side);
    if (side.padMode !== "sampler") {
        return;
    }
    const group = DDJFLX2.samplerGroup(side, index);
    const loaded = engine.getValue(group, "track_loaded") > 0;
    const name = "pads.sampler" + index;
    DDJFLX2.padPair(side, index, loaded);
    if (!loaded || !engine.getValue(group, "play")) {
        DDJFLX2.stopSideTimer(side, name);
        return;
    }
    let on = true;
    DDJFLX2.sideTimer(side, name, 250, function() {
        if (side.padMode !== "sampler") {
            return false;
        }
        const playing = engine.getValue(group, "play") > 0;
        on = playing ? !on : true;
        DDJFLX2.padPair(side, index, on);
        return playing;
    });
};

// 16 samplers (le défaut de Mixxx est 4 ou 8) et leurs connexions, faites une fois les groupes créés.
DDJFLX2.onInit.push(function() {
    if (engine.getValue("[App]", "num_samplers") < DDJFLX2.samplerCount) {
        engine.setValue("[App]", "num_samplers", DDJFLX2.samplerCount);
    }
    for (let n = 1; n <= DDJFLX2.samplerCount; n++) {
        ["track_loaded", "play"].forEach(function(key) {
            try {
                engine.makeConnection("[Sampler" + n + "]", key, function() {
                    DDJFLX2.samplerLed(DDJFLX2.sides[Math.floor((n - 1) / 8)], (n - 1) % 8);
                });
            } catch (e) {
                console.warn("DDJFLX2 connect KO [Sampler" + n + "] " + key);
            }
        });
    }
});

DDJFLX2.onRefresh.push(function(side) {
    DDJFLX2.padsRedraw(side);
});
