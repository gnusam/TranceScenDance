#!/usr/bin/env python3
"""Serveur de la soirée à blanc : rien n'est envoyé à Mixxx, aucun port ouvert, set.mix n'est pas écrit.

Lancer : python3 setcode/essais/test_soiree.py
"""
import copy, io, json, pathlib, subprocess, sys, threading

ICI = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ICI))
sys.dont_write_bytecode = True

import serveur as s
import os, tempfile
s.MARQUE = os.path.join(tempfile.mkdtemp(), "verrou")       # jamais le vrai fichier du serveur en service
import setcode as sc


def interdit(*a, **k):
    raise AssertionError(f"appel réel interdit pendant l'essai : {a!r}")


envois, veilles = [], []          # veilles : une entrée par anti-veille lancée, vraie tant qu'elle n'est pas levée


def fausse_veille():
    k = len(veilles)
    veilles.append(True)

    def lever():
        veilles[k] = False
    return lever


envoyer_vrai = sc.envoyer           # essayé plus bas, subprocess.run remplacé
ecrire_vrai = sc.ecrire             # utilisé plus bas sur une copie de set.mix
sc.envoyer, s.lancer_veille = envois.append, fausse_veille
sc.ecrire = subprocess.run = subprocess.Popen = interdit

maintenant = [1000.0]
s.horloge = lambda: maintenant[0]
n_verifs = 0


def verifie(condition, quoi):
    global n_verifs
    assert condition, quoi
    n_verifs += 1


def requete(methode, chemin, corps=None):
    """Passe par do_GET / do_POST sans socket : (code, réponse)."""
    p = s.Page.__new__(s.Page)
    data = json.dumps(corps or {}).encode()
    p.path, p.rfile = chemin, io.BytesIO(data)
    p.headers = {"Content-Type": "application/json", "Content-Length": str(len(data))}
    rendu = []

    def repondre(corps, genre="application/json", code=200):
        rendu.append((int(code), corps))
    p.repondre = repondre
    getattr(p, f"do_{methode}")()
    return rendu[0]


def get():
    code, e = requete("GET", "/api/soiree")
    assert code == 200, e
    return e


def agir(action, code=200, **plus):
    c, e = requete("POST", "/api/soiree", dict(action=action, **plus))
    assert c == code, (action, c, e)
    return e


def remise():
    """Serveur fraîchement lancé."""
    with s.verrou_soiree:
        s.noter(actif=False)
    s.soiree.clear()
    s.soiree.update(s.neuf())
    s.suivi.clear()
    s.platines.update(s.platines_neuves())
    envois.clear()
    s.envoye = None


liste, presets, transitions = sc.charger()
N = len(transitions)
# Les positions et les tempos inventés plus bas ignorent les retours au BPM que porte le set du jour : ils ont leurs essais, à la fin.
vraie_attente, s.attente = s.attente, lambda de, vers, bpm, venu=None: (vers - de) * 60 / bpm
titre = lambda m, n: dict(n=n, id=m["id"], titre=m["titre"], artiste=m["artiste"])

# Au repos
e = get()
verifie(set(e) == {"actif", "perdu", "verrou", "phase", "transition", "courant", "suivant", "preset", "dans", "restent", "bpm", "retenu", "pret", "boucle",
                   "erreur", "age", "morceaux", "non_valides", "erreurs", "demandes", "platines", "reglage"}, "champs de /api/soiree")
verifie(not e["actif"] and e["courant"] is None and e["dans"] is None and e["age"] is None, "au repos")
verifie(len(e["morceaux"]) == len(liste) and e["morceaux"][0] == titre(liste[0], 1) and e["erreurs"] == [], "tout le set")
verifie(e["non_valides"] == [i for i, t in enumerate(transitions, 1) if not t["valide"]], "non validées")

# 1. demarre
e = agir("demarre", morceau=5)
verifie([o["c"] for o in envois] == ["plan", "joue"], "plan puis joue")
verifie([t["i"] for t in envois[0]["plan"]] == list(range(5, N + 1)), "transitions 5 à la fin")
verifie(envois[0]["cles"] == [m["cle"] for m in liste], "cles")
verifie(envois[1] == dict(c="joue", i=0, suite=True, direct=True, debut=True, n=N - 4), "ordre joue, avec la taille du plan")
verifie(e["actif"] and not e["perdu"] and veilles == [True], "actif, anti-veille lancée")
verifie(e["transition"] == 5 and e["courant"] == titre(liste[4], 5) and e["phase"] is None, "avant le premier battement")

# 2. attente
s.recevoir("etat 12 attente 301.5 468.0 120.00 0 1 0")
e = get()
verifie(e["transition"] == 12 and e["phase"] == "attente", "transition 12")
verifie(e["courant"] == titre(liste[11], 12) and e["suivant"] == titre(liste[12], 13), "sortant et entrant de la 12")
verifie(e["preset"] == transitions[11]["comme"] and e["pret"] and not e["retenu"] and not e["boucle"], "drapeaux")
verifie(abs(e["dans"] - 83.25) <= 0.1 and e["age"] == 0, "dans au battement")
maintenant[0] += 10
e = get()
verifie(abs(e["dans"] - 73.25) <= 0.1 and e["age"] == 10, "dans décroît")
maintenant[0] += 500
verifie(get()["dans"] == 0, "plancher 0")
verifie(len(veilles) == 1, "une seule anti-veille")
verifie(not any(l["texte"].startswith("etat") for l in s.suivi), "les battements ne remplissent pas le suivi")

# 3. transition et fin
s.recevoir("etat 12 transition 16.0 64.0 128.00 0 1 0")
e = get()
verifie(e["phase"] == "transition" and abs(e["dans"] - 22.5) <= 0.1, "restant de la transition")
s.recevoir(f"etat {N} fin 900.0 468.0 120.00 0 0 0")
e = get()
verifie(e["phase"] == "fin" and e["suivant"] is None and e["courant"] == titre(liste[N], N + 1) and e["dans"] is None, "fin du plan")

# 5. écoutes bloquées pendant le set
envois.clear()
for chemin, corps in (("/api/joue", dict(i=1)), ("/api/stop", {})):
    code, r = requete("POST", chemin, corps)
    verifie(code == 400 and r == {"erreur": "Le set tourne : les écoutes sont bloquées pendant la soirée."}, f"{chemin} bloqué")
verifie(envois == [], "rien envoyé")

# 6. demarre refusé quand un set tourne
r = agir("demarre", 400, morceau=1)
verifie("un set tourne" in r["erreur"] and envois == [], "demarre refusé")

# 4. bonjour puis reprise
s.recevoir("etat 12 attente 301.5 468.0 120.00 0 1 0")
s.recevoir("bonjour effet deck 1")
e = get()
verifie(e["actif"] and e["perdu"] and e["dans"] is None and e["courant"]["n"] == 12, "plan perdu")
for chemin, corps in (("/api/joue", dict(i=1)), ("/api/stop", {})):
    verifie(requete("POST", chemin, corps)[0] == 400 and envois == [], f"{chemin} bloqué aussi quand le plan est perdu")
e = agir("reprise")
verifie([o["c"] for o in envois] == ["plan", "reprise"] and envois[1] == {"c": "reprise", "n": N}, "plan puis reprise")
verifie([t["i"] for t in envois[0]["plan"]] == list(range(1, N + 1)), "tout le set")
verifie(e["actif"] and not e["perdu"], "perdu levé")
s.recevoir("ERREUR reprise : aucun deck ne joue")
e = get()
verifie(e["actif"] and e["perdu"] and e["erreur"] == "ERREUR reprise : aucun deck ne joue", "reprise ratée : toujours perdu")
verifie(e["transition"] == 12, "reprise ratée : on garde ce qu'on savait")

# 6 bis. avancer dans le morceau en cours : seulement en attente, vers l'avant, jamais à moins de 8 temps de la transition
def saute(vers, i=12, code=200):
    envois.clear()
    return requete("POST", "/api/soiree", dict(action="saute", i=i, vers=vers))[1] if code == 200 else agir_refuse(i, vers, code)


def agir_refuse(i, vers, code):
    rendu = requete("POST", "/api/soiree", dict(action="saute", i=i, vers=vers))
    verifie(rendu[0] == code and not envois, f"saut {i} vers {vers} refusé : {rendu}")
    return rendu[1]["erreur"]


s.recevoir("etat 12 attente 100.0 400.0 120.00 0 1 0")
saute(200.123)
verifie(envois == [{"c": "saute", "i": 12, "vers": 200.12}], "saut envoyé")
saute(392)
verifie(envois == [{"c": "saute", "i": 12, "vers": 392}], "saut au plus loin")
verifie("Trop près" in saute(393, code=400), "saut trop près de la transition")
verifie("dépassé" in saute(90, code=400), "saut en arrière")
maintenant[0] += 2                  # 4 temps à 120 BPM : la position avance entre deux battements
verifie("dépassé" in saute(105, code=400), "saut dépassé entre deux battements")
verifie("Trop tard" in saute(200, i=11, code=400), "saut pour une autre transition")
for faux in ("x", None, float("nan")):
    saute(faux, code=400)
