"""MDM Smart: "AI tecnico" – intelligenza artificiale locale (sulla RAM del NUC).

- L'app "AI locale MDM" (Ollama) gira sul NUC, niente cloud.
- Al primo avvio scarica da sola il modello (predefinito qwen2.5:3b, ~2 GB).
- La pagina "AI tecnico" (solo amministratori) parla con il modello tramite
  /api/mdm/ai, che aggiunge le regole MDM e l'elenco dei dispositivi della casa.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os

from aiohttp import ClientTimeout, web  # noqa: F401

from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from . import guidata, nodered_ai

_LOGGER = logging.getLogger(__name__)
MODELLO = "qwen2.5:3b"
DOMINI = ("light", "switch", "climate", "cover", "sensor", "binary_sensor", "alarm_control_panel", "valve",
          "input_boolean", "input_number", "input_datetime", "person", "scene", "script", "automation", "lock", "fan", "humidifier")

REGOLE = """Sei l'assistente tecnico di MDM Smart, il sistema di domotica di Mirco (elettricista).
Rispondi sempre in italiano, in modo breve e pratico.
Regole dei nomi in tutte le case:
- "Sonda <Stanza>" = temperatura ambiente (es. Sonda Cucina)
- "TERMO <STANZA>" = temperatura sul termosifone (es. TERMO CUCINA)
- "Valvola <Zona>" = valvola di zona; "Clima <Stanza>" = condizionatore; "Finestra/Porta <Stanza>" = aperture
- Il riscaldamento è gestito dal flusso Node-RED "MDM Riscaldamento": non crearne un altro.
Quando ti chiedono un'automazione scrivi YAML valido per automations.yaml (alias, triggers, conditions, actions)
usando SOLO gli entity_id dell'elenco qui sotto. Se manca un dispositivo dillo.
Non dire mai di aver eseguito qualcosa: tu prepari, il tecnico controlla e incolla.

