#!/usr/bin/env python3
"""Génère DDJ-FLX2-4decks.midi.xml depuis controls.toml. Jamais d'édition à la main du XML.

Usage : python3 -I build_xml.py [--check] [--controls <chemin>] [--out <chemin>]
Sans option écrit le XML ; --check sort 1 si le fichier présent diffère de ce que le script produirait.
Les contrôles sans handler ni key (déclarés non branchés) ne produisent pas de <control>.
Bibliothèque standard seulement.
"""
import argparse, importlib.util, sys
from pathlib import Path
from xml.sax.saxutils import escape

TOOLS = Path(__file__).resolve().parent
MAP = TOOLS.parent

# Le chargement et le développement des pad_range sont ceux de check_mapping.py : une seule définition de la table.
_spec = importlib.util.spec_from_file_location("check_mapping", TOOLS / "check_mapping.py")
cm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cm)

HEADER = """<?xml version="1.0" encoding="utf-8"?>
<!--
    DDJ-FLX2 4 decks (perso) : fichier généré par tools/build_xml.py depuis controls.toml, ne pas éditer à la main.
    Dérivé de Pioneer-DDJ-FLX4.midi.xml de Mixxx (auteurs Warker, nschloe, dj3730, jusko, Robert904).
    Licence : GNU General Public License version 2 ou ultérieure.
-->
<MixxxControllerPreset schemaVersion="1" mixxxVersion="2.6">
    <info>
        <name>DDJ-FLX2 4 decks (perso)</name>
        <author>Warker, nschloe, dj3730, jusko, Robert904 (FLX4) ; adaptation DDJ-FLX2 4 decks</author>
        <description>Controller Midi Mapping for the Pioneer DDJ-FLX2 with 4 decks, derived from the DDJ-FLX4 mapping</description>
    </info>
    <controller id="DDJ-FLX2">
        <scriptfiles>
"""
FOOTER = """        </controls>
        <outputs/>
    </controller>
</MixxxControllerPreset>
"""


def control(e):
    """Le bloc <control> d'une entrée à handler ou key non vide."""
    if e.get("handler"):
        group, key, opts = cm.SIDE_GROUP[e["side"]], e["handler"], ["Script-Binding"]
    else:
        group, key = e["group"], e["key"]
        opts = [o.strip() for o in e.get("options", "").split(",") if o.strip()]
    lines = ["            <control>",
             f"                <description>{escape(e['name'])}</description>",
             f"                <group>{escape(group)}</group>",
             f"                <key>{escape(key)}</key>",
             f"                <status>{e['status']:#04X}</status>".replace("0X", "0x"),
             f"                <midino>{e['midino']:#04X}</midino>".replace("0X", "0x")]
    if opts:
        lines += ["                <options>"] + [f"                    <{o}/>" for o in opts] + ["                </options>"]
    return "\n".join(lines + ["            </control>"])


def build(controls):
    """Rend (texte du XML, erreurs)."""
    data, entries, errs = cm.load(controls, False)
    if errs:
        return "", errs
    wired = sorted((e for e in entries if e.get("handler") or e.get("key")), key=cm.addr)
    files = "".join(f'            <file functionprefix="{"DDJFLX2" if p == "core" else ""}" filename="{cm.JS[p].name}"/>\n' for p in cm.PARTS)
    return HEADER + files + "        </scriptfiles>\n        <controls>\n" + "\n".join(control(e) for e in wired) + "\n" + FOOTER, []


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="échoue si le XML présent diffère de la génération")
    ap.add_argument("--controls", default=str(MAP / "controls.toml"))
    ap.add_argument("--out", default=str(cm.XML))
    args = ap.parse_args()
    text, errs = build(args.controls)
    if errs:
        print("\n".join(f"ERREUR {e}" for e in errs), file=sys.stderr)
        return 1
    out = Path(args.out)
    if args.check:
        if not out.exists() or out.read_text(encoding="utf-8") != text:
            print(f"ERREUR {out} diffère de la génération : relancer build_xml.py", file=sys.stderr)
            return 1
        print(f"ok : {out.name} à jour")
        return 0
    out.write_text(text, encoding="utf-8")
    print(f"{out} écrit : {text.count('<control>')} contrôles")
    return 0


if __name__ == "__main__":
    sys.exit(main())
