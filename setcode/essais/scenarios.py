#!/usr/bin/env python3
"""Scénarios du faux Mixxx : la transition 3 du set, accordée de plusieurs façons. Rien n'est écrit dans le set."""
import copy, json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import setcode as sc

if os.environ.get("PRESETS"):        # essayer une copie de presets.mix sans toucher à celle que le serveur relit
    sc.PRESETS = sc.pathlib.Path(os.environ["PRESETS"])
du_jour, sc.SET = sc.SET, sc.pathlib.Path(__file__).resolve().parent / "set.mix"     # les attendus (« depart 3 a 238 ») décrivent ce set-ci ; celui du jour bouge, seul « SET » le joue
liste, presets, tr = sc.charger()


def plan(k, accord):
    t = copy.deepcopy(tr[k - 1])
    t["accorde"] = accord
    return sc.compiler_un(t, presets, k)


joue = lambda **plus: [dict(dict(c="joue", i=0, avant=8, depuis=0, suite=False), **plus)]
s = (sc.accords(tr[2]["a"], tr[2]["b"]) or [dict(s=2)])[-1]["s"]
SCENARIOS = {
    "A": ("retour d'un coup à la mesure 17 de l'entrant, pendant la transition", [plan(3, dict(s=s, retour=17, en=0))], joue(), 200),
    "B": ("retour en 4 mesures à la fin de la transition", [plan(3, dict(s=s, retour=None, en=4))], joue(), 200),
    "C": ("écoute du retour seul, en 2 mesures", [plan(3, dict(s=s, retour=17, en=2))], [dict(c="retour", i=0)], 200),
    "D": ("deux transitions à la suite, retour entre les deux", [plan(3, dict(s=s, retour=40, en=0)), plan(4, None)], joue(suite=True), 260),
    "E": ("sans accord : aucun changement de tonalité", [plan(3, None)], joue(), 200),
    "F": ("écoute démarrée après le retour : pas de transposition", [plan(3, dict(s=s, retour=17, en=0))], joue(avant=0, depuis=80), 200),
}

# Mode soirée. Un ordre part après un message du moteur (`quand`, puis `plus` secondes) ; `banc` agit sur le faux Mixxx.
# Contrôlé partout : aucun deck audible coupé, jamais de silence, l'entrant part à son entrée et sur la mesure du sortant.
direct = lambda: joue(direct=True, debut=True)
banc = lambda quoi, **plus: dict(dict(banc=quoi), **plus)
fin = lambda quand, plus=5: banc("assez", quand=quand, plus=plus)
retiens = lambda v, **plus: dict(dict(c="retiens", v=v), **plus)
lache = lambda quand, plus: [banc("photo", quand=quand, plus=plus), dict(c="lache"), banc("intact"), banc("intact", plus=1)]
recharge = lambda quand, plus: [banc("recharge", quand=quand, plus=plus)]
reprise = lambda plus, **autres: [dict(banc("plan"), **(autres or dict(plus=plus))), dict(c="reprise")]
pause = lambda deck, **plus: banc("regle", deck=deck, k="play", v=0, **plus)
boucle = lambda deck, taille, **plus: [banc("regle", deck=deck, k="beatloop_size", v=taille, **plus), banc("regle", deck=deck, k="beatloop_activate", v=1)]
refuses = [dict(c="stop"), banc("plan"), *joue(), *direct(), dict(c="retour", i=0)]
soiree = lambda *attendus, **plus: dict(dict(soiree=True, reel=True, attendus=["^" + a for a in attendus]), **plus)


def tardif(p, reste):
    """La même transition, avec un départ à `reste` temps de la fin du fichier du sortant."""
    duree = next(m["g"]["duree"] for m in liste if m["cle"] == p["a"]["cle"])
    return dict(p, depart=int((duree - p["a"]["t0"]) * p["a"]["bpm"] / 60) - reste)


def vers(p, bpm):
    """La même transition, l'entrant à un autre tempo."""
    return dict(p, b=dict(p["b"], bpm=bpm))


