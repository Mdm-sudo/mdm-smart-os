#!/usr/bin/env bash
# Puntini e linee animate dello sfondo (caricamento, accesso, primo avvio)
# con i colori del logo MDM al posto del blu originale.
set -euo pipefail
WWW="$1"
COLORI='["#ef4444","#f97316","#facc15","#22c55e","#06b6d4","#3b82f6","#8b5cf6","#ec4899"]'
n=0
while IFS= read -r -d '' f; do
  grep -q 'preset:"links"' "$f" || continue
  COLORI="$COLORI" perl -0pi -e '
    s#particles:\{\s*color:\{\s*value:[^{}]+\},\s*links:\{\s*color:\{\s*value:[^{}]+\}#particles:{color:{value:$ENV{COLORI}},links:{color:{value:"mid"}#g
  ' "$f"
  grep -q 'links:{color:{value:"mid"}' "$f" || { echo "colori-particelle: ATTENZIONE formato non riconosciuto in $f"; continue; }
  [ -f "$f.gz" ] && gzip -9 -n -k -f "$f"
  if [ -f "$f.br" ]; then
    if command -v brotli >/dev/null; then brotli -q 11 -f -k "$f"; else rm -f "$f.br"; fi
  fi
  n=$((n + 1))
done < <(find "$WWW" -name "*.js" ! -name "*.map" -print0)
echo "colori-particelle: file modificati: $n"
