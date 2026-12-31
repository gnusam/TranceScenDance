"""Recherche d'un morceau à ajouter : la bibliothèque de Mixxx, les autres fichiers du PC et, si elle est configurée, une bibliothèque distante.

L'index vit en mémoire, refait en tâche de fond ; la liste distante est gardée sur disque, la recherche marche donc sans réseau.
Un identifiant dit d'où vient le morceau : m<id Mixxx>, f<empreinte du chemin>, g<id distant>.

La bibliothèque distante est facultative : une machine jointe en ssh, où un script PHP donné à un container docker liste les morceaux.
Elle demande les trois variables SETCODE_BIBLIO_HOTE, SETCODE_BIBLIO_CONTAINER et SETCODE_BIBLIO_SCRIPT (voir le README).
"""
import hashlib, json, math, os, pathlib, re, sqlite3, subprocess, threading, time, unicodedata, urllib.request

import setcode as sc

MAISON = pathlib.Path.home()
BASE = MAISON / ".mixxx/mixxxdb.sqlite"
ZIC = MAISON / "zic"
DOSSIERS = [ZIC, MAISON / "Music", MAISON / "Downloads"]
SONS = {".mp3", ".flac", ".m4a", ".ogg", ".opus", ".wav"}
DISTANT = MAISON / ".cache/setcode/distant.json"
HOTE = os.environ.get("SETCODE_BIBLIO_HOTE", "")                # cible ssh, utilisateur@machine
CONTENEUR = os.environ.get("SETCODE_BIBLIO_CONTAINER", "")
SCRIPT = os.environ.get("SETCODE_BIBLIO_SCRIPT", "")            # chemin du script PHP, sur ce PC
DISTANTE = all((HOTE, CONTENEUR, SCRIPT))                       # sans les trois, rien n'est tenté
LIMITE = 30
ORDRE = {"Mixxx": 0, "PC": 1, "distant": 2}
index = []                          # remplacé d'un bloc, jamais modifié en place


def plat(texte):
    t = "".join(c for c in unicodedata.normalize("NFKD", (texte or "").lower()) if not unicodedata.combining(c))
    return t.replace("ø", "o").replace("œ", "oe").replace("æ", "ae").replace("ß", "ss")


def mots(texte):
    return re.findall(r"[^\W_]+", plat(texte))


def entree(ident, ou, artiste, titre, chemin, duree=None, bpm=None, ton=None, **plus):
    nom = " ".join(mots(f"{artiste} {titre}"))
    return dict(id=ident, ou=ou, artiste=artiste, titre=titre, chemin=chemin, duree=duree, bpm=bpm, ton=ton, nom=f" {nom}",
                foin=f" {nom} {' '.join(mots(chemin.removeprefix(str(MAISON))))}", **plus)


def de_mixxx():
    db = sqlite3.connect(f"file:{BASE}?mode=ro", uri=True)
    try:
        for tid, artiste, titre, duree, bpm, sr, beats, ton, rg, chemin in db.execute(
                """select y.id, y.artist, y.title, y.duration, y.bpm, y.samplerate, y.beats, y.key, y.replaygain, f.location
                   from library y join track_locations f on f.id=y.location where y.mixxx_deleted=0 and f.fs_deleted=0"""):
            t0 = sc.premier_temps(beats, sr) if beats and sr and bpm else None
            yield entree(f"m{tid}", "Mixxx", artiste or "", titre or pathlib.Path(chemin).stem, chemin, duree, bpm or None, ton, tid=tid, t0=t0, rg=rg)
    finally:
        db.close()


def du_disque(connus):
    for racine in DOSSIERS:
        for dossier, sous, noms in os.walk(racine):
            sous[:] = [d for d in sous if not d.startswith(".") and d not in ("_demandes", "node_modules")]
            for n in noms:
                f = pathlib.Path(dossier, n)
                if f.suffix.lower() not in SONS or n.startswith(".") or str(f) in connus:
                    continue
                artiste, _, titre = re.sub(r"^\d+\s*[-_.]+\s*", "", f.stem.replace("_", " ")).rpartition(" - ")
                yield entree("f" + hashlib.sha1(os.fsencode(f)).hexdigest()[:12], "PC", artiste.strip() or f.parent.name, titre.strip(), str(f))


def php(seul=0):
    """Interroge la bibliothèque distante en lecture seule : toute la bibliothèque, ou l'adresse d'un morceau."""
    if not DISTANTE:
        raise OSError("bibliothèque distante non configurée")
    code = pathlib.Path(SCRIPT).expanduser().read_text().replace("$seul = 0;", f"$seul = {int(seul)};")
    p = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", HOTE, f"docker exec -i -w /var/www/html {CONTENEUR} php"],
                       input=code.encode(), capture_output=True, timeout=90)
    if p.returncode:
        raise OSError("la bibliothèque distante ne répond pas")
    return json.loads(p.stdout)


