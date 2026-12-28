# /// script
# requires-python = ">=3.11,<3.13"
# dependencies = ["essentia", "numpy"]
# ///
"""Probabilité qu'un morceau lu entre 75 et 99 BPM soit en réalité rapide (lu à la moitié).

Lancer depuis la racine du projet : uv run tools/tempo_doute.py, puis python3 tools/nouvel_an.py.
"""
import json, re, os
from pathlib import Path
os.environ["OMP_NUM_THREADS"] = "1"
from concurrent.futures import ProcessPoolExecutor
import numpy as np

def feat(path):
    import essentia, essentia.standard as es
    essentia.log.warningActive = essentia.log.infoActive = False
    a = es.MonoLoader(filename=path, sampleRate=44100)()
    # la minute la plus forte : le drop, pas l'intro
    w = 60 * 44100
    if len(a) > w:
        e = [float(np.mean(a[i:i+w]**2)) for i in range(0, len(a)-w, w//4)]
        i = int(np.argmax(e)) * (w//4); a = a[i:i+w]
    win, spec, flux = es.Windowing(type="hann"), es.Spectrum(), es.Flux()
    fl, hi, lo = [], [], []
    for f in es.FrameGenerator(a, frameSize=2048, hopSize=1024):
        s = spec(win(f)); t = float(np.sum(s**2)) + 1e-9
        fl.append(flux(s)); hi.append(float(np.sum(s[186:]**2))/t); lo.append(float(np.sum(s[:7]**2))/t)
    return [es.OnsetRate()(a)[1], float(np.mean(fl)), float(np.mean(hi)), float(np.mean(lo)),
            float(20*np.log10(np.sqrt(np.mean(a**2))+1e-6)), es.Danceability()(a)[0]]

if __name__ == "__main__":
    T = json.load(open("nouvel-an.json")); S = json.load(open("nouvel-an-choix.json"))
    amb = [t for t in T if 75 <= t["bpm"] < 100]
    fast = [t for t in T if 165 <= t["bpm"] <= 180]
    name = lambda t: f'{t["artist"] or ""} - {t["title"] or ""}'
    dnb = [t for t in amb if re.search(r"IMANU|Netsky|Justin Hawkes|Venjent|Noisia", name(t))]
    slow = [t for t in amb if re.search(r"DJ Shadow|Thylacine|Sleigh Bells|Lorn|Modeselektor|POLO|UTO|Amon Tobin|Gesaffelstein|Grand Soleil|Mr\. Oizo", name(t))]
    every = {t["path"]: t for t in amb + fast}
    with ProcessPoolExecutor(16) as p: F = dict(zip(every, p.map(feat, every)))
    X = np.array([F[p] for p in every]); mu, sd = X.mean(0), X.std(0)+1e-9
    z = {p: (np.array(F[p])-mu)/sd for p in every}
    labels = {t["path"]: 1 for t in dnb + fast}; labels.update({t["path"]: 0 for t in slow})
    def fit(ps):
        A = np.c_[np.ones(len(ps)), [z[p] for p in ps]]; y = np.array([labels[p] for p in ps], float)
        sw = np.where(y == 1, .5/y.sum(), .5/(len(y)-y.sum())) * len(y)
        b = np.zeros(A.shape[1])
        for _ in range(3000):
            q = 1/(1+np.exp(-A @ b)); b -= .2 * (A.T @ (sw*(q-y))/len(y) + .02*np.r_[0, b[1:]])
        return b
    score = lambda b, p: float(1/(1+np.exp(-(b[0] + z[p] @ b[1:]))))
    ps = list(labels)
    loo = {p: score(fit([q for q in ps if q != p]), p) for p in ps}
    for lab, group in ((1, dnb), (1, fast), (0, slow)):
        ok = sum((loo[t["path"]] > .5) == bool(lab) for t in group)
        print(("dnb lue à moitié" if group is dnb else "rapides lus justes" if group is fast else "vrais lents"), f"{ok}/{len(group)} reconnus")
    b = fit(ps)
    out = sorted(((loo.get(t["path"], score(b, t["path"])), t) for t in amb), key=lambda x: -x[0])
    json.dump({str(t["id"]): round(s, 2) for s, t in out}, open(Path.home() / ".cache/dj-tempo.json", "w"))
    for s, t in out: print(f'{s:.2f} {t["bpm"]:.0f} {name(t)[:60]}')
