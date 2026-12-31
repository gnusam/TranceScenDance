// Setcode : joue dans Mixxx un set écrit à l'avance (set.mix, compilé par setcode.py).
// Le script ne décide rien : il reçoit un plan par sysex sur le port « Midi Through »
// et actionne les contrôles de Mixxx au bon temps. Le set joue sur les decks 1 et 2 ; 3 et 4 restent libres, ou servent
// au module quatre platines (second bloc, en fin de fichier).
var Setcode = {};

(function() {
    const TICK = 20;
    const st = {buf: "", plan: [], cles: [], rang: 0, depliee: false, i: 0, phase: "repos", row: null, prep: [], charge: 0, depuis: 0, tons: {}, gains: {},
        a: 1, b: 2, bPret: false, clock: 0, last: 0, b0: 0, bpm: null, rap: null, loops: [], suite: false, fin: 0, vu: {}, cible: 0,
        direct: false, echec: false, echoue: 0, retenu: false, boucle: false, pose: 0, remonte: false, battement: 0, entendu: {1: 0, 2: 0}};

    // Mode soirée (st.direct) : le set tourne sans personne aux platines, un deck audible n'est jamais coupé.
    // echec : le deck dont le chargement a raté (faux si aucun) ; echoue : à quelle heure.
    const soiree = (direct) => Object.assign(st, {direct: direct, echec: false, echoue: 0, retenu: false, boucle: false, remonte: false, battement: 0});

    const ch = (n) => `[Channel${n}]`;
    const get = (n, k) => engine.getValue(ch(n), k);
    const set = (n, k, v) => engine.setValue(ch(n), k, v);
    const EQ = {basses: "parameter1", mediums: "parameter2", aigus: "parameter3"};

    const dire = function(texte) {
        console.log(`SETCODE ${texte}`);
        const octets = [0xF0, 0x7D, 0x40];
        for (let i = 0; i < texte.length && i < 200; i++) {
            const c = texte.charCodeAt(i);
            octets.push(c < 128 ? c : 63);
        }
        octets.push(0xF7);
        midi.sendSysexMsg(octets, octets.length);
    };

    const regler = function(n, piste, v) {
        const cle = `${n}${piste}`;
        if (st.vu[cle] !== undefined && Math.abs(st.vu[cle] - v) < (piste === "ton" ? 0.02 : 0.05)) { return; }
        st.vu[cle] = v;
        if (piste === "volume") {
            set(n, "volume", v / 100);
        } else if (piste === "ton") {
            set(n, "pitch_adjust", v);              // demi-tons, sans toucher au tempo
        } else {
            engine.setValue(`[EqualizerRack1_${ch(n)}_Effect1]`, EQ[piste], v / 100);
        }
    };

    const neutre = function(n, volume) {
        if (get(n, "loop_enabled")) { set(n, "reloop_toggle", 1); }
        regler(n, "volume", volume);
        ["basses", "mediums", "aigus"].forEach((p) => regler(n, p, 100));
        set(n, "orientation", 1);
        set(n, "quantize", 1);
        set(n, "keylock", 1);
        set(n, "pitch_adjust", 0);                  // tonalité d'origine
        st.vu[`${n}ton`] = 0;
        delete st.tons[n];
        set(n, "pregain", 1);                       // Mixxx garde sinon celui du morceau d'avant
        delete st.gains[n];
    };

    // Valeur d'une piste à un temps donné : segments droits entre les points.
    const valeur = function(points, t) {
        if (t <= points[0][0]) { return points[0][1]; }
        for (let i = 1; i < points.length; i++) {
            if (t <= points[i][0]) {
                const [t0, v0] = points[i - 1], [t1, v1] = points[i];
                return t1 === t0 ? v1 : v0 + (v1 - v0) * (t - t0) / (t1 - t0);
            }
        }
        return points[points.length - 1][1];
    };

    // Position du deck en secondes, puis en temps de la grille de Mixxx (t0 = premier temps).
    const auBout = (n) => !get(n, "play") && get(n, "playposition") >= 0.999;      // arrêté parce que son fichier est fini
    const duree = (n) => get(n, "track_samples") / get(n, "track_samplerate") / 2;
    const tempsDe = (n, m) => (get(n, "playposition") * duree(n) - m.t0) * m.bpm / 60;
    const allerA = (n, m, temps) => set(n, "playposition", (m.t0 + temps * 60 / m.bpm) / duree(n));

    // Tonalité des decks accordés : transposés jusqu'à leur mesure de retour, lue sur la position du morceau
    // (pas sur une horloge), puis ramenés à leur tonalité, d'un coup ou progressivement.
    const suivreTons = function() {
        Object.keys(st.tons).forEach((cle) => {
            const n = Number(cle), w = st.tons[n], pos = w.a === null ? 0 : tempsDe(n, w.m);
            if (w.a === null || pos < w.a) {
                regler(n, "ton", w.s);
            } else if (pos >= w.a + w.en) {
                set(n, "pitch_adjust", 0);
                st.vu[`${n}ton`] = 0;
                delete st.tons[n];
                dire(`ton ${w.i} deck ${n} revenu a 0 a ${pos.toFixed(2)} temps cle ${get(n, "key")}`);
            } else {
                regler(n, "ton", w.s * (1 - (pos - w.a) / w.en));
            }
        });
    };

    // Retour de l'entrant à son BPM : au tempo du sortant (w.de) jusqu'à sa mesure de retour, lue comme celle de la tonalité, puis ramené
    // au sien, d'un coup ou progressivement, pendant la transition ou après elle. Le sortant suit par le Sync, ou à la main s'il roule.
    // La montée ne revient jamais en arrière : une loop de l'entrant ne fait que la suspendre.
    const suivreBpm = function() {
        const w = st.bpm;
        if (!w) { return; }
        const pos = tempsDe(w.n, w.m);
        w.fait = Math.max(w.fait, w.a === null || pos < w.a ? 0 : pos >= w.a + w.en ? 1 : (pos - w.a) / w.en);
        const cible = w.de + (w.m.bpm - w.de) * w.fait;
        if (w.fait === 1 || Math.abs(cible - get(w.n, "bpm")) > 0.004) {
            set(w.n, "bpm", cible);
            if (st.roule) { set(st.a, "bpm", cible * st.roule.k); }
        }
        if (w.fait === 1) {
            st.bpm = null;
            dire(`bpm ${w.i} deck ${w.n} revenu a ${cible.toFixed(2)} a ${pos.toFixed(2)} temps`);
        }
    };

    // Rapport de tempo (tr.rapport) : p temps de l'entrant pour q temps du sortant. Le Sync de Mixxx ne connaît que 1, 2 et 1/2 : il reste
    // levé. L'entrant mène (courbe de tempo, retour au BPM) ; le sortant le suit à q/p, écrit par « tenirRapport » seul.
    // st.rap : corr, la correction de vitesse en cours ; fige : en phase, plus de correction ; vus : les dernières mesures ;
    // vise : la phase voulue, null si une loop l'a perdue ; voulu : le tempo demandé pour l'entrant, sourd s'il n'a pas été pris ;
    // aimant : l'heure où l'entrant retrouve quantize.
    const centrer = (x) => x - Math.round(x);
    const mediane = (l) => l.slice().sort((x, y) => x - y)[Math.floor(l.length / 2)];
    const tempoSortant = (tr) => (get(st.a, "play") ? get(st.a, "bpm") : tr.a.bpm);
    // Retard du sortant, en p-ièmes de ses temps : nul quand q temps de l'un tombent sur p temps de l'autre.
    const retard = (r) => centrer(r.q * get(st.b, "beat_distance") - r.p * get(st.a, "beat_distance") - r.vise);
    const aimanter = () => { if (st.rap && st.rap.aimant) { st.rap.aimant = 0; set(st.b, "quantize", 1); } };

    // L'entrant est posé à sa place exacte, quantize levé : Mixxx choisirait le temps le plus proche, un cran à côté pour 3/4 ou 2/3. Il ne
    // le déplace qu'un peu après et relit alors quantize, rendu une demi-seconde plus tard.
    const partirEnRapport = function(tr, t) {
        const [p, q] = tr.rapport, bpm = tempoSortant(tr) * p / q;
        // La position lue a jusqu'à 66 ms de retard, pas la place dans le temps.
        const x = (t + (get(st.a, "play") ? centrer(get(st.a, "beat_distance") - t) : 0) - st.cible) * p / q;
        st.rap = {p, q, corr: 0, fige: false, vus: [], n: 0, vise: (q * tr.entree - p * st.cible) % 1, voulu: bpm, sourd: false, aimant: Date.now() + 500};
        set(st.b, "quantize", 0);
        set(st.b, "bpm", bpm);
        allerA(st.b, tr.b, tr.entree + x);
        return Math.max(0, x);
    };

    const tenirRapport = function(maintenant) {
        const r = st.rap;
        if (!r || !st.b0) { return; }
        if (maintenant >= r.aimant) { aimanter(); }
        // Une loop d'un nombre entier de temps ne change pas la phase : la correction continue. Une plus courte, posée à la main, la fait sauter.
        if (r.sourd || r.vise === null || [st.a, st.b].some((n) => !get(n, "play") || (get(n, "loop_enabled") && get(n, "beatloop_size") % 1))) {
            r.vus = []; r.corr = 0; r.fige = false;
        } else {
            r.vus = [retard(r)].concat(r.vus).slice(0, 5);          // médiane de cinq : les deux decks peuvent être lus de part et d'autre d'un buffer
            r.n++;
            if (r.vus.length === 5 && r.n % 4 === 0) {
                const e = mediane(r.vus) / r.p;                     // en temps du sortant, rattrapé en 4 temps, sans dépasser 1,5 %
                r.fige = Math.abs(e) < (r.fige ? 0.012 : 0.003);
                r.corr = r.fige ? 0 : Math.max(-0.015, Math.min(0.015, e / 4));
            }
        }
        const bpm = get(st.b, "bpm") * r.q / r.p * (1 + r.corr);
        if (Math.abs(bpm - get(st.a, "bpm")) > 0.0001) { set(st.a, "bpm", bpm); }
    };

    // ecart > 0 : le sortant est en retard. Rien à dire si la phase est perdue ou si le sortant ne joue plus.
    const direRapport = function(tr, milieu) {
        const r = st.rap;
        if (!r || r.vise === null || !get(st.a, "play")) { return; }
        const ms = mediane(r.vus.length ? r.vus : [retard(r)]) * 60000 / (r.q * get(st.b, "bpm"));
        dire(`rapport ${tr.i} ${r.p}/${r.q} ecart ${ms.toFixed(1)} ms correction ${(100 * r.corr).toFixed(2)} %`);
        if (milieu && Math.abs(ms) > 15) { dire(`ATTENTION ${tr.i} : rapport hors phase ${ms.toFixed(0)} ms`); }
    };

    // Gain des entrants qui arrivent sur une intro faible : tr.gain donne les dB ajoutés selon la position du morceau. Il se pose
    // d'un coup sur un deck à l'arrêt, puis ne fait que descendre jusqu'à 1 (neutre), quoi qu'il arrive au set : st.gains ne tient
    // qu'au deck, ni « lache » ni la transition suivante ne l'oublient. Un potard plus bas que la courbe garde la main.
    // w.m : le morceau (null : inconnu, script rechargé) ; w.p : les points [temps du morceau, dB].
    const amplifier = function(n, tr, temps) {
        const db = tr.gain && tr.gain.length ? Math.min(9, valeur(tr.gain, temps)) : 0;
        if (!(db > 0)) { return; }
        set(n, "pregain", Math.pow(10, db / 20));
        st.gains[n] = {m: tr.b, p: tr.gain, i: tr.i, joueur: engine.getPlayer(ch(n))};
        dire(`gain ${tr.i} deck ${n} monte de ${db.toFixed(1)} dB`);
    };
    const suivreGain = function(n, w) {
        const bon = w.m && `${w.joueur.artist} - ${w.joueur.title}` === w.m.cle;
        const db = 20 * Math.log10(get(n, "pregain")), pos = bon ? tempsDe(n, w.m) : 0;
        const cible = bon ? Math.max(0, valeur(w.p, pos)) : 0;
        // 4 dB par seconde au plus (la courbe en demande 2) ; 1 quand on ne sait pas où en est le morceau.
        const suite = bon || get(n, "play") ? Math.max(cible, db - (bon ? 4 : 1) * TICK / 1000) : 0;
        if (suite < db) { set(n, "pregain", suite > 0.005 ? Math.pow(10, suite / 20) : 1); }
        if (!(db > 0.005) && (!bon || pos >= w.p[w.p.length - 1][0])) {
            delete st.gains[n];
            dire(`gain ${w.i} deck ${n} revenu a 0 a ${pos.toFixed(2)} temps`);
        }
    };
    const suivreGains = function() {
        Object.keys(st.gains).forEach((n) => {
            // Le reste du set ne doit jamais dépendre du gain : au moindre souci, retour lent à 1 sans la courbe.
            const w = st.gains[n];
            try { suivreGain(Number(n), w); } catch (e) { st.gains[n] = {m: null, i: w.i}; }
        });
    };

    const arreter = function() {
        st.phase = "repos";
        st.prep = [];
        st.vu = {};
        st.tons = {};
        st.bpm = st.rap = null;
        soiree(false);
        [1, 2].forEach((n) => { set(n, "play", 0); neutre(n, 100); });
        dire("arret");
    };

    // Mixxx ne laisse pas un script désigner une playlist, ni lire ce qui est affiché. On rouvre donc celle du set par la barre
    // de gauche, à l'aveugle : tout en haut, « entrees » lignes plus bas (« Playlists »), déplier, puis descendre au rang du set
    // (st.rang, donné par le serveur). Le morceau chargé ensuite dit si c'était la bonne liste.
    // Déplier un noeud déjà ouvert le replie : chaque hauteur s'essaie deux fois, la seconde le rouvre et le laisse comme il était.
    // Hauteurs : 2 d'ordinaire, 4 si « Tracks » est déplié, 3 si « Auto DJ » l'est.
    // Troisième valeur : vider le champ de recherche, qui masque des lignes s'il a servi.
    const VOIES = [[2, true, false], [2, true, true], [4, true, true], [4, true, true], [3, true, true], [3, true, true]];
    const DIRECTES = [[2, false, false], [2, false, true]];      // d'abord, si « Playlists » était ouvert la dernière fois
    const barre = (k, v) => engine.setValue("[Playlist]", k, v);
    const descendre = (n) => { for (let i = 0; i < n; i++) { barre("SelectPlaylist", 1); } };      // une ligne par envoi
    const ouvrirPlaylist = function(entrees, deplier) {
        for (let i = 0; i < 300; i++) { barre("SelectPlaylist", -1); }
        descendre(entrees);
        if (deplier) { barre("ToggleSelectedSidebarItem", 1); barre("ToggleSelectedSidebarItem", 0); }
        descendre(st.rang);
    };

    // Chargement sans dépendre du focus clavier : on déplace la sélection de la playlist affichée
    // (elle boucle en bas de liste), on charge, puis le morceau obtenu dit sur quelle ligne on est.
    // Seul le bon morceau prouve la bonne liste : « Tracks » contient aussi tous ceux du set.
    const charger = function(n, m, puis) {
        const joueur = engine.getPlayer(ch(n));
        const cle = () => (get(n, "track_loaded") && get(n, "track_samples") > 0 ? `${joueur.artist} - ${joueur.title}` : "");
        let etape = 0, depuis = 0, avant = "", ecarts = 0, perdu = false, voies = null, vider = false;
        st.prep.push(() => {
            const maintenant = Date.now();
            if (etape === 0 && st.direct && get(n, "play")) {
                // En soirée, un deck encore audible descend en 4 secondes avant d'être arrêté, puis rechargé.
                const v = get(n, "volume");
                if (v > 0) { set(n, "volume", Math.max(0, v - TICK / 4000)); } else { set(n, "play", 0); }
            } else if (etape === 0) {
                if (cle() === m.cle) {
                    if (voies) { dire(`liste du set rouverte deck ${n}`); }
                    st.depliee = true;
                    puis();
                    return true;
                }
                if (perdu && voies === null) {
                    voies = (st.depliee ? DIRECTES : []).concat(VOIES);
                    dire(`la liste affichee n'est pas celle du set, je la rouvre deck ${n}`);
                }
                if (perdu && voies.length && st.rang) {
                    const [entrees, deplier, recherche] = voies.shift();
                    ouvrirPlaylist(entrees, deplier);
                    vider = recherche; perdu = false; ecarts = 0;
                    etape = 4; depuis = maintenant;
                    return false;
                }
                if (perdu) {
                    dire(`ERREUR deck ${n} : impossible de charger [${m.titre}], obtenu [${joueur.title}]. La liste du set n'a pas pu etre rouverte dans Mixxx.`);
                    if (!st.direct) { arreter(); return true; }
                    // En soirée rien ne s'arrête : la préparation attend sur place, « relâcher » ou relancerChargement la relance.
                    perdu = false; voies = null; ecarts = 0; st.depliee = false;
                    st.echec = n; st.echoue = maintenant;
                    dire(`echec ${st.plan[st.i].i}`);
                    return false;
                }
                if (get(n, "play")) { set(n, "play", 0); }
                const total = st.cles.length;
                if (st.row === null) {
                    engine.setValue("[Library]", "sort_column", 23);      // colonne # de la playlist
                    engine.setValue("[Library]", "sort_order", 0);
                }
                const pas = st.row === null ? 1 : ((m.row - st.row) % total + total) % total;
                if (st.row !== null) { ecarts++; }
                if (pas) { engine.setValue("[Playlist]", "SelectTrackKnob", pas); }
                etape = 1; depuis = maintenant;
            } else if (etape === 1 && maintenant - depuis > 300 && maintenant - st.charge > 800) {
                avant = cle();
                set(n, "LoadSelectedTrack", 1);
                st.charge = maintenant;
                etape = 2; depuis = maintenant;
            } else if (etape === 2 && ((cle() !== "" && cle() !== avant) || maintenant - depuis > (voies ? 2000 : 5000))) {
                etape = 3; depuis = maintenant;
            } else if (etape === 3 && maintenant - depuis > 250) {
                const ligne = st.cles.indexOf(cle());
                // Un pas calculé peut manquer une fois (ligne changée à la main) ; deux fois, ou s'il ne charge rien, la liste n'est pas la bonne.
                perdu = cle() !== m.cle && (ligne < 0 || ecarts > 1 || (ecarts === 1 && cle() === avant));
                st.row = perdu || ligne < 0 ? null : ligne;
                etape = 0;
            } else if (etape === 4 && maintenant - depuis > 800) {      // Mixxx affiche la liste 300 ms après le dernier pas
                if (vider) { engine.setValue("[Library]", "clear_search", 1); engine.setValue("[Library]", "clear_search", 0); }
                etape = 5; depuis = maintenant;
            } else if (etape === 5 && maintenant - depuis > (vider ? 800 : 0)) {
                etape = 0;
            }
            return false;
        });
    };

    // Mixxx vient de démarrer : la liste du set s'ouvre d'avance, son premier morceau prêt sur le deck 1, à l'arrêt.
    // Rien si un deck sert déjà (script rechargé en cours de route).
    const ouvrirAvance = function(m) {
        if (st.phase !== "repos" || st.prep.length || [1, 2].some((n) => get(n, "track_loaded") || get(n, "play"))) { return; }
        charger(1, m, () => dire("liste du set prete"));
    };

    const preparerB = function() {
        const tr = st.plan[st.i];
        st.bPret = false;
        // Hors Sync le temps de se préparer : son tempo se règle ci-dessous sans toucher au deck qui joue. Mixxx l'applique un peu après.
        const calme = Date.now() + 100;
        set(st.b, "sync_enabled", 0);
        st.prep.push(() => Date.now() >= calme);
        charger(st.b, tr.b, () => {
            neutre(st.b, 0);
            tr.pistes.filter((p) => p.d === "b").forEach((p) => regler(st.b, p.k, valeur(p.p, st.depuis)));
            allerA(st.b, tr.b, tr.entree + st.depuis);
            amplifier(st.b, tr, tr.entree + st.depuis);
            // Entrant accordé : transposé jusqu'à sa mesure de retour (fin : là où il en sera à la fin de la transition).
            if (tr.ton) { st.tons[st.b] = {m: tr.b, s: tr.ton.s, a: tr.ton.fin ? null : tr.ton.a, en: tr.ton.en, prevu: tr.ton.a, i: tr.i}; suivreTons(); }
            if (tr.sync === false) {
                // Pas de calage : chacun garde son tempo, l'entrant part de son premier temps.
                [st.a, st.b].forEach((n) => set(n, "sync_enabled", 0));
                set(st.b, "rate", 0);
            } else if (tr.rapport) {
                [st.a, st.b].forEach((n) => set(n, "sync_enabled", 0));
                set(st.b, "bpm", tempoSortant(tr) * tr.rapport[0] / tr.rapport[1]);
            } else {
                // En soirée le sortant joue déjà : calé le premier, il garde son tempo et l'entrant le prend.
                if (st.direct && !get(st.a, "sync_enabled")) { set(st.a, "sync_enabled", 1); }
                // Mixxx choisit entre tempo normal, double et moitié d'après la vitesse du deck, qu'il garde d'un morceau à l'autre : 1 % de
                // trop, et un entrant à 113 BPM part à 160 au lieu de 80. Il est donc mis d'abord au tempo voulu.
                let double = 1;
                while (tr.b.bpm / (tr.a.bpm * double) > 1.42) { double *= 2; }
                while (tr.b.bpm / (tr.a.bpm * double) < 0.71) { double /= 2; }
                // Un sortant qui n'a pas encore retrouvé son BPM (« suivreBpm ») le donne tel qu'il est.
                set(st.b, "bpm", tempoSortant(tr) * double);
                // Quand rien ne joue, Mixxx aligne les decks sur le dernier calé : l'entrant d'abord, le sortant ensuite.
                set(st.b, "sync_enabled", 1);
                if (!get(st.a, "sync_enabled")) { set(st.a, "sync_enabled", 1); }
            }
            st.bPret = true;
            dire(`pret ${tr.i} deck ${st.b}`);
        });
    };

    // depuis > 0 : l'écoute démarre dans la transition, à ce nombre de temps de son début.
    // direct : la soirée, toujours jouée à la suite et prise avant la transition ; debut : du tout début du fichier.
    const lancer = function(i, avant, suite, depuis, direct, debut) {
        if (!st.plan[i]) { dire(`ERREUR pas de transition ${i + 1}`); return; }
        soiree(direct);
        // Chaque écoute repart du même état : rien ne joue, aucun deck calé sur l'autre.
        // (En soirée, un deck qui jouerait encore est baissé puis arrêté par « charger ».)
        [1, 2].forEach((n) => { if (!direct) { set(n, "play", 0); } set(n, "sync_enabled", 0); });
        st.i = i; st.suite = suite || direct; st.a = 1; st.b = 2; st.vu = {}; st.prep = []; st.tons = {}; st.bpm = st.rap = null;
        st.depuis = depuis > 0 && !direct ? depuis : 0;
        st.frais = true;                           // première transition d'une écoute : le sortant est à son tempo
        const tr = st.plan[i];
        st.cible = tr.depart;
        st.phase = "chargement";
        charger(st.a, tr.a, () => {
            neutre(st.a, 100);
            set(st.a, "rate", 0);
            // Sans calage ou avec un rapport, le sortant avance à son propre tempo pendant que l'horloge compte celui de l'entrant.
            const fait = st.depuis * (tr.sync === false ? tr.a.bpm / tr.b.bpm : tr.rapport ? tr.rapport[1] / tr.rapport[0] : 1);
            if (direct && debut) { set(st.a, "playposition", 0); return; }
            allerA(st.a, tr.a, st.depuis ? tr.depart + fait : Math.max(0, tr.depart - avant));
        });
        const demarrer = () => { set(st.a, "play", 1); st.phase = "attente"; dire(`joue ${tr.i}`); return true; };
        // En soirée la musique part sans attendre l'entrant : son chargement raté ne doit pas la retenir.
        if (direct) { st.prep.push(demarrer); preparerB(); } else { preparerB(); st.prep.push(demarrer); }
    };

    // La barre de mesure du sortant qui suit le temps t (mesures comptées depuis le point de départ).
    const barreApres = (tr, t) => tr.depart + 4 * (Math.floor((t - tr.depart) / 4) + 1);

    // Retenir (ou relâcher) la prochaine transition. Relâcher relance aussi un chargement raté.
    const retenir = function(v) {
        if (!st.direct) { dire("REFUS aucun set en cours"); return; }
        const tr = st.plan[st.i];
        st.retenu = v;
        st.battement = 0;                           // l'écran le voit sans attendre 2 secondes
        if (!v) {
            st.echec = false;
        } else if (st.phase === "attente" && !st.boucle && tempsDe(st.a, tr.a) < tr.depart) {
            st.cible = tr.depart;                   // un « maintenant » pas encore parti est annulé
        }
    };

    // La prochaine transition part à la prochaine barre de mesure ; déjà retenue en boucle, elle est relâchée.
    const enchainer = function() {
        if (!st.direct || st.phase !== "attente" || !(st.bPret || st.boucle)) { dire("REFUS rien a enchainer"); return; }
        const tr = st.plan[st.i];
        if (!st.boucle) { st.cible = barreApres(tr, tempsDe(st.a, tr.a)); }
        retenir(false);
    };

    // Avancer dans le morceau en cours, jusqu'à 8 temps avant la transition au plus tard. Le saut est un nombre entier de mesures :
    // la pulsation et le « 1 » ne bougent pas. Le reste (tonalité, départ de la transition) suit la position du morceau.
    const sauter = function(i, vers) {
        const tr = st.plan[st.i];
        if (!st.direct || st.phase !== "attente" || !tr || tr.i !== i || !get(st.a, "play")) { dire("REFUS saut, ce morceau n'est plus en attente"); return; }
        if (st.boucle || get(st.a, "loop_enabled")) { dire("REFUS saut, une boucle tourne"); return; }
        if (st.cible !== tr.depart) { dire("REFUS saut, le passage au suivant est lance"); return; }
        const t = tempsDe(st.a, tr.a), pas = 4 * Math.min(Math.round((vers - t) / 4), Math.floor((tr.depart - 8 - t) / 4));
        if (!(pas >= 4)) { dire("REFUS saut, trop pres"); return; }
        set(st.a, "beatjump", pas);
        // Le gain ajouté à une intro faible tombe avec le saut : sinon le passage fort arriverait bien trop fort.
        const w = st.gains[st.a];
        if (w) {
            const db = w.m ? Math.max(0, valeur(w.p, t + pas)) : 0, gain = Math.pow(10, db / 20);
            if (gain < get(st.a, "pregain")) { set(st.a, "pregain", gain); }
        }
        st.battement = Math.min(Math.max(st.battement, Date.now() - 1920), Date.now() - 1700);   // battement dans 0,1 à 0,3 s : la position lue a le temps de suivre
        dire(`saut ${tr.i} de ${t.toFixed(1)} a ${(t + pas).toFixed(1)}`);
    };

    // Écoute d'un seul retour (« ton » : de tonalité, « bpm » : au BPM) : l'entrant, transposé et au tempo du sortant s'il y a lieu, pile sur
    // ce retour ; un temps avant s'il est d'un coup, sinon on ne l'entendrait pas changer. Un rapport de tempo n'y fait rien de plus : l'entrant
    // joue seul, et tr.bpm.de, d'où il part, est déjà le tempo du sortant x p/q.
    const ecouterRetour = function(i, quoi = "ton") {
        const tr = st.plan[i], r = tr && tr[quoi];
        if (!r) { dire(quoi === "bpm" ? "ERREUR pas de retour au BPM sur cette transition" : "ERREUR pas d'accord de tonalite sur cette transition"); return; }
        const de = Math.max(0, r.a - (r.en ? 0 : 1));
        [1, 2].forEach((n) => { set(n, "play", 0); set(n, "sync_enabled", 0); });
        st.i = i; st.suite = false; st.a = 1; st.b = 2; st.vu = {}; st.prep = []; st.tons = {}; st.bpm = st.rap = null; st.depuis = 0;
        st.phase = "chargement";
        charger(1, tr.b, () => {
            neutre(1, 100);
            set(1, "rate", 0);
            if (tr.ton) { st.tons[1] = {m: tr.b, s: tr.ton.s, a: tr.ton.a, en: tr.ton.en, i: tr.i}; }
            if (tr.bpm) { st.bpm = {n: 1, m: tr.b, de: tr.bpm.de, a: tr.bpm.a, en: tr.bpm.en, i: tr.i, fait: 0}; }
            allerA(1, tr.b, de);
            amplifier(1, tr, de);
            suivreTons();
        });
        st.prep.push(() => {
            set(1, "play", 1);
            st.phase = "fin";
            st.fin = Date.now() + (r.a - de + r.en + 16) * 60000 / (tr.bpm ? Math.min(tr.bpm.de, tr.b.bpm) : tr.b.bpm);
            dire(`retour ${tr.i} ${quoi === "bpm" ? `bpm ${get(1, "bpm").toFixed(2)} vers ${tr.b.bpm.toFixed(2)}` : `ton ${get(1, "pitch_adjust").toFixed(2)} cle ${get(1, "key")} fichier ${get(1, "file_key")}`}`);
            return true;
        });
    };

    const lever = function(tr) {
        if (get(st.a, "loop_enabled")) { set(st.a, "reloop_toggle", 1); }
        if (st.boucle) { st.boucle = false; dire(`relache ${tr.i}`); }
    };

    // Une loop de moins d'un temps commence sur le sortant. Mixxx cale l'entrant sur la place du sortant dans son temps, qui ne
    // veut plus rien dire : il l'accélérerait jusqu'à 5 % et l'entrant tomberait à côté. Le sortant est donc décalé jusqu'à la fin.
    const rouler = function(bpm, t) {
        st.roule = {k: st.rap ? st.rap.q / st.rap.p : bpm > 0 ? get(st.a, "bpm") / bpm : 1, ecart: get(st.b, "beat_distance") - t};
        set(st.a, "sync_enabled", 0);
    };

    const transition = function(tr, maintenant) {
        const bpm = get(st.b, "bpm");
        st.clock += (maintenant - st.last) / 1000 * bpm / 60;
        // En soirée, départ tardif : le fichier du sortant se termine avant que l'entrant soit monté, qui monte alors en 2 secondes au plus.
        if (st.direct && auBout(st.a) && get(st.b, "volume") < 0.99) { st.clock += tr.temps * TICK / 2000; }
        const t = st.clock;
        if (tr.sync !== false && !tr.bpm) {        // retour au BPM demandé : « suivreBpm » tient le tempo
            const cible = st.b0 + (tr.b.bpm - st.b0) * valeur(tr.tempo, t) / 100;
            if (Math.abs(cible - bpm) > 0.004) {
                set(st.b, "bpm", cible);
                if (st.roule) { set(st.a, "bpm", cible * st.roule.k); }
            }
        }
        tr.pistes.forEach((p) => regler(p.d === "a" ? st.a : st.b, p.k, valeur(p.p, t)));
        st.loops.forEach((l) => {
            const n = l.d === "a" ? st.a : st.b;
            if (!l.etat && t >= l.a) {
                if (l.taille < 1 && l.d === "a" && !st.roule) { rouler(bpm, t); }
                if (st.rap && l.taille % 1) { st.rap.vise = null; }          // un tour qui n'est pas d'un nombre entier de temps décale la phase
                if (l.d === "b") { aimanter(); }                             // sa loop se pose sur un temps
                // « serre » : la loop précédente se raccourcit sans s'ouvrir, son début ne bouge pas et le kick reste en tête de tour.
                const enMarche = l.serre && get(n, "loop_enabled");
                set(n, "beatloop_size", l.taille);
                if (!enMarche) { set(n, "beatloop_activate", 1); }
                l.etat = 1;
            } else if (l.etat === 1 && !l.tenue && t >= l.a + l.taille * (l.n - 0.5)) {
                if (get(n, "loop_enabled")) { set(n, "reloop_toggle", 1); }
                l.etat = 2;
            }
        });
        if (!st.milieu && t >= tr.temps / 2) {
            st.milieu = true;
            dire(`milieu ${tr.i} tempo sortant ${get(st.a, "bpm").toFixed(2)} entrant ${bpm.toFixed(2)}`);
            direRapport(tr, true);
        }
        if (t < tr.temps) { return; }
        if (st.direct && !get(st.b, "play")) { set(st.b, "play", 1); dire(`ATTENTION ${tr.i} : l'entrant etait arrete, relance`); }
        direRapport(tr);
        aimanter();
        st.rap = null;
        set(st.a, "play", 0);
        neutre(st.a, 100);
        if (st.roule) {
            const e = get(st.b, "beat_distance") - t - st.roule.ecart;       // ce que l'entrant a dérivé pendant le roulement
            dire(`roulement ${tr.i} entrant ${((e - Math.round(e)) * 60000 / bpm).toFixed(0)} ms`);
            if (get(st.a, "loop_enabled")) { set(st.a, "reloop_toggle", 1); }
            set(st.a, "beatloop_size", 4);
            st.roule = null;
        }
        [st.a, st.b] = [st.b, st.a];
        if (st.direct) { lever(tr); }               // une boucle du preset qui déborderait garderait l'entrant sur place
        // Retour de tonalité ou de BPM « à la fin » : il part d'où l'entrant en est maintenant.
        const retours = [st.tons[st.a], st.bpm].filter((w) => w);
        retours.forEach((w) => { if (w.a === null) { w.a = tempsDe(st.a, w.m); } });
        const apres = Math.max(0, ...retours.map((w) => w.a + w.en - tempsDe(st.a, w.m)));      // temps qui restent avant la fin du dernier retour
        dire(`fini ${tr.i} tempo ${get(st.a, "bpm").toFixed(2)}`);
        if (st.suite && st.plan[st.i + 1]) {
            st.i++;
            st.phase = "attente";
            st.cible = st.plan[st.i].depart;
            preparerB();
        } else {
            st.phase = "fin";
            st.fin = maintenant + (st.suite ? 1e12 : (apres > 0 && apres <= 80 ? Math.max(32, apres + 16) : 32) * 60000 / (st.bpm ? Math.min(st.bpm.de, tr.b.bpm) : tr.b.bpm));
            if (st.direct) { st.bPret = false; dire(`dernier ${tr.i}`); }
        }
    };

    // La transition part : le sortant est à t temps, au point de départ visé (st.cible).
    const partir = function(tr, t) {
        st.frais = false; st.corrige = false; st.remonte = false;
        // Le sortant finit à l'instant de retrouver son BPM, ou n'a pas fini (« maintenant ») : il garde alors le tempo où il en est, l'entrant
        // se cale dessus.
        const w = st.bpm;
        if (w && tempsDe(st.a, w.m) >= w.a + w.en - 0.3) { w.a = w.en = 0; suivreBpm(); }
        if (st.bpm) { dire(`bpm ${w.i} deck ${st.a} interrompu a ${get(st.a, "bpm").toFixed(2)}`); st.bpm = null; }
        st.rap = null;
        st.clock = tr.rapport ? partirEnRapport(tr, t) : st.depuis > 0 ? st.depuis : Math.max(0, t - st.cible);
        set(st.b, "play", 1);
        st.depuis = 0;
        st.b0 = 0;
        st.milieu = false;
        st.vu = {};
        st.loops = tr.loops.map((l) => Object.assign({etat: 0}, l));
        st.roule = null;
        st.phase = "transition";
        const bpmA = get(st.a, "bpm");
        dire(`depart ${tr.i} a ${t.toFixed(2)} temps horloge ${st.clock.toFixed(2)} tempo sortant ${bpmA.toFixed(2)}`);
        if (Math.abs(bpmA - tr.a.bpm) > 0.05) { dire(`ATTENTION ${tr.i} : le sortant joue a ${bpmA.toFixed(2)} au lieu de ${tr.a.bpm.toFixed(2)}`); }
    };

    // Le script ne pilote plus rien ; tout ce qui sonne continue tel quel (lecture, volumes, EQ, boucles, tonalité, tempo).
    // Seules exceptions, le gain ajouté à un deck qui joue finit de redescendre et une correction de phase en cours est retirée du tempo
    // du sortant : personne d'autre ne le ferait.
    const lacher = function() {
        if (st.rap && st.rap.corr) { set(st.a, "bpm", get(st.b, "bpm") * st.rap.q / st.rap.p); }
        aimanter();
        st.phase = "repos";
        st.prep = [];
        st.tons = {};
        st.bpm = st.rap = null;
        Object.keys(st.gains).forEach((n) => { if (!get(n, "play")) { set(n, "pregain", 1); delete st.gains[n]; } });
        soiree(false);
        dire("lache");
    };

    // Reprendre le plan sur le deck qui joue (après un « lache », ou script rechargé) : il devient le sortant.
    const reprendre = function() {
        const joueur = (n) => engine.getPlayer(ch(n));
        const rang = (n) => st.plan.findIndex((tr) => tr.a.cle === `${joueur(n).artist} - ${joueur(n).title}`);
        // Les deux jouent : le plus fort ; à volume égal, le plus avancé dans le set.
        const a = [1, 2].filter((n) => get(n, "play")).sort((x, y) => get(y, "volume") - get(x, "volume") || rang(y) - rang(x))[0];
        if (!a) { dire("ERREUR reprise : aucun deck ne joue"); return; }
        const i = rang(a);
        if (i < 0) { dire(`ERREUR reprise : [${joueur(a).title}] n'est pas dans le plan`); return; }
        const tr = st.plan[i], avant = st.plan[i - 1], pos = tempsDe(a, tr.a), ton = get(a, "pitch_adjust");
        soiree(true);
        st.i = i; st.suite = true; st.a = a; st.b = 3 - a; st.vu = {}; st.prep = []; st.tons = {}; st.depuis = 0;
        st.frais = false;                           // son tempo reste ce qu'il est
        st.remonte = true;
        st.phase = "attente";
        st.cible = pos < tr.depart ? tr.depart : barreApres(tr, pos);
        lever(tr);                                  // une boucle restée en place l'empêcherait d'arriver au départ
        set(a, "quantize", 1);
        set(a, "orientation", 1);
        set(st.b, "sync_enabled", 0);               // l'autre deck ne doit pas lui imposer son tempo
        // Encore transposé par la transition précédente : son retour prévu tient s'il est devant, sinon il se fait en douceur dès maintenant.
        if (Math.abs(ton) > 0.02 && avant && avant.ton && avant.b.cle === tr.a.cle) {
            const prevu = !avant.ton.fin && pos < avant.ton.a;
            st.tons[a] = {m: tr.a, s: ton, a: prevu ? avant.ton.a : pos, en: prevu ? avant.ton.en : Math.max(16, avant.ton.en), i: avant.i};
        }
        // De même s'il n'a pas retrouvé son BPM ; déjà commencé, son retour finit quand il était prévu, en 16 temps au moins.
        const r = avant && avant.b.cle === tr.a.cle && avant.bpm, bpm = get(a, "bpm");
        st.bpm = st.rap = null;
        if (r && Math.abs(bpm - tr.a.bpm) > 0.02) {
            const prevu = !r.fin && pos < r.a;
            st.bpm = {n: a, m: tr.a, de: bpm, a: prevu ? r.a : pos, en: prevu ? r.en : Math.max(16, r.a + r.en - pos), i: avant.i, fait: 0};
        }
        // Script rechargé pendant que son gain redescendait : il reprend la courbe, sans jamais remonter.
        if (st.gains[a] && !st.gains[a].m && avant && avant.gain && avant.b.cle === tr.a.cle) {
            st.gains[a] = {m: tr.a, p: avant.gain, i: avant.i, joueur: joueur(a)};
        }
        dire(`reprise ${tr.i} deck ${a}`);
        preparerB();
    };

    // Reprise en pleine transition : le deck qui joue retrouve en 4 secondes au plus son volume et ses EQ.
    const remonter = function() {
        const pas = TICK / 4000, eq = `[EqualizerRack1_${ch(st.a)}_Effect1]`;
        let reste = false;
        [[ch(st.a), "volume"]].concat(Object.keys(EQ).map((p) => [eq, EQ[p]])).forEach(([groupe, cle]) => {
            const v = engine.getValue(groupe, cle);
            if (v < 1) { engine.setValue(groupe, cle, Math.min(1, v + pas)); reste = true; }
        });
        st.remonte = reste;
    };

    // Retenue : le sortant tourne sur 16 temps (moins si son fichier finit avant).
    const boucler = function(tr, maintenant) {
        const reste = (duree(st.a) - tr.a.t0) * tr.a.bpm / 60 - st.cible;
        // Une boucle déjà en place fait l'affaire ; beatloop_activate, qui est une bascule, la lèverait.
        if (!get(st.a, "loop_enabled")) {
            set(st.a, "beatloop_size", [16, 8, 4, 2].find((n) => n < reste) || 1);
            set(st.a, "beatloop_activate", 1);
        }
        st.boucle = true;
        st.pose = maintenant;
        dire(`retenu ${tr.i}`);
    };

    // Soirée, le sortant joue : au point visé, la transition part ; retenue, ou l'entrant pas encore prêt, le sortant tourne
    // en boucle et elle part à un passage suivant du début de la boucle. Un point manqué (de plus de 0,3 temps : la position
    // n'est rafraîchie que 15 fois par seconde, et Mixxx cale l'entrant sur le temps le plus proche) se reporte à la barre suivante.
    const guetter = function(tr, maintenant) {
        const t = tempsDe(st.a, tr.a), libre = st.bPret && !st.retenu;
        const bord = (cle) => (get(st.a, cle) / get(st.a, "track_samplerate") / 2 - tr.a.t0) * tr.a.bpm / 60;      // un bord de sa boucle, en temps
        if (st.bPret && auBout(st.a)) {
            lever(tr); st.cible = t; partir(tr, t);                            // le sortant est au bout de son fichier : plus rien à attendre
            return;
        }
        // Une boucle posée à la main qui finit avant le point visé (ou pendant qu'il passe) empêcherait d'y arriver.
        if (!st.boucle && get(st.a, "loop_enabled") && bord("loop_end_position") < st.cible + 0.3) {
            set(st.a, "reloop_toggle", 1);
            dire(`boucle levee ${tr.i}`);
        }
        if (st.boucle) {
            if (!get(st.a, "loop_enabled")) {
                // Mixxx pose la boucle un peu plus tard ; toujours rien après une seconde : refusée, ou levée à la main.
                if (maintenant - st.pose > 1000) { st.boucle = false; }
                return;
            }
            // Posée en retard, la boucle commence un temps ou deux après le point visé : on vise la première barre qu'elle contient.
            const debut = bord("loop_start_position");
            st.cible = barreApres(tr, debut - 0.5);
            if (libre && st.cible >= debut + get(st.a, "beatloop_size")) { lever(tr); return; }
        }
        const ecart = t - st.cible;
        if (ecart < -0.02) { return; }
        if (ecart > 0.3) {
            if (!st.boucle) { st.cible = barreApres(tr, t); }
        } else if (libre) {
            lever(tr);
            partir(tr, t);
        } else if (!st.boucle) {
            boucler(tr, maintenant);
        }
    };

    // Personne n'est aux platines : 15 secondes après un chargement raté, on retente. La retenue, elle, ne bouge pas,
    // et un deck que quelqu'un fait entendre à la main n'est pas pris.
    const relancerChargement = function(tr, maintenant) {
        if (!st.echec || maintenant - st.echoue < 15000 || (get(st.echec, "play") && get(st.echec, "volume") > 0)) { return; }
        st.echec = false;
        dire(`relance chargement ${tr.i}`);
    };

    // Un deck qui doit s'entendre, en pause depuis 2 secondes sans être au bout de son fichier, repart.
    // Celui qu'on charge, qu'on baisse ou qui vient de finir sa transition est toujours st.b, hors transition : jamais surveillé.
    const relancerLecture = function(tr, maintenant) {
        const surveilles = !st.direct ? [] : {attente: [st.a], transition: [st.a, st.b], fin: [st.a]}[st.phase] || [];
        [1, 2].forEach((n) => {
            if (!surveilles.includes(n) || get(n, "play") || auBout(n)) { st.entendu[n] = maintenant; return; }
            if (maintenant - st.entendu[n] < 2000) { return; }
            st.entendu[n] = maintenant;
            set(n, "play", 1);
            dire(`relance lecture ${tr.i} deck ${n}`);
        });
    };

    // Battement de la soirée, toutes les 2 secondes : où en est le set, pour l'écran du téléphone.
    const battre = function(tr, maintenant) {
        if (!st.direct || !["chargement", "attente", "transition", "fin"].includes(st.phase) || maintenant - st.battement < 2000) { return; }
        st.battement = maintenant;
        if (st.phase === "chargement") { dire(`etat ${tr.i} chargement 0.0 0.0 0.00 0 0 0`); return; }
        const enCours = st.phase === "transition", oui = (v) => (v ? 1 : 0);
        const t = enCours ? st.clock : tempsDe(st.a, st.phase === "fin" ? tr.b : tr.a);
        dire(`etat ${tr.i} ${st.phase} ${t.toFixed(1)} ${(enCours ? tr.temps : tr.depart).toFixed(1)} ${get(enCours ? st.b : st.a, "bpm").toFixed(2)} ${oui(st.retenu)} ${oui(st.bPret)} ${oui(st.boucle)}`);
    };

    // Le module quatre platines lit le set par ici ; il n'en écrit que st.row et st.charge (la sélection de la playlist, commune).
    // Rien de ce qui lui arrive ne doit atteindre le set : une exception l'arrête, lui seul.
    Setcode.vue = {st, ch, get, EQ, dire, valeur, auBout, duree, tempsDe, barreApres, VOIES, DIRECTES, ouvrirPlaylist};
    const quatre = function(quoi, arg) {
        const q = Setcode.quatre;
        if (!q) { return; }
        try { q[quoi](arg); } catch (e) { try { q.panne(e); } catch (e2) { console.log(`SETCODE quatre platines : ${e2}`); } }
    };
    const teaser = function(quoi) {        // même règle : une panne le fait taire, lui seul
        const f = Setcode.teaser;
        if (!f) { return; }
        try { f[quoi](); } catch (e) { try { f.panne(e); } catch (e2) { console.log(`SETCODE teaser : ${e2}`); } }
    };

    const tick = function() {
        const maintenant = Date.now();
        relancerChargement(st.plan[st.i], maintenant);
        if (st.prep.length && !st.echec && st.prep[0]()) { st.prep.shift(); }
        if (st.remonte) { remonter(); }
        const tr = st.plan[st.i];
        if (st.phase === "attente" && st.bPret && st.frais && tr.sync !== false && Math.abs(get(st.a, "bpm") - tr.a.bpm) > 0.02
            && !(st.direct && tempsDe(st.a, tr.a) > st.cible - 4)) {          // en soirée, jamais au prix du départ
            // Une écoute commence toujours au tempo du sortant, quel que soit le deck que Mixxx a pris pour référence.
            set(st.a, "bpm", tr.a.bpm);
            if (!st.corrige) { st.corrige = true; dire(`tempo du sortant ramene a ${tr.a.bpm.toFixed(2)}`); }
        } else if (st.phase === "attente" && st.direct) {
            guetter(tr, maintenant);
        } else if (st.phase === "attente" && st.bPret) {
            const t = tempsDe(st.a, tr.a);
            if (t >= st.cible - 0.02) { partir(tr, t); }
        } else if (st.phase === "transition") {
            if (!st.b0) {
                st.b0 = get(st.b, "bpm");
                if (tr.bpm) { st.bpm = {n: st.b, m: tr.b, de: st.b0, a: tr.bpm.fin ? null : tr.bpm.a, en: tr.bpm.en, i: tr.i, fait: 0}; }
                dire(`cale ${tr.i} entrant ${st.b0.toFixed(2)} sortant ${get(st.a, "bpm").toFixed(2)} ton entrant ${get(st.b, "pitch_adjust").toFixed(2)} cle ${get(st.b, "key")} fichier ${get(st.b, "file_key")}`);
                if (st.rap && Math.abs(st.b0 - st.rap.voulu) > 0.05) {
                    st.rap.sourd = true;
                    dire(`ATTENTION ${tr.i} : rapport, tempo ${st.b0.toFixed(2)} au lieu de ${st.rap.voulu.toFixed(2)}`);
                }
                direRapport(tr);
            }
            transition(tr, maintenant);
        } else if (st.phase === "fin" && maintenant > st.fin) {
            arreter();
        }
        suivreTons();
        suivreBpm();
        tenirRapport(maintenant);
        suivreGains();
        relancerLecture(st.plan[st.i], maintenant);
        battre(st.plan[st.i], maintenant);
        st.last = maintenant;
        quatre("tick", maintenant);
        teaser("tick");
    };

    // Sysex F0 7D <type> <texte ASCII> F7. Type 0 : message entier ; 1 : début ; 2 : suite ; 3 : fin.
    // Au-dessus de 3, ce sont nos propres réponses qui reviennent par le port : ignorées.
    Setcode.incomingData = function(recu, length) {
        const data = new Uint8Array(recu);
        if (length < 4 || data[1] !== 0x7D || data[2] > 3) { return; }
        let texte = "";
        for (let i = 3; i < length - 1; i++) { texte += String.fromCharCode(data[i]); }
        st.buf = (data[2] <= 1 ? "" : st.buf) + texte;
        if (data[2] === 1 || data[2] === 2) { return; }
        let ordre;
        try { ordre = JSON.parse(st.buf); } catch (e) { dire(`ERREUR message illisible : ${e}`); return; }
        // Le set en cours ne se laisse ni remplacer ni arrêter par une écoute lancée à côté.
        if (st.direct && (["plan", "joue", "retour", "reprise"].includes(ordre.c) || (ordre.c === "stop" && !ordre.force))) {
            dire("REFUS set en cours");
        } else if (["joue", "reprise"].includes(ordre.c) && ordre.n !== undefined && ordre.n !== st.plan.length) {
            // Un morceau du plan s'est perdu en route : c'est encore l'ancien plan qui est là.
            dire(`ERREUR plan incomplet : ${ordre.n} attendues, ${st.plan.length} recues`);
        } else if (ordre.c === "plan") {
            st.plan = ordre.plan;
            st.cles = ordre.cles;
            st.rang = ordre.rang;
            dire(`plan ${st.plan.length}`);
        } else if (ordre.c === "ouvre") {
            st.cles = ordre.cles;
            st.rang = ordre.rang;
            ouvrirAvance(ordre.m);
        } else if (ordre.c === "joue") {
            lancer(ordre.i, ordre.avant, ordre.suite, ordre.depuis, !!ordre.direct, !!ordre.debut);
        } else if (ordre.c === "retour") {
            ecouterRetour(ordre.i, ordre.quoi);
        } else if (ordre.c === "stop") {
            arreter();
        } else if (ordre.c === "retiens") {
            retenir(!!ordre.v);
        } else if (ordre.c === "maintenant") {
            enchainer();
        } else if (ordre.c === "saute") {
            sauter(ordre.i, ordre.vers);
        } else if (ordre.c === "lache") {
            lacher();
        } else if (ordre.c === "reprise") {
            reprendre();
        }
        quatre("recevoir", ordre);
    };

    Setcode.init = function() {
        // Script rechargé pendant qu'un gain redescendait : il finit, lentement (« reprise » lui rend sa courbe).
        [1, 2].forEach((n) => { if (get(n, "pregain") > 1.001) { st.gains[n] = {m: null, i: 0}; } });
        engine.beginTimer(TICK, tick);
        dire(`bonjour effet ${[1, 2].map((n) => `deck ${n} bouton ${engine.getValue(`[QuickEffectRack1_${ch(n)}]`, "super1").toFixed(2)} actif ${engine.getValue(`[QuickEffectRack1_${ch(n)}]`, "enabled")}`).join(", ")}`);
    };

    Setcode.shutdown = function() { quatre("fermer"); teaser("fermer"); };
})();

