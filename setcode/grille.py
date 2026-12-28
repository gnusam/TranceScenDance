#!/usr/bin/env -S uv run -q
# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy","scipy"]
# ///
"""Mesure dans l'audio la grille de chaque morceau de la playlist « Nouvel an » de Mixxx.

Écrit grilles.json : tempo et premier temps mesurés, position du « 1 », énergie par mesure.
Usage : ./grille.py [id Mixxx ...]
"""
import json, os, pathlib, sqlite3, subprocess, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from scipy.signal import stft

ICI = pathlib.Path(__file__).parent
SORTIE = ICI / "grilles.json"
SR, HOP = 44100, 220
FPS = SR / HOP


def premier_temps(blob, sr):
    i = 2 + blob[1]
    v = s = 0
    if i < len(blob):
        for c in blob[i + 3:i + 2 + blob[i + 1]]:
            v |= (c & 127) << s
            s += 7
            if c < 128:
                break
    return v / sr


def morceaux():
    db = sqlite3.connect(f"file:{os.path.expanduser('~/.mixxx/mixxxdb.sqlite')}?mode=ro", uri=True)
    for r in db.execute("""select p.position, y.id, y.artist, y.title, y.bpm, y.key, y.samplerate, y.beats, l.location
            from PlaylistTracks p join Playlists n on n.id=p.playlist_id join library y on y.id=p.track_id
            join track_locations l on l.id=y.location where n.name='Nouvel an' order by p.position"""):
        yield dict(position=r[0], id=r[1], artiste=r[2] or "", titre=r[3] or "", bpm_mixxx=r[4], cle=r[5],
                   t0_mixxx=premier_temps(r[7], r[6]), fichier=r[8])


def decoder(fichier):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", fichier, "-map", "0:a:0", "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                         stdout=subprocess.PIPE, check=True).stdout
    return np.frombuffer(raw, np.float32)


def plier(env, bpm, n=60):
    """Attaques moyennes selon la position dans le temps (n cases)."""
    ph = np.arange(len(env)) / FPS * bpm / 60 % 1
    b = (ph * n).astype(int) % n
    h = np.bincount(b, env, n) / np.maximum(np.bincount(b, minlength=n), 1)
    return (h + np.roll(h, 1) + np.roll(h, -1)) / 3


def contraste(env, bpm):
    h = plier(env, bpm)
    return float((h.max() - h.mean()) / (env.std() + 1e-9))


def mesurer(m):
    x = decoder(m["fichier"])
    f, _, Z = stft(x, SR, nperseg=1024, noverlap=1024 - HOP, padded=False)
    P = np.abs(Z) ** 2
    bandes = [(20, 160), (160, 2500), (2500, 16000)]
    E = np.array([P[(f >= a) & (f < b)].sum(0) for a, b in bandes])
    L = np.log(E + 1e-7)
    flux = np.maximum(np.diff(L, axis=1, prepend=L[:, :1]), 0)
    flux *= np.sqrt(E / (E.max(1, keepdims=True) + 1e-12))
    env = (flux / (flux.std(1, keepdims=True) + 1e-9) * np.array([[2.], [1.], [.5]])).sum(0)
    duree = len(x) / SR
    base = m["bpm_mixxx"]
    pas = base * (0.004 / duree) * 60 / base          # 4 ms de dérive sur tout le morceau
    essais = base + np.arange(-0.006 * base, 0.006 * base, pas)
    notes = [contraste(env, b) for b in essais]
    bpm = float(essais[int(np.argmax(notes))])
    n = 60
    phase = (int(np.argmax(plier(env, bpm, n))) + .5) / n
    beat = 60 / bpm
    t0 = phase * beat
    # Décalage local par tranche de 20 s : un tempo constant doit rester à zéro.
    ecarts = []
    for d in range(0, int(duree) - 20, 20):
        seg = env[int(d * FPS):int((d + 20) * FPS)]
        if seg.std() < .15 * env.std():
            continue
        idx = np.arange(int(d * FPS), int(d * FPS) + len(seg))
        ph = (idx / FPS - t0) / beat % 1
        h = np.bincount((ph * n).astype(int) % n, seg, n)
        h = (h + np.roll(h, 1) + np.roll(h, -1)) / 3
        if (h.max() - h.mean()) / (h.std() + 1e-9) < 2.5:
            continue
        k = int(np.argmax(h))
        ecarts.append(round((k if k < n / 2 else k - n) / n * beat * 1000))
    dm = ((m["t0_mixxx"] - t0) / beat + .5) % 1 - .5
    autres = {r: contraste(env, base * v) for r, v in {"x1/2": .5, "x2/3": 2/3, "x3/4": .75, "x5/8": .625, "x4/3": 4/3, "x3/2": 1.5}.items()}
    # Le « 1 » : les changements de section tombent sur un premier temps.
    nb = int((duree - t0) / beat)
    c = np.concatenate([np.zeros((3, 1)), np.cumsum(E, axis=1)], axis=1)
    bords = np.clip(((t0 + np.arange(nb + 1) * beat) * FPS).astype(int), 0, E.shape[1])
    par_temps = np.log((c[:, bords[1:]] - c[:, bords[:-1]]) / np.maximum(np.diff(bords), 1) + 1e-6)
    saut = np.zeros(nb)
    for i in range(8, nb - 8):
        saut[i] = np.abs(par_temps[:, i:i + 8].mean(1) - par_temps[:, i - 8:i].mean(1)).sum()
    pics = [i for i in range(8, nb - 8) if saut[i] == saut[max(0, i - 6):i + 7].max() and saut[i] > np.percentile(saut, 85)]
    votes = np.zeros(4)
    for i in pics:
        votes[i % 4] += saut[i]
    un = int(np.argmax(votes))
    ref = np.percentile(par_temps, 95, axis=1, keepdims=True)
    rel = np.clip(1 + (par_temps - ref) / 5, 0, 1)
    nm = (nb - un) // 4
    mes = rel[:, un:un + nm * 4].reshape(3, nm, 4).mean(2)
    m.update(bpm=round(bpm, 4), t1=round(t0 + un * beat, 4), duree=round(duree, 2), nettete=round(max(notes), 2),
             ecart_mixxx_ms=round(dm * beat * 1000), derive_ms=ecarts, surete_un=round(float(votes[un] / (votes.sum() + 1e-9)), 2),
             autres={k: round(v, 2) for k, v in autres.items()},
             basses=[round(float(v), 2) for v in mes[0]], mediums=[round(float(v), 2) for v in mes[1]], aigus=[round(float(v), 2) for v in mes[2]])
    return m


if __name__ == "__main__":
    voulus = {int(a) for a in sys.argv[1:]}
    liste = [m for m in morceaux() if not voulus or m["id"] in voulus]
    ancien = {m["id"]: m for m in json.loads(SORTIE.read_text())} if SORTIE.exists() else {}
    with ProcessPoolExecutor(10) as ex:
        for m in ex.map(mesurer, liste):
            ancien[m["id"]] = m
    SORTIE.write_text(json.dumps(sorted(ancien.values(), key=lambda m: m["position"]), ensure_ascii=False, indent=1))
