#!/usr/bin/env python3
"""Compile set.mix et pilote Mixxx (script Setcode.js sur le port Midi Through).

  setcode.py verifie          relit set.mix et affiche le plan
  setcode.py propose          écrit une transition pour chaque enchaînement de la playlist (garde celles validées)
  setcode.py joue N [AVANT]   joue la transition N (1 = première), AVANT mesures plus tôt (8 par défaut)
  setcode.py set [N]          joue le set à la suite à partir de la transition N
  setcode.py stop
"""
import copy, json, math, os, pathlib, re, sqlite3, subprocess, sys, unicodedata
from fractions import Fraction

import niveaux

ICI = pathlib.Path(__file__).parent
SET, PRESETS = ICI / "set.mix", ICI / "presets.mix"
PORT = "14:0"                      # Midi Through
PISTES = ("volume", "basses", "mediums", "aigus")
SENS = {"sortant": "a", "entrant": "b"}
NOMS = {"a": "sortant", "b": "entrant"}
SANS_RETOUR = {"ton": "cet enchaînement n'est pas accordé", "bpm": "cet enchaînement n'a pas de retour au BPM"}
# Einstein mix, « rapport P/Q » : P temps de l'entrant pour Q du sortant. L'octave (2, 1/2) n'en est pas : le Sync la cale déjà.
RAPPORTS = ((1, 3), (2, 3), (4, 3), (3, 1), (3, 2), (3, 4), (1, 5), (2, 5), (4, 5), (5, 1), (5, 2), (5, 4))
ENTETE = """# Set du nouvel an, joué par Mixxx. Fichier écrit par la page de réglage ; tout se compte en mesures.
#
# morceau "artiste - titre"
#   un 2               temps de la grille de Mixxx qui porte le 1 de la mesure (0 à 3)
#
# transition "sortant" -> "entrant"
#   comme <preset>     transition type de presets.mix ; les lignes suivantes la complètent ou la remplacent
#   depart 65          mesure du sortant où l'entrant démarre (c'est le 0 de la transition)
#   entree 16          mesure de l'entrant à cet instant
#   duree 32           longueur de la transition
#   valide             écoutée et gardée
#   sans-sync          les deux morceaux ne sont pas calés l'un sur l'autre (coupes, sortant sans pulsation)
#   accorde S retour M en N
#                      l'entrant est transposé de S demi-tons (3 au plus) pour s'accorder au sortant ; il revient
#                      à sa tonalité à partir de SA mesure M (« fin » : quand la transition se termine), en N
#                      mesures (0 : d'un coup, par exemple sur un drop). « accorde N » : plus petit décalage,
#                      retour en N mesures à la fin
#   rapport 4/3        Einstein mix : 4 temps de l'entrant pour 3 du sortant, sans Sync (1/3 2/3 4/3 3/1 3/2 3/4
#                      1/5 2/5 4/5 5/1 5/2 5/4). L'entrant part au tempo du sortant x 4/3 ; « bpm retour » ou « tempo »
#                      le redressent. Les « 1 » se retrouvent toutes les 4 mesures de l'entrant : durée multiple de 4
#   bpm retour M en N  l'entrant garde le tempo du sortant jusqu'à SA mesure M (« fin » : quand la transition se termine),
#                      puis retrouve son BPM en N mesures (0 : d'un coup), au plus tard au départ de la transition
#                      suivante. Le sortant le suit tant qu'il joue. Remplace la courbe « tempo »
#   gain 4             dB ajoutés à l'entrant quand il arrive sur une intro faible (0 à 9 ; 0 : rien). Sans cette ligne,
#                      calculé d'après les niveaux mesurés. Le gain redescend tout seul quand le morceau monte
#   volume|basses|mediums|aigus sortant|entrant  mesure:valeur ...   (0 à 100)
#   tempo  mesure:valeur ...       0 = tempo du sortant, 100 = tempo de l'entrant
#   loop sortant|entrant <mesure> <taille en mesures> x<tours>      (1/4 = un temps, 1/32 au plus court)
"""


class Erreur(Exception):
    pass


def premier_temps(blob, sr):
    i, v, s = 2 + blob[1], 0, 0
    if i < len(blob):
        for c in blob[i + 3:i + 2 + blob[i + 1]]:
            v |= (c & 127) << s
            s += 7
            if c < 128:
                break
    return v / sr


def playlist(nom="Nouvel an"):
    db = sqlite3.connect(f"file:{os.path.expanduser('~/.mixxx/mixxxdb.sqlite')}?mode=ro", uri=True)
    grilles = {g["id"]: g for g in json.loads((ICI / "grilles.json").read_text())}
    out = []
    for pos, tid, artiste, titre, bpm, sr, beats, duree, ton, rg, chemin in db.execute(
            """select p.position, y.id, y.artist, y.title, y.bpm, y.samplerate, y.beats, y.duration, y.key, y.replaygain, f.location from PlaylistTracks p
               join Playlists n on n.id=p.playlist_id join library y on y.id=p.track_id left join track_locations f on f.id=y.location
               where n.name=? order by p.position""", (nom,)):
        t0 = premier_temps(beats, sr)
        g = grilles.get(tid)
        # Le « 1 » mesuré dans l'audio, ramené sur la grille de Mixxx (c'est elle qui joue).
        un = round((g["t1"] - t0) * bpm / 60) % 4 if g else 0
        out.append(dict(row=pos - 1, id=tid, titre=titre or "", artiste=artiste or "", cle=f"{artiste or ''} - {titre or ''}",
                        bpm=bpm, ton=ton or "", t0=t0, un=un, mesures=int((duree - t0) * bpm / 240), g=g,
                        rg=20 * math.log10(rg) if rg and rg > 0 else None, chemin=chemin or ""))       # rg : ReplayGain en dB, None s'il n'est pas analysé
    if len({m["cle"] for m in out}) != len(out):
        raise Erreur("Deux morceaux de la playlist portent le même artiste et le même titre.")
    return out


def trouver(liste, texte):
    bons = [m for m in liste if m["cle"] == texte] or [m for m in liste if texte.lower() in m["cle"].lower()]
    if len(bons) != 1:
        raise Erreur(f"« {texte} » : {len(bons)} morceaux correspondent dans la playlist, il en faut un seul.")
    return bons[0]


