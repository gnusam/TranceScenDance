#!/usr/bin/env python3
"""Page de réglage du set : sert page.html, écrit set.mix et lance l'écoute dans Mixxx.
Le soir même, sert aussi soiree.html : le set entier, piloté du téléphone.

Lancer : systemd-run --user --unit=setcode --collect -p Restart=always -p RestartSec=2 python3 setcode/serveur.py
"""
import json, os, signal, sqlite3, subprocess, sys, threading, time, traceback
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import setcode as sc

PORTE = 8766
verrou = threading.Lock()
FICHIERS = ("set.mix", "presets.mix", "grilles.json")
vu = {"version": int(time.time())}


def version(nous=False):
    """Numéro qui change quand le set, les presets ou les mesures changent sans passer par la page, ou quand le
    serveur redémarre : la page sait alors qu'elle doit recharger. nous=True : l'écriture vient d'une requête."""
    e = tuple((sc.ICI / n).stat().st_mtime_ns if (sc.ICI / n).exists() else 0 for n in FICHIERS)
    if vu.get("e") != e:
        if "e" in vu and not nous:
            vu["version"] += 1
        vu["e"] = e
    return vu["version"]


suivi = []                          # ce que répond le script Setcode de Mixxx

# La soirée : le set joué d'une traite. Son état ne vient que des messages de Mixxx et des actions du téléphone.
BATTEMENT = dict(phase=None, transition=None, t=None, depart=None, bpm=None, retenu=False, pret=False, boucle=False, battu=None)
horloge = time.monotonic
verrou_soiree = threading.Lock()    # l'état ; jamais tenu pendant un envoi
verrou_ordres = threading.Lock()    # les envois : les morceaux sysex de deux ordres ne doivent pas se mêler
BLOQUE = "Le set tourne : les écoutes sont bloquées pendant la soirée."
ORDRES = dict(retiens={"c": "retiens", "v": True}, reprends={"c": "retiens", "v": False}, maintenant={"c": "maintenant"},
              lache={"c": "lache"}, coupe={"c": "stop", "force": True})
lu = None                          # le set tel que l'écran de la soirée l'a lu la dernière fois
veille = None                       # de quoi lever le blocage de la mise en veille, tant que le set tourne
envoye = None                       # le dernier plan envoyé à Mixxx : il repart tel quel si le set ne compile plus


def neuf():
    """L'état au démarrage du serveur : rien ne tourne, jusqu'à preuve du contraire (un « etat » de Mixxx)."""
    return dict(BATTEMENT, actif=False, perdu=False, verrou=False, erreur=None, repli=None)


# Le blocage des écoutes de réglage survit à un redémarrage du serveur : ce fichier existe tant qu'il vaut.
MARQUE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".soiree-verrou")
soiree = neuf()
soiree["verrou"] = os.path.exists(MARQUE)


def lancer_veille():
    """Empêche la mise en veille ; renvoie de quoi lever le blocage."""
    p = subprocess.Popen(["systemd-inhibit", "--what=sleep:idle:handle-lid-switch", "--who=setcode", "--why=Soirée en cours", "sleep", "infinity"],
                         start_new_session=True)     # son propre groupe : sleep part avec lui

    def lever():
        os.killpg(p.pid, signal.SIGTERM)
        p.wait()
    return lever


def noter(**champs):
    """Change l'état de la soirée (verrou_soiree tenu) ; l'anti-veille suit « actif »."""
    global veille
    soiree.update(champs)
    if champs.get("actif"):     # les écoutes restent bloquées jusqu'à « coupe », « arret » ou « ouvre »
        soiree["verrou"] = True
    try:
        if soiree["verrou"] and not os.path.exists(MARQUE):
            open(MARQUE, "w").close()
        elif not soiree["verrou"] and os.path.exists(MARQUE):
            os.remove(MARQUE)
    except OSError as e:
        print(f"verrou des écoutes : {e}", flush=True)
    try:
        if soiree["actif"] and not veille:
            veille = lancer_veille()
        elif not soiree["actif"] and veille:
            lever, veille = veille, None
            lever()
    except OSError as e:
        print(f"anti-veille : {e}", flush=True)


