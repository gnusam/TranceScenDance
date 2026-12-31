// Le module quatre platines s'appelle par Setcode.quatre : chaque appel lève le drapeau dansModule, que lisent les garde-fous (prelude.js).
function script() {
    var s = moteurNeuf();
    Object.keys(s.quatre || {}).forEach(function(k) {
        var f = s.quatre[k];
        s.quatre[k] = function() { dansModule = true; dus = Object.assign({}, lances); try { return f.apply(null, arguments); } finally { dansModule = false; controlerQuatre(); } };
    });
    return s;
}
var Setcode = script(), mort = false, temoin = null, dit = 0, libre = true;      // libre : le set ne tient aucun morceau, jamais lancé ou lâché
// Mixxx n'arrête pas un script qui lève une exception, mais le tick s'interrompt là : c'est le set qui saute.
function proteger(quoi, f) { try { f(); } catch (e) { echec("exception sortie de " + quoi + " : " + e); mort = true; } }
function ordre(o) {
    var t = JSON.stringify(o).replace(/[\u0080-\uffff]/g, function(c) { return "\\u" + ("0000" + c.charCodeAt(0).toString(16)).slice(-4); }), b = [0xF0, 0x7D, 0];
    for (var i = 0; i < t.length; i++) { b.push(t.charCodeAt(i)); }
    b.push(0xF7); permis = o.c === "stop" && !!o.force;
    // Un extrait confirmé pour la salle a le droit de s'entendre, jusqu'à la fin (« quatre repos ») ; refusé, il ne change rien.
    var dits = sorties.length;
    proteger("incomingData", function() { Setcode.incomingData(new Uint8Array(b).buffer, b.length); });
    if ((o.c === "essai" || o.c === "extrait") && !sorties.slice(dits).some(function(s) { return /^quatre-erreur/.test(s); })) { salle = o.salle ? o : null; passe = o.c === "extrait" ? {o: o, seul: libre, niveau: 0, haut: 0} : null; }
    permis = false;
}