def nombre(mot, no):
    try:
        return float(Fraction(mot))
    except (ValueError, ZeroDivisionError):
        raise Erreur(f"ligne {no} : « {mot} » n'est pas un nombre")


def points(mots, no):
    pts = []
    for mot in mots:
        if mot.count(":") != 1:
            raise Erreur(f"ligne {no} : points attendus sous la forme mesure:valeur")
        a, b = mot.split(":")
        pts.append([nombre(a, no), nombre(b, no)])
    if not pts or pts != sorted(pts, key=lambda p: p[0]):
        raise Erreur(f"ligne {no} : les mesures doivent se suivre")
    return pts


def rapport_de(texte, ou=""):
    """« 4/3 » -> (4, 3), s'il est dans la liste : 8/6 n'y est pas."""
    for p, q in RAPPORTS:
        if texte == f"{p}/{q}":
            return p, q
    raise Erreur(f"{ou}rapport de tempo inconnu : « {texte} »")


def vide(**plus):
    return dict(pistes={}, loops=[], tempo=None, duree=None, sync=None, accorde=None, bpm=None, gain=None, **plus)


def lire(texte, liste, presets, transitions):
    """Lit des blocs « preset », « morceau » et « transition ». Positions gardées en mesures."""
    bloc = None
    for no, brute in enumerate(texte.splitlines(), 1):
        mots = brute.split("#")[0].split()
        if not mots:
            continue
        if mots[0] == "preset" and len(mots) == 2:
            bloc = presets[mots[1]] = vide(description=brute.split("#", 1)[1].strip() if "#" in brute else "")
        elif mots[0] == "morceau":
            m = re.match(r'\s*morceau\s+"(.+)"\s*$', brute)
            if not m:
                raise Erreur(f'ligne {no} : attendu morceau "artiste - titre"')
            bloc = dict(morceau=trouver(liste, m[1]))
        elif mots[0] == "transition":
            m = re.match(r'\s*transition\s+"(.+)"\s*->\s*"(.+)"\s*$', brute)
            if not m:
                raise Erreur(f'ligne {no} : attendu transition "A" -> "B"')
            bloc = vide(a=trouver(liste, m[1]), b=trouver(liste, m[2]), comme=None, depart=None, entree=1, valide=False)
            transitions.append(bloc)
        elif bloc is None:
            raise Erreur(f"ligne {no} : « {mots[0]} » avant tout preset, morceau ou transition")
        elif "morceau" in bloc:
            if mots[0] != "un" or len(mots) != 2:
                raise Erreur(f"ligne {no} : un morceau n'accepte que « un 0 » à « un 3 »")
            bloc["morceau"]["un"] = int(nombre(mots[1], no)) % 4
            bloc["morceau"]["un_force"] = True
        elif mots == ["sans-sync"]:
            bloc["sync"] = False
        elif mots[0] == "accorde" and "a" in bloc and (len(mots) == 2 or (len(mots) == 6 and mots[2] == "retour" and mots[4] == "en")):
            if len(mots) == 2:          # accorde 16 : le plus petit décalage, retour en 16 mesures après la fin
                bloc["accorde"] = dict(s=None, retour=None, en=nombre(mots[1], no))
            else:                       # accorde -3 retour 48 en 0
                bloc["accorde"] = dict(s=int(nombre(mots[1], no)), retour=None if mots[3] == "fin" else nombre(mots[3], no), en=nombre(mots[5], no))
        elif mots[0] == "rapport" and "a" in bloc and len(mots) == 2:
            bloc["rapport"] = rapport_de(mots[1], f"ligne {no} : ")
        elif mots[0] == "teaser" and "a" in bloc and len(mots) == 3:
            bloc["teaser"] = dict(nom=mots[1], volume=nombre(mots[2], no))
        elif mots[0] == "bpm" and "a" in bloc and len(mots) == 5 and mots[1] == "retour" and mots[3] == "en":
            bloc["bpm"] = dict(retour=None if mots[2] == "fin" else nombre(mots[2], no), en=nombre(mots[4], no))
        elif mots[0] == "duree" and len(mots) == 2:
            bloc["duree"] = nombre(mots[1], no)
        elif mots[0] in PISTES and len(mots) > 2 and mots[1] in SENS:
            bloc["pistes"][(mots[0], SENS[mots[1]])] = points(mots[2:], no)
        elif mots[0] == "tempo" and len(mots) > 1:
            bloc["tempo"] = points(mots[1:], no)
        elif mots[0] == "loop" and len(mots) == 5 and mots[1] in SENS and mots[4].startswith("x"):
            bloc["loops"].append(dict(d=SENS[mots[1]], a=nombre(mots[2], no), taille=nombre(mots[3], no), n=int(nombre(mots[4][1:], no))))
        elif mots[0] == "gain" and "a" in bloc and len(mots) == 4 and mots[2] == "tenu":
            bloc["gain"], bloc["tenu"] = nombre(mots[1], no), nombre(mots[3], no)
        elif "a" in bloc and mots[0] in ("depart", "entree", "gain") and len(mots) == 2:
            bloc[mots[0]] = nombre(mots[1], no)
        elif "a" in bloc and mots == ["valide"]:
            bloc["valide"] = True
        elif "a" in bloc and mots[0] == "comme" and len(mots) == 2:
            bloc["comme"] = mots[1]
        else:
            raise Erreur(f"ligne {no} : je ne comprends pas « {brute.strip()} »")


def charger():
    liste, presets, transitions = playlist(), {}, []
    lire(PRESETS.read_text(), liste, presets, [])
    if SET.exists():
        lire(SET.read_text(), liste, presets, transitions)
    return liste, presets, transitions