def ouvrir_liste():
    try:
        with verrou_ordres:
            if not soiree["actif"] and not soiree["verrou"]:
                sc.ouvrir()
    except Exception as e:      # sans gravité : la première écoute la rouvrira
        print(f"liste du set : {e}", flush=True)


def recevoir(texte):
    """Un message du script : gardé pour /api/etat, et reporté dans l'état de la soirée."""
    mots = texte.split()
    genre = mots[0] if mots else ""
    if genre != "etat":      # un battement toutes les 2 s chasserait tout le reste du suivi
        suivi.append({"n": max(suivi[-1]["n"] + 1 if suivi else 0, int(time.time())), "t": time.time(), "texte": texte})
        del suivi[:-60]
    with verrou_soiree:
        if genre == "etat":
            n, phase, t, depart, bpm, retenu, pret, boucle = mots[1:]
            noter(actif=True, perdu=False, repli=None, phase=phase, transition=int(n), t=float(t), depart=float(depart), bpm=float(bpm),
                  retenu=retenu == "1", pret=pret == "1", boucle=boucle == "1", battu=horloge())
        elif genre == "bonjour" and soiree["actif"]:      # script rechargé : le plan est perdu, la musique continue
            noter(perdu=True)
        elif genre == "bonjour":        # Mixxx vient de démarrer sur toute sa bibliothèque : lui faire ouvrir la liste du set
            minuteur = threading.Timer(4, ouvrir_liste)
            minuteur.daemon = True
            minuteur.start()
        elif genre in ("lache", "arret"):
            noter(**BATTEMENT, actif=False, perdu=False, repli=None, verrou=soiree["verrou"] and genre != "arret")
        elif genre == "reprise":
            noter(actif=True, perdu=False, repli=None)
        elif genre == "pret":
            noter(erreur=None)
        elif genre == "REFUS":
            noter(erreur=texte)
        elif genre == "ERREUR":
            noter(erreur=texte)
            if soiree["repli"]:     # « demarre » ou « reprise » sans battement depuis : rien n'a pris, l'état d'avant
                noter(**soiree["repli"], repli=None)
        elif genre == "echec" and not (soiree["erreur"] or "").startswith("ERREUR"):   # l'ERREUR dit déjà pourquoi
            noter(erreur=texte)


def ecouter():
    """Lit les réponses de Mixxx ; un aseqdump mort est relancé."""
    while True:
        try:
            with subprocess.Popen(["aseqdump", "-p", sc.PORT], stdout=subprocess.PIPE, text=True) as p:
                for ligne in p.stdout:
                    if "System exclusive" in ligne and "F0 7D 40" in ligne:
                        try:
                            o = bytes.fromhex(ligne.split("F0 7D 40", 1)[1].replace("F7", "").replace(" ", ""))
                            recevoir(o.decode("ascii", "replace"))
                        except Exception:       # un message mal formé ne doit pas rendre le serveur sourd
                            traceback.print_exc()
        except OSError:
            traceback.print_exc()
        print("aseqdump s'est arrêté : relance", flush=True)
        time.sleep(1)


def pistes_json(pistes):
    return [dict(k=k, d=d, p=p) for (k, d), p in pistes.items()]