// Quatre platines : essais au casque et extraits sur les decks 3 et 4, pendant que le set joue sur 1 et 2. Le set passe d'abord :
// ce bloc n'écrit jamais sur 1 ni 2, et ne met jamais 3 ni 4 en Sync. main_mix à 0 retire un deck de la salle, mais aussi de ceux dont
// Mixxx peut prendre le tempo : sans lui, un deck 3 même muet donnerait le sien au set le jour où celui-ci remet un deck en Sync.
(function() {
    const {st, ch, get, EQ, dire, valeur, auBout, duree, tempsDe, barreApres, VOIES, DIRECTES, ouvrirPlaylist} = Setcode.vue;
    // tenu : 0, le deck n'est pas à nous ; 1, pris pour être préparé ; 2, lancé par nous. Un deck qui joue sans être à 2 l'a été à la main.
    // avant : ce que le mapping de la table avait posé sur le deck (son côté du crossfader), remis quand on le rend.
    // op : l'essai ou l'extrait en cours {genre, etat, i, t, temps, etapes, jouer, relacher} ; calme : avant cette heure, un Sync qu'on vient de
    // lever n'est pas encore retiré par Mixxx, et changer un tempo changerait celui du set.
    const q = {n: 2, annonce: 0, op: null, tenu: {3: 0, 4: 0}, avant: {3: null, 4: null}, dit: 0, last: 0, calme: 0, phase: "repos"};

    const set = function(n, k, v, groupe) {
        if ((n !== 3 && n !== 4) || !Number.isFinite(v)) { throw new Error(`ecriture refusee, deck ${n} ${k} ${v}`); }
        engine.setValue(groupe || ch(n), k, v);
    };
    const filtre = (n) => `[EqualizerRack1_${ch(n)}_Effect1]`;

    const refuser = (texte) => dire(`quatre-erreur ${texte}`);
    const annoncer = function() { q.annonce = Date.now(); dire(`platines ${q.n}`); };

    // Rend un deck : arrêté d'abord, puis neutre. main_mix ne revient à 1 (sans quoi un deck joué ensuite à la main resterait muet)
    // qu'en dernier, le deck arrêté et son fader à 0. Lancé à la main entre-temps, il garde sa lecture, son fader et sa boucle.
    // Une écriture qui échoue n'empêche pas les autres ; le deck reste alors tenu, pour être rendu au tick suivant.
    const rendre = function(n) {
        if (!q.tenu[n]) { return; }
        let faute = null;
        const essayer = (f) => { try { return f(); } catch (e) { faute = faute || e; return undefined; } };
        const main = q.tenu[n] === 1 && !!essayer(() => get(n, "play"));
        if (!main) {
            essayer(() => set(n, "play", 0));
            essayer(() => set(n, "volume", 0));
            essayer(() => set(n, "pfl", 0));
            essayer(() => { if (get(n, "loop_enabled")) { set(n, "reloop_toggle", 1); } });
            essayer(() => set(n, "beatloop_size", 4));
            // Mis en Sync à la main à l'instant : son tempo est aussi celui du set, il reste.
            essayer(() => (get(n, "sync_enabled") || Date.now() < q.calme ? set(n, "sync_enabled", 0) : set(n, "rate", 0)));
        }
        if (!main && q.avant[n]) { q.avant[n].forEach(([k, v]) => essayer(() => set(n, k, v))); }
        essayer(() => set(n, "pregain", 1));
        Object.keys(EQ).forEach((p) => essayer(() => set(n, EQ[p], 1, filtre(n))));
        essayer(() => set(n, "pitch_adjust", 0));
        const libre = main || essayer(() => !get(n, "play") && !get(n, "volume"));
        if (libre) { essayer(() => set(n, "main_mix", 1)); }
        if (faute) { throw faute; }
        if (libre) { q.tenu[n] = 0; q.avant[n] = main ? q.avant[n] : null; }
    };
    const rendreTout = function() {
        let faute = null;
        [3, 4].forEach((n) => { try { rendre(n); } catch (e) { faute = faute || e; } });
        if (faute) { throw faute; }
    };

    const finir = function() {
        const ensuite = q.op && q.op.ensuite;
        q.op = null;
        rendreTout();
        dire("quatre repos - 0 0.0 0.0");
        if (ensuite) { ensuite(); }
    };
    const abandonner = function(texte) { finir(); refuser(texte); };
    const battre = function() {
        const {etat, genre, i, t, temps} = q.op;
        q.dit = Date.now();
        dire(`quatre ${etat} ${genre} ${i} ${t.toFixed(1)} ${temps.toFixed(1)}`);
    };
    const passer = function(etat) { q.op.etat = etat; battre(); };

    // Prend un deck, avant tout chargement : hors de la salle, hors du Sync, fader à 0. Relu : tout le reste en dépend.
    const saisir = function(n) {
        q.avant[n] = q.avant[n] || ["orientation", "quantize"].map((k) => [k, get(n, k)]);
        q.tenu[n] = 1;
        if (get(n, "sync_enabled")) { q.calme = Date.now() + 100; }
        [["main_mix", 0], ["sync_enabled", 0], ["volume", 0], ["orientation", 1], ["keylock", 1], ["quantize", 0]].forEach(([k, v]) => set(n, k, v));
        if (get(n, "main_mix") !== 0 || get(n, "orientation") !== 1) { throw new Error(`la platine ${n} ne repond pas`); }
    };
    // À chaque tick, quoi qu'une main en ait fait.
    const tenir = function(n, maintenant) {
        if (get(n, "sync_enabled")) { set(n, "sync_enabled", 0); q.calme = maintenant + 100; }
        if (q.op.genre === "salle" && q.tenu[n] === 2) { return; }
        if (get(n, "main_mix")) { set(n, "main_mix", 0); }
        if (get(n, "volume")) { set(n, "volume", 0); }
    };
    // Morceau chargé : à son tempo et à sa tonalité, neutre, muet, au temps voulu (qui peut tomber avant le début du fichier), dans le casque.
    const preparer = function(n, m, temps) {
        if (get(n, "loop_enabled")) { set(n, "reloop_toggle", 1); }
        [["rate", 0], ["pitch_adjust", 0], ["quantize", 0], ["pregain", 0], ["pfl", 1]].forEach(([k, v]) => set(n, k, v));
        Object.keys(EQ).forEach((p) => set(n, EQ[p], 1, filtre(n)));
        set(n, "playposition", (m.t0 + temps * 60 / m.bpm) / duree(n));
    };
    // N'écrit que ce qui change (comme « regler ») : un bouton tourné à la main tient jusqu'au prochain mouvement.
    const poser = function(n, k, v, seuil, groupe) {
        const cle = n + k, vu = q.op.vu[cle];
        if (vu === v || (v !== 0 && Math.abs(vu - v) < seuil)) { return; }
        q.op.vu[cle] = v;
        set(n, k, v, groupe);
    };
    const egaliser = (n, p, v) => poser(n, EQ[p], v, 0.0005, filtre(n));

    // Ce qui reste avant la transition du set, en temps. Le set ne prête sa playlist que s'il n'a rien à y charger, ni bientôt.
    const reste = () => (st.phase === "repos" ? Infinity : st.phase === "attente" ? st.cible - tempsDe(st.a, st.plan[st.i].a) : 0);
    const charge = () => st.prep.length > 0 || !!st.echec || (st.phase === "attente" && !st.bPret);
    const HORS_LISTE = "la liste du set n'est pas affichee dans Mixxx";

    // Même méthode que « charger » du set, dans la même liste : le morceau obtenu dit sur quelle ligne on est. Mais ici on rend la main dès
    // que le set a quelque chose à charger, et la liste ne se rouvre que loin d'une transition. st.row reste à null tant que la ligne
    // n'est pas vérifiée : interrompu n'importe où, le set repart comme si quelqu'un avait touché à la liste.
    const charger = function(n, m, cles) {
        const joueur = engine.getPlayer(ch(n));
        const cle = () => (get(n, "track_loaded") && get(n, "track_samples") > 0 ? `${joueur.artist} - ${joueur.title}` : "");
        const vraie = cles.indexOf(m.cle), but = vraie < 0 ? m.row : vraie, total = cles.length;
        let etape = 0, depuis = 0, avant = "", ecarts = 0, perdu = false, voies = null, vider = false;
        return function(maintenant) {
            if (etape === 0 && cle() === m.cle) { return true; }
            if (charge()) { abandonner("le set charge, reessaie"); return false; }
            if (!(reste() > 24)) { abandonner("la transition est trop proche, reessaie apres"); return false; }
            if (etape === 0 && perdu) {
                if (voies === null) { voies = (st.depliee ? DIRECTES : []).concat(VOIES); }
                if (!voies.length || !st.rang || reste() * 60 / (get(st.a, "bpm") || 120) < 60) { abandonner(HORS_LISTE); return false; }
                const [entrees, deplier, recherche] = voies.shift();
                ouvrirPlaylist(entrees, deplier);
                vider = recherche; perdu = false; ecarts = 0;
                etape = 4; depuis = maintenant;
            } else if (etape === 0) {
                if (st.row === null) {
                    engine.setValue("[Library]", "sort_column", 23);
                    engine.setValue("[Library]", "sort_order", 0);
                }
                const pas = st.row === null ? 1 : ((but - st.row) % total + total) % total;
                if (st.row !== null) { ecarts++; }
                st.row = null;
                if (pas) { engine.setValue("[Playlist]", "SelectTrackKnob", pas); }
                etape = 1; depuis = maintenant;
            } else if (etape === 1 && maintenant - depuis > 300 && maintenant - st.charge > 800) {
                avant = cle();
                set(n, "LoadSelectedTrack", 1);
                st.charge = maintenant;
                etape = 2; depuis = maintenant;
            } else if (etape === 2 && ((cle() !== "" && cle() !== avant) || maintenant - depuis > (voies ? 2000 : 5000))) {
                etape = 3; depuis = maintenant;
            } else if (etape === 3 && maintenant - depuis > 250) {
                const ligne = cles.indexOf(cle());
                perdu = cle() !== m.cle && (ligne < 0 || ecarts > 1 || (ecarts === 1 && cle() === avant));
                st.row = perdu || ligne < 0 ? null : ligne;
                etape = 0;
            } else if (etape === 4 && maintenant - depuis > 800) {
                if (vider) { engine.setValue("[Library]", "clear_search", 1); engine.setValue("[Library]", "clear_search", 0); }
                etape = 5; depuis = maintenant;
            } else if (etape === 5 && maintenant - depuis > (vider ? 800 : 0)) {
                etape = 0;
            }
            return false;
        };
    };

    // Un nouvel ordre remplace un essai ou une préécoute ; un extrait qui passe en salle, jamais. Refusé, il ne change rien à ce qui joue.
    const prendre = function(decks, cles, op, refus) {
        const main = q.n === 4 && decks.find((n) => q.tenu[n] !== 2 && get(n, "play"));
        const non = q.n !== 4 ? "passe d'abord a 4 platines" : q.op && q.op.genre === "salle" ? "un extrait passe deja en salle"
            : main ? `la platine ${main} sert deja` : !cles.length ? HORS_LISTE : refus;
        if (non) { refuser(non); return false; }
        q.op = null;
        rendreTout();
        q.op = Object.assign({etat: "charge", vu: {}, etapes: []}, op);
        decks.forEach(saisir);
        battre();
        return true;
    };

    // Au Sync, Mixxx prend le tempo de l'autre deck, ou son double ou sa moitié s'ils sont plus proches (SyncControl::determineBpmMultiplier).
    const rapport = function(bpm, cible) { const r = bpm / cible; return r * r > 2 ? 2 : r * r < 0.5 ? 0.5 : 1; };

    // Essai d'une transition au casque : le sortant sur 3, l'entrant sur 4, joués comme le set les jouera sur 1 et 2 (voir « transition »),
    // mais sans Sync, ce que Mixxx en ferait étant refait ici, et le volume sur le gain, seul à s'entendre au casque.
    const essai = function(ordre) {
        const {tr, avant = 16, apres = 16} = ordre, cles = ordre.cles || st.cles, cale = tr.sync !== false;
        const recul = Math.max(0, Math.min(avant, tr.depart));
        const double = cale ? rapport(tr.b.bpm, tr.a.bpm) : 1, b0 = cale ? tr.a.bpm * double : tr.b.bpm;
        const piste = function(d, k, t, defaut) { const p = tr.pistes.find((x) => x.d === d && x.k === k); return p ? valeur(p.p, t) : defaut; };
        const ton = tr.ton ? {s: tr.ton.s, a: tr.ton.fin ? null : tr.ton.a, en: tr.ton.en} : null;
        const vite = tr.bpm ? {a: tr.bpm.fin ? null : tr.bpm.a, en: tr.bpm.en, fait: 0} : null;      // voir « suivreBpm »
        const loops = tr.loops.map((l) => Object.assign({etat: 0}, l));
        let gain = tr.gain && tr.gain.length ? Math.max(0, Math.min(9, valeur(tr.gain, tr.entree))) : 0;
        let clock = null, depuis = 0, aimante = false, seul = false;

        const retour = function(w) {
            const pos = tempsDe(4, tr.b);
            return w.a === null || pos < w.a ? 0 : pos >= w.a + w.en ? 1 : (pos - w.a) / w.en;
        };
        const accorder = function() {
            if (ton) { poser(4, "pitch_adjust", ton.s * (1 - retour(ton)), 0.02); }
        };
        const placer = function(maintenant) {
            if (maintenant < q.calme) { return false; }
            preparer(3, tr.a, tr.depart - recul);
            preparer(4, tr.b, tr.entree - recul * b0 / tr.a.bpm);
            if (cale) { set(4, "bpm", b0); }
            poser(3, "pregain", 1, 0);
            Object.keys(EQ).forEach((p) => egaliser(4, p, piste("b", p, 0, 100) / 100));
            accorder();
            depuis = maintenant;
            passer("pret");
            return true;
        };
        // Les deux dans le même appel : c'est ce qui les cale. Quantize les décalerait, il attend qu'ils tournent.
        const partir = function(maintenant) {
            if (maintenant - depuis < 500) { return false; }
            [3, 4].forEach((n) => { q.tenu[n] = 2; });
            [3, 4].forEach((n) => set(n, "play", 1));
            depuis = maintenant;
            passer("joue");
            return true;
        };
        const boucler = function(l) {
            const n = l.d === "a" ? 3 : 4;
            if (!l.etat && clock >= l.a) {
                const enMarche = l.serre && get(n, "loop_enabled");
                set(n, "beatloop_size", l.taille);
                if (!enMarche) { set(n, "beatloop_activate", 1); }
                l.etat = 1;
            } else if (l.etat === 1 && !l.tenue && clock >= l.a + l.taille * (l.n - 0.5)) {
                if (get(n, "loop_enabled")) { set(n, "reloop_toggle", 1); }
                l.etat = 2;
            }
        };
        const jouer = function(maintenant) {
            const dt = (maintenant - q.last) / 1000, bpm = get(4, "bpm");
            if (!get(4, "play") || (!seul && !get(3, "play") && !auBout(3))) { finir(); return; }      // arrêté à la main, ou l'entrant au bout de son fichier
            accorder();
            if (clock === null) {
                const t = auBout(3) ? (tempsDe(4, tr.b) - tr.entree) * tr.a.bpm / b0 : tempsDe(3, tr.a) - tr.depart;
                q.op.t = Math.min(0, t);
                if (t < -0.02) { return; }
                clock = Math.max(0, t);
            } else {
                clock += dt * bpm / 60;
                if (!seul && auBout(3) && piste("b", "volume", clock, 0) < 99) { clock += tr.temps * dt / 2; }
            }
            if (!aimante && (maintenant - depuis > 500 || loops.some((l) => clock >= l.a))) { aimante = true; [3, 4].forEach((n) => set(n, "quantize", 1)); }
            if (vite) { vite.fait = Math.max(vite.fait, retour(vite)); }
            const cible = b0 + (tr.b.bpm - b0) * (vite ? vite.fait : valeur(tr.tempo, clock) / 100);
            if (cale && maintenant >= q.calme && Math.abs(cible - bpm) > 0.004) {
                set(4, "bpm", cible);
                if (!seul) { set(3, "bpm", cible / double); }
            }
            const voulu = tr.gain && tr.gain.length ? Math.max(0, valeur(tr.gain, tempsDe(4, tr.b))) : 0;
            gain = Math.min(gain, Math.max(voulu, gain - 4 * dt));
            [3, 4].slice(seul ? 1 : 0).forEach((n) => {
                const d = n === 3 ? "a" : "b";
                poser(n, "pregain", piste(d, "volume", clock, d === "a" ? 100 : 0) / 100 * (d === "a" ? 1 : Math.pow(10, gain / 20)), 0.0005);
                Object.keys(EQ).forEach((p) => egaliser(n, p, piste(d, p, clock, 100) / 100));
            });
            if (!seul) { loops.forEach(boucler); }
            q.op.t = clock;
            if (!seul && clock >= tr.temps) {
                seul = true;
                rendre(3);
                if (get(4, "loop_enabled")) { set(4, "reloop_toggle", 1); }
                [ton, vite].forEach((w) => { if (w && w.a === null) { w.a = tempsDe(4, tr.b); } });
            }
            if (clock >= tr.temps + apres) { finir(); }
        };

        if (!prendre([3, 4], cles, {genre: "essai", i: tr.i, t: -recul, temps: tr.temps, jouer, relacher: finir})) { return; }
        q.op.etapes = [charger(3, tr.a, cles), charger(4, tr.b, cles), placer, partir];
    };

    // Extrait d'un autre morceau sur 3, par-dessus celui du set et à son tempo, lancé à une de ses barres de mesure. Au casque, seul le gain
    // s'entend ; en salle, le fader, et main_mix ne passe à 1 qu'au moment de partir. Sans set, il se préécoute seul, à son propre tempo.
    const extrait = function(ordre) {
        const {m, de, temps, salle} = ordre, cles = ordre.cles || st.cles, seul = st.phase === "repos";
        const a = st.a, tr = st.plan[st.i], f = seul ? 1 : rapport(m.bpm, get(a, "bpm"));
        const plafond = Math.max(0, Math.min(100, ordre.volume)) / 100, sortie = salle ? "volume" : "pregain", fondu = Math.max(0.25, Math.min(ordre.fondu, temps / 2));
        let barre = null, depuis = 0, t = 0, monte = 0, chute = null, baisse = false;
        // t, monte : temps joués, depuis la barre et depuis le départ réel ; chute : le fondu de sortie {de, debut, duree} ; baisse : par une main

        // Ce qui empêche un extrait qui serait fini dans `long` temps du morceau en cours.
        const empeche = function(long) {
            if (seul) { return salle ? "aucun set en cours" : ""; }
            if (st.boucle || get(a, "loop_enabled")) { return "une boucle tourne sur le morceau en cours"; }
            if (!(reste() >= long + 4)) { return "trop pres de la transition, l'extrait doit finir 4 temps avant"; }
            return get(a, "sync_enabled") ? "" : "le morceau en cours n'est pas en Sync";
        };
        const accorder = (maintenant) => { if (!seul && maintenant >= q.calme) { poser(3, "bpm", get(a, "bpm") * f, 0.004); } };
        const placer = function(maintenant) {
            if (maintenant < q.calme) { return false; }
            preparer(3, m, de);
            accorder(maintenant);
            if (!ordre.basses) { egaliser(3, "basses", 0); }    // vrai : l'extrait garde ses basses, sinon elles s'ajouteraient à celles du set
            depuis = maintenant;
            passer("pret");
            return true;
        };
        // Quantize cale le deck sur la pulsation du morceau en cours à l'instant où il part. Le niveau monte à partir de là, pas de la barre : Mixxx
        // ne rafraîchit la position que 15 fois par seconde, on part jusqu'à 0,15 temps après elle, et un fondu court entrerait d'un coup.
        const partir = function(maintenant) {
            if (maintenant - depuis < 500) { return false; }
            if (!seul) {
                const pos = tempsDe(a, tr.a);
                if (barre === null || pos > barre + 0.3) { barre = barreApres(tr, pos + 1); }
                const non = empeche(barre - pos + temps / f);
                if (non) { abandonner(non); return false; }
                t = q.op.t = (pos - barre) * f;
                if (pos < barre - 0.02) { return false; }
                accorder(maintenant);
                set(3, "quantize", 1);
            }
            if (salle) { [["pfl", 0], ["pregain", 1], ["volume", 0], ["main_mix", 1]].forEach(([k, v]) => set(3, k, v)); }
            q.tenu[3] = 2;
            set(3, "play", 1);
            passer("joue");
            return true;
        };
        // Le fondu de sortie part du niveau réel : une main a pu bouger le fader. Un fondu plus court déjà commencé va au bout.
        const baisser = function(ms) {
            const maintenant = Date.now();
            if (!chute || chute.debut + chute.duree - maintenant > ms) { chute = {de: get(3, sortie), debut: maintenant, duree: ms}; }
        };
        const fermer = function(ms) {
            if (q.tenu[3] !== 2) { finir(); return; }
            baisser(ms);
            if (q.op.etat !== "ferme") { passer("ferme"); }
        };
        const jouer = function(maintenant) {
            if (!get(3, "play")) { finir(); return; }           // arrêté à la main, ou au bout de son fichier
            // Le deck du set n'est plus en Sync : remis à la main, il prendrait son tempo ici. Sorti de la salle avant tout le reste.
            if (salle && !get(a, "sync_enabled")) { set(3, "main_mix", 0); abandonner("le morceau en cours n'est plus en Sync"); return; }
            accorder(maintenant);
            const pas = (maintenant - q.last) / 1000 * get(3, "bpm") / 60;
            t += pas;
            monte += pas;
            q.op.t = t;
            // Il devait finir 4 temps avant la transition : elle a été avancée, ou elle est déjà partie.
            if (!seul && q.op.etat === "joue" && !(reste() - (temps - t) / f >= 3.5)) { fermer(1000); }
            if (!chute && t >= temps - fondu) { baisser(Math.max(0, temps - t) * 60000 / get(3, "bpm")); }
            const passe = chute ? maintenant - chute.debut : 0;
            // Baissé à la main : quelqu'un n'en veut pas si fort, la montée s'arrête là et la sortie ne le remonte pas.
            if (q.op.vu[`3${sortie}`] - get(3, sortie) > 0.02) { baisse = true; }
            if (chute || !baisse) { poser(3, sortie, chute ? Math.min(get(3, sortie), passe < chute.duree ? chute.de * (1 - passe / chute.duree) : 0) : plafond * Math.min(1, monte / fondu), 0.0005); }
            if (chute && passe >= chute.duree + 50) { finir(); }
        };

        if (!prendre([3], cles, {genre: salle ? "salle" : "casque", i: 0, t: 0, temps, jouer, fermer, relacher: () => fermer(1000)}, empeche(temps / f))) { return; }
        q.op.etapes = [charger(3, m, cles), placer, partir];
    };

    // Arrête 3 et 4, puis `ensuite` : tout de suite, sauf ce qui s'entend en salle, baissé en 0,3 s.
    const taire = function(ensuite) {
        if (q.op && q.op.genre === "salle" && q.tenu[3] === 2) {
            q.op.ensuite = ensuite || q.op.ensuite;
            q.op.fermer(300);
        } else {
            finir();
            if (ensuite) { ensuite(); }
        }
    };

    // num_decks ne redescend jamais : Mixxx supprimerait des decks en plein set.
    const passerA = function(n) {
        if (n === 4 && q.n !== 4) {
            if (!(engine.getValue("[App]", "num_decks") >= 4)) { engine.setValue("[App]", "num_decks", 4); }
            engine.setValue("[Skin]", "show_4decks", 1);
        } else if (n === 2 && q.n !== 2) {
            engine.setValue("[Skin]", "show_4decks", 0);
        }
        q.n = n;
        annoncer();
    };

    const recevoir = function(ordre) {
        if (ordre.c === "platines" && ordre.n !== 4 && q.n === 4) {
            taire(() => passerA(2));
        } else if (ordre.c === "platines") {
            if (q.op) { q.op.ensuite = null; }          // revenu à 4 pendant qu'un extrait se ferme pour passer à 2
            passerA(ordre.n === 4 ? 4 : 2);
        } else if (ordre.c === "silence") {
            taire();
        } else if (ordre.c === "essai") {
            essai(ordre);
        } else if (ordre.c === "extrait") {
            extrait(ordre);
        } else if (q.op && ordre.c === "stop" && st.phase === "repos") {      // « tout couper », quand le set l'a accepté
            finir();
        } else if (q.op && ordre.c === "lache") {
            q.op.relacher();
        }
        q.phase = st.phase;
    };

    const tick = function(maintenant) {
        // En mode 2, plus rien sur 3 et 4, sauf un deck à nous que la panne aurait laissé en route.
        if (q.n !== 4) { try { rendreTout(); } catch (e) { /* au tick suivant */ } return; }
        if (maintenant - q.annonce >= 10000) { annoncer(); }
        const fini = q.phase !== "repos" && st.phase === "repos", o = q.op;
        q.phase = st.phase;
        if (o) {
            const main = [3, 4].find((n) => q.tenu[n] === 1 && get(n, "play"));
            if (fini) {
                finir();
            } else if (main) {
                abandonner(`la platine ${main} sert deja`);
            } else {
                [3, 4].forEach((n) => { if (q.tenu[n]) { tenir(n, maintenant); } });
                o.recu = o.recu || maintenant;
                // Un extrait confirmé pour la salle ne part pas longtemps après, quand plus personne ne l'attend.
                if (o.etapes.length && o.genre === "salle" && maintenant - o.recu > 20000) { abandonner("extrait trop long a charger, reessaie"); }
                else if (!o.etapes.length) { o.jouer(maintenant); } else if (o.etapes[0](maintenant)) { o.etapes.shift(); }
                if (q.op && maintenant - q.dit >= 1000) { battre(); }
            }
        }
        q.last = maintenant;
    };

    // Exception, ici ou dans un appel à Mixxx : tout ce que le module avait lancé s'arrête, et retour à 2 platines.
    const panne = function(e) {
        q.op = null;
        [rendreTout, () => engine.setValue("[Skin]", "show_4decks", 0)].forEach((f) => { try { f(); } catch (e2) { /* au tick suivant */ } });
        q.n = 2;
        annoncer();
        dire("quatre repos - 0 0.0 0.0");
        refuser(`arret du module, ${e}`);
    };

    // Script rechargé ou Mixxx fermé : ce qui a été lancé ici ne resterait à personne.
    const fermer = function() {
        rendreTout();
        if (q.n === 4) { engine.setValue("[Skin]", "show_4decks", 0); }
    };

    Setcode.quatre = {recevoir, tick, panne, fermer};
})();

