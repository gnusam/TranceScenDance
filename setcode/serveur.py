#!/usr/bin/env python3
"""Page de réglage du set : sert page.html, écrit set.mix et lance l'écoute dans Mixxx.
Le soir même, sert aussi soiree.html : le set entier, piloté du téléphone.

Lancer : systemd-run --user --unit=setcode --collect -p Restart=always -p RestartSec=2 python3 setcode/serveur.py
"""
import copy, json, math, os, pathlib, re, signal, sqlite3, subprocess, sys, threading, time, traceback, unicodedata, urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import chercher
import demande as dm
import niveaux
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
A_RECHARGER = "La soirée a commencé : les réglages passent maintenant par le casque. Recommence, ou recharge la page."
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


def platines_neuves():
    return dict(n=2, etat="repos", genre="-", i=0, t=0.0, temps=0.0, battu=None, erreur=None, refus=0)


# Les platines 3 et 4 (essai au casque, extrait) : leur état à part de celui du set, sous le même verrou_soiree.
platines = platines_neuves()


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
    if genre in ("platines", "quatre", "quatre-erreur"):    # les platines 3 et 4 : ni dans le suivi, ni dans l'état du set
        with verrou_soiree:
            if genre == "platines":
                platines["n"] = int(mots[1])
            elif genre == "quatre":
                phase, sorte, i, t, temps = mots[1:]
                platines.update(etat=phase, genre=sorte, i=int(i), t=float(t), temps=float(temps), battu=horloge())
            else:
                platines.update(erreur=texte.partition(" ")[2], refus=horloge())
        return
    if genre != "etat":      # un battement toutes les 2 s chasserait tout le reste du suivi
        suivi.append({"n": max(suivi[-1]["n"] + 1 if suivi else 0, int(time.time())), "t": time.time(), "texte": texte})
        del suivi[:-60]
    with verrou_soiree:
        if genre == "bonjour":          # script rechargé ou Mixxx relancé : il repart en 2 platines
            platines.update(platines_neuves())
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
        elif genre == "pret" or (genre == "saut" and (soiree["erreur"] or "").startswith("REFUS")):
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


def mesurer_niveaux():
    """Mesure en tâche de fond les morceaux qui ne le sont pas encore (niveaux.py), un par un, jamais pendant une soirée.
    Tant qu'un morceau n'est pas mesuré, ses transitions se jouent sans gain ajouté."""
    essais = {}
    while True:
        faits = 0
        try:
            for m in sc.playlist():
                if soiree["verrou"]:
                    break
                if essais.get(m["chemin"], 0) < 3 and niveaux.a_mesurer(m):
                    try:
                        niveaux.mesurer(m)
                        faits += 1
                    except Exception as e:      # un morceau qui échoue ne prive pas les suivants
                        essais[m["chemin"]] = essais.get(m["chemin"], 0) + 1
                        print(f"niveau de {m['cle']} : {e!r}", flush=True)
        except Exception:       # la playlist illisible un instant : au prochain tour
            traceback.print_exc()
        if faits:
            vu["version"] += 1          # la page recharge les gains calculés
        time.sleep(60)


def pistes_json(pistes):
    return [dict(k=k, d=d, p=p) for (k, d), p in pistes.items()]


def attente(de, vers, bpm, venu=None):
    """Secondes que le morceau qui joue met de « de » à « vers » (en temps), à partir du tempo bpm. venu : la transition qui l'a
    fait entrer ; tant qu'il n'a pas retrouvé son BPM, son tempo change en route."""
    r, sien = (venu or {}).get("vite"), venu["b"]["bpm"] if venu else bpm
    if not r or abs(sien - bpm) < 0.01 or vers <= r["a"] or de > r["a"] + r["en"]:
        return (vers - de) * 60 / bpm
    debut, fin = max(de, r["a"]), r["a"] + r["en"]
    bout, montee = min(vers, fin), 0
    if bout > debut:                # le tempo change en ligne droite d'un temps à l'autre
        la = bpm + (sien - bpm) * (bout - debut) / (fin - debut)
        montee = (bout - debut) * math.log(la / bpm) / (la - bpm)
    return 60 * ((debut - de) / bpm + montee + max(0, vers - fin) / sien)


def temps_de(m, mesure):
    return m["un"] + (mesure - 1) * 4