// Un ordre part tout de suite, à la seconde `t`, ou `plus` secondes après l'ordre précédent ou après un message venu depuis (`quand`).
// `banc` agit sur le faux Mixxx et non sur le moteur : panne de chargement, script rechargé, geste à la main sur un deck, contrôle.
var file = sc.ordres.slice(), lu = 0, echeance = null, coupe = false, assez = false, dernierEtat = null, reference = null;
function executer(o) {
    if (sc.soiree) { lignes.push(hh() + "  <- " + JSON.stringify(Object.assign({}, o, {t: undefined, quand: undefined, plus: undefined}))); }
    if (o.banc === "panne") { panne = o.v; }
    else if (o.banc === "barre") { liste(); Object.assign(barre, o.v); if (o.v.vue) { barre.ligne = o.v.vue; barre.affichee = 0; sel = -1; } }      // la vue de Mixxx, changée à la main
    else if (o.banc === "vue") { liste(); if (barre.vue !== o.v) { echec("Mixxx affiche " + barre.vue + " au lieu de " + o.v); } if (/itunes|rekordbox|serato/.test(barre.vues.join())) { echec("vues ouvertes : " + barre.vues.join()); } }
    else if (o.banc === "deck") { if (decks[o.deck].cle !== o.v || decks[o.deck].play) { echec("deck " + o.deck + " : " + decks[o.deck].cle + ", lecture " + decks[o.deck].play); } }
    else if (o.banc === "recharge") { dernierEtat = null; Setcode.shutdown(); Setcode = script(); mode = 2; salle = passe = null; libre = true; Setcode.init(); }
    else if (o.banc === "plan") { ordre({c: "plan", plan: sc.plan.slice(0, o.v), cles: sc.cles, rang: 2}); }      // v : seulement les v premières transitions
    else if (o.banc === "regle") { permis = aLaMain = true; engine.setValue(o.g || "[Channel" + o.deck + "]", o.k, o.v); permis = aLaMain = false; }
    else if (o.banc === "piege16") { teaser.piege = true; }
    else if (o.banc === "piege") { piege = Object.assign({}, o.v); }           // les appels au moteur faits par le module échouent
    else if (o.banc === "pris") { if (!(piege && piege.pris >= o.v)) { echec("piege jamais declenche"); } piege = null; }
    else if (o.banc === "vaut") { aLaMain = true; var vu = o.k === "temps" ? position(o.deck) : engine.getValue(o.g || "[Channel" + o.deck + "]", o.k); aLaMain = false; if (!(Math.abs(vu - o.v) <= (o.pres || 1e-9))) { echec((o.g || "deck " + o.deck) + " : " + o.k + " vaut " + vu + " au lieu de " + o.v); } }
    else if (o.banc === "libres") { libres(); }
    else if (o.banc === "gain") { if (Math.abs(db(o.deck) - o.v) > 0.3) { echec("deck " + o.deck + " : gain a " + db(o.deck).toFixed(2) + " dB au lieu de " + o.v); } }
    else if (o.banc === "assez") { assez = true; }
    else if (o.banc === "photo") { reference = photo(); }                      // photo des decks, comparée par « intact »
    else if (o.banc === "intact") { if (photo() !== reference) { echec("l'ordre a touche aux decks : " + reference + " devient " + photo()); } }
    else {
        if (o.c === "stop" && o.force) { coupe = !o.suite; }
        if (o.c === "lache" || coupe) { dernierEtat = null; }
        // Comme le serveur : un départ de soirée et une reprise disent combien de transitions le plan doit avoir.
        var n = (o.c === "joue" && o.direct) || o.c === "reprise" ? sc.plan.length : undefined;
        ordre(Object.assign({n: n}, o, {t: undefined, quand: undefined, plus: undefined}));
    }
    if (temoin && !pourQuatre(o)) { temoin.executer(o); }
}
// Decks 3 et 4 tels que le module doit les laisser, et main_mix rendu : un deck joué ensuite à la main doit s'entendre.
function libres() {
    if (decks[3].orientation !== 0 || decks[4].orientation !== 2 || decks[3].quantize || decks[4].quantize) { echec("crossfader ou quantize de 3 et 4 pas remis comme avant"); }
    [3, 4].forEach(function(n) {
        var d = decks[n], eq = ["parameter1", "parameter2", "parameter3"].map(function(p) { var v = autres["[EqualizerRack1_[Channel" + n + "]_Effect1]" + p]; return v === undefined ? 1 : v; });
        var reste = JSON.stringify([d.play, d.cle ? d.volume : 0, d.pfl, d.pregain, d.pitch_adjust, d.loop_enabled, d.sync_enabled, d.main_mix, Math.abs(d.bpm - d.fbpm) > 1e-6 ? d.bpm : 0].concat(eq));
        if (reste !== "[0,0,0,1,0,0,0,1,0,1,1,1]") { echec("deck " + n + " mal rendu : " + reste); }
    });
}

// Isolation : un second faux Mixxx, le témoin, reçoit au même instant les mêmes ordres et gestes, sauf ce qui touche au module.
// À chaque tick, les écritures sur les decks 1 et 2, leur état et les messages du set doivent être les mêmes.
// sc.retard : le module a chargé en même temps que le set ; seuls comptent alors les decks qui s'entendent.
// sc.sansTemoin : le set part pendant que le module charge, il s'entend donc un peu plus tard que sans lui.
function pourQuatre(o) { return ["platines", "essai", "extrait", "silence"].indexOf(o.c) >= 0 || o.deck > 2 || ["piege", "pris", "libres", "vaut", "vue"].indexOf(o.banc) >= 0; }
function etatDeck(n) {
    var d = decks[n];
    return [d.cle, d.play, d.playposition, d.bpm, d.volume, d.pregain, d.pitch_adjust, d.loop_enabled, d.sync_enabled, d.quantize, d.orientation, d.keylock, d.pfl, d.main_mix].concat(["parameter1", "parameter2", "parameter3"].map(function(p) { return autres["[EqualizerRack1_[Channel" + n + "]_Effect1]" + p]; }));
}
function trace() {
    var x = {ecrit: journal.join(" "), dit: sorties.slice(dit).filter(function(s) { return !/^(platines|quatre)/.test(s); }).join(" / "), decks: [1, 2].map(etatDeck), sonne: [1, 2].map(audible)};
    journal = []; dit = sorties.length;
    return x;
}
var differe = {1: 0, 2: 0};
function comparer(x, y) {
    // sc.retard : un deck chargé plus tard voit aussi sa position rafraîchie à d'autres instants (66 ms). Lecture, position, tempo et volume restent
    // comparés au bit près ; le gain, qui suit cette position à 2 dB par seconde, à 2 % ; le reste (Sync levé une fois chargé, retour de tonalité,
    // filtres) peut arriver un peu plus tard, pas rester différent.
    var pareils = function(a, b) { return a.every(function(v, i) { return v === b[i] || (sc.retard && i === 5 && Math.abs(v - b[i]) < 0.02 * v); }); };
    var ecart = [1, 2].filter(function(n) {
        var a = x.decks[n - 1], b = y.decks[n - 1];
        if ((sc.retard && !x.sonne[n - 1] && !y.sonne[n - 1]) || pareils(a, b)) { differe[n] = 0; return false; }
        return !sc.retard || !pareils(a.slice(0, 5), b.slice(0, 5)) || ++differe[n] > 60;
    })[0];
    if (ecart) { return "deck " + ecart + " " + JSON.stringify(x.decks[ecart - 1]) + " au lieu de " + JSON.stringify(y.decks[ecart - 1]); }
    if (!sc.retard && x.ecrit !== y.ecrit) { return "ecrit [" + x.ecrit + "] au lieu de [" + y.ecrit + "]"; }
    if (!sc.retard && x.dit !== y.dit) { return "dit [" + x.dit + "] au lieu de [" + y.dit + "]"; }
    return "";
}

