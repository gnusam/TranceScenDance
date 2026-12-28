#!/usr/bin/env python3
"""Serveur de la soirée à blanc : rien n'est envoyé à Mixxx, aucun port ouvert, set.mix n'est pas écrit.

Lancer : python3 setcode/essais/test_soiree.py
"""
import copy, io, json, pathlib, subprocess, sys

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
    envois.clear()
    s.envoye = None


liste, presets, transitions = sc.charger()
N = len(transitions)
titre = lambda m, n: dict(n=n, titre=m["titre"], artiste=m["artiste"])

# Au repos
e = get()
verifie(set(e) == {"actif", "perdu", "verrou", "phase", "transition", "courant", "suivant", "preset", "dans", "retenu", "pret", "boucle",
                   "erreur", "age", "morceaux", "non_valides", "erreurs"}, "champs de /api/soiree")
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

print(f"OK {n_verifs} vérifications")