// Teaser : un extrait déjà préparé (filtre, montée et écho compris), chargé d'avance dans un sampler, passe par-dessus une transition.
// tr.teaser : {g: le sampler, cle, de: le temps de la transition où son fichier commence, temps, bpm, t0, vol}. Il ne fait que suivre la
// platine de l'entrant : il part pendant les temps de silence du début de l'extrait, se cale, et ne s'ouvre qu'une fois calé. Jamais une
// écriture sur les decks 1 à 4 ; au moindre doute il se tait et la transition se joue sans lui.
(function() {
    const {st, ch, get, dire, tempsDe} = Setcode.vue;
    const CALE = 0.012, PERDU = 0.06;          // en temps : 6 ms à 128 pour s'ouvrir, 28 ms pour se refermer
    let e = null, vue = false;                 // e : l'extrait en route ; vue : cette transition a déjà eu le sien, ou n'en aura pas
    const lire = (k) => engine.getValue(e.g, k);
    const ecrire = (k, v) => engine.setValue(e.g, k, v);
    const boucler = (x) => x - Math.round(x);

    const finir = function(texte) {
        const w = e;
        ecrire("volume", 0);
        ecrire("play", 0);
        e = null;
        dire(`teaser ${w.i} ${texte}`);
    };
    const fermer = function(ms, texte) {
        if (!e || e.chute) { return; }
        if (!e.ouvert) { finir(texte); return; }
        e.chute = {debut: Date.now(), de: lire("volume"), ms, texte};
    };
    const partir = function(tr, x, t) {
        const non = (texte) => { vue = true; e = null; dire(`teaser ${tr.i} sans : ${texte}`); };
        const joueur = engine.getPlayer(x.g);
        e = {g: x.g};
        if (!lire("track_loaded") || `${joueur.artist} - ${joueur.title}` !== x.cle) { non("le sampler n'a pas l'extrait"); return; }
        if (lire("play") || lire("sync_enabled")) { non("le sampler sert deja"); return; }
        const duree = lire("track_samples") / 2 / lire("track_samplerate");
        if (!(duree > 0)) { non("extrait illisible"); return; }
        e = {g: x.g, i: tr.i, x, n: st.b, m: tr.b, entree: tr.entree, duree, debut: Date.now(), bons: 0, ouvert: 0, niveau: 0, chute: null};
        vue = true;
        ecrire("volume", 0);
        ecrire("pregain", x.vol / 100);
        ecrire("pitch_adjust", 0);
        ecrire("keylock", Math.abs(get(st.b, "bpm") / x.bpm - 1) > 0.005 ? 1 : 0);     // au même tempo le fichier passe tel quel
        ecrire("quantize", 0);                 // un déplacement au temps près, pas à la barre près
        ecrire("bpm", get(st.b, "bpm"));
        ecrire("playposition", (x.t0 + (t - x.de) * 60 / x.bpm) / duree);
        ecrire("play", 1);
        dire(`teaser ${tr.i} part a ${t.toFixed(2)}`);
    };

    const tick = function() {
        const enCours = st.phase === "transition";
        if (!enCours) { vue = false; }
        if (!e) {
            const tr = enCours && !vue ? st.plan[st.i] : null, x = tr && tr.teaser;
            if (!x) { return; }
            const t = tempsDe(st.b, tr.b) - tr.entree;
            // Un départ « maintenant » en plein milieu garde le temps de se caler.
            if (t >= x.de && t < x.de + x.temps - 8 && Math.abs(t - st.clock) < 0.5) { partir(tr, x, t); }
            return;
        }
        const maintenant = Date.now(), {x} = e;
        if (e.chute && lire("play")) {
            const reste = 1 - (maintenant - e.chute.debut) / e.chute.ms;
            if (reste <= 0) { finir(e.chute.texte); } else { ecrire("volume", Math.min(lire("volume"), e.chute.de * reste)); }
            return;
        }
        const t = tempsDe(e.n, e.m) - e.entree;
        if (!lire("play")) { finir(t > x.de + x.temps - 1 ? "fini" : "arrete"); return; }      // au bout de son fichier, ou à la main
        if (st.phase === "repos") { fermer(60, "coupe"); return; }
        if (!get(e.n, "play") || (enCours && (st.b !== e.n || Math.abs(t - st.clock) > 1))) { fermer(100, "lache par la transition"); return; }
        if (t >= x.de + x.temps) { finir("fini"); return; }
        // La position n'est rafraîchie que 15 fois par seconde : elle dit le temps entier, beat_distance la place dans le temps.
        const p = (lire("playposition") * e.duree - x.t0) * x.bpm / 60 + x.de;
        const ecart = boucler(get(e.n, "beat_distance") - lire("beat_distance")), loin = Math.abs(p - t) > 0.4;
        const pose = maintenant - e.debut > 250;
        if (loin && pose) { fermer(100, "hors du temps"); return; }
        const force = e.ouvert ? 0.004 : 0.05;                 // muet, il se rattrape vite ; ouvert, de façon inaudible
        ecrire("bpm", get(e.n, "bpm") * (1 + (pose ? Math.max(-force, Math.min(force, ecart * 0.5)) : 0)));
        if (e.ouvert) {
            if (Math.abs(ecart) > PERDU) { fermer(100, "decale"); return; }
            const v = Math.min(1, (maintenant - e.ouvert) / 100);
            if (e.niveau - lire("volume") > 0.02) { e.main = true; }       // baissé à la main : il ne remonte plus
            if (!e.main && v !== e.niveau) { ecrire("volume", v); e.niveau = v; }
            return;
        }
        e.bons = pose && Math.abs(ecart) < CALE ? e.bons + 1 : 0;
        if (e.bons >= 5) { e.ouvert = maintenant; dire(`teaser ${e.i} ouvert a ${t.toFixed(2)} ecart ${(ecart * 60000 / get(e.n, "bpm")).toFixed(1)} ms`); }
    };

    const panne = function(erreur) {
        const w = e;
        vue = true;
        e = null;
        if (w) { engine.setValue(w.g, "volume", 0); engine.setValue(w.g, "play", 0); }
        dire(`teaser en panne, ${erreur}`);
    };
    // Script rechargé ou Mixxx fermé.
    const fin = function() { if (e) { finir("arrete"); } };

    Setcode.teaser = {tick, panne, fermer: fin};
})();
