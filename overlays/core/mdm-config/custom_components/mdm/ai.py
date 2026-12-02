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

from aiohttp import ClientTimeout, web

from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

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
        if "SUPERVISOR_TOKEN" not in os.environ:
            return None
        from . import Supervisor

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
        if "SUPERVISOR_TOKEN" not in os.environ:
            return
        from . import Supervisor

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
                self.stato = "installo l'app AI locale"
                await sup.post(f"/store/addons/{app['slug']}/install", {}, timeout=1800)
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
        for _ in range(60):
            if await self.trova():
                break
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


class VistaAI(HomeAssistantView):
    url = "/api/mdm/ai"
    name = "api:mdm:ai"
    requires_auth = True

    def __init__(self, motore: Motore) -> None:
        self.motore = motore

    async def get(self, request: web.Request) -> web.Response:
        hass = request.app["hass"]
        return self.json({"stato": self.motore.stato, "percentuale": self.motore.percentuale, "modello": _modello(hass)})

    async def post(self, request: web.Request) -> web.StreamResponse:
        hass: HomeAssistant = request.app["hass"]
        user = request["hass_user"]
        if not user.is_admin:
            return self.json_message("Solo per il tecnico", 403)
        if not self.motore.url and not await self.motore.trova():
            return self.json_message("L'app AI locale non è avviata", 503)
        dati = await request.json()
        messaggi = [{"role": "system", "content": REGOLE + "\n\n" + _contesto(hass)}]
        for m in (dati.get("messaggi") or [])[-12:]:
            if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str):
                messaggi.append({"role": m["role"], "content": m["content"][:4000]})
        risposta = web.StreamResponse(headers={"Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-cache"})
        await risposta.prepare(request)
        sess = async_get_clientsession(hass)
        try:
            async with sess.post(
                self.motore.url + "/api/chat",
                json={"model": _modello(hass), "messages": messaggi, "stream": True, "options": {"num_ctx": 8192, "temperature": 0.2}},
                timeout=ClientTimeout(total=600),
            ) as r:
                async for riga in r.content:
                    try:
                        d = json.loads(riga)
                    except ValueError:
                        continue
                    pezzo = (d.get("message") or {}).get("content")
                    if pezzo:
                        await risposta.write(pezzo.encode("utf8"))
                    if d.get("done"):
                        break
        except Exception as err:  # noqa: BLE001
            await risposta.write(f"\n[errore: {err}]".encode("utf8"))
        await risposta.write_eof()
        return risposta


async def avvia(hass: HomeAssistant) -> None:
    motore = Motore(hass)
    hass.http.register_view(VistaAI(motore))
    try:
        from homeassistant.components import panel_custom

        await panel_custom.async_register_panel(
            hass,
            webcomponent_name="mdm-ai-tecnico",
            frontend_url_path="ai-tecnico",
            sidebar_title="AI tecnico",
            sidebar_icon="mdi:robot-outline",
            module_url="/local/mdm/mdm-ai.js?v=1",
            require_admin=True,
            config={},
        )
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Pagina AI tecnico non registrata: %s", err)
    hass.async_create_background_task(motore.prepara(), "mdm_ai_prepara")
