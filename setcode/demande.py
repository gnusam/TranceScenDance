#!/usr/bin/env -S uv run -q
# /// script
# requires-python = ">=3.11,<3.13"
# dependencies = ["essentia", "numpy", "scipy"]
# ///
"""Une demande de soirée : télécharge un morceau YouTube, l'analyse, et sait le poser dans la playlist de Mixxx, ouvert ou non.

demande.py prepare ID        -> ~/zic/_demandes/<id>.json (rien n'est écrit dans Mixxx)
demande.py fichier JSON      -> pareil pour un morceau trouvé par chercher.py : Mixxx, PC ou bibliothèque distante
demande.py tempo ID 2        -> refait la grille au double du tempo (0.5 : à la moitié)

serveur.py appelle ces commandes en tâche de fond, et les fonctions du bas pour insérer ou retirer (/api/demande).
"""
import json, os, pathlib, re, shutil, sqlite3, struct, subprocess, sys, time

ICI = pathlib.Path(__file__).parent
DEMANDES = pathlib.Path(os.environ.get("DEMANDES", os.path.expanduser("~/zic/_demandes")))
RETARD = 0.017          # les grilles de Mixxx tombent 17 ms après celles de grille.py (médiane du set)
BASE = os.path.expanduser("~/.mixxx/mixxxdb.sqlite")
TONS = {"C": 1, "Db": 2, "D": 3, "Eb": 4, "E": 5, "F": 6, "F#": 7, "G": 8, "Ab": 9, "A": 10, "Bb": 11, "B": 12, "Cm": 13, "C#m": 14,
        "Dm": 15, "Ebm": 16, "Em": 17, "Fm": 18, "F#m": 19, "Gm": 20, "G#m": 21, "Am": 22, "Bbm": 23, "Bm": 24}
AUTRES = {"C#": "Db", "D#": "Eb", "Gb": "F#", "G#": "Ab", "A#": "Bb", "Dbm": "C#m", "D#m": "Ebm", "Gbm": "F#m", "Abm": "G#m", "A#m": "Bbm"}


def varint(n):
    out = b""
    while n > 127:
        out += bytes([n & 127 | 128])
        n >>= 7
    return out + bytes([n])


def grille_mixxx(bpm, t1, sr):
    """BeatGrid de Mixxx : tempo constant, premier temps en échantillons."""
    pos = b"\x08" + varint(round(t1 * sr))
    return b"\x0a\x09\x09" + struct.pack("<d", bpm) + b"\x12" + varint(len(pos)) + pos


def lire(idyt):
    return json.loads((DEMANDES / f"{idyt}.json").read_text())


def garder(d):
    tmp = DEMANDES / f"{d['id']}.tmp"
    tmp.write_text(json.dumps(d, ensure_ascii=False))
    tmp.replace(DEMANDES / f"{d['id']}.json")


def toutes():
    out = []
    for f in DEMANDES.glob("*.json"):
        try:
            out.append(json.loads(f.read_text()))
        except (OSError, ValueError):
            pass
    return sorted(out, key=lambda d: -d["cree"])


def identifiant(texte):
    """L'identifiant de la vidéo dans un texte collé (le partage d'un téléphone met parfois le titre devant)."""
    m = re.search(r"(?:youtu\.be/|youtube\.com/(?:watch\?(?:[^\s#]*&)?v=|shorts/|live/))([\w-]{11})(?![\w-])", texte)
    return m and m[1]


def propre(texte):
    """Un titre que set.mix sait relire : une ligne, sans guillemets droits."""
    return " ".join("".join(c if c.isprintable() else " " for c in texte.replace('"', "'")).split())


# Un yt-dlp figé finit en 403 : YTDLP désigne au besoin une copie tenue à jour.
YTDLP = os.environ.get("YTDLP", "yt-dlp")