def tr_json(tr, i, presets):
    out = dict(i=i, a=tr["a"]["id"], b=tr["b"]["id"], comme=tr["comme"], depart=tr["depart"], entree=tr["entree"], duree=tr["duree"],
               valide=tr["valide"], accord=sc.proches(tr["a"]["ton"], tr["b"]["ton"]), pistes=pistes_json(tr["pistes"]), loops=tr["loops"], tempo=tr["tempo"], effectif=None, erreur=None, alertes=[], accorde=tr["accorde"]["en"] if tr["accorde"] else None, accord_ton=tr["accorde"], ton=None)
    dt, cb = sc.demi_tons(tr["a"], tr["b"]), sc.camelot(tr["b"]["ton"])
    if dt:      # ce que « accorder » ferait : l'entrant transposé de dt demi-tons, de sa tonalité vers une voisine du sortant
        out["ton"] = dict(demi_tons=dt, de=f"{cb[0]}{cb[1]}", vers=f"{(cb[0] - 1 + 7 * dt) % 12 + 1}{cb[1]}", options=sc.accords(tr["a"], tr["b"]), drops=[], bascule=None, fin=None)
    try:
        f = sc.fusion(tr, presets)
        if out["ton"]:      # repères proposés pour le retour, en mesures de l'entrant
            bas = f["pistes"].get(("basses", "b"))
            haut = max(p[1] for p in bas) if bas else 0
            out["ton"].update(drops=sc.drops(tr, f["duree"]), fin=tr["entree"] + sc.parcours(f, "b")[0],
                              bascule=tr["entree"] + sc.parcours(dict(duree=next(p[0] for p in bas if p[1] == haut), loops=f["loops"]), "b")[0] if bas and haut > bas[0][1] else None)
            if tr["accorde"] and not f["ton"]:
                out["alertes"].append(f"Le retour de tonalité (mesure {tr['accorde']['retour']:g} de l'entrant) tombe avant son entrée (mesure {tr['entree']:g}) : l'entrant n'est pas transposé.")
        # ratio : mesures du sortant parcourues par mesure de la transition (1 quand les deux sont calés).
        out["effectif"] = dict(duree=f["duree"], pistes=pistes_json(f["pistes"]), loops=f["loops"], tempo=f["tempo"], ton=f["ton"], sync=f["sync"] is not False,
                               ratio=tr["a"]["bpm"] / tr["b"]["bpm"] if f["sync"] is False else 1)
        r = sc.rapport(tr["a"], tr["b"])
        if abs(r - 1) > 0.08 and f["sync"] is not False and not (tr["tempo"] or (tr["comme"] and presets[tr["comme"]]["tempo"])):
            fr = lambda x: f"{x:.1f}".replace(".", ",")
            out["alertes"].append(f"Tempos éloignés ({fr(tr['a']['bpm'])} -> {fr(tr['b']['bpm'])} BPM) : calé sur le sortant, l'entrant serait "
                                  f"{'accéléré' if r < 1 else 'ralenti'} de {abs(1 / r - 1) * 100:.0f} %. Préférer relais, cut ou loop-cut.")
        sc.compiler_un(tr, presets, i)
    except sc.Erreur as e:
        out["erreur"] = str(e)
    return out


def etat():
    liste, presets, transitions = sc.charger()
    morceaux = []
    for m in liste:
        g = m["g"] or {}
        morceaux.append(dict(id=m["id"], titre=m["titre"], artiste=m["artiste"], bpm=round(m["bpm"], 2), ton=m["ton"], mesures=m["mesures"], bout=round(sc.mesures_fichier(m), 3),
                             camelot="".join(map(str, sc.camelot(m["ton"]) or ("", ""))), un=m["un"], nettete=g.get("nettete"), surete_un=g.get("surete_un"),
                             basses=g.get("basses", []), mediums=g.get("mediums", []), aigus=g.get("aigus", [])))
    return dict(morceaux=morceaux, pistes=sc.PISTES,
                presets={n: dict(description=p["description"], duree=p["duree"], pistes=pistes_json(p["pistes"]), loops=p["loops"], tempo=p["tempo"])
                         for n, p in presets.items()},
                transitions=[tr_json(tr, i, presets) for i, tr in enumerate(transitions, 1)])


def compiler_suite(transitions, presets, depuis=1):
    """Le plan des transitions à partir de « depuis », et celles qui ne compilent pas."""
    plan, erreurs = [], []
    for i, tr in enumerate(transitions[depuis - 1:], depuis):
        try:
            plan.append(sc.compiler_un(tr, presets, i))
        except sc.Erreur as e:
            erreurs.append(dict(i=i, texte=str(e)))
    return plan, erreurs


def lire_set():
    """Le set du disque pour l'écran de la soirée ; illisible un instant (édité à la main), le dernier lu sert encore."""
    global lu
    try:
        with verrou:
            liste, presets, transitions = sc.charger()
        lu = liste, transitions, compiler_suite(transitions, presets)[1]
    except (sc.Erreur, OSError, ValueError, sqlite3.Error):
        if not lu:
            raise
    return lu