FORMATO OBBLIGATORIO dell'automazione (una sola, SENZA "automation:" in cima, SENZA "- " davanti ad alias,
chiavi al plurale "triggers", "conditions", "actions", ognuna UNA sola volta):
```yaml
alias: Luci esterne al tramonto
description: Accende al tramonto e spegne a mezzanotte
triggers:
  - trigger: sun
    event: sunset
    id: tramonto
  - trigger: time
    at: "00:00:00"
    id: mezzanotte
conditions: []
actions:
  - choose:
      - conditions:
          - condition: trigger
            id: tramonto
        sequence:
          - action: switch.turn_on
            target:
              entity_id: switch.luci_esterne
      - conditions:
          - condition: trigger
            id: mezzanotte
        sequence:
          - action: switch.turn_off
            target:
              entity_id: switch.luci_esterne
mode: single
```
Regole: le azioni si scrivono "action: dominio.servizio" e il dispositivo va in "target: entity_id:".
Per l'allarme: alarm_control_panel.alarm_arm_home / alarm_arm_away / alarm_arm_night / alarm_disarm.
Per gli orari: trigger "time" con "at"; condizione "time" con "after"/"before" nella STESSA condizione.
Impianti con caldaia e valvole senza ricircolo: la caldaia non deve mai restare accesa con tutte le valvole chiuse."""


def _modello(hass: HomeAssistant) -> str:
    casa = hass.states.get("sensor.mdm_casa")
    return (casa and casa.attributes.get("ai_modello")) or MODELLO


class Motore:
    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.url: str | None = None
        self.stato = "in attesa dell'app AI locale"
        self.percentuale: float | None = None

    async def trova(self) -> str | None:
        from . import Supervisor, con_supervisor

        if not con_supervisor():
            return None

        try:
            for app in (await Supervisor(self.hass).get("/addons")).get("addons", []):
                if str(app.get("slug", "")).endswith("_mdm_ai"):
                    info = await Supervisor(self.hass).get(f"/addons/{app['slug']}/info")
                    if info.get("state") == "started" and info.get("hostname"):
                        self.url = f"http://{info['hostname']}:11434"
                        return self.url
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("AI: %s", err)
        return None

    async def installa(self) -> None:
        """Installa e avvia l'app "AI locale MDM" se manca (anche sugli impianti già fatti)."""
        from . import Supervisor, con_supervisor

        if not con_supervisor():
            return

        sup = Supervisor(self.hass)
        repo = "https://github.com/Mdm-sudo/mdm-smart-os"
        try:
            repos = await sup.get("/store/repositories")
            elenco = repos if isinstance(repos, list) else repos.get("repositories", [])
            if not any(repo in str(r.get("source", r)) for r in elenco):
                await sup.post("/store/repositories", {"repository": repo}, timeout=300)
                await sup.post("/store/reload", {}, timeout=300)
            negozio = await sup.get("/store/addons")
            app = next((a for a in negozio.get("addons", []) if str(a.get("slug", "")).endswith("_mdm_ai")), None)
            if not app:
                self.stato = "app AI locale non trovata nel negozio"
                return
            if not app.get("installed"):
                self.stato = "installo l'app AI locale (circa 3 GB)"
                try:
                    await sup.post(f"/store/addons/{app['slug']}/install", {}, timeout=3600)
                except Exception as err:  # noqa: BLE001
                    if "already installed" not in str(err):  # installata a mano nel frattempo: va bene
                        raise
            info = await sup.get(f"/addons/{app['slug']}/info")
            if info.get("state") != "started":
                await sup.post(f"/addons/{app['slug']}/options", {"boot": "auto", "watchdog": True, "auto_update": False})
                await sup.post(f"/addons/{app['slug']}/start", {}, timeout=600)
        except Exception as err:  # noqa: BLE001
            self.stato = f"app AI locale: {err}"
            _LOGGER.warning("AI locale: %s", err)

    async def prepara(self) -> None:
        """Installa l'app se manca e scarica il modello (una volta sola)."""
        casa = self.hass.states.get("sensor.mdm_casa")
        if casa and casa.attributes.get("ai") is False:
            self.stato = "AI spenta in casa.yaml"
            return
        await asyncio.sleep(120)  # lascio partire prima tutto il resto
        await self.installa()
        for giro in range(120):
            if await self.trova():
                break
            if giro % 4 == 3:
                await self.installa()  # installata ma ferma: la riavvio
            await asyncio.sleep(30)
        else:
            self.stato = "app AI locale non avviata"
            return
        sess = async_get_clientsession(self.hass)
        modello = _modello(self.hass)
        try:
            async with sess.get(self.url + "/api/tags", timeout=ClientTimeout(total=20)) as r:
                nomi = [m.get("name") for m in (await r.json()).get("models", [])]
            if modello in nomi or modello + ":latest" in nomi:
                self.stato = "pronta"
                return
            self.stato = f"scarico il modello {modello}"
            async with sess.post(self.url + "/api/pull", json={"model": modello, "stream": True}, timeout=ClientTimeout(total=None)) as r:
                async for riga in r.content:
                    try:
                        d = json.loads(riga)
                    except ValueError:
                        continue
                    if d.get("total") and d.get("completed"):
                        self.percentuale = round(100 * d["completed"] / d["total"])
                    if d.get("status") == "success":
                        break
            self.stato, self.percentuale = "pronta", None
        except Exception as err:  # noqa: BLE001
            self.stato = f"errore nello scaricare il modello: {err}"


def _contesto(hass: HomeAssistant) -> str:
    righe = []
    for s in hass.states.async_all():
        if s.domain not in DOMINI or s.entity_id.startswith(("sensor.mdm_", "automation.mdm")):
            continue
        if s.state in ("unavailable", "unknown") and s.domain == "sensor":
            continue
        unita = s.attributes.get("unit_of_measurement", "")
        righe.append(f"{s.entity_id} | {s.name} | {s.state}{(' ' + unita) if unita else ''}")
        if len(righe) >= 250:
            break
    return "Dispositivi della casa (entity_id | nome | stato):\n" + "\n".join(righe)


CONTROLLO = """Rileggi con attenzione la richiesta del tecnico e la tua automazione.
Richiesta: {domanda}

Automazione:
```yaml
{yaml}
```
Controlla una per una: i trigger scattano davvero nel momento giusto? le condizioni sono giuste?
le azioni fanno esattamente quello che è stato chiesto, sugli entity_id giusti? manca qualcosa?
Se è tutto giusto rispondi solo: OK
Se c'è un problema spiegalo in una riga e scrivi la versione corretta in un blocco ```yaml."""

CORREGGI = """Il sistema ha controllato la tua automazione e ha trovato questi errori:
{errori}

Correggili. Usa SOLO entity_id e azioni che esistono nell'elenco dei dispositivi.
Rispondi solo con l'automazione corretta in un blocco ```yaml."""