def fusion(tr, presets):
    """Ce qui sera joué : le preset mis à l'échelle de la durée, puis les lignes propres à la transition."""
    if tr["comme"] and tr["comme"] not in presets:
        raise Erreur(f"preset « {tr['comme']} » inconnu")
    base = copy.deepcopy(presets[tr["comme"]]) if tr["comme"] else vide()
    duree = tr["duree"] or base["duree"]
    if tr["depart"] is None or not duree:
        raise Erreur("il manque « depart » ou « duree »")
    k = duree / base["duree"] if base["duree"] else 1
    for pts in list(base["pistes"].values()) + ([base["tempo"]] if base["tempo"] else []):
        for p in pts:
            p[0] *= k
    for l in base["loops"]:          # la loop garde sa taille, ses tours suivent la durée : sinon elles se chevauchent
        l["a"] *= k
        l["n"] = max(1, round(l["n"] * k))
    loops = tr["loops"] or base["loops"]
    ton, acc = None, tr.get("accorde")
    if acc and "a" in tr:
        s = acc["s"] if acc["s"] is not None else demi_tons(tr["a"], tr["b"])
        if s and (acc["retour"] is None or acc["retour"] > tr["entree"]):
            # retour : mesure de l'entrant où il reprend sa tonalité ; fin = True : là où il en est quand la transition se termine
            ton = dict(s=s, retour=acc["retour"] if acc["retour"] is not None else tr["entree"] + parcours(dict(duree=duree, loops=loops), "b")[0], en=acc["en"], fin=acc["retour"] is None)
    sync = next((v for v in (tr["sync"], base["sync"]) if v is not None), True)
    bpm, r = None, tr.get("bpm")
    if r and sync:                  # sans calage, l'entrant est déjà à son BPM
        retour = tr["entree"] + parcours(dict(duree=duree, loops=loops), "b")[0] if r["retour"] is None else max(tr["entree"], r["retour"])
        bpm = dict(retour=retour, en=r["en"], fin=r["retour"] is None)
    return dict(duree=duree, pistes={**base["pistes"], **tr["pistes"]}, loops=loops,
                tempo=tr["tempo"] or base["tempo"] or [[0, 0], [duree, 100]], sync=sync, ton=ton, bpm=bpm,
                rapport=tr.get("rapport") if sync else None)         # sans calage, la ligne est gardée sans effet


def teaser_de(tr, f):
    """L'extrait d'une ligne « teaser <nom> <volume en %> » : teasers/<nom>.json. Renvoie (sa fiche, pourquoi il ne jouera pas)."""
    t = tr.get("teaser")
    if not t:
        return None, None
    try:
        x = json.loads((ICI / "teasers" / f"{t['nom']}.json").read_text())
        x = dict(titre=x["titre"], mesures=x["mesures"], g=x["g"], cle=x["cle"], de=x["de"], temps=x["temps"], bpm=x["bpm"], t0=x["t0"])
    except (OSError, ValueError, KeyError) as e:
        return None, f"fiche de l'extrait illisible ({type(e).__name__})"
    if f["duree"] != x["mesures"]:
        return x, f"l'extrait est fait pour une transition de {x['mesures']} mesures"
    if f["rapport"] or f["sync"] is False or any(l["d"] == "b" for l in f["loops"]):
        return x, "il lui faut un entrant calé et sans loop"
    if abs(tempo_cale(tr["a"], tr["b"]) / x["bpm"] - 1) > 0.04:
        return x, "le tempo est trop loin de celui de l'extrait"
    return x, None


def teaser_compile(tr, f):
    x, non = teaser_de(tr, f)
    if not x or non or tr["teaser"]["volume"] <= 0:
        return {}
    return {"teaser": dict(g=x["g"], cle=x["cle"], de=x["de"], temps=x["temps"], bpm=x["bpm"], t0=x["t0"], vol=min(200, tr["teaser"]["volume"]))}


def resserre(l, suivante):
    """La loop suivante prend le relais sans que celle-ci s'ouvre : bout à bout, plus courte, et sous le temps (1/4 de mesure).
    Le morceau reste alors au même endroit, seule la fin de la loop se rapproche : c'est le roulement."""
    return bool(suivante) and l["d"] == suivante["d"] and suivante["taille"] < min(l["taille"], 0.25) - 1e-9 \
        and abs(l["a"] + l["taille"] * l["n"] - suivante["a"]) < 1e-3


def suites(loops, d):
    """[(loop du morceau d, celle qui la suit ou None)], dans l'ordre."""
    siennes = sorted((l for l in loops if l["d"] == d), key=lambda l: l["a"])
    return list(zip(siennes, siennes[1:] + [None]))


def parcours(f, d, ratio=1):
    """Ce que la transition fait défiler du morceau d (« a » ou « b »), une loop n'en consommant qu'un tour :
    (mesures parcourues en tout, [(loop, mesures parcourues au bout de son premier tour)]).
    ratio : mesures du morceau par mesure de la transition (1 quand les deux sont calés)."""
    gagne, bouts = 0, []
    for l, suivante in suites([l for l in f["loops"] if l["a"] < f["duree"]], d):
        bouts.append((l, l["a"] * ratio - gagne + l["taille"]))
        # Le moteur lève la loop au milieu du dernier tour prévu, et elle va au bout du tour en cours.
        tours = int((l["n"] - 0.5) * ratio) + 1
        reste = ((suivante["a"] if suivante else f["duree"]) - l["a"]) * ratio
        gagne += max(0, min(tours * l["taille"], reste) - (0 if resserre(l, suivante) else l["taille"]))
    return f["duree"] * ratio - gagne, bouts


def mesures_fichier(m):
    """Mesures du fichier après son premier temps fort, sans l'arrondi de « mesures » (jusqu'à une mesure d'écart)."""
    duree = (m["g"] or {}).get("duree")
    return ((duree - m["t0"]) * m["bpm"] / 60 - m["un"]) / 4 if duree else m["mesures"] - 1


def butee(f, d, m, ratio=1):
    """(dernière mesure du morceau m où la transition peut commencer, la loop qui l'impose ou None).
    Mixxx refuse sans rien dire une loop qui dépasse la fin du fichier : chacune doit y tenir en entier."""
    total, bouts = parcours(f, d, ratio)
    limites = [(m["mesures"] + 1 - total, None)] + [(mesures_fichier(m) + 1 - 0.02 - bout, l) for l, bout in bouts]
    return min(limites, key=lambda x: x[0])