SCENARIOS.update({
    "OCT": ("soirée : 80 -> 112,83, la vitesse laissée sur le deck ne fait pas partir l'entrant au double", [vers(plan(3, None), 112.83)],
            direct() + [fin("^fini 3", 5)], 2000,
            soiree("cale 3 entrant 80.00 sortant 80.00", "fini 3 tempo 112.83", interdits=["^(ERREUR|ATTENTION)"], vitesse=1.0106)),
    "G": ("soirée : du début du fichier, deux transitions, puis la fin du plan", [plan(3, None), plan(4, None)],
          direct() + [fin("^dernier 4", 20)], 2000,
          soiree("joue 3", "pret 3", "depart 3 a 238", "fini 3", "pret 4", "depart 4 a 164", "fini 4", "dernier 4", "etat 4 fin", interdits=["^(ERREUR|REFUS|ATTENTION|arret)"])),
    "I": ("soirée : l'entrant ne se charge pas, le sortant joue toujours ; relancé en panne, puis réparé", [plan(3, None), plan(4, None)],
          direct() + [banc("panne", v=True, quand="^joue 3"), retiens(False, quand="^echec 3", plus=5), banc("panne", v=False, quand="^echec 3", plus=5), retiens(False),
                      fin("^fini 3")], 2000,
          soiree("joue 3", "ERREUR deck 2", "echec 3", "ERREUR deck 2", "echec 3", "pret 3", "depart 3 a 238", "fini 3", interdits=["^arret"])),
    "I1": ("soirée : le premier morceau ne se charge pas, puis réparé", [plan(3, None)],
           [banc("panne", v=True)] + direct() + [banc("panne", v=False, quand="^echec 3", plus=5), retiens(False), fin("^depart 3")], 2000,
           soiree("ERREUR deck 1", "echec 3", "joue 3", "pret 3", "depart 3 a 238", interdits=["^arret"])),
    "I2": ("soirée : l'entrant suivant ne se charge qu'après le point de départ, le sortant tourne en boucle", [plan(3, None), plan(4, None)],
           direct() + [banc("panne", v=True, quand="^depart 3"), banc("panne", v=False, quand="^retenu 4", plus=60), retiens(False), fin("^fini 4")], 2000,
           soiree("depart 3 a 238", "fini 3", "retenu 4", "echec 4", "pret 4", "relache 4", "depart 4 a 164", "fini 4", "dernier 4", interdits=["^arret"], comptes={"^retenu": 1})),
    "H": ("soirée : retenue 10 minutes puis relâche au milieu de la boucle, départ au début de la boucle", [plan(3, None), plan(4, None)],
          direct() + [retiens(True, quand="^pret 3"), retiens(False, quand="^retenu 3", plus=605), fin("^fini 4")], 2000,
          soiree("pret 3", "retenu 3", "etat 3 attente .* 1 1 1", "relache 3", "depart 3 a 238", "fini 3", "depart 4 a 164", "fini 4",
                 comptes={"^retenu": 1, "^relache": 1, "^depart": 2}, interdits=["^(ERREUR|REFUS|ATTENTION|arret)"])),
    "H1": ("soirée : Mixxx pose la boucle 0,9 seconde trop tard, le départ reste sur une barre", [plan(3, None)],
           direct() + [retiens(True, quand="^pret 3"), retiens(False, quand="^retenu 3", plus=30), fin("^depart 3")], 2000,
           soiree("retenu 3", "relache 3", "depart 3 a 242", retardBoucle=900)),
    "H2": ("soirée : Mixxx pose la boucle 1,6 seconde trop tard, après que le moteur y a renoncé", [plan(3, None)],
           direct() + [retiens(True, quand="^pret 3"), retiens(False, quand="^retenu 3", plus=300), fin("^depart 3")], 2000,
           soiree("retenu 3", "relache 3", "depart 3 a 242", retardBoucle=1600, comptes={"^retenu": 2})),
    "H3": ("soirée : retenue à 10 temps de la fin du fichier, boucle plus courte", [tardif(plan(3, None), 10)],
           direct() + [retiens(True, quand="^pret 3"), retiens(False, quand="^retenu 3", plus=60), fin("^depart 3")], 2000,
           soiree("retenu 3", "relache 3", "depart 3")),
    "H4": ("soirée : boucle levée à la main pendant la retenue, reposée à la barre suivante", [plan(3, None)],
           direct() + [retiens(True, quand="^pret 3"), banc("regle", deck=1, k="reloop_toggle", v=1, quand="^retenu 3", plus=20), retiens(False, quand="^retenu 3", plus=20), fin("^depart 3")], 2000,
           soiree("retenu 3", "retenu 3", "relache 3", "depart 3")),
    "H5": ("soirée : retenue à 3 temps de la fin du fichier, boucle de 2 temps posée trop tard : le moteur garde sa propre boucle", [tardif(plan(3, None), 3)],
           direct() + [retiens(True, quand="^pret 3"), retiens(False, quand="^retenu 3", plus=60), fin("^depart 3")], 2000,
           soiree("retenu 3", "etat 3 attente .* 1 1 1", "relache 3", "depart 3", retardBoucle=900, auBout=300)),
    "M": ("soirée : « maintenant » pendant l'attente, puis sur un sortant en boucle", [plan(3, None), plan(4, None)],
          direct() + [dict(c="maintenant", quand="^pret 3", plus=30), dict(c="maintenant", plus=20), retiens(True, quand="^pret 4"),
                      dict(c="maintenant", quand="^retenu 4", plus=30), fin("^depart 4")], 2000,
          soiree("pret 3", "depart 3 a 42.* horloge 0\\.", "REFUS", "fini 3", "retenu 4", "relache 4", "depart 4 a 164", comptes={"^depart": 2, "^REFUS": 1})),
    "M1": ("soirée : « maintenant » annulé par « retenir », puis sans entrant prêt, puis hors du set", [plan(3, None)],
           [dict(c="maintenant"), retiens(True)] + direct() + [dict(c="maintenant"), dict(c="maintenant", quand="^pret 3", plus=30), retiens(True, plus=0.1), retiens(False, quand="^retenu 3", plus=3), fin("^depart 3")], 2000,
           soiree("REFUS", "REFUS", "REFUS", "pret 3", "retenu 3", "relache 3", "depart 3 a 238")),
    "J": ("soirée : lâcher pendant l'attente, rien ne bouge, puis reprise avant le point de départ", [plan(3, None), plan(4, None)],
          direct() + lache("^pret 3", 20) + reprise(20) + [fin("^fini 4")], 2000,
          soiree("pret 3", "lache", "reprise 3 deck 1", "pret 3", "depart 3 a 238", "fini 3", "depart 4 a 164", "fini 4", interdits=["^(ERREUR|REFUS|ATTENTION|arret)"])),
    "J1": ("soirée : lâcher au milieu de la transition, les deux decks jouent, puis reprise", [plan(3, None), plan(4, None)],
           direct() + lache("^milieu 3", 0) + reprise(10) + [fin("^dernier 4")], 2000,
           soiree("milieu 3", "lache", "reprise [34] deck [12]", "dernier 4", interdits=["^(ERREUR|REFUS|arret)"])),
    "J2": ("soirée : lâcher un sortant en boucle, la boucle reste ; la reprise la lève", [plan(3, None)],
           direct() + [retiens(True, quand="^pret 3")] + lache("^retenu 3", 40) + reprise(60) + [fin("^fini 3")], 2000,
           soiree("retenu 3", "lache", "reprise 3 deck 1", "pret 3", "depart 3 a 2", "fini 3", interdits=["^(ERREUR|REFUS|ATTENTION|arret)"])),
    "K": ("soirée : script rechargé pendant l'attente, reprise avant le point de départ", [plan(3, None), plan(4, None)],
          direct() + recharge("^pret 3", 20) + reprise(30) + [fin("^fini 4")], 2000,
          soiree("pret 3", "bonjour", "reprise 3 deck 1", "pret 3", "depart 3 a 238", "fini 3", "depart 4 a 164", "fini 4", interdits=["^(ERREUR|REFUS|ATTENTION|arret)"])),
    "K1": ("soirée : script rechargé, reprise après le point de départ : prochaine barre de mesure", [plan(3, None)],
           direct() + recharge("^pret 3", 170) + reprise(20) + [fin("^fini 3")], 2000,
           soiree("bonjour", "reprise 3 deck 1", "pret 3", "depart 3 a 2[56]\\d", "fini 3", interdits=["^(ERREUR|REFUS|ATTENTION|arret)"])),
    "K2": ("soirée : script rechargé au début de la transition, le sortant est encore le plus fort", [plan(3, None), plan(4, None)],
           direct() + recharge("^depart 3", 6) + reprise(2) + [fin("^fini 4")], 2000,
           soiree("depart 3", "bonjour", "reprise 3 deck 1", "pret 3", "depart 3", "fini 3", "depart 4 a 164", "fini 4", interdits=["^(ERREUR|REFUS|arret)"])),
    "K3": ("soirée : script rechargé à la fin de la transition, l'entrant est le plus fort", [plan(3, None), plan(4, None)],
           direct() + recharge("^milieu 3", 44) + reprise(2) + [fin("^fini 4")], 2000,
           soiree("depart 3", "bonjour", "reprise 4 deck 2", "pret 4", "depart 4", "fini 4", interdits=["^(ERREUR|REFUS|arret)"])),
    "K4": ("soirée : script rechargé, entrant encore transposé ; son retour a lieu à sa mesure", [plan(3, dict(s=s, retour=40, en=0)), plan(4, None)],
           direct() + recharge("^fini 3", 4) + reprise(4) + [fin("^fini 4")], 2000,
           soiree("fini 3", "bonjour", "reprise 4 deck 2", "ton 3 deck 2 revenu a 0 a 156", "depart 4 a 164", "fini 4", interdits=["^(ERREUR|REFUS|ATTENTION|arret)"])),
    "K5": ("soirée : script rechargé, reprise après la mesure du retour : retour en douceur", [plan(3, dict(s=s, retour=30, en=0)), plan(4, None)],
           direct() + recharge("^milieu 3", 36) + reprise(8) + [fin("^fini 4")], 2000,
           soiree("milieu 3", "bonjour", "reprise 4 deck 2", "ton 3 deck 2 revenu a 0", "depart 4", "fini 4", interdits=["^(ERREUR|REFUS|arret)"])),
    # auBout : le fichier du sortant se termine pendant qu'il est audible, avec au plus tant de millisecondes de silence.
    "K6": ("soirée : reprise à 2 secondes de la fin du fichier du sortant", [tardif(plan(3, None), 10)],
           direct() + recharge("^pret 3", 5) + reprise(None, t=279.2) + [fin("^fini 3")], 2000,
           soiree("bonjour", "reprise 3 deck 1", "pret 3", "depart 3", "fini 3", auBout=300)),
    "K8": ("soirée : reprise à une demi-seconde de la fin du fichier, plus de barre avant la fin", [tardif(plan(3, None), 10)],
           direct() + recharge("^pret 3", 5) + reprise(None, t=281.6) + [fin("^fini 3")], 2000,
           soiree("bonjour", "reprise 3 deck 1", "pret 3", "depart 3", "fini 3", auBout=300)),
    "K7": ("soirée : reprises impossibles : rien ne joue, set en cours, dernier morceau du plan", [plan(4, None)],
           reprise(1) + direct() + [dict(c="reprise", quand="^pret 4")] + lache("^dernier 4", 5) + reprise(1) + [banc("intact"), banc("assez", plus=5)], 2000,
           soiree("ERREUR reprise : aucun deck ne joue", "REFUS set en cours", "dernier 4", "lache", "ERREUR reprise : \\[.*\\] n'est pas dans le plan", comptes={"^reprise": 0})),
    "L": ("soirée : écoutes et arrêt refusés pendant l'attente, la transition et la fin, puis tout couper", [plan(4, None)],
          direct() + [o for quand in ("^pret 4", "^milieu 4", "^dernier 4")
                      for o in [banc("photo", quand=quand, plus=1), *copy.deepcopy(refuses), banc("intact")]] + [dict(c="stop", force=True, plus=3)], 2000,
          soiree("pret 4", *["REFUS set en cours"] * 5, "depart 4 a 164", *["REFUS set en cours"] * 5, "dernier 4", *["REFUS set en cours"] * 5, "arret")),
    "N": ("soirée : plan incomplet, ni départ ni reprise, rien ne bouge ; puis le plan entier", [plan(3, None), plan(4, None)],
          [banc("plan", v=1), banc("photo")] + direct() + [dict(c="reprise"), banc("intact", plus=5), banc("plan")] + direct() + lache("^pret 3", 10)
          + [banc("plan", v=1), dict(c="reprise"), *direct(), banc("intact"), banc("intact", plus=5)] + reprise(5) + [fin("^fini 4")], 2000,
          soiree("ERREUR plan incomplet : 2 attendues, 1 recues", "ERREUR plan incomplet", "joue 3", "lache", "ERREUR plan incomplet", "ERREUR plan incomplet",
                 "reprise 3 deck 1", "depart 3 a 238", "depart 4 a 164", "fini 4", comptes={"^ERREUR": 4, "^joue": 1, "^reprise": 1})),
    "P": ("soirée : playlist en panne 90 secondes, personne ne touche à rien", [plan(3, None), plan(4, None)],
          direct() + [banc("panne", v=True, quand="^fini 3"), banc("panne", v=False, plus=90), fin("^fini 4")], 2000,
          soiree("fini 3", "retenu 4", "echec 4", "relance chargement 4", "pret 4", "relache 4", "depart 4 a 164", "fini 4", interdits=["^(arret|REFUS)"], comptes={"^retenu": 1})),
    "P1": ("soirée : le premier morceau ne se charge pas, relancé sans geste ; battement dès le chargement", [plan(3, None)],
           [banc("panne", v=True)] + direct() + [banc("panne", v=False, quand="^echec 3", plus=5), fin("^depart 3")], 2000,
           soiree("etat 3 chargement", "echec 3", "relance chargement 3", "joue 3", "pret 3", "depart 3 a 238", interdits=["^arret"], comptes={"^relance chargement": 1})),
    "P2": ("soirée : la relance du chargement ne lève pas une retenue voulue", [plan(3, None), plan(4, None)],
           direct() + [banc("panne", v=True, quand="^fini 3"), retiens(True, quand="^echec 4"), banc("panne", v=False), retiens(False, quand="^pret 4", plus=60), fin("^fini 4")], 2000,
           soiree("echec 4", "relance chargement 4", "pret 4", "etat 4 attente .* 1 1 1", "relache 4", "depart 4 a 164", "fini 4", interdits=["^arret"])),
    "P3": ("soirée : le deck à charger joue à la main, volume ouvert : pas de relance tant qu'il s'entend", [plan(3, None), plan(4, None)],
           direct() + [banc("panne", v=True, quand="^fini 3"), banc("panne", v=False, quand="^echec 4", plus=1), banc("regle", deck=1, k="playposition", v=0),
                       banc("regle", deck=1, k="play", v=1), banc("photo"), banc("intact", plus=60), banc("regle", deck=1, k="volume", v=0), fin("^fini 4")], 2000,
           soiree("retenu 4", "echec 4", "relance chargement 4", "pret 4", "depart 4 a 164", "fini 4", relanceMax=90000, interdits=["^arret"], comptes={"^relance chargement": 1})),
    "P4": ("soirée : lâcher après un chargement raté, l'échec est oublié ; la reprise charge sans relance", [plan(3, None)],
           direct() + [banc("panne", v=True, quand="^joue 3")] + lache("^echec 3", 3) + [banc("panne", v=False)] + reprise(30) + [fin("^fini 3")], 2000,
           soiree("echec 3", "lache", "reprise 3 deck 1", "pret 3", "depart 3 a 238", "fini 3", interdits=["^(arret|REFUS)"], comptes={"^relance chargement": 0})),
    # silence : durée tolérée sans deck audible, le temps que le moteur relance un deck mis en pause à la main.
    "Q": ("soirée : le sortant en pause pendant l'attente", [plan(3, None)],
          direct() + [pause(1, quand="^pret 3", plus=20), fin("^fini 3")], 2000,
          soiree("pret 3", "relance lecture 3 deck 1", "depart 3 a 238", "fini 3", silence=2100, interdits=["^(ERREUR|REFUS|ATTENTION|arret)"], comptes={"^relance lecture": 1})),
    "Q1": ("soirée : l'entrant en pause en pleine transition", [plan(3, None), plan(4, None)],
           direct() + [pause(2, quand="^milieu 3"), fin("^fini 4")], 2000,
           soiree("milieu 3", "relance lecture 3 deck 2", "fini 3", "depart 4 a 164", "fini 4", silence=2100, interdits=["^(ERREUR|REFUS|ATTENTION|arret)"], comptes={"^relance lecture": 1})),
    "Q2": ("soirée : le sortant en pause au début de la transition, qui garde sa durée", [plan(4, None)],
           direct() + [pause(1, quand="^depart 4", plus=6), fin("^fini 4")], 2000,
           soiree("depart 4", "relance lecture 4 deck 1", "milieu 4", "fini 4", silence=2100, interdits=["^(ERREUR|REFUS|arret)"], comptes={"^relance lecture": 1})),
    "Q3": ("soirée : le dernier morceau en pause, relancé ; à la fin de son fichier, non", [plan(4, None)],
           direct() + [pause(2, quand="^dernier 4", plus=5), banc("regle", deck=2, k="playposition", v=0.99, quand="^relance lecture"), banc("assez", plus=30)], 2000,
           soiree("dernier 4", "relance lecture 4 deck 2", auBout=60000, silence=60000, interdits=["^(ERREUR|REFUS|arret)"], comptes={"^relance lecture": 1})),
    "Q4": ("soirée : en pause après « lâcher », puis tout coupé : rien ne repart", [plan(3, None)],
           direct() + lache("^pret 3", 10) + [pause(1), banc("photo"), banc("intact", plus=20), banc("regle", deck=1, k="play", v=1)] + reprise(1)
           + [dict(c="stop", force=True, quand="^pret 3", plus=5), banc("photo"), banc("intact", plus=20)], 2000,
           soiree("lache", "reprise 3 deck 1", "pret 3", "arret", silence=30000)),
    "R": ("soirée : boucle de 4 temps posée à la main une minute avant le départ", [plan(3, None)],
          direct() + boucle(1, 4, quand="^pret 3", plus=60) + [fin("^fini 3")], 2000,
          soiree("pret 3", "boucle levee 3", "depart 3 a 238", "fini 3", interdits=["^(ERREUR|REFUS|ATTENTION|arret|retenu)"], comptes={"^boucle levee": 1})),
    "R1": ("soirée : boucle de 16 temps posée à la main juste avant le départ, qui le contient : laissée, levée au départ", [plan(3, None)],
           direct() + boucle(1, 16, quand="^etat 3 attente (22[6-9]|23[0-4])") + [fin("^fini 3")], 2000,
           soiree("depart 3 a 238", "fini 3", interdits=["^(ERREUR|REFUS|ATTENTION|arret|retenu)"])),
})


def limite(k, loops, **plus):
    """La transition k avec ces loops, au dernier départ que le compilateur accepte."""
    t = dict(copy.deepcopy(tr[k - 1]), accorde=None, loops=[dict(zip(("d", "a", "taille", "n"), l)) for l in loops], **plus)
    for depart in range(int(t["a"]["mesures"]), 0, -1):
        try:
            p = sc.compiler_un(dict(t, depart=depart), presets, k)
            return dict(p, depart=p["depart"] + 4 * int(os.environ.get("TROP_TARD", 0)))      # contre-essai : le banc doit échouer
        except sc.Erreur:
            pass
    raise SystemExit(f"transition {k} : aucun départ possible")


# Départ à la limite : les loops retiennent le sortant, son fichier ne doit pas finir avant la transition.
au_bord = {"U": ("une mesure répétée 4 fois vers la fin", [("a", 28, 1, 4)], {}), "U1": ("4 mesures répétées 4 fois dès le début", [("a", 0, 4, 4)], {}),
           "U2": ("trois loops à la suite, comme loop-cut", [("a", 0, 1, 4), ("a", 4, 0.5, 4), ("a", 6, 0.25, 8)], {}),
           "U3": ("sans calage", [("a", 8, 1, 8)], dict(sync=False))}
for nom, (texte, loops, plus) in au_bord.items():
    for suffixe, k in (("", 3), ("b", 11)):
        SCENARIOS[nom + suffixe] = (f"départ à la limite, transition {k} : {texte}", [limite(k, loops, **plus)], direct() + [fin(f"^fini {k}")], 2000,
                                 soiree(f"depart {k} ", f"fini {k}", interdits=["^(ERREUR|REFUS|ATTENTION|arret|retenu)"], auBord=True))
# La liste du set n'est pas affichée dans Mixxx : le script la rouvre par la barre de gauche.
vue = lambda quand=None, **v: dict(banc("barre", v=v), **(dict(quand=quand) if quand else {}))
premier = {k: liste[0][k] for k in ("cle", "row", "titre")}
ouvre = dict(c="ouvre", cles=[m["cle"] for m in liste], rang=2, m=premier)
for nom, texte, depart in (
        ("V1", "Mixxx vient de démarrer : « Tracks » affiché, « Playlists » replié", vue(vue="tracks", playlists=False)),
        ("V2", "une crate affichée, « Playlists » déplié", vue(vue="crates")),
        ("V3", "« Tracks » affiché et déplié, « Playlists » replié", vue(vue="tracks", tracks=True, playlists=False)),
        ("V4", "« Auto DJ » affiché et déplié, « Playlists » déplié", vue(vue="auto", auto=True)),
        ("V5", "une autre playlist affichée, qui contient des morceaux du set", vue(vue="verifier")),
        ("V6", "une recherche restée dans le champ masque la liste", vue(filtre=True)),
        ("V7", "« Serato » affiché, tout en bas", vue(vue="serato", playlists=False))):
    SCENARIOS[nom] = (f"liste à rouvrir : {texte}", [plan(3, None)], [depart] + joue(avant=2) + [banc("assez", quand="^joue 3", plus=2)], 200, dict(exige=["^pret 3", "^joue 3"]))