s.recevoir("etat 12 attente 100.0 400.0 120.00 1 1 1")
verifie("boucle" in saute(200, code=400), "saut pendant une boucle")
s.recevoir("etat 12 transition 401.0 400.0 120.00 0 1 0")
verifie("Trop tard" in saute(402, code=400), "saut pendant la transition")
s.recevoir("etat 12 attente 100.0 400.0 120.00 0 1 0")
s.recevoir("REFUS saut, trop pres")
verifie(get()["erreur"], "refus de Mixxx affiché")
s.recevoir("saut 12 de 100.0 a 200.0")
verifie(get()["erreur"] is None, "saut réussi : le refus s'efface")

# 7. ordres simples
for action, ordre in (("retiens", {"c": "retiens", "v": True}), ("reprends", {"c": "retiens", "v": False}), ("maintenant", {"c": "maintenant"})):
    envois.clear()
    verifie(agir(action)["actif"] and envois == [ordre], action)
for action, ordre in (("lache", {"c": "lache"}), ("coupe", {"c": "stop", "force": True})):
    remise()
    agir("demarre", morceau=1)
    s.recevoir("etat 1 attente 0.0 400.0 120.00 0 0 0")
    envois.clear()
    e = agir(action)
    verifie(envois == [ordre] and not e["actif"] and e["phase"] is None and e["courant"] is None, action)
    verifie(veilles[-1] is False, f"{action} : anti-veille levée")
envois.clear()
verifie(not get()["verrou"] and requete("POST", "/api/stop")[0] == 200 and envois == [{"c": "stop"}], "stop accepté au repos")
verifie(requete("POST", "/api/joue", dict(i=1))[0] == 200, "joue accepté au repos")
verifie("action inconnue" in agir("danse", 400)["erreur"], "action inconnue")

# messages de fin venus de Mixxx
for message in ("lache", "arret"):
    s.recevoir("etat 3 attente 0.0 400.0 120.00 0 0 0")
    verifie(get()["actif"] and veilles[-1], "battement : actif")
    s.recevoir(message)
    verifie(not get()["actif"] and veilles[-1] is False, f"{message} : inactif")
s.recevoir("relache 3")
verifie(not get()["actif"], "relache n'est pas lache")

# 6. demarre refusé : transition qui ne compile pas, dernier morceau
remise()
casse = copy.deepcopy(transitions)
casse[6]["depart"], casse[40]["depart"] = 9999, 9999
vrai = sc.charger
sc.charger = lambda: (liste, presets, casse)
r = agir("demarre", 400, morceau=5)
verifie("7 (" in r["erreur"] and "41 (" in r["erreur"] and envois == [], "liste des transitions à corriger")
verifie([x["i"] for x in get()["erreurs"]] == [7, 41] and not get()["actif"], "erreurs dans l'état")
agir("demarre", morceau=42)
verifie([t["i"] for t in envois[0]["plan"]][0] == 42, "les transitions d'avant le départ ne bloquent pas")
sc.charger = vrai
remise()
r = agir("demarre", 400, morceau=len(liste))
verifie("aucune transition" in r["erreur"] and envois == [] and not get()["actif"], "dernier morceau")

# envoi raté : l'état ne bouge pas
def panne(ordre):
    raise subprocess.CalledProcessError(1, "aseqsend")


sc.envoyer = panne
agir("demarre", 400, morceau=1)
verifie(not get()["actif"] and veilles[-1] is False, "envoi raté : pas de set")
sc.envoyer = envois.append

# 8. erreur puis pret
remise()
agir("demarre", morceau=1)
s.recevoir("etat 1 chargement 0.0 0.0 0.00 0 0 0")
s.recevoir("ERREUR deck 2 : impossible de charger [x]")
s.recevoir("echec 12")
e = get()
verifie(e["actif"] and e["erreur"] == "ERREUR deck 2 : impossible de charger [x]", "erreur renseignée")
s.recevoir("pret 12 deck 2")
verifie(get()["erreur"] is None, "effacée au pret")
s.recevoir("echec 12")
verifie(get()["erreur"] == "echec 12", "echec seul")

# 9. serveur redémarré en plein set
remise()
s.recevoir("etat 30 attente 10.0 400.0 124.00 1 1 1")
e = get()
verifie(e["actif"] and e["retenu"] and e["boucle"] and e["transition"] == 30 and veilles[-1], "actif sans demarre")
remise()
verifie(not any(veilles), "aucune anti-veille oubliée")

# Avenant, point 3 : le verrou des écoutes survit à « lache » et au plan perdu
remise()
agir("demarre", morceau=1)
s.recevoir("etat 1 attente 0.0 400.0 120.00 0 0 0")
verifie("un set tourne" in agir("ouvre", 400)["erreur"] and get()["verrou"], "ouvre refusé pendant le set")
e = agir("lache")
verifie(not e["actif"] and e["verrou"], "lâché : toujours verrouillé")
s.recevoir("lache")
envois.clear()
for chemin, corps in (("/api/joue", dict(i=1)), ("/api/stop", {})):
    code, r = requete("POST", chemin, corps)
    verifie(code == 400 and r == {"erreur": s.BLOQUE} and envois == [], f"{chemin} bloqué après lache")
e = agir("ouvre")
verifie(not e["verrou"] and envois == [] and requete("POST", "/api/stop")[0] == 200, "ouvre rouvre les écoutes")
s.recevoir("etat 1 attente 0.0 400.0 120.00 0 0 0")
s.recevoir("arret")
verifie(not get()["verrou"], "arret déverrouille")

# Avenant, point 4 : reprise avec un set qui ne compile plus
remise()
sc.charger = lambda: (liste, presets, casse)
verifie("transitions à corriger" in agir("reprise", 400)["erreur"] and envois == [], "reprise sans plan en mémoire : refusée")
sc.charger = vrai
agir("demarre", morceau=5)
parti = envois[0]
s.recevoir("etat 12 attente 301.5 468.0 120.00 0 1 0")
s.recevoir("bonjour effet deck 1")


def illisible():
    raise sc.Erreur("set.mix illisible")


for panne_du_set in (lambda: (liste, presets, casse), illisible):
    sc.charger = panne_du_set
    envois.clear()
    agir("reprise")
    verifie(envois == [parti, {"c": "reprise", "n": N - 4}], "reprise avec le plan en mémoire")
sc.charger = vrai

# Avenant, point 6 : REFUS, ERREUR avant le premier battement, chargement, nouveaux messages
remise()
s.recevoir("REFUS set en cours")
verifie(get()["erreur"] == "REFUS set en cours", "REFUS dans erreur")
agir("demarre", morceau=1)
s.recevoir("ERREUR plan incomplet : 81 attendues, 3 recues")
e = get()
verifie(not e["actif"] and not e["verrou"] and e["transition"] is None and veilles[-1] is False, "ERREUR après demarre : état d'avant")
verifie(e["erreur"] == "ERREUR plan incomplet : 81 attendues, 3 recues", "le texte reste")
agir("demarre", morceau=1)
s.recevoir("etat 1 chargement 0.0 0.0 0.00 0 0 0")
e = get()
verifie(e["actif"] and e["phase"] == "chargement" and e["dans"] is None and e["courant"]["n"] == 1, "phase chargement")
s.recevoir("ERREUR deck 1 : impossible de charger [x]")
s.recevoir("echec 1")
verifie(get()["actif"] and get()["erreur"].startswith("ERREUR deck 1"), "après un battement, ERREUR ne change pas l'état")
avant = get()
for message in ("relance chargement 1", "relance lecture 1 deck 2", "boucle levee 1"):
    s.recevoir(message)
    verifie(s.suivi[-1]["texte"] == message and get() == avant, f"{message} : suivi seulement")

# Avenant, point 2 : aseqsend bloqué, puis « coupe » qui passe (le vrai envoyer, subprocess.run remplacé)
lances = []


def aseqsend_bloque(cmd, **k):
    lances.append((cmd[0], k.get("timeout")))
    raise subprocess.TimeoutExpired(cmd, k.get("timeout"))


sc.envoyer, subprocess.run = envoyer_vrai, aseqsend_bloque
r = agir("coupe", 400)
verifie(r["erreur"].startswith("Mixxx ne reçoit pas l'ordre") and lances == [("aseqsend", 5)], "délai de 5 s, erreur lisible")
verifie(get()["actif"] and not s.verrou_ordres.locked(), "le set est toujours là, verrou d'envoi relâché")
remise()
r = agir("demarre", 400, morceau=1)
verifie(r["erreur"].startswith("Mixxx ne reçoit pas l'ordre") and not get()["actif"] and not get()["verrou"], "demarre bloqué : rien ne change")
subprocess.run = lambda cmd, **k: lances.append((cmd[0], k.get("timeout")))
s.recevoir("etat 1 attente 0.0 400.0 120.00 0 0 0")
verifie(not agir("coupe")["actif"], "coupe passe ensuite")


