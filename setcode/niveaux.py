#!/usr/bin/env python3
"""Niveau des morceaux du set au fil du temps : LUFS court terme et crête, tous les dixièmes de seconde.
Sert à monter le gain d'un entrant qui arrive sur une intro faible (voir « gain » dans setcode.py).

  niveaux.py [--tout]         mesure les morceaux qui ne le sont pas encore (ou tous), un par un et sans presser
"""
import json, math, os, pathlib, re, subprocess, sys

DOSSIER = pathlib.Path(__file__).parent / "niveaux"      # un fichier par morceau, au numéro de la bibliothèque de Mixxx
PAS = 0.1                                               # secondes entre deux lignes d'ebur128
LIGNE = re.compile(r"\bt:\s*[\d.]+\s.*?\bS:\s*(\S+).*?\bFTPK:((?:\s+(?:-?[\d.]+|-?inf|nan))+)\s+dBFS")
memoire = {}                                            # numéro -> (date du fichier de mesure, mesure)


def empreinte(chemin):
    s = os.stat(chemin)
    return [s.st_size, s.st_mtime_ns]


def mesurer(m):
    """Mesure un morceau et l'écrit. Quelques secondes : jamais depuis une requête ni une compilation."""
    marque = empreinte(m["chemin"])
    p = subprocess.run(["nice", "-n", "19", "ffmpeg", "-nostdin", "-threads", "1", "-nostats", "-i", m["chemin"], "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"],
                       capture_output=True, text=True, errors="replace", timeout=300)
    dixiemes = lambda v: round(10 * v) if v > -120 else -1200       # -inf et nan : silence
    courbe = [(dixiemes(float(s)), dixiemes(max(map(float, c.split())))) for s, c in LIGNE.findall(p.stderr)]
    if p.returncode or not courbe:
        raise OSError(f"ffmpeg n'a rien mesuré dans {m['chemin']} (code {p.returncode})")
    DOSSIER.mkdir(exist_ok=True)
    tmp = DOSSIER / f"{m['id']}.tmp"
    tmp.write_text(json.dumps(dict(chemin=m["chemin"], empreinte=marque, s=[s for s, _ in courbe], c=[c for _, c in courbe]), separators=(",", ":")))
    tmp.replace(DOSSIER / f"{m['id']}.json")


def lire(m):
    """La mesure du morceau, ou None. Un fichier retagué garde la sienne en attendant d'être remesuré."""
    try:
        f = DOSSIER / f"{m['id']}.json"
        date = f.stat().st_mtime_ns
        if memoire.get(m["id"], (None,))[0] != date:
            memoire[m["id"]] = date, json.loads(f.read_text())
        mesure = memoire[m["id"]][1]
        return mesure if mesure["chemin"] == m["chemin"] else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def date(m):
    """Change quand la mesure du morceau change ; None s'il n'en a pas."""
    return memoire[m["id"]][0] if lire(m) else None


def a_mesurer(m):
    mesure = lire(m)
    try:
        return not mesure or mesure["empreinte"] != empreinte(m["chemin"])
    except (OSError, KeyError, TypeError):      # fichier absent : rien à mesurer
        return False


def seconde(m, mesure):
    """Où commence, dans le fichier, une mesure du morceau (1 = la première, comme dans set.mix)."""
    return m["t0"] + (m["un"] + (mesure - 1) * 4) * 60 / m["bpm"]


def niveau(m, de, a):
    """LUFS moyen (en énergie) entre deux mesures du morceau, ReplayGain compris ; None s'il n'y a rien à mesurer."""
    x, rg = lire(m), m.get("rg")
    if not x or rg is None:
        return None
    # La valeur k porte sur les 3 secondes qui finissent à (k + 1) dixièmes : on prend celles qui commencent après « de ».
    debut, fin = seconde(m, de) + 3, seconde(m, a) + 1.5
    v = [s / 10 for k, s in enumerate(x["s"]) if debut <= (k + 1) * PAS < fin and s > -700]
    return 10 * math.log10(sum(10 ** (s / 10) for s in v) / len(v)) + rg if v else None


def fort(m, de, a, depuis=1):
    """Le court terme le plus fort entre deux mesures, chaque valeur prise au milieu de ses 3 secondes, sans compter
    ce qui précède la mesure « depuis » ; None sans mesure."""
    debut = max(seconde(m, de) + 1.5, seconde(m, depuis) + 3)
    return maxi(m, "s", debut, max(seconde(m, a) + 1.5, debut + PAS))


def crete(m, de, a):
    """La crête entre deux mesures, en dBFS, ReplayGain compris ; None sans mesure."""
    return maxi(m, "c", seconde(m, de), seconde(m, a) + PAS)


def maxi(m, quoi, debut, fin):
    x, rg = lire(m), m.get("rg")
    if not x or rg is None:
        return None
    v = x[quoi][max(0, int(debut / PAS)):max(0, math.ceil(fin / PAS))]
    return max(v) / 10 + rg if v else None


if __name__ == "__main__":
    import setcode as sc
    for m in sc.playlist():
        if "--tout" in sys.argv[1:] or a_mesurer(m):
            try:
                mesurer(m)
                print(f"{m['id']:>6} {m['cle']}", flush=True)
            except (OSError, subprocess.SubprocessError) as e:
                print(f"{m['id']:>6} {m['cle']} : {e}", flush=True)