SCENARIOS.update({
    "V8": ("liste à rouvrir : au démarrage de Mixxx, sans rien jouer, puis une écoute", [plan(3, None)],
           [vue(vue="tracks", playlists=False), ouvre, banc("deck", deck=1, v=premier["cle"], quand="^liste du set prete"), banc("vue", v="set"), *joue(avant=2),
            banc("assez", quand="^joue 3", plus=2)], 200, dict(exige=["^liste du set prete", "^joue 3"])),
    "V12": ("liste à rouvrir : deuxième écoute, « Tracks » affiché entre les deux", [plan(3, None), plan(4, None)],
            joue(avant=2) + [dict(c="stop", quand="^joue 3", plus=1), vue(vue="tracks"), dict(joue(avant=2)[0], i=1), banc("assez", quand="^joue 4", plus=2)],
            200, dict(exige=["^joue 3", "^liste du set rouverte", "^joue 4"])),
    "V13": ("liste à rouvrir : deuxième écoute, une recherche tapée entre les deux", [plan(3, None), plan(4, None)],
            joue(avant=2) + [dict(c="stop", quand="^joue 3", plus=1), vue(filtre=True), dict(joue(avant=2)[0], i=1), banc("assez", quand="^joue 4", plus=2)],
            200, dict(exige=["^joue 3", "^liste du set rouverte", "^joue 4"])),
    "V14": ("ouverture d'avance interrompue par une écoute", [plan(3, None)],
            [vue(vue="tracks", playlists=False), ouvre] + [dict(o, **(dict(quand="^la liste affichee", plus=1) if i == 0 else {})) for i, o in enumerate(joue(avant=2))]
            + [banc("assez", quand="^joue 3", plus=2)], 200, dict(exige=["^pret 3", "^joue 3"])),
    "V9": ("ouverture d'avance refusée : un deck sert déjà", [plan(3, None)],
           joue(avant=8) + [banc("photo", quand="^joue 3", plus=1), ouvre, banc("intact"), banc("intact", plus=3), banc("assez")], 200, dict(exige=["^joue 3"])),
    "V10": ("soirée : quelqu'un change de vue pendant le set, la suite rouvre la liste", [plan(3, None), plan(4, None)],
            direct() + [vue(vue="tracks", quand="^depart 3"), fin("^fini 4")], 2000,
            soiree("depart 3 a 238", "liste du set rouverte", "pret 4", "depart 4 a 164", "fini 4", interdits=["^(ERREUR|REFUS|arret|echec|retenu)"])),
    "V11": ("soirée : lancée sur un Mixxx tout juste démarré", [plan(3, None)],
            [vue(vue="tracks", playlists=False)] + direct() + [fin("^fini 3")], 2000,
            soiree("liste du set rouverte", "joue 3", "pret 3", "depart 3 a 238", "fini 3", interdits=["^(ERREUR|REFUS|arret|echec|retenu)"])),
})
# Le roulement de loop-cut : la loop du sortant se raccourcit sans s'ouvrir, et l'entrant n'en est pas décalé.
roule = lambda k, **plus: sc.compiler_un(dict(copy.deepcopy(tr[k - 1]), comme="loop-cut", pistes={}, loops=[], **plus), presets, k)
SCENARIOS.update({
    "R1": ("roulement, écoute d'une transition", [roule(21)], joue() + [banc("assez", quand="^fini 21", plus=2)], 200, dict(exige=["^roulement 21 entrant -?[0-9] ms", "^fini 21"])),
    "R2": ("roulement en 4 mesures", [roule(21, duree=4)], joue() + [banc("assez", quand="^fini 21", plus=2)], 200, dict(exige=["^roulement 21 entrant -?[0-9] ms", "^fini 21"])),
    "R3": ("roulement en soirée, puis la suivante", [roule(21), plan(22, None)], direct() + [fin("^fini 22")], 2000,
           soiree("depart 21 ", "roulement 21 entrant -?[0-9] ms", "fini 21", "depart 22 ", "fini 22", interdits=["^(ERREUR|REFUS|ATTENTION|arret|echec|retenu)"])),
})
# Gain des entrants. Les sauts, les montées et les gains au-dessus de la courbe sont contrôlés partout (prelude.js, fin.js) ; ici, les cas.
# Les courbes sont écrites ici, en temps depuis l'entrée, et non tirées des mesures : elles couvrent le pire.
monte = lambda p, *points: dict(p, gain=[[p["entree"] + t, v] for t, v in points])
court, long = ((0, 9), (32, 9), (40, 4), (120, 0)), ((0, 9), (150, 8), (190, 3), (240, 0))
trois, quatre = monte(plan(3, None), *court), monte(plan(4, None), (0, 6), (40, 6), (90, 0))
gain = lambda deck, v, **plus: banc("gain", deck=deck, v=v, **plus)
rien = "^(ERREUR|REFUS|ATTENTION|arret)"
SCENARIOS.update({
    "W": ("gain : deux entrants boostés, chacun revient à 0 pendant son morceau", [trois, quatre],
          direct() + [gain(2, 9, quand="^pret 3", plus=60), gain(2, 0, quand="^gain 3 deck 2 revenu"), fin("^dernier 4", 60), gain(1, 0)], 2000,
          soiree("gain 3 deck 2 monte de 9.0 dB", "pret 3", "depart 3 a 238", "gain 3 deck 2 revenu a 0 a 120", "gain 4 deck 1 monte de 6.0 dB", "depart 4 a 164", "gain 4 deck 1 revenu a 0 a 129", interdits=[rien])),
    "W1": ("gain : encore boosté quand la transition suivante part, il finit pendant elle", [monte(plan(3, None), *long), quatre],
           direct() + [fin("^dernier 4", 60)], 2000,
           soiree("depart 3 a 238", "gain 4 deck 1 monte", "depart 4 a 164", "gain 3 deck 2 revenu a 0 a 240", "fini 4", interdits=[rien])),
    "W2": ("gain : encore boosté quand le morceau se termine, le deck est rendu à 0 à l'arrêt", [monte(plan(3, None), (0, 9), (2000, 0)), quatre],
           direct() + [gain(2, 0, quand="^fini 4"), fin("^dernier 4", 5)], 2000,
           soiree("depart 4 a 164", "fini 4", interdits=[rien], comptes={"^gain 3 deck 2 revenu": 0})),
    "W3": ("gain : lâché au milieu de la transition, il finit de redescendre seul", [trois, quatre],
           direct() + lache("^depart 3", 5) + [gain(2, 9), gain(2, 0, quand="^gain 3 deck 2 revenu a 0 a 120"), banc("assez", plus=1)], 2000,
           soiree("depart 3 a 238", "lache", "gain 3 deck 2 revenu", interdits=[rien])),
    "W4": ("gain : lâché quand l'entrant est prêt, à l'arrêt : 0 tout de suite ; la reprise le remet", [trois, quatre],
           direct() + lache("^pret 3", 10) + [gain(2, 0)] + reprise(10) + [gain(2, 9, quand="^pret 3"), fin("^fini 4")], 2000,
           soiree("pret 3", "lache", "reprise 3 deck 1", "gain 3 deck 2 monte de 9.0", "depart 3 a 238", "fini 4", interdits=[rien])),
    "W5": ("gain : script rechargé pendant la descente, la reprise lui rend sa courbe", [monte(plan(3, None), *long), quatre],
           direct() + recharge("^milieu 3", 44) + reprise(1) + [fin("^dernier 4", 5)], 2000,
           soiree("bonjour", "reprise 4 deck 2", "pret 4", "gain 3 deck 2 revenu a 0 a 240", "fini 4", gainLibre=True, interdits=["^(ERREUR|REFUS|arret)"])),
    "W6": ("gain : script rechargé, l'entrant prêt à l'arrêt revient à 0 ; la reprise le remet", [trois, quatre],
           direct() + recharge("^pret 3", 10) + [gain(2, 0, plus=1)] + reprise(5) + [gain(2, 9, quand="^pret 3"), fin("^fini 4")], 2000,
           soiree("bonjour", "reprise 3 deck 1", "gain 3 deck 2 monte de 9.0", "depart 3 a 238", "fini 4", interdits=[rien])),
    "W7": ("gain : script rechargé sans reprise, il redescend lentement", [trois],
           direct() + recharge("^depart 3", 5) + [gain(2, 5, plus=4), gain(2, 0, plus=6), banc("assez", plus=1)], 2000,
           soiree("bonjour", "gain 0 deck 2 revenu a 0", gainLibre=True, interdits=[rien])),
    "W8": ("gain : « maintenant », puis une retenue de dix minutes", [trois, quatre],
           direct() + [dict(c="maintenant", quand="^pret 3", plus=30), retiens(True, quand="^pret 4"), gain(1, 6, quand="^retenu 4", plus=600), retiens(False), fin("^fini 4")], 2000,
           soiree("depart 3 a 4", "fini 3", "retenu 4", "relache 4", "depart 4 a 164", "fini 4", interdits=[rien])),
    "W9": ("gain : écoute arrêtée en pleine transition, puis relancée", [trois, quatre],
           joue() + [dict(c="stop", quand="^depart 3", plus=5), gain(2, 0), *joue(), banc("assez", quand="^fini 3")], 400, dict(exige=["^arret", "^fini 3"])),
    "W10": ("gain : écoute démarrée au milieu de la transition, le gain est celui de cet endroit", [trois],
            joue(avant=0, depuis=80) + [gain(2, 2, quand="^pret 3"), banc("assez", quand="^fini 3")], 400, dict(exige=["^gain 3 deck 2 monte de 2.0 dB", "^fini 3"])),
    "W11": ("gain : écoute démarrée après la descente, aucun gain", [monte(plan(3, None), (0, 9), (40, 0))],
            joue(avant=0, depuis=80) + [gain(2, 0, quand="^pret 3"), banc("assez", quand="^fini 3")], 400, dict(exige=["^fini 3"])),
    "W12": ("gain : écoute du retour de tonalité seul", [monte(plan(3, dict(s=s, retour=17, en=2)), *long)],
            [dict(c="retour", i=0), gain(1, 8.7, quand="^gain 3 deck 1 monte"), banc("assez", quand="^ton 3", plus=3)], 200, dict(exige=["^gain 3 deck 1 monte", "^ton 3"])),
    "W13": ("gain : potard baissé à la main, sous la courbe puis sous le neutre : le moteur n'y touche plus, et le deck repart de 0", [monte(plan(3, None), *long), quatre],
            direct() + [banc("regle", deck=2, k="pregain", v=1.4125, quand="^milieu 3"), gain(2, 3, plus=30), banc("regle", deck=2, k="pregain", v=0.5), gain(2, -6, plus=30),
                        gain(2, 0, quand="^fini 4"), fin("^dernier 4", 5)], 2000,
            soiree("depart 3 a 238", "depart 4 a 164", "fini 4", gainLibre=True, interdits=[rien])),
    "W14": ("gain : après « lâcher », un autre morceau chargé à la main sur le deck boosté", [monte(plan(3, None), *long), quatre],
            direct() + lache("^pret 4", 1) + [gain(1, 0), pause(2), banc("regle", deck=2, k="LoadSelectedTrack", v=1), gain(2, 0, plus=0.1), banc("assez", plus=1)], 2000,
            soiree("fini 3", "lache", silence=5000, interdits=[rien])),
    "W15": ("gain : l'entrant boosté mis en pause en pleine transition, relancé au même niveau", [monte(plan(3, None), *long), quatre],
            direct() + [pause(2, quand="^milieu 3"), fin("^fini 4")], 2000,
            soiree("milieu 3", "relance lecture 3 deck 2", "fini 3", "fini 4", silence=2100, interdits=[rien], comptes={"^relance lecture": 1})),
    "W16": ("gain : l'entrant ne se charge qu'à la relance, il part boosté comme prévu", [trois, quatre],
            direct() + [banc("panne", v=True, quand="^fini 3"), banc("panne", v=False, plus=90), gain(1, 6, quand="^pret 4"), fin("^fini 4")], 2000,
            soiree("echec 4", "relance chargement 4", "pret 4", "depart 4 a 164", "fini 4", interdits=["^(arret|REFUS)"])),
})
# Avancer dans le morceau en cours. Le départ de la transition ne bouge pas ; les refus ne changent rien.
saute = lambda i, vers, **plus: dict(dict(c="saute", i=i, vers=vers), **plus)
SCENARIOS.update({
    "S1": ("saut : au milieu du morceau, puis la transition part à son endroit, et la suivante aussi", [plan(3, None), plan(4, None)],
           direct() + [saute(3, 150, quand="^pret 3", plus=5), fin("^fini 4")], 2000,
           soiree("pret 3", "saut 3 de .* a 1(48|49|50|51|52)\\.", "depart 3 a 238", "fini 3", "depart 4 a 164", "fini 4", comptes={"^saut": 1}, interdits=[rien])),
    "S2": ("saut : visé après la transition, il s'arrête deux mesures avant", [plan(3, None)],
           direct() + [saute(3, 9999, quand="^pret 3", plus=5), fin("^fini 3")], 2000,
           soiree("pret 3", "saut 3 de .* a 2(26|27|28|29|30)\\.", "depart 3 a 238", "fini 3", interdits=[rien])),
    "S3": ("saut refusé : en arrière, mauvaise transition, passage lancé, pendant la transition et le chargement", [plan(3, None), plan(4, None)],
           direct() + [saute(3, 1, quand="^pret 3", plus=20), saute(4, 150), dict(c="maintenant"), saute(3, 150), saute(3, 239, quand="^depart 3", plus=3), saute(4, 100, plus=0.1), fin("^fini 4")], 2000,
           soiree("pret 3", "depart 3", "fini 3", "depart 4 a 164", "fini 4", comptes={"^REFUS saut": 5, "^saut": 0})),
    "S4": ("saut refusé pendant la boucle d'un morceau retenu ; retenu avant la boucle, le saut passe", [plan(3, None), plan(4, None)],
           direct() + [retiens(True, quand="^pret 3"), saute(3, 200, plus=5), saute(3, 230, quand="^retenu 3", plus=8), retiens(False, plus=5), fin("^depart 4")], 2000,
           soiree("saut 3", "retenu 3", "REFUS saut", "relache 3", "depart 3 a 238", "depart 4 a 164", comptes={"^saut": 1, "^REFUS": 1})),
    "S5": ("saut : le gain ajouté à l'intro tombe avec le saut", [monte(plan(3, None), (0, 9), (135, 9), (150, 0)), quatre],
           direct() + [gain(2, 9, quand="^pret 4", plus=1), saute(4, 9999), gain(2, 0, plus=0.2), fin("^fini 4")], 2000,
           soiree("fini 3", "saut 4", "depart 4 a 164", "fini 4", gainLibre=True, interdits=[rien])),
    "S6": ("saut : dès que le suivant est prêt, au plus loin", [plan(3, None), plan(4, None)],
           direct() + [saute(4, 9999, quand="^pret 4", plus=0.1), fin("^fini 4")], 2000,
           soiree("fini 3", "pret 4", "saut 4", "depart 4 a 164", "fini 4", interdits=[rien])),
    "S7": ("saut : deux de suite", [plan(3, None)],
           direct() + [saute(3, 80, quand="^pret 3", plus=5), saute(3, 180, plus=0.2), fin("^fini 3")], 2000,
           soiree("pret 3", "saut 3", "saut 3", "depart 3 a 238", "fini 3", comptes={"^saut": 2}, interdits=[rien])),
})
# Retour de l'entrant à son BPM. La transition 6 va de 89,67 à 98 bpm en 32 temps, la suivante part 136 temps après l'entrée. Le tempo de l'entrant
# et la place du sortant sont contrôlés à chaque tick, dans tous les scénarios (« controlerMontee », fin.js) ; ici, les cas.
def revient(k, retour, en, **plus):
    """La transition k, l'entrant ramené à son BPM à partir de `retour` temps après son entrée (None : à la fin), en `en` temps."""
    t = dict(copy.deepcopy(tr[k - 1]), **plus)
    t["bpm"] = dict(retour=None if retour is None else t["entree"] + retour / 4, en=en / 4)
    return sc.compiler_un(t, presets, k, tr[k])