def sans_aseqsend(cmd, **k):
    raise FileNotFoundError("aseqsend")


subprocess.run = sans_aseqsend
verifie("Mixxx ne reçoit pas l'ordre" in agir("coupe", 400)["erreur"], "OSError lisible")
sc.envoyer, subprocess.run = envois.append, interdit


# Avenant, point 5 : aseqdump mort est relancé
class FauxLecteur:
    def __init__(self, *a, **k):
        texte = f"plan {len(lecteurs)}".encode("ascii").hex(" ").upper()
        self.stdout = [f" 14:0   System exclusive           F0 7D 40 {texte} F7\n"]
        lecteurs.append(a[0][0])

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


class Assez(Exception):
    pass


def attendre(duree):
    if len(lecteurs) == 2:
        raise Assez


remise()
lecteurs, dormir = [], s.time.sleep
subprocess.Popen, s.time.sleep = FauxLecteur, attendre
try:
    s.ecouter()
except Assez:
    pass
subprocess.Popen, s.time.sleep = interdit, dormir
verifie(lecteurs == ["aseqdump", "aseqdump"] and [l["texte"] for l in s.suivi] == ["plan 0", "plan 1"], "aseqdump relancé, messages lus")
remise()
verifie(not any(veilles), "aucune anti-veille oubliée")

# Avenant, point 7
verifie("--collect -p Restart=always -p RestartSec=2 python3" in s.__doc__, "commande de lancement")

# la page du téléphone
code, r = requete("GET", "/soiree")
if (ICI / "soiree.html").is_file():
    verifie(code == 200 and r == (ICI / "soiree.html").read_bytes(), "/soiree sert soiree.html")
else:
    verifie(code == 404, "/soiree absent : 404")
dossier, sc.ICI = sc.ICI, ICI / "essais" / "nulle-part"
verifie(requete("GET", "/soiree")[0] == 404, "/soiree sans fichier : 404")
sc.ICI = dossier

# Le blocage des écoutes est écrit sur disque (il survit à un redémarrage du serveur)
with s.verrou_soiree:
    s.noter(actif=True)
verifie(os.path.exists(s.MARQUE) and s.soiree["verrou"], "marque posée quand le set démarre")
with s.verrou_soiree:
    s.noter(actif=False)
verifie(os.path.exists(s.MARQUE) and s.soiree["verrou"], "marque gardée main lâchée")
with s.verrou_soiree:
    s.noter(verrou=False)
verifie(not os.path.exists(s.MARQUE), "marque retirée quand les écoutes sont rouvertes")

# Gain de l'entrant : réglé, borné, refusé, rendu au calcul ; sans mesure, rien n'est ajouté et rien n'échoue
ecrits = []
sc.ecrire = lambda liste, transitions: ecrits.append(transitions[0]["gain"])
regler = lambda v: requete("POST", "/api/transition", dict(i=1, gain=v))
for v, attendu in ((4, 4), (0, 0), (25, sc.MONTEE), (None, None)):
    code, r = regler(v)
    verifie(code == 200 and r["gain"] == attendu and ecrits[-1:] == [attendu] and r["erreur"] is None, f"gain {v}")
for v in (-1, "4", True):
    verifie(regler(v)[0] == 400 and len(ecrits) == 4, f"gain {v!r} refusé, rien d'écrit")
dossier, s.niveaux.DOSSIER = s.niveaux.DOSSIER, ICI / "essais" / "nulle-part"
liste, presets, transitions = sc.charger()
verifie(all(sc.gain_ou_rien(tr, sc.fusion(tr, presets)) is None for tr in transitions), "sans mesure : aucun gain")
verifie(not any("gain" in p for p in s.compiler_suite(transitions, presets)[0]), "sans mesure : plan sans gain")
verifie(regler(4)[1]["monte"] is None, "sans mesure : la page le dit")
s.niveaux.DOSSIER, sc.ecrire = dossier, interdit

# Platines 3 et 4 : leur état à part, jamais dans le suivi ni dans celui du set
remise()
s.recevoir("etat 12 attente 100.0 400.0 120.00 0 1 0")
AU_REPOS = dict(n=2, etat="repos", genre="-", i=0, t=0.0, temps=0.0, erreur=None, age=None)
avant, lignes = get(), list(s.suivi)
verifie(avant["platines"] == AU_REPOS, "platines au repos")
for message in ("platines 4", "quatre joue essai 7 -12.5 3.0", "quatre-erreur la platine 3 sert déjà"):
    s.recevoir(message)
maintenant[0] += 1
e = get()
verifie(e["platines"] == dict(n=4, etat="joue", genre="essai", i=7, t=-12.5, temps=3.0, erreur="la platine 3 sert déjà", age=1.0), "état des platines")
verifie(s.suivi == lignes and e["erreur"] is None and e["transition"] == 12 and e["phase"] == "attente", "ni suivi ni état du set touchés")
s.recevoir("bonjour effet deck 1")
verifie(get()["platines"] == AU_REPOS, "bonjour : retour à 2 platines")


# /api/platines : mode, essai, silence, extrait. set.mix est comparé octet pour octet, sc.ecrire reste interdit.
def platine(action, code=200, **plus):
    envois.clear()
    c, r = requete("POST", "/api/platines", dict(action=action, **plus))
    assert c == code, (action, c, r)
    verifie(code == 200 or not envois, f"{action} refusé : rien d'envoyé")
    verifie(not s.verrou.locked() and not s.verrou_ordres.locked(), f"{action} : verrous relâchés")
    return r


remise()
octets = sc.SET.read_bytes()
liste, presets, transitions = sc.charger()
s.recevoir("quatre-erreur la platine 3 sert déjà")
verifie(platine("danse", 400)["erreur"] == "action inconnue : danse" and s.platines["erreur"], "refus : l'erreur reste")
verifie(platine("mode", n=4)["platines"]["erreur"] is None and envois == [{"c": "platines", "n": 4}], "mode 4, erreur effacée")
platine("mode", n=2)
verifie(envois == [{"c": "platines", "n": 2}], "mode 2")
platine("mode", 400, n=3)
platine("silence")
verifie(envois == [{"c": "silence"}], "silence, même en mode 2")

tr = transitions[19]
paire = dict(i=20, a=tr["a"]["id"], b=tr["b"]["id"])
EXTRAIT = dict(id=liste[20]["id"], mesure=17, mesures=8, volume=80, basses=False, salle=False)
for action, plus in (("essai", paire), ("extrait", EXTRAIT)):
    verifie("4 platines" in platine(action, 400, **plus)["erreur"], f"{action} refusé en mode 2")

s.recevoir("platines 4")
cles = [m["cle"] for m in liste]
platine("essai", **paire)
verifie(envois == [dict(c="essai", tr=sc.compiler_un(tr, presets, 20), avant=16, apres=16, cles=cles)], "essai, set à l'arrêt : avec cles")
reglage = dict(depart=tr["depart"] - 4, entree=tr["entree"], comme=tr["comme"], duree=8)
platine("essai", **paire, reglage=reglage, avant=8)
essai = copy.deepcopy(tr)
essai.update(depart=tr["depart"] - 4, duree=8)
verifie(envois[0]["tr"] == sc.compiler_un(essai, presets, 20) and envois[0]["avant"] == 8 and envois[0]["tr"]["temps"] == 32, "essai réglé")
platine("essai", **paire, reglage=dict(comme="blend"))
attendu = list(transitions)
attendu[19] = copy.deepcopy(tr) | dict(comme="blend")
sc.replacer(attendu, presets, 20, "blend", tr["comme"])
verifie(envois[0]["tr"] == sc.compiler_un(attendu[19], presets, 20), "autre preset sans départ ni entrée : replacé")
platine("essai", **paire | dict(i=50))
verifie(envois[0]["tr"]["i"] == 20, "l'enchaînement fait foi, pas le numéro")
platine("essai", 400, **paire, reglage=dict(comme="inconnu"))
platine("essai", 400, **paire, reglage=dict(depart=9999))
platine("essai", 400, i=999)
platine("essai", 400, **paire | dict(b=-1))
verifie(sc.charger()[2][19] == tr and sc.SET.read_bytes() == octets, "essai : rien d'écrit sur le disque")

m = liste[20]
platine("extrait", **EXTRAIT)
verifie(envois == [dict(c="extrait", m={k: m[k] for k in ("row", "titre", "cle", "bpm", "t0")}, de=m["un"] + 64, temps=32, fondu=4,
                       volume=80, basses=False, salle=False, cles=cles)], "extrait au casque")
