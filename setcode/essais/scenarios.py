#!/usr/bin/env python3
"""Scénarios du faux Mixxx : la transition 3 du set, accordée de plusieurs façons. Rien n'est écrit dans le set."""
import copy, json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import setcode as sc

if os.environ.get("PRESETS"):        # essayer une copie de presets.mix sans toucher à celle que le serveur relit
    sc.PRESETS = sc.pathlib.Path(os.environ["PRESETS"])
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


SCENARIOS.update({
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
if "SET" in sys.argv[2:]:      # tout le set d'un trait, tel qu'il est écrit (long : plusieurs heures simulées)
    entier = [sc.compiler_un(t, presets, i) for i, t in enumerate(tr, 1)]
    SCENARIOS = {"SET": ("le set entier, enchaîné depuis la première transition", entier, joue(suite=True), 40000)}
    if "direct" in sys.argv[2:]:
        SCENARIOS = {"SET": ("le set entier en mode soirée, du début du premier fichier à la fin du plan", entier,
                             direct() + [fin(f"^dernier {len(entier)}", 20)], 40000,
                             soiree(*[f"depart {p['i']} " for p in entier], f"dernier {len(entier)}", interdits=["^(ERREUR|REFUS|arret|echec|retenu)"],
                                    comptes={"^depart ": len(entier), "^fini ": len(entier), "^ATTENTION": 0}))}
for nom, (texte, p, ordres, duree, *controles) in SCENARIOS.items():
    json.dump(dict(dict(plan=p, ordres=ordres, max=duree, cles=[m["cle"] for m in liste], durees={m["cle"]: m["g"]["duree"] for m in liste}),
                   **(controles[0] if controles else {})),
              open(os.path.join(sys.argv[1], nom + ".json"), "w"))
    open(os.path.join(sys.argv[1], nom + ".txt"), "w").write(texte)
open(os.path.join(sys.argv[1], "noms"), "w").write(" ".join(SCENARIOS))