tempo = lambda deck, bpm, **plus:banc("vaut", **dict(dict(deck=deck, k="bpm", v=bpm, pres=0.01), **plus))
revenu = lambda k, deck, a: f"bpm {k} deck {deck} revenu a \\S+ a {a}\\S* temps"
SCENARIOS.update({
    "Z1": ("retour au BPM d'un coup, pendant la transition", [revient(6, 16, 0)], joue() + [banc("assez", quand="^fini 6", plus=2)], 200, dict(exige=[revenu(6, 2, "19\\."), "^fini 6 tempo 98.00"])),
    "Z2": ("retour au BPM en 32 temps, du milieu de la transition à la moitié du morceau", [revient(6, 16, 32), plan(7, None)], direct() + [fin("^depart 7")], 2000,
           soiree("depart 6 a 359", "fini 6 tempo 93", revenu(6, 2, "5[12]\\."), "depart 7 a 13[89]", interdits=[rien])),
    "Z3": ("retour au BPM en 16 temps à la fin de la transition", [revient(6, None, 16), plan(7, None)], direct() + [fin("^depart 7")], 2000,
           soiree("depart 6 a 359", "fini 6 tempo 89.67", revenu(6, 2, "5[12]\\."), "depart 7 a 13[89]", interdits=[rien])),
    "Z4": ("retour au BPM d'un coup à la fin, puis la suivante revient aussi", [revient(6, None, 0), revient(7, 16, 64)], direct() + [fin("^dernier 7", 40)], 2000,
           soiree("depart 6 a 359", "fini 6 tempo 89.67", revenu(6, 2, "3[45]\\."), "depart 7 a 13[89]", revenu(7, 1, "24[56]\\."), interdits=[rien])),
    "Z5": ("retour au BPM qui finit juste au départ de la suivante", [revient(6, 8, 128), revient(7, 0, 0)], direct() + [fin("^fini 7")], 2000,
           soiree("fini 6", revenu(6, 2, "13[89]\\."), "depart 7 a 13[89]", "cale 7 entrant 98.00 sortant 98.00", revenu(7, 1, "165\\."), "fini 7", interdits=[rien])),
    "Z6": ("retour au BPM d'un coup, au départ même de la suivante", [revient(6, 136, 0), plan(7, None)], direct() + [fin("^fini 7")], 2000,
           soiree("fini 6 tempo 89.67", revenu(6, 2, "13[89]\\."), "depart 7 a 13[89]", "cale 7 entrant 98.00 sortant 98.00", "fini 7", interdits=[rien])),
    "Z7": ("retour au BPM en 6 temps pendant le roulement de loop-cut", [revient(28, 25, 6), plan(29, None)], direct() + [fin("^depart 29")], 2000,
           soiree("depart 28", revenu(28, 2, "67\\."), "roulement 28 entrant -?[0-9] ms", "fini 28 tempo 150.00", "depart 29", interdits=[rien])),
    "Z8": ("retour au BPM pendant une loop du sortant, puis une de l'entrant qui le suspend",
           [revient(6, 4, 24, loops=[dict(d="a", a=0, taille=1, n=3), dict(d="b", a=4, taille=1, n=2)]), plan(7, None)], direct() + [fin("^depart 7")], 2000,
           soiree("depart 6 a 359", "fini 6", revenu(6, 2, "3[12]\\."), "depart 7 a 13[89]", interdits=[rien])),
    "Z9": ("« maintenant » pendant le retour au BPM : la suivante se cale au tempo où il en est", [revient(6, 40, 80), plan(7, None)],
           direct() + [dict(c="maintenant", quand="^pret 7", plus=20), fin("^fini 7")], 2000,
           soiree("fini 6", "bpm 6 deck 2 interrompu a 9[1-5]", "depart 7", "cale 7 entrant 9[1-5]", "fini 7 tempo 102.33", interdits=["^(ERREUR|REFUS|arret)"], comptes={"^bpm": 1})),
    "Z10": ("retour au BPM pendant que l'entrant suivant, sans calage, se prépare : son tempo n'en bouge pas", [revient(6, 24, 112), sc.compiler_un(dict(tr[6], sync=False), presets, 7)],
            direct() + [tempo(1,102.333, quand="^pret 7", plus=20), fin("^fini 7")], 2000,
            soiree("fini 6", revenu(6, 2, "13[89]\\."), "depart 7 a 13[89]", "fini 7 tempo 102.33", interdits=[rien])),
    "Z11": ("saut avant, puis pendant, puis après le retour au BPM", [revient(6, 48, 64), plan(7, None)],
            direct() + [saute(7, 48, quand="^pret 7", plus=0.5), tempo(2,89.667, plus=0.2), saute(7, 80), saute(7, 9999, plus=5), tempo(2,98, plus=0.2), fin("^fini 7")], 2000,
            soiree("fini 6", "saut 7", "saut 7", "saut 7", "bpm 6 deck 2 revenu", "depart 7 a 13[89]", "fini 7", comptes={"^saut": 3}, interdits=[rien])),
    "Z12": ("retenue dès la fin du retour au BPM", [revient(6, 8, 128), plan(7, None)], direct() + [retiens(True, quand="^pret 7"), retiens(False, quand="^retenu 7", plus=60), fin("^fini 7")], 2000,
            soiree("fini 6", "bpm 6 deck 2 revenu", "relache 7", "depart 7 a 13[89]", "fini 7", interdits=[rien], comptes={"^bpm": 1})),
    "Z13": ("lâcher pendant le retour au BPM : le tempo reste où il est ; la reprise le finit à l'heure prévue", [revient(6, 24, 96), plan(7, None)],
            direct() + lache("^pret 7", 15) + reprise(5) + [fin("^fini 7")], 2000,
            soiree("fini 6", "lache", "reprise 7 deck 2", revenu(6, 2, "12[34]\\."), "depart 7 a 13[89]", "cale 7 entrant 98.00", interdits=[rien])),
    "Z14": ("script rechargé avant le retour au BPM, repris avant lui : il a lieu à sa mesure", [revient(6, 80, 0), plan(7, None)],
            direct() + recharge("^fini 6", 5) + reprise(5) + [fin("^fini 7")], 2000,
            soiree("bonjour", "reprise 7 deck 2", revenu(6, 2, "83\\."), "depart 7 a 13[89]", interdits=[rien])),
    "Z15": ("script rechargé, reprise après la mesure du retour au BPM : retour en douceur", [revient(6, 48, 0), plan(7, None)],
            direct() + recharge("^fini 6", 5) + reprise(15) + [tempo(2,89.667), tempo(2,93.8, pres=1, plus=5), fin("^fini 7")], 2000,
            soiree("bonjour", "reprise 7 deck 2", "bpm 6 deck 2 revenu", "depart 7 a 13[89]", interdits=[rien])),
    "Z16": ("écoute du seul retour au BPM, d'un coup : un temps avant", [revient(6, 48, 0)], [dict(c="retour", i=0, quoi="bpm"), tempo(1,89.667, quand="^retour 6 bpm 89.67 vers 98.00", plus=0.4), tempo(1,98, plus=0.5)], 200,
            dict(exige=[revenu(6, 1, "51\\."), "^arret"])),
    "Z17": ("écoute du seul retour au BPM, en 32 temps, d'un morceau accordé qui reprend sa tonalité plus tard", [revient(6, 48, 32, accorde=dict(s=-1, retour=30, en=0))],
            [dict(c="retour", i=0, quoi="bpm"), banc("vaut", deck=1, k="pitch_adjust", v=-1, quand="^retour 6 bpm")], 200, dict(exige=[revenu(6, 1, "8[34]\\."), "^arret"])),
    "Z18": ("écoute du seul retour de tonalité, au tempo du sortant tant que le retour au BPM n'a pas eu lieu", [revient(6, 80, 0, accorde=dict(s=-1, retour=9, en=1))],
            [dict(c="retour", i=0), tempo(1,89.667, quand="^ton 6 deck 1 revenu", plus=1), banc("assez", plus=1)], 200, dict(exige=["^retour 6 ton -1"])),
    "Z19": ("écoute démarrée dans la transition, avant puis après le retour au BPM", [revient(6, 16, 8)],
            joue(avant=0, depuis=8) + [dict(joue(avant=0, depuis=28)[0], quand="^fini 6"), tempo(2,98, quand="^cale 6", plus=0.3), banc("assez", quand="^fini 6")], 200, dict(exige=[revenu(6, 2, "2[78]\\.")])),
    "Z20": ("retours de tonalité et au BPM ensemble", [revient(6, 48, 16, accorde=dict(s=-1, retour=10, en=4)), plan(7, None)], direct() + [fin("^depart 7")], 2000,
            soiree("fini 6 tempo 89.67", "ton 6 deck 2 revenu a 0", revenu(6, 2, "6[78]\\."), "depart 7 a 13[89]", interdits=[rien])),
    "Z21": ("l'entrant en pause en pleine montée, relancé au même tempo", [revient(6, 8, 64), plan(7, None)], direct() + [pause(2, quand="^milieu 6"), fin("^depart 7")], 2000,
            soiree("relance lecture 6 deck 2", "fini 6", revenu(6, 2, "7[56]\\."), "depart 7 a 13[89]", silence=2100, interdits=[rien])),
    # 1,416 fois plus vite : le seuil où Mixxx passe au double. Le suivant se prépare pendant que le sortant attend son retour.
    "Z30": ("retour au BPM d'un entrant bien plus rapide : le suivant, prêt avant, prend le tempo du moment et non son double",
            [revient(6, 48, 16, b=dict(tr[5]["b"], bpm=126.97)), sc.compiler_un(dict(tr[6], a=dict(tr[6]["a"], bpm=126.97)), presets, 7)],
            direct() + [tempo(2, 89.667, quand="^pret 7", plus=1), tempo(1, 89.667), fin("^fini 7")], 2000,
            soiree("fini 6 tempo 89.67", revenu(6, 2, "6[78]\\."), "depart 7 a 13[89]", "cale 7 entrant 126.97 sortant 126.97", interdits=[rien])),
})
# Quatre platines : le module joue sur 3 et 4 pendant que le set joue sur 1 et 2. Dès qu'un ordre le concerne, un second faux Mixxx joue le
# même set sans lui, et tout ce qui se passe sur 1 et 2 doit être pareil au même instant (fin.js). Garde-fous d'écriture : prelude.js.
platines = lambda n, **plus: dict(dict(c="platines", n=n), **plus)
silence = lambda **plus: dict(dict(c="silence"), **plus)
main = lambda deck, k, v, **plus: banc("regle", deck=deck, k=k, v=v, **plus)      # un geste à la main
vaut = lambda deck, k, v, **plus: banc("vaut", deck=deck, k=k, v=v, **plus)
quatre_decks = lambda v, **plus: banc("vaut", g="[Skin]", k="show_4decks", v=v, **plus)
piege = lambda fois=1, plus=0, quand=None, **v: dict(banc("piege", v=dict(v, fois=fois), plus=plus), **(dict(quand=quand) if quand else {}))
a_la_main = lambda deck, **plus: [main(deck, "LoadSelectedTrack", 1, **plus), main(deck, "volume", 0.5), main(deck, "play", 1)]
pannes = "^(ERREUR|REFUS|ATTENTION|arret|quatre-erreur)"
cles = [m["cle"] for m in liste]
essai = lambda k, **plus: dict(dict(c="essai", tr=plan(k, None), avant=16, apres=16), **plus)
essaye = lambda k, *plus: [f"quatre charge essai {k} ", f"quatre pret essai {k} ", f"quatre joue essai {k} ", *plus, "quatre repos - 0 0.0 0.0"]
libres = lambda **plus: banc("libres", **plus)
lent = dict(plan(11, None), a=plan(3, None)["a"], b=plan(71, None)["a"], depart=64, entree=64, gain=None)         # 80 puis 170 bpm
moitie = dict(plan(4, None), a=plan(5, None)["a"], b=plan(97, None)["a"], depart=64, entree=32, gain=None)        # 84 et 170 bpm
# compare : à la fin, ce que l'essai a fait entendre est comparé à ce que fait le set pour la même transition (fin.js).
seul = lambda k, texte, **plus: (f"essai sans le set : {texte}", [plan(3, None)],
                                 [platines(4), essai(k, cles=cles), libres(quand="^quatre repos", plus=1), banc("assez", plus=1)], 2000,
                                 soiree("platines 4", *essaye(k), compare=True, interdits=[pannes], **plus))
