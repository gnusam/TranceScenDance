#!/usr/bin/env python3
"""Installe le mapping DDJ-FLX2 4 decks pour Mixxx et bascule la FLX2 entre ce mapping et celui de la FLX4.

Usage : python3 -I install.py                         (mode à blanc : affiche ce qui serait fait, n'écrit rien)
        python3 -I install.py --apply                 (symlinks du XML et des quatre JS dans <mixxx-dir>/controllers)
        python3 -I install.py --apply --copy          (copie à la place des symlinks)
        python3 -I install.py --apply --cfg           (en plus : mixxx.cfg pointe sur le XML du mapping)
        python3 -I install.py --apply --restore-flx4  (seulement : mixxx.cfg pointe de nouveau sur le XML FLX4 de Mixxx)

Seuls écrits : <mixxx-dir>/controllers, mixxx.cfg, sa sauvegarde mixxx.cfg.avant-flx2-4decks et le
fichier temporaire mixxx.cfg.tmp-flx2-4decks (renommé sur mixxx.cfg, supprimé s'il reste après un échec).
--mixxx-dir et --cfg-path redirigent ces emplacements (essais sur un dossier de test) ; la variable
d'environnement DJ_MIXXX_DIR donne la valeur par défaut de --mixxx-dir. --cfg et --restore-flx4 refusent
de tourner si Mixxx est lancé (il réécrit mixxx.cfg à la fermeture) ou si pgrep est absent (on ne peut
pas le savoir). Un dossier à la place d'un fichier du mapping dans <mixxx-dir>/controllers est refusé
(code 1). mixxx.cfg est lu et écrit en utf-8 avec surrogateescape, fins de ligne conservées.
Bibliothèque standard seulement.
"""
import argparse
import os
import shutil
import subprocess
import sys

SRC_DIR = str(__import__("pathlib").Path(__file__).resolve().parents[1])
DEFAULT_MIXXX_DIR = str(__import__("pathlib").Path.home() / ".mixxx")
FLX4_XML = "/usr/share/mixxx/controllers/Pioneer-DDJ-FLX4.midi.xml"
XML = "DDJ-FLX2-4decks.midi.xml"
# Ordre de <scriptfiles> dans le XML (contrat gelé).
FILES = [XML, "DDJ-FLX2-4decks-core.js", "DDJ-FLX2-4decks-transport.js",
         "DDJ-FLX2-4decks-mixer.js", "DDJ-FLX2-4decks-pads.js"]
SECTION = "[ControllerPreset]"
KEY = "DDJ-FLX2_MIDI_1"
BACKUP_SUFFIX = ".avant-flx2-4decks"


def mixxx_running():
    """True si Mixxx est lancé, False sinon, None si pgrep est absent (on ne peut pas le savoir)."""
    try:
        return subprocess.run(["pgrep", "-x", "mixxx"], capture_output=True).returncode == 0
    except FileNotFoundError:
        return None


def link_files(src_dir, dst_dir, copy, apply):
    """Pose (ou, à blanc, annonce) les cinq entrées ; rend la liste des sources absentes."""
    missing = []
    for name in FILES:
        src, dst = os.path.join(src_dir, name), os.path.join(dst_dir, name)
        verb = "copie" if copy else "symlink"
        if not os.path.exists(src):
            print(f"  {verb} {dst} : source absente ({src}), ignoré")
            missing.append(name)
            continue
        if copy:
            same = os.path.isfile(dst) and not os.path.islink(dst) and open(src, "rb").read() == open(dst, "rb").read()
        else:
            same = os.path.islink(dst) and os.readlink(dst) == src
        if same:
            print(f"  {verb} {dst} : déjà en place")
            continue
        print(f"  {verb} {dst} -> {src}" if not copy else f"  {verb} {src} -> {dst}")
        if not apply:
            continue
        os.makedirs(dst_dir, exist_ok=True)
        if os.path.lexists(dst):
            os.remove(dst)
        if copy:
            shutil.copyfile(src, dst)
        else:
            os.symlink(src, dst)
    return missing


