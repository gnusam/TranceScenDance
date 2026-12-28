#!/usr/bin/env -S uv run -q
# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy","scipy"]
# ///
"""Forme d'onde RGB de chaque morceau de la playlist « Nouvel an », découpée sur la grille de Mixxx.

Écrit ondes/<id>.json : seize tranches par temps, crête du signal complet, des graves, des médiums et des aigus,
toutes à la même échelle (la plus forte crête du morceau vaut 255) pour que les couleurs gardent le mélange réel.
Usage : ./onde.py [id Mixxx ...]
"""
import base64, json, math, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from scipy.signal import butter, sosfiltfilt

from grille import ICI, SR, decoder, morceaux

DOSSIER = ICI / "ondes"
PAR_TEMPS = 16
BANDES = dict(l=("lowpass", 600), m=("bandpass", (600, 4000)), h=("highpass", 4000))   # coupures de Mixxx


def mesurer(m):
    x = decoder(m["fichier"])
    d, t0 = 60 / m["bpm_mixxx"] / PAR_TEMPS, m["t0_mixxx"]
    premier = math.ceil(-t0 / d)                      # première tranche qui tombe dans le fichier
    debuts = t0 + np.arange(premier, math.ceil((len(x) / SR - t0) / d)) * d
    bords = np.clip(np.round(debuts * SR).astype(int), 0, len(x) - 1)
    signaux = dict(a=x, **{k: sosfiltfilt(butter(4, f, genre, fs=SR, output="sos"), x) for k, (genre, f) in BANDES.items()})
    sortie = dict(id=m["id"], par_temps=PAR_TEMPS, premier=premier)
    pics_de = {k: np.maximum.reduceat(np.abs(s), bords) for k, s in signaux.items()}
    crete = pics_de["a"].max() + 1e-9
    for k, pics in pics_de.items():                   # un filtre peut dépasser la crête complète : plafonné
        octets = np.round(np.minimum(pics / crete, 1) * 255).astype(np.uint8).tobytes()
        sortie[k] = base64.b64encode(octets).decode()
    (DOSSIER / f"{m['id']}.json").write_text(json.dumps(sortie))
    return m["id"]


if __name__ == "__main__":
    voulus = {int(a) for a in sys.argv[1:]}
    liste = [m for m in morceaux() if not voulus or m["id"] in voulus]
    DOSSIER.mkdir(exist_ok=True)
    with ProcessPoolExecutor(10) as ex:
        print(f"{len(list(ex.map(mesurer, liste)))} formes d'onde")
