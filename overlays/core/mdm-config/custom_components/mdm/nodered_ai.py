"""MDM Smart: l'AI tecnico prepara anche flussi Node-RED.

Il modello scrive SOLO la logica (JavaScript semplice con funzioni già pronte);
il flusso Node-RED (nodi, collegamenti, server) lo costruisco io, così è sempre
importabile. Prima di consegnarlo controllo davvero:
- sintassi JavaScript (parser esprima, incluso nell'integrazione)
- che ogni dispositivo e ogni azione esista nella casa
- che non comandi caldaia/valvole/clima del riscaldamento MDM
- che faccia davvero qualcosa
"""
from __future__ import annotations

import difflib
import json
import re

from homeassistant.core import HomeAssistant

from . import esprima

PAROLE = re.compile(r"node[\s\-_]?red", re.I)

REGOLE_NR = """Ora il tecnico vuole la logica per NODE-RED, non un'automazione YAML.
Scrivi SOLO il codice JavaScript della logica, in UN blocco ```javascript.
Il codice gira ogni 2 secondi. Hai già pronte queste funzioni (NON riscriverle):
  stato("switch.x")            -> stato attuale ("on", "off", "23.5", ...)
  num("sensor.x")              -> numero (o null)
  attributo("climate.x", "temperature")
  acceso("light.x")            -> true se acceso/aperto/in casa
  daMinuti("binary_sensor.x")  -> da quanti minuti è in quello stato
  fraOrari("22:30", "06:30")   -> true se adesso è in quella fascia (anche a cavallo di mezzanotte)
  ora                          -> new Date() di adesso
  accendi("light.x")  spegni("light.x")   -> mandano il comando SOLO se serve
  servizio("climate.set_temperature", "climate.x", { temperature: 21 })
  avviso("testo")              -> notifica nell'app (al massimo una volta all'ora per lo stesso testo)
  unaVolta("chiave", condizione) -> true solo nel momento in cui la condizione diventa vera
  mem                          -> oggetto che resta salvato fra un giro e l'altro
Regole:
- usa SOLO gli entity_id dell'elenco dei dispositivi, scritti fra virgolette doppie
- JavaScript semplice: const, let, if, else, &&, ||. NON usare ?? e ?.
- niente require, niente global.set/flow.set, niente return
- non toccare caldaia, valvole e clima del riscaldamento: li gestisce già "MDM Riscaldamento"
Esempio (luce esterna dal tramonto a mezzanotte, solo se l'allarme è disinserito):
```javascript
const buio = stato("sun.sun") === "below_horizon" && ora.getHours() >= 12;
if (buio && stato("alarm_control_panel.allarme") === "disarmed") {
  accendi("light.luce_esterna");
} else {
  spegni("light.luce_esterna");
}
```
Prima del blocco spiega in 2-3 righe cosa fa."""

CORREGGI_NR = """Il sistema ha controllato il tuo codice Node-RED e ha trovato questi errori:
{errori}

Correggili. Usa SOLO entity_id e azioni che esistono e le funzioni già pronte.
Rispondi solo con il codice corretto in un blocco ```javascript."""

CONTROLLO_NR = """Rileggi con attenzione la richiesta del tecnico e il tuo codice (gira ogni 2 secondi).
Richiesta: {domanda}

```javascript
{codice}
```
Controlla una per una: scatta nel momento giusto? le condizioni sono giuste? accende/spegne esattamente
quello che è stato chiesto? se deve spegnere dopo un po', c'è la parte che spegne? manca qualcosa?
Se è tutto giusto rispondi solo: OK
Se c'è un problema spiegalo in una riga e scrivi la versione corretta in un blocco ```javascript."""

