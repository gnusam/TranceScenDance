#!/usr/bin/env python3
"""Affiche en clair ce que répond le script Setcode de Mixxx (sysex F0 7D 40 ...)."""
import subprocess, sys, time
p = subprocess.Popen(["aseqdump", "-p", "14:0"], stdout=subprocess.PIPE, text=True)
for ligne in p.stdout:
    if "System exclusive" in ligne and "F0 7D 40" in ligne:
        o = bytes.fromhex(ligne.split("F0 7D 40", 1)[1].replace("F7", "").replace(" ", ""))
        print(time.strftime("%H:%M:%S"), o.decode("ascii", "replace"), flush=True)