def prepare(idyt):
    DEMANDES.mkdir(parents=True, exist_ok=True)
    debut = time.time()
    p = subprocess.run([YTDLP, "--no-playlist", "-q", "--no-warnings", "--match-filter", "!is_live & duration < 900", "-f", "bestaudio", "-x", "--audio-format", "mp3",
                        "--audio-quality", "0", "--embed-metadata", "--no-simulate", "-j", "-o", str(DEMANDES / "%(id)s.%(ext)s"), "--",
                        f"https://music.youtube.com/watch?v={idyt}"], capture_output=True, text=True, timeout=180)
    if p.returncode:
        sys.exit((p.stderr.strip().splitlines() or ["téléchargement impossible"])[-1])
    if not p.stdout.strip():
        sys.exit("refusé : un direct, ou plus de 15 minutes")
    info = json.loads(p.stdout)
    charge = time.time()
    artiste = propre((info.get("artists") or [info.get("artist") or (info.get("channel") or info.get("uploader") or "Inconnu").removesuffix(" - Topic")])[0])
    titre = re.sub(r"\s*[(\[](official|audio|video|clip|lyric)[^)\]]*[)\]]", "", info.get("track") or info["title"], flags=re.I)
    analyser(idyt, DEMANDES / f"{idyt}.mp3", artiste, propre(titre).removeprefix(f"{artiste} - ").strip() or idyt)
    print(f"{artiste} - {titre} | téléchargement {charge - debut:.0f} s, analyse {time.time() - charge:.0f} s")


def sonde(f):
    p = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", f], capture_output=True, text=True)
    s = json.loads(p.stdout or "{}")
    flux = next((x for x in s.get("streams", []) if x["codec_type"] == "audio"), None)
    if not flux:
        sys.exit("ce fichier ne contient pas de son lisible")
    return flux, s["format"]