def set_preset_line(cfg_path, value, apply):
    """Remplace la valeur de la ligne KEY dans [ControllerPreset], sans toucher aucune autre ligne.

    Rend 0 si fait ou déjà en place, 1 si la ligne est introuvable.
    """
    target = f"{KEY} {value}"
    try:
        with open(cfg_path, encoding="utf-8", errors="surrogateescape", newline="") as f:
            lines = f.read().splitlines(keepends=True)
    except FileNotFoundError:
        print(f"  {cfg_path} : introuvable, rien à modifier")
        return 1
    section, found = None, None
    for i, line in enumerate(lines):
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            section = s
        elif section == SECTION and line.startswith(KEY + " "):
            found = i
            break
    if found is None:
        print(f"  {cfg_path} : ligne {KEY} absente de {SECTION}, rien à modifier")
        return 1
    old = lines[found].rstrip("\r\n")
    eol = lines[found][len(old):]
    if old == target:
        print(f"  {cfg_path} : ligne {KEY} déjà sur {value}")
        return 0
    print(f"  {cfg_path} : {SECTION} ligne {KEY}\n    - {old}\n    + {target}")
    if not apply:
        return 0
    backup = cfg_path + BACKUP_SUFFIX
    if os.path.exists(backup):
        print(f"  sauvegarde {backup} : déjà présente, conservée")
    else:
        shutil.copy2(cfg_path, backup)
        print(f"  sauvegarde {backup} : créée")
    lines[found] = target + eol
    tmp = cfg_path + ".tmp-flx2-4decks"
    try:
        with open(tmp, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
            f.writelines(lines)
        shutil.copymode(cfg_path, tmp)
        os.replace(tmp, cfg_path)
    finally:
        if os.path.lexists(tmp):
            os.remove(tmp)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="écrit réellement (sans cette option : mode à blanc)")
    ap.add_argument("--copy", action="store_true", help="copie les fichiers au lieu de poser des symlinks")
    ap.add_argument("--cfg", action="store_true", help="pointe mixxx.cfg sur le XML du mapping (exige --apply)")
    ap.add_argument("--restore-flx4", action="store_true", help="remet le XML FLX4 dans mixxx.cfg (exige --apply)")
    ap.add_argument("--mixxx-dir", default=os.environ.get("DJ_MIXXX_DIR", DEFAULT_MIXXX_DIR),
                    help="dossier de Mixxx (défaut : $DJ_MIXXX_DIR ou %s)" % DEFAULT_MIXXX_DIR)
    ap.add_argument("--cfg-path", help="mixxx.cfg à modifier (défaut : <mixxx-dir>/mixxx.cfg)")
    args = ap.parse_args()
    if (args.cfg or args.restore_flx4) and not args.apply:
        ap.error("--cfg et --restore-flx4 exigent --apply")
    if args.cfg and args.restore_flx4:
        ap.error("--cfg et --restore-flx4 s'excluent")
    if args.restore_flx4 and args.copy:
        ap.error("--copy n'a pas de sens avec --restore-flx4")

    dst_dir = os.path.join(args.mixxx_dir, "controllers")
    cfg_path = args.cfg_path or os.path.join(args.mixxx_dir, "mixxx.cfg")
    xml_dst = os.path.join(dst_dir, XML)
    print("Mode à blanc : rien n'est écrit (ajouter --apply)." if not args.apply else "Application.")

    if args.cfg or args.restore_flx4:
        running = mixxx_running()
        if running is None:
            print("pgrep est absent : impossible de savoir si Mixxx est lancé, mixxx.cfg non modifiée.", file=sys.stderr)
            return 1
        if running:
            print("Mixxx est lancé : il réécrit mixxx.cfg à la fermeture. Le fermer puis relancer.", file=sys.stderr)
            return 1

    rc = 0
    if args.restore_flx4:
        print("Retour au mapping FLX4 :")
        return set_preset_line(cfg_path, FLX4_XML, True)

    # Un dossier à la place d'un fichier du mapping : os.remove échouerait au milieu de la pose.
    dirs = [n for n in FILES if os.path.isdir(os.path.join(dst_dir, n)) and not os.path.islink(os.path.join(dst_dir, n))]
    if dirs:
        for n in dirs:
            print(f"{os.path.join(dst_dir, n)} est un dossier : à retirer à la main, rien n'est écrit.", file=sys.stderr)
        return 1

    print(f"Fichiers dans {dst_dir} :")
    missing = link_files(SRC_DIR, dst_dir, args.copy, args.apply)
    if missing:
        print(f"{len(missing)} fichier(s) absent(s) de {SRC_DIR}, ignoré(s).")

    # Sans le XML, pointer mixxx.cfg dessus ferait échouer le chargement du mapping : on s'abstient.
    if args.cfg and missing:
        print(f"{len(missing)} fichier(s) absent(s) ({', '.join(missing)}) : mixxx.cfg non modifiée.", file=sys.stderr)
        return 1
    print("Configuration de Mixxx :")
    if args.cfg or not args.apply:
        # À blanc, on annonce la ligne visée sans rien écrire ; un échec de lecture n'est pas une erreur.
        r = set_preset_line(cfg_path, xml_dst, args.apply and args.cfg)
        rc = r if args.cfg else 0
    else:
        print(f"  mixxx.cfg non touchée (ajouter --cfg pour y viser {xml_dst})")
    return rc


if __name__ == "__main__":
    sys.exit(main())