// L'extrait qui joue, contrôlé à chaque tick dans tous les scénarios : sur la mesure et au tempo du morceau en cours (ou au double, ou à la
// moitié), parti de « de », sous le niveau demandé, sans saut de niveau (0,08 par tick, plus si le fondu demandé est plus court). Sans set, ou
// une fois lâché, à son propre tempo.
function controlerExtrait() {
    var e = passe, d = decks[3];
    if (!e || !lances[3]) { return; }
    if (!e.debut) {
        e.debut = now;
        e.a = e.seul ? 0 : [1, 2].filter(function(n) { return audible(n) && decks[n].sync_enabled; })[0];
        e.tr = e.a && sc.plan.filter(function(tr) { return tr.a.cle === decks[e.a].cle; })[0];
        e.f = e.a ? facteur(e.o.m.bpm, decks[e.a].bpm) : 1;
        if (e.o.salle && !e.tr) { echec("extrait en salle sans morceau en cours"); }
        if (Math.abs(position(3) - e.o.de) > 0.3) { echec("extrait parti de " + position(3).toFixed(2) + " au lieu de " + e.o.de); }
        // « basses » vrai : il garde les siennes (soiree.html). Au casque comme en salle, on entend au casque ce qui passera.
        var bas = autres["[EqualizerRack1_[Channel3]_Effect1]parameter1"];
        if (bas !== (e.o.basses ? 1 : 0)) { echec("extrait : basses a " + bas + " pour " + e.o.basses + " demande"); }
    }
    var niveau = e.o.salle ? d.volume : d.pregain, pas = Math.abs(niveau - e.niveau), fondu = Math.max(0.25, Math.min(e.o.fondu, e.o.temps / 2));
    if (pas > Math.max(0.08, 1.4 * e.o.volume / 100 * 0.02 * d.bpm / 60 / fondu) || (!d.leve && niveau > e.o.volume / 100 + 0.001)) { faute("extrait : niveau " + e.niveau.toFixed(2) + " puis " + niveau.toFixed(2) + " pour " + e.o.volume + " demandes"); }
    e.niveau = niveau; e.haut = Math.max(e.haut, niveau);
    if (Math.abs(d.bpm - (e.tr ? decks[e.a].bpm * e.f : d.fbpm)) > 0.05) { faute("extrait a " + d.bpm.toFixed(2) + " bpm"); }
    if (e.tr && decks[e.a].play && !decks[e.a].loop_enabled) {
        var ecart = modulo4((position(3) - e.o.de) / e.f - (position(e.a) - e.tr.depart));
        if (Math.abs(ecart) > 0.02) { faute("extrait decale sur la mesure du morceau en cours (" + ecart.toFixed(2) + " temps)"); }
    }
}

