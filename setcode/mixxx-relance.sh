#!/bin/sh
# Relance Mixxx. Coupe le son : à ne pas lancer pendant qu'un deck joue (rien ne le vérifie ici).
# La playlist du set se rouvre toute seule : le serveur la demande au « bonjour » de Setcode.js.
i3-msg '[class="Mixxx"] kill' >/dev/null
for i in $(seq 30); do pgrep -x mixxx >/dev/null || break; sleep 1; done
(setsid mixxx $MIXXX_OPTS >/dev/null 2>&1 < /dev/null &)
for i in $(seq 40); do grep -q "SETCODE bonjour" ~/.mixxx/mixxx.log 2>/dev/null && break; sleep 1; done
sleep 4
i3-msg '[class="Mixxx"] move container to workspace number 4' >/dev/null
