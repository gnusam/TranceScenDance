var Setcode = moteurNeuf();
function ordre(o) { var t = JSON.stringify(o).replace(/[\u0080-\uffff]/g, function(c) { return "\\u" + ("0000" + c.charCodeAt(0).toString(16)).slice(-4); }), b = [0xF0, 0x7D, 0]; for (var i = 0; i < t.length; i++) { b.push(t.charCodeAt(i)); } b.push(0xF7); permis = o.c === "stop" && !!o.force; Setcode.incomingData(new Uint8Array(b).buffer, b.length); permis = false; }

// Un ordre part tout de suite, à la seconde `t`, ou `plus` secondes après l'ordre précédent ou après un message venu depuis (`quand`).
// `banc` agit sur le faux Mixxx et non sur le moteur : panne de chargement, script rechargé, geste à la main sur un deck, contrôle.
var file = sc.ordres.slice(), lu = 0, echeance = null, coupe = false, assez = false, dernierEtat = null, reference = null;
function executer(o) {
    if (sc.soiree) { lignes.push(hh() + "  <- " + JSON.stringify(Object.assign({}, o, {t: undefined, quand: undefined, plus: undefined}))); }
    if (o.banc === "panne") { panne = o.v; }
    else if (o.banc === "barre") { liste(); Object.assign(barre, o.v); if (o.v.vue) { barre.ligne = o.v.vue; barre.affichee = 0; sel = -1; } }      // la vue de Mixxx, changée à la main
    else if (o.banc === "vue") { liste(); if (barre.vue !== o.v) { echec("Mixxx affiche " + barre.vue + " au lieu de " + o.v); } if (/itunes|rekordbox|serato/.test(barre.vues.join())) { echec("vues ouvertes : " + barre.vues.join()); } }
    else if (o.banc === "deck") { if (decks[o.deck].cle !== o.v || decks[o.deck].play) { echec("deck " + o.deck + " : " + decks[o.deck].cle + ", lecture " + decks[o.deck].play); } }
    else if (o.banc === "recharge") { dernierEtat = null; Setcode = moteurNeuf(); Setcode.init(); }
    else if (o.banc === "plan") { ordre({c: "plan", plan: sc.plan.slice(0, o.v), cles: sc.cles, rang: 2}); }      // v : seulement les v premières transitions
    else if (o.banc === "regle") { permis = true; engine.setValue("[Channel" + o.deck + "]", o.k, o.v); permis = false; }
    else if (o.banc === "assez") { assez = true; }
    else if (o.banc === "photo") { reference = photo(); }                      // photo des decks, comparée par « intact »
    else if (o.banc === "intact") { if (photo() !== reference) { echec("l'ordre a touche aux decks : " + reference + " devient " + photo()); } }
    else {
        if (o.c === "stop" && o.force) { coupe = true; }
        if (o.c === "lache" || coupe) { dernierEtat = null; }
        // Comme le serveur : un départ de soirée et une reprise disent combien de transitions le plan doit avoir.
        var n = (o.c === "joue" && o.direct) || o.c === "reprise" ? sc.plan.length : undefined;
        ordre(Object.assign({n: n}, o, {t: undefined, quand: undefined, plus: undefined}));
    }
}
function photo() { return JSON.stringify([1, 2].map(function(n) { var d = decks[n]; return [d.cle, d.play, d.volume, d.pitch_adjust, d.loop_enabled, d.bpm, d.sync_enabled]; }).concat([1, 2].map(function(n) { return ["parameter1", "parameter2", "parameter3"].map(function(p) { return autres["[EqualizerRack1_[Channel" + n + "]_Effect1]" + p]; }); }))); }
function envoyer() {
    while (file.length) {
        var o = file[0];
        if (echeance === null) {
            if (o.quand !== undefined) {
                while (lu < sorties.length && !new RegExp(o.quand).test(sorties[lu])) { lu++; }
                if (lu >= sorties.length) { return; }
                lu++;
            }
            echeance = Math.max(now + (o.plus || 0) * 1000, t0 + (o.t || 0) * 1000);
        }
        if (now < echeance) { return; }
        echeance = null; file.shift(); executer(o);
    }
}