def verifier_place(tr, f, d, ratio=1):
    champ, quoi, de = ("depart", "Départ", "du sortant") if d == "a" else ("entree", "Entrée", "de l'entrant")
    m, voulu = tr[d], tr[champ]
    limite, loop = butee(f, d, m, ratio)
    if 1 <= voulu <= limite + 1e-9:
        return
    possible = f"{quoi} possible jusqu'à la mesure {int(limite + 1e-9)}"
    if loop:
        raise Erreur(f"la loop de {loop['taille']:g} mesure posée à la mesure {loop['a']:g} de la transition dépasse la fin {de}. {possible}, ou loop plus tôt.")
    raise Erreur(f"la transition dépasse la fin {de} ({m['mesures']} mesures) : {quoi.lower()} {voulu:g} + {parcours(f, d, ratio)[0]:.3g} mesures. "
                 f"{possible}, ou durée plus courte.")


def verifier_bpm(tr, f, suivante=None):
    """L'entrant doit avoir retrouvé son BPM avant la fin de son fichier, et quand la transition suivante part : elle se cale dessus."""
    fin = f["bpm"]["retour"] + f["bpm"]["en"]
    if suivante and suivante["depart"] is not None and fin > suivante["depart"] + 1e-6:
        raise Erreur(f"l'entrant ne retrouve son BPM qu'à sa mesure {fin:g}, après le départ de la transition suivante (mesure {suivante['depart']:g}) : retour au BPM plus tôt ou plus court.")
    if fin > tr["b"]["mesures"] + 1:
        raise Erreur(f"l'entrant ne retrouve son BPM qu'à sa mesure {fin:g}, après la fin de son fichier ({tr['b']['mesures']} mesures) : retour au BPM plus tôt ou plus court.")


ECART, MONTEE = 3, 9         # dB : ce que l'entrant garde de moins que le sortant, et le plus qu'on ajoute à son gain
PENTE = 2                    # dB par seconde au plus quand le gain redescend
TENUE, RETOUR = 32, 16       # mesures : un entrant qui ne monte jamais garde son gain un moment, puis revient sans se faire remarquer


def volume_en(f, d, x):
    """Le volume (0 à 1) du morceau d à la mesure x de la transition ; sans courbe, on suppose le plus fort."""
    pts = f["pistes"].get(("volume", d)) or [[0, 100]]
    avant, apres = [p for p in pts if p[0] <= x] or pts[:1], [p for p in pts if p[0] > x] or pts[-1:]
    p, q = avant[-1], apres[0]
    return (p[1] + (q[1] - p[1]) * (x - p[0]) / (q[0] - p[0]) if q[0] > p[0] and x > p[0] else p[1]) / 100


def monter_gain(tr, f):
    """Le gain ajouté à un entrant qui arrive sur une intro plus faible que le sortant : None sans mesure, sinon
    {calcule, joue, prudent, maxi (dB à l'arrivée), points [[mesure de l'entrant, dB]]}. Les points ne font que descendre et finissent
    à 0 : le gain a baissé quand le morceau monte, et les deux crêtes ajoutées ne saturent pas.
    Ce plafond (prudent) borne le gain calculé. Il suppose que les crêtes tombent ensemble : à la main, on peut le dépasser
    jusqu'à maxi, où l'entrant seul ne sature pas."""
    a, b, entree = tr["a"], tr["b"], tr["entree"]
    muet = 0            # un entrant gardé à volume 0 (loop-cut) se compare au moment où on l'entend
    for x, v in f["pistes"].get(("volume", "b")) or []:
        if v > 0:
            break
        muet = x
    entend = entree + (parcours(dict(duree=muet, loops=f["loops"]), "b")[0] if muet else 0)
    fin = entree + parcours(f, "b")[0]
    sort, entre = niveaux.niveau(a, max(1, tr["depart"] - 8), tr["depart"]), niveaux.niveau(b, entend, entend + 8)
    if sort is None or entre is None:
        return None
    ajoute = 10 ** ((niveaux.crete(a, tr["depart"], tr["depart"] + parcours(f, "a", ratio_sortant(a, b, f["sync"], f["rapport"]))[0]) or 0) / 20)
    decale = any(l["d"] == "b" for l in f["loops"])      # une loop retarde l'entrant : on ne sait plus à quel volume du sortant il se superpose
    n = math.ceil(fin + TENUE + RETOUR - entree)
    niveau, plafond, seul = [], [], []
    for k in range(n):
        crete, fort = niveaux.crete(b, entree + k, entree + k + 1), niveaux.fort(b, entree + k, entree + k + 1, entend)
        if crete is None or fort is None:       # après la fin du fichier
            break
        va = 0 if k >= fin - entree else 1 if decale else max(volume_en(f, "a", x) for x in (k, k + 0.5, k + 1))
        vb = 1 if decale or k >= fin - entree else max(volume_en(f, "b", x) for x in (k, k + 0.5, k + 1))
        reste = min(10 ** (-1 / 20), (1 - va * ajoute) / vb) if vb else 10
        plafond.append(max(0, 20 * math.log10(reste) - crete) if reste > 0 else 0)
        seul.append(max(0, -1 - crete))
        niveau.append(fort)
    n, debut = len(niveau), int(entend - entree)
    if n <= debut:
        return None
    prudent = min([MONTEE] + plafond[debut:debut + 8])
    maxi = max(prudent, min([MONTEE] + seul[debut:debut + 8]))

    def redescente(gain, vise, plafond=plafond):
        """Le gain au début de chaque mesure : l'entrant monté ne dépasse ni le niveau visé, ni le plafond des crêtes."""
        c = [gain] * debut
        for k in range(debut, n):
            fane = (fin + TENUE + RETOUR - entree - k) / RETOUR * gain
            c.append(max(0, min(c[-1] if c else gain, vise + 1 - niveau[k], plafond[k], fane)))
        c.append(0)
        for k in range(n - 1, -1, -1):          # descendre avant le passage fort, pas dessus
            c[k] = min(c[k], c[k + 1] + PENTE * 240 / b["bpm"])
        return c
    calcule = min(prudent, max(0, sort - ECART - entre))
    courbe = redescente(calcule if calcule >= 1 else 0, max(sort - ECART, entre + calcule))
    calcule = courbe[debut]
    if tr.get("gain") is not None:      # réglé à la main : cette valeur à l'arrivée, puis la même redescente
        gain = max(0, min(maxi, tr["gain"]))
        courbe = redescente(gain, max(sort - ECART, entre + gain, niveau[debut] + gain), plafond if gain <= round(prudent, 1) else [max(x) for x in zip(plafond, seul)])
        if tr.get("tenu") is not None and tr["tenu"] < fin - entree - 1 / 4 and gain:      # « tenu M » : ce gain jusqu'à cette mesure de la transition, plus rien à la fin
            points = [[entree, gain], [entree + tr["tenu"], gain], [fin, 0]]
            return dict(calcule=round(calcule, 1), joue=round(gain, 1), prudent=round(prudent, 1), maxi=round(maxi, 1), points=points)
    pts, k = [[entree, courbe[0]]], 0       # le moins de points possible, sans jamais passer au-dessus de la courbe
    while k < n and courbe[k] > 0:
        droite = lambda j, x: courbe[k] + (courbe[j] - courbe[k]) * (x - k) / (j - k)
        k = max(j for j in range(k + 1, n + 1) if j == k + 1 or all(-0.01 <= courbe[x] - droite(j, x) <= 0.7 for x in range(k + 1, j)))
        pts.append([entree + k, courbe[k]])
    return dict(calcule=round(calcule, 1), joue=round(courbe[debut], 1), prudent=round(prudent, 1), maxi=round(maxi, 1), points=pts if courbe[0] > 0 else [])