platine("extrait", **EXTRAIT | dict(mesures=2))
verifie(envois[0]["temps"] == 8 and envois[0]["fondu"] == 2, "extrait court : fondu au quart")
platine("extrait", **EXTRAIT | dict(mesures=9999))
verifie(envois[0]["temps"] == int(4 * sc.mesures_fichier(m) - 64), "borné au fichier")
platine("extrait", 400, **EXTRAIT | dict(mesure=9999))
platine("extrait", 400, **EXTRAIT | dict(id=-1))
platine("extrait", 400, **EXTRAIT | dict(volume=101))
verifie("le set tourne" in platine("extrait", 400, **EXTRAIT | dict(salle=True))["erreur"], "salle : set à l'arrêt")
s.recevoir("etat 12 attente 100.0 400.0 120.00 0 1 0")
platine("extrait", **EXTRAIT | dict(salle=True))
verifie(envois[0]["salle"] is True and "cles" not in envois[0], "salle pendant le set, sans cles")
platine("essai", **paire)
verifie("cles" not in envois[0], "essai pendant le set, sans cles")
s.recevoir("etat 12 attente 100.0 135.0 120.00 0 1 0")
verifie("Trop près" in platine("extrait", 400, **EXTRAIT | dict(salle=True))["erreur"], "moins que l'extrait + 4 temps")
platine("extrait", **EXTRAIT)
verifie(envois[0]["salle"] is False, "au casque, la place ne compte pas")
s.recevoir("etat 12 transition 1.0 64.0 120.00 0 1 0")
platine("extrait", 400, **EXTRAIT | dict(salle=True))
remise()

# GET /api/transition : la transition, les presets et les deux morceaux, sans rien écrire ni envoyer
envois.clear()
code, r = requete("GET", "/api/transition?i=20")
tr, presets = sc.charger()[2][19], sc.charger()[1]
court = lambda m: dict(id=m["id"], titre=m["titre"], bpm=round(m["bpm"], 2), un=m["un"], mesures=m["mesures"])
verifie(code == 200 and {k: r[k] for k in s.tr_json(tr, 20, presets)} == s.tr_json(tr, 20, presets), "la transition, comme tr_json")
verifie(r["presets"] == {n: dict(description=p["description"]) for n, p in presets.items()} and r["morceaux"] == dict(a=court(tr["a"]), b=court(tr["b"])), "presets et morceaux")
for chemin in ("/api/transition", "/api/transition?i=0", "/api/transition?i=9999", "/api/transition?i=x"):
    verifie(requete("GET", chemin)[0] == 400, f"{chemin} refusé")
verifie(envois == [] and sc.SET.read_bytes() == octets and not s.verrou.locked(), "lecture seule")

# La page de réglage pendant la soirée : « regle » et « propose » calculent sans rien écrire ni envoyer, et le « reglage » rendu,
# renvoyé tel quel, redonne exactement la même transition.
def regle(action, code=200, **plus):
    r = platine(action, code, **plus)
    verifie(envois == [], f"{action} : rien d'envoyé")
    return r


calcule = lambda r: {k: v for k, v in r.items() if k != "reglage"}
accordable = next(i for i, t in enumerate(transitions, 1) if sc.demi_tons(t["a"], t["b"]))
bouclee = next(i for i, t in enumerate(transitions, 1) if sc.fusion(t, presets)["loops"] and i != accordable)
for i, t in enumerate(transitions, 1):          # chaque transition du set, telle qu'elle est
    r = regle("regle", i=i, a=t["a"]["id"], b=t["b"]["id"])
    verifie(calcule(r) == s.tr_json(dict(t, valide=False), i, presets), f"{i} : comme sur le disque, pas validée")
    encore = regle("regle", i=i, a=t["a"]["id"], b=t["b"]["id"], reglage=r["reglage"])
    verifie(json.dumps(encore) == json.dumps(r), f"{i} : aller et retour du réglage complet")
# Le plafond prudent borne le gain calculé, pas la main : elle monte jusqu'à saturer l'entrant seul.
serres = 0
for i, t in enumerate(transitions, 1):
    g = sc.monter_gain(t | dict(gain=None), sc.fusion(t, presets))
    if g and g["prudent"] < g["maxi"]:
        serres += 1
        m = regle("regle", i=i, a=t["a"]["id"], b=t["b"]["id"], champs=dict(gain=g["maxi"]))["monte"]
        verifie(g["calcule"] <= g["prudent"] and abs(m["joue"] - g["maxi"]) <= 0.11 and m["maxi"] == g["maxi"], f"{i} : gain à la main au-dessus du plafond prudent")
verifie(serres, "des transitions au plafond prudent serré")
CHAMPS = [dict(depart=tr["depart"] - 4), dict(entree=tr["entree"] + 1), dict(duree=8), dict(duree=None), dict(gain=3), dict(gain=None), dict(tempo=[[0, 0], [4, 100]]), dict(tempo=None),
          dict(pistes=[dict(k="volume", d="b", p=[[0, 0], [4, 100]])]), dict(pistes=[]), dict(loops=[dict(d="a", a=2, taille=1, n=2)]), dict(loops=[]),
          dict(comme="blend"), dict(comme="loop-cut"), dict(comme=None)]
vrai_ecrire, sc.ecrire = sc.ecrire, lambda liste, transitions: None
for champs in CHAMPS:                           # le même geste, par la page hors soirée et au casque
    r = regle("regle", **paire, champs=champs)
    code, voulu = requete("POST", "/api/transition", paire | champs | dict(valide=False))
    verifie(code == 200 and calcule(r) == voulu, f"{champs} : comme /api/transition")
code, voulu = requete("POST", "/api/propose", paire)
verifie(calcule(regle("propose", **paire)) == voulu, "proposer : comme /api/propose")
sc.ecrire = vrai_ecrire
ta = transitions[accordable - 1]
r = regle("regle", i=accordable, a=ta["a"]["id"], b=ta["b"]["id"], champs=dict(accorde=dict(s=None, retour=ta["entree"] + 20, en=4)))
verifie(r["effectif"]["ton"] and r["reglage"]["accorde"] == dict(s=None, retour=ta["entree"] + 20, en=4), "accord essayé")
r = regle("regle", **paire, champs=dict(comme="blend"))
r = regle("regle", **paire, reglage=r["reglage"], champs=dict(depart=r["depart"] - 1))
verifie((r["comme"], r["entree"], r["duree"]) == ("blend", attendu[19]["entree"], attendu[19]["duree"]), "preset puis départ : le calage du preset reste")
r = regle("regle", **paire, reglage=r["reglage"], champs=dict(comme="fade"))
verifie(r["reglage"]["comme"] == "fade" and not r["erreur"], "un autre preset après un départ réglé à la main")
platine("regle", 400, **paire, champs=dict(comme="inconnu"))
platine("regle", 400, **paire, champs=dict(depart="x"))

# L'écoute de la page : à partir du repère (« de », en mesures de la transition), et le retour de tonalité seul.
s.recevoir("platines 4")
plein = sc.compiler_un(tr, presets, 20)
r = platine("essai", **paire, reglage=dict(), de=-2)
verifie(envois[0]["tr"] == plein and envois[0]["avant"] == 8 and r["debut"] == -2, "deux mesures avant")
r = platine("essai", **paire, de=4)
pris = envois[0]["tr"]
verifie((r["debut"], envois[0]["avant"], pris["depart"], pris["entree"], pris["temps"]) == (4, 0, plein["depart"] + 16, plein["entree"] + 16, plein["temps"] - 16), "pris en route")
verifie([p["p"] for p in pris["pistes"]] == [[[t - 16, v] for t, v in p["p"]] for p in plein["pistes"]], "les courbes suivent")
r = platine("essai", **paire, de=9999)
verifie(envois[0]["tr"]["temps"] == 4, "au plus la dernière mesure")
platine("essai", **paire, reglage=dict(comme="cut", duree=0.25, depart=tr["depart"], entree=tr["entree"]), de=0)
verifie((envois[0]["avant"], envois[0]["tr"]["temps"]) == (1, 1), "une transition d'un temps : un temps avant elle")
tb = transitions[bouclee - 1]
r = platine("essai", i=bouclee, a=tb["a"]["id"], b=tb["b"]["id"], de=6)
premiere = min(l["a"] for l in sc.compiler_un(tb, presets, bouclee)["loops"])
verifie(r["debut"] == min(6, premiere / 4) and min(l["a"] for l in envois[0]["tr"]["loops"]) == premiere - 4 * r["debut"], "jamais au-delà de la première loop")
sans_sync = next(i for i, t in enumerate(transitions, 1) if sc.fusion(t, presets)["sync"] is False)
t = transitions[sans_sync - 1]
platine("essai", i=sans_sync, a=t["a"]["id"], b=t["b"]["id"], de=-2)
verifie(abs(envois[0]["avant"] - 8 * t["a"]["bpm"] / t["b"]["bpm"]) < 1e-9, "sans calage : au tempo du sortant")
for retour in (None, ta["entree"] + 20):
    r = platine("essai", i=accordable, a=ta["a"]["id"], b=ta["b"]["id"], reglage=dict(accorde=dict(s=None, retour=retour, en=4)), retour=True)
    o = envois[0]
    ou = o["tr"]["ton"]["a"]
    verifie(o["tr"]["entree"] == ou and o["tr"]["temps"] == 2 and o["apres"] == 16 + 16 and o["tr"]["ton"]["fin"] is False and o["tr"]["loops"] == [], "retour seul")
    verifie(ou == ta["b"]["un"] + (ta["entree"] + 19) * 4 if retour else ou > ta["b"]["un"] + (ta["entree"] - 1) * 4, "à la bonne mesure")
