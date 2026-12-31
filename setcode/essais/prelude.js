// Faux Mixxx : quatre decks, une playlist, une horloge simulée. Le set joue sur 1 et 2, le module quatre platines sur 3 et 4.
var now = 1e6, t0 = 1e6, sel = 0, timer = null, autres = {"[App]num_decks": sc.platines || 2}, sorties = [], lignes = [];
var panne = false, permis = false, arrets = [], surMessage = null;
function __now() { return now; }
function __nolog() {}
function hh() { var s = ((now - t0) / 1000).toFixed(1); while (s.length < 6) { s = " " + s; } return s; }
function echec(texte) { lignes.push(hh() + "  ECHEC " + texte); }
function neuf() { return {play: 0, playposition: 0, vue: 0, vueA: 0, bpm: 0, fbpm: 0, rate: 0, sync_enabled: 0, pitch_adjust: 0, keylock: 0, quantize: 0, volume: 1, pregain: 1, track_loaded: 0, track_samples: 0, track_samplerate: 44100, loop_enabled: 0, beatloop_size: 4, loop_start_position: -1, loop_end_position: -1, boucle: null, aPoser: 0, cle: "", file_key: 1, pfl: 0, main_mix: 1, orientation: 1}; }
var decks = {1: neuf(), 2: neuf(), 3: neuf(), 4: neuf()}, TOUS = [1, 2, 3, 4];
decks[3].orientation = 0; decks[4].orientation = 2;        // les côtés du crossfader, posés une fois par le mapping de la FLX2
function paire(n) { return n > 2 ? 7 - n : 3 - n; }
// Barre de gauche de Mixxx : des noeuds repliables ; la ligne atteinte au clavier s'affiche 300 ms après le dernier pas.
// La liste du set est la deuxième playlist. « Tracks » et « A verifier » contiennent aussi quelques morceaux du set.
var barre = {tracks: false, auto: false, playlists: true, ligne: "set", vue: "set", affichee: 0, filtre: false, vues: []};
var ETRANGERS = []; for (var e = 0; e < 40; e++) { ETRANGERS.push("Etranger - morceau " + e); }
var LISTES = {set: sc.cles, tracks: ETRANGERS.slice(0, 3).concat(sc.cles[0], ETRANGERS.slice(3), sc.cles.slice(5, 9)), verifier: [sc.cles[20], sc.cles[3], sc.cles[7]], auto: [], test: []};
// sc.ajoute : ce morceau vient d'entrer dans la liste du set ; Mixxx ne le montre qu'une fois la liste rouverte.
var perimee = !!sc.ajoute;
function lignesBarre() {
    return ["tracks"].concat(barre.tracks ? ["manquants", "caches"] : [], ["auto"], barre.auto ? ["auto crates"] : [], ["playlists"],
        barre.playlists ? ["verifier", "set", "test"] : [], ["crates", "computer", "recordings", "history", "analyze", "itunes", "rekordbox", "serato"]);
}
function aller(ligne, delai) { barre.ligne = ligne; barre.affichee = now + delai; }
function liste() {
    if (barre.affichee && now >= barre.affichee) { barre.affichee = 0; if (barre.vue !== barre.ligne) { barre.vue = barre.ligne; barre.vues.push(barre.vue); sel = -1; } }
    if (barre.vue !== "set") { perimee = false; }
    var l = LISTES[barre.vue] || [];
    if (perimee) { l = l.filter(function(c) { return c !== sc.ajoute; }); }
    return barre.filtre ? l.slice(0, 2) : l;
}
// 16 : le sampler du teaser ; sc.sampler : le morceau qu'il porte (pousse : son retard au départ, en temps), absent : vide.
function num(g) { var m = /^\[Channel(\d)\]$/.exec(g); return m ? Number(m[1]) : g === "[Sampler16]" ? 16 : 0; }
var teaser = {pire: 0, ouvert: null, haut: 0, ecrit: 0, piege: false};
function canal(g) { var m = /\[Channel(\d)\]/.exec(g); return m ? Number(m[1]) : 0; }      // l'EQ d'un deck est dans un autre groupe
// Les morceaux que seuls les essais et les extraits font jouer.
var AILLEURS = {}, ESSAIS = [];
sc.ordres.forEach(function(o) { if (o.tr) { AILLEURS[o.tr.a.cle] = o.tr.a; AILLEURS[o.tr.b.cle] = o.tr.b; ESSAIS.push(o.tr); } if (o.c === "extrait") { AILLEURS[o.m.cle] = o.m; } });
function morceau(cle) {
    for (var i = 0; i < sc.plan.length; i++) { if (sc.plan[i].a.cle === cle) { return sc.plan[i].a; } if (sc.plan[i].b.cle === cle) { return sc.plan[i].b; } }
    return AILLEURS[cle] || null;
}
// Vraie position d'un deck, en temps de sa grille (le moteur, lui, lit une position rafraîchie 15 fois par seconde si sc.reel).
function position(n) { var d = decks[n], m = morceau(d.cle); return m ? (d.playposition * sc.durees[d.cle] - m.t0) * m.bpm / 60 : -1; }
function audible(n) { var d = decks[n]; return d.play && d.volume > 0.01 && d.playposition < 1; }

