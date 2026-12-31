#!/bin/sh
# Rejoue Setcode.js dans un faux Mixxx, sans son, avec le moteur JavaScript de Qt (celui de Mixxx).
# SCRIPT=/chemin/Setcode.js.neuf ./lance.sh ... : essayer une copie du script sans toucher à celui que Mixxx recharge.
# usage : ./lance.sh [scénario]   (voir scenarios.py ; sans argument : tous, dix à la fois ; SET : le set entier ;
# SET direct : le set entier en mode soirée). ETATS=1 affiche aussi les battements. Sort en erreur si une ligne ECHEC
# apparaît ou si le script plante.
ici=$(cd "$(dirname "$0")" && pwd)

# Un scénario, dans son propre dossier : « --un dossier nom », la sortie dans dossier/nom.sortie.
if [ "$1" = --un ]; then
    tmp=$2 ; nom=$3 ; d="$tmp/$nom.d" ; mkdir "$d"
    [ -n "$ETATS" ] && etats='^$' || etats='^ *[0-9.]+  etat '
    # Le script est enfermé dans une fonction : le banc peut en refaire un neuf, comme Mixxx quand il le recharge.
    # Le banc entier l'est aussi : un scénario peut en faire tourner un second, témoin du premier.
    { printf 'var sc = '; cat "$tmp/$nom.json"; echo '; function fauxMixxx(sc) {'; cat "$ici/prelude.js"; echo 'function moteurNeuf() {'
      sed -e 's/Date\.now()/__now()/g' -e 's/console\.log(/__nolog(/g' "${SCRIPT:-$ici/../Setcode.js}"; echo 'return Setcode; }'; cat "$ici/fin.js"
      echo '} function run() { return fauxMixxx(sc).run(); }'; } > "$d/combo.js"
    cp "$ici/sim.qml" "$d/"
    (cd "$d" && QT_FORCE_STDERR_LOGGING=1 QT_QPA_PLATFORM=offscreen timeout 600 qml6 sim.qml 2>&1) | sed 's/^qml: //' > "$d/brut"
    { echo "== $nom : $(cat "$tmp/$nom.txt")"
      grep -v -E '^$|bonjour|^ *[0-9.]+  plan |pitch -?[1-9][0-9.]* -> -?[0-9]*\.[0-9]*[1-9]|pitch -?0\.[0-9]*[1-9][0-9]* -> -?0\.[0-9]*[1-9]' "$d/brut" | grep -v -E "$etats"
      grep -q -e '-- fin : ' "$d/brut" || echo "ECHEC $nom : le banc n'est pas allé au bout" ; } > "$tmp/$nom.sortie"
    exit 0
fi

tmp=$(mktemp -d) ; trap 'rm -rf "$tmp"' EXIT
python3 "$ici/scenarios.py" "$tmp" "$@" || exit 1
noms=${1:-$(cat "$tmp/noms")}
for nom in $noms; do [ -f "$tmp/$nom.json" ] || { echo "ECHEC scénario $nom inconnu" ; exit 1 ; } ; done
printf '%s\n' $noms | xargs -P 10 -I{} sh "$ici/lance.sh" --un "$tmp" {}
code=0
for nom in $noms; do
    [ -f "$tmp/$nom.sortie" ] || echo "ECHEC $nom : aucune sortie" > "$tmp/$nom.sortie"
    cat "$tmp/$nom.sortie"
    grep -q ECHEC "$tmp/$nom.sortie" && code=1
done
exit $code