r = platine("essai", i=accordable, a=ta["a"]["id"], b=ta["b"]["id"], reglage=dict(accorde=dict(s=None, retour=ta["entree"] + 20, en=0)), retour=True)
verifie(envois[0]["tr"]["entree"] == envois[0]["tr"]["ton"]["a"] - 1 and envois[0]["apres"] == 1 + 16, "retour d'un coup : un temps avant")
r = platine("essai", i=accordable, a=ta["a"]["id"], b=ta["b"]["id"], reglage=dict(accorde=dict(s=None, retour=ta["entree"] + 20.31, en=.25)), retour=True)
verifie(envois[0]["tr"]["ton"]["en"] == 1 and envois[0]["tr"]["entree"] == envois[0]["tr"]["ton"]["a"], "retour en un temps, posé entre deux temps")
verifie("pas accordé" in platine("essai", 400, i=accordable, a=ta["a"]["id"], b=ta["b"]["id"], reglage=dict(accorde=None), retour=True)["erreur"], "pas de retour sans accord")
platine("silence", casque=True)
verifie(envois == [{"c": "silence"}], "Stop de la page")
s.recevoir("quatre joue salle 0 1.0 16.0")
verifie("dans la salle" in platine("silence", 400, casque=True)["erreur"], "Stop de la page ne coupe pas un extrait en salle")
platine("silence")
s.recevoir("quatre repos - 0 0.0 0.0")

# Soirée commencée : la page ne peut plus écrire, main lâchée comprise.
code, r = requete("GET", "/api/set")
verifie(r["verrou"] is False and requete("GET", "/api/etat")[1]["verrou"] is False, "hors soirée")
with s.verrou_soiree:
    s.noter(verrou=True)
verifie(requete("GET", "/api/set")[1]["verrou"] is True and requete("GET", "/api/etat")[1]["verrou"] is True, "soirée : la page le voit")
for chemin, corps in (("/api/transition", paire | dict(depart=1)), ("/api/transition", paire | dict(valide=True)), ("/api/propose", paire), ("/api/propose", {}), ("/api/morceau", dict(id=paire["a"], un=1))):
    code, r = requete("POST", chemin, corps)
    verifie(code == 400 and "soirée" in r["erreur"] and not s.verrou.locked(), f"{chemin} refusé en soirée")
regle("regle", **paire, champs=dict(depart=tr["depart"] - 4))
verifie("Reprendre" in platine("garder", 400, **paire)["erreur"], "garder sans set suivi : refusé")
verifie(envois == [] and sc.SET.read_bytes() == octets, "rien d'écrit avant Valider")
remise()

# « Garder » : sur une copie de set.mix dans un dossier temporaire, avec le vrai sc.ecrire. Le vrai set.mix n'est jamais touché.
vrai_set, sc.SET = sc.SET, pathlib.Path(tempfile.mkdtemp()) / "set.mix"
sc.ecrire = ecrire_vrai
sc.SET.write_text(vrai_set.read_text())         # la 30 repart « non validée » dans la copie
liste, presets, transitions = sc.charger()
transitions[29]["valide"] = False
sc.ecrire(liste, transitions)
depart_du_set = sc.SET.read_text()


def garde(i, code=200, delai=20, **reglage):
    """Garder dans un fil à part : un interblocage fait échouer au lieu de pendre."""
    t = sc.charger()[2][i - 1]
    rendu = []
    envois.clear()
    fil = threading.Thread(target=lambda: rendu.append(requete("POST", "/api/platines", dict(action="garder", i=i, a=t["a"]["id"], b=t["b"]["id"], reglage=reglage))), daemon=True)
    fil.start()
    fil.join(delai)
    verifie(not fil.is_alive(), f"garder {i} : interblocage")
    c, r = rendu[0]
    assert c == code, (i, reglage, c, r)
    verifie(not s.verrou.locked() and not s.verrou_ordres.locked(), f"garder {i} : verrous relâchés")
    return r


def refuse(i, quoi, **reglage):
    avant, plan = sc.SET.read_text(), s.envoye
    r = garde(i, 400, **reglage)
    verifie(quoi in r["erreur"] and envois == [] and sc.SET.read_text() == avant and s.envoye is plan, f"garder {i} refusé ({quoi}) : {r}")


# Set à l'arrêt : écriture simple, rien envoyé.
t30 = transitions[29]
r = garde(30, depart=t30["depart"] - 1)
relue = sc.charger()[2][29]
verifie(relue["depart"] == t30["depart"] - 1 and relue["valide"] and envois == [] and not r["actif"], "à l'arrêt : écrit et validé")
verifie([x for n, x in enumerate(sc.charger()[2]) if n != 29] == [x for n, x in enumerate(transitions) if n != 29], "les autres ne bougent pas")
refuse(30, "Départ possible", depart=9999)

# Set qui tourne, sur le morceau 10, loin de la transition.
sc.SET.write_text(depart_du_set)
agir("demarre", morceau=1)
t10 = sc.charger()[2][9]
loin = lambda: s.recevoir("etat 10 attente 0.0 %s 120.00 0 1 0" % (t10["a"]["un"] + (t10["depart"] - 1) * 4))
loin()
plan_parti = s.envoye
a_l_envoi = []
sc.envoyer = lambda o: (a_l_envoi.append(s.verrou.locked()), envois.append(o))
r = garde(30, depart=t30["depart"] - 1)
verifie([o["c"] for o in envois] == ["lache", "plan", "reprise"], "set qui tourne : lâche, plan, reprise")
verifie(a_l_envoi[0] is False and not any(a_l_envoi), "envois hors de « verrou »")
nouveau = sc.charger()[2][29]
verifie(envois[1]["plan"][29] == sc.compiler_un(nouveau, presets, 30) and nouveau["depart"] == t30["depart"] - 1 and nouveau["valide"], "le nouveau plan part")
verifie(s.envoye is not None and s.envoye is not plan_parti and s.envoye == envois[1], "envoye : le nouveau plan, jamais None")
sc.envoyer = envois.append
s.recevoir("etat 10 attente 0.0 %s 120.00 1 1 0" % (t10["a"]["un"] + (t10["depart"] - 1) * 4))
garde(30, depart=t30["depart"])
verifie([o["c"] for o in envois] == ["lache", "plan", "reprise", "retiens"], "set retenu : retenu à nouveau")

# Les interdits : ceux de permis, puis les trois de plus.
loin()
refuse(9, "déjà passée", depart=sc.charger()[2][8]["depart"])
refuse(10, "45 s", depart=1)                                   # 10 est la transition du morceau en cours
s.recevoir("etat 10 attente %s %s 120.00 1 1 0" % ((t10["depart"] - 1) * 4 - 40, (t10["depart"] - 1) * 4))
refuse(10, "45 s", depart=t10["depart"])                       # même retenu : 40 temps, 20 s
loin()
t29, t31 = sc.charger()[2][28], sc.charger()[2][30]
refuse(30, "précédente", depart=s.arrivee(t29, presets) - 1)
refuse(30, "suivante", entree=t31["depart"] - 1, duree=4)     # courte, pour tenir avant la fin du morceau quel que soit le set
s.recevoir("etat 10 transition 1.0 64.0 120.00 0 1 0")
refuse(30, "transition ou chargement", depart=t30["depart"])
h = s.horloge
s.recevoir("platines 4")
s.recevoir("quatre joue salle 0 1.0 16.0")
refuse(30, "extrait joue dans la salle", depart=t30["depart"])
s.recevoir("quatre repos - 0 0.0 0.0")
s.recevoir("quatre-erreur la platine 3 sert deja")
verifie(s.etat_soiree()["platines"]["erreur"] == "la platine 3 sert deja", "refus visible")
s.horloge = lambda: h() + 16
verifie(s.etat_soiree()["platines"]["erreur"] is None, "refus oublié après 15 s")
s.horloge = h
loin()
s.recevoir("bonjour effet deck 1")
refuse(30, "ne répond pas", depart=t30["depart"])

# Au moindre échec après l'écriture, set.mix revient comme avant et rien ne part.
loin()
agir("reprise")
loin()
vraie_suite, fois = s.compiler_suite, []


def suite_qui_casse(transitions, presets, depuis=1):
    fois.append(sc.SET.read_text())
    if fois[-1] != fois[0]:                     # la relecture après écriture
        return [], [dict(i=3, texte="boum")]
    return vraie_suite(transitions, presets, depuis)