gains = {}      # ce dont le calcul dépend -> son résultat : l'écran de la soirée relit tout le set à chaque battement


def gain_ou_rien(tr, f):
    """monter_gain, sans jamais faire échouer la transition : au moindre souci, pas de gain ajouté."""
    try:
        cle = repr([(m["id"], m["t0"], m["un"], m["bpm"], m["rg"], niveaux.date(m)) for m in (tr["a"], tr["b"])]
                   + [tr["depart"], tr["entree"], tr.get("gain"), tr.get("tenu"), f["duree"], f["sync"], f["loops"], [f["pistes"].get(("volume", d)) for d in NOMS]]
                   + ([f["rapport"]] if f["rapport"] else []))
        gain = gains.get(cle, False)
        if gain is False:
            if len(gains) > 1000:
                gains.clear()
            gain = gains[cle] = monter_gain(tr, f)
        return gain
    except Exception as e:
        print(f"gain de {tr['b']['cle']} : {e!r}", file=sys.stderr, flush=True)
        return None


def tempo_cale(a, b, rap=None):
    """Le tempo de b calé sur a : celui de a, son double ou sa moitié s'ils sont plus proches (« preparerB » dans Setcode.js).
    rap : (p, q) d'un « rapport », le tempo de a x p/q."""
    if rap:
        return a["bpm"] * rap[0] / rap[1]
    r = b["bpm"] / a["bpm"]
    return a["bpm"] * (2 if r > 1.42 else 0.5 if r < 0.71 else 1)


def ratio_sortant(a, b, sync, rap=None):
    """Mesures du sortant parcourues par mesure de la transition : q/p avec un « rapport » ; sans calage la durée se compte
    au tempo de l'entrant ; 1 quand les deux sont calés."""
    if rap:
        return rap[1] / rap[0]
    return a["bpm"] / b["bpm"] if sync is False else 1


def rapports_possibles(a, b):
    """Les « rapport » qui amènent b à 8 % au plus de son BPM, le plus proche d'abord, quatre au plus.
    de : le BPM d'où il part ; pct : son écart à son BPM, en %."""
    out = []
    for p, q in RAPPORTS:
        de = tempo_cale(a, b, (p, q))
        pct = 100 * (de / b["bpm"] - 1)
        if abs(pct) <= 8:
            out.append(dict(r=f"{p}/{q}", p=p, q=q, de=de, pct=pct))
    return sorted(out, key=lambda x: abs(x["pct"]))[:4]


def prochaine(transitions, i):
    """La transition qui suit la i-ème, s'il y en a une."""
    return transitions[i] if i < len(transitions) else None


def compiler_un(tr, presets, i, suivante=None):
    f = fusion(tr, presets)
    a, b = tr["a"], tr["b"]
    # Sans calage ou avec un rapport, la durée se compte au tempo de l'entrant : le sortant parcourt plus ou moins de mesures.
    verifier_place(tr, f, "a", ratio_sortant(a, b, f["sync"], f["rapport"]))
    verifier_place(tr, f, "b")
    if f["bpm"]:
        verifier_bpm(tr, f, suivante)
    fin = lambda m: {k: m[k] for k in ("row", "titre", "cle", "bpm", "t0")}
    x4 = lambda pts: [[p[0] * 4, p[1]] for p in pts]
    paires = [(l, s) for d in NOMS for l, s in suites(f["loops"], d) if resserre(l, s)]
    tenues, serrees = [id(l) for l, _ in paires], [id(s) for _, s in paires]
    monte = (gain_ou_rien(tr, f) or {}).get("points")
    return dict(i=i, a=fin(a), b=fin(b), depart=a["un"] + (tr["depart"] - 1) * 4, entree=b["un"] + (tr["entree"] - 1) * 4,
                **({"gain": [[round(b["un"] + (m - 1) * 4, 2), round(v, 1)] for m, v in monte]} if monte else {}),
                temps=f["duree"] * 4, sync=f["sync"], pistes=[dict(d=d, k=nom, p=x4(pts)) for (nom, d), pts in f["pistes"].items()],
                ton=dict(s=f["ton"]["s"], a=b["un"] + (f["ton"]["retour"] - 1) * 4, en=f["ton"]["en"] * 4, fin=f["ton"]["fin"]) if f["ton"] else None,
                **({"rapport": list(f["rapport"])} if f["rapport"] else {}), **teaser_compile(tr, f),
                **({"bpm": dict(de=tempo_cale(a, b, f["rapport"]), a=b["un"] + (f["bpm"]["retour"] - 1) * 4, en=f["bpm"]["en"] * 4, fin=f["bpm"]["fin"])} if f["bpm"] else {}),
                loops=[dict(d=l["d"], a=l["a"] * 4, taille=l["taille"] * 4, n=l["n"], **({"tenue": 1} if id(l) in tenues else {}), **({"serre": 1} if id(l) in serrees else {})) for l in f["loops"]], tempo=x4(f["tempo"]))