def etat_soiree():
    liste, transitions, erreurs = lire_set()
    morceaux = [dict(n=n, titre=m["titre"], artiste=m["artiste"]) for n, m in enumerate(liste, 1)]
    rang = {m["id"]: x for m, x in zip(liste, morceaux)}
    with verrou_soiree:
        s = dict(soiree)
    n, phase = s["transition"], s["phase"]
    tr = transitions[n - 1] if n and 1 <= n <= len(transitions) else None
    courant = suivant = None
    if tr:      # après la dernière transition, c'est son entrant qui joue et rien ne suit
        courant, suivant = (rang[tr["b"]["id"]], None) if phase == "fin" else (rang[tr["a"]["id"]], rang[tr["b"]["id"]])
    age = None if s["battu"] is None else horloge() - s["battu"]
    dans = None
    if phase in ("attente", "transition") and s["bpm"] > 0 and not s["perdu"]:
        dans = round(max(0, (s["depart"] - s["t"]) * 60 / s["bpm"] - age), 1)
    return dict(actif=s["actif"], perdu=s["perdu"], verrou=s["verrou"], phase=phase, transition=n, courant=courant, suivant=suivant,
                preset=tr["comme"] if tr and phase != "fin" else None, dans=dans, retenu=s["retenu"], pret=s["pret"], boucle=s["boucle"],
                erreur=s["erreur"], age=None if age is None else round(age, 1), morceaux=morceaux,
                non_valides=[i for i, t in enumerate(transitions, 1) if not t["valide"]], erreurs=erreurs)


def partir(action, c):
    """« demarre » (à partir d'un morceau) ou « reprise » (tout le set, sur le deck qui joue) : le plan puis l'ordre."""
    global envoye
    depuis = 1
    if action == "demarre" and soiree["actif"]:
        raise sc.Erreur("un set tourne déjà : lâcher la main ou tout couper avant d'en démarrer un")
    try:
        with verrou:
            liste, presets, transitions = sc.charger()
        if action == "demarre":
            depuis = int(c["morceau"])
            if not 1 <= depuis <= len(transitions):
                raise sc.Erreur(f"aucune transition à partir du morceau {depuis}")
        plan, erreurs = compiler_suite(transitions, presets, depuis)
        if erreurs:
            nom = lambda i: f"{transitions[i - 1]['a']['titre']} -> {transitions[i - 1]['b']['titre']}"
            raise sc.Erreur("transitions à corriger d'abord : " + " ; ".join(f"{e['i']} ({nom(e['i'])}) : {e['texte']}" for e in erreurs))
        message = sc.message_plan(plan, liste)
    except Exception:       # en pleine soirée, un set devenu illisible ne doit pas empêcher de reprendre
        if action != "reprise" or not envoye:
            raise
        message = envoye
    ordre = dict(c="joue", i=0, suite=True, direct=True, debut=True) if action == "demarre" else dict(c="reprise")
    ordre["n"] = len(message["plan"])       # le moteur refuse de partir sur un plan incomplet
    # L'état d'abord : la réponse de Mixxx peut arriver pendant l'envoi.
    with verrou_soiree:
        avant = {k: soiree[k] for k in ("actif", "perdu", "verrou", "erreur", "repli", *BATTEMENT)}
        noter(**dict(BATTEMENT, transition=depuis if action == "demarre" else None, actif=True, perdu=False, erreur=None,
                     repli={k: avant[k] for k in ("actif", "perdu", "verrou", *BATTEMENT)}))
    try:
        sc.envoyer(message)
        sc.envoyer(ordre)
    except (OSError, subprocess.SubprocessError):
        with verrou_soiree:
            noter(**avant)
        raise
    envoye = message


def agir_soiree(c):
    action = c["action"]
    with verrou_ordres:
        if action in ("demarre", "reprise"):
            partir(action, c)
        elif action in ORDRES:
            sc.envoyer(ORDRES[action])
            if action in ("lache", "coupe"):
                with verrou_soiree:
                    noter(**BATTEMENT, actif=False, perdu=False, erreur=None, repli=None, verrou=soiree["verrou"] and action != "coupe")
        elif action == "ouvre":         # rouvre les écoutes de la page de réglage ; rien à dire à Mixxx
            with verrou_soiree:
                if soiree["actif"]:
                    raise sc.Erreur("un set tourne : les écoutes restent bloquées")
                noter(verrou=False)
        else:
            raise sc.Erreur(f"action inconnue : {action}")
    return etat_soiree()


def nombre(v, mini=None):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or (mini is not None and v < mini):
        raise sc.Erreur(f"nombre attendu, reçu {v!r}")
    return float(v)