// Contrôles des scénarios de soirée, faits sur l'état des decks et non sur ce que le moteur en dit.
var departs = {}, rate = 0;
function modulo4(x) { return x - 4 * Math.round(x / 4); }
function controlerMessage(t) {
    var m, tr;
    if ((m = /^depart (\d+) .* horloge (\S+)/.exec(t))) {
        tr = sc.plan.filter(function(x) { return x.i === Number(m[1]); })[0];
        departs[tr.i] = now;
        var b =decks[1].cle === tr.b.cle && decks[1].play ? 1 : 2, a = 3 - b, pa = position(a), pb = position(b);
        lignes.push(hh() + "  [entrant part a " + pb.toFixed(2) + " (entree " + tr.entree + "), sortant a " + pa.toFixed(2) + " (depart " + tr.depart + ")]");
        if (!decks[b].play || decks[b].cle !== tr.b.cle || decks[a].cle !== tr.a.cle) { echec("depart " + tr.i + " : les decks ne portent pas les bons morceaux"); }
        if (Number(m[2]) > 0.5) { echec("depart " + tr.i + " : horloge a " + m[2]); }
        if (Math.abs(pb - tr.entree) > 0.6) { echec("depart " + tr.i + " : l'entrant ne part pas a son entree"); }
        if (decks[a].play && Math.abs(modulo4((pb - tr.entree) - (pa - tr.depart))) > 0.3) { echec("depart " + tr.i + " : entrant decale de " + modulo4((pb - tr.entree) - (pa - tr.depart)).toFixed(2) + " temps sur la mesure du sortant"); }
        if (decks[a].loop_enabled) { echec("depart " + tr.i + " : boucle de retenue encore active"); }
    } else if ((m = /^fini (\d+) /.exec(t))) {
        tr = sc.plan.filter(function(x) { return x.i === Number(m[1]); })[0];
        [1, 2].forEach(function(n) { if (decks[n].play && (decks[n].cle !== tr.b.cle || decks[n].volume < 0.99 || decks[n].loop_enabled)) { echec("fini " + tr.i + " : deck " + n + " volume " + decks[n].volume.toFixed(2) + " boucle " + decks[n].loop_enabled); } });
        // Seule la fin du fichier du sortant (auBout) peut écourter une transition.
        var dure = now - departs[tr.i], prevu = tr.temps * 60000 / Math.max(tr.a.bpm, tr.b.bpm);
        if (!sc.auBout && dure < 0.97 * prevu) { echec("fini " + tr.i + " : transition ecourtee, " + (dure / 1000).toFixed(1) + " s au lieu de " + (prevu / 1000).toFixed(1)); }
        // Départ à la limite : le fichier du sortant ne finit pas plus d'une mesure avant la transition, même si son volume est déjà à zéro.
        var bout = arrets.filter(function(x) { return x.cause === "fin du fichier"; }).pop();
        if (sc.auBord && bout && now - bout.t > 4 * 60000 / tr.a.bpm + 100) { echec("fini " + tr.i + " : fichier du sortant fini " + ((now - bout.t) / 1000).toFixed(1) + " s trop tot"); }
    } else if ((m = /^relance lecture \d+ deck (\d)/.exec(t))) {
        var pause = arrets.filter(function(x) { return x.deck === Number(m[1]); }).pop();
        // Un tick ou deux d'écart avec les 2 secondes du moteur.
        if (!pause || now - pause.t < 1950 || now - pause.t > 2100) { echec("deck " + m[1] + " relance " + (pause ? ((now - pause.t) / 1000).toFixed(1) + " s apres sa pause" : "sans jamais avoir joue")); }
    } else if (/^echec /.test(t)) {
        rate = now;
    } else if (/^relance chargement /.test(t)) {
        if (now - rate < 15000 || now - rate > (sc.relanceMax || 20000)) { echec("chargement relance " + ((now - rate) / 1000).toFixed(1) + " s apres l'echec"); }
    } else if (/^etat \d+ chargement 0\.0 0\.0 0\.00 0 0 0$/.test(t)) {
        dernierEtat = now;
    } else if (/^etat /.test(t)) {
        m =/^etat \d+ (attente|transition|fin) (-?\d+\.\d) (-?\d+\.\d) \d+\.\d\d [01] [01] ([01])$/.exec(t);
        if (!m) { echec("battement mal forme : " + t); return; }
        dernierEtat = now;
        if (m[1] !== "transition" && ![1, 2].some(function(n) { return (audible(n) || sc.silence) && (Math.abs(position(n) - Number(m[2])) < 0.5 || decks[n].loop_enabled); })) { echec("battement : position " + m[2] + " qui n'est celle d'aucun deck audible"); }
        if (m[1] === "attente" && m[4] === "1" && ![1, 2].some(function(n) { return decks[n].loop_enabled || decks[n].aPoser; })) { echec("battement : boucle annoncee, aucune n'est posee"); }
    }
}
function bilan() {
    (sc.attendus || []).reduce(function(debut, motif) {
        for (var i = debut; i < sorties.length; i++) { if (new RegExp(motif).test(sorties[i])) { return i + 1; } }
        echec("message attendu, jamais vu a sa place : " + motif);
        return debut;
    }, 0);
    (sc.interdits || []).forEach(function(motif) { sorties.forEach(function(s) { if (new RegExp(motif).test(s)) { echec("message qui ne devait pas venir : " + s); } }); });
    // Le moteur ne rend la lecture à un deck et ne lève une boucle que dans les scénarios faits pour.
    ["relance lecture", "boucle levee"].forEach(function(texte) {
        if (JSON.stringify([sc.attendus, sc.comptes]).indexOf(texte) < 0) { sorties.forEach(function(s) { if (s.indexOf(texte) === 0) { echec("message qui ne devait pas venir : " + s); } }); }
    });
    Object.keys(sc.comptes || {}).forEach(function(motif) {
        var n = sorties.filter(function(s) { return new RegExp(motif).test(s); }).length;
        lignes.push(hh() + "  [" + n + " messages « " + motif + " »]");
        if (n !== sc.comptes[motif]) { echec(n + " messages « " + motif + " » au lieu de " + sc.comptes[motif]); }
    });
    if (file.length) { echec("ordres jamais partis : " + JSON.stringify(file)); }
    lignes.push(hh() + "  [" + arrets.length + " decks arretes, " + arrets.filter(function(x) { return x.volume > 0.01; }).length + " audibles]");
}

