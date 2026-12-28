// Faux Mixxx : deux decks, une playlist, une horloge simulée.
var now = 1e6, t0 = 1e6, sel = 0, timer = null, autres = {}, sorties = [], lignes = [];
var panne = false, permis = false, arrets = [], surMessage = null;
function __now() { return now; }
function __nolog() {}
function hh() { var s = ((now - t0) / 1000).toFixed(1); while (s.length < 6) { s = " " + s; } return s; }
function echec(texte) { lignes.push(hh() + "  ECHEC " + texte); }
function neuf() { return {play: 0, playposition: 0, vue: 0, vueA: 0, bpm: 0, fbpm: 0, rate: 0, sync_enabled: 0, pitch_adjust: 0, keylock: 0, quantize: 0, volume: 1, track_loaded: 0, track_samples: 0, track_samplerate: 44100, loop_enabled: 0, beatloop_size: 4, loop_start_position: -1, loop_end_position: -1, boucle: null, aPoser: 0, cle: "", file_key: 1}; }
var decks = {1: neuf(), 2: neuf()};
// Barre de gauche de Mixxx : des noeuds repliables ; la ligne atteinte au clavier s'affiche 300 ms après le dernier pas.
// La liste du set est la deuxième playlist. « Tracks » et « A verifier » contiennent aussi quelques morceaux du set.
var barre = {tracks: false, auto: false, playlists: true, ligne: "set", vue: "set", affichee: 0, filtre: false, vues: []};
var ETRANGERS = []; for (var e = 0; e < 40; e++) { ETRANGERS.push("Etranger - morceau " + e); }
var LISTES = {set: sc.cles, tracks: ETRANGERS.slice(0, 3).concat(sc.cles[0], ETRANGERS.slice(3), sc.cles.slice(5, 9)), verifier: [sc.cles[20], sc.cles[3], sc.cles[7]], auto: [], test: []};
function lignesBarre() {
    return ["tracks"].concat(barre.tracks ? ["manquants", "caches"] : [], ["auto"], barre.auto ? ["auto crates"] : [], ["playlists"],
        barre.playlists ? ["verifier", "set", "test"] : [], ["crates", "computer", "recordings", "history", "analyze", "itunes", "rekordbox", "serato"]);
}
function aller(ligne, delai) { barre.ligne = ligne; barre.affichee = now + delai; }
function liste() {
    if (barre.affichee && now >= barre.affichee) { barre.affichee = 0; if (barre.vue !== barre.ligne) { barre.vue = barre.ligne; barre.vues.push(barre.vue); sel = -1; } }
    var l = LISTES[barre.vue] || [];
    return barre.filtre ? l.slice(0, 2) : l;
}
function num(g) { var m = /^\[Channel(\d)\]$/.exec(g); return m ? Number(m[1]) : 0; }
function morceau(cle) { for (var i = 0; i < sc.plan.length; i++) { if (sc.plan[i].a.cle === cle) { return sc.plan[i].a; } if (sc.plan[i].b.cle === cle) { return sc.plan[i].b; } } return null; }
// Vraie position d'un deck, en temps de sa grille (le moteur, lui, lit une position rafraîchie 15 fois par seconde si sc.reel).
function position(n) { var d = decks[n], m = morceau(d.cle); return m ? (d.playposition * sc.durees[d.cle] - m.t0) * m.bpm / 60 : -1; }
function audible(n) { var d = decks[n]; return d.play && d.volume > 0.01 && d.playposition < 1; }
// Journal des decks qui s'arrêtent. Un deck audible ne s'arrête que sur un ordre explicite.
function noterArret(n, cause) {
    var d = decks[n];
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
    if (d.beatloop_size < 1 && sc.plan.some(function(t) { return t.loops.some(function(l) { return l.serre; }); })) { lignes.push(hh() + "  ECHEC deck " + n + " : loop de " + d.beatloop_size + " temps ouverte au lieu d'etre resserree"); }
}
function bords(d) { d.loop_start_position = d.boucle[0] * d.track_samplerate * 2; d.loop_end_position = d.boucle[1] * d.track_samplerate * 2; }
function phase(n) { var p = position(n); return p - Math.floor(p); }
// Un deck muet calé sur un deck audible le rattrape de 5 % au plus, d'après leur place dans le temps (BpmControl::calcSyncAdjustment).
function calage(n) {
    var d = decks[n], o = decks[3 - n];
    if (!d.sync_enabled || !o.sync_enabled || !d.quantize || !o.play || d.volume > 0 || !(o.volume > 0) || (d.loop_enabled && d.boucle[1] - d.boucle[0] < 60 / morceau(d.cle).bpm - 1e-6)) { return 1; }
    var e = phase(3 - n) - phase(n); e -= Math.round(e);
    return Math.abs(e) > 0.2 ? 1.05 : Math.abs(e) > 0.01 ? 1 + Math.max(-0.05, Math.min(0.05, 0.7 * e)) : 1;
}
function avancer() {
    [1, 2].forEach(function(n) {
        var d = decks[n];
        if (d.aPoser && now >= d.aPoser) { d.aPoser = 0; basculerBoucle(n); }
        if (d.play && d.fbpm) {
            d.playposition += 0.02 * (d.bpm / d.fbpm) * calage(n) / sc.durees[d.cle];
            if (d.loop_enabled) { while (d.playposition * sc.durees[d.cle] >= d.boucle[1]) { d.playposition -= (d.boucle[1] - d.boucle[0]) / sc.durees[d.cle]; } }
            if (d.playposition >= 1) { d.playposition = 1; noterArret(n, "fin du fichier"); d.play = 0; }
        }
        if (!sc.reel || now - d.vueA >= 66) { d.vue = d.playposition; d.vueA = now; }
    });
}
var engine = {
    getValue: function(g, k) { var n = num(g); if (!n) { return autres[g + k] || 0; } var d = decks[n]; if (k === "key") { return d.file_key + Math.round(d.pitch_adjust); } if (k === "playposition") { return d.vue; } if (k === "beat_distance") { return phase(n); } return d[k] === undefined ? 0 : d[k]; },
    setValue: function(g, k, v) {
        var n = num(g);
        if (g === "[Playlist]" && k === "SelectTrackKnob") { var l = liste().length; if (l) { sel = ((sel + v) % l + l) % l; } return; }
        if (g === "[Playlist]" && k === "SelectPlaylist") { var b = lignesBarre(), i = b.indexOf(barre.ligne) + (v < 0 ? -1 : 1); aller(b[Math.max(0, Math.min(b.length - 1, i))], 300); return; }
        if (g === "[Playlist]" && k === "ToggleSelectedSidebarItem") { if (v > 0) { if (barre[barre.ligne] !== undefined) { barre[barre.ligne] = !barre[barre.ligne]; } aller(barre.ligne, 0); } return; }
        if (g === "[Library]" && k === "clear_search") { if (v > 0) { barre.filtre = false; sel = -1; } return; }
        if (!n) { autres[g + k] = v; return; }
        var d = decks[n];
        if (k === "LoadSelectedTrack") { if (panne || d.play || !liste()[sel]) { return; } var cle = liste()[sel], vol = d.volume; decks[n] = d = neuf(); d.cle = cle; d.track_loaded = 1; d.track_samples = (sc.durees[cle] || 200) * 44100 * 2; d.volume = vol; var m = morceau(cle); d.fbpm = d.bpm = m ? m.bpm : 120; return; }
        if (k === "rate" && v === 0) { d.bpm = d.fbpm; }
        if (k === "sync_enabled" && v === 1) { var o = decks[3 - n]; if (o.sync_enabled && o.bpm) { d.bpm = o.bpm; } }
        if (k === "pitch_adjust" && v !== d.pitch_adjust) { var mm = morceau(d.cle); var temps = mm ? (d.playposition * sc.durees[d.cle] - mm.t0) * mm.bpm / 60 : -1; lignes.push(hh() + "  [deck " + n + " pitch " + d.pitch_adjust.toFixed(2) + " -> " + v.toFixed(2) + " a " + temps.toFixed(2) + " temps du morceau (mesure " + (mm ? ((temps - (temps % 4 + 4) % 4) / 4 + 1) : "?") + "), lecture " + d.play + "]"); }
        if (k === "beatloop_activate") { if (v) { d.aPoser = now + (sc.retardBoucle || 0); } return; }
        if (k === "reloop_toggle") { if (v && (d.loop_enabled || d.boucle)) { d.loop_enabled = d.loop_enabled ? 0 : 1; } return; }
        if (k === "beatloop_size" && d.loop_enabled) { d.boucle[1] = d.boucle[0] + v * 60 / morceau(d.cle).bpm; bords(d); if (v < 1) { lignes.push(hh() + "  [deck " + n + " loop resserree a " + v + " temps, debut " + ((d.boucle[0] - morceau(d.cle).t0) * morceau(d.cle).bpm / 60).toFixed(2) + "]"); } }
        if (k === "play" && !v && d.play) { noterArret(n, "pause"); }
        // Au départ, avec quantize, Mixxx cale l'entrant sur la phase du deck qui joue, au temps le plus proche.
        if (k === "play" && v && !d.play && sc.reel && d.quantize && decks[3 - n].play) {
            var p = position(n), f = position(3 - n), ecart = (f - Math.floor(f)) - (p - Math.floor(p));
            d.playposition += (ecart - Math.round(ecart)) * 60 / d.fbpm / sc.durees[d.cle];
        }
        d[k] = v;
        if (k === "playposition") { d.vue = v; d.vueA = now; }
        if (k === "bpm") { var x = 3 - n; if (decks[x].sync_enabled && d.sync_enabled) { decks[x].bpm = v; } }
    },
    getPlayer: function(g) { var n = num(g); return {get artist() { return decks[n].cle.split(" - ")[0]; }, get title() { return decks[n].cle.split(" - ").slice(1).join(" - "); }}; },
    beginTimer: function(ms, f) { timer = f; return 1; }
};
var midi = {sendSysexMsg: function(o) { var t = ""; for (var i = 3; i < o.length - 1; i++) { t += String.fromCharCode(o[i]); } lignes.push(hh() + "  " + t); sorties.push(t); if (surMessage) { surMessage(t); } }};