// Garde-fous des quatre platines, permanents. Qui écrit : le module (dansModule), une main (aLaMain), ou le set.
// mode : ce que le script annonce ; lances : decks 3 et 4 lancés par le module ; salle : le dernier ordre est un extrait confirmé pour la salle ;
// passe : l'extrait en cours, au casque ou en salle {o, debut, a, tr, f, niveau, haut} (« controlerExtrait », fin.js) ; reliquat : ticks laissés
// au module qui plante (sc.net) pour arrêter ce qu'il n'a pas pu arrêter tout de suite.
// dus : ceux qui l'étaient au début de l'appel en cours, que le module a le droit de finir de rendre même revenu en mode 2.
// piege : les appels au moteur qui échouent {fois, k, sens, n}, dans le module seulement. journal : écritures sur 1 et 2 pendant ce tick.
var dansModule = false, aLaMain = false, mode = 2, lances = {3: false, 4: false}, dus = {}, salle = null, passe = null, reliquat = 0, piege = null, journal = [], fautes = {};
function faute(texte) { fautes[texte] = (fautes[texte] || 0) + 1; if (fautes[texte] < 4) { echec(texte); } }      // répétée à chaque tick, elle noierait le reste
function pieger(g, k, sens) {
    if (!dansModule || !piege || piege.fois <= 0 || (piege.k && piege.k !== k) || (piege.sens && piege.sens !== sens) || (piege.n && piege.n !== canal(g))) { return; }
    piege.fois--; piege.pris = (piege.pris || 0) + 1;
    throw new Error("piege " + sens + " " + g + k);
}
function garder(g, k, v) {
    var n = canal(g);
    if (dansModule && (typeof v !== "number" || !isFinite(v))) { faute("le module ecrit " + v + " dans " + g + k); }
    if (n === 1 || n === 2) {
        journal.push(g + k + "=" + v);
        if (dansModule) { faute("le module ecrit sur le deck " + n + " (" + k + ")"); }
    }
    if (n < 3 || aLaMain) { return; }
    if (!dansModule) { faute("le set ecrit sur le deck " + n + " (" + k + ")"); }
    if (mode !== 4 && !lances[n] && !dus[n]) { faute("deck " + n + " touche en mode 2 (" + k + ")"); }
    if (autres["[App]num_decks"] < 4) { faute("deck " + n + " touche alors que Mixxx n'a que " + autres["[App]num_decks"] + " decks"); }
    if (k === "sync_enabled" && v) { faute("deck " + n + " mis en Sync"); }
    if (k === "LoadSelectedTrack" && decks[n].main_mix) { faute("deck " + n + " charge avec main_mix a 1"); }
    if (decks[n].play && !lances[n] && k !== "main_mix" && k !== "pregain" && k !== "pitch_adjust" && !/^parameter/.test(k)) { faute("deck " + n + " joue a la main, le module y ecrit " + k); }
}
// Un deck 3 ou 4 lancé par le module ne s'entend en salle, et ne donne son tempo au set, que pendant un extrait confirmé.
function controlerQuatre() {
    [3, 4].forEach(function(n) {
        var d = decks[n];
        if (!d.play) { lances[n] = false; }
        if (!lances[n] || !d.main_mix || d.ouvert) { return; }      // ouvert : remis à 1 par une main, le module a un tick pour le reprendre
        if (!salle || n !== 3) { faute("deck " + n + " lance par le module avec main_mix a 1 hors d'un extrait confirme" + (d.volume > 0 ? ", audible en salle" : "")); return; }
        if (![1, 2].some(function(x) { return decks[x].play && decks[x].sync_enabled; })) { faute("extrait en salle alors qu'aucun deck du set n'est en Sync"); }
        if (d.volume > salle.volume / 100 + 0.001 && !d.leve) { faute("extrait en salle a " + d.volume.toFixed(2) + " pour " + salle.volume + " demandes"); }
    });
}