def texte_points(pts):
    return "  ".join(f"{m:g}:{v:g}" for m, v in pts)


def ecrire(liste, transitions):
    lignes = [ENTETE]
    for m in liste:
        if m.get("un_force"):
            lignes += [f'morceau "{m["cle"]}"', f"  un {m['un']}", ""]
    for tr in transitions:
        lignes.append(f'transition "{tr["a"]["cle"]}" -> "{tr["b"]["cle"]}"')
        if tr["comme"]:
            lignes.append(f"  comme {tr['comme']}")
        lignes.append(f"  depart {tr['depart']:g}")
        lignes.append(f"  entree {tr['entree']:g}")
        if tr["duree"]:
            lignes.append(f"  duree {tr['duree']:g}")
        if tr["valide"]:
            lignes.append("  valide")
        if tr["sync"] is False:
            lignes.append("  sans-sync")
        if tr["accorde"]:
            acc = tr["accorde"]
            lignes.append(f"  accorde {acc['en']:g}" if acc["s"] is None else
                          f"  accorde {acc['s']} retour {'fin' if acc['retour'] is None else format(acc['retour'], 'g')} en {acc['en']:g}")
        if tr.get("rapport"):
            lignes.append("  rapport {}/{}".format(*tr["rapport"]))
        if tr.get("teaser"):
            lignes.append(f"  teaser {tr['teaser']['nom']} {tr['teaser']['volume']:g}")
        if tr.get("bpm"):
            r = tr["bpm"]
            lignes.append(f"  bpm retour {'fin' if r['retour'] is None else format(r['retour'], 'g')} en {r['en']:g}")
        if tr["gain"] is not None:
            lignes.append(f"  gain {tr['gain']:g}" + (f" tenu {tr['tenu']:g}" if tr.get("tenu") is not None else ""))
        for (nom, d), pts in tr["pistes"].items():
            lignes.append(f"  {nom:7} {NOMS[d]:8} {texte_points(pts)}")
        for l in tr["loops"]:
            lignes.append(f"  loop    {NOMS[l['d']]:8} {l['a']:g} {l['taille']:g} x{l['n']}")
        if tr["tempo"]:
            lignes.append(f"  tempo            {texte_points(tr['tempo'])}")
        lignes.append("")
    tmp = SET.with_suffix(".tmp")
    tmp.write_text("\n".join(lignes))
    tmp.replace(SET)


NOTES = {"C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4, "F": 5, "F#": 6, "Gb": 6, "G": 7, "G#": 8, "Ab": 8,
         "A": 9, "A#": 10, "Bb": 10, "B": 11}


def camelot(ton):
    """Code Camelot (numéro, lettre) d'une tonalité écrite comme dans Mixxx : Am, F#m, C, Ab."""
    mineur = ton.endswith("m")
    note = NOTES.get(ton[:-1] if mineur else ton)
    if note is None:
        return None
    majeur = (note + 3) % 12 if mineur else note
    return ((majeur * 7) % 12 + 7) % 12 + 1, "A" if mineur else "B"


def demi_tons(a, b):
    """Demi-tons dont transposer le morceau b pour qu'il s'accorde avec a (même numéro Camelot, ou numéro voisin
    avec la même lettre) : le plus petit décalage, 6 au plus, ce qui suffit toujours. 0 s'ils s'accordent déjà, None si une tonalité est inconnue."""
    ca, cb = camelot(a["ton"]), camelot(b["ton"])
    if not ca or not cb:
        return None
    for s in (0, -1, 1, -2, 2, -3, 3, -4, 4, -5, 5, -6, 6):
        n = (cb[0] - 1 + 7 * s) % 12 + 1          # un demi-ton = 7 crans sur la roue
        if n == ca[0] or (cb[1] == ca[1] and (n - ca[0]) % 12 in (1, 11)):
            return s
    return None


def accords(a, b):
    """Transpositions de b qui l'accordent avec a, de la plus petite à la plus grande : demi-tons, tonalité
    obtenue, et « meme » quand c'est exactement la tonalité de a. Vide s'ils s'accordent déjà."""
    ca, cb = camelot(a["ton"]), camelot(b["ton"])
    if not ca or not cb or not demi_tons(a, b):
        return []
    out = []
    for s in (-1, 1, -2, 2, -3, 3, -4, 4, -5, 5, -6, 6):
        n = (cb[0] - 1 + 7 * s) % 12 + 1
        if n == ca[0] or (cb[1] == ca[1] and (n - ca[0]) % 12 in (1, 11)):
            out.append(dict(s=s, vers=f"{n}{cb[1]}", meme=(n, cb[1]) == ca))
    return out


def drops(tr, duree):
    """Mesures de l'entrant où ses basses repartent après une respiration, pendant la transition et dans les
    64 mesures qui suivent : les moments où un retour de tonalité d'un coup passe le mieux."""
    bas = (tr["b"]["g"] or {}).get("basses", [])
    e, out = int(tr["entree"]), []
    for k in range(max(e + 1, 2), min(len(bas), e + int(duree) + 64)):
        if bas[k] >= 0.7 and bas[k] - min(bas[k - 2:k]) >= 0.3 and (not out or k + 1 - out[-1] > 2):
            out.append(k + 1)
    return out[:5]


def proches(ton_a, ton_b):
    """Tonalités qui se mélangent : même numéro Camelot, ou numéro voisin avec la même lettre."""
    a, b = camelot(ton_a), camelot(ton_b)
    if not a or not b:
        return True
    ecart = (a[0] - b[0]) % 12
    return ecart == 0 or (a[1] == b[1] and ecart in (1, 11))


# Durée et pivot (mesure où les basses de l'entrant arrivent) des presets proposés.
REFERENCE = {"bass-swap": (32, 16), "blend": (16, 8), "loop-cut": (8, 8), "eq-mix": (32, 24), "loop-out": (16, 8), "teaser-cut": (8, 8), "cut": (1, 0), "fade": (16, 0)}
# Quand tempos et tonalités vont ensemble, les presets tournent pour varier le set.
CALME = ("bass-swap", "eq-mix", "bass-swap", "loop-out")
VIF = ("teaser-cut", "bass-swap", "loop-out", "eq-mix")