SCENARIOS.update({
    "Q15": ("essai pendant le set : la transition 4 au casque, comme le set la jouera", [plan(3, None), plan(4, None)],
            direct() + [platines(4, quand="^pret 3", plus=5), essai(4), libres(quand="^quatre repos", plus=0.1), fin("^fini 4")], 2000,
            soiree("pret 3", *essaye(4), "depart 3 a 238", "fini 3", "fini 4", compare=True, interdits=[pannes])),
    "Q16": seul(43, "gain, boucle et tonalité rendue à la fin"),
    "Q17": seul(11, "relais, 108 puis 120 bpm sans Sync"),
    "Q18": seul(70, "relais, 165 puis 170 bpm"),
    "Q19": seul(21, "loop-cut avec roulement"),
    "Q20": seul(28, "loop-cut avec roulement, 145 vers 150 bpm"),
    "Q21": seul(36, "loop-cut avec roulement et tonalité"),
    "Q22": ("essai sans le set : 80 puis 170 bpm sans Sync", [plan(3, None)],
            [platines(4), essai(11, tr=lent), libres(quand="^quatre repos", plus=1), banc("assez", plus=1)], 2000,
            soiree(*essaye(11), compare=True, interdits=[pannes])),
    "Q23": ("essai demandé pendant le relais du set : refusé, le set continue", [plan(11, None), plan(12, None)],
            direct() + [platines(4, quand="^pret 11", plus=5), essai(4, quand="^depart 11"), dict(c="silence", quand="^pret 12", plus=20), libres(), fin("^fini 12")], 2000,
            soiree("depart 11", "quatre-erreur la transition est trop proche", "fini 12", interdits=[rien])),
    "Q24": ("essai lancé avant le relais du set et qui dure après lui : son tempo ne bouge pas", [plan(11, None), plan(12, None)],
            direct() + [platines(4, quand="^pret 11", plus=5), essai(4, plus=105), libres(quand="^quatre repos", plus=0.1), fin("^fini 12")], 2000,
            soiree(*essaye(4, "depart 11", "fini 11", "pret 12"), "fini 12", interdits=[pannes])),
    "Q25": ("essai : fader monté, Sync, sortie en salle remis à la main sur 3 et 4, rien ne passe en salle", [plan(3, None), plan(4, None)],
            direct() + [platines(4, quand="^pret 3", plus=5), essai(4, plus=100), main(3, "volume", 0.8, quand="^quatre joue", plus=5), vaut(3, "volume", 0, plus=0.1),
                        main(4, "sync_enabled", 1, plus=3), vaut(4, "sync_enabled", 0, plus=0.1), main(3, "sync_enabled", 1, quand="^depart 3", plus=0.5), main(4, "main_mix", 1), vaut(4, "main_mix", 0, plus=0.1),
                        libres(quand="^quatre repos", plus=0.1), fin("^fini 4")], 2000,
            soiree(*essaye(4, "depart 3"), "fini 4", interdits=[pannes])),
    "Q26": ("essai refusé : deck 3 puis deck 4 joués à la main", [plan(3, None)],
            direct() + [platines(4, quand="^pret 3", plus=5), *a_la_main(3, plus=1), essai(4, plus=1), main(3, "play", 0, plus=1), *a_la_main(4, plus=1), essai(4, plus=1), vaut(4, "volume", 0.5), vaut(4, "play", 1), fin("^fini 3")], 2000,
            soiree("quatre-erreur la platine 3 sert deja", "quatre-erreur la platine 4 sert deja", "fini 3", comptes={"^quatre (charge|repos)": 0}, retard=True)),
    "Q27": ("essai : deck 3 arrêté à la main, tout s'arrête ; un second essai du même ne recharge rien ; deck 4 arrêté", [plan(3, None), plan(4, None)],
            direct() + [platines(4, quand="^pret 3", plus=5), essai(4), main(3, "play", 0, quand="^quatre joue", plus=12), libres(plus=0.1), essai(4, plus=1), vaut(3, "track_loaded", 1, plus=0.2),
                        main(4, "play", 0, quand="^quatre joue", plus=12), libres(plus=0.1), fin("^fini 4")], 2000,
            soiree(*essaye(4), *essaye(4), "fini 4", interdits=[pannes])),
    "Q28": ("essai d'un morceau absent de la vue de Mixxx, trouvé une fois la liste rouverte", [plan(3, None), plan(4, None)],
            direct() + [platines(4, quand="^pret 3", plus=5), essai(70), vaut(4, "track_loaded", 1, quand="^quatre pret"), libres(quand="^quatre repos", plus=0.1), fin("^fini 4")], 2000,
            soiree(*essaye(70), "fini 4", interdits=[pannes], ajoute=plan(70, None)["b"]["cle"], retard=True)),
    "Q29": ("essai : une autre liste affichée dans Mixxx, rouverte loin de la transition, refus trop près", [plan(3, None), plan(4, None)],
            direct() + [platines(4, quand="^pret 3", plus=5), banc("barre", v=dict(vue="tracks")), essai(70), silence(quand="^quatre joue", plus=5),
                        banc("barre", v=dict(vue="tracks"), quand="^quatre repos", plus=110), essai(81), libres(quand="^quatre repos"), fin("^fini 4")], 2000,
            soiree(*essaye(70), "quatre charge essai 81", "quatre repos", "quatre-erreur la liste du set n'est pas affichee", "fini 4", interdits=["^(ERREUR|REFUS|ATTENTION|arret)"], retard=True)),
    "Q30": ("essai : le module plante en jouant, plusieurs fois de suite ; le set ne s'en aperçoit pas", [plan(3, None), plan(4, None)],
            direct() + [platines(4, quand="^pret 3", plus=5), essai(4), piege(9, 10, "^quatre joue"), banc("pris", v=9, quand="^quatre repos", plus=1), quatre_decks(0), libres(), platines(4), essai(4, plus=1), libres(quand="^quatre repos", plus=0.1), fin("^fini 4")], 2000,
            soiree("quatre joue essai", "platines 2", "quatre repos", "quatre-erreur arret du module", "platines 4", *essaye(4), "fini 4", interdits=[rien])),
    "Q31": ("essai pendant le set, « tout couper » : 3 et 4 aussi", [plan(3, None), plan(4, None)],
            direct() + [platines(4, quand="^pret 3", plus=5), essai(4), dict(c="stop", force=True, quand="^quatre joue", plus=20), libres(), banc("assez", plus=1)], 2000,
            soiree("quatre joue essai", "arret", "quatre repos")),
    "Q32": ("essai pendant le set, plan lâché : l'essai s'arrête, le set est repris", [plan(3, None), plan(4, None)],
            direct() + [platines(4, quand="^pret 3", plus=5), essai(4), dict(c="lache", quand="^quatre joue", plus=20), libres()] + reprise(5) + [fin("^fini 4")], 2000,
            soiree("quatre joue essai", "lache", "quatre repos", "reprise 3 deck 1", "fini 4", interdits=[pannes])),
    "Q33": ("essai pendant le set, script rechargé : 3 et 4 rendus, vue à deux decks", [plan(3, None), plan(4, None)],
            direct() + [platines(4, quand="^pret 3", plus=5), essai(4), banc("recharge", quand="^quatre joue", plus=20), libres(), quatre_decks(0)] + reprise(5) + [fin("^fini 4")], 2000,
            soiree("quatre joue essai", "bonjour", "reprise 3 deck 1", "fini 4", interdits=[pannes], retard=True)),
    "Q34": ("essai en cours de chargement : le set part, il charge le premier, l'essai s'efface", [plan(3, None)],
            [platines(4), essai(70, cles=cles), *[dict(o, plus=1.2) for o in direct()], libres(quand="^quatre repos"), vaut(1, "play", 1, plus=4), fin("^fini 3")], 2000,
            soiree("quatre charge essai 70", "quatre repos", "quatre-erreur le set charge, reessaie", "joue 3", "pret 3", "depart 3 a 238", "fini 3", interdits=["^(ERREUR|REFUS|ATTENTION|arret)"], sansTemoin=True)),
    "Q35": ("essai demandé pendant que le set charge : refusé, le set n'est pas retardé", [plan(3, None), plan(4, None)],
            direct() + [platines(4, plus=0.1), essai(70, plus=0.1), libres(plus=0.1), essai(70, quand="^fini 3", plus=0.3), libres(plus=0.1), fin("^fini 4")], 2000,
            soiree("quatre charge essai 70", "quatre repos", "quatre-erreur le set charge, reessaie", "pret 3", "quatre-erreur le set charge, reessaie", "fini 4", interdits=["^(ERREUR|REFUS|ATTENTION|arret)"])),
    "Q36": ("essai : « maintenant » pendant son chargement, il s'efface ; deck 4 lancé à la main pendant le suivant, il s'efface aussi", [plan(3, None), plan(4, None)],
            direct() + [platines(4, quand="^pret 3", plus=20), essai(70), dict(c="maintenant", plus=0.5), libres(plus=0.1), essai(70, quand="^pret 4", plus=5), main(4, "volume", 0, quand="^quatre pret"), main(4, "play", 1), vaut(4, "play", 1, plus=0.1),
                        main(4, "play", 0), fin("^fini 4")], 2000,
            soiree("quatre charge essai 70", "quatre repos", "quatre-erreur la transition est trop proche", "pret 4", "quatre pret essai", "quatre repos", "quatre-erreur la platine 4 sert deja", "fini 4", interdits=["^(ERREUR|REFUS|ATTENTION|arret)"], retard=True)),
    "Q37": ("essais remplacés, coupés pendant le chargement et en jouant, retour à deux platines en jouant", [plan(3, None), plan(4, None)],
            direct() + [platines(4, quand="^pret 3", plus=5), essai(70), essai(4, plus=1), silence(quand="^quatre joue", plus=3), libres(), essai(81, plus=1), silence(plus=1), libres(), silence(plus=1),
                        essai(4, plus=1), platines(2, quand="^quatre joue", plus=3), libres(), quatre_decks(0), fin("^fini 4")], 2000,
            soiree("quatre charge essai 70", *essaye(4), "quatre charge essai 81", "quatre repos", "quatre repos", "quatre joue essai 4", "quatre repos", "platines 2", "fini 4", interdits=[pannes], retard=True)),
    "Q38": ("essai qui commence au bout du fichier du sortant, et avant le début de celui de l'entrant", [plan(3, None)],
            [platines(4), essai(3, tr=tardif(dict(plan(3, None), entree=4), 60), cles=cles, avant=32), libres(quand="^quatre repos", plus=0.1), banc("assez", plus=1)], 2000,
            soiree(*essaye(3), interdits=[pannes])),
    "Q39": ("essai entre deux morceaux à la moitié du tempo l'un de l'autre", [plan(3, None)],
            [platines(4), essai(4, tr=moitie), vaut(4, "bpm", moitie["a"]["bpm"] * 2, quand="^quatre joue", plus=5, pres=0.01), libres(quand="^quatre repos", plus=0.1), banc("assez", plus=1)], 2000,
            soiree(*essaye(4), interdits=[pannes])),
})
# Essais avec un retour au BPM, `apres` temps après la fin : comparés au set, tempo et calage compris.
rappel = lambda tr, texte, apres=16: (f"essai avec retour au BPM : {texte}", [plan(3, None)],
                                      [platines(4), dict(essai(tr["i"], tr=tr, cles=cles), apres=apres), libres(quand="^quatre repos", plus=1), banc("assez", plus=1)], 2000,
                                      soiree(*essaye(tr["i"]), compare=True, interdits=[pannes]))