def analyser(ident, f, artiste, titre):
    """Tempo, tonalité, grille et niveau d'un mp3 de DEMANDES, gardés dans sa demande."""
    import essentia.standard as es
    import grille
    flux, format_ = sonde(f)
    audio = es.MonoLoader(filename=str(f), sampleRate=44100)()
    bpm = float(es.RhythmExtractor2013(method="multifeature")(audio)[0])
    key, mode, _ = es.KeyExtractor(profileType="edma")(audio)
    ton = key + ("m" if mode == "minor" else "")
    g = grille.mesurer(dict(fichier=str(f), bpm_mixxx=bpm, t0_mixxx=0))
    r = subprocess.run(["ffmpeg", "-nostdin", "-nostats", "-i", f, "-vn", "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True, timeout=120).stderr
    lufs = float(r.rsplit("I:", 1)[1].split()[0])
    garder(dict(id=ident, artiste=artiste, titre=titre, fichier=str(f), cree=time.time(), un=0,
                sr=int(flux["sample_rate"]), canaux=flux["channels"], duree=float(format_["duration"]), debit=int(format_["bit_rate"]) // 1000,
                ton=AUTRES.get(ton, ton), lufs=lufs, rg=10 ** ((-18 - lufs) / 20), g=g))


def fichier(e):
    """Un morceau trouvé par la recherche (chercher.py). Celui de Mixxx reste où il est, avec sa grille à lui ; un fichier du PC est copié,
    un morceau de la bibliothèque distante téléchargé, puis analysés comme une vidéo. L'original n'est jamais touché."""
    import grille
    DEMANDES.mkdir(parents=True, exist_ok=True)
    if e.get("tid"):
        g = grille.mesurer(dict(fichier=e["chemin"], bpm_mixxx=e["bpm"], t0_mixxx=e["t0"]))
        return garder(dict(id=e["id"], tid=e["tid"], artiste=e["artiste"], titre=e["titre"], fichier=e["chemin"], cree=time.time(), un=0, ton=AUTRES.get(e["ton"], e["ton"]), g=g))
    brut, f = DEMANDES / f"{e['id']}.brut", DEMANDES / f"{e['id']}.mp3"
    try:
        if e["ou"] == "distant":
            import chercher
            chercher.telecharger(e["id"][1:], brut)
        else:
            shutil.copyfile(e["chemin"], brut)
        flux, format_ = sonde(brut)
        if float(format_["duration"]) > 900:
            sys.exit("refusé : plus de 15 minutes")
        if flux["codec_name"] == "mp3" and format_["format_name"] == "mp3":
            brut.replace(f)
        else:
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", brut, "-map", "0:a:0", "-q:a", "0", f], check=True, timeout=200)
    finally:
        brut.unlink(missing_ok=True)
    tags = {k.lower(): v for k, v in ({**flux.get("tags", {}), **format_.get("tags", {})}).items()}
    avec = e["ou"] == "PC" and tags.get("title") and tags.get("artist")
    analyser(e["id"], f, propre(tags["artist"] if avec else e["artiste"]) or "Inconnu", propre(tags["title"] if avec else e["titre"]) or e["id"])


def tempo(idyt, facteur):
    import grille
    d = lire(idyt)
    d["g"], d["un"] = grille.mesurer(dict(fichier=d["fichier"], bpm_mixxx=d["g"]["bpm"] * facteur, t0_mixxx=0)), 0
    garder(d)


def extrait(d):
    """Un WAV de 8 mesures, un bip par temps et plus aigu sur le « 1 » : le tempo et le « 1 » se jugent à l'oreille."""
    g, temps = d["g"], 60 / d["g"]["bpm"]
    basses = g.get("basses") or [0]
    tiers = len(basses) // 3
    mesure = next((k for k in range(tiers, len(basses)) if basses[k] >= 0.55), tiers)
    debut = g["t1"] + (d["un"] + 4 * mesure) * temps
    bip = f"0.5*sin(2*PI*if(lt(mod(t,{4 * temps}),{temps}),1760,880)*t)*lt(mod(t,{temps}),0.04)"
    # -ss après -i : dans un mp3 à débit variable, sauter avant de décoder tombe à côté.
    return subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", d["fichier"], "-f", "lavfi", "-i", f"aevalsrc='{bip}':s=44100:d={32 * temps}",
                           "-filter_complex", f"[0:a]atrim=start={debut}:duration={32 * temps},asetpts=PTS-STARTPTS,aresample=44100,aformat=channel_layouts=mono,volume=0.6[m];"
                           "[m][1:a]amix=inputs=2:duration=shortest:normalize=0", "-ar", "44100", "-ac", "1", "-f", "wav", "-"],
                          capture_output=True, check=True, timeout=30).stdout


# --- La base de Mixxx et les fichiers du set. L'appelant tient le verrou du set.

def ouvrir_base():
    return sqlite3.connect(BASE, timeout=10, isolation_level=None)


def transaction(db, gestes):
    db.execute("begin immediate")          # tout ou rien, le temps le plus court possible
    try:
        r = gestes()
        db.execute("commit")
        return r
    except BaseException:
        if db.in_transaction:
            db.execute("rollback")
        raise


def sauver(*fichiers):
    """Copie la base de Mixxx et les fichiers du set avant d'y toucher."""
    ou = DEMANDES / "sauvegardes" / time.strftime("%Y-%m-%d_%H-%M-%S")
    ou.mkdir(parents=True, exist_ok=True)
    src, dst = sqlite3.connect(f"file:{BASE}?mode=ro", uri=True), sqlite3.connect(ou / "mixxxdb.sqlite")
    src.backup(dst)
    src.close(), dst.close()
    for f in fichiers:
        shutil.copy2(f, ou)


