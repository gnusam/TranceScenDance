#!/bin/sh
# Envoie le son de Mixxx (sortie principale) à un autre PC Linux par le réseau local ou Tailscale, en VBAN (PipeWire, rien à installer).
#   chez celui qui écoute :  sh flux_son.sh recoit [ms]         -> une entrée son « Son de Mixxx » apparaît
#   chez celui qui joue   :  sh flux_son.sh envoie 192.168.x.y  (adresse du PC qui écoute, Tailscale 100.x comprise)
# Laisser le terminal ouvert ; Ctrl-C arrête tout. Port : UDP 6980. Son haché : relancer l'écoute avec 150.
set -eu

recoit() {
    echo "Adresse de ce PC, à donner à celui qui joue :"
    ip -4 -br addr show scope global | grep -v -E '^(docker|br-|veth)' | awk '{print "  " $1 " : " $3}'
    exec pw-cli -m load-module libpipewire-module-vban-recv '{
        source.ip = "0.0.0.0"  source.port = 6980  sess.latency.msec = '"${1:-60}"'  audio.position = [ FL FR ]
        stream.props = { media.class = "Audio/Source"  node.name = "son-de-mixxx"  node.description = "Son de Mixxx" }
        stream.rules = [ { matches = [ { sess.name = "~.*" } ] actions = { create-stream = { stream.props = {
            media.class = "Audio/Source"  node.name = "son-de-mixxx"  node.description = "Son de Mixxx" } } } } ] }'
}

envoie() {
    pw-cli -m load-module libpipewire-module-vban-send "{
        destination.ip = \"$1\"  destination.port = 6980  net.mtu = 1280  sess.name = \"mixxx\"  audio.format = \"S16LE\"  audio.rate = 48000  audio.channels = 2  audio.position = [ FL FR ]
        stream.props = { node.name = \"flux-son\"  node.autoconnect = false  audio.channels = 2  audio.position = [ FL FR ]  node.description = \"Flux son vers $1\" } }" >/dev/null &
    module=$!
    # L'état de la soirée (morceau en cours, suivant, transition) pour les visuels, s'ils l'écoutent sur le port 8770.
    # Avec setcode/visuels.py à côté, les drops et les breaks à venir partent avec.
    visuels="$(dirname "$0")/../setcode/visuels.py"
    if [ -f "$visuels" ]; then
        python3 "$visuels" "$1" &
    else
        while :; do
            soiree=$(curl -s -m2 http://127.0.0.1:8766/api/soiree) && [ -n "$soiree" ] &&
                printf '%s' "$soiree" | curl -s -m2 -o /dev/null -H 'Content-Type: application/json' --data-binary @- "http://$1:8770/mixxx" || :
            sleep 0.3
        done &
    fi
    relais=$!
    trap 'kill $module $relais 2>/dev/null; exit 0' INT TERM EXIT
    etat=""
    while kill -0 $module 2>/dev/null; do
        # Les deux premières sorties de Mixxx sont la sortie principale ; on les relie à nouveau s'il redémarre.
        set -- $(pw-link -o | grep -i '^mixxx[^:]*:' | head -2)
        if [ $# -eq 2 ]; then
            pw-link "$1" flux-son:send_FL 2>/dev/null || true
            pw-link "$2" flux-son:send_FR 2>/dev/null || true
            nouveau="le son de Mixxx part ($1, $2)"
        else
            nouveau="j'attends Mixxx"
        fi
        [ "$nouveau" = "$etat" ] || { etat=$nouveau; echo "$etat"; }
        sleep 2
    done
    echo "le module d'envoi s'est arrêté" >&2
    exit 1
}

case "${1:-}" in
    recoit) recoit "${2:-}" ;;
    envoie) [ -n "${2:-}" ] || { echo "usage : $0 envoie ADRESSE" >&2; exit 2; }; envoie "$2" ;;
    *) echo "usage : $0 recoit | envoie ADRESSE" >&2; exit 2 ;;
esac