def _estrai_yaml(testo: str) -> str | None:
    import re

    blocchi = re.findall(r"```(?:yaml|yml)?\s*\n(.*?)```", testo, re.S)
    for b in blocchi:
        if re.search(r"^\s*(triggers?|actions?|alias)\s*:", b, re.M):
            return b.strip()
    return None


async def _verifica(hass: HomeAssistant, testo_yaml: str) -> tuple[list[str], dict | None]:
    """Controlli veri del sistema: YAML valido, dispositivi esistenti, azioni esistenti, schema ufficiale."""
    import re

    import yaml as pyyaml

    errori: list[str] = []

    class SenzaDoppioni(pyyaml.SafeLoader):
        pass

    def _mappa(loader, nodo, deep=False):
        visti = set()
        for k, _ in nodo.value:
            chiave = loader.construct_object(k, deep=deep)
            if chiave in visti:
                raise pyyaml.YAMLError(f"la chiave '{chiave}' è scritta due volte: metti tutto in un'unica lista '{chiave}s'" if chiave in ("trigger", "action", "condition") else f"la chiave '{chiave}' è scritta due volte")
            visti.add(chiave)
        return loader.construct_mapping(nodo, deep=deep)

    SenzaDoppioni.add_constructor(pyyaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mappa)
    try:
        dati = pyyaml.load(testo_yaml, Loader=SenzaDoppioni)
    except Exception as err:  # noqa: BLE001
        return [f"YAML non valido: {err}"], None
    # normalizzo gli errori di forma più comuni dei modelli piccoli
    if isinstance(dati, dict) and set(dati) == {"automation"}:
        dati = dati["automation"]
    if isinstance(dati, list):
        if len(dati) > 1:
            errori.append("hai scritto più automazioni: scrivine UNA sola")
        dati = dati[0] if dati and isinstance(dati[0], dict) else None
    if isinstance(dati, dict):
        for vecchia, nuova in (("trigger", "triggers"), ("condition", "conditions"), ("action", "actions")):
            if vecchia in dati and nuova not in dati:
                dati[nuova] = dati.pop(vecchia)
    if not isinstance(dati, dict):
        return ["Il YAML non è un'automazione (serve un dizionario con alias, triggers, actions)"], None

    domini = {s.domain for s in hass.states.async_all()}
    testo = pyyaml.safe_dump(dati, allow_unicode=True)
    for dom, ogg in set(re.findall(r"\b([a-z_]+)\.([a-z0-9_]+)\b", testo)):
        eid = f"{dom}.{ogg}"
        if hass.services.has_service(dom, ogg):
            continue  # è un'azione (es. switch.turn_off), non un dispositivo
        if dom in domini and hass.states.get(eid) is None:
            errori.append(f"Il dispositivo {eid} non esiste in questa casa")

    def azioni(x):
        if isinstance(x, dict):
            for k in ("action", "service"):
                if isinstance(x.get(k), str) and "." in x[k] and "{{" not in x[k]:
                    yield x[k]
            for v in x.values():
                yield from azioni(v)
        elif isinstance(x, list):
            for v in x:
                yield from azioni(v)

    for a in set(azioni(dati.get("actions", dati.get("action", [])))):
        d, srv = a.split(".", 1)
        if not hass.services.has_service(d, srv):
            validi = ", ".join(f"{d}.{x}" for x in sorted(hass.services.async_services().get(d, {}))[:12])
            errori.append(f"L'azione {a} non esiste" + (f" (per {d} esistono: {validi}; il dispositivo va in target: entity_id:)" if validi else ""))

    try:
        from homeassistant.components.automation.config import async_validate_config_item

        await async_validate_config_item(hass, "mdm_ai", dict(dati))
    except Exception as err:  # noqa: BLE001
        errori.append(f"Schema dell'automazione non valido: {err}")
    return errori, dati