PRIMA = r"""// MDM Smart – creato dall'AI tecnico
// Richiesta: __DOMANDA__
const ha = global.get("homeassistant");
const S = (ha && ha.homeAssistant && ha.homeAssistant.states) || {};
if (!Object.keys(S).length) return null;
const ora = new Date();
const mem = context.get("mem") || {};
mem._avvisi = mem._avvisi || {};
const comandi = [];
const stato = (id) => (S[id] ? S[id].state : null);
const num = (id) => { const v = parseFloat(stato(id)); return isNaN(v) ? null : v; };
const attributo = (id, a) => (S[id] && S[id].attributes ? S[id].attributes[a] : undefined);
const acceso = (id) => ["on", "open", "home", "heat", "cool", "auto", "playing", "unlocked"].includes(stato(id));
const daMinuti = (id) => (S[id] ? (Date.now() - new Date(S[id].last_changed).getTime()) / 60000 : null);
const fraOrari = (da, a) => {
  const m = (t) => { const p = String(t).split(":").map(Number); return p[0] * 60 + (p[1] || 0); };
  const x = m(da), y = m(a), n = ora.getHours() * 60 + ora.getMinutes();
  return x <= y ? n >= x && n < y : n >= x || n < y;
};
mem._inviati = mem._inviati || {};
const servizio = (action, id, data) => {
  const c = id ? { action, target: { entity_id: id }, data: data || {} } : { action, data: data || {} };
  const firma = JSON.stringify(c);
  if (Date.now() - (mem._inviati[firma] || 0) < 60000) return; // stesso comando: al massimo una volta al minuto
  mem._inviati[firma] = Date.now();
  for (const k of Object.keys(mem._inviati)) if (Date.now() - mem._inviati[k] > 3600000) delete mem._inviati[k];
  comandi.push(c);
};
const accendi = (id) => { if (stato(id) !== null && !acceso(id)) servizio(id.split(".")[0] + (id.startsWith("cover.") ? ".open_cover" : id.startsWith("valve.") ? ".open_valve" : ".turn_on"), id); };
const spegni = (id) => { if (stato(id) !== null && acceso(id)) servizio(id.split(".")[0] + (id.startsWith("cover.") ? ".close_cover" : id.startsWith("valve.") ? ".close_valve" : ".turn_off"), id); };
const avviso = (testo) => {
  if (Date.now() - (mem._avvisi[testo] || 0) < 3600000) return;
  mem._avvisi[testo] = Date.now();
  comandi.push({ action: "persistent_notification.create", data: { title: "MDM Smart", message: String(testo) } });
};
const unaVolta = (chiave, condizione) => { const prima = mem["_u_" + chiave]; mem["_u_" + chiave] = !!condizione; return !!condizione && !prima; };
(function () {
"""
DOPO = r"""
})();
context.set("mem", mem);
node.status({ fill: comandi.length ? "blue" : "green", shape: "dot", text: ora.toLocaleTimeString("it-IT") + (comandi.length ? " · " + comandi.length + " comandi" : " · tutto a posto") });
return [comandi.map((c) => ({ payload: c }))];
"""


def chiede_nodered(domanda: str) -> bool:
    return bool(PAROLE.search(domanda))


def estrai_js(testo: str) -> str | None:
    for b in re.findall(r"```(?:javascript|js)?\s*\n(.*?)```", testo, re.S):
        if re.search(r"\b(accendi|spegni|servizio|avviso|stato|num)\(", b):
            return b.strip()
    return None


def _attuatori_riscaldamento(hass: HomeAssistant) -> set[str]:
    usati: set[str] = set()
    for s in hass.states.async_all("sensor"):
        if not s.entity_id.startswith("sensor.riscaldamento_"):
            continue
        for chiave in ("valvole", "clima", "caldaia", "aiuto_aria"):
            v = s.attributes.get(chiave)
            usati.update([v] if isinstance(v, str) else (v or []))
    return {u for u in usati if isinstance(u, str) and "." in u}


