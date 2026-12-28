#!/usr/bin/env python3
"""Build 3 Mixxx crates for a 3-phase set (warm-up, build-up, peak) as M3U files.

Reads ~/.mixxx/mixxxdb.sqlite read-only. Energy proxy: artist tier + BPM + loudness
(Mixxx replaygain: lower gain = louder master). Each track lands in one crate only.
Import in Mixxx: Library > Crates > right click > Import crate.
"""
import re
import sqlite3
import sys
from pathlib import Path

DB = Path.home() / ".mixxx/mixxxdb.sqlite"
OUT = Path(__file__).resolve().parent.parent / "crates"
PER_CRATE = 40

# Artist tiers: 0 groovy/melodic, 1 driving electro, 2 bangers. Unlisted artists are ignored.
TIERS = {
    0: ["French 79", "Fred Nevch", "The Blaze", "Rone", "Polo & Pan", "Worakls", "Etienne de Cr",
        "Daft Punk", "Nasser", "C2C", "Max Cooper", "Grand Soleil", "MEUTE", "You Man",
        "Hungry Music", "The Shoes", "Vessel", "Basement Jaxx", "Fatboy Slim", "The Chemical Brothers"],
    1: ["The Chemical Brothers", "Vitalic", "Justice", "SebastiAn", "Sebastian", "Digitalism",
        "Boys Noize", "Gesaffelstein", "Mr. Oizo", "Danger", "Birdy Nam Nam", "2ManyDJs",
        "Ed Banger", "Le Wanski", "Apollo Four Forty", "Basement Jaxx", "Fatboy Slim", "Benny Benassi"],
    2: ["The Bloody Beetroots", "The Prodigy", "The Toxic Avenger", "South Central", "RIOT", "Riot",
        "Smash Stereo", "Tits & Clits", "Noisia", "Benny Benassi", "Carpenter Brut", "Boys Noize",
        "Vitalic", "Digitalism", "2ManyDJs"],
}

# Crate: (name, BPM window, allowed tiers)
CRATES = [
    ("Set 1 - Medium (warm-up)", (108, 124), {0, 1}),
    ("Set 2 - Montee (build-up)", (122, 130), {0, 1}),
    ("Set 3 - Explosif (peak)", (126, 140), {1, 2}),
]

EXCLUDE_TITLE = re.compile(
    r"\blive\b|minimix|mixtape|teaser|theme|intro\b|interlude|skit|megamix|dj mix|continuous|acapella|a cappella|radio edit|instrumental",
    re.I,
)


def tiers_of(artist):
    """Return (tiers, canonical artist) so name variants share the per-artist cap."""
    a = artist.lower()
    hits = [(t, n) for t, names in TIERS.items() for n in names if n.lower() in a]
    return {t for t, _ in hits}, (hits[0][1].lower() if hits else a)


def main():
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    rows = con.execute(
        """select l.id, l.artist, l.title, l.bpm, l.replaygain, l.key, l.duration, tl.location
           from library l join track_locations tl on tl.id = l.location
           where l.mixxx_deleted = 0 and l.bpm > 0 and tl.fs_deleted = 0"""
    ).fetchall()

    cands = []
    for tid, artist, title, bpm, rg, key, dur, loc in rows:
        artist, title = artist or "", title or ""
        t, canon = tiers_of(artist)
        if not t or not (150 <= (dur or 0) <= 540) or EXCLUDE_TITLE.search(title):
            continue
        loud = 1.0 - min(rg or 1.0, 1.0)  # 0 quiet .. ~0.8 very loud
        cands.append(dict(id=tid, artist=artist, title=title, bpm=bpm, loud=loud, key=key or "",
                          dur=dur, loc=loc, tiers=t, canon=canon))

    used, seen_titles, result = set(), set(), {}
    OUT.mkdir(exist_ok=True)
    # Fill the peak first so bangers are not eaten by earlier phases, then build-up, then warm-up.
    for idx in (2, 1, 0):
        name, (lo, hi), allowed = CRATES[idx]
        pool = []
        for c in cands:
            tier_ok = c["tiers"] & allowed
            if c["id"] in used or not tier_ok or not (lo <= c["bpm"] <= hi):
                continue
            tier = max(tier_ok) if idx else min(tier_ok)
            if idx == 0:  # warm-up: groovy, not too loud, mid tempo
                score = (1 - tier) * 2 + (1 - abs(c["bpm"] - 118) / 10) - max(c["loud"] - 0.65, 0) * 3
            else:  # build-up / peak: energy = tier + loudness + tempo
                score = tier * 1.5 + c["loud"] * 3 + (c["bpm"] - lo) / (hi - lo)
            pool.append((score, c))
        pool.sort(key=lambda x: -x[0])
        picked, per_artist = [], {}
        for score, c in pool:
            norm = re.sub(r"\W+", "", c["title"].lower().split("(")[0])
            a = c["canon"]
            if norm in seen_titles or per_artist.get(a, 0) >= 4:
                continue
            picked.append(c)
            seen_titles.add(norm)
            per_artist[a] = per_artist.get(a, 0) + 1
            used.add(c["id"])
            if len(picked) == PER_CRATE:
                break
        picked.sort(key=lambda c: (c["bpm"], c["key"]))
        path = OUT / f"{name}.m3u"
        with path.open("w", encoding="utf-8") as f:
            f.write("#EXTM3U\n")
            for c in picked:
                f.write(f"#EXTINF:{int(c['dur'])},{c['artist']} - {c['title']}\n{c['loc']}\n")
        result[name] = [c["id"] for c in picked]
        total = sum(c["dur"] for c in picked) / 60
        print(f"== {name}: {len(picked)} tracks, {total:.0f} min -> {path}")
        if "-v" in sys.argv:
            for c in picked:
                print(f"  {c['bpm']:6.1f} {c['key']:4} {c['loud']:.2f}  {c['artist'][:22]:22} {c['title'][:50]}")
    if "--apply" in sys.argv:
        apply(result)


def apply(result):
    """Write the crates into the Mixxx DB (Mixxx must be closed). Same-name crates are refilled."""
    import shutil
    import subprocess
    import time
    if subprocess.run(["pgrep", "-x", "mixxx"], capture_output=True).returncode == 0:
        sys.exit("Mixxx tourne : ferme-le avant --apply (il garde la base ouverte).")
    backup = DB.with_name(f"mixxxdb.sqlite.bak-crates-{time.strftime('%Y%m%d-%H%M%S')}")
    shutil.copy2(DB, backup)
    con = sqlite3.connect(DB)
    with con:
        for name, ids in result.items():
            con.execute("insert or ignore into crates (name) values (?)", (name,))
            (cid,) = con.execute("select id from crates where name = ?", (name,)).fetchone()
            con.execute("delete from crate_tracks where crate_id = ?", (cid,))
            con.executemany("insert into crate_tracks (crate_id, track_id) values (?, ?)", [(cid, i) for i in ids])
            con.execute("update crates set count = ? where id = ?", (len(ids), cid))
            print(f"crate '{name}' (id {cid}) : {len(ids)} morceaux")
    print(f"backup : {backup}")


if __name__ == "__main__":
    main()