def tr_json(tr, i, presets, suivante=None):
    out = dict(i=i, a=tr["a"]["id"], b=tr["b"]["id"], comme=tr["comme"], depart=tr["depart"], entree=tr["entree"], duree=tr["duree"],
               valide=tr["valide"], accord=sc.proches(tr["a"]["ton"], tr["b"]["ton"]), pistes=pistes_json(tr["pistes"]), loops=tr["loops"], tempo=tr["tempo"], effectif=None, erreur=None, alertes=[], accorde=tr["accorde"]["en"] if tr["accorde"] else None, accord_ton=tr["accorde"], ton=None,
               gain=tr["gain"], monte=None, bpm=tr["bpm"], tempos=None, rapport="{}/{}".format(*tr["rapport"]) if tr.get("rapport") else None, rapports=[], teaser=None)
    dt, cb = sc.demi_tons(tr["a"], tr["b"]), sc.camelot(tr["b"]["ton"])
    if dt:      # ce que « accorder » ferait : l'entrant transposé de dt demi-tons, de sa tonalité vers une voisine du sortant
        out["ton"] = dict(demi_tons=dt, de=f"{cb[0]}{cb[1]}", vers=f"{(cb[0] - 1 + 7 * dt) % 12 + 1}{cb[1]}", options=sc.accords(tr["a"], tr["b"]), drops=[], bascule=None, fin=None)
    try:
        f = sc.fusion(tr, presets)
        de = sc.tempo_cale(tr["a"], tr["b"], f["rapport"])
        # Proposés quand le calage ordinaire change le tempo de l'entrant de plus de 8 %, et tant qu'une ligne est là, pour la changer.
        if f["sync"] is not False and (tr.get("rapport") or abs(sc.tempo_cale(tr["a"], tr["b"]) / tr["b"]["bpm"] - 1) > 0.08):
            out["rapports"] = sc.rapports_possibles(tr["a"], tr["b"])
        if f["sync"] is not False and abs(de - tr["b"]["bpm"]) > 0.05:      # l'entrant part de « de » BPM : ce que « bpm retour » règle
            out["tempos"] = dict(de=de, vers=tr["b"]["bpm"])
        if out["ton"] or out["tempos"]:      # repères proposés pour le retour, en mesures de l'entrant
            bas = f["pistes"].get(("basses", "b"))
            haut = max(p[1] for p in bas) if bas else 0
            reperes = dict(drops=sc.drops(tr, f["duree"]), fin=tr["entree"] + sc.parcours(f, "b")[0],
                           bascule=tr["entree"] + sc.parcours(dict(duree=next(p[0] for p in bas if p[1] == haut), loops=f["loops"]), "b")[0] if bas and haut > bas[0][1] else None)
            for quoi in ("ton", "tempos"):
                if out[quoi]:
                    out[quoi].update(reperes)
        if out["ton"]:
            if tr["accorde"] and not f["ton"]:
                out["alertes"].append(f"Le retour de tonalité (mesure {tr['accorde']['retour']:g} de l'entrant) tombe avant son entrée (mesure {tr['entree']:g}) : l'entrant n'est pas transposé.")
        # ratio : mesures du sortant parcourues par mesure de la transition (1 quand les deux sont calés).
        out["effectif"] = dict(duree=f["duree"], pistes=pistes_json(f["pistes"]), loops=f["loops"], tempo=f["tempo"], ton=f["ton"], sync=f["sync"] is not False,
                               ratio=sc.ratio_sortant(tr["a"], tr["b"], f["sync"], f["rapport"]), rapport=list(f["rapport"]) if f["rapport"] else None)
        if f["bpm"] and out["tempos"]:      # montré même refusé plus bas, pour le reprendre
            out["effectif"]["bpm"] = f["bpm"]
        if tr.get("teaser"):
            x, non = sc.teaser_de(tr, f)
            out["teaser"] = dict(tr["teaser"], titre=x["titre"] if x else tr["teaser"]["nom"], non=non)
        g = sc.gain_ou_rien(tr, f)      # dB ajoutés à l'entrant : calculés, joués, le plafond du calcul, celui de la main ; fin : la mesure de l'entrant où il n'en reste rien
        if g:
            out["monte"] = dict(calcule=g["calcule"], joue=g["joue"], prudent=g["prudent"], maxi=g["maxi"], fin=g["points"][-1][0] if g["points"] else None)
        if f["rapport"]:
            p, q = f["rapport"]
            if abs(f["duree"] / p - round(f["duree"] / p)) > 1e-6:
                out["alertes"].append(f"Einstein mix {p}/{q} : les 1 se retrouvent toutes les {p} mesures de l'entrant ({q} du sortant). Durée conseillée : un multiple de {p}.")
        r = tr["b"]["bpm"] / de if f["rapport"] else sc.rapport(tr["a"], tr["b"])
        if abs(r - 1) > 0.08 and f["sync"] is not False and not (tr["tempo"] or tr["bpm"] or (tr["comme"] and presets[tr["comme"]]["tempo"])):
            fr = lambda x: f"{x:.1f}".replace(".", ",")
            out["alertes"].append(f"Tempos éloignés ({fr(tr['a']['bpm'])} -> {fr(tr['b']['bpm'])} BPM) : calé sur le sortant, l'entrant serait "
                                  f"{'accéléré' if r < 1 else 'ralenti'} de {abs(1 / r - 1) * 100:.0f} %. Préférer fade, cut ou loop-cut.")
        plan = sc.compiler_un(tr, presets, i, suivante)
        if f["bpm"]:            # la durée réelle : l'entrant ne joue pas encore à son BPM
            e, r = plan["entree"], plan["bpm"]
            out["effectif"]["secondes"] = attente(e, e + plan["temps"], r["de"], tr | dict(vite=r))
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
                transitions=[tr_json(tr, i, presets, sc.prochaine(transitions, i)) for i, tr in enumerate(transitions, 1)])


def lire_transition(i):
    """Une transition pour le panneau d'essai du téléphone, avec les noms des presets et ses deux morceaux."""
    with verrou:
        liste, presets, transitions = sc.charger()
    if not 1 <= i <= len(transitions):
        raise sc.Erreur(f"pas de transition {i}")
    tr = transitions[i - 1]
    court = lambda m: dict(id=m["id"], titre=m["titre"], bpm=round(m["bpm"], 2), un=m["un"], mesures=m["mesures"])
    return tr_json(tr, i, presets, sc.prochaine(transitions, i)) | dict(presets={n: dict(description=p["description"]) for n, p in presets.items()},
                                          morceaux=dict(a=court(tr["a"]), b=court(tr["b"])))


def compiler_suite(transitions, presets, depuis=1):
    """Le plan des transitions à partir de « depuis », et celles qui ne compilent pas."""
    plan, erreurs = [], []
    for i, tr in enumerate(transitions[depuis - 1:], depuis):
        try:
            plan.append(sc.compiler_un(tr, presets, i, sc.prochaine(transitions, i)))
        except sc.Erreur as e:
            erreurs.append(dict(i=i, texte=str(e)))
    return plan, erreurs


def lire_set():
    """Le set du disque pour l'écran de la soirée ; illisible un instant (édité à la main), le dernier lu sert encore."""
    global lu
    try:
        with verrou:
            liste, presets, transitions = sc.charger()
        plan, erreurs = compiler_suite(transitions, presets)
        for p in plan:
            transitions[p["i"] - 1]["vite"] = p.get("bpm")      # le retour au BPM, en temps : voir « attente »
        lu = liste, transitions, erreurs
    except (sc.Erreur, OSError, ValueError, sqlite3.Error):
        if not lu:
            raise
    return lu


def intensite():
    """La courbe de la soirée : par morceau, sa durée jouée (s) et son énergie de 0 à 100. Le tempo pèse pour une part ;
    le reste vient du niveau d'origine du master (le ReplayGain l'égalise à l'écoute) et de la densité
    des basses et des aigus, sur la partie jouée."""
    liste, transitions, _ = lire_set()
    out = []
    for k, m in enumerate(liste):
        de = transitions[k - 1]["entree"] if k else 1
        a = max(de + 1, transitions[k]["depart"] if k < len(transitions) else m["mesures"])
        tempo = m["bpm"] * 2 if m["bpm"] < 70 else m["bpm"]
        fort = niveaux.niveau(m, de, a)
        fort = 0.5 if fort is None else (fort - m["rg"] + 18) / 12           # -18 LUFS : calme, -6 : master très poussé
        joue = [x for c in ("basses", "aigus") for x in ((m["g"] or {}).get(c) or [])[max(0, int(de) - 1):int(a)]]
        dense = (sum(joue) / len(joue) - 0.4) / 0.5 if joue else 0.5
        borne = lambda x: min(1, max(0, x))
        r = k and transitions[k - 1].get("vite")
        duree = attente(temps_de(m, de), temps_de(m, a), r["de"], transitions[k - 1]) if r else (a - de) * 240 / m["bpm"]
        out.append(dict(id=m["id"], duree=round(duree, 1),
                        e=round(55 * borne((tempo - 100) / 95) + 25 * borne(fort) + 20 * borne(dense))))
    return dict(morceaux=out)