def zone_basses(g, seuil):
    """Mesures (à partir de 1) où les basses s'installent, et où elles s'arrêtent pour de bon."""
    fort = [v >= seuil for v in (g or {}).get("basses", [])]
    n = len(fort)
    debut = next((k for k in range(n - 3) if all(fort[k:k + 4])), None)
    fin = next((k for k in range(n - 1, 2, -1) if all(fort[k - 3:k + 1])), None)
    return None if debut is None or fin is None else (debut + 1, fin + 2)


def rapport(a, b):
    """Tempo de b rapporté à celui de a, ramené entre 0,71 et 1,42 comme le fait le sync de Mixxx (moitié, double)."""
    r = b["bpm"] / a["bpm"]
    while r > 1.42:
        r /= 2
    while r < 0.71:
        r *= 2
    return r


def proposer_un(a, b, libre, rang=0, force=None):
    """Transition proposée pour a -> b. libre : première mesure où a joue seul. force : preset imposé."""
    r = rapport(a, b)
    flou = lambda m: not m["g"] or m["g"]["nettete"] < 0.3 or not zone_basses(m["g"], 0.55)
    accord = proches(a["ton"], b["ton"])
    # Tonalités éloignées : pas de long mélange, les deux mélodies se marcheraient dessus.
    if force:
        nom = force
    elif abs(r - 1) > 0.08 or not accord:
        # Tempos ou tonalités trop éloignés : pas de mélange calé. La boucle qui se resserre crée une tension
        # qui appelle un entrant au moins aussi vif, avec des basses franches où tomber. Vers un morceau nettement
        # plus lent, ou quand l'un des deux n'a pas de pulsation nette : fade, le sortant finit pendant que
        # l'entrant commence par son introduction.
        descente = b["bpm"] < 0.8 * a["bpm"]
        nom = "fade" if flou(a) or flou(b) or descente else "loop-cut"
    elif flou(a) or flou(b):
        nom = "blend"
    else:
        nom = (VIF if max(a["bpm"], b["bpm"]) >= 150 else CALME)[rang % 4]
    duree, pivot = REFERENCE[nom]
    if nom == "fade" and not accord:
        duree = 8                      # tonalités éloignées : les deux morceaux se croisent moins longtemps
    # Le pivot (échange des basses ou coupe) tombe là où les basses du sortant s'arrêtent et où celles
    # de l'entrant s'installent. Basses franches d'abord ; si cela coupe trop le morceau, basses légères ;
    # sinon la fin du sortant et le début de l'entrant.
    g = a["g"] or {}
    niveaux = [max(v) for v in zip(g.get("basses", []), g.get("mediums", []), g.get("aigus", []))]
    fin_a = next((k + 2 for k in range(len(niveaux) - 1, -1, -1) if niveaux[k] >= 0.35), a["mesures"] + 1)   # fin du son
    fin_a = fin_son = min(fin_a, a["mesures"] + 1)
    for seuil in (0.8, 0.55):
        z = zone_basses(a["g"], seuil)
        if z and z[1] - pivot >= 0.5 * a["mesures"]:
            fin_a = min(z[1], fin_son)
            break
    if nom == "fade":
        # Sans calage, la durée se compte au tempo de l'entrant. Le fade commence quand le sortant retombe
        # (fin de ses basses) et finit avec lui : s'il lui reste peu de fin, le fade est plus court.
        ratio = a["bpm"] / b["bpm"]                 # mesures du sortant parcourues par mesure de l'entrant
        debut = fin_a if fin_a < fin_son else fin_son - duree * ratio
        if fin_son - debut < duree * ratio:
            duree = min(duree, max(4, 4 * round((fin_son - debut) / ratio / 4)))
        depart = max(libre + 8, int(min(debut, fin_son - duree * ratio)))
        depart = min(depart, int(a["mesures"] + 1 - duree * ratio))
    else:
        ratio = a["bpm"] / b["bpm"] if nom == "cut" else 1          # « cut » n'est pas calé non plus
        depart = max(libre + 8, min(fin_a - pivot, a["mesures"] + 1 - duree if ratio == 1 else int(a["mesures"] + 1 - duree * ratio)))
        if depart + duree > a["mesures"] + 1:
            duree = max(4, int((a["mesures"] + 1 - depart) // 4) * 4)
            depart = a["mesures"] + 1 - duree
            pivot = REFERENCE[nom][1] * duree // REFERENCE[nom][0]
    entree = 1
    if nom == "fade":
        # L'entrant commence par son introduction : sa première mesure où il y a du son.
        gb = b["g"] or {}
        sons = [max(v) for v in zip(gb.get("basses", []), gb.get("mediums", []), gb.get("aigus", []))]
        entree = next((k + 1 for k, v in enumerate(sons) if v >= 0.2), 1)
    for seuil in () if nom == "fade" else (0.8, 0.55):
        z = zone_basses(b["g"], seuil)
        if z and 1 <= z[0] - pivot <= max(16, 0.3 * b["mesures"]):
            entree = z[0] - pivot
            break
    entree = max(1, min(entree, b["mesures"] + 1 - duree - 16))
    return vide(a=a, b=b, comme=nom, depart=float(max(1, depart)), entree=float(entree), valide=False) | dict(
        duree=None if duree == REFERENCE[nom][0] else float(duree))


def libre_apres(tr, presets):
    """Mesure de l'entrant à partir de laquelle il joue seul, à son BPM."""
    fin, r = tr["entree"] + (tr["duree"] or (presets[tr["comme"]]["duree"] if tr["comme"] else 0)), tr.get("bpm")
    return max(fin, (r["retour"] or fin) + r["en"]) if r else fin


def replacer(transitions, presets, i, nom, ancien=None):
    """Après un changement de preset : cale la transition i (à partir de 1) pour le preset nom. Un départ et une
    entrée réglés à la main (autres que ceux proposés pour l'ancien preset) sont gardés si le nouveau y tient."""
    libre = libre_apres(transitions[i - 2], presets) if i > 1 else 1
    tr = transitions[i - 1]
    if ancien in REFERENCE:
        vieux = proposer_un(tr["a"], tr["b"], libre, i, force=ancien)
        if (tr["depart"], tr["entree"]) != (vieux["depart"], vieux["entree"]):
            try:
                compiler_un(tr, presets, i)
                return
            except Erreur:
                pass
    neuf = proposer_un(tr["a"], tr["b"], libre, i, force=nom)
    tr.update(depart=neuf["depart"], entree=neuf["entree"], duree=neuf["duree"])


def proposer(liste, presets, anciens, seul=None, depuis=1):
    """Une transition par enchaînement. Les validées sont gardées, comme celles avant « depuis » ;
    seul = n ne refait que la n-ième."""
    gardes = {(t["a"]["id"], t["b"]["id"]): t for n, t in enumerate(anciens, 1) if t["valide"] or seul or n < depuis}
    out, libre = [], 1
    for i, (a, b) in enumerate(zip(liste, liste[1:]), 1):
        tr = gardes.get((a["id"], b["id"])) if i != seul else None
        tr = tr or proposer_un(a, b, libre, i)
        out.append(tr)
        libre = libre_apres(tr, presets)
    return out


def rang_playlist(nom="Nouvel an"):
    """Le rang de la playlist (1 = la première) sous « Playlists » dans la barre de gauche de Mixxx, triée par nom."""
    db = sqlite3.connect(f"file:{os.path.expanduser('~/.mixxx/mixxxdb.sqlite')}?mode=ro", uri=True)
    lettres = lambda n: "".join(c for c in unicodedata.normalize("NFKD", n) if not unicodedata.combining(c)).casefold()
    noms = sorted((n for n, in db.execute("select name from Playlists where hidden=0")), key=lettres)
    if nom not in noms:
        raise Erreur(f"la playlist « {nom} » n'existe plus dans Mixxx")
    return noms.index(nom) + 1


def message_plan(plan, liste):
    return {"c": "plan", "plan": plan, "cles": [m["cle"] for m in liste], "rang": rang_playlist()}


def ouvrir():
    """Fait afficher la liste du set par Mixxx, son premier morceau chargé sur le deck 1 à l'arrêt, si rien ne sert encore."""
    liste = playlist()
    envoyer({"c": "ouvre", "cles": [m["cle"] for m in liste], "rang": rang_playlist(), "m": {k: liste[0][k] for k in ("cle", "row", "titre")}})


def envoyer(ordre):
    data = json.dumps(ordre, ensure_ascii=True, separators=(",", ":")).encode()
    bouts = [data[i:i + 180] for i in range(0, len(data), 180)]
    for k, bout in enumerate(bouts):
        genre = 0 if len(bouts) == 1 else 1 if k == 0 else 3 if k == len(bouts) - 1 else 2
        subprocess.run(["aseqsend", "-p", PORT, " ".join(f"{o:02X}" for o in bytes([0xF0, 0x7D, genre]) + bout + b"\xF7")], check=True, timeout=5)


def jouer(n, avant=8, suite=False):
    """Envoie à Mixxx la transition n (à partir de 1), ou tout le set à partir d'elle. avant : mesures du sortant
    jouées avant la transition ; négatif : l'écoute démarre dans la transition, à -avant mesures de son début
    (ramené avant la première loop). Renvoie la mesure de la transition où l'écoute démarre vraiment."""
    liste, presets, transitions = charger()
    if not 1 <= n <= len(transitions):
        raise Erreur(f"pas de transition {n}")
    choix = list(enumerate(transitions, 1))[n - 1:] if suite else [(n, transitions[n - 1])]
    plan = []
    for i, tr in choix:
        try:
            plan.append(compiler_un(tr, presets, i, prochaine(transitions, i)))
        except Erreur as e:
            raise Erreur(f"transition {i} ({tr['a']['titre']} -> {tr['b']['titre']}) : {e}")
    envoyer(message_plan(plan, liste))
    depuis = 0
    if avant < 0:
        depuis = max(0, min([-avant * 4, plan[0]["temps"] - 4] + [l["a"] for l in plan[0]["loops"]]))
    # Sans calage ou avec un rapport, la règle de la page compte au tempo de l'entrant : l'avance se convertit en mesures du sortant.
    ratio = ratio_sortant(plan[0]["a"], plan[0]["b"], plan[0]["sync"], plan[0].get("rapport"))
    envoyer({"c": "joue", "i": 0, "avant": max(avant, 0) * 4 * ratio, "depuis": depuis, "suite": suite})
    return depuis / 4 if avant < 0 else -avant


def jouer_retour(n, quoi="ton"):
    """Fait entendre un retour de la transition n (« ton » : de tonalité, « bpm » : au BPM) : l'entrant seul, transposé
    ou au tempo du sortant, pile sur le retour."""
    liste, presets, transitions = charger()
    if not 1 <= n <= len(transitions):
        raise Erreur(f"pas de transition {n}")
    plan = compiler_un(transitions[n - 1], presets, n)
    if not plan.get(quoi):
        raise Erreur(SANS_RETOUR[quoi])
    envoyer(message_plan([plan], liste))
    envoyer({"c": "retour", "i": 0, **({"quoi": quoi} if quoi != "ton" else {})})


def main(args):
    cmd = args[0] if args else "verifie"
    if cmd == "stop":
        return envoyer({"c": "stop"})
    if cmd == "joue":
        return jouer(int(args[1]) if len(args) > 1 else 1, float(args[2]) if len(args) > 2 else 8)
    if cmd == "set":
        return jouer(int(args[1]) if len(args) > 1 else 1, 4, True)
    liste, presets, transitions = charger()
    if cmd == "propose":
        transitions = proposer(liste, presets, transitions)
        ecrire(liste, transitions)
    for i, tr in enumerate(transitions, 1):
        try:
            compiler_un(tr, presets, i, prochaine(transitions, i))
            souci = ""
        except Erreur as e:
            souci = f"  ERREUR : {e}"
        print(f"{i:>3} {'v' if tr['valide'] else ' '} {tr['a']['titre'][:26]:26} -> {tr['b']['titre'][:26]:26} {tr['comme'] or 'sur mesure':10} "
              f"{tr['a']['bpm']:5.1f}->{tr['b']['bpm']:5.1f}  depart {tr['depart']:g}/{tr['a']['mesures']}  entree {tr['entree']:g}  duree {tr['duree'] or presets[tr['comme']]['duree']:g}{souci}")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Erreur as e:
        sys.exit(str(e))