s.compiler_suite = suite_qui_casse
refuse(30, "le set ne tiendrait plus : 3 : boum", depart=t30["depart"] - 1)
verifie(fois[-1] != fois[0], "l'échec vient bien après l'écriture")
s.compiler_suite = vraie_suite
s.recevoir("etat 10 attente 0.0 %s 120.00 0 1 1" % (t10["a"]["un"] + (t10["depart"] - 1) * 4))
refuse(30, "boucle", depart=t30["depart"])
s.recevoir("etat 10 attente %s %s 120.00 0 1 0" % ((t10["depart"] - 1) * 4 - 20, (t10["depart"] - 1) * 4))
refuse(30, "trop proche", depart=t30["depart"])                # 10 s avant la prochaine transition
loin()

# Le 1 de la mesure : écrit avec la transition validée, il déplace aussi l'autre transition du morceau.
un = lambda m, de=1: dict(un={str(m["id"]): (m["un"] + de) % 4})
refuse(10, "joue déjà", **un(t10["a"]))
garde(10, **un(t10["a"], 0))                                   # revenu à sa place : il ne bouge pas
loin()
t11 = sc.charger()[2][10]
s.recevoir("etat 10 attente %s %s 120.00 0 1 0" % (t10["a"]["un"] + (t10["depart"] - 1) * 4 - 60, t10["a"]["un"] + (t10["depart"] - 1) * 4))
refuse(11, "trop proche", **un(t11["a"]))                      # 30 s : assez pour la 11, pas pour l'entrée de son sortant dans la 10
loin()
for i, m, voisine in ((30, t30["a"], 29), (30, t30["b"], 31), (10, t10["b"], 11)):
    loin()
    avant, ancien = sc.charger()[2], sc.SET.read_text()
    garde(i, **un(m))
    apres = sc.charger()[2]
    verifie([o["c"] for o in envois] == ["lache", "plan", "reprise"], f"1 déplacé dans la {i} : le plan repart")
    decale = lambda n, k: envois[1]["plan"][n - 1][k] - sc.compiler_un(avant[n - 1], presets, n)[k]
    saut = (m["un"] + 1) % 4 - m["un"]
    if m is not t30["a"]:
        verifie(decale(i, "entree") == saut and decale(voisine, "depart") == saut, f"{i} et {voisine} suivent le 1 de l'entrant")
    else:
        verifie(decale(i, "depart") == saut and decale(voisine, "entree") == saut, f"{voisine} et {i} suivent le 1 du sortant")
    verifie([n for n, (x, y) in enumerate(zip(avant, apres), 1) if x != y and n not in (i, voisine)] == [], "rien d'autre ne bouge")
    sc.SET.write_text(ancien)
loin()
code, r = requete("POST", "/api/transition", dict(i=30, a=t30["a"]["id"], b=t30["b"]["id"], depart=1))
verifie(code == 400 and "soirée" in r["erreur"], "pendant le set : seul Valider écrit")


def ecrire_a_moitie(liste, transitions):
    sc.SET.write_text("transition tronquée")
    raise OSError("disque plein")


sc.ecrire = ecrire_a_moitie
refuse(30, "disque plein", depart=t30["depart"] - 1)
sc.ecrire = ecrire_vrai
verifie(sc.charger()[2][29]["depart"] == t30["depart"], "set.mix intact après les échecs")
sc.SET, sc.ecrire = vrai_set, interdit
verifie(sc.SET.read_bytes() == octets, "le vrai set.mix n'a pas bougé")
remise()

# Un ajout demandé n'est jamais refusé à cause du moment : il est retenu, puis fini tout seul
vrais = dm_vrai, refaire_vrai, changer_vrai, sauver_vrai, enregistrer_vrai, position_vraie = (
    s.dm.DEMANDES, s.refaire, s.changer_plan, s.dm.sauver, s.dm.enregistrer, s.ou_on_en_est)
s.dm.DEMANDES = pathlib.Path(tempfile.mkdtemp())
places = []
vraie_liste = sc.playlist()
s.changer_plan = s.dm.sauver = lambda *a: None
s.dm.enregistrer = lambda d: 999999
s.refaire = lambda e, geste, defaire, un: places.append(geste.__closure__[[*geste.__code__.co_freevars].index("apres")].cell_contents)
position = dict(actif=True, perdu=False, age=1, courant=dict(n=5), phase="transition", dans=None, retenu=False, boucle=False)
s.ou_on_en_est = lambda: dict(position)


def neuve(idyt="AAAAAAAAAAA"):
    s.dm.garder(dict(id=idyt, titre="Morceau d'essai", artiste="Personne", fichier=f"/nulle/part/{idyt}.mp3", cree=1, un=0, ton="Am", g=dict(bpm=120, nettete=1)))
    return idyt


def carte(idyt="AAAAAAAAAAA"):
    return next(d for d in s.etat_demandes(vraie_liste) if d["id"] == idyt)


def insere(apres):
    s.agir_demande(dict(action="insere", id=neuve(), apres=apres))


insere("courant")
verifie(not places and carte()["attente"] == vraie_liste[5]["titre"], "pendant la transition 5 -> 6 : retenu, après le 6")
s.poser_attentes()
verifie(not places and carte()["attente"] == vraie_liste[5]["titre"], "toujours en transition : il attend, même place")
position.update(phase="attente", courant=dict(n=6), dans=120)
s.poser_attentes()
verifie(places == [6] and carte()["attente"] is None and carte()["erreur"] is None, "le 6 joue seul : ajouté après lui")
s.poser_attentes()
verifie(places == [6], "ajouté une seule fois")
position.update(dans=30)
insere("courant")
verifie(places == [6, 7], "prochaine transition dans 30 s : ajouté aussitôt après le suivant")
position.update(dans=10)
insere(vraie_liste[19]["id"])
verifie(len(places) == 2 and carte()["attente"] == vraie_liste[19]["titre"], "place lointaine : gardée telle quelle")
s.agir_demande(dict(action="annule", id="AAAAAAAAAAA"))
position.update(dans=120)
s.poser_attentes()
verifie(len(places) == 2 and carte()["attente"] is None, "annulé : rien ne s'ajoute")
insere(vraie_liste[1]["id"])
verifie(places[2:] == [6], "place déjà passée : après le morceau qui joue")
position.update(phase="transition")
insere("courant")
position.update(phase="attente")


def refaire_casse(*a):
    raise sc.Erreur("boum")


s.refaire = refaire_casse
s.poser_attentes()
verifie(carte()["attente"] is None and "boum" in carte()["erreur"], "un vrai échec se lit sur la carte")
s.travaux.clear()
s.dm.DEMANDES, s.refaire, s.changer_plan, s.dm.sauver, s.dm.enregistrer, s.ou_on_en_est = vrais

# Un doublon se reconnaît malgré les mentions d'édition ; un remix reste un autre morceau
m = vraie_liste[0]
verifie(s.deja_la(dict(artiste=m["artiste"], titre=m["titre"] + " (Official Video)", fichier="x"), vraie_liste) == 1, "doublon reconnu")
verifie(s.cle_morceau("Cabaret Nocturne", "NA - Cabaret Nocturne - Green Karma (Original Mix)") == s.cle_morceau("Cabaret Nocturne", "Green Karma"), "artiste répété dans le titre")
verifie(s.cle_morceau("X", "Titre - Autre Remix")[0] == "titre autre remix", "le reste du titre est gardé")
verifie(s.deja_la(dict(artiste=m["artiste"], titre=m["titre"] + " (Zorg Remix)", fichier="x"), vraie_liste) is None, "un remix n'est pas un doublon")

# Places proposées : une tonalité proche l'emporte sur un tempo plus juste, pas sur un tempo lointain
import chercher
def place(voisins, bpm=120.0, ton="Am"):
    l = [dict(id=i, titre=str(i), bpm=b, ton=t) for i, (b, t) in enumerate(voisins, 1)]
    return chercher.places(dict(bpm=bpm, ton=ton), l)[0]["n"]
verifie(place([(120, "Ebm"), (120, "Ebm"), (128, "Am"), (128, "Am")]) == 3, "tonalité proche à 7 % avant même tempo faux")
verifie(place([(120, "Ebm"), (120, "Ebm"), (140, "Am"), (140, "Am")]) == 1, "à 17 %, le tempo passe devant")
verifie(place([(100, "Am"), (100, "Am"), (60, "Am"), (60, "Am")]) == 3, "la moitié du tempo vaut le même tempo")
verifie(chercher.places(dict(bpm=120, ton="Am"), vraie_liste, 50)[0]["n"] >= 50, "jamais de place déjà passée")

# Retour de l'entrant à son BPM : la ligne « bpm retour M en N », ses refus, son écoute, et l'heure de la suite pendant qu'il dure.
# Sur une copie de set.mix sans aucun retour, dans un dossier temporaire.
s.attente = vraie_attente
remise()
sc.SET, sc.ecrire = pathlib.Path(tempfile.mkdtemp()) / "set.mix", ecrire_vrai
sc.SET.write_text("".join(l for l in vrai_set.read_text().splitlines(True) if not l.startswith("  bpm ")))
liste, presets, transitions = sc.charger()
sc.ecrire(liste, transitions)                    # avec l'en-tête du jour
sans_retour = sc.SET.read_text()
plan_sans = json.dumps(s.compiler_suite(transitions, presets)[0])
verifie('"bpm": {' not in plan_sans, "sans la ligne, le moteur ne reçoit rien de plus")


