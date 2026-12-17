#!/bin/bash

# Banner MDM al posto di quello originale
cat /etc/mdm/banner.txt 2>/dev/null || true
echo

# Indirizzo del NUC: lo scrivo io (non dipende dal testo del banner originale,
# che cambia da una versione all'altra)
mostra_indirizzi() {
  local ips
  ips="$(ha network info --raw-json 2>/dev/null | grep -oE '"[0-9]{1,3}(\.[0-9]{1,3}){3}/[0-9]+"' | tr -d '"' | cut -d/ -f1 | grep -vE '^(127\.|172\.30\.|172\.17\.)' | sort -u)"
  if [ -n "$ips" ]; then
    for ip in $ips; do echo "  Indirizzo MDM:   http://${ip}:8123"; done
  else
    echo "  Indirizzo MDM:   rete non ancora pronta (riprova tra poco con: network info)"
  fi
  local nome
  nome="$(ha host info --raw-json 2>/dev/null | grep -oE '"hostname": *"[^"]+"' | head -1 | sed 's/.*"\([^"]*\)"$/\1/')"
  echo "  Nome in rete:    http://${nome:-mdm-smart}.local:8123"
  echo
}
for i in 1 2 3 4 5 6; do
  ha network info --raw-json >/dev/null 2>&1 && break
  sleep 5
done
mostra_indirizzi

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
