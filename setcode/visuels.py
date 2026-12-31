#!/usr/bin/env python3
"""Envoie à un pont de visuels l'état de la soirée, avec ce que la musique va faire : drops, breaks, énergie.

  visuels.py ADRESSE      POST toutes les 0,2 s sur http://ADRESSE:8770/mixxx (lancé par tools/flux_son.sh)
  visuels.py --voir ID    les drops et breaks d'un morceau, en secondes du fichier

L'état vient de /api/soiree ; les énergies par mesure, de grilles.json. Rien n'est écrit, rien ne passe par Mixxx.
Clé ajoutée « musique » : null si la position n'est pas connue (soirée arrêtée, main reprise, fin du set).
"""
import json, sys, time, urllib.request
import setcode as sc

SOIREE = "http://127.0.0.1:8766/api/soiree"
cache = dict(date=None, transitions=[])


def analyser(g):
    """Les mesures d'un morceau : énergie de 0 à 1, drops (les basses repartent après un creux), breaks (elles lâchent)."""
    b, m, a = g["basses"], g["mediums"], g["aigus"]
    energie = [round((2 * x + y + z) / 4, 2) for x, y, z in zip(b, m, a)]
    drops, breaks = [], []
    for k in range(2, len(b)):
        if b[k] >= 0.7 and b[k] - min(b[k - 2:k]) >= 0.3 and (not drops or k - drops[-1] > 2):
            drops.append(k)
        if b[k] < 0.5 and min(b[k - 2:k]) >= 0.7:
            breaks.append(k)
    return energie, drops, breaks


