#!/usr/bin/env python3
"""Genere Launch-Control-XL-4decks.midi.xml : mapping direct (sans JS) du Launch Control XL, template usine 9 (canal MIDI 9, status 0xB8).

Une colonne = un deck, dans l'ordre d'affichage de la skin (3, 1, 2, 4) : les 24 potards et 8 faders ont une position physique, donc plus de remise a zero quand on change de deck.
Colonnes 1-4 (decks 3, 1, 2, 4) : EQ aigus/mediums/graves (rangees 1-3), fader = volume du deck.
Colonnes 5-8 (decks 3, 1, 2, 4) : gain (rangee 1) et filtre (rangee 3, comme en bas de la voie sur la skin) ; faders 5-8 : master, casque, mix casque, balance.
Colonnes 5-8, boutons : Track Focus boucle x2, Track Control boucle /2, les deux ensemble sortent de la boucle.
Usage : python3 -I build_lcxl_xml.py > ../Launch-Control-XL-4decks.midi.xml
"""
STATUS = 0xB8
ROW1, ROW2, ROW3, FADER = 13, 29, 49, 77  # premier CC de chaque rangee, +0..+7 par colonne

FOCUS = (41, 42, 43, 44)
PLAY = (73, 74, 75, 76)
LOOP = (57, 58, 59, 60, 89, 90, 91, 92)  # Track Focus 5-8 : boucle x2 ; Track Control 5-8 : boucle /2
controls = []
def add(desc, cc, group, key):
    controls.append((desc, cc, group, key))

# La skin 4 decks de Mixxx affiche le mixer dans l'ordre deck 3, 1, 2, 4 : le LCXL suit l'ecran.
SKIN_ORDER = (3, 1, 2, 4)

for col, n in enumerate(SKIN_ORDER):
    eq = "[EqualizerRack1_[Channel%d]_Effect1]" % n
    add("deck%d_eq_high" % n, ROW1 + col, eq, "parameter3")
    add("deck%d_eq_mid" % n, ROW2 + col, eq, "parameter2")
    add("deck%d_eq_low" % n, ROW3 + col, eq, "parameter1")
    add("deck%d_volume" % n, FADER + col, "[Channel%d]" % n, "volume")
    add("deck%d_gain" % n, ROW1 + 4 + col, "[Channel%d]" % n, "pregain")
    add("deck%d_filter" % n, ROW3 + 4 + col, "[QuickEffectRack1_[Channel%d]]" % n, "super1")
add("master_gain", FADER + 4, "[Master]", "gain")
add("headphone_gain", FADER + 5, "[Master]", "headGain")
add("headphone_mix", FADER + 6, "[Master]", "headMix")
add("master_balance", FADER + 7, "[Master]", "balance")

out = ['<?xml version="1.0" encoding="utf-8"?>',
       '<!-- Launch Control XL 4 decks (perso) : genere par tools/build_lcxl_xml.py, ne pas editer a la main. -->',
       '<MixxxControllerPreset schemaVersion="1" mixxxVersion="2.6">',
       '    <info>',
       '        <name>Launch Control XL 4 decks (perso)</name>',
       '        <author>gnusam</author>',
       '        <description>Launch Control XL (template usine 9) : EQ, gain, filtre et volume des 4 decks, une colonne par deck</description>',
       '    </info>',
       '    <controller id="Launch Control XL">',
       '        <scriptfiles>',
       '            <file functionprefix="LCXL" filename="Launch-Control-XL-4decks.js"/>',
       '        </scriptfiles>',
       '        <controls>']
for desc, cc, group, key in controls:
    out += ['            <control>',
            '                <description>%s</description>' % desc,
            '                <group>%s</group>' % group,
            '                <key>%s</key>' % key,
            '                <status>0x%02X</status>' % STATUS,
            '                <midino>0x%02X</midino>' % cc,
            '                <options><soft-takeover/></options>',
            '            </control>']
for note in sorted(FOCUS):
    out += ['            <control>',
            '                <description>focus_note_%d</description>' % note,
            '                <group>[Master]</group>',
            '                <key>LCXL.focus</key>',
            '                <status>0x98</status>',
            '                <midino>0x%02X</midino>' % note,
            '                <options><script-binding/></options>',
            '            </control>']
for note in sorted(PLAY):
    out += ['            <control>',
            '                <description>play_note_%d</description>' % note,
            '                <group>[Master]</group>',
            '                <key>LCXL.play</key>',
            '                <status>0x98</status>',
            '                <midino>0x%02X</midino>' % note,
            '                <options><script-binding/></options>',
            '            </control>']
for note in LOOP:
    for status in (0x98, 0x88):  # appui et relachement
        out += ['            <control>',
                '                <description>loop_note_%d_%02x</description>' % (note, status),
                '                <group>[Master]</group>',
                '                <key>LCXL.loopButton</key>',
                '                <status>0x%02X</status>' % status,
                '                <midino>0x%02X</midino>' % note,
                '                <options><script-binding/></options>',
                '            </control>']
out += ['        </controls>', '    </controller>', '</MixxxControllerPreset>', '']
print("\n".join(out), end="")