SCENARIOS.update({
    "Z22": rappel(revient(6, 16, 0), "d'un coup, pendant la transition"),
    "Z23": rappel(revient(6, 16, 32, accorde=dict(s=-1, retour=4, en=4)), "en 32 temps, fini après la transition, et un retour de tonalité", 32),
    "Z24": rappel(revient(6, None, 8), "à la fin de la transition"),
    "Z25": rappel(revient(28, 25, 6), "pendant le roulement de loop-cut"),
    # 96 temps : à la lecture près de la position au bout de la loop, le set et l'essai s'arrêtent alors au même tempo.
    "Z26": rappel(revient(6, 4, 96, loops=[dict(d="b", a=4, taille=1, n=2)]), "avec une loop de l'entrant qui le suspend"),
})


def demande(k, **c):
    """L'écoute demandée par la page de réglage pendant la soirée : l'ordre exact que serveur.py envoie."""
    import serveur
    serveur.platines["n"], serveur.soiree["actif"] = 4, True
    return serveur.ordre_platines("essai", dict(i=k, **c))


# La page de réglage au casque : le set joue la transition telle qu'elle est écrite, 3 et 4 font entendre le brouillon.
au_casque = lambda k, texte, compare=True, **c: (f"réglage au casque pendant le set : {texte}", [plan(3, None), plan(4, None)],
                                                 direct() + [platines(4, quand="^pret 3", plus=5), demande(k, **c), libres(quand="^quatre repos", plus=0.1), fin("^fini 4")], 2000,
                                                 soiree("pret 3", *essaye(k), "depart 3 a 238", "fini 3", "depart 4 a 164", "fini 4", compare=compare, interdits=[pannes]))
SCENARIOS.update({
    "Q40": au_casque(4, "la 4 avec un autre preset, une autre durée et un autre départ", de=-4, reglage=dict(comme="bass-swap", duree=8, depart=30, entree=9)),
    "Q41": au_casque(21, "écoute depuis un repère placé dans la transition", de=8),
    # 5 mesures : 18 temps du sortant pour 20 de l'entrant. Entre deux temps du sortant, le témoin recalerait l'entrant (quantize), pas l'essai.
    "Q42": au_casque(11, "relais sans Sync, depuis un repère placé dans la transition", de=5),
    "Q43": au_casque(43, "le retour de tonalité seul", compare=False, retour=True),
    "Q44": au_casque(4, "un cut d'un temps, écouté depuis son début", compare=False, de=0, reglage=dict(comme="cut", duree=0.25)),
    "Z27": au_casque(6, "un retour au BPM pas encore gardé, en 8 temps", reglage=dict(bpm=dict(retour=17, en=2))),
})
# Le retour au BPM seul, de 89,67 à 98 BPM : le tempo de la platine 4 aux instants donnés, en secondes depuis le départ de l'écoute.
retour_bpm = lambda texte, en, *releves: (f"réglage au casque pendant le set : le retour au BPM seul, {texte}", [plan(3, None), plan(4, None)],
                                          direct() + [platines(4, quand="^pret 3", plus=5), demande(6, retour="bpm", reglage=dict(bpm=dict(retour=33, en=en)))]
                                          + [vaut(4, "bpm", v, pres=pres, **(dict(quand="^quatre joue", plus=quand) if not n else dict(plus=quand - releves[n - 1][0]))) for n, (quand, v, pres) in enumerate(releves)]
                                          + [libres(quand="^quatre repos", plus=0.1), fin("^fini 4")], 2000,
                                          soiree("pret 3", *essaye(6), "depart 3 a 238", "fini 3", "depart 4 a 164", "fini 4", interdits=[pannes]))