// Journal des decks qui s'arrêtent. Un deck audible ne s'arrête que sur un ordre explicite.
function noterArret(n, cause) {
    var d = decks[n];
    if (n > 2) {
        if (sc.soiree) { lignes.push(hh() + "  [deck " + n + " " + cause + " a " + position(n).toFixed(1) + " temps]"); }
        if (passe && passe.debut) { lignes.push(hh() + "  [extrait : " + (position(3) - passe.o.de).toFixed(1) + " temps joues, " + (passe.o.salle ? "fader" : "gain") + " jusqu'a " + passe.haut.toFixed(2) + ", " + passe.niveau.toFixed(2) + " a l'arret]"); }
        // net : arrêt voulu sans fondu. Arrêté à la main ou par « tout couper », permis.
        if (n === 3 && salle && d.main_mix && d.volume > 0.02 && !permis && !sc.net) { echec("extrait coupe net en salle, volume " + d.volume.toFixed(2)); }
        return;
    }
    arrets.push({t: now, deck: n, volume: d.volume, cause: cause});
    if (!sc.soiree) { return; }
    lignes.push(hh() + "  [deck " + n + " " + cause + ", volume " + d.volume.toFixed(2) + "]");
    // Un fichier qui finit sur la queue de son fondu, l'autre deck à fond, n'est pas une coupure.
    if (cause === "fin du fichier" && (sc.auBout || (d.volume < 0.1 && decks[3 - n].play && decks[3 - n].volume > 0.99))) { return; }
    if (d.volume > 0.01 && !permis) { echec("deck " + n + " audible arrete (" + cause + "), volume " + d.volume.toFixed(2)); }
}
// beatloop_activate est une bascule, passée au thread de l'interface : jamais immédiate. Le début se pose sur le temps
// de grille le plus proche ; une boucle qui dépasserait la fin du fichier est refusée sans rien dire.
function basculerBoucle(n) {
    var d = decks[n], m = morceau(d.cle);
    if (d.loop_enabled) { d.loop_enabled = 0; return; }
    if (!m) { return; }
    var p = position(n), debut = m.t0 + (d.quantize ? Math.round(p / Math.min(1, d.beatloop_size)) * Math.min(1, d.beatloop_size) : p) * 60 / m.bpm, fin = debut + d.beatloop_size * 60 / m.bpm;
    if (debut < 0 || fin > sc.durees[d.cle]) { return; }
    d.boucle = [debut, fin]; bords(d); d.loop_enabled = 1;
    if (d.beatloop_size < 1 && (n > 2 ? ESSAIS : sc.plan).some(function(t) { return t.loops.some(function(l) { return l.serre; }); })) { lignes.push(hh() + "  ECHEC deck " + n + " : loop de " + d.beatloop_size + " temps ouverte au lieu d'etre resserree"); }
}
function bords(d) { d.loop_start_position = d.boucle[0] * d.track_samplerate * 2; d.loop_end_position = d.boucle[1] * d.track_samplerate * 2; }
function phase(n) { var p = position(n); return p - Math.floor(p); }
// Un deck muet calé sur un deck audible le rattrape de 5 % au plus, d'après leur place dans le temps (BpmControl::calcSyncAdjustment).
function calage(n) {
    var d = decks[n], o = decks[paire(n)];
    if (!d.sync_enabled || !o.sync_enabled || !d.quantize || !o.play || d.volume > 0 || !(o.volume > 0) || (d.loop_enabled && d.boucle[1] - d.boucle[0] < 60 / morceau(d.cle).bpm - 1e-6)) { return 1; }
    var e = phase(paire(n)) - phase(n); e -= Math.round(e);
    return Math.abs(e) > 0.2 ? 1.05 : Math.abs(e) > 0.01 ? 1 + Math.max(-0.05, Math.min(0.05, 0.7 * e)) : 1;
}
function avancer() {
    var cales = TOUS.map(calage);                  // toutes prises au même instant : sinon le deck 2 vise un deck 1 qui a déjà avancé, 16 ms trop loin
    TOUS.forEach(function(n, i) {
        var d = decks[n];
        if (d.aPoser && now >= d.aPoser) { d.aPoser = 0; basculerBoucle(n); }
        if (d.play && d.fbpm) {
            d.playposition += 0.02 * (d.bpm / d.fbpm) * cales[i] / sc.durees[d.cle];
            if (d.loop_enabled) { while (d.playposition * sc.durees[d.cle] >= d.boucle[1]) { d.playposition -= (d.boucle[1] - d.boucle[0]) / sc.durees[d.cle]; } }
            if (d.playposition >= 1) { d.playposition = 1; noterArret(n, "fin du fichier"); d.play = 0; }
        }
        if (!sc.reel || now - d.vueA >= 66) { d.vue = d.playposition; d.vueA = now; }
    });
    suivreTeaser();
}
// Le deck dont `n` prend le tempo quand on le met en Sync (EngineSync::findBpmMatchTarget). Pour les decks du set, leur paire en Sync ;
// à défaut, mesuré sur un vrai Mixxx, un deck 3 ou 4 qui joue, même muet : sauf si main_mix est à 0, ou si la paire s'entend.
function modele(n) {
    var o = decks[paire(n)], ailleurs = (n > 2 ? [1, 2] : [3, 4]).map(function(x) { return decks[x]; }).filter(function(x) { return x.main_mix && x.bpm; });
    var enSync = ailleurs.filter(function(x) { return x.sync_enabled; })[0], joue = ailleurs.filter(function(x) { return x.play; });
    if (o.sync_enabled && o.bpm) { return o; }
    if (enSync) { return enSync; }
    if (o.play && o.volume > 0) { return null; }
    return joue.filter(function(x) { return x.volume > 0; })[0] || joue.pop() || null;
}
function facteur(fbpm, cible) { var r = fbpm / cible; return r * r > 2 ? 2 : r * r < 0.5 ? 0.5 : 1; }      // SyncControl::determineBpmMultiplier
function propager(n) { TOUS.forEach(function(x) { if (x !== n && decks[x].sync_enabled && decks[n].sync_enabled) { decks[x].bpm = decks[n].bpm; } }); }
// Au départ, avec quantize, le deck se cale sur la phase d'un deck qui joue : celui en Sync, sinon le premier, jamais un main_mix à 0.
function guide(n) {
    if (n < 3 && decks[3 - n].play) { return sc.reel ? 3 - n : 0; }
    var x = TOUS.filter(function(k) { return k !== n && decks[k].play && decks[k].main_mix; });
    return x.filter(function(k) { return decks[k].sync_enabled; })[0] || x[0] || 0;
}
// La transition à rapport de tempo dont `n` porte l'entrant, si c'en est une. L'autre deck du set porte alors le sortant.
function enRapport(n) { return n > 2 ? undefined : sc.plan.filter(function(t) { return t.rapport && t.b.cle === decks[n].cle && t.a.cle === decks[3 - n].cle; })[0]; }
// De combien : le prochain temps de `n` doit tomber sur un temps de l'autre, même deux fois plus rapide ou plus lent (BpmControl::getBeatMatchPosition).
// Entre 1 et 2, le modèle d'origine : la phase seule, tempos supposés égaux, sauf avec un rapport.
function accroche(n, o) {
    var r = n > 2 || enRapport(n) ? decks[o].bpm / decks[n].bpm : 1, x = position(o) + (1 - phase(n)) * r;
    x -= Math.floor(x); x = (x > 0.875 ? x - 1 : x) / r;
    return x > 0.5 ? x - 1 : x < -0.5 ? x + 1 : x;
}
var engine = {
    getValue: function(g, k) {
        var n = num(g);
        if (n === 16 && teaser.piege && !aLaMain) { teaser.piege = false; throw new Error("piege sampler"); }
        pieger(g, k, "lit");
        if (canal(g) > 2 && !aLaMain && mode !== 4 && !lances[canal(g)] && !dus[canal(g)]) { faute("deck " + canal(g) + " lu en mode 2 (" + k + ")"); }
        if (!n) { return autres[g + k] === undefined ? (/^\[EqualizerRack/.test(g) && canal(g) > 2 ? 1 : 0) : autres[g + k]; }
        var d = decks[n];
        if (k === "key") { return d.file_key + Math.round(d.pitch_adjust); } if (k === "playposition") { return d.vue; } if (k === "beat_distance") { return phase(n); }
        return d[k] === undefined ? 0 : d[k];
    },
    setValue: function(g, k, v) { pieger(g, k, "ecrit"); garder(g, k, v); ecrire(g, k, v); if (canal(g) > 2) { controlerQuatre(); } },
    getPlayer: function(g) { var n = num(g); return {get artist() { return decks[n].cle.split(" - ")[0]; }, get title() { return decks[n].cle.split(" - ").slice(1).join(" - "); }}; },
    beginTimer: function(ms, f) { timer = f; return 1; }
};
// Fader 3 pendant un extrait en salle : baissé à la main, le module ne le remonte plus.
function surFader(avant, v) {
    if (aLaMain) { passe.niveau = v; passe.main = v < avant - 0.03 ? v : undefined; return; }
    if (v > passe.main + 0.001) { faute("extrait : fader laisse a " + passe.main.toFixed(2) + " par une main, remonte a " + v.toFixed(2)); }
}
function ecrire(g, k, v) {
    var n = num(g);
    if (n === 16) {
        if (!aLaMain) { teaser.ecrit++; if (typeof v !== "number" || !isFinite(v)) { echec("teaser : ecrit " + v + " dans " + k); } }
        decks[16][k] = k === "playposition" && sc.sampler ? v - (sc.sampler.pousse || 0) * 60 / sc.sampler.bpm / sc.sampler.duree : v;
        if (k === "playposition") { decks[16].vue = v; decks[16].vueA = now; }
        return;
    }
    if (g === "[Playlist]" && k === "SelectTrackKnob") { var l = liste().length; if (l) { sel = ((sel + v) % l + l) % l; } return; }
    if (g === "[Playlist]" && k === "SelectPlaylist") { var b = lignesBarre(), i = b.indexOf(barre.ligne) + (v < 0 ? -1 : 1); aller(b[Math.max(0, Math.min(b.length - 1, i))], 300); return; }
    if (g === "[Playlist]" && k === "ToggleSelectedSidebarItem") { if (v > 0) { if (barre[barre.ligne] !== undefined) { barre[barre.ligne] = !barre[barre.ligne]; } aller(barre.ligne, 0); } return; }
    if (g === "[Library]" && k === "clear_search") { if (v > 0) { barre.filtre = false; sel = -1; } return; }
    if (!n) { autres[g + k] = v; return; }
    var d = decks[n];
    if (k === "LoadSelectedTrack") {
        if (panne || d.play || !liste()[sel]) { return; }
        var cle = liste()[sel], avant = d, m = morceau(cle);
        decks[n] = d = neuf(); d.cle = cle; d.track_loaded = 1; d.track_samples = (sc.durees[cle] || 200) * 44100 * 2; d.volume = avant.volume; d.pregain = avant.pregain; d.fbpm = d.bpm = m ? m.bpm : 120;
        // Sur 3 et 4, le pire : rien d'autre que le morceau ne change, tempo compris. Le module doit tout remettre lui-même.
        if (n > 2) {
            ["sync_enabled", "pitch_adjust", "keylock", "quantize", "beatloop_size", "pfl", "main_mix", "orientation"].forEach(function(x) { d[x] = avant[x]; });
            d.bpm *= avant.fbpm ? avant.bpm / avant.fbpm : 1; d.playposition = d.vue = 0.4;
        // Sur 1 et 2 aussi, Mixxx garde la vitesse du morceau d'avant ; sc.vitesse : celle laissée avant le début du banc.
        } else { d.bpm *= avant.fbpm ? avant.bpm / avant.fbpm : sc.vitesse || 1; }
        return;
    }
    if (k === "rate" && v === 0) { d.bpm = d.fbpm; if (n > 2) { propager(n); } }
    if (k === "sync_enabled" && v === 1) { var o = modele(n); if (o) { d.bpm = o.bpm * facteur(n < 3 ? d.bpm : d.fbpm, o.bpm); } }
    if (k === "pitch_adjust" && v !== d.pitch_adjust) { var mm = morceau(d.cle); var temps = mm ? (d.playposition * sc.durees[d.cle] - mm.t0) * mm.bpm / 60 : -1; lignes.push(hh() + "  [deck " + n + " pitch " + d.pitch_adjust.toFixed(2) + " -> " + v.toFixed(2) + " a " + temps.toFixed(2) + " temps du morceau (mesure " + (mm ? ((temps - (temps % 4 + 4) % 4) / 4 + 1) : "?") + "), lecture " + d.play + "]"); }
    if (k === "beatloop_activate") { if (v) { d.aPoser = now + (sc.retardBoucle || 0); } return; }
    if (k === "reloop_toggle") { if (v && (d.loop_enabled || d.boucle)) { d.loop_enabled = d.loop_enabled ? 0 : 1; } return; }
    if (k === "beatloop_size" && d.loop_enabled) { d.boucle[1] = d.boucle[0] + v * 60 / morceau(d.cle).bpm; bords(d); if (v < 1) { lignes.push(hh() + "  [deck " + n + " loop resserree a " + v + " temps, debut " + ((d.boucle[0] - morceau(d.cle).t0) * morceau(d.cle).bpm / 60).toFixed(2) + "]"); } }
    if (k === "play" && !v && d.play) { noterArret(n, "pause"); }
    // Au départ, avec quantize, Mixxx cale l'entrant sur la phase du deck qui joue, au temps le plus proche.
    if (k === "play" && v && !d.play && d.quantize && guide(n)) { d.playposition += accroche(n, guide(n)) * 60 / d.fbpm / sc.durees[d.cle]; }
    if (enRapport(n)) {
        // Un déplacement attend le prochain bloc de son et relit alors quantize (EngineBuffer::processSeek) : remis avant, il recale quand même.
        // 100 ms : plus qu'un bloc de 4096 échantillons.
        if (k === "playposition") { d.place = now; }
        if (k === "quantize" && v && d.play && now - d.place < 100 && guide(n)) { d.playposition += accroche(n, guide(n)) * 60 / d.fbpm / sc.durees[d.cle]; }
        // sc.decale : l'entrant s'entend ce nombre de ms trop tard au départ (trop tôt si négatif), comme un vrai Mixxx qui tarde à le lancer.
        if (k === "play" && v && !d.play) { d.playposition -= (sc.decale || 0) / 1000 / sc.durees[d.cle]; }
    }
    // Sur un deck qui joue, le gain ne fait que descendre, sans à-coup.
    if (k === "beatjump") {
        if (d.loop_enabled) { echec("deck " + n + " : saut pendant une boucle"); }
        d.playposition += v * 60 / morceau(d.cle).bpm / sc.durees[d.cle]; d.saute = now; lignes.push(hh() + "  [deck " + n + " saut de " + v + " temps]"); return;
    }
    if (n < 3 && k === "pregain" && d.play && !permis && d.saute !== now) { var pas = 20 * Math.log10(v / d.pregain); if (!(pas < 0.001 && pas > -0.1)) { echec("deck " + n + " qui joue : gain change de " + pas.toFixed(2) + " dB d'un coup"); } }
    if (n > 2 && k === "play" && v && !d.play && d.cle) { lances[n] = dansModule; }
    // leve : niveau posé à la main ; le module a le droit d'en redescendre, jamais de le dépasser.
    if (n > 2 && k === "volume") { d.leve = aLaMain ? v : v <= d.leve ? v : 0; if (n === 3 && passe && passe.o.salle && lances[3]) { surFader(d.volume, v); } }
    if (n > 2 && k === "main_mix") { d.ouvert = aLaMain; }
    d[k] = v;
    if (k === "playposition") { d.vue = v; d.vueA = now; }
    if (k === "bpm") { propager(n); }
}
var midi = {sendSysexMsg: function(o) {
    var t = "", m; for (var i = 3; i < o.length - 1; i++) { t += String.fromCharCode(o[i]); }
    if (dansModule && t.indexOf("?") >= 0) { faute("message du module hors de l'ASCII : " + t); }
    lignes.push(hh() + "  " + t); sorties.push(t);
    if ((m = /^platines ([24])$/.exec(t))) { mode = Number(m[1]); }
    if (surMessage) { surMessage(t); }
}};

// Le sampler du teaser : chargé d'avance, il avance à son propre tempo. Tant qu'il s'entend, on mesure son écart réel à l'entrant.
decks[16] = neuf();
if (sc.sampler) {
    AILLEURS[sc.sampler.cle] = sc.sampler; sc.durees[sc.sampler.cle] = sc.sampler.duree;
    Object.assign(decks[16], {cle: sc.sampler.cle, track_loaded: 1, track_samples: sc.sampler.duree * 88200, fbpm: sc.sampler.bpm, bpm: sc.sampler.bpm});
}
function suivreTeaser() {
    var d = decks[16], p = sc.plan.filter(function(x) { return x.teaser; })[0];
    if (!d.play || !sc.sampler) { return; }
    d.playposition += 0.02 * d.bpm / d.fbpm / sc.sampler.duree;
    if (d.playposition >= 1) { d.playposition = 1; d.play = 0; return; }
    if (now - d.vueA >= 66) { d.vue = d.playposition; d.vueA = now; }
    if (!p || d.volume <= 0.01) { return; }
    teaser.haut = Math.max(teaser.haut, d.volume);
    var n = [1, 2].filter(function(x) { return decks[x].cle === p.b.cle; })[0];
    if (!n || !decks[n].play) { return; }
    var t = position(n) - p.entree;
    if (teaser.ouvert === null) { teaser.ouvert = t; }
    teaser.pire = Math.max(teaser.pire, Math.abs(position(16) + p.teaser.de - t));
}
function controlerTeaser(c) {
    var dits = sorties.filter(function(x) { return /^teaser /.test(x); }), d = decks[16];
    lignes.push(hh() + "  [teaser : ouvert a " + (teaser.ouvert === null ? "jamais" : teaser.ouvert.toFixed(2)) + ", pire ecart " + (teaser.pire * 469).toFixed(1) + " ms]");
    if (c.muet && !c.libre && teaser.haut > 0) { echec("teaser entendu"); }
    if (c.muet && teaser.ecrit) { echec("teaser : " + teaser.ecrit + " ecritures alors qu'il ne devait pas jouer"); }
    if (c.ouvert !== undefined && !(teaser.ouvert !== null && teaser.ouvert < c.ouvert)) { echec("teaser ouvert trop tard : " + teaser.ouvert); }
    if (c.pres !== undefined && teaser.pire > c.pres) { echec("teaser decale de " + teaser.pire.toFixed(3) + " temps"); }
    if (c.fin === null ? dits.length : !(dits.length && dits[dits.length - 1].indexOf(c.fin) >= 0)) { echec("teaser : derniere annonce « " + dits[dits.length - 1] + " »"); }
    if (!c.libre && (d.play || (teaser.ecrit && d.volume))) { echec("teaser laisse en route"); }
}