function run() {
    if (sc.soiree) { surMessage = controlerMessage; }
    Setcode.init();
    ordre({c: "plan", plan: sc.plan, cles: sc.cles, rang: 2});
    envoyer();
    var maxS = (sc.max || 200) * 1000, fini = false, parti = false, muet = 0;
    while (now - t0 < maxS && !fini) {
        now += 20;
        avancer();
        envoyer();
        timer();
        if (sc.soiree) {
            // Le vrai défaut d'une soirée : plus aucun deck audible, quelle qu'en soit la raison (silence : durée tolérée après une pause à la main).
            if (audible(1) || audible(2)) { parti = true; muet = 0; } else if (parti && !coupe) { muet += 20; if (muet === (sc.silence || sc.auBout || 100)) { echec("silence : aucun deck audible depuis " + muet + " ms"); } }
            if (dernierEtat !== null && now - dernierEtat > 2100) { echec("plus de battement depuis 2,1 s"); dernierEtat = null; }
        }
        if (assez || (!((coupe || sc.exige) && file.length) && sorties.length && sorties[sorties.length - 1] === "arret")) { fini = true; }      // tout coupé : les contrôles qui restent passent d'abord
    }
    if (sc.soiree) { bilan(); }
    (sc.exige || []).forEach(function(m) { if (!sorties.some(function(x) { return new RegExp(m).test(x); })) { echec("message jamais recu : " + m); } });
    if (sc.exige && (barre.vue !== "set" || file.length)) { echec("a la fin Mixxx affiche " + barre.vue + ", ordres restants " + file.length); }
    if (barre.vues.length) { lignes.push(hh() + "  [vues ouvertes : " + barre.vues.join(", ") + "]"); }
    lignes.push(hh() + "  -- fin : pitch decks " + decks[1].pitch_adjust + " / " + decks[2].pitch_adjust + (fini ? "" : " (duree max atteinte)"));
    return lignes.join("\n");
}