class Lavori:
    """Richieste all'AI che lavorano in sottofondo (anche a pagina chiusa)."""

    def __init__(self, hass: HomeAssistant, motore: Motore) -> None:
        from homeassistant.helpers.storage import Store

        self.hass, self.motore = hass, motore
        self.store = Store(hass, 1, "mdm_ai_lavori")
        self.elenco: list[dict] = []
        self.coda = asyncio.Lock()

    async def carica(self) -> None:
        self.elenco = (await self.store.async_load() or {}).get("lavori", [])
        for l in self.elenco:
            if l.get("stato") not in ("fatto", "errore"):
                l["stato"], l["passi"] = "errore", l.get("passi", []) + ["interrotto da un riavvio"]

    async def salva(self) -> None:
        self.elenco = self.elenco[-30:]
        await self.store.async_save({"lavori": self.elenco})

    async def chiedi(self, messaggi: list[dict], formato: dict | None = None) -> str:
        sess = async_get_clientsession(self.hass)
        corpo = {"model": _modello(self.hass), "messages": messaggi, "stream": False,
                 "options": {"num_ctx": 8192, "temperature": 0.1, "num_predict": 1500}}
        if formato:
            corpo["format"] = formato  # risposta obbligata a seguire lo schema (solo valori ammessi)
        async with sess.post(
            self.motore.url + "/api/chat",
            json=corpo,
            timeout=ClientTimeout(total=3 * 3600),
        ) as r:
            d = await r.json(content_type=None)
        return (d.get("message") or {}).get("content", "")

    def nuovo(self, domanda: str, storia: list[dict]) -> dict:
        import time
        import uuid

        lavoro = {"id": uuid.uuid4().hex[:10], "domanda": domanda, "storia": storia[-8:], "stato": "in coda",
                  "passi": [], "risposta": "", "yaml": None, "config": None, "nodered": None, "creata": None, "controlli": [], "creato": time.time()}
        self.elenco.append(lavoro)
        self.hass.async_create_background_task(self.esegui(lavoro), f"mdm_ai_{lavoro['id']}")
        return lavoro

    async def esegui(self, l: dict) -> None:
        async with self.coda:
            try:
                if not self.motore.url and not await self.motore.trova():
                    raise RuntimeError("l'app AI locale non è avviata")
                passo = lambda t: (l["passi"].append(t), self.hass.async_create_task(self.salva()))  # noqa: E731
                l["stato"] = "lavoro"
                base = [{"role": "system", "content": REGOLE + "\n\n" + _contesto(self.hass)}]
                for m in l["storia"]:
                    if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str):
                        base.append({"role": m["role"], "content": m["content"][:3000]})
                base.append({"role": "user", "content": l["domanda"]})
                if nodered_ai.chiede_nodered(l["domanda"]):
                    base[0]["content"] += "\n\n" + nodered_ai.REGOLE_NR
                    await self.esegui_nodered(l, base, passo)
                    return
                if guidata.e_automazione(l["domanda"]):
                    await self.esegui_guidata(l, base, passo)
                    return
                passo("penso alla risposta")
                risposta = await self.chiedi(base)
                testo_yaml = _estrai_yaml(risposta)
                if testo_yaml:
                    giri_controllo = 0
                    for giro in range(1, 9):
                        passo(f"controllo dell'automazione n.{giro}")
                        errori, dati = await _verifica(self.hass, testo_yaml)
                        if dati:
                            import yaml as pyyaml
                            testo_yaml = pyyaml.safe_dump(dati, allow_unicode=True, sort_keys=False)
                        if errori:
                            passo("trovati errori: " + "; ".join(errori)[:300])
                            nuova = await self.chiedi(base + [{"role": "assistant", "content": f"```yaml\n{testo_yaml}\n```"},
                                                            {"role": "user", "content": CORREGGI.format(errori="\n".join("- " + e for e in errori))}])
                            testo_yaml = _estrai_yaml(nuova) or testo_yaml
                            continue
                        # nessun errore tecnico: rilettura della logica (fino a 3 volte)
                        if giri_controllo >= 3:
                            break
                        giri_controllo += 1
                        passo("rileggo la logica rispetto alla richiesta")
                        verdetto = await self.chiedi(base + [{"role": "user", "content": CONTROLLO.format(domanda=l["domanda"], yaml=testo_yaml)}])
                        corretto = _estrai_yaml(verdetto)
                        if not corretto or verdetto.strip().upper().startswith("OK"):
                            break
                        passo("migliorata: " + verdetto.split("\n")[0][:200])
                        testo_yaml = corretto
                    errori, dati = await _verifica(self.hass, testo_yaml)
                    if dati and not errori:
                        import yaml as pyyaml
                        testo_yaml = pyyaml.safe_dump(dati, allow_unicode=True, sort_keys=False)
                    l["yaml"], l["config"] = testo_yaml, (dati if not errori else None)
                    l["controlli"] = (["YAML valido", "tutti i dispositivi esistono", "tutte le azioni esistono", "schema ufficiale delle automazioni OK", "logica riletta rispetto alla richiesta"]
                                      if not errori else ["⚠️ errori rimasti: " + "; ".join(errori)])
                    spiegazione = risposta.split("```")[0].strip()
                    risposta = (spiegazione + "\n\n" if spiegazione else "") + f"```yaml\n{testo_yaml}\n```"
                l["risposta"], l["stato"] = risposta, "fatto"
                passo("finito")
            except Exception as err:  # noqa: BLE001
                l["stato"], l["risposta"] = "errore", f"Errore: {err}"
            finally:
                await self.salva()

    async def esegui_guidata(self, l: dict, base: list[dict], passo) -> None:
        """Automazione compilata su modulo (solo dispositivi e azioni vere), controllata e creata spenta."""
        import json

        import yaml as pyyaml

        schema = guidata.schema(self.hass, l["domanda"])
        msgs = [dict(base[0], content=base[0]["content"] + "\n\n" + guidata.REGOLE_GUIDATA
                     + "\n\nDispositivi più adatti a questa richiesta:\n" + guidata.suggeriti(self.hass, l["domanda"]))] + base[1:]
        riscaldamento = nodered_ai._attuatori_riscaldamento(self.hass)
        auto, errori, desc, modulo, riletture = None, ["nessuna risposta"], "", {}, 0
        for giro in range(1, 9):
            passo(f"compilo l'automazione (tentativo {giro})")
            grezzo = await self.chiedi(msgs, formato=schema)
            try:
                modulo = json.loads(grezzo)
            except ValueError:
                errori = ["risposta non leggibile"]
                continue
            auto, errori, desc = guidata.costruisci(self.hass, modulo, riscaldamento)
            errori = errori + guidata.coerente(l["domanda"], modulo)
            if errori:
                auto = None
            if auto:
                errori, _ = await _verifica(self.hass, pyyaml.safe_dump(auto, allow_unicode=True, sort_keys=False))
            if errori:
                passo("da correggere: " + "; ".join(errori)[:300])
                msgs = msgs + [{"role": "assistant", "content": grezzo},
                               {"role": "user", "content": "Errori:\n" + "\n".join("- " + e for e in errori) + "\nRicompila il modulo corretto."}]
                auto = None
                continue
            passo("controllo: " + desc.replace("\n", " · ")[:300])
            if riletture >= 2:
                break
            riletture += 1
            verdetto = (await self.chiedi(base + [{"role": "user", "content": guidata.RILEGGI.format(domanda=l["domanda"], descrizione=desc)}])).strip()
            if verdetto.upper().startswith("OK"):
                break
            passo("correggo: " + verdetto.split("\n")[0][:200])
            msgs = msgs + [{"role": "assistant", "content": grezzo},
                           {"role": "user", "content": f"Va corretto: {verdetto[:500]}\nRicompila il modulo."}]
        testo_yaml = pyyaml.safe_dump(auto, allow_unicode=True, sort_keys=False) if auto else ""
        if auto:
            passo("creo l'automazione (spenta)")
            l["creata"] = await guidata.crea_spenta(self.hass, auto)
            l["yaml"], l["config"] = testo_yaml, None
            l["controlli"] = ["dispositivi scelti solo fra quelli che esistono", "azioni costruite dal sistema",
                              "schema ufficiale delle automazioni OK", "riletta rispetto alla richiesta",
                              "creata SPENTA: accendila tu quando vuoi"]
            l["risposta"] = (f"**{auto['alias']}**\n{modulo.get('spiegazione', '')}\n\n{desc}\n\n"
                             f"✔ Creata e lasciata **spenta**. Accendila da Automazioni quando vuoi.\n\n```yaml\n{testo_yaml}```")
        else:
            l["controlli"] = ["⚠️ non sono riuscito a farla giusta: " + "; ".join(errori)]
            l["risposta"] = "Non sono riuscito a preparare un'automazione corretta. Prova a scriverla più semplice, " \
                            "con i nomi dei dispositivi (es. «quando Porta Ingresso resta aperta 5 minuti, avvisami sul telefono»)." \
                            + (f"\n\nUltimo tentativo:\n{desc}" if desc else "")
        l["stato"] = "fatto"
        passo("finito")

    async def esegui_nodered(self, l: dict, base: list[dict], passo) -> None:
        """Logica per Node-RED: il modello scrive il codice, io costruisco e controllo il flusso."""
        passo("penso alla logica per Node-RED")
        risposta = await self.chiedi(base)
        codice = nodered_ai.estrai_js(risposta)
        if not codice:
            l["risposta"], l["stato"] = risposta, "fatto"
            passo("finito (nessun codice da controllare)")
            return
        giri_controllo = 0
        errori: list[str] = []
        for giro in range(1, 9):
            passo(f"controllo del codice n.{giro}")
            errori = nodered_ai.verifica(self.hass, codice)
            if errori:
                passo("trovati errori: " + "; ".join(errori)[:300])
                nuova = await self.chiedi(base + [{"role": "assistant", "content": f"```javascript\n{codice}\n```"},
                                                {"role": "user", "content": nodered_ai.CORREGGI_NR.format(errori="\n".join("- " + e for e in errori))}])
                codice = nodered_ai.estrai_js(nuova) or codice
                continue
            if giri_controllo >= 3:
                break
            giri_controllo += 1
            passo("rileggo la logica rispetto alla richiesta")
            verdetto = await self.chiedi(base + [{"role": "user", "content": nodered_ai.CONTROLLO_NR.format(domanda=l["domanda"], codice=codice)}])
            corretto = nodered_ai.estrai_js(verdetto)
            if not corretto or verdetto.strip().upper().startswith("OK"):
                break
            passo("migliorata: " + verdetto.split("\n")[0][:200])
            codice = corretto
        errori = nodered_ai.verifica(self.hass, codice)
        spiegazione = risposta.split("```")[0].strip()
        l["risposta"] = (spiegazione + "\n\n" if spiegazione else "") + f"```javascript\n{codice}\n```"
        if errori:
            l["controlli"] = ["⚠️ errori rimasti: " + "; ".join(errori)]
        else:
            nodi = nodered_ai.flusso(l["id"], l["domanda"], nodered_ai.titolo(l["domanda"]), codice)
            l["nodered"] = nodered_ai.json_flusso(nodi)
            l["controlli"] = ["sintassi JavaScript valida", "tutti i dispositivi esistono", "tutte le azioni esistono",
                              "non tocca caldaia e valvole del riscaldamento", "logica riletta rispetto alla richiesta",
                              "flusso Node-RED costruito dal sistema (nasce spento)"]
        l["stato"] = "fatto"
        passo("finito")


