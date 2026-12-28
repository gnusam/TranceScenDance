#!/bin/sh
# Détourne la sortie principale de Mixxx vers un fichier (rien dans les enceintes) : capture.sh debut fichier.wav | capture.sh fin
D=alsa_output.usb-AlphaTheta_Corporation_DDJ-FLX2_EIMP152975YY-00.analog-surround-40
if [ "$1" = debut ]; then
  pw-link -d Mixxx:out_0 $D:playback_FL; pw-link -d Mixxx:out_1 $D:playback_FR
  (pw-record --target 0 -P '{ node.name=setcode-rec node.autoconnect=false }' --rate 44100 --channels 2 "$2" >/dev/null 2>&1 &)
  sleep 1.5
  pw-link Mixxx:out_0 setcode-rec:input_FL && pw-link Mixxx:out_1 setcode-rec:input_FR
else
  pkill -INT pw-record; sleep 0.5
  pw-link Mixxx:out_0 $D:playback_FL; pw-link Mixxx:out_1 $D:playback_FR
fi