def tient(i, t):
    """Une transition calée, à un autre tempo, sans loop de l'entrant, avec 60 mesures libres avant la suivante."""
    return (s.tr_json(t, i, presets)["tempos"] and i < N and not any(l["d"] == "b" for l in sc.fusion(t, presets)["loops"])
            and transitions[i]["depart"] - s.arrivee(t, presets) > 60)


ici = next(i for i, t in enumerate(transitions, 1) if tient(i, t))
t, apres = transitions[ici - 1], transitions[ici]
paire = dict(i=ici, a=t["a"]["id"], b=t["b"]["id"])
fin, un, sien = s.arrivee(t, presets), t["b"]["un"], t["b"]["bpm"]


def pose(code=200, **c):
    """Écrit par la page, set à l'arrêt."""
    k, r = requete("POST", "/api/transition", paire | c)
    assert k == code, (c, k, r)
    return r


r = pose(bpm=dict(retour=fin - 3.75, en=8))
verifie(f"  bpm retour {fin - 3.75:g} en 8\n" in sc.SET.read_text() and r["bpm"] == dict(retour=fin - 3.75, en=8) == sc.charger()[2][ici - 1]["bpm"], "écrit et relu")
verifie(not r["erreur"] and r["effectif"]["bpm"] == dict(retour=fin - 3.75, en=8, fin=False) and r["tempos"]["vers"] == sien, "la page le voit")
plan = s.compiler_suite(sc.charger()[2], presets)[0]
de = plan[ici - 1]["bpm"]["de"]
verifie(plan[ici - 1]["bpm"] == dict(de=r["tempos"]["de"], a=un + (fin - 4.75) * 4, en=32, fin=False) and abs(de / t["a"]["bpm"] - round(de / t["a"]["bpm"], 1)) < 1e-9, "le plan, en temps")
verifie(json.dumps([dict(p) if p["i"] != ici else {k: v for k, v in p.items() if k != "bpm"} for p in plan]) == plan_sans, "rien d'autre ne change dans le plan")
verifie(abs(r["effectif"]["secondes"] - plan[ici - 1]["temps"] * 60 / de) < abs(plan[ici - 1]["temps"] * 60 * (1 / sien - 1 / de)), "durée réelle, entre les deux tempos")
r = pose(bpm=dict(retour=None, en=0))
verifie("  bpm retour fin en 0\n" in sc.SET.read_text() and r["effectif"]["bpm"] == dict(retour=fin, en=0, fin=True), "à la fin, d'un coup")
r = pose(bpm=dict(retour=fin, en=apres["depart"] - fin))
verifie(not r["erreur"], "fini pile au départ de la suivante")
r = pose(bpm=dict(retour=fin, en=apres["depart"] - fin + 0.25))
verifie("transition suivante" in r["erreur"] and "transition suivante" in s.compiler_suite(sc.charger()[2], presets)[1][0]["texte"], "fini après le départ de la suivante : refusé")
verifie(r["effectif"]["bpm"]["retour"] == fin, "refusé, mais la page le montre encore, pour le reprendre")
sans_suite = copy.deepcopy(transitions[-1]) | dict(sync=None, bpm=dict(retour=transitions[-1]["b"]["mesures"], en=2), comme="blend")
verifie("la fin de son fichier" in s.tr_json(sans_suite, N, presets)["erreur"], "ni après la fin du fichier")
pose(400, bpm=dict(retour=9999, en=0))
pose(400, bpm=dict(retour="x", en=0))
r = pose(bpm=None)
verifie(r["bpm"] is None and sc.SET.read_text() == sans_retour, "enlevé : set.mix comme avant")
decale = next(i for i, t in enumerate(transitions, 1) if sc.fusion(t, presets)["sync"] is False)
code, r = requete("POST", "/api/transition", dict(i=decale, bpm=dict(retour=None, en=0)))
verifie(code == 200 and not r["erreur"] and r["tempos"] is r["effectif"].get("bpm") is None and '"bpm": {' not in json.dumps(s.compiler_suite(sc.charger()[2], presets)[0]), "sans calage : il ne sert pas, la page le dit")
sc.SET.write_text(sans_retour)
r = regle("regle", **paire, reglage=dict(bpm=dict(retour=fin, en=2)), champs=dict(comme="cut"))
verifie(not r["erreur"] and r["tempos"] is None and regle("regle", **paire, reglage=r["reglage"], champs=dict(comme="blend"))["effectif"]["bpm"], "brouillon : passer par cut ne bloque pas la suite")

# Au casque, en brouillon : rien n'est écrit, le retour seul part au bon endroit et au bon tempo.
s.recevoir("platines 4")
for retour, en in ((fin + 8, 4), (fin + 8, 0), (None, 4)):
    platine("essai", **paire, reglage=dict(bpm=dict(retour=retour, en=en)), retour="bpm")
    o, ou = envois[0], un + ((retour or fin) - 1) * 4
    verifie((o["tr"]["entree"], o["tr"]["temps"], o["apres"], o["tr"]["sync"], o["tr"]["loops"]) == (ou - (0 if en else 1), 2, (0 if en else 1) + en * 4 + 16, True, []), "retour au BPM seul")
    verifie(o["tr"]["bpm"] == dict(de=de, a=ou, en=en * 4, fin=False), "au tempo du sortant avant lui")
verifie("pas de retour au BPM" in platine("essai", 400, **paire, reglage=dict(bpm=None), retour="bpm")["erreur"], "pas d'écoute sans retour")
if t["accorde"] is None and sc.demi_tons(t["a"], t["b"]):
    platine("essai", **paire, reglage=dict(accorde=dict(s=None, retour=None, en=2), bpm=dict(retour=fin + 8, en=4)), retour=True)
    verifie(envois[0]["tr"]["ton"]["a"] == un + (fin - 1) * 4 and envois[0]["tr"]["bpm"]["a"] == un + (fin + 7) * 4, "retour de tonalité seul : le BPM attend son heure")
r = regle("regle", **paire, champs=dict(bpm=dict(retour=fin + 8.31, en=16)))
verifie(r["reglage"]["bpm"] == dict(retour=fin + 8.31, en=16) and regle("regle", **paire, reglage=r["reglage"]) == r, "brouillon : aller et retour")
r = regle("regle", **paire, reglage=dict(bpm=dict(retour=fin, en=9999)))
verifie("transition suivante" in r["erreur"], "brouillon trop long : refusé")
verifie(sc.SET.read_text() == sans_retour, "rien d'écrit")
envois.clear()
verifie(requete("POST", "/api/joue", paire | dict(retour="bpm"))[0] == 400 and envois == [], "écoute hors soirée, sans retour")
pose(bpm=dict(retour=fin + 8, en=16))
code, r = requete("POST", "/api/joue", paire | dict(retour="bpm"))
verifie(code == 200 and envois[1] == dict(c="retour", i=0, quoi="bpm") and envois[0]["plan"][0]["bpm"]["en"] == 64, "écoute hors soirée")

# L'heure de la suite : comptée pas à pas, avec le tempo que le moteur tient.
def compte_a_la_main(de_, vers, r):
    x, sec, pas = de_, 0, 1 / 256
    while x < vers:
        fait = min(1, max(0, (x + pas / 2 - r["a"]) / r["en"])) if r["en"] else float(x + pas / 2 > r["a"])
        sec += pas * 60 / (r["de"] + (sien - r["de"]) * fait)
        x += pas
    return sec


for en in (0, 4, 16):
    remise()
    pose(bpm=dict(retour=fin + 8, en=en))
    r = s.lire_set()[1][ici - 1]["vite"]
    vers = un + (apres["depart"] - 1) * 4
    for x in (fin, fin + 4, fin + 9, fin + 40):
        x = un + (x - 1) * 4
        fait = min(1, max(0, (x - r["a"]) / r["en"])) if r["en"] else float(x > r["a"])
        tempo = r["de"] + (sien - r["de"]) * fait
        maintenant[0] += 100
        s.noter(actif=True, perdu=False)
        s.recevoir(f"etat {ici + 1} attente {x} {vers} {tempo:.2f} 0 1 0")
        e = get()
        voulu = compte_a_la_main(x, vers, r)
        verifie(abs(e["dans"] - voulu) < 0.15, f"dans : {e['dans']} au lieu de {voulu:.2f}, à {x} temps, retour en {en}")
        verifie(abs(e["restent"] - (vers - x)) < 0.01 and abs(e["bpm"] - tempo) < 0.01, "la position, sans passer par les secondes")
        maintenant[0] += 2
        verifie(abs(get()["restent"] - (vers - x - tempo / 30)) < 0.02, "elle avance au tempo réel")
    k = next(k for k, m in enumerate(s.intensite()["morceaux"]) if m["id"] == t["b"]["id"])
    voulu = compte_a_la_main(un + (t["entree"] - 1) * 4, vers, r)
    verifie(abs(s.intensite()["morceaux"][k]["duree"] - voulu) < 0.2, "durée du morceau dans la courbe de la soirée")
