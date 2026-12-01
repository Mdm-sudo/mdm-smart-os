"""Nomi e descrizioni delle app in italiano e senza il marchio originale."""
import os
import sys

import supervisor

p = os.path.join(os.path.dirname(supervisor.__file__), "store", "data.py")
s = open(p, encoding="utf8").read()
if "_mdm_marchio" in s:
    sys.exit(0)

aggancio = """                    continue

                # Pick the advisory"""
if aggancio not in s:
    print("marchio-app: punto di aggancio non trovato", file=sys.stderr)
    sys.exit(1)
s = s.replace(aggancio, """                    continue
                _mdm_marchio(app)

                # Pick the advisory""", 1)

funzione = '''

_MDM_APP = {
    "mosquitto": ("Mosquitto (MQTT)", "Centro messaggi per i dispositivi Zigbee e Wi-Fi"),
    "nodered": ("Node-RED", "Logiche avanzate: riscaldamento, scenari e automazioni del tecnico"),
    "zigbee2mqtt": ("Zigbee2MQTT", "Collega i dispositivi Zigbee senza la centralina del produttore"),
    "zigbee2mqtt_edge": ("Zigbee2MQTT (2° coordinatore)", "Secondo coordinatore Zigbee per case grandi"),
    "hamh": ("Alexa e Google", "Comandi vocali in locale con Alexa e Google Home (Matter)"),
    "home-assistant-matter-hub": ("Alexa e Google", "Comandi vocali in locale con Alexa e Google Home (Matter)"),
    "configurator": ("File editor", "Modifica i file di configurazione (solo tecnico)"),
    "cloudflared": ("Accesso remoto", "Collegamento sicuro da fuori casa e assistenza del tecnico (Cloudflare)"),
}


def _mdm_testo(t):
    if not isinstance(t, str):
        return t
    for a, b in (("Home-Assistant-", "MDM "), ("Home Assistant", "MDM Smart"), ("home assistant", "MDM Smart"), ("HomeAssistant", "MDM Smart")):
        t = t.replace(a, b)
    return t


def _mdm_marchio(app):
    """MDM Smart: nome e descrizione dell'app."""
    try:
        nuovo = _MDM_APP.get(str(app.get("slug", "")).lower())
        if nuovo:
            app["name"], app["description"] = nuovo
        else:
            app["name"] = _mdm_testo(app.get("name"))
            app["description"] = _mdm_testo(app.get("description"))
    except Exception:  # noqa: BLE001
        pass
'''
# subito dopo gli import (prima della prima funzione del modulo)
i = s.index("\ndef _read_app_translations")
s = s[:i] + funzione + s[i:]
open(p, "w", encoding="utf8").write(s)
print("marchio-app: nomi delle app MDM attivi")