def etat_soiree():
    liste, transitions, erreurs = lire_set()
    morceaux = [dict(n=n, id=m["id"], titre=m["titre"], artiste=m["artiste"]) for n, m in enumerate(liste, 1)]
    rang = {m["id"]: x for m, x in zip(liste, morceaux)}
    with verrou_soiree:
        s, p = dict(soiree), dict(platines)
    battu = p.pop("battu")
    if horloge() - p.pop("refus") > 15:       # un refus se lit sur le moment ; il ne reste pas à l'écran toute la soirée
        p["erreur"] = None
    p["age"] = None if battu is None else round(horloge() - battu, 1)
    n, phase = s["transition"], s["phase"]
    tr = transitions[n - 1] if n and 1 <= n <= len(transitions) else None
    courant = suivant = None
    if tr:      # après la dernière transition, c'est son entrant qui joue et rien ne suit
        courant, suivant = (rang[tr["b"]["id"]], None) if phase == "fin" else (rang[tr["a"]["id"]], rang[tr["b"]["id"]])
    age = None if s["battu"] is None else horloge() - s["battu"]
    dans = restent = None       # avant la prochaine étape : en secondes, et en temps du morceau
    if phase in ("attente", "transition") and s["bpm"] > 0 and not s["perdu"]:
        # Pendant une transition, t compte ses temps depuis son départ, et c'est l'entrant qui donne le tempo.
        venu = tr if phase == "transition" else transitions[n - 2] if tr and n > 1 else None
        debut = temps_de(tr["b"], tr["entree"]) if tr and phase == "transition" else 0
        dans = round(max(0, attente(debut + s["t"], debut + s["depart"], s["bpm"], venu) - age), 1)
        restent = round(max(0, s["depart"] - s["t"] - age * s["bpm"] / 60), 2)
    return dict(actif=s["actif"], perdu=s["perdu"], verrou=s["verrou"], phase=phase, transition=n, courant=courant, suivant=suivant,
                preset=tr["comme"] if tr and phase != "fin" else None, dans=dans, restent=restent, bpm=s["bpm"], retenu=s["retenu"], pret=s["pret"], boucle=s["boucle"],
                erreur=s["erreur"], age=None if age is None else round(age, 1), morceaux=morceaux,
                non_valides=[i for i, t in enumerate(transitions, 1) if not t["valide"]], erreurs=erreurs,
                demandes=etat_demandes(liste, premiere_place(s["actif"], courant, phase)), platines=p, reglage=True)      # reglage : la page « / » sait régler au casque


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


AVANT_TRANSITION = 8      # temps gardés entre l'arrivée d'un saut et la transition (Setcode.js applique la même limite)


def sauter(c):
    """Avance dans le morceau en cours. « i » : la transition que l'écran montrait ; « vers » : le temps visé dans le morceau."""
    i, vers = int(c["i"]), nombre(c["vers"], 0)
    with verrou_soiree:
        s = dict(soiree)
    if not s["actif"] or s["perdu"] or s["phase"] != "attente" or s["transition"] != i:
        raise sc.Erreur("Trop tard : ce morceau est déjà en train de passer au suivant")
    if s["boucle"]:
        raise sc.Erreur("Ce morceau tourne en boucle : touche « Relâcher » d'abord")
    ici = s["t"] + (horloge() - s["battu"]) * s["bpm"] / 60
    if not vers <= s["depart"] - AVANT_TRANSITION + 0.01:
        raise sc.Erreur("Trop près de la transition")
    if not vers >= ici + 2:
        raise sc.Erreur("Le morceau a déjà dépassé cet endroit")
    sc.envoyer({"c": "saute", "i": i, "vers": round(vers, 2)})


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
        elif action == "saute":
            sauter(c)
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


# Les demandes : un morceau YouTube ajouté au set, même en pleine soirée. Le fichier SANS_DEMANDES, s'il existe, coupe la fonction.
SANS_DEMANDES = sc.ICI / ".demandes-off"
travaux = {}                        # id -> ce qui se prépare en tâche de fond, ou l'erreur


def premiere_place(actif, courant, phase):
    """Première position après laquelle un ajout est encore possible."""
    return courant["n"] + (phase not in ("attente", "fin")) if actif and courant else 1


def etat_demandes(liste, depuis=1):
    """Les demandes pour le téléphone ; None quand la fonction est coupée."""
    if SANS_DEMANDES.exists():
        return None
    rang = {m["chemin"]: n for n, m in enumerate(liste, 1)}
    titres = {m["id"]: m["titre"] for m in liste}
    out = [dict(id=i, erreur=t["erreur"], occupe=not t["erreur"], neuf=True, titre=t.get("titre"), artiste=t.get("artiste")) for i, t in list(travaux.items()) if not (dm.DEMANDES / f"{i}.json").exists()]
    for d in dm.toutes():
        t = travaux.get(d["id"]) or {}
        out.append(dict(id=d["id"], titre=d["titre"], artiste=d["artiste"], bpm=round(d["g"]["bpm"], 1), ton=d["ton"], un=d["un"], flou=d["g"]["nettete"] < 0.3,
                        n=rang.get(d["fichier"]), mixxx="tid" in d,
                        places=chercher.places(dict(bpm=d["g"]["bpm"], ton=d["ton"]), liste, depuis) if d["fichier"] not in rang and "attente" not in d else [],
                        attente=titres.get(d["attente"], "le morceau en cours") if "attente" in d else None, erreur=t.get("erreur"), occupe=bool(t) and not t["erreur"]))
    return out


def cle_morceau(artiste, titre):
    """Titre sans les mentions d'édition (un remix reste un autre morceau) et mots de l'artiste, pour reconnaître un doublon."""
    def mots(t):
        t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()
        t = re.sub(r"[(\[](?![^)\]]*(?:remix|mix\)|bootleg|rework))[^)\]]*[)\]]|\s-\s.*(?:remaster|radio edit|original).*|\b(?:feat|ft)\b.*", " ", t)
        return re.findall(r"[a-z0-9]+", t)
    qui, bouts = set(mots(artiste)), re.split(r"\s+-\s+", titre or "")
    while len(bouts) > 1 and set(mots(bouts[0])) <= qui | {"na"}:      # « Artiste - Titre » dans le champ titre
        bouts.pop(0)
    return " ".join(mots(re.sub(r"[(\[]original mix[)\]]", " ", " - ".join(bouts), flags=re.I))), qui - {"the", "and"}


def deja_la(d, liste, cles=None):
    """Le numéro du morceau de la tracklist identique à la demande, ou None."""
    titre, artiste = cle_morceau(d["artiste"], d["titre"])
    for n, (m, (t, a)) in enumerate(zip(liste, cles or [cle_morceau(m["artiste"], m["titre"]) for m in liste]), 1):
        if m["chemin"] != d["fichier"] and titre and t == titre and artiste & a:
            return n


def resultats(texte):
    """La recherche pour le téléphone : ce qui est déjà dans le set le dit, le reste arrive avec ses meilleures places quand le BPM est connu."""
    liste, transitions, _ = lire_set()
    cles = [cle_morceau(m["artiste"], m["titre"]) for m in liste]
    rang = {m["chemin"]: n for n, m in enumerate(liste, 1)}
    rang |= {d["id"]: rang[d["fichier"]] for d in dm.toutes() if d["fichier"] in rang}      # ajouté par copie : son nom a pu changer
    with verrou_soiree:
        actif, i, phase = soiree["actif"], soiree["transition"], soiree["phase"]
    depuis = premiere_place(actif, dict(n=i + (phase == "fin")) if i else None, phase)
    out = []
    for e in chercher.chercher(texte):
        n = rang.get(e["chemin"]) or rang.get(e["id"]) or deja_la(dict(e, fichier=e["chemin"]), liste, cles)
        ton = dm.AUTRES.get(e["ton"], e["ton"]) or ""
        out.append(dict(id=e["id"], ou=e["ou"], artiste=e["artiste"], titre=e["titre"], bpm=e["bpm"] and round(e["bpm"], 1), ton=ton, n=n,
                        long=(e["duree"] or 0) > 900, places=chercher.places(dict(bpm=e["bpm"], ton=ton), liste, depuis) if e["bpm"] and not n else []))
    return dict(q=texte, pret=bool(chercher.index), morceaux=out)