def viser(c, transitions):
    """Numéro de la transition visée. La page envoie aussi l'enchaînement (a, b) : si le set a bougé depuis
    qu'elle l'a chargé, c'est l'enchaînement qui fait foi, pas le numéro."""
    i = int(c["i"])
    if "a" in c and "b" in c:
        paire = lambda t: (t["a"]["id"], t["b"]["id"])
        if not (1 <= i <= len(transitions) and paire(transitions[i - 1]) == (c["a"], c["b"])):
            i = next((n for n, t in enumerate(transitions, 1) if paire(t) == (c["a"], c["b"])), None)
            if i is None:
                raise sc.Erreur("cet enchaînement n'est plus dans le set : la page se recharge")
    return i


def suite_de_points(pts):
    out = [[nombre(m), nombre(v)] for m, v in pts]
    if not out or out != sorted(out, key=lambda p: p[0]):
        raise sc.Erreur("les points d'une piste doivent se suivre")
    return out


def agir(chemin, c):
    if chemin == "/api/soiree":
        return agir_soiree(c)
    if chemin in ("/api/stop", "/api/joue"):        # les écoutes de la page de réglage
        with verrou_ordres:
            if soiree["verrou"]:        # plan perdu ou main lâchée compris : une écoute couperait les decks
                raise sc.Erreur(BLOQUE)
            if chemin == "/api/stop":
                sc.envoyer({"c": "stop"})
                return {}
            i = viser(c, sc.charger()[2])
            if c.get("retour"):                     # le retour de tonalité seul : l'entrant, 4 mesures avant
                sc.jouer_retour(i)
                return {"debut": 0, "i": i, "retour": True}
            return {"debut": sc.jouer(i, nombre(c.get("avant", 2)), bool(c.get("suite"))), "i": i}
    with verrou:
        liste, presets, transitions = sc.charger()
        if chemin == "/api/morceau":
            m = next((m for m in liste if m["id"] == c["id"]), None)
            if not m:
                raise sc.Erreur("morceau inconnu")
            m["un"], m["un_force"] = int(c["un"]) % 4, True
            sc.ecrire(liste, transitions)
            return dict(id=m["id"], un=m["un"])
        if chemin == "/api/propose":           # sans i : tout le set (les validées sont gardées)
            seul = viser(c, transitions) if "i" in c else None
            transitions = sc.proposer(liste, presets, transitions, seul)
            sc.ecrire(liste, transitions)
            return tr_json(transitions[seul - 1], seul, presets) if seul else {}
        if chemin == "/api/transition":
            i = viser(c, transitions)
            if not 1 <= i <= len(transitions):
                raise sc.Erreur(f"pas de transition {i}")
            tr = transitions[i - 1]
            ancien = tr["comme"]
            if "comme" in c:
                if c["comme"] is not None and c["comme"] not in presets:
                    raise sc.Erreur(f"preset « {c['comme']} » inconnu")
                tr["comme"] = c["comme"]
            for k in ("depart", "entree"):
                if k in c:
                    tr[k] = nombre(c[k], 1)
            if "duree" in c:
                tr["duree"] = None if c["duree"] is None else nombre(c["duree"], 0.25)
            if "valide" in c:
                tr["valide"] = bool(c["valide"])
            if "accorde" in c:
                if c["accorde"] and not sc.demi_tons(tr["a"], tr["b"]):
                    raise sc.Erreur("ces deux tonalités s'accordent déjà, ou sont trop éloignées pour être accordées")
                v = c["accorde"]
                if not v:
                    tr["accorde"] = None
                elif isinstance(v, dict):       # {s: demi-tons ou null, retour: mesure ou null (fin), en: mesures}
                    s = None if v.get("s") is None else int(v["s"])
                    if s is not None and s not in [o["s"] for o in sc.accords(tr["a"], tr["b"])]:
                        raise sc.Erreur(f"{s} demi-tons n'accorde pas ces deux morceaux")
                    retour = None if v.get("retour") is None else nombre(v["retour"], 1)
                    if retour is not None and retour > tr["b"]["mesures"]:
                        raise sc.Erreur(f"l'entrant n'a que {tr['b']['mesures']} mesures")
                    tr["accorde"] = dict(s=s, retour=retour, en=nombre(v.get("en", 0), 0))
                else:
                    tr["accorde"] = dict(s=None, retour=None, en=nombre(v, 0))
            if "pistes" in c:
                for p in c["pistes"]:
                    if p["k"] not in sc.PISTES or p["d"] not in sc.NOMS:
                        raise sc.Erreur(f"piste inconnue : {p['k']} {p['d']}")
                tr["pistes"] = {(p["k"], p["d"]): suite_de_points(p["p"]) for p in c["pistes"]}
            if "loops" in c:
                tr["loops"] = [dict(d=l["d"], a=nombre(l["a"], 0), taille=nombre(l["taille"], 1 / 32), n=int(l["n"])) for l in c["loops"]]
            if "tempo" in c:
                tr["tempo"] = suite_de_points(c["tempo"]) if c["tempo"] else None
            if c.get("comme") and c["comme"] != ancien and c["comme"] in sc.REFERENCE and "depart" not in c and "entree" not in c:
                sc.replacer(transitions, presets, i, c["comme"], ancien)      # un autre preset ne se cale pas au même endroit
            sc.ecrire(liste, transitions)
            return tr_json(tr, i, presets)
    raise sc.Erreur(f"adresse inconnue : {chemin}")


