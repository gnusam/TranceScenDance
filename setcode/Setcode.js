// Setcode : joue dans Mixxx un set écrit à l'avance (set.mix, compilé par setcode.py).
// Le script ne décide rien : il reçoit un plan par sysex sur le port « Midi Through »
// et actionne les contrôles de Mixxx au bon temps. Decks 1 et 2 ; les decks 3 et 4 restent libres.
var Setcode = {};

(function() {
    const TICK = 20;
    const st = {buf: "", plan: [], cles: [], rang: 0, depliee: false, i: 0, phase: "repos", row: null, prep: [], charge: 0, depuis: 0, tons: {},
        a: 1, b: 2, bPret: false, clock: 0, last: 0, b0: 0, loops: [], suite: false, fin: 0, vu: {}, cible: 0,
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

    const arreter = function() {
        st.phase = "repos";
        st.prep = [];
        st.vu = {};
        st.tons = {};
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
        charger(st.b, tr.b, () => {
            neutre(st.b, 0);
            tr.pistes.filter((p) => p.d === "b").forEach((p) => regler(st.b, p.k, valeur(p.p, st.depuis)));
            allerA(st.b, tr.b, tr.entree + st.depuis);
            // Entrant accordé : transposé jusqu'à sa mesure de retour (fin : là où il en sera à la fin de la transition).
            if (tr.ton) { st.tons[st.b] = {m: tr.b, s: tr.ton.s, a: tr.ton.fin ? null : tr.ton.a, en: tr.ton.en, prevu: tr.ton.a, i: tr.i}; suivreTons(); }
            if (tr.sync === false) {
                // Pas de calage : chacun garde son tempo, l'entrant part de son premier temps.
                [st.a, st.b].forEach((n) => set(n, "sync_enabled", 0));
                set(st.b, "rate", 0);
            } else {
                // En soirée le sortant joue déjà : calé le premier, il garde son tempo et l'entrant le prend.
                if (st.direct && !get(st.a, "sync_enabled")) { set(st.a, "sync_enabled", 1); }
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
        st.i = i; st.suite = suite || direct; st.a = 1; st.b = 2; st.vu = {}; st.prep = []; st.tons = {};
        st.depuis = depuis > 0 && !direct ? depuis : 0;
        st.frais = true;                           // première transition d'une écoute : le sortant est à son tempo
        const tr = st.plan[i];
        st.cible = tr.depart;
        st.phase = "chargement";
        charger(st.a, tr.a, () => {
            neutre(st.a, 100);
            set(st.a, "rate", 0);
            // Sans calage, le sortant avance à son propre tempo pendant que l'horloge compte celui de l'entrant.
            const fait = st.depuis * (tr.sync === false ? tr.a.bpm / tr.b.bpm : 1);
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

    // Écoute du seul retour de tonalité : l'entrant, transposé, 4 mesures avant son retour.
    const ecouterRetour = function(i) {
        const tr = st.plan[i];
        if (!tr || !tr.ton) { dire("ERREUR pas d'accord de tonalite sur cette transition"); return; }
        [1, 2].forEach((n) => { set(n, "play", 0); set(n, "sync_enabled", 0); });
        st.i = i; st.suite = false; st.a = 1; st.b = 2; st.vu = {}; st.prep = []; st.tons = {}; st.depuis = 0;
        st.phase = "chargement";
        charger(1, tr.b, () => {
            neutre(1, 100);
            set(1, "rate", 0);
            st.tons[1] = {m: tr.b, s: tr.ton.s, a: tr.ton.a, en: tr.ton.en, i: tr.i};
            allerA(1, tr.b, Math.max(0, tr.ton.a - 16));
            suivreTons();
        });
        st.prep.push(() => {
            set(1, "play", 1);
            st.phase = "fin";
            st.fin = Date.now() + (16 + tr.ton.en + 16) * 60000 / tr.b.bpm;
            dire(`retour ${tr.i} ton ${get(1, "pitch_adjust").toFixed(2)} cle ${get(1, "key")} fichier ${get(1, "file_key")}`);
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
        st.roule = {k: bpm > 0 ? get(st.a, "bpm") / bpm : 1, ecart: get(st.b, "beat_distance") - t};
        set(st.a, "sync_enabled", 0);
    };

    const transition = function(tr, maintenant) {
        const bpm = get(st.b, "bpm");
        st.clock += (maintenant - st.last) / 1000 * bpm / 60;
        // En soirée, départ tardif : le fichier du sortant se termine avant que l'entrant soit monté, qui monte alors en 2 secondes au plus.
        if (st.direct && auBout(st.a) && get(st.b, "volume") < 0.99) { st.clock += tr.temps * TICK / 2000; }
        const t = st.clock;
        if (tr.sync !== false) {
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
        }
        if (t < tr.temps) { return; }
        if (st.direct && !get(st.b, "play")) { set(st.b, "play", 1); dire(`ATTENTION ${tr.i} : l'entrant etait arrete, relance`); }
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
        // Entrant accordé « jusqu'à la fin » : son retour part d'où il en est maintenant.
        const w = st.tons[st.a];
        if (w && w.a === null) { w.a = tempsDe(st.a, w.m); }
        const apres = w ? Math.max(0, w.a + w.en - tempsDe(st.a, w.m)) : 0;      // temps qui restent avant la fin du retour
        dire(`fini ${tr.i} tempo ${get(st.a, "bpm").toFixed(2)}`);
        if (st.suite && st.plan[st.i + 1]) {
            st.i++;
            st.phase = "attente";
            st.cible = st.plan[st.i].depart;
            preparerB();
        } else {
            st.phase = "fin";
            st.fin = maintenant + (st.suite ? 1e12 : (apres > 0 && apres <= 80 ? Math.max(32, apres + 16) : 32) * 60000 / tr.b.bpm);
            if (st.direct) { st.bPret = false; dire(`dernier ${tr.i}`); }
        }
    };

    // La transition part : le sortant est à t temps, au point de départ visé (st.cible).
    const partir = function(tr, t) {
        st.frais = false; st.corrige = false; st.remonte = false;
        set(st.b, "play", 1);
        st.clock = st.depuis > 0 ? st.depuis : Math.max(0, t - st.cible);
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

    // Le script ne pilote plus rien ; tout ce qui sonne continue tel quel (lecture, volumes, EQ, boucles, tonalité).
    const lacher = function() {
        st.phase = "repos";
        st.prep = [];
        st.tons = {};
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
                dire(`cale ${tr.i} entrant ${st.b0.toFixed(2)} sortant ${get(st.a, "bpm").toFixed(2)} ton entrant ${get(st.b, "pitch_adjust").toFixed(2)} cle ${get(st.b, "key")} fichier ${get(st.b, "file_key")}`);
            }
            transition(tr, maintenant);
        } else if (st.phase === "fin" && maintenant > st.fin) {
            arreter();
        }
        suivreTons();
        relancerLecture(st.plan[st.i], maintenant);
        battre(st.plan[st.i], maintenant);
        st.last = maintenant;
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
            ecouterRetour(ordre.i);
        } else if (ordre.c === "stop") {
            arreter();
        } else if (ordre.c === "retiens") {
            retenir(!!ordre.v);
        } else if (ordre.c === "maintenant") {
            enchainer();
        } else if (ordre.c === "lache") {
            lacher();
        } else if (ordre.c === "reprise") {
            reprendre();
        }
    };

    Setcode.init = function() {
        engine.beginTimer(TICK, tick);
        dire(`bonjour effet ${[1, 2].map((n) => `deck ${n} bouton ${engine.getValue(`[QuickEffectRack1_${ch(n)}]`, "super1").toFixed(2)} actif ${engine.getValue(`[QuickEffectRack1_${ch(n)}]`, "enabled")}`).join(", ")}`);
    };

    Setcode.shutdown = function() {};
})();