SCENARIOS.update({
    "Z28": retour_bpm("en 16 temps", 4, (0.1, 89.7, 0.1), (5.5, 94.05, 0.15), (12, 98, 0.01)),
    "Z29": retour_bpm("d'un coup, entendu un temps avant", 0, (0.5, 89.667, 0.01), (1, 98, 0.01)),
})
SCENARIOS.update({
    "Q10": ("quatre platines : quatre decks affichés, annoncés toutes les 10 secondes, puis retour à deux ; Mixxx garde ses quatre decks", [plan(3, None), plan(4, None)],
            direct() + [platines(4, quand="^pret 3", plus=5), quatre_decks(1), banc("vaut", g="[App]", k="num_decks", v=4), platines(2, plus=25), quatre_decks(0),
                        banc("vaut", g="[App]", k="num_decks", v=4), fin("^fini 4")], 2000,
            soiree("pret 3", "platines 4", "platines 4", "platines 4", "platines 2", "depart 3 a 238", "fini 4", comptes={"^platines": 4, "^quatre repos": 1}, interdits=[pannes])),
    "Q11": ("quatre platines : un deck 3 joué à la main n'est touché ni par silence, ni par le retour à deux, ni par tout couper", [plan(3, None)],
            direct() + [platines(4, quand="^pret 3", plus=5), *a_la_main(3, plus=1), silence(plus=5), platines(2, plus=5), dict(c="stop", force=True, plus=5), vaut(3, "play", 1), vaut(3, "volume", 0.5),
                        vaut(3, "main_mix", 1), banc("assez", plus=1)], 2000,
            soiree("platines 4", "quatre repos", "quatre repos", "platines 2", "arret")),
    "Q12": ("quatre platines : ordres reçus en mode deux platines, refusés ; silence répond toujours", [plan(3, None)],
            direct() + [dict(c="essai", tr=plan(4, None), quand="^pret 3", plus=5), dict(c="extrait", m=premier, de=0, temps=8, salle=True), silence(), fin("^fini 3")], 2000,
            soiree("quatre-erreur passe d'abord a 4", "quatre-erreur passe d'abord a 4", "quatre repos", "fini 3", comptes={"^platines": 0}, interdits=[rien])),
    "Q13": ("quatre platines : exception au passage à quatre, retour à deux, le set ne s'en aperçoit pas", [plan(3, None), plan(4, None)],
            direct() + [piege(quand="^pret 3", plus=5, k="show_4decks"), platines(4), banc("pris", v=1), quatre_decks(0), fin("^fini 4")], 2000,
            soiree("platines 2", "quatre repos", "quatre-erreur arret du module", "depart 3 a 238", "fini 4", interdits=[rien])),
    "Q14": ("quatre platines : script rechargé, la vue à deux decks revient", [plan(3, None)],
            direct() + [platines(4, quand="^pret 3", plus=5), banc("recharge", plus=5), quatre_decks(0)] + reprise(5) + [fin("^fini 3")], 2000,
            soiree("platines 4", "bonjour", "reprise 3 deck 1", "fini 3", comptes={"^platines": 1}, interdits=[pannes])),
})
# Extraits. À 80 bpm (transition 3), une mesure dure 3 secondes. Calage sur la mesure, tempo, niveau et basses : contrôlés partout (« controlerExtrait »,
# fin.js). net : le module s'arrête sans fondu, faute de mieux.
extrait = lambda k, **plus: dict(dict(c="extrait", m=plan(k, None)["a"], de=32, temps=16, fondu=4, volume=80, basses=False, salle=False), **plus)
salle = lambda k, **plus: extrait(k, **dict(dict(salle=True), **plus))
passe = lambda genre, *plus, fin=(): [f"quatre {e} {genre} 0 " for e in ("charge", "pret", "joue")] + [*plus, "quatre repos - 0 0.0 0.0", *fin]
basses = lambda v, **plus: banc("vaut", g="[EqualizerRack1_[Channel3]_Effect1]", k="parameter1", v=v, **plus)
rapide = dict(plan(97, None), i=97)                                      # 170 bpm
suite34 = [plan(3, None), plan(4, None)]
SCENARIOS.update({
    "X1": ("extrait au casque pendant le set : basses coupées, muet en salle", suite34,
           direct() + [platines(4, quand="^pret 3", plus=5), extrait(11), vaut(3, "pregain", 0.8, quand="^quatre joue", plus=6), vaut(3, "pfl", 1), vaut(3, "volume", 0), vaut(3, "main_mix", 0), basses(0),
                       libres(quand="^quatre repos", plus=0.1), fin("^fini 4")], 2000,
           soiree(*passe("casque"), "depart 3 a 238", "fini 4", interdits=[pannes])),
    "X2": ("extrait en salle : le fader monte à 60, basses coupées, puis redescend ; le set continue", suite34,
           direct() + [platines(4, quand="^pret 3", plus=5), salle(11, volume=60), vaut(3, "volume", 0.6, quand="^quatre joue", plus=6), vaut(3, "pfl", 0), vaut(3, "main_mix", 1), vaut(3, "sync_enabled", 0), basses(0),
                       libres(quand="^quatre repos", plus=0.1), fin("^fini 4")], 2000,
           soiree(*passe("salle"), "depart 3 a 238", "fini 4", interdits=[pannes])),
    "X3": ("extrait en salle au double du tempo, avec ses basses, à fond", suite34,
           direct() + [platines(4, quand="^pret 3", plus=5), salle(28, volume=100, basses=True, temps=32), vaut(3, "volume", 1, quand="^quatre joue", plus=6), vaut(3, "bpm", 160, pres=0.01), basses(1),
                       libres(quand="^quatre repos", plus=0.1), fin("^fini 4")], 2000,
           soiree(*passe("salle"), "fini 4", interdits=[pannes])),
    "X4": ("extrait en salle à la moitié du tempo, 84 sur 170 bpm", [rapide],
           direct() + [platines(4, quand="^pret 97", plus=5), salle(5), vaut(3, "bpm", 85, quand="^quatre joue", plus=4, pres=0.01), libres(quand="^quatre repos", plus=0.1), fin("^fini 97")], 2000,
           soiree(*passe("salle"), "fini 97", interdits=[pannes])),
    "X5": ("extrait au casque sans le set, à son tempo ; en salle, refusé", [plan(3, None)],
           [platines(4), salle(28, cles=cles), extrait(28, cles=cles), vaut(3, "bpm", 145, quand="^quatre joue", plus=3, pres=0.01), vaut(3, "volume", 0), libres(quand="^quatre repos", plus=1), banc("assez", plus=1)], 2000,
           soiree("quatre-erreur aucun set en cours", *passe("casque"), interdits=["^(ERREUR|REFUS|ATTENTION|arret)"])),
    "X6": ("extrait en salle, « maintenant » : il se ferme en une seconde, la transition part", suite34,
           direct() + [platines(4, quand="^pret 3", plus=5), salle(11, temps=32), dict(c="maintenant", quand="^quatre joue", plus=7), vaut(3, "play", 1, plus=0.8), vaut(3, "play", 0, plus=0.4), libres(), fin("^fini 4")], 2000,
           soiree(*passe("salle", "quatre ferme salle"), "depart 3", "fini 4", interdits=[pannes])),
    "X7": ("extrait en salle, plan lâché : il se ferme en une seconde, le set est repris", suite34,
           direct() + [platines(4, quand="^pret 3", plus=5), salle(11, temps=32), dict(c="lache", quand="^quatre joue", plus=8), vaut(3, "play", 1, plus=0.8), vaut(3, "play", 0, plus=0.4), libres()] + reprise(2) + [fin("^fini 4")], 2000,
           soiree(*passe("salle", "lache", "quatre ferme salle"), "reprise 3 deck 1", "fini 4", interdits=[pannes])),
    "X8": ("extrait en salle, silence : fermé en 0,3 s ; silence pendant le chargement et pendant le fondu d'entrée", suite34,
           direct() + [platines(4, quand="^pret 3", plus=5), salle(11, temps=32), silence(quand="^quatre joue", plus=8), vaut(3, "play", 1, plus=0.2), vaut(3, "play", 0, quand="^quatre repos"), libres(),
                       salle(28, plus=1), silence(plus=0.5), libres(quand="^quatre repos"), salle(11, plus=1), silence(quand="^quatre joue", plus=0.8), libres(plus=0.5), fin("^fini 4")], 2000,
           soiree(*passe("salle", "quatre ferme salle"), "quatre charge salle", "quatre repos", *passe("salle", "quatre ferme salle"), "fini 4", interdits=[pannes], retard=True)),
    "X9": ("extrait déjà en salle : un autre, une préécoute, un essai, tous refusés, il va au bout", suite34,
           direct() + [platines(4, quand="^pret 3", plus=5), salle(11), salle(28, quand="^quatre joue", plus=2), extrait(28), essai(4), libres(quand="^quatre repos", plus=0.1), fin("^fini 4")], 2000,
           soiree(*passe("salle", *["quatre-erreur un extrait passe deja en salle"] * 3), "fini 4", interdits=["^(ERREUR|REFUS|ATTENTION|arret)"], comptes={"^quatre charge": 1, "^quatre repos": 1})),
    "X10": ("extrait refusé : trop long pour ce qui reste avant la transition, au casque comme en salle ; plus court, il passe", suite34,
           direct() + [platines(4, quand="^pret 3", plus=5), saute(3, 178), salle(11, temps=64, plus=1), extrait(11, temps=64), salle(11, temps=16), libres(quand="^quatre repos", plus=0.1), fin("^fini 4")], 2000,
           soiree(*["quatre-erreur trop pres de la transition"] * 2, *passe("salle"), "depart 3 a 238", "fini 4", interdits=["^(ERREUR|REFUS|ATTENTION|arret)"], comptes={"^quatre charge": 1})),
    "X11": ("extrait accepté de justesse, puis abandonné : chargé, il ne tiendrait plus avant la transition", suite34,
            direct() + [platines(4, quand="^pret 3", plus=5), saute(3, 180), salle(11, temps=50, plus=1), libres(quand="^quatre-erreur"), fin("^fini 4")], 2000,
            soiree("quatre charge salle", "quatre repos", "quatre-erreur trop pres", "depart 3 a 238", "fini 4", interdits=["^(ERREUR|REFUS|ATTENTION|arret)", "^quatre joue"])),
    "X12": ("extrait refusé : le morceau en cours est retenu en boucle ; en salle, il finit avant que la boucle soit posée", suite34,
            direct() + [platines(4, quand="^pret 3", plus=5), retiens(True), saute(3, 190, plus=0.4), salle(11, temps=32, plus=1), salle(11, quand="^retenu 3", plus=2), extrait(11), libres(), retiens(False), fin("^fini 4")], 2000,
            soiree(*passe("salle"), "retenu 3", *["quatre-erreur une boucle tourne"] * 2, "relache 3", "depart 3", "fini 4", interdits=["^(ERREUR|REFUS|ATTENTION|arret)"], comptes={"^quatre charge": 1})),
    "X13": ("extrait refusé : le morceau en cours n'est pas en Sync, avant un relais", [plan(11, None), plan(12, None)],
            direct() + [platines(4, quand="^pret 11", plus=5), main(1, "sync_enabled", 0), salle(28, plus=1), extrait(28), libres(), fin("^fini 12")], 2000,
            soiree(*["quatre-erreur le morceau en cours n'est pas en Sync"] * 2, "depart 11", "fini 12", interdits=["^(ERREUR|REFUS|ATTENTION|arret)", "^quatre charge"])),
    "X14": ("extrait en salle, le morceau en cours sort du Sync à la main : l'extrait sort de la salle aussitôt", suite34,
            direct() + [platines(4, quand="^pret 3", plus=5), salle(11, temps=32), main(1, "sync_enabled", 0, quand="^quatre joue", plus=8), libres(plus=0.1), main(1, "sync_enabled", 1, plus=2), fin("^fini 4")], 2000,
            soiree(*passe("salle"), "quatre-erreur le morceau en cours n'est plus en Sync", "fini 4", interdits=["^(ERREUR|REFUS|ATTENTION|arret)"])),
    "X15": ("extrait en salle, fader baissé puis remonté à la main, Sync mis à la main : la main garde le fader, le fondu part de là", suite34,
            direct() + [platines(4, quand="^pret 3", plus=5), salle(11, temps=48), main(3, "volume", 0.3, quand="^quatre joue", plus=6), vaut(3, "volume", 0.3, plus=3), main(3, "sync_enabled", 1), vaut(3, "sync_enabled", 0, plus=0.1),
                        main(3, "volume", 0.9), vaut(3, "volume", 0.9, plus=3), silence(plus=1), vaut(3, "play", 1, plus=0.2), libres(plus=0.3), fin("^fini 4")], 2000,
            soiree(*passe("salle", "quatre ferme salle"), "fini 4", interdits=[pannes])),
    "X16": ("extrait en salle, deck 3 arrêté à la main ; un autre arrive au bout de son fichier", suite34,
            direct() + [platines(4, quand="^pret 3", plus=5), salle(11), main(3, "play", 0, quand="^quatre joue", plus=5), libres(quand="^quatre repos"), extrait(28, m=dict(plan(28, None)["a"]), de=tardif(plan(28, None), 12)["depart"], temps=32, plus=1),
                        libres(quand="^quatre repos", plus=0.1), fin("^fini 4")], 2000,
            soiree(*passe("salle"), *passe("casque"), "fini 4", interdits=[pannes])),
    "X17": ("extrait en salle, « tout couper » : les quatre decks", suite34,
            direct() + [platines(4, quand="^pret 3", plus=5), salle(11), dict(c="stop", force=True, quand="^quatre joue", plus=6), libres(), banc("assez", plus=1)], 2000,
            soiree("quatre joue salle", "arret", "quatre repos")),
    "X18": ("extrait en salle, retour à deux platines : fermé en 0,3 s, puis la vue à deux decks ; remis à quatre pendant la fermeture, il y reste", suite34,
            direct() + [platines(4, quand="^pret 3", plus=5), salle(11, temps=32), platines(2, quand="^quatre joue", plus=6), quatre_decks(1), quatre_decks(0, plus=0.5), libres(),
                        platines(4, plus=1), salle(11, temps=32), platines(2, quand="^quatre joue", plus=6), platines(4, plus=0.1), quatre_decks(1, plus=1), libres(), fin("^fini 4")], 2000,
            soiree(*passe("salle", "quatre ferme salle"), "platines 2", "platines 4", *passe("salle", "quatre ferme salle", "platines 4"), "fini 4", interdits=[pannes], comptes={"^platines 2": 1})),
    "X19": ("extrait en salle, script rechargé : 3 rendu, le set est repris", suite34,
            direct() + [platines(4, quand="^pret 3", plus=5), salle(11), banc("recharge", quand="^quatre joue", plus=6), libres(), quatre_decks(0)] + reprise(5) + [fin("^fini 4")], 2000,
            soiree("quatre joue salle", "bonjour", "reprise 3 deck 1", "fini 4", interdits=[pannes], net=True, retard=True)),
    "X20": ("extrait en salle, le module plante plusieurs fois de suite : 3 rendu, le set ne s'en aperçoit pas", suite34,
            direct() + [platines(4, quand="^pret 3", plus=5), salle(11), piege(9, 6, "^quatre joue"), banc("pris", v=9, quand="^quatre repos", plus=1), quatre_decks(0), libres(), fin("^fini 4")], 2000,
            soiree("quatre joue salle", "platines 2", "quatre repos", "quatre-erreur arret du module", "fini 4", interdits=[rien], net=True)),
    "X21": ("un extrait remplace un essai, un essai remplace une préécoute, une préécoute passe en salle", suite34,
            direct() + [platines(4, quand="^pret 3", plus=5), essai(4), extrait(11, quand="^quatre joue essai", plus=5), essai(4, quand="^quatre joue casque", plus=2), extrait(11, quand="^quatre joue essai", plus=2), salle(11, quand="^quatre joue casque", plus=3),
                        libres(quand="^quatre repos", plus=0.1), fin("^fini 4")], 2000,
            soiree("quatre joue essai", "quatre joue casque", "quatre joue essai", "quatre joue casque", *passe("salle"), "fini 4", interdits=[pannes], comptes={"^quatre repos": 1}, retard=True)),
    "X22": ("extrait refusé : deck 3 joué à la main ; deck 4 joué à la main, l'extrait passe et n'y touche pas", suite34,
            direct() + [platines(4, quand="^pret 3", plus=5), *a_la_main(3, plus=1), salle(11, plus=1), vaut(3, "volume", 0.5), vaut(3, "main_mix", 1), main(3, "play", 0, plus=1), main(3, "volume", 0),
                        *a_la_main(4, plus=1), extrait(28, plus=1), vaut(4, "volume", 0.5, quand="^quatre repos", plus=0.1), vaut(4, "play", 1), fin("^fini 3")], 2000,
            soiree("quatre-erreur la platine 3 sert deja", *passe("casque"), "fini 3", interdits=["^(ERREUR|ATTENTION|arret)"], retard=True)),
    "X23": ("extrait en salle, saut du morceau en cours : court, il continue ; long, il se ferme", suite34,
            direct() + [platines(4, quand="^pret 3", plus=5), salle(11, temps=32), saute(3, 90, quand="^quatre joue", plus=6), saute(3, 226, plus=4), vaut(3, "play", 0, plus=1.3), libres(), fin("^fini 4")], 2000,
            soiree(*passe("salle", "saut 3", "saut 3", "quatre ferme salle"), "depart 3 a 238", "fini 4", interdits=[pannes])),
    "X24": ("extrait demandé pendant la transition et sous le dernier morceau : refusé", [plan(3, None)],
            direct() + [platines(4, quand="^pret 3", plus=5), salle(11, quand="^depart 3", plus=5), extrait(11), salle(11, quand="^dernier 3", plus=5), libres(), banc("assez", plus=1)], 2000,
            soiree("depart 3", *["quatre-erreur trop pres"] * 2, "fini 3", "quatre-erreur trop pres", interdits=["^(ERREUR|REFUS|ATTENTION|arret)", "^quatre charge"])),
    "X25": ("extraits d'une mesure en salle, au plus fort : fondu d'un temps, puis aucun", suite34,
            direct() + [platines(4, quand="^pret 3", plus=5), salle(43, temps=4, fondu=1, volume=100), libres(quand="^quatre repos", plus=0.1),
                        salle(11, temps=4, fondu=0, volume=100, plus=1), libres(quand="^quatre repos", plus=0.1), saute(3, 226, plus=1), fin("^fini 4")], 2000,
            soiree(*passe("salle"), *passe("salle"), "depart 3", "fini 4", interdits=[pannes], retard=True)),
    "X26": ("plan lâché, le morceau joue encore : un extrait se préécoute à son propre tempo, en salle il est refusé", suite34,
            direct() + [platines(4, quand="^pret 3", plus=5), dict(c="lache"), salle(11, plus=1), extrait(11), vaut(3, "bpm", 108, quand="^quatre joue", plus=3, pres=0.01),
                        vaut(3, "volume", 0), libres(quand="^quatre repos", plus=1), banc("assez", plus=1)], 2000,
            soiree("lache", "quatre-erreur aucun set en cours", *passe("casque"), interdits=["^(ERREUR|REFUS|ATTENTION|arret)"])),
    "X27": ("extrait en salle, fader baissé à la main pendant qu'il monte : il ne remonte plus, jusqu'à sa fin, au silence ou au plan lâché", suite34,
            direct() + [platines(4, quand="^pret 3", plus=5)]
            + [o for sortie in (vaut(3, "volume", 0.1, plus=3), silence(plus=3), dict(c="lache", plus=3)) for o in
               (salle(11, volume=100, fondu=8, plus=1), main(3, "volume", 0.1, quand="^quatre joue", plus=2.5), vaut(3, "volume", 0.1, plus=0.1), sortie, libres(quand="^quatre repos", plus=0.1))]
            + reprise(2) + [fin("^fini 4")], 2000,
            soiree(*passe("salle") * 2, *passe("salle", "lache"), "reprise 3 deck 1", "fini 4", interdits=[pannes])),
    "X28": ("extrait en salle, fader baissé à la main pendant qu'il descend : la fin du fondu ne le remonte pas", suite34,
            direct() + [platines(4, quand="^pret 3", plus=5), salle(11, volume=100, fondu=8), main(3, "volume", 0.1, quand="^quatre joue", plus=8.5), vaut(3, "volume", 0.1, plus=0.1),
                        libres(quand="^quatre repos", plus=0.1), fin("^fini 4")], 2000,
            soiree(*passe("salle"), "depart 3", "fini 4", interdits=[pannes])),
})
# Einstein mix : l'entrant au tempo du sortant x p/q, sans Sync. Le Sync, les deux tempos et la place des decks sont contrôlés à chaque tick dans
# tous les scénarios (« controlerRapport », fin.js) ; ici, les cas. L'entrant reçoit un BPM proche du rapport : le set d'essai n'en a presque pas.
# decale : l'entrant s'entend ce nombre de ms trop tard au départ. Leurs noms commencent par « einstein- ».
vite = lambda k, rap, bpm: dict(rapport=rap, b=dict(tr[k - 1]["b"], bpm=bpm))
einstein = lambda k, rap, bpm, **plus: sc.compiler_un(dict(copy.deepcopy(tr[k - 1]), **vite(k, rap, bpm), **plus), presets, k)
depuis_un = lambda k, bpm: dict(plan(k, None), a=dict(tr[k - 1]["a"], bpm=bpm))      # la transition k, son sortant au BPM que la précédente lui a donné
tenu = lambda k, rap: f"rapport {k} {rap} ecart -?[0-2]\\.\\d ms correction"
trois_quarts = einstein(28, (3, 4), 112)
SCENARIOS.update({
    "einstein-4-3": ("rapport 4/3 : écoute, 80 vers 112,83 bpm par la courbe du preset", [einstein(3, (4, 3), 112.83)], joue() + [banc("assez", quand="^fini 3", plus=2)], 200,
                     dict(exige=["^cale 3 entrant 106.67 sortant 80.00", "^" + tenu(3, "4/3"), "^fini 3 tempo 112.83"])),
    "einstein-reel": ("rapport 4/3 en soirée, position lue 15 fois par seconde, puis une transition ordinaire", [einstein(3, (4, 3), 112.83), depuis_un(4, 112.83)], direct() + [fin("^fini 4")], 2000,
                      soiree("cale 3 entrant 106.67 sortant 80.00", tenu(3, "4/3"), "milieu 3", tenu(3, "4/3"), tenu(3, "4/3"), "fini 3 tempo 112.83", "depart 4 a 164", "fini 4", interdits=[rien])),
    "einstein-retour": ("rapport 4/3 : l'entrant revient à son BPM en 16 temps, pendant la transition", [revient(3, 40, 16, **vite(3, (4, 3), 112.83))], direct() + [fin("^fini 3")], 2000,
                        soiree("cale 3 entrant 106.67", revenu(3, 2, "5[67]\\."), tenu(3, "4/3"), "fini 3 tempo 112.83", interdits=[rien])),
    "einstein-coup": ("rapport 4/3 : l'entrant revient à son BPM d'un coup, le sortant le suit à 3/4", [revient(3, 40, 0, **vite(3, (4, 3), 112.83))],
                      direct() + [tempo(2, 106.667, quand="^depart 3", plus=20), tempo(1, 80), tempo(2, 112.83, quand="^bpm 3", plus=10), tempo(1, 112.83 * 3 / 4), fin("^fini 3")], 2000,
                      soiree(revenu(3, 2, "4[01]\\."), tenu(3, "4/3"), "fini 3 tempo 112.83", interdits=[rien])),
    "einstein-tard": ("rapport 3/2 en soirée : l'entrant s'entend 30 ms trop tard, rattrapé en 16 temps", [einstein(3, (3, 2), 126)], direct() + [fin("^fini 3")], 2000,
                      soiree("cale 3 entrant 120.00", "milieu 3", tenu(3, "3/2"), tenu(3, "3/2"), "fini 3 tempo 126.00", decale=30, interdits=[rien])),
    "einstein-roule": ("rapport 3/4 en soirée, entrant 30 ms trop tôt, loops du sortant jusqu'au roulement", [trois_quarts], direct() + [fin("^fini 28")], 2000,
                       soiree("cale 28 entrant 108.75", "roulement 28 entrant -?[0-9] ms", "fini 28 tempo 112.00", decale=-30, interdits=[rien])),
    "einstein-loop": ("rapport 3/4 en soirée, une loop de quatre mesures du sortant : la phase tient à sa sortie", [einstein(15, (3, 4), 92)], direct() + [fin("^fini 15")], 2000,
                      soiree("cale 15 entrant 88.40", tenu(15, "3/4"), "fini 15 tempo 92.00", interdits=[rien])),
    "einstein-maintenant": ("rapport 2/3 en soirée, « maintenant » : le départ se fait à une autre mesure", [einstein(12, (2, 3), 84)], direct() + [dict(c="maintenant", quand="^pret 12", plus=20), fin("^fini 12")], 2000,
                            soiree("cale 12 entrant 80.00", "milieu 12", tenu(12, "2/3"), tenu(12, "2/3"), "fini 12 tempo 84.00", interdits=[rien])),
    "einstein-depuis": ("rapport 4/3 : écoute démarrée dans la transition", [einstein(3, (4, 3), 112.83)], joue(avant=0, depuis=80) + [banc("assez", quand="^fini 3", plus=2)], 200,
                        dict(exige=["^depart 3 a 298\\.0\\d temps horloge 80\\.", "^" + tenu(3, "4/3"), "^fini 3 tempo 112.83"])),
    "einstein-lache": ("rapport 4/3 : lâché pendant une correction de phase, elle est retirée du tempo du sortant", [einstein(3, (4, 3), 112.83)],
                       direct() + [dict(c="lache", quand="^depart 3", plus=1), vaut(1, "sync_enabled", 0), banc("assez", plus=2)], 2000, soiree("depart 3", "lache", decale=30, interdits=[rien])),
    "einstein-sourd": ("rapport 4/3, l'entrant n'a pas pris son tempo : signalé, plus de correction, la transition va au bout", [einstein(3, (4, 3), 112.83)],
                       direct() + [banc("regle", deck=2, k="bpm", v=104, quand="^depart 3"), fin("^fini 3")], 2000,
                       soiree("ATTENTION 3 : rapport, tempo 104.00 au lieu de 106.67", "fini 3 tempo 112.83", sourd=True, decale=30, interdits=["^(ERREUR|REFUS|arret)"])),
    # Le moteur ignore le rapport d'un retour écouté seul : l'entrant est sur le deck 1, son BPM de départ tient déjà compte du rapport.
    "einstein-retour-seul": ("rapport 4/3 : le retour au BPM écouté seul, demandé pendant la transition", [revient(3, 40, 0, **vite(3, (4, 3), 112.83))],
                             joue() + [dict(c="retour", i=0, quoi="bpm", quand="^milieu 3"), tempo(1, 106.667, quand="^retour 3 bpm 106.67 vers 112.83", plus=0.3), tempo(1, 112.83, plus=1), vaut(2, "play", 0),
                                       tempo(1, 112.83, plus=5)], 200, dict(exige=[revenu(3, 1, "4[01]\\."), "^arret"])),
    "einstein-sans": ("le couple de einstein-4-3 sans la clé « rapport » : calé par le Sync", [vers(plan(3, None), 112.83)], joue() + [banc("assez", quand="^fini 3", plus=2)], 200),
})
# Teaser : la transition du set du jour qui en a un, avec son extrait dans le sampler 16. Contrôles : controlerTeaser (prelude.js).
du_test, sc.SET = sc.SET, du_jour
tr_jour = sc.charger()[2]
sc.SET = du_test
def teaser(**plus):
    k = next(i for i, t in enumerate(tr_jour) if t.get("teaser"))
    return dict(sc.compiler_un(copy.deepcopy(tr_jour[k]), presets, k + 1), **plus)