def de_distant(connus):
    if not DISTANTE or not DISTANT.is_file():
        return
    for t in json.loads(DISTANT.read_text()):
        chemin = f"{t['folder']}/{t['basename']}"
        if str(ZIC / chemin) not in connus and str(ZIC / "_distant" / chemin) not in connus:
            yield entree(f"g{t['id']}", "distant", t["artist"] or "", t["title"] or t["basename"], chemin, t["duration"] or None)


def refaire():
    global index
    neuf = list(de_mixxx())
    connus = {e["chemin"] for e in neuf}
    neuf += du_disque(connus)
    connus |= {e["chemin"] for e in neuf}
    neuf += de_distant(connus)
    index = neuf


def tenir():
    """Boucle de fond : l'index toutes les 5 minutes, la liste distante toutes les 6 heures (l'ancienne sert tant que le réseau manque)."""
    while True:
        try:
            refaire()
            if DISTANTE and (not DISTANT.is_file() or time.time() - DISTANT.stat().st_mtime > 6 * 3600):
                liste = php()
                if liste:
                    DISTANT.parent.mkdir(parents=True, exist_ok=True)
                    tmp = DISTANT.with_suffix(".tmp")
                    tmp.write_text(json.dumps(liste, ensure_ascii=False))
                    tmp.replace(DISTANT)
                    refaire()
        except Exception as e:
            print(f"recherche : {e}", flush=True)
        time.sleep(300)


def tolerant(mot):
    """Le mot à une faute près : une lettre changée, en trop, oubliée, ou deux inversées."""
    if len(mot) < 4:
        return re.compile(re.escape(mot))
    formes = {mot[:i] + ".{0,2}" + mot[i + 1:] for i in range(len(mot))} | {mot[:i] + mot[i + 1] + mot[i] + mot[i + 2:] for i in range(len(mot) - 1)}
    return re.compile("|".join(sorted(formes)))


def chercher(texte):
    """Les meilleurs morceaux. Des copies d'un même morceau (même nom, durée à 5 s près), une seule sort : Mixxx, sinon le PC, sinon la bibliothèque distante."""
    voulus = mots(texte)[:8]
    if not voulus:
        return []
    trouves = [e for e in index if all(m in e["foin"] for m in voulus)]
    if not trouves:
        motifs = [tolerant(m) for m in voulus]
        trouves = [e for e in index if all(m.search(e["foin"]) for m in motifs)]
    phrase = " ".join(voulus)

    def rang(e):
        debuts = sum(f" {m}" in e["nom"] for m in voulus)
        return (-debuts, phrase not in e["nom"], ORDRE[e["ou"]], len(e["nom"]), e["nom"])
    out, vus = [], {}
    for e in sorted(trouves, key=rang):
        durees = vus.setdefault(e["nom"], [])
        if durees and (not e["duree"] or any(not d or abs(d - e["duree"]) <= 5 for d in durees)):
            continue
        durees.append(e["duree"])
        out.append(e)
        if len(out) == LIMITE:
            break
    return out


FAUX, AUDIBLE = 5, 8      # une tonalité éloignée coûte autant que 5 % de tempo ; au-delà de 8 %, l'étirement s'entend et compte double


def places(m, liste, depuis=1, combien=3):
    """Les meilleures places du set pour un morceau : le plus petit coût, écart de BPM (même tempo, moitié ou double, comme le moteur
    sait caler) plus FAUX par voisin de tonalité éloignée : une tonalité proche l'emporte tant que le tempo reste voisin. « depuis » : première position après laquelle on peut encore l'ajouter."""
    out = []
    for n in range(max(1, depuis), len(liste) + 1):
        voisins = [liste[n - 1]] + liste[n:n + 1]
        ecarts = [abs(math.log(sc.rapport(v, m))) for v in voisins]
        pire = 100 * (math.exp(max(ecarts)) - 1)
        accords = [sc.proches(v["ton"], m["ton"]) for v in voisins]
        faux = accords.count(False)
        out.append((pire + max(0, pire - AUDIBLE) + FAUX * faux, faux, sum(ecarts) / len(ecarts), n, pire, accords))
    return [dict(id=liste[n - 1]["id"], n=n, titre=liste[n - 1]["titre"], bpm=round(liste[n - 1]["bpm"], 1), ecart=round(pire, 1), ton=not faux, accords=accords,
                 suivant=dict(titre=liste[n]["titre"], bpm=round(liste[n]["bpm"], 1)) if n < len(liste) else None)
            for _, faux, _, n, pire, accords in sorted(out)[:combien]]


def trouver(ident):
    return next((e for e in index if e["id"] == ident), None)


def telecharger(num, vers):
    t = php(num)
    if t.get("url"):
        with urllib.request.urlopen(t["url"], timeout=60) as r, open(vers, "wb") as f:
            attendu = int(r.headers.get("Content-Length") or 0)
            while bloc := r.read(1 << 20):
                f.write(bloc)
        if attendu and os.path.getsize(vers) != attendu:
            raise OSError("téléchargement tronqué")
    else:
        chemin = "'" + t["container_path"].replace("'", "'\\''") + "'"
        with open(vers, "wb") as f:
            subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", HOTE, f"docker exec {CONTENEUR} cat {chemin}"], stdout=f, check=True, timeout=120)