def enregistrer(d):
    """Le morceau dans la bibliothèque de Mixxx ; déjà là (retiré puis remis), sa grille est mise à jour. Renvoie son id."""
    f, g = pathlib.Path(d["fichier"]), d["g"]
    v = dict(artist=d["artiste"], title=d["titre"], duration=d["duree"], bitrate=d["debit"], samplerate=d["sr"], channels=d["canaux"], bpm=g["bpm"],
             beats=grille_mixxx(g["bpm"], g["t1"] + RETARD, d["sr"]), beats_version="BeatGrid-2.0", beats_sub_version="", bpm_lock=1, key=d["ton"], key_id=TONS[d["ton"]],
             replaygain=d["rg"], replaygain_peak=-1, filetype="mp3", mixxx_deleted=0, header_parsed=1, source_synchronized_ms=int(f.stat().st_mtime * 1000))
    db = ouvrir_base()

    def gestes():
        deja = db.execute("select y.id from library y join track_locations l on l.id=y.location where l.location=?", (str(f),)).fetchone()
        if deja:
            db.execute(f"update library set {','.join(k + '=?' for k in v)} where id=?", (*v.values(), deja[0]))
            return deja[0]
        loc = db.execute("insert into track_locations(location,filename,directory,filesize,fs_deleted,needs_verification) values(?,?,?,?,0,0)",
                         (str(f), f.name, str(f.parent), f.stat().st_size)).lastrowid
        w = v | dict(location=loc, played=0, cuepoint=0)
        return db.execute(f"insert into library({','.join(w)}) values({','.join('?' * len(w))})", tuple(w.values())).lastrowid
    try:
        return transaction(db, gestes)
    finally:
        db.close()


def poser(tid, apres, nom="Nouvel an"):
    """Le morceau dans la playlist, après la position « apres »."""
    db = ouvrir_base()

    def gestes():
        pid, = db.execute("select id from Playlists where name=?", (nom,)).fetchone()
        db.execute("update PlaylistTracks set position=position+1 where playlist_id=? and position>?", (pid, apres))
        db.execute("insert into PlaylistTracks(playlist_id,track_id,position,pl_datetime_added) values(?,?,?,datetime('now'))", (pid, tid, apres + 1))
    try:
        transaction(db, gestes)
    finally:
        db.close()


def oter(tid, nom="Nouvel an"):
    """Retire le morceau de la playlist ; il reste dans la bibliothèque, Mixxx l'a peut-être encore en mémoire."""
    db = ouvrir_base()

    def gestes():
        pid, = db.execute("select id from Playlists where name=?", (nom,)).fetchone()
        r = db.execute("select position from PlaylistTracks where playlist_id=? and track_id=?", (pid, tid)).fetchone()
        if r:
            db.execute("delete from PlaylistTracks where playlist_id=? and track_id=?", (pid, tid))
            db.execute("update PlaylistTracks set position=position-1 where playlist_id=? and position>?", (pid, r[0]))
    try:
        transaction(db, gestes)
    finally:
        db.close()


def ecrire_grille(tid, d=None):
    """La grille du morceau dans grilles.json ; sans d, elle en sort."""
    s = ICI / "grilles.json"
    grilles = [m for m in json.loads(s.read_text()) if m["id"] != tid]
    if d:
        g = d["g"]
        grilles.append({**g, "id": tid, "artiste": d["artiste"], "titre": d["titre"], **({} if d.get("tid") else {"t0_mixxx": g["t1"] + RETARD, "bpm_mixxx": g["bpm"], "ecart_mixxx_ms": 17})})
    tmp = s.with_suffix(".tmp")
    tmp.write_text(json.dumps(grilles, ensure_ascii=False, indent=1))
    tmp.replace(s)


def blocs(texte):
    """Les transitions d'un set.mix, bloc par bloc."""
    return re.findall(r'^transition .*(?:\n[ \t]+.*)*', texte, re.M)


if __name__ == "__main__":
    if sys.argv[1] == "tempo":
        tempo(sys.argv[2], float(sys.argv[3]))
    elif sys.argv[1] == "fichier":
        fichier(json.loads(sys.argv[2]))
    else:
        prepare(sys.argv[2])