def ajouter_trouve(c):
    """Un résultat de la recherche : préparé en tâche de fond, puis ajouté à la place choisie (« apres »), ou en attente d'une place."""
    e = chercher.trouver(str(c["id"]))
    if not e or e["ou"] != "distant" and not os.path.isfile(e["chemin"]):
        raise sc.Erreur("ce fichier n'est plus là : refais la recherche")
    if (e["duree"] or 0) > 900:
        raise sc.Erreur("plus de 15 minutes : trop long pour le set")
    with verrou_ordres:
        liste = sc.playlist()
        d = next((d for d in dm.toutes() if d["id"] == e["id"] or d["fichier"] == e["chemin"]), None)
        n = next((n for n, m in enumerate(liste, 1) if m["chemin"] in (e["chemin"], d and d["fichier"])), None) or deja_la(dict(e, fichier=e["chemin"]), liste)
        if n:
            raise sc.Erreur(f"il est déjà là : n° {n}")
        apres = c.get("apres")
        if apres == "courant":
            courant = ou_on_en_est()["courant"]
            if not courant:
                raise sc.Erreur("aucun morceau en cours : choisir la place")
            apres = courant["id"]
        elif apres is not None and not any(m["id"] == apres for m in liste):
            raise sc.Erreur("cette place n'existe plus")
        if d:                           # déjà préparé : il ne manque que la place
            if travaux.get(d["id"], {}).get("erreur", "") is None:
                raise sc.Erreur("ce morceau est encore en préparation")
            travaux.pop(d["id"], None)
            if apres is not None:
                d["attente"] = apres
                dm.garder(d)
            return
    e = {k: v for k, v in e.items() if k not in ("nom", "foin")}
    # Sans grille, ou avec un nom que set.mix ne sait pas relire, le morceau de Mixxx est copié et analysé comme un fichier du PC.
    if e.get("tid") and not (e["bpm"] and e["t0"] is not None and e["ton"] and all(dm.propre(e[k]) == e[k] for k in ("artiste", "titre"))):
        del e["tid"]
        e["ou"] = "Mixxx sans grille"
    travailler(e["id"], "fichier", json.dumps(e), titre=e["titre"], artiste=e["artiste"], apres=apres)


