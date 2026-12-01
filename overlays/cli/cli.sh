#!/bin/bash

# Banner MDM al posto di quello originale
cat /etc/mdm/banner.txt 2>/dev/null || true
echo

# Informazioni di sistema (indirizzi, versioni) senza il disegno originale
ha banner 2>/dev/null | sed '1,/command line interface\./d' || true

# Primo avvio: il tecnico sceglie la sua password qui, con la tastiera del NUC
tecnico_da_registrare() {
  local risposta
  risposta="$(ha auth list --raw-json 2>/dev/null)" || return 1
  grep -q "da registrare" <<<"$risposta"
}
for i in $(seq 1 100000); do
  if tecnico_da_registrare; then
    echo "  >>> Primo avvio: scegli la password del tecnico."
    /usr/bin/mdm-tecnico && break
  fi
  lista="$(ha auth list --raw-json 2>/dev/null)"
  grep -q '"Tecnico MDM"' <<<"$lista" && break                                   # già registrato
  grep -q '"is_owner": *true' <<<"$lista" && ! grep -q "da registrare" <<<"$lista" && break  # impianto vecchio
  [ "$i" = 1 ] && echo "  Attendo che il sistema sia pronto per la registrazione del tecnico..."
  sleep 10
done
echo "  Per cambiare la password del tecnico scrivi qui:"
echo "     auth reset --username tecnico --password LA-TUA-PASSWORD"
echo

# Console interattiva
exec bash --noprofile --rcfile /etc/ha-cli/.repl_rc -i