// Retour de l'entrant à son BPM, contrôlé à chaque tick dans tous les scénarios sur la vraie position des decks : au tempo du sortant jusqu'à sa
// mesure de retour, au sien quand il est fini, entre les deux sur la droite qui les joint, sans jamais revenir en arrière. Le moteur ne lit la
// position que 15 fois par seconde : l'écart permis est ce qu'elle peut avoir de retard, 6 ticks, et un peu plus dans une loop, dont il
// ne voit jamais tout à fait le bout. Tant que le sortant joue, il reste
// sur le temps de l'entrant (5 ms), sauf après une loop de moins d'un temps. « lache », « interrompu » : plus rien à contrôler.
var montee = null;
function monter(tr, n, de) { montee = tr.bpm ? {tr: tr, n: n, de: de, a: tr.bpm.fin ? Infinity : tr.bpm.a, jeu: tr.bpm.fin ? 0.2 : 0, vues: [-Infinity], pire: 0, vus: 0} : null; }
function suivreMessage(t) {
    var m = /^(depart|fini|retour) (\d+) /.exec(t), tr = m && sc.plan.filter(function(x) { return x.i === Number(m[2]); })[0], w = montee;
    if (m && m[1] === "depart") { var b = decks[1].cle === tr.b.cle ? 1 : 2; clore(); monter(tr, b, decks[3 - b].bpm * raison(tr)); }
    else if (m && m[1] === "retour") { monter(tr, 1, tr.bpm && tr.bpm.de); }
    else if (m && w && w.a === Infinity) { w.a = position(w.n); }
    else if (/^(lache|arret|bonjour|bpm .* interrompu)/.test(t)) { if (!/^arret/.test(t)) { montee = null; } else { clore(); } }
}
function clore() {
    if (montee && montee.vus) { lignes.push(hh() + "  [retour au BPM " + montee.tr.i + " : " + (montee.vus / 50).toFixed(0) + " s controlees, sortant a " + montee.pire.toFixed(1) + " ms pres" + (montee.fini ? ", fini" : "") + "]"); }
    montee = null;
}
function controlerMontee() {
    var w = montee;
    if (!w || !decks[w.n].play || w.fini) { return; }
    var b = decks[w.n], a = decks[3 - w.n], r = w.tr, bpm = r.b.bpm, d = r.bpm.en;
    if (b.cle !== r.b.cle) { clore(); return; }
    w.vus++;
    w.vues = [Math.max(w.vues[0], position(w.n))].concat(w.vues).slice(0, 6);
    var pos = w.vues[0], vue = w.vues[5] === undefined ? -Infinity : w.vues[5];
    var tempo = function(p) { return w.de + (bpm - w.de) * (p < w.a ? 0 : p >= w.a + d ? 1 : (p - w.a) / d); }, x = tempo(vue - 0.15), y = tempo(pos + 0.05 + w.jeu);
    if (b.bpm < Math.min(x, y) - 0.01 || b.bpm > Math.max(x, y) + 0.01) { faute("retour au BPM " + r.i + " : entrant a " + b.bpm.toFixed(2) + " au lieu de " + x.toFixed(2) + " a " + y.toFixed(2)); }
    if (w.avant && (b.bpm - w.avant) * (bpm - w.de) < -1e-6) { faute("retour au BPM " + r.i + " : l'entrant revient en arriere, " + w.avant.toFixed(3) + " puis " + b.bpm.toFixed(3)); }
    w.avant = b.bpm;
    if (a.loop_enabled && a.boucle[1] - a.boucle[0] < 59 / r.a.bpm) { w.roule = true; }
    if (a.play && a.cle === r.a.cle && !w.roule && !r.rapport) {               // avec un rapport : « controlerRapport »
        var e =(position(w.n) - r.entree) - (position(3 - w.n) - r.depart); e = Math.abs(e - Math.round(e)) * 60000 / b.bpm;
        w.depart = w.depart === undefined ? e : w.depart;                      // l'entrant part à un tick près : seule compte la dérive
        w.pire = Math.max(w.pire, e - w.depart);
        if (e > w.depart + 5) { faute("retour au BPM " + r.i + " : sortant decale de " + e.toFixed(1) + " ms, " + w.depart.toFixed(1) + " au depart"); }
    }
    // Pendant un roulement, le sortant n'est plus en Sync : le moteur lui donne le tempo, sinon ses tours glissent sur l'entrant.
    if (a.play && w.roule && a.cle === r.a.cle && Math.abs(a.bpm / b.bpm * raison(r) - 1) > 0.001) { faute("retour au BPM " + r.i + " : roulement a " + a.bpm.toFixed(2) + ", entrant a " + b.bpm.toFixed(2)); }
    if (vue > w.a + d + 1 && (!a.play || w.roule)) { w.fini = Math.abs(b.bpm - bpm) < 1e-6; if (!w.fini) { faute("retour au BPM " + r.i + " : fini a " + b.bpm.toFixed(4) + " au lieu de " + bpm); } }
}