class Page(BaseHTTPRequestHandler):
    def repondre(self, corps, genre="application/json", code=HTTPStatus.OK):
        data = corps if isinstance(corps, bytes) else json.dumps(corps, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", f"{genre}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        try:
            chemin = self.path.split("?")[0]
            if chemin == "/":
                return self.repondre((sc.ICI / "page.html").read_bytes(), "text/html")
            if chemin == "/soiree":
                page = sc.ICI / "soiree.html"
                if not page.is_file():
                    return self.repondre({"erreur": "soiree.html n'est pas encore là"}, code=HTTPStatus.NOT_FOUND)
                return self.repondre(page.read_bytes(), "text/html")
            if chemin == "/api/set":
                return self.repondre(etat() | {"version": version()})
            if chemin == "/api/onde":
                onde = sc.ICI / "ondes" / f"{int(self.path.partition('id=')[2])}.json"
                if not onde.is_file():
                    return self.repondre({"erreur": "pas de forme d'onde pour ce morceau"}, code=HTTPStatus.NOT_FOUND)
                return self.repondre(onde.read_bytes())
            if chemin == "/api/soiree":
                return self.repondre(etat_soiree())
            if chemin == "/api/etat":
                depuis = int(self.path.split("depuis=")[1]) if "depuis=" in self.path else 0
                return self.repondre(dict(n=suivi[-1]["n"] if suivi else 0, lignes=[l for l in suivi if l["n"] > depuis], version=version()))
            self.repondre({"erreur": "introuvable"}, code=HTTPStatus.NOT_FOUND)
        except (sc.Erreur, OSError, ValueError) as e:
            self.repondre({"erreur": str(e)}, code=HTTPStatus.BAD_REQUEST)

    def do_POST(self):
        try:
            if "application/json" not in self.headers.get("Content-Type", ""):
                return self.repondre({"erreur": "JSON attendu"}, code=HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
            corps = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            reponse = agir(self.path.split("?")[0], corps)
            version(nous=True)
            self.repondre(reponse)
        except (sc.Erreur, KeyError, TypeError, ValueError) as e:
            self.repondre({"erreur": str(e)}, code=HTTPStatus.BAD_REQUEST)
        except (subprocess.SubprocessError, OSError) as e:      # aseqsend en échec ou bloqué
            self.repondre({"erreur": f"Mixxx ne reçoit pas l'ordre : {e}"}, code=HTTPStatus.BAD_REQUEST)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))       # arrêt du serveur : passer par le « finally »
    ip = subprocess.run(["tailscale", "ip", "-4"], capture_output=True, text=True).stdout.split()
    threading.Thread(target=ecouter, daemon=True).start()
    serveurs = [ThreadingHTTPServer((h, PORTE), Page) for h in ["127.0.0.1"] + ip[:1]]
    print("  ".join(f"http://{s.server_address[0]}:{PORTE}" for s in serveurs), flush=True)
    for s in serveurs[1:]:
        threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        serveurs[0].serve_forever()
    finally:
        with verrou_soiree:
            noter(actif=False)