def musique(g, ici, vitesse):
    """g : la grille du morceau ; ici : position dans le fichier (s) ; vitesse : tempo joué / tempo du fichier."""
    mesure = 4 * 60 / g["bpm"]
    x = (ici - g["t1"]) / mesure
    k = int(x // 1)
    energie, drops, breaks = analyser(g)
    if not 0 <= k < len(energie):
        return None
    dans = lambda mesures: next((round((i - x) * mesure / vitesse, 1) for i in mesures if i > x), None)
    drop = dans(drops)
    if any(0 <= x - i < 8 for i in drops) and g["basses"][k] >= 0.7:
        ambiance = "drop"
    elif g["basses"][k] < 0.5:
        ambiance = "montee" if drop is not None and drop * vitesse <= 8 * mesure else "break"
    else:
        ambiance = "plein" if energie[k] >= 0.7 else "calme"
    return dict(ambiance=ambiance, energie=energie[k], basses=g["basses"][k], mediums=g["mediums"][k], aigus=g["aigus"][k],
                drop_dans=drop, break_dans=dans(breaks), mesure_dans=round((k + 1 - x) * mesure / vitesse, 2),
                courbe=energie[k:k + 16])


def charger():
    """Les transitions du set, relues quand set.mix ou les grilles changent."""
    date = (sc.SET.stat().st_mtime_ns, (sc.ICI / "grilles.json").stat().st_mtime_ns)
    if date != cache["date"]:
        _, presets, trs = sc.charger()
        fusions = [sc.fusion(x, presets) for x in trs]
        cache.update(date=date, transitions=[dict(x, f=f, temps=f["duree"] * 4) for x, f in zip(trs, fusions)])
    return cache["transitions"]


def position(etat):
    """Le morceau qu'on entend (pendant une transition : celui qui entre) et sa position en secondes."""
    n, phase = etat["transition"], etat["phase"]
    if not etat["actif"] or etat["perdu"] or etat["restent"] is None or phase not in ("attente", "transition"):
        return None
    tr = charger()[n - 1]
    if phase == "attente":      # « restent » : temps avant le départ de la transition, sur le morceau qui joue
        m, temps = tr["a"], tr["a"]["un"] + (tr["depart"] - 1) * 4 - etat["restent"]
    else:                       # « restent » : temps avant la fin de la transition
        m, temps = tr["b"], tr["b"]["un"] + (tr["entree"] - 1) * 4 + tr["temps"] - etat["restent"]
    if not m["g"]:
        return None
    return m, m["t0"] + temps * 60 / m["bpm"]


def valeur(points, x):
    """La valeur d'une courbe à la mesure x, en % ; sans courbe, le réglage neutre (100)."""
    if not points:
        return 100
    avant, apres = [p for p in points if p[0] <= x], [p for p in points if p[0] > x]
    if not avant or not apres:
        return (avant[-1] if avant else apres[0])[1]
    (a, u), (b, v) = avant[-1], apres[0]
    return u + (v - u) * (x - a) / (b - a)


def enchainement(etat):
    """La transition en cours ou à venir : type, avancement, faders et EQ des deux morceaux, prochains gestes."""
    if not etat["actif"] or etat["perdu"] or etat["restent"] is None or etat["phase"] not in ("attente", "transition"):
        return None
    tr = charger()[etat["transition"] - 1]
    f, total = tr["f"], tr["temps"] / 4                       # en mesures, comme les courbes
    en_cours = etat["phase"] == "transition"
    x = total - etat["restent"] / 4 if en_cours else 0
    seconde = 240 / etat["bpm"]                               # durée d'une mesure jouée
    debut = 0 if en_cours else etat["dans"]                   # secondes avant le départ
    noms = dict(a="sortant", b="entrant")
    maintenant = {}
    for d, nom in noms.items():
        maintenant[nom] = {p: round(valeur(f["pistes"].get((p, d)), x) / 100, 2) for p in ("volume", "basses", "mediums", "aigus")}
    if not en_cours:
        maintenant["entrant"]["volume"] = 0
    gestes = []
    for (piste, d), points in f["pistes"].items():
        for (m, u), (n, v) in zip(points, points[1:]):
            if u != v and n > x:
                gestes.append(dict(dans=round(debut + max(0, m - x) * seconde, 1), duree=round((n - max(m, x)) * seconde, 1),
                                   platine=noms.get(d, d), piste=piste, de=u / 100, vers=v / 100))
    gestes.sort(key=lambda g: g["dans"])
    swap = next((g["dans"] for g in gestes if g["piste"] == "basses" and g["platine"] == "entrant" and g["vers"] > g["de"]), None)
    return dict(type=tr["comme"], en_cours=en_cours, depart_dans=None if en_cours else etat["dans"], duree=round(total * seconde, 1),
                avancement=round(min(1, max(0, x / total)), 3), basses_dans=swap, loop=bool(f["loops"]), **maintenant, gestes=gestes[:6])


def enrichir(etat):
    try:
        p = position(etat)
        etat["musique"] = musique(p[0]["g"], p[1], etat["bpm"] / p[0]["bpm"]) if p else None
    except Exception as e:      # une analyse qui casse ne doit pas priver les visuels de l'état
        print(f"musique : {e!r}", file=sys.stderr)
        etat["musique"] = None
    try:
        etat["enchainement"] = enchainement(etat)
    except Exception as e:
        print(f"enchaînement : {e!r}", file=sys.stderr)
        etat["enchainement"] = None
    return etat


def lire(url, corps=None):
    with urllib.request.urlopen(urllib.request.Request(url, corps, {"Content-Type": "application/json"}), timeout=2) as r:
        return r.read()


if __name__ == "__main__":
    if sys.argv[1] == "--voir":
        g = next(x for x in json.loads((sc.ICI / "grilles.json").read_text()) if x["id"] == int(sys.argv[2]))
        _, drops, breaks = analyser(g)
        s = lambda l: [round(g["t1"] + k * 240 / g["bpm"], 1) for k in l]
        print("drops", s(drops), "\nbreaks", s(breaks))
        sys.exit()
    muet = None
    while True:
        try:
            lire(f"http://{sys.argv[1]}:8770/mixxx", json.dumps(enrichir(json.loads(lire(SOIREE)))).encode())
            erreur = None
        except (OSError, ValueError) as e:
            erreur = str(e)
        if erreur != muet:
            print(f"visuels : {erreur or 'l’état passe'}", file=sys.stderr)
            muet = erreur
        time.sleep(0.2)
