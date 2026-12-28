# /// script
# requires-python = ">=3.11,<3.13"
# dependencies = ["essentia", "numpy"]
# ///
"""BPM, tonalité et niveau (Essentia) des morceaux de nouvel-an.json que Mixxx n'a pas analysés.

Lancer : uv run tools/analyse_audio.py, puis python3 tools/nouvel_an.py. Résultats dans
~/.cache/dj-analyse.json, écrits au fil de l'eau : une interruption ne perd rien.
"""
import json
import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

os.environ["OMP_NUM_THREADS"] = "1"
ROOT = Path(__file__).resolve().parent.parent
CACHE = Path.home() / ".cache/dj-analyse.json"


def analyse(path):
    import essentia
    import essentia.standard as es
    import numpy as np

    essentia.log.warningActive = False
    audio = es.MonoLoader(filename=path, sampleRate=44100)()
    # Deux minutes prises au cœur du morceau : ni l'intro ni la fin.
    span = 120 * 44100
    start = max(0, (len(audio) - span) // 2)
    audio = audio[start:start + span]
    bpm = es.RhythmExtractor2013(method="multifeature")(audio)[0]
    key, scale, _ = es.KeyExtractor(profileType="edma")(audio)
    rms = float(np.sqrt(np.mean(np.square(audio))))
    return {"bpm": round(float(bpm), 1), "key": key + ("m" if scale == "minor" else ""),
            "db": round(20 * float(np.log10(max(rms, 1e-6))), 1)}


def main():
    cache = json.loads(CACHE.read_text()) if CACHE.is_file() else {}
    tracks = json.loads((ROOT / "nouvel-an.json").read_text())
    todo = [t["path"] for t in tracks if (not t["bpm"] or not t["key"]) and t["path"] not in cache]
    print(f"{len(todo)} morceaux à analyser", flush=True)
    CACHE.parent.mkdir(exist_ok=True)
    with ProcessPoolExecutor(16) as pool:
        jobs = {pool.submit(analyse, path): path for path in todo}
        for count, job in enumerate(as_completed(jobs), 1):
            try:
                cache[jobs[job]] = job.result()
            except Exception as error:  # un fichier illisible ne doit pas arrêter le lot
                print(f"analyse impossible : {jobs[job]} : {error}", flush=True)
                continue
            if count % 10 == 0 or count == len(todo):
                CACHE.write_text(json.dumps(cache))
                print(f"{count}/{len(todo)}", flush=True)
    CACHE.write_text(json.dumps(cache))


if __name__ == "__main__":
    main()