s.recevoir(f"etat {ici} transition 8.0 {plan[ici - 1]['temps']} {de:.2f} 0 1 0")
verifie(abs(get()["dans"] - (plan[ici - 1]["temps"] - 8) * 60 / de) < 0.15, "pendant la transition, au tempo du sortant")

# « Garder » pendant le set : le plan part avec le retour, et la transition d'après ne vient pas avant sa fin.
pose_soiree = lambda: s.recevoir(f"etat {ici} attente 0.0 {t['a']['un'] + (t['depart'] - 1) * 4} {t['a']['bpm']:.2f} 0 1 0") if ici == 1 else s.recevoir(
    f"etat 1 attente 0.0 {transitions[0]['a']['un'] + (transitions[0]['depart'] - 1) * 4} {transitions[0]['a']['bpm']:.2f} 0 1 0")
sc.SET.write_text(sans_retour)
remise()
agir("demarre", morceau=1)
pose_soiree()
garde(ici, bpm=dict(retour=fin + 8, en=16))
verifie([o["c"] for o in envois] == ["lache", "plan", "reprise"] and envois[1]["plan"][ici - 1]["bpm"] == dict(de=de, a=un + (fin + 7) * 4, en=64, fin=False), "gardé, et le nouveau plan part")
pose_soiree()
refuse(ici + 1, "précédente", depart=fin + 20)
refuse(ici, "transition suivante", bpm=dict(retour=fin, en=9999))

# Einstein mix : la ligne « rapport P/Q ». Illabye 80 -> Krack 112,8, que le calage d'octave fait partir à 80.
sc.SET.write_text(sans_retour)
remise()
transitions = sc.charger()[2]
k = next(i for i, t in enumerate(transitions, 1) if t["a"]["titre"].startswith("Illabye") and t["b"]["titre"] == "Krack")
paire3 = dict(i=k, a=transitions[k - 1]["a"]["id"], b=transitions[k - 1]["b"]["id"])
autres = [p for p in json.loads(plan_sans) if p["i"] != k]
eloignes = lambda r: any("Tempos éloignés" in x for x in r["alertes"])
einstein = lambda r: [x for x in r["alertes"] if x.startswith("Einstein mix")]


def mixe(code=200, **c):
    c_, r = requete("POST", "/api/transition", paire3 | c)
    assert c_ == code, (c, c_, r)
    return r


r = s.tr_json(transitions[k - 1], k, presets)
verifie([x["r"] for x in r["rapports"]] == ["4/3", "3/2"] and r["rapport"] is r["effectif"]["rapport"] is None and r["effectif"]["ratio"] == 1 and eloignes(r), "rapports proposés")
proche = next(i for i, t in enumerate(transitions, 1) if abs(sc.tempo_cale(t["a"], t["b"]) / t["b"]["bpm"] - 1) < 0.02)
verifie(s.tr_json(transitions[proche - 1], proche, presets)["rapports"] == [], "calé à moins de 8 % : aucun")
r = mixe(rapport="4/3")
verifie("\n  rapport 4/3\n" in sc.SET.read_text() and r["rapport"] == "4/3" and r["effectif"]["rapport"] == [4, 3] and r["effectif"]["ratio"] == 0.75, "posé, écrit et relu")
verifie(round(r["tempos"]["de"], 2) == 106.67 and not r["erreur"] and not eloignes(r) and not einstein(r), "le tempo de départ, sans alerte")
plan = s.compiler_suite(sc.charger()[2], presets)[0]
verifie(next(p for p in plan if p["i"] == k)["rapport"] == [4, 3] and [p for p in json.loads(json.dumps(plan)) if p["i"] != k] == autres, "les autres plans ne bougent pas")
p3 = next(p for p in plan if p["i"] == k)
verifie(s.depuis_le_repere(p3, 4)[0]["depart"] == p3["depart"] + 16 * 0.75 and s.depuis_le_repere(p3, -2)[1] == 8 * 0.75, "depuis le repère : le sortant à 3/4")
r = mixe(bpm=dict(retour=None, en=0))
verifie("\n  rapport 4/3\n  bpm retour fin en 0\n" in sc.SET.read_text() and r["effectif"]["bpm"]["fin"], "avec un retour au BPM")
verifie(round(next(p for p in s.compiler_suite(sc.charger()[2], presets)[0] if p["i"] == k)["bpm"]["de"], 2) == 106.67, "le retour part de 106,67")
r = mixe(rapport=None, bpm=None)
verifie(r["rapport"] is None and sc.SET.read_text() == sans_retour, "enlevé : set.mix comme avant")
r = mixe(rapport="3/4", duree=16)
verifie(len(einstein(r)) == 1 and "toutes les 3 mesures" in einstein(r)[0] and "(4 du sortant)" in einstein(r)[0] and "multiple de 3" in einstein(r)[0], "3/4 sur 16 mesures : alerte de durée")
verifie(eloignes(r), "à 3/4, Krack reste loin de son BPM")
verifie(not einstein(mixe(duree=24)), "24 mesures : multiple de 3")
sc.SET.write_text(sans_retour)
for faux in ("3/5", "1/2", "8/6", 1.5, ""):
    verifie("rapport de tempo inconnu" in mixe(400, rapport=faux)["erreur"] and sc.SET.read_text() == sans_retour, f"rapport {faux!r} refusé, rien d'écrit")
code, r = requete("POST", "/api/transition", dict(i=decale, rapport="4/3"))
verifie(code == 200 and r["rapport"] == "4/3" and r["rapports"] == [] and r["effectif"]["rapport"] is None, "sans calage : gardé, sans effet")
verifie('"rapport": ' not in json.dumps([p for p in s.compiler_suite(sc.charger()[2], presets)[0] if p["i"] == decale]), "sans calage : le moteur n'en reçoit rien")
sc.SET.write_text(sans_retour)

r = regle("regle", **paire3, champs=dict(rapport="4/3"))
verifie(r["reglage"]["rapport"] == "4/3" and regle("regle", **paire3, reglage=r["reglage"]) == r, "brouillon : il garde le rapport")
verifie(regle("regle", **paire3, reglage=r["reglage"], champs=dict(rapport=None))["reglage"]["rapport"] is None, "brouillon : enlevé")
regle("regle", 400, **paire3, champs=dict(rapport="3/5"))
s.recevoir("platines 4")
platine("essai", **paire3)
for plus in (dict(), dict(de=4), dict(retour="bpm")):
    r = platine("essai", 400, **paire3, reglage=dict(rapport="4/3", bpm=dict(retour=None, en=0)), **plus)
    verifie("pas encore avec un rapport de tempo" in r["erreur"], "pas de répétition sur 3 et 4")
verifie(sc.SET.read_text() == sans_retour, "rien d'écrit")

sc.SET, sc.ecrire = vrai_set, interdit
verifie(sc.SET.read_bytes() == octets, "le vrai set.mix n'a pas bougé")


# Teaser : la page n'en règle que le volume, 0 le retire du plan sans l'oublier ; le gain tenu suit.
sc.SET, sc.ecrire = pathlib.Path(tempfile.mkdtemp()) / "set.mix", ecrire_vrai
original_teaser = vrai_set.read_text()
sc.SET.write_text(original_teaser)
n36 = next(i for i, t in enumerate(sc.charger()[2], 1) if t.get("teaser"))
mis = lambda **c: requete("POST", "/api/transition", dict(i=n36, **c))
def au_plan():
    return next(p for p in s.compiler_suite(sc.charger()[2], sc.charger()[1])[0] if p["i"] == n36)
code, r = mis(teaser=dict(volume=80))
verifie(code == 200 and r["teaser"]["volume"] == 80 and r["teaser"]["non"] is None and r["teaser"]["titre"], "teaser : la page le voit")
verifie("teaser fausse-piste-hey-boy 80\n" in sc.SET.read_text() and au_plan()["teaser"]["vol"] == 80, "teaser : 80 % écrit et envoyé")
verifie("gain 7 tenu 14.5" in sc.SET.read_text(), "gain tenu : gardé")
code, r = mis(teaser=dict(volume=0))
verifie(code == 200 and r["teaser"]["volume"] == 0 and not au_plan().get("teaser"), "teaser à 0 : la transition se joue sans, la page peut le remettre")
code, r = mis(teaser=dict(volume=100))
verifie(sc.SET.read_text() == original_teaser, "teaser remis : set.mix comme avant")
tr36 = sc.charger()[2][n36 - 1]
verifie(s.reglage_de(tr36)["teaser"] == tr36["teaser"] and s.reglage_de(tr36)["tenu"] == 14.5, "brouillon : teaser et gain tenu gardés")
print(f"OK {n_verifs} vérifications")
