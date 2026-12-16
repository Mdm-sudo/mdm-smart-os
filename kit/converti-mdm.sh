#!/bin/sh
# MDM Smart – passa un Home Assistant OS esistente a MDM (parti visibili), da remoto.
# Da lanciare nel Terminale (app "Terminal & SSH") come amministratore:
#   curl -fsSL https://mdm-sudo.github.io/mdm-smart-os/kit/converti-mdm.sh | sh
# Non tocca dispositivi, Zigbee, automazioni, utenti né le app già configurate.
set -e
URL="https://mdm-sudo.github.io/mdm-smart-os"
C=/config; [ -f /homeassistant/configuration.yaml ] && C=/homeassistant
scarica() { curl -fsSL --retry 3 "$1" -o "$2" 2>/dev/null || wget -qO "$2" "$1"; }

echo "== MDM Smart: passaggio da Home Assistant =="
[ -f "$C/configuration.yaml" ] || { echo "✗ Non trovo configuration.yaml"; exit 1; }

echo "1/6 Backup di sicurezza (può volerci qualche minuto)…"
ha backups new --name "Prima di MDM Smart" >/dev/null && echo "   ✓ backup fatto"

echo "2/6 Scarico le parti MDM…"
scarica "$URL/mdm-config.json" /tmp/mdm.json
scarica "$URL/mdm-config.tar.gz" /tmp/mdm.tgz
SHA=$(sed -n 's/.*"sha256": *"\([0-9a-f]*\)".*/\1/p' /tmp/mdm.json)
VER=$(sed -n 's/.*"versione": *\([0-9]*\).*/\1/p' /tmp/mdm.json)
echo "$SHA  /tmp/mdm.tgz" | sha256sum -c - >/dev/null && echo "   ✓ file controllato"

echo "3/6 Installo…"
mkdir -p "$C/mdm"
tar -xzf /tmp/mdm.tgz -C "$C"
rm -f "$C/.versione"; echo "$VER" > "$C/mdm/.versione"
[ -f "$C/mdm/casa.yaml" ] || scarica "$URL/kit/casa.yaml" "$C/mdm/casa.yaml"
echo "   ✓ parti MDM copiate"

echo "4/6 Configurazione…"
cp "$C/configuration.yaml" "$C/configuration.yaml.prima-di-mdm"
grep -q '^mdm:' "$C/configuration.yaml" || printf '\n# MDM Smart (pagina Casa, riscaldamento, AI, aggiornamenti MDM)\nmdm:\n' >> "$C/configuration.yaml"
if ! grep -q 'include_dir_merge_named themes' "$C/configuration.yaml"; then
  if grep -q '^frontend:' "$C/configuration.yaml"; then
    echo "   ! C'è già 'frontend:' in configuration.yaml: aggiungi a mano sotto di lui la riga"
    echo "       themes: !include_dir_merge_named themes"
  else
    printf '\nfrontend:\n  themes: !include_dir_merge_named themes\n' >> "$C/configuration.yaml"
  fi
fi
echo "   ✓ configuration.yaml (copia della vecchia in configuration.yaml.prima-di-mdm)"

echo "5/6 Controllo la configurazione…"
if ! ha core check; then
  echo "✗ Configurazione non valida: rimetto quella di prima, niente è cambiato."
  cp "$C/configuration.yaml.prima-di-mdm" "$C/configuration.yaml"
  exit 1
fi

echo "6/6 Riavvio (2-5 minuti). Poi:"
echo "   - imposta la password del tecnico qui nel Terminale:"
echo "       ha authentication reset --username tecnico --password LA_TUA_PASSWORD"
echo "   - togli 'amministratore' all'utente del cliente (Impostazioni → Persone → Utenti)"
ha core restart