def travailler(idyt, *args, apres=None, **nom):
    """Lance demande.py en tâche de fond, en priorité basse et sur un seul coeur : Mixxx joue peut-être."""
    if travaux.get(idyt, {}).get("erreur", "") is None:
        raise sc.Erreur("ce morceau est déjà en préparation")
    travaux[idyt] = dict(nom, erreur=None)

    def tache():
        try:
            p = subprocess.run(["nice", "-n", "19", "uv", "run", "-q", "--script", str(sc.ICI / "demande.py"), *args], capture_output=True, text=True, timeout=300,
                               env=os.environ | dict(OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1"))
            if p.returncode:
                travaux[idyt] = dict(nom, erreur=(p.stderr.strip().splitlines() or ["échec sans message"])[-1][:300])
            else:
                if args[0] != "tempo":
                    d = dm.lire(idyt)
                    n = deja_la(d, sc.charger()[0])
                    if n:
                        (dm.DEMANDES / f"{idyt}.json").unlink()
                        if "tid" not in d and pathlib.Path(d["fichier"]).parent == dm.DEMANDES:      # jamais un fichier qui n'est pas à nous
                            pathlib.Path(d["fichier"]).unlink(missing_ok=True)
                        travaux[idyt] = dict(erreur=f"il est déjà là : n° {n}, {d['artiste']} - {d['titre']}")
                        return
                    if apres is not None:
                        d["attente"] = apres
                        dm.garder(d)
                travaux.pop(idyt, None)
        except Exception as e:
            travaux[idyt] = dict(nom, erreur=f"préparation impossible : {e}"[:300])
    threading.Thread(target=tache, daemon=True).start()


def permis(e, apres, quoi="place"):
    """Refuse de changer le set après la position « apres » quand le moment ne s'y prête pas. quoi : une place, ou une transition réglée."""
    if not e["actif"]:
        return
    if e["perdu"] or e["age"] is None or e["age"] > 10 or not e["courant"]:
        if e["actif"] and not e["perdu"] and e["age"] is None:
            raise sc.Erreur("un changement vient de partir : réessaie dans quelques secondes")
        raise sc.Erreur("Mixxx ne répond pas : reprendre le set d'abord")
    pas_en_salle()
    if e["phase"] != "attente":
        raise sc.Erreur("transition ou chargement en cours : réessaie quand le morceau joue seul")
    ici = e["courant"]["n"]
    if apres < ici:
        raise sc.Erreur(f"cette {quoi} est déjà passée")
    if e["boucle"] and apres > ici:
        raise sc.Erreur("le morceau tourne en boucle : " + ("place-le juste après, ou relâche d'abord" if quoi == "place" else "relâche-le d'abord"))
    if not e["retenu"] and (e["dans"] is None or e["dans"] < (45 if apres == ici else 20)):
        raise sc.Erreur("la prochaine transition est trop proche : touche « Retenir », ou réessaie après")


def pas_en_salle():
    with verrou_soiree:
        if platines["genre"] == "salle" and platines["etat"] != "repos":     # changer_plan le couperait devant tout le monde
            raise sc.Erreur("un extrait joue dans la salle : arrête-le, ou attends sa fin")


def ou_on_en_est():
    """etat_soiree, avec la position du morceau qui joue, en temps (t), son tempo (bpm) et la transition qui l'a fait entrer (venu).
    « verrou » non tenu."""
    e = etat_soiree()
    e["venu"] = lire_set()[1][e["courant"]["n"] - 2] if e["courant"] and e["courant"]["n"] > 1 else None
    with verrou_soiree:
        e["bpm"] = soiree["bpm"]
        e["t"] = (soiree["t"] or 0) + (e["age"] or 0) * (soiree["bpm"] or 0) / 60
    return e


def refaire(e, geste, defaire, un_neuf=()):
    """Change la playlist par « geste » puis refait set.mix autour. Au moindre échec, tout revient comme avant."""
    global envoye, lu
    grilles, gardees = sc.ICI / "grilles.json", dm.DEMANDES / "transitions.mix"
    with verrou:
        liste, presets, anciennes = sc.charger()
        un = {m["id"]: m["un"] for m in liste if m.get("un_force")} | dict(un_neuf)
        avant = {f: f.read_text() for f in (sc.SET, grilles)}
        # Toute transition qui sort du set est gardée telle que réglée : elle revient quand la demande est retirée.
        vus = gardees.read_text() if gardees.exists() else ""
        try:
            geste()
            liste = sc.playlist()
            for m in liste:
                if m["id"] in un:
                    m["un"], m["un_force"] = un[m["id"]], True
            retrouvees = []
            for bloc in dm.blocs(vus):
                try:
                    sc.lire(bloc, liste, presets, retrouvees)
                except sc.Erreur:       # un de ses morceaux n'est plus dans le set
                    pass
            connues = {(t["a"]["id"], t["b"]["id"]) for t in retrouvees + anciennes}
            nouvelles = sc.proposer(liste, presets, retrouvees + anciennes, depuis=10 ** 6)
            for i, tr in enumerate(nouvelles, 1):
                if (tr["a"]["id"], tr["b"]["id"]) in connues:
                    continue
                caler(nouvelles, i, presets, e, anciennes)
            sc.ecrire(liste, nouvelles)
            liste, presets, transitions = sc.charger()
            erreurs = compiler_suite(transitions, presets)[1]
            if erreurs:
                raise sc.Erreur("le set ne tiendrait plus : " + " ; ".join(f"{x['i']} : {x['texte']}" for x in erreurs))
            restent = set(dm.blocs(sc.SET.read_text()))
            sorties = [b for b in dm.blocs(avant[sc.SET]) if b not in restent]
            if sorties:
                gardees.write_text(vus + "\n\n".join(sorties) + "\n\n")
        except BaseException:
            defaire()
            for f, texte in avant.items():
                f.write_text(texte)
            raise
        envoye = lu = None              # l'ancien plan vise des lignes de la playlist qui ont bougé


def caler(transitions, i, presets, e, anciennes):
    """Vérifie une transition neuve ; elle passe en fade puis en cut si elle ne tient pas, et ne part pas dans le passé."""
    a, b = transitions[i - 1]["a"], transitions[i - 1]["b"]
    for nom in (None, "fade", "cut"):
        if nom:
            transitions[i - 1] = sc.proposer_un(a, b, 1, i, nom)
        try:
            plan = sc.compiler_un(transitions[i - 1], presets, i)
            break
        except sc.Erreur:
            pass
    else:
        return                          # refusée plus loin, avec son texte
    if e["actif"] and e["courant"]["id"] == a["id"] and attente(e["t"], plan["depart"], e.get("bpm") or a["bpm"], e.get("venu")) < 30:
        vieux = next((t["depart"] for t in anciennes if t["a"]["id"] == a["id"]), 0)     # la sortie déjà réglée de ce morceau
        propose, transitions[i - 1]["depart"] = transitions[i - 1]["depart"], max(vieux, transitions[i - 1]["depart"])
        try:
            sc.compiler_un(transitions[i - 1], presets, i)
        except sc.Erreur:
            transitions[i - 1]["depart"] = propose


def place_possible(e, apres, total):
    """La place demandée, ou après le morceau qui entre quand elle est passée, trop proche, ou qu'une transition est en cours."""
    if not e["actif"] or not e["courant"]:
        return apres
    ici = e["courant"]["n"]
    seul = e["phase"] == "attente" and (e["retenu"] or e["boucle"] or (e["dans"] or 0) >= 45)
    return max(apres, ici if seul or ici >= total else ici + 1)


def poser_attentes():
    """Finit les ajouts retenus, dans l'ordre des demandes. Un ajout impossible rend la main sur sa carte, avec la raison."""
    if SANS_DEMANDES.exists():
        return
    for d in reversed(dm.toutes()):
        if "attente" not in d or travaux.get(d["id"], {}).get("erreur", "") is None:       # encore en préparation : au prochain passage
            continue
        try:
            agir_demande(dict(action="insere", id=d["id"], apres=d["attente"], encore=True))
        except Exception as err:
            with verrou_ordres:
                d = next((x for x in dm.toutes() if x["id"] == d["id"]), None)
                if d and d.pop("attente", None) is not None:
                    dm.garder(d)
                    if not any(m["chemin"] == d["fichier"] for m in sc.playlist()):
                        travaux[d["id"]] = dict(erreur=f"pas ajouté : {err}"[:300])


def surveiller_attentes():
    while True:
        time.sleep(3)
        try:
            poser_attentes()
        except Exception:
            traceback.print_exc()


def agir_demande(c):
    if SANS_DEMANDES.exists():
        raise sc.Erreur("les demandes sont coupées")
    action = c["action"]
    if action == "charge" and "id" in c:
        ajouter_trouve(c)
        return etat_soiree()
    if action == "charge":
        idyt = dm.identifiant(str(c["url"]))
        if not idyt:
            raise sc.Erreur("pas de lien YouTube reconnu là-dedans")
        if (dm.DEMANDES / f"{idyt}.json").exists():
            d, liste = dm.lire(idyt), sc.charger()[0]
            n = next((n for n, m in enumerate(liste, 1) if m["chemin"] == d["fichier"]), None)
            raise sc.Erreur(f"il est déjà là : n° {n}" if n else "ce morceau est déjà dans les demandes")
        travailler(idyt, "prepare", idyt)
        return etat_soiree()
    idyt = str(c["id"])
    if action == "oublie" and not (dm.DEMANDES / f"{idyt}.json").exists():
        if travaux.get(idyt, {}).get("erreur"):
            travaux.pop(idyt)
        return etat_soiree()
    with verrou_ordres:
        d = next((d for d in dm.toutes() if d["id"] == idyt), None)
        if not d:
            raise sc.Erreur("demande inconnue")
        if travaux.get(idyt, {}).get("erreur", "") is None:
            raise sc.Erreur("ce morceau est encore en préparation")
        e = ou_on_en_est()
        liste = sc.playlist()
        n = next((n for n, m in enumerate(liste, 1) if m["chemin"] == d["fichier"]), None)
        if action != "retire" and n:
            raise sc.Erreur("il est déjà dans le set : le retirer d'abord")
        if action == "tempo":
            if "tid" in d:
                raise sc.Erreur("sa grille est celle de Mixxx : elle se corrige dans Mixxx")
            facteur = {"2": "2", "0.5": "0.5"}[str(c["facteur"])]
            if not 40 <= d["g"]["bpm"] * float(facteur) <= 260:
                raise sc.Erreur("ce tempo serait hors de portée")
            travailler(idyt, "tempo", idyt, facteur)
        elif action == "un":
            d["un"] = (d["un"] + int(c["pas"])) % 4
            dm.garder(d)
        elif action == "annule":
            if d.pop("attente", None) is not None:
                dm.garder(d)
        elif action == "oublie":
            (dm.DEMANDES / f"{idyt}.json").unlink()
            travaux.pop(idyt, None)
        elif action == "insere":
            if c["apres"] == "courant":
                if not e["courant"]:
                    raise sc.Erreur("aucun morceau en cours : choisir la place")
                apres = e["courant"]["n"]
            else:
                apres = next((n for n, m in enumerate(liste, 1) if m["id"] == c["apres"]), None)
                if not apres and c.get("encore") and e["courant"]:
                    apres = e["courant"]["n"]           # la place visée a disparu pendant l'attente
                if not apres:
                    raise sc.Erreur("cette place n'existe plus")
            cle = f"{d['artiste']} - {d['titre']}".casefold()
            if any(m["cle"].casefold() == cle for m in liste):
                raise sc.Erreur("ce morceau est déjà dans le set")
            apres = place_possible(e, apres, len(liste))
            vise = liste[apres - 1]["id"]
            try:
                permis(e, apres)
            except sc.Erreur:           # le moment ne s'y prête pas : l'ajout est retenu, poser_attentes le finit
                if d.get("attente") != vise:
                    d["attente"] = vise
                    dm.garder(d)
                return etat_soiree()
            dm.sauver(sc.SET, sc.ICI / "grilles.json")
            tid = d.get("tid") or dm.enregistrer(d)      # déjà dans Mixxx : sa fiche ne bouge pas
            g = d["g"]
            base = round((g["t1"] - g["t0_mixxx"]) * g["bpm_mixxx"] / 60) if "tid" in d else 0

            def geste():
                dm.ecrire_grille(tid, d)
                dm.poser(tid, apres)
                m = sc.playlist()[apres]
                if niveaux.a_mesurer(m):
                    niveaux.mesurer(m)
            refaire(e, geste, lambda: dm.oter(tid), {tid: (base + d["un"]) % 4} if d["un"] else {})
            if d.pop("attente", None) is not None:
                dm.garder(d)
            changer_plan(e)
        elif action == "retire":
            if not n:
                raise sc.Erreur("il n'est plus dans le set")
            permis(e, n - 1)
            tid = liste[n - 1]["id"]
            dm.sauver(sc.SET, sc.ICI / "grilles.json")

            def geste():
                dm.oter(tid)
                dm.ecrire_grille(tid)
            refaire(e, geste, lambda: (dm.oter(tid), dm.poser(tid, n - 1)))
            changer_plan(e)
        else:
            raise sc.Erreur(f"action inconnue : {action}")
    return etat_soiree()


def changer_plan(e):
    """Le set tourne : Mixxx lâche, reçoit le nouveau plan et reprend sur le deck qui joue. Le son ne s'arrête pas."""
    if not e["actif"]:
        return
    sc.envoyer(ORDRES["lache"])
    partir("reprise", {})
    if e["retenu"]:
        sc.envoyer(ORDRES["retiens"])


def suite_de_points(pts):
    out = [[nombre(m), nombre(v)] for m, v in pts]
    if not out or out != sorted(out, key=lambda p: p[0]):
        raise sc.Erreur("les points d'une piste doivent se suivre")
    return out


def appliquer(c, presets, transitions, i):
    """Pose sur la transition i les champs que c contient : le même code pour la page hors soirée et pour l'essai au casque."""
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
    if "sync" in c:         # false : le « sans-sync » écrit à la main dans set.mix, qu'un brouillon doit garder
        tr["sync"] = False if c["sync"] is False else None
    if "gain" in c:         # null : celui qui est calculé
        tr["gain"] = None if c["gain"] is None else float(min(sc.MONTEE, nombre(c["gain"], 0)))
    if c.get("teaser") and tr.get("teaser"):       # l'extrait se choisit dans set.mix, la page n'en règle que le volume (0 : sans)
        tr["teaser"] = dict(tr["teaser"], volume=float(min(200, nombre(c["teaser"]["volume"], 0))))
    if "rapport" in c:      # « 4/3 » (Einstein mix), ou null
        if c["rapport"] is None:
            tr.pop("rapport", None)
        else:
            tr["rapport"] = sc.rapport_de(c["rapport"])
    if "bpm" in c:          # retour de l'entrant à son BPM : {retour: mesure ou null (fin), en: mesures}, ou null
        v = c["bpm"]
        retour = None if not v or v.get("retour") is None else nombre(v["retour"], 1)
        if retour is not None and retour > tr["b"]["mesures"]:
            raise sc.Erreur(f"l'entrant n'a que {tr['b']['mesures']} mesures")
        tr["bpm"] = dict(retour=retour, en=nombre(v.get("en", 0), 0)) if v else None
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


def reglage_de(tr):
    """Le réglage complet d'une transition, tel qu'« appliquer » le relit : c'est le brouillon que la page garde pendant la soirée."""
    return {k: tr[k] for k in ("comme", "depart", "entree", "duree", "sync", "gain", "accorde", "bpm", "loops", "tempo")} | dict(
        pistes=pistes_json(tr["pistes"]), rapport="{}/{}".format(*tr["rapport"]) if tr.get("rapport") else None, teaser=tr.get("teaser"), tenu=tr.get("tenu"))


def uns_de(c):
    """Le 1 de la mesure déplacé pendant la soirée : {id du morceau: 0 à 3}. Un champ du brouillon, mais il touche un morceau."""
    return {int(k): int(un) % 4 for k, un in ((c.get("reglage") or {}).get("un") or {}).items()}


def essayee(c, presets, transitions):
    """La transition visée avec le brouillon (« reglage »), puis ce qui vient de changer (« champs »), sur une copie : (son numéro,
    le set où la copie la remplace). Le 1 déplacé, lui, est posé sur les morceaux de « transitions », que leurs voisines partagent."""
    i = viser(c, transitions)
    if not 1 <= i <= len(transitions):
        raise sc.Erreur(f"pas de transition {i}")
    vraie, uns = transitions[i - 1], uns_de(c)
    for m in (vraie["a"], vraie["b"]):
        if m["id"] in uns:
            m["un"], m["un_force"] = uns[m["id"]], True
    copies = list(transitions)
    copies[i - 1] = copy.deepcopy(vraie)
    for champs in (c.get("reglage"), c.get("champs")):
        if champs:
            appliquer(champs, presets, copies, i)
    return i, copies


def regler(action, c):
    """Ce que donnerait un réglage (« regle ») ou la proposition automatique (« propose ») : rien n'est écrit ni envoyé."""
    with verrou:
        liste, presets, transitions = sc.charger()
        i, copies = essayee(c, presets, transitions)
        if action == "propose":
            copies = sc.proposer(liste, presets, transitions, i)
        tr = copies[i - 1]
        tr["valide"] = False
        return tr_json(tr, i, presets, sc.prochaine(copies, i)) | dict(reglage=reglage_de(tr) | dict(un=uns_de(c)))


def depuis_le_repere(plan, de):
    """L'essai à partir du repère de la page, en mesures de la transition : (le plan, les temps du sortant joués avant elle).
    Repère dans la transition : le plan est amputé de son début, comme sc.jouer le ferait, et jamais au-delà de la première loop."""
    a, b, cale = plan["a"]["bpm"], plan["b"]["bpm"], plan["sync"] is not False
    rap = plan.get("rapport")
    if de <= 0:         # deux temps au moins jusqu'à la fin de la transition : voir retour_seul
        return plan, max(2 - plan["temps"], -de * 4 * sc.ratio_sortant(plan["a"], plan["b"], plan["sync"], rap))
    d = max(0, min([de * 4, plan["temps"] - 4] + [l["a"] for l in plan["loops"]]))
    # q/p avec un rapport ; sans calage, au tempo de l'entrant ; calé, le Sync double ou divise le tempo
    ratio = sc.ratio_sortant(plan["a"], plan["b"], plan["sync"], rap) if rap or not cale else 0.5 if (b / a) ** 2 > 2 else 2 if (b / a) ** 2 < 0.5 else 1
    recule = lambda pts: [[t - d, v] for t, v in pts]
    return dict(plan, saute=d, depart=plan["depart"] + d * ratio, entree=plan["entree"] + d, temps=plan["temps"] - d, tempo=recule(plan["tempo"]),
                pistes=[dict(p, p=recule(p["p"])) for p in plan["pistes"]], loops=[dict(l, a=l["a"] - d) for l in plan["loops"]]), 0


def retour_seul(plan, quoi="ton"):
    """Un retour seul, comme sc.jouer_retour (« ton » : de tonalité, « bpm » : au BPM) : l'entrant transposé, au tempo du sortant s'il le garde, pile sur le retour, un temps avant s'il est d'un coup. Une transition de deux temps, le sortant muet :
    finie en moins d'une demi-seconde, Setcode.js remettrait quantize sur la platine 3 après l'avoir rendue."""
    if not plan.get(quoi):
        raise sc.Erreur(sc.SANS_RETOUR[quoi])
    poses = {k: dict(plan[k], a=plan["entree"] + plan["temps"] if plan[k]["fin"] else plan[k]["a"], fin=False) for k in ("ton", "bpm") if plan.get(k)}
    retour, en = poses[quoi]["a"], poses[quoi]["en"]
    de = max(0, retour - (0 if en else 1))
    muet = [dict(k="volume", d="a", p=[[0, 0]]), dict(k="volume", d="b", p=[[0, 100]])]
    return dict(plan, entree=de, temps=2, sync=plan["sync"] if "bpm" in poses else False, pistes=muet, loops=[], **poses), 0, retour - de + en + 16


def ordre_platines(action, c):
    """L'ordre pour les platines 3 et 4 ; compilé en mémoire, rien n'est écrit."""
    if action == "silence":
        if c.get("casque"):         # la page de réglage n'arrête que ce qu'elle a lancé
            with verrou_soiree:
                if platines["genre"] == "salle" and platines["etat"] != "repos":
                    raise sc.Erreur("un extrait joue dans la salle : il s'arrête depuis la page de la soirée")
        return {"c": "silence"}
    if action == "mode":
        if c["n"] not in (2, 4):
            raise sc.Erreur("2 ou 4 platines")
        return {"c": "platines", "n": int(c["n"])}
    if action not in ("essai", "extrait"):
        raise sc.Erreur(f"action inconnue : {action}")
    with verrou_soiree:
        s, n = dict(soiree), platines["n"]
    if n != 4:
        raise sc.Erreur("Passer d'abord en 4 platines")
    with verrou:
        liste, presets, transitions = sc.charger()
    cles = {} if s["actif"] else {"cles": [m["cle"] for m in liste]}      # un set qui tourne a déjà sa liste
    if action == "essai":
        i, copies = essayee(c, presets, transitions)
        plan, avant, apres = sc.compiler_un(copies[i - 1], presets, i), nombre(c.get("avant", 16), 0), 16
        if plan.get("rapport"):     # les platines 3 et 4 ne tiennent pas encore un tempo sans Sync
            raise sc.Erreur("répétition sur 3 et 4 : pas encore avec un rapport de tempo")
        if c.get("retour"):
            plan, avant, apres = retour_seul(plan, "bpm" if c["retour"] == "bpm" else "ton")
        elif "de" in c:
            plan, avant = depuis_le_repere(plan, nombre(c["de"]))
        return dict(c="essai", tr=plan, avant=avant, apres=apres, **cles)
    m = next((m for m in liste if m["id"] == c["id"]), None)
    if not m:
        raise sc.Erreur("morceau inconnu")
    de = m["un"] + (nombre(c["mesure"], 1) - 1) * 4
    temps = int(min(nombre(c["mesures"], 1) * 4, m["un"] + 4 * sc.mesures_fichier(m) - de))       # borné à la fin du fichier
    if temps < 4:
        raise sc.Erreur(f"passage trop près de la fin : ce morceau a {m['mesures']} mesures")
    volume = nombre(c["volume"], 0)
    if volume > 100:
        raise sc.Erreur("volume : 0 à 100")
    salle = bool(c.get("salle"))
    if salle:
        if not s["actif"] or s["perdu"] or s["phase"] != "attente":
            raise sc.Erreur("En salle : seulement quand le set tourne et qu'un morceau joue seul")
        ici = s["t"] + (horloge() - s["battu"]) * s["bpm"] / 60
        if s["depart"] - ici < temps + 4:
            raise sc.Erreur("Trop près de la transition : l'extrait ne finirait pas avant")
    return dict(c="extrait", m={k: m[k] for k in ("row", "titre", "cle", "bpm", "t0")}, de=de, temps=temps,
                fondu=min(4, temps / 4), volume=volume, basses=bool(c.get("basses")), salle=salle, **cles)


def arrivee(tr, presets):
    """La mesure de l'entrant où la transition est finie, et son BPM retrouvé."""
    f = sc.fusion(tr, presets)
    return max(tr["entree"] + sc.parcours(f, "b")[0], f["bpm"]["retour"] + f["bpm"]["en"] if f["bpm"] else 0)


def garder(c):
    """Écrit dans set.mix la transition essayée, puis rend le plan au set qui tourne. verrou_ordres tenu."""
    e = ou_on_en_est()              # avant « verrou » : etat_soiree le prend aussi
    if e["verrou"] and not e["actif"]:      # main lâchée, ou serveur relancé à l'instant : le nouveau plan ne partirait pas
        raise sc.Erreur("le set n'est pas suivi : « Reprendre le set » d'abord, puis Valider")
    with verrou:
        liste, presets, transitions = sc.charger()
        uns = [m["un"] for m in liste]
        i, copies = essayee(c, presets, transitions)
        tr = copies[i - 1]
        tr["valide"] = True
        premiere = i                # la première transition qui change
        if e["actif"]:
            permis(e, i, "transition")
            ici = e["courant"]["n"]
            bouges = [n for n, (m, un) in enumerate(zip(liste, uns), 1) if m["un"] != un]       # un morceau entre par la transition d'avant
            if bouges:
                if bouges[0] <= ici:
                    raise sc.Erreur(f"« {liste[bouges[0] - 1]['titre']} » joue déjà, ou a déjà joué : son 1 ne bouge plus")
                premiere = bouges[0] - 1 if bouges[0] == i else i
                permis(e, premiere, "transition")
        sc.compiler_un(tr, presets, i, sc.prochaine(copies, i))
        if e["actif"] and premiere == e["courant"]["n"]:
            t = copies[premiere - 1]
            if attente(e["t"], sc.compiler_un(t, presets, premiere)["depart"], e["bpm"] or t["a"]["bpm"], e["venu"]) < 45:
                raise sc.Erreur("ce départ est à moins de 45 s de la position du morceau en cours, ou déjà passé")
        if i > 1 and arrivee(copies[i - 2], presets) > tr["depart"] + 1e-9:
            raise sc.Erreur(f"la transition précédente ne finit qu'à la mesure {arrivee(copies[i - 2], presets):g} : partir après")
        if i < len(copies) and arrivee(tr, presets) > copies[i]["depart"] + 1e-9:
            raise sc.Erreur(f"elle finirait à la mesure {arrivee(tr, presets):g} de l'entrant, après le départ de la suivante "
                            f"(mesure {copies[i]['depart']:g})")
        avant = sc.SET.read_text()
        try:
            sc.ecrire(liste, copies)
            if e["actif"]:
                _, presets, relues = sc.charger()
                erreurs = compiler_suite(relues, presets)[1]
                if erreurs:
                    raise sc.Erreur("le set ne tiendrait plus : " + " ; ".join(f"{x['i']} : {x['texte']}" for x in erreurs))
        except BaseException:
            tmp = sc.SET.with_suffix(".tmp")
            tmp.write_text(avant)
            tmp.replace(sc.SET)
            raise
    with verrou_soiree:
        platines["erreur"] = None
    changer_plan(e)                 # hors de « verrou » : partir le reprend


def agir_platines(c):
    action = c["action"]
    if action in ("regle", "propose"):
        return regler(action, c)
    with verrou_ordres:
        if action == "garder":
            garder(c)
        else:
            ordre = ordre_platines(action, c)
            with verrou_soiree:         # avant l'envoi : le refus du script peut arriver pendant
                platines["erreur"] = None
            sc.envoyer(ordre)
            if action == "essai" and "de" in c:     # la mesure de la transition où l'écoute démarre vraiment, comme /api/joue
                return etat_soiree() | dict(debut=min(c["de"], ordre["tr"].get("saute", 0) / 4))
    return etat_soiree()


verrou_ondes = threading.Lock()
ondes_ratees = {}                   # id -> quand : un dessin impossible n'est pas retenté à chaque affichage


def forme_onde(i):
    """Le fichier de la forme d'onde d'un morceau du set, dessiné à la première demande : un morceau ajouté n'en a pas."""
    onde = sc.ICI / "ondes" / f"{i}.json"
    with verrou_ondes:
        if not onde.is_file() and time.time() - ondes_ratees.get(i, 0) > 60 and any(m["id"] == i for m in sc.charger()[0]):
            try:
                subprocess.run(["nice", "-n", "10", "uv", "run", "-q", str(sc.ICI / "onde.py"), str(i)], check=True, capture_output=True, timeout=90)
            except (OSError, subprocess.SubprocessError) as e:
                print(f"forme d'onde {i} : {e}", file=sys.stderr)
            if not onde.is_file():
                ondes_ratees[i] = time.time()
    return onde


def agir(chemin, c):
    if chemin == "/api/platines":
        return agir_platines(c)
    if chemin == "/api/soiree":
        return agir_soiree(c)
    if chemin == "/api/demande":
        return agir_demande(c)
    if chemin in ("/api/stop", "/api/joue"):        # les écoutes de la page de réglage
        with verrou_ordres:
            if soiree["verrou"]:        # plan perdu ou main lâchée compris : une écoute couperait les decks
                raise sc.Erreur(BLOQUE)
            if chemin == "/api/stop":
                sc.envoyer({"c": "stop"})
                return {}
            i = viser(c, sc.charger()[2])
            if c.get("retour"):                     # un retour seul : au BPM (« bpm »), ou de tonalité
                sc.jouer_retour(i, "bpm" if c["retour"] == "bpm" else "ton")
                return {"debut": 0, "i": i, "retour": True}
            return {"debut": sc.jouer(i, nombre(c.get("avant", 2)), bool(c.get("suite"))), "i": i}
    with verrou:
        if chemin in ("/api/morceau", "/api/propose", "/api/transition") and soiree["verrou"]:      # set.mix ne serait plus le plan que Mixxx joue
            raise sc.Erreur(A_RECHARGER)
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
            return tr_json(transitions[seul - 1], seul, presets, sc.prochaine(transitions, seul)) if seul else {}
        if chemin == "/api/transition":
            i = viser(c, transitions)
            if not 1 <= i <= len(transitions):
                raise sc.Erreur(f"pas de transition {i}")
            appliquer(c, presets, transitions, i)
            if "valide" in c:
                transitions[i - 1]["valide"] = bool(c["valide"])
            sc.ecrire(liste, transitions)
            return tr_json(transitions[i - 1], i, presets, sc.prochaine(transitions, i))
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
                return self.repondre(etat() | {"version": version(), "verrou": soiree["verrou"]})
            if chemin == "/api/onde":
                onde = forme_onde(int(self.path.partition("id=")[2]))
                if not onde.is_file():
                    return self.repondre({"erreur": "pas de forme d'onde pour ce morceau"}, code=HTTPStatus.NOT_FOUND)
                return self.repondre(onde.read_bytes())
            if chemin == "/api/soiree":
                return self.repondre(etat_soiree())
            if chemin == "/api/intensite":
                return self.repondre(intensite())
            if chemin == "/api/cherche":
                q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("q", [""])[0]
                return self.repondre(resultats(q[:100]))
            if chemin == "/api/transition":
                return self.repondre(lire_transition(int(self.path.partition("i=")[2].partition("&")[0])))
            if chemin == "/api/demande/extrait":
                d = next((d for d in dm.toutes() if d["id"] == self.path.partition("id=")[2].partition("&")[0]), None)
                if not d:
                    return self.repondre({"erreur": "demande inconnue"}, code=HTTPStatus.NOT_FOUND)
                return self.repondre(dm.extrait(d), "audio/wav")
            if chemin == "/api/etat":
                depuis = int(self.path.split("depuis=")[1]) if "depuis=" in self.path else 0
                return self.repondre(dict(n=suivi[-1]["n"] if suivi else 0, lignes=[l for l in suivi if l["n"] > depuis], version=version(),
                                          verrou=soiree["verrou"]))
            self.repondre({"erreur": "introuvable"}, code=HTTPStatus.NOT_FOUND)
        except (sc.Erreur, OSError, ValueError, subprocess.SubprocessError) as e:
            self.repondre({"erreur": str(e)}, code=HTTPStatus.BAD_REQUEST)

    def do_POST(self):
        try:
            if "application/json" not in self.headers.get("Content-Type", ""):
                return self.repondre({"erreur": "JSON attendu"}, code=HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
            corps = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            reponse = agir(self.path.split("?")[0], corps)
            version(nous=True)
            self.repondre(reponse)
        except (sc.Erreur, KeyError, TypeError, ValueError, sqlite3.Error) as e:
            self.repondre({"erreur": str(e)}, code=HTTPStatus.BAD_REQUEST)
        except (subprocess.SubprocessError, OSError) as e:      # aseqsend en échec ou bloqué
            self.repondre({"erreur": f"Mixxx ne reçoit pas l'ordre : {e}"}, code=HTTPStatus.BAD_REQUEST)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))       # arrêt du serveur : passer par le « finally »
    ip = subprocess.run(["tailscale", "ip", "-4"], capture_output=True, text=True).stdout.split()
    threading.Thread(target=ecouter, daemon=True).start()
    threading.Thread(target=mesurer_niveaux, daemon=True).start()
    threading.Thread(target=surveiller_attentes, daemon=True).start()
    threading.Thread(target=chercher.tenir, daemon=True).start()
    serveurs = [ThreadingHTTPServer((h, PORTE), Page) for h in ["127.0.0.1"] + ip[:1]]
    print("  ".join(f"http://{s.server_address[0]}:{PORTE}" for s in serveurs), flush=True)
    for s in serveurs[1:]:
        threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        serveurs[0].serve_forever()
    finally:
        with verrou_soiree:
            noter(actif=False)