// Rapport de tempo (tr.rapport : p temps de l'entrant pour q du sortant), contrôlé à chaque tick dans tous les scénarios sur la vraie place des
// decks, jamais sur ce que le moteur en dit. De « pret » à « fini », aucun des deux en Sync. Du départ à « fini », le sortant à q/p du tempo de
// l'entrant, à 1,5 % près, et à sa place à 3 ms près passé 16 temps. Elle est comptée depuis le départ, et non au temps le plus proche : un
// entrant parti un cran à côté tomberait sinon juste. Après une loop d'un nombre entier de temps ou une pause, au temps le plus proche ; après
// une autre loop, ou si l'entrant n'a pas pris son tempo (sc.sourd), il n'y a plus de place à tenir, seulement le tempo.
var couple = null;
function raison(tr) { return tr.rapport ? tr.rapport[0] / tr.rapport[1] : 1; }
function suivreRapport(t) {
    var m = /^(pret|depart|fini) (\d+)(?: deck (\d))?/.exec(t), w = couple;
    if (m && m[1] === "pret") {
        var tr = sc.plan.filter(function(x) { return x.i === Number(m[2]); })[0];
        couple = tr.rapport ? {tr: tr, b: Number(m[3]), vus: 0, pire: 0, perdu: sc.sourd} : null;
        return;
    }
    if (!w || !(m || /^(lache|arret|bonjour)/.test(t))) { return; }
    var a = decks[3 - w.b], b = decks[w.b], r = w.tr, ecart = a.bpm * raison(r) - b.bpm;
    if (m && m[1] === "depart") {
        if (a.play && Math.abs(ecart) > 0.01) { echec("rapport " + r.i + " : entrant a " + b.bpm.toFixed(3) + " pour un sortant a " + a.bpm.toFixed(3)); }
        w.temps = w.de = w.part = w.hors = position(w.b) - r.entree;
        w.cible = r.depart + (sc.soiree ? 4 * Math.round((position(3 - w.b) - r.depart - w.temps / raison(r)) / 4) : 0);      // « maintenant » : à une autre mesure
        return;
    }
    if (w.cible !== undefined && !/^(arret|bonjour)/.test(t)) {
        if (!b.quantize) { echec("rapport " + r.i + " : l'entrant n'a pas retrouve quantize"); }
        if (/^lache/.test(t) && a.play && Math.abs(ecart) > 0.001) { echec("rapport " + r.i + " : lache avec un sortant a " + a.bpm.toFixed(3) + " pour un entrant a " + b.bpm.toFixed(3)); }
        var ms = function(x) { return x === undefined ? "-" : x.toFixed(1); };
        lignes.push(hh() + "  [rapport " + r.i + " " + r.rapport.join("/") + " : " + (w.vus / 50).toFixed(0) + " s controlees, sortant en retard de " + ms(w.premier) + " ms au depart, de plus de 3 ms pendant " + ms(w.hors - w.part) + " temps, "
            + ms(w.milieu) + " ms au milieu, " + (w.perdu ? "sans place a tenir a la fin" : ms(w.dernier) + " ms a la fin") + ", corrige de " + w.pire.toFixed(2) + " % au plus]");
    }
    couple = null;
}
function controlerRapport() {
    var w = couple;
    if (!w) { return; }
    var a = decks[3 - w.b], b = decks[w.b], r = w.tr, p = r.rapport[0], q = r.rapport[1];
    if (a.sync_enabled || b.sync_enabled) { faute("rapport " + r.i + " : un deck en Sync"); }
    if (w.cible === undefined) { return; }
    w.temps += 0.02 * b.bpm / 60;
    if (!a.play || !b.play) { w.modulo = true; w.de = w.temps; return; }
    w.vus++;
    var ecart = 100 * (a.bpm * p / q / b.bpm - 1);
    w.pire = Math.max(w.pire, Math.abs(ecart));
    if (Math.abs(ecart) > (sc.sourd ? 0 : 1.5) + 1e-6) { faute("rapport " + r.i + " : sortant a " + a.bpm.toFixed(2) + ", entrant a " + b.bpm.toFixed(2)); }
    [[a, r.a], [b, r.b]].forEach(function(x) {
        var tour = x[0].loop_enabled ? (x[0].boucle[1] - x[0].boucle[0]) * x[1].bpm / 60 : 0;
        if (tour) { w.modulo = true; w.perdu = w.perdu || Math.abs(tour - Math.round(tour)) > 0.001; }
    });
    if (w.perdu) { return; }
    var e = q * (position(w.b) - r.entree) - p * (position(3 - w.b) - w.cible), ms = (w.modulo ? e - Math.round(e) : e) / p * 60000 / a.bpm;
    if (w.premier === undefined) { w.premier = ms; }
    if (w.milieu === undefined && w.temps >= r.temps / 2) { w.milieu = ms; }
    w.dernier = ms;
    if (Math.abs(ms) < 3) { return; }
    w.hors = w.temps;
    if (w.temps - w.de > 16) { faute("rapport " + r.i + " : sortant en retard de " + ms.toFixed(1) + " ms, " + (w.temps - w.de).toFixed(0) + " temps apres le depart"); }
}