def verifica(hass: HomeAssistant, codice: str) -> list[str]:
    errori: list[str] = []
    if "??" in codice or "?." in codice:
        errori.append("non usare ?? e ?. (scrivi con if e ||)")
    for vietato, msg in (("require(", "require"), ("global.set", "global.set"), ("flow.set", "flow.set"), ("process.", "process")):
        if vietato in codice:
            errori.append(f"non usare {msg}")
    if not errori:
        try:
            esprima.parseScript("(function(){\n" + PRIMA.replace("__DOMANDA__", "") + codice + DOPO + "\n})")
        except Exception as err:  # noqa: BLE001
            riga = re.search(r"Line (\d+)", str(err))
            spost = PRIMA.count("\n") + 1
            n = int(riga.group(1)) - spost if riga else None
            errori.append(f"errore di sintassi JavaScript{f' alla riga {n} del tuo codice' if n and n > 0 else ''}: {str(err).split(':', 1)[-1].strip()}")

    servizi = hass.services.async_services()
    tutti = [s.entity_id for s in hass.states.async_all()]
    riscaldamento = _attuatori_riscaldamento(hass)
    azioni = set(re.findall(r"servizio\(\s*[\"'`]([a-z_]+\.[a-z0-9_]+)[\"'`]", codice))
    for a in sorted(azioni):
        dominio, srv = a.split(".", 1)
        if not hass.services.has_service(dominio, srv):
            validi = ", ".join(f"{dominio}.{x}" for x in sorted(servizi.get(dominio, {}))[:12])
            errori.append(f"l'azione {a} non esiste" + (f" (per {dominio} esistono: {validi})" if validi else ""))
    for testo in sorted(set(re.findall(r"[\"'`]([a-z_]+\.[a-z0-9_]+)[\"'`]", codice)) - azioni):
        dominio = testo.split(".", 1)[0]
        if dominio not in servizi and not any(t.startswith(dominio + ".") for t in tutti):
            continue  # non è un entity_id (es. un testo qualsiasi)
        if hass.states.get(testo) is None:
            simili = difflib.get_close_matches(testo, tutti, n=3, cutoff=0.6)
            errori.append(f"il dispositivo {testo} non esiste" + (f" (forse intendi: {', '.join(simili)})" if simili else ""))
        elif testo in riscaldamento and re.search(r"(accendi|spegni|servizio)\([^)]*[\"'`]" + re.escape(testo), codice):
            errori.append(f"{testo} è gestito dal riscaldamento MDM: non comandarlo")
    if not re.search(r"\b(accendi|spegni|servizio|avviso)\(", codice):
        errori.append("il codice non fa nulla: usa accendi/spegni/servizio/avviso")
    return errori


def flusso(id_lavoro: str, domanda: str, titolo: str, codice: str) -> list[dict]:
    p = f"ai_{id_lavoro}_"
    testa = PRIMA.replace("__DOMANDA__", domanda.replace("\n", " ")[:200])
    return [
        {"id": p + "tab", "type": "tab", "label": f"AI: {titolo}"[:60], "disabled": True,
         "info": f"Creato dall'AI tecnico MDM.\nRichiesta: {domanda}\n\nNasce SPENTO: controllalo e poi attivalo (doppio clic sulla scheda → Abilitato)."},
        {"id": p + "tick", "type": "inject", "z": p + "tab", "name": "ogni 2 secondi", "props": [], "repeat": "2",
         "crontab": "", "once": True, "onceDelay": "20", "topic": "", "x": 140, "y": 80, "wires": [[p + "logica"]]},
        {"id": p + "logica", "type": "function", "z": p + "tab", "name": "🤖 " + titolo[:40], "func": testa + codice + DOPO,
         "outputs": 1, "timeout": 0, "noerr": 0, "initialize": "", "finalize": "", "libs": [], "x": 360, "y": 80, "wires": [[p + "esegui"]]},
        {"id": p + "esegui", "type": "api-call-service", "z": p + "tab", "name": "esegui comando", "server": "mdm_srv_risc", "version": 7,
         "debugenabled": False, "action": "", "floorId": [], "areaId": [], "deviceId": [], "entityId": [], "labelId": [], "data": "",
         "dataType": "jsonata", "mergeContext": "", "mustacheAltTags": False, "outputProperties": [], "queue": "none",
         "blockInputOverrides": False, "domain": "", "service": "", "x": 600, "y": 80, "wires": [[]]},
    ]


def titolo(domanda: str) -> str:
    t = PAROLE.sub("", domanda)
    t = re.sub(r"^\W*(crea(mi)?|fa(mmi)?|fai|prepara(mi)?|scrivi(mi)?)\b", "", t.strip(), flags=re.I)
    t = re.sub(r"^\W*(un|una|il|lo|la)?\s*(flusso|flow|automazione|logica)?\s*(in|con|per|su)?\s*", "", t.strip(), flags=re.I)
    t = t.strip(" :.,-")
    return (t[:1].upper() + t[1:])[:50] or "nuova logica"


def json_flusso(nodi: list[dict]) -> str:
    return json.dumps(nodi, ensure_ascii=False)