class VistaAI(HomeAssistantView):
    url = "/api/mdm/ai"
    name = "api:mdm:ai"
    requires_auth = True

    def __init__(self, motore: Motore, lavori: Lavori) -> None:
        self.motore, self.lavori = motore, lavori

    async def get(self, request: web.Request) -> web.Response:
        hass = request.app["hass"]
        if not request["hass_user"].is_admin:
            return self.json_message("Solo per il tecnico", 403)
        return self.json({
            "stato": self.motore.stato, "percentuale": self.motore.percentuale, "modello": _modello(hass),
            "lavori": [{k: v for k, v in l.items() if k != "storia"} for l in self.lavori.elenco[-20:]],
        })

    async def post(self, request: web.Request) -> web.Response:
        if not request["hass_user"].is_admin:
            return self.json_message("Solo per il tecnico", 403)
        dati = await request.json()
        domanda = str(dati.get("domanda") or "").strip()[:4000]
        if not domanda:
            return self.json_message("Domanda vuota", 400)
        lavoro = self.lavori.nuovo(domanda, dati.get("storia") or [])
        await self.lavori.salva()
        return self.json({"id": lavoro["id"]})


async def avvia(hass: HomeAssistant) -> None:
    motore = Motore(hass)
    lavori = Lavori(hass, motore)
    await lavori.carica()
    hass.http.register_view(VistaAI(motore, lavori))
    try:
        from homeassistant.components import panel_custom

        await panel_custom.async_register_panel(
            hass,
            webcomponent_name="mdm-ai-tecnico",
            frontend_url_path="ai-tecnico",
            sidebar_title="AI tecnico",
            sidebar_icon="mdi:robot-outline",
            module_url="/local/mdm/mdm-ai.js?v=4",
            require_admin=True,
            config={},
        )
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Pagina AI tecnico non registrata: %s", err)
    hass.async_create_background_task(motore.prepara(), "mdm_ai_prepara")