P36 = teaser()
X, N36 = P36["teaser"], P36["i"]
SAMPLER = dict(cle=X["cle"], bpm=X["bpm"], t0=X["t0"], duree=X["temps"] * 60 / X["bpm"])
OUVERT = f"^teaser {N36} ouvert"
def essai36(ordres=(), p=None, sampler=SAMPLER, **c):
    return [p or teaser()], [*ordres[:0], *joue(avant=2), *ordres, banc("assez", quand="^fini", plus=4)], 200, dict(sampler=sampler, reel=True, teaser=c)
regle16 = lambda k, v, **plus: banc("regle", g="[Sampler16]", k=k, v=v, **plus)
SCENARIOS.update({
    "T1": ("teaser : part muet, se cale, s'ouvre avant le temps 32, finit", *essai36(ouvert=32, pres=0.02, fin="fini")),
    "T2": ("teaser : sampler vide, la transition se joue sans lui", *essai36(sampler=None, muet=True, fin="sans : le sampler n'a pas l'extrait")),
    "T3": ("teaser : un autre morceau dans le sampler", *essai36(sampler=dict(SAMPLER, cle="SebastiAn - Beograd"), muet=True, fin="sans : le sampler n'a pas l'extrait")),
    "T4": ("teaser : le sampler joue déjà, on n'y touche pas", *essai36([regle16("play", 1, quand=f"^depart {N36}", plus=5)], muet=True, libre=True, fin="sans : le sampler sert deja")),
    "T5": ("teaser : tout couper pendant qu'il s'entend", [P36], joue(avant=2) + [dict(c="stop", force=True, quand=OUVERT, plus=6), banc("assez", quand="^arret", plus=1)], 200,
           dict(sampler=SAMPLER, reel=True, teaser=dict(fin="coupe"))),
    "T6": ("teaser : la main reprend tout pendant qu'il s'entend", [P36], joue(avant=2) + [dict(c="lache", quand=OUVERT, plus=6), banc("assez", plus=1)], 200,
           dict(sampler=SAMPLER, reel=True, teaser=dict(fin="coupe"))),
    "T7": ("teaser : baissé à la main, il ne remonte pas", *essai36([regle16("volume", 0.3, quand=OUVERT, plus=5), banc("vaut", g="[Sampler16]", k="volume", v=0.3, plus=4)], fin="fini")),
    "T8": ("teaser : arrêté à la main", *essai36([regle16("play", 0, quand=OUVERT, plus=5)], fin="arrete")),
    "T9": ("teaser : une exception dans son code, la transition continue", *essai36([banc("piege16", quand=OUVERT, plus=5)], fin="en panne")),
    "T10": ("teaser : en soirée, du début du fichier", [P36], direct() + [fin(f"^dernier {N36}", 20)], 2000,
            dict(soiree(f"depart {N36} ", f"fini {N36}", interdits=["^(ERREUR|REFUS|arret|echec)"]), sampler=SAMPLER, teaser=dict(ouvert=32, pres=0.02, fin="fini"))),
    "T11": ("teaser : parti un tiers de temps trop tard, il se cale", *essai36(sampler=dict(SAMPLER, pousse=0.3), ouvert=34, pres=0.02, fin="fini")),
    "T12": ("la même transition sans la ligne teaser", *essai36(p={k: v for k, v in P36.items() if k != "teaser"}, muet=True, fin=None)),
})
if "SET" in sys.argv[2:]:      # tout le set d'un trait, tel qu'il est écrit (long : plusieurs heures simulées)
    sc.SET = du_jour
    liste, presets, tr = sc.charger()
    entier = [sc.compiler_un(t, presets, i) for i, t in enumerate(tr, 1)]
    if os.environ.get("BLOC"):      # BLOC=1-15 : ces transitions seulement, pour jouer le set en tranches à la fois
        de, a = map(int, os.environ["BLOC"].split("-"))
        entier = entier[de - 1:a]
    SCENARIOS = {"SET": ("le set entier, enchaîné depuis la première transition", entier, joue(suite=True), 40000)}
    if "direct" in sys.argv[2:]:
        SCENARIOS = {"SET": ("le set entier en mode soirée, du début du premier fichier à la fin du plan", entier,
                             direct() + [fin(f"^dernier {entier[-1]['i']}", 20)], 40000,
                             soiree(*[f"depart {p['i']} " for p in entier], f"dernier {entier[-1]['i']}", interdits=["^(ERREUR|REFUS|arret|echec|retenu)"],
                                    comptes={"^depart ": len(entier), "^fini ": len(entier), "^ATTENTION": 0}, sampler=SAMPLER))}
for nom, (texte, p, ordres, duree, *controles) in SCENARIOS.items():
    json.dump(dict(dict(plan=p, ordres=ordres, max=duree, cles=[m["cle"] for m in liste], durees={m["cle"]: m["g"]["duree"] for m in liste}),
                   **(controles[0] if controles else {})),
              open(os.path.join(sys.argv[1], nom + ".json"), "w"))
    open(os.path.join(sys.argv[1], nom + ".txt"), "w").write(texte)
open(os.path.join(sys.argv[1], "noms"), "w").write(" ".join(SCENARIOS))