// L'essai comparé au set (sc.compare) : un autre faux Mixxx joue la même transition sur 1 et 2, et ce que 3 et 4 font entendre au casque doit
// être ce que 1 et 2 y font entendre en salle. Temps comptés depuis que le sortant passe au point de départ. Le moteur ne lit la position que
// 15 fois par seconde : l'essai doit tomber entre ce que le set a fait un dixième de seconde avant et après.
var film = [], NOMS = ["niveau", "tempo", "tonalite", "basses", "mediums", "aigus", "boucle"];
function filmer(a, b) {
    film.push([a, b].map(function(n) {
        var d = decks[n];
        return {joue: d.play, cle: d.cle, pos: position(n), v: [d.play ? d.pregain * (n > 2 ? 1 : d.volume) : 0, d.bpm, d.pitch_adjust].concat(["parameter1", "parameter2", "parameter3"].map(function(p) {
            var v = autres["[EqualizerRack1_[Channel" + n + "]_Effect1]" + p]; return v === undefined ? 1 : v; }), d.loop_enabled)};
    }));
    return film;
}
function comparerEssai(o) {
    var tr = o.tr, autre = fauxMixxx(Object.assign({}, sc, {plan: [tr], ordres: []})), vrai, apres = o.apres === undefined ? 16 : o.apres;
    autre.preparer(); autre.executer({c: "joue", i: 0, avant: 32, depuis: 0, suite: false, direct: true});
    for (var k = 0; k < 50 * (20 + (32 + tr.temps + apres) * 60 / Math.min(tr.a.bpm, tr.b.bpm)); k++) { autre.avancer(); autre.tick(); vrai = autre.filmer(1, 2); }
    var zero = [film, vrai].map(function(f) { return f.findIndex(function(x) { return x[0].joue && x[0].cle === tr.a.cle && x[0].pos >= tr.depart; }); }), vus = 0, cales = 0, pire = 0, dits = {};
    function ecart(texte, i) { if (!dits[texte]) { dits[texte] = 1; echec("essai " + tr.i + " : " + texte + ", " + ((i - zero[0]) / 50).toFixed(2) + " s apres le depart"); } }
    if (zero[0] < 0 || zero[1] < 0) { echec("essai " + tr.i + " : point de depart jamais atteint " + zero); return; }
    film.forEach(function(x, i) {
        var j = i - zero[0] + zero[1], autour = vrai.slice(Math.max(0, j - 6), j + 7);
        if (i - zero[0] < -50 || autour.length < 13 || !(x[0].joue || x[1].joue)) { return; }
        vus++;
        [0, 1].forEach(function(d) {
            var ensemble = x[d].joue && autour.every(function(y) { return y[d].joue && y[d].cle === x[d].cle; });
            NOMS.forEach(function(nom, k) {
                if (k && !ensemble) { return; }
                var v = autour.map(function(y) { return y[d].v[k]; }), bas = Math.min.apply(null, v), haut = Math.max.apply(null, v);
                if (!(x[d].v[k] > bas - 0.01 && x[d].v[k] < haut + 0.01)) { ecart((d ? "entrant" : "sortant") + " " + nom + " " + x[d].v[k].toFixed(3) + " au lieu de " + bas.toFixed(3) + " a " + haut.toFixed(3), i); }
            });
        });
        // En boucle, chacun repart au début de la sienne à son instant : le calage ne se compare qu'en dehors.
        if (x[0].joue && x[1].joue && !x[0].v[6] && !x[1].v[6] && autour.every(function(y) { return y[0].joue && y[1].joue && !y[0].v[6] && !y[1].v[6]; })) {
            var e = Math.abs((x[1].pos - x[0].pos) - (vrai[j][1].pos - vrai[j][0].pos));
            // Le faux Mixxx cale l'entrant muet du set à un tick près (« calage », prelude.js), et le set lance un relais à une lecture de position
            // près. L'essai, lui, tient la partition : l'entrant à son entrée quand le sortant est à son départ, puis chacun à son tempo.
            var libre = tr.sync === false, strict = (x[1].pos - tr.entree) - (x[0].pos - tr.depart) * (libre ? tr.b.bpm / tr.a.bpm : 1); strict -= Math.round(strict);
            cales++; pire = Math.max(pire, Math.abs(strict));
            if (e > (libre ? 0.1 * tr.b.bpm / 60 : 0.05)) { ecart("entrant decale de " + e.toFixed(2) + " temps sur le sortant, par rapport au set", i); }
            if (Math.abs(strict) > 0.005) { ecart("entrant decale de " + strict.toFixed(3) + " temps sur la mesure du sortant", i); }
        }
    });
    var attendu = (tr.temps * 60 / Math.max(tr.a.bpm, tr.b.bpm) + apres * 60 / tr.b.bpm) * 50;
    if (vus < 0.97 * attendu) { echec("essai " + tr.i + " : " + vus + " instants compares pour " + attendu.toFixed(0) + " attendus"); }
    lignes.push(hh() + "  [essai " + tr.i + " comme le set : " + (vus / 50).toFixed(0) + " s comparees, calage a " + pire.toFixed(3) + " temps pres sur " + (cales / 50).toFixed(0) + " s]");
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
// Le gain d'un deck, en dB, contrôlé dans tous les scénarios : jamais au-dessus de la courbe du morceau, ni sous le neutre
// (gainLibre : un potard, un script rechargé ou une place changée à la main l'en écartent). Les sauts : voir setValue.
var plusHaut = 0;
function db(n) { return 20 * Math.log10(decks[n].pregain); }
function sur(points, t) {
    for (var i = 1; i < points.length; i++) { if (t < points[i][0]) { return t <= points[i - 1][0] ? points[i - 1][1] : points[i - 1][1] + (points[i][1] - points[i - 1][1]) * (t - points[i - 1][0]) / (points[i][0] - points[i - 1][0]); } }
    return points[points.length - 1][1];
}
function prevu(n) { var tr = sc.plan.filter(function(x) { return x.b.cle === decks[n].cle && x.gain; })[0]; return tr ? sur(tr.gain, position(n)) : 0; }
function controlerGains() {
    [1, 2].forEach(function(n) {
        var g = db(n);
        if (!(g < 9.01) || (!sc.gainLibre && g < -0.01)) { echec("deck " + n + " : gain a " + g + " dB"); }
        if (decks[n].play && !sc.gainLibre && g > prevu(n) + 0.4) { echec("deck " + n + " : gain a " + g.toFixed(2) + " dB pour " + prevu(n).toFixed(2) + " prevus a " + position(n).toFixed(1) + " temps"); }
        plusHaut = Math.max(plusHaut, g);
    });
}
function controlerGainMessage(t) {
    var m = /^(depart|fini) (\d+) /.exec(t);
    if (m) {
        var tr = sc.plan.filter(function(x) { return x.i === Number(m[2]); })[0], b = decks[1].cle === tr.b.cle && decks[1].play ? 1 : 2;
        if (m[1] === "depart" && !sc.gainLibre && Math.abs(db(b) - prevu(b)) > 0.4) { echec("depart " + tr.i + " : gain de l'entrant a " + db(b).toFixed(2) + " dB au lieu de " + prevu(b).toFixed(2)); }
        if (m[1] === "fini" && decks[3 - b].pregain !== 1) { echec("fini " + tr.i + " : gain du sortant reste a " + db(3 - b).toFixed(2) + " dB"); }
    } else if (t === "arret" && (decks[1].pregain !== 1 || decks[2].pregain !== 1)) { echec("arret : gains restes a " + db(1).toFixed(2) + " et " + db(2).toFixed(2) + " dB"); }
}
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
        if (passe && lances[3] && !/^quatre ferme/.test(sorties.filter(function(s) { return /^quatre /.test(s); }).pop())) { echec("depart " + tr.i + " : un extrait joue encore"); }
    } else if ((m = /^fini (\d+) /.exec(t))) {
        tr = sc.plan.filter(function(x) { return x.i === Number(m[1]); })[0];
        [1, 2].forEach(function(n) { if (decks[n].play && (decks[n].cle !== tr.b.cle || decks[n].volume < 0.99 || decks[n].loop_enabled)) { echec("fini " + tr.i + " : deck " + n + " volume " + decks[n].volume.toFixed(2) + " boucle " + decks[n].loop_enabled); } });
        // Seule la fin du fichier du sortant (auBout) peut écourter une transition.
        var dure = now - departs[tr.i], prevu = tr.temps * 60000 / Math.max(tr.a.bpm * raison(tr), tr.b.bpm);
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

function preparer() {
    Setcode.init();
    if (!sc.sansPlan) { ordre({c: "plan", plan: sc.plan, cles: sc.cles, rang: 2}); }
}
function run() {
    surMessage = function(t) { if (/^(joue|reprise) /.test(t)) { libre = false; } else if (/^(lache|arret)$/.test(t)) { libre = true; } if (/^quatre repos/.test(t)) { if (sc.net && lances[3]) { reliquat = 2; } else { salle = passe = null; } } controlerGainMessage(t); suivreMessage(t); suivreRapport(t); if (sc.soiree) { controlerMessage(t); } };
    if (!sc.sansTemoin && sc.ordres.some(pourQuatre)) { temoin = fauxMixxx(Object.assign({}, sc, {ordres: []})); temoin.preparer(); }
    preparer();
    envoyer();
    var maxS = (sc.max || 200) * 1000, fini = false, parti = false, muet = 0;
    while (now - t0 < maxS && !fini) {
        now += 20;
        avancer();
        if (temoin) { temoin.avancer(); }
        envoyer();
        proteger("tick", timer);
        if (mort) { break; }
        controlerGains();
        controlerMontee();
        controlerRapport();
        controlerQuatre();
        controlerExtrait();
        if (reliquat && !--reliquat) { salle = passe = null; }
        if (sc.compare && (lances[3] || lances[4])) { filmer(3, 4); }
        if (temoin) {
            var ecart = comparer(trace(), temoin.tick());
            if (ecart) { echec("le set ne joue pas comme sans le module : " + ecart); temoin = null; }
        }
        if (sc.soiree) {
            // Le vrai défaut d'une soirée : plus aucun deck audible, quelle qu'en soit la raison (silence : durée tolérée après une pause à la main).
            if (audible(1) || audible(2)) { parti = true; muet = 0; } else if (parti && !coupe) { muet += 20; if (muet === (sc.silence || sc.auBout || 100)) { echec("silence : aucun deck audible depuis " + muet + " ms"); } }
            if (dernierEtat !== null && now - dernierEtat > 2100) { echec("plus de battement depuis 2,1 s"); dernierEtat = null; }
        }
        if (assez || (!((coupe || sc.exige) && file.length) && sorties.length && sorties[sorties.length - 1] === "arret")) { fini = true; }      // tout coupé : les contrôles qui restent passent d'abord
    }
    clore();
    if (sc.compare) { comparerEssai(sc.ordres.filter(function(o) { return o.c === "essai"; })[0]); }
    if (sc.soiree) { bilan(); }
    if (sc.teaser) { controlerTeaser(sc.teaser); }
    (sc.exige || []).forEach(function(m) { if (!sorties.some(function(x) { return new RegExp(m).test(x); })) { echec("message jamais recu : " + m); } });
    if (sc.exige && (barre.vue !== "set" || file.length)) { echec("a la fin Mixxx affiche " + barre.vue + ", ordres restants " + file.length); }
    if (barre.vues.length) { lignes.push(hh() + "  [vues ouvertes : " + barre.vues.join(", ") + "]"); }
    if (plusHaut > 0) { lignes.push(hh() + "  [gain : jusqu'a " + plusHaut.toFixed(2) + " dB, a la fin " + db(1).toFixed(2) + " et " + db(2).toFixed(2) + "]"); }
    lignes.push(hh() + "  -- fin : pitch decks " + decks[1].pitch_adjust + " / " + decks[2].pitch_adjust + (fini ? "" : " (duree max atteinte)"));
    return lignes.join("\n");
}
return {run: run, preparer: preparer, executer: executer, filmer: filmer, avancer: function() { now += 20; avancer(); }, tick: function() { timer(); return trace(); }};
