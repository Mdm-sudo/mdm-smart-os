"""MDM Smart: configurazione automatica al primo avvio.

- tema scuro MDM come predefinito
- app installate e avviate: Mosquitto, Node-RED, Zigbee2MQTT, Cloudflared,
  Matter Hub (Alexa e Google in locale)
- coordinatore Zigbee trovato da solo; secondo coordinatore con un servizio
- "Le mie automazioni" del cliente (Scheduler) attivato
"""
from __future__ import annotations

import asyncio
import logging
import os
import secrets
from typing import Any

import aiohttp

from homeassistant.components import persistent_notification
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant, ServiceCall, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType

_LOGGER = logging.getLogger(__name__)
DOMAIN = "mdm"
NOTIFICA = "mdm_configurazione"

REPOSITORY = [
    "https://github.com/hassio-addons/repository",
    "https://github.com/zigbee2mqtt/hassio-zigbee2mqtt",
    "https://github.com/brenner-tobias/ha-addons",
    "https://github.com/RiDDiX/home-assistant-addons",  # Matter Hub mantenuto (quello di t0bst4r è abbandonato)
]

# (fine dello slug, nome mostrato, avviare subito)
APP = [
    ("core_mosquitto", "Mosquitto (MQTT)", True),
    ("_nodered", "Node-RED", True),
    ("core_configurator", "File editor", True),
    ("_zigbee2mqtt", "Zigbee2MQTT", None),  # parte solo se trova il coordinatore
    ("_hamh", "Alexa e Google (Matter Hub)", True),
    ("_cloudflared", "Accesso remoto (Cloudflared)", False),  # serve il token
]

COORDINATORI = ("sonoff", "slzb", "skyconnect", "zbt", "conbee", "zigstar", "cc2652", "cc1352", "ember", "zigbee", "itead", "dresden")


def con_supervisor() -> bool:
    """True se giriamo sul sistema completo (NUC con Supervisor)."""
    return bool(os.environ.get("SUPERVISOR"))


class Supervisor:
    """Chiamate al Supervisor passando dal canale ufficiale di Home Assistant
    (socket interno). Il vecchio accesso con SUPERVISOR_TOKEN è deprecato e
    smette di funzionare con la versione 2027.6: resta solo come riserva."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._s = async_get_clientsession(hass)
        self._url = f"http://{os.environ.get('SUPERVISOR', 'supervisor')}"
        self._h = {"Authorization": f"Bearer {os.environ.get('SUPERVISOR_TOKEN', '')}"}

    def _ufficiale(self):
        try:
            from homeassistant.components.hassio.handler import get_supervisor_passthrough_client

            return get_supervisor_passthrough_client(self._hass)
        except Exception:  # noqa: BLE001
            return None

    async def _chiama(self, metodo: str, path: str, data: dict | None, timeout: int) -> Any:
        cliente = self._ufficiale()
        if cliente is not None:
            try:
                d = await cliente.send_command(path, method=metodo, payload=(data or {}) if metodo == "post" else None,
                                               timeout=timeout, source="mdm")
            except Exception as err:  # noqa: BLE001
                raise RuntimeError(f"{metodo.upper()} {path}: {err}") from err
        else:
            async with self._s.request(metodo, self._url + path, headers=self._h, json=(data or {}) if metodo == "post" else None,
                                       timeout=aiohttp.ClientTimeout(total=timeout)) as r:
                d = await r.json(content_type=None)
        if not isinstance(d, dict) or d.get("result") != "ok":
            raise RuntimeError(f"{metodo.upper()} {path}: {d.get('message') if isinstance(d, dict) else d}")
        return d.get("data")

    async def get(self, path: str) -> Any:
        return await self._chiama("get", path, None, 120)

    async def post(self, path: str, data: dict | None = None, timeout: int = 120) -> Any:
        return await self._chiama("post", path, data, timeout)


MODULI = ["/local/mdm/kiosk-mode.js?v=1", "/local/mdm/scheduler-card.js?v=1", "/local/mdm/mdm-preparazione.js?v=1", "/local/mdm/mdm-casa.js?v=15", "/local/mdm/mdm-programmi.js?v=1"]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    store: Store = Store(hass, 1, "mdm_setup")

    # Account del tecnico: creato dal sistema, password solo dalla tastiera del NUC
    from . import tecnico
    try:
        await tecnico.prepara(hass)
    except Exception:  # noqa: BLE001
        _LOGGER.exception("Account tecnico")
    tecnico.sorveglia(hass)

    # Impostazioni della pagina Casa scritte dal tecnico in /config/mdm/casa.yaml
    from . import casa
    await casa.avvia(hass)

    # Nomi e logo MDM anche sugli aggiornamenti di sistema (niente "Home Assistant Core")
    from . import marchio
    try:
        await marchio.avvia(hass)
    except Exception:  # noqa: BLE001
        _LOGGER.exception("Marchio aggiornamenti")

    # NUC del tecnico: riceve gli avvisi degli impianti (casa.yaml: centrale: true)
    async def _centrale(_e=None) -> None:
        from . import centrale
        try:
            await centrale.avvia(hass)
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Centrale avvisi")

    if hass.state is CoreState.running:
        hass.async_create_task(_centrale())
    else:
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, _centrale)

    # Controllo automatico del sistema ogni mattina (riepilogo al tecnico solo se c'è qualcosa)
    from . import controllo
    try:
        controllo.avvia(hass)
    except Exception:  # noqa: BLE001
        _LOGGER.exception("Controllo sistema")

    # Avviso porte/finestre aperte troppo a lungo (minuti in casa.yaml)
    from . import aperture
    try:
        await aperture.avvia(hass)
    except Exception:  # noqa: BLE001
        _LOGGER.exception("Avviso aperture")

    # I valori del riscaldamento scelti (orari, temperature) restano uguali dopo ogni riavvio
    from . import ricorda
    try:
        await ricorda.avvia(hass)
    except Exception:  # noqa: BLE001
        _LOGGER.exception("Ricorda valori riscaldamento")

    # Le parti MDM si aggiornano da sole dal canale MDM (subito dopo l'accensione e di notte)
    from . import aggiornamento
    aggiornamento.avvia(hass)

    # Consumi di energia (kWh, oggi, mese, costo) dal sensore di potenza del contatore
    from homeassistant.helpers.discovery import async_load_platform
    hass.async_create_task(async_load_platform(hass, "sensor", DOMAIN, {}, config))

    # AI tecnico: intelligenza artificiale locale sulla RAM del NUC
    from . import ai
    await ai.avvia(hass)

    # Grafica MDM caricata sempre, anche nelle case installate prima
    from homeassistant.components.frontend import add_extra_js_url
    for url in MODULI:
        add_extra_js_url(hass, url)

    async def avvia(_event=None) -> None:
        hass.async_create_background_task(_configura(hass, store), "mdm_configurazione")

    if hass.state is CoreState.running:
        await avvia()
    else:
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, avvia)

    async def servizio_coordinatore(call: ServiceCall) -> None:
        await _secondo_coordinatore(hass, call.data.get("porta"), call.data.get("tipo"))

    async def servizio_riconfigura(call: ServiceCall) -> None:
        await store.async_save({})
        await _configura(hass, store)

    # Aggiornamento automatico ogni notte alle 3:30 (sistema, motore e app)
    from homeassistant.helpers.event import async_track_time_change

    async def notte(_now) -> None:
        hass.async_create_background_task(_aggiorna_di_notte(hass), "mdm_aggiornamento")

    async_track_time_change(hass, notte, hour=3, minute=30, second=0)

    hass.services.async_register(DOMAIN, "aggiungi_coordinatore_zigbee", servizio_coordinatore)
    hass.services.async_register(DOMAIN, "riconfigura", servizio_riconfigura)
    return True


def _avvisa(hass: HomeAssistant, testo: str) -> None:
    """Avviso solo per problemi (visibile al tecnico)."""
    persistent_notification.async_create(hass, testo, title="MDM Smart", notification_id=NOTIFICA)


def _avanzamento(hass: HomeAssistant, perc: int, passo: str, fatto: bool = False) -> None:
    """Stato letto dalla schermata di caricamento MDM."""
    hass.states.async_set(
        "sensor.mdm_preparazione", perc,
        {"passo": passo, "fatto": fatto, "unit_of_measurement": "%", "friendly_name": "Preparazione MDM", "icon": "mdi:progress-wrench"},
    )


async def _configura(hass: HomeAssistant, store: Store) -> None:
    stato: dict = await store.async_load() or {}

    # Dopo il primo avvio la rete è salvata dal sistema: tolgo la vecchia riga (e l'avviso)
    try:
        await _pulisci_http(hass)
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("Pulizia http: %s", err)

    # Pagina iniziale "Casa" per tutti, niente "Panoramica" standard
    try:
        await _pagina_casa(hass)
        await _imposta_pagine(hass)
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Pagine MDM non impostate: %s", err)

    # Tema scuro MDM per tutti (anche se la configurazione è già fatta)
    try:
        # Sempre scuro: MDM sia come tema chiaro sia come tema scuro
        await hass.services.async_call("frontend", "set_theme", {"name": "MDM"}, blocking=True)
        await hass.services.async_call("frontend", "set_theme", {"name": "MDM", "mode": "dark"}, blocking=True)
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Tema MDM non impostato: %s", err)

    await _attiva_automazioni_cliente(hass)

    # Accesso remoto: appena il tecnico l'ha configurato parte da solo a ogni accensione
    if con_supervisor():
        try:
            await _accesso_remoto_sempre_attivo(Supervisor(hass))
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Accesso remoto: %s", err)

    if stato.get("fatto"):
        _avanzamento(hass, 100, "Pronto", True)
        return
    if not con_supervisor():
        _LOGGER.warning("Supervisor non disponibile: installazione app saltata")
        _avanzamento(hass, 100, "Pronto", True)
        return

    sup = Supervisor(hass)
    _avanzamento(hass, 5, "Preparo l'archivio delle app")
    esiti: list[str] = []
    problemi: list[str] = []

    for repo in REPOSITORY:
        try:
            await sup.post("/store/repositories", {"repository": repo})
        except RuntimeError as err:
            _LOGGER.debug("Repository %s: %s", repo, err)
    try:
        await sup.post("/store/reload", timeout=300)
    except RuntimeError as err:
        _LOGGER.warning("Aggiornamento store: %s", err)

    negozio = await sup.get("/store")
    disponibili = [a["slug"] for a in negozio.get("addons", [])]

    for i, (fine, nome, avvia) in enumerate(APP):
        _avanzamento(hass, 15 + i * 80 // len(APP), f"Installo {nome}")
        slug = next((s for s in disponibili if s == fine or s.endswith(fine)), None)
        if not slug:
            problemi.append(f"✗ {nome}: non trovata")
            continue
        try:
            info = await sup.get(f"/addons/{slug}/info")
            gia_presente = bool(info.get("version"))
            if gia_presente and fine not in ("_nodered",):
                # impianto già esistente (es. passato da Home Assistant a MDM): l'app è già
                # configurata e funzionante, non tocco niente se non gli aggiornamenti automatici
                await sup.post(f"/addons/{slug}/options", {"auto_update": False})
                esiti.append(f"✓ {nome} (già presente, lasciata com'era)")
                continue
            if not gia_presente:
                await sup.post(f"/store/addons/{slug}/install", timeout=1800)
                info = await sup.get(f"/addons/{slug}/info")
            opzioni = dict(info.get("options") or {})
            parti = avvia if not gia_presente else (info.get("boot") == "auto")

            if fine == "_nodered":
                opzioni.setdefault("credential_secret", secrets.token_hex(16))
                if not opzioni.get("credential_secret"):
                    opzioni["credential_secret"] = secrets.token_hex(16)
                if not gia_presente:
                    opzioni["ssl"] = False
                # Flusso del riscaldamento MDM già dentro (solo se Node-RED è ancora vuoto)
                comando = ('[ -s /config/flows.json ] || curl -fsSL --retry 5 '
                           'https://mdm-sudo.github.io/mdm-smart-os/nodered/MDM-Riscaldamento-base.json -o /config/flows.json || true')
                iniziali = [c for c in (opzioni.get("init_commands") or []) if "MDM-Riscaldamento" not in c]
                opzioni["init_commands"] = iniziali + [comando]
            if fine == "_zigbee2mqtt":
                porte = await _porte_zigbee(sup)
                if porte:
                    opzioni["serial"] = {**(opzioni.get("serial") or {}), "port": porte[0]}
                    parti = True
                else:
                    parti = False

            await sup.post(f"/addons/{slug}/options", {"options": opzioni, "boot": "auto" if parti else "manual", "watchdog": True, "auto_update": False})
            if parti and info.get("state") != "started":
                await sup.post(f"/addons/{slug}/start", timeout=600)
            esiti.append(f"✓ {nome}")
        except Exception as err:  # noqa: BLE001
            _LOGGER.exception("App %s", nome)
            problemi.append(f"✗ {nome}: {err}")

    await store.async_save({"fatto": True})
    _avanzamento(hass, 100, "Pronto", True)
    _LOGGER.info("Configurazione MDM completata: %s", ", ".join(esiti))
    if problemi:
        _avvisa(hass, "Configurazione MDM: alcune app non si sono installate.\n\n" + "\n".join(problemi))


async def _porte_zigbee(sup: Supervisor) -> list[str]:
    try:
        hw = await sup.get("/hardware/info")
    except RuntimeError:
        return []
    porte = []
    for dev in hw.get("devices", []):
        by_id = dev.get("by_id") or ""
        if dev.get("subsystem") == "tty" and by_id and any(k in by_id.lower() for k in COORDINATORI):
            porte.append(by_id)
    return sorted(porte)


async def _secondo_coordinatore(hass: HomeAssistant, porta: str | None, tipo: str | None) -> None:
    """Seconda rete Zigbee: una seconda istanza di Zigbee2MQTT (versione Edge)."""
    sup = Supervisor(hass)
    negozio = await sup.get("/store")
    slug = next((a["slug"] for a in negozio.get("addons", []) if a["slug"].endswith("_zigbee2mqtt_edge")), None)
    if not slug:
        _avvisa(hass, "Secondo coordinatore: app Zigbee2MQTT Edge non trovata.")
        return
    if not porta:
        porte = await _porte_zigbee(sup)
        porta = porte[1] if len(porte) > 1 else None
    if not porta:
        _avvisa(hass, "Secondo coordinatore: non trovo una seconda chiavetta Zigbee collegata.")
        return
    info = await sup.get(f"/addons/{slug}/info")
    if not info.get("version"):
        await sup.post(f"/store/addons/{slug}/install", timeout=1800)
        info = await sup.get(f"/addons/{slug}/info")
    opzioni = dict(info.get("options") or {})
    opzioni["data_path"] = "/config/zigbee2mqtt2"
    opzioni["mqtt"] = {**(opzioni.get("mqtt") or {}), "base_topic": "zigbee2mqtt2"}
    opzioni["serial"] = {"port": porta, **({"adapter": tipo} if tipo else {})}
    await sup.post(f"/addons/{slug}/options", {"options": opzioni, "boot": "auto", "watchdog": True})
    await sup.post(f"/addons/{slug}/start", timeout=600)
    _avvisa(hass, f"Seconda rete Zigbee attiva sulla chiavetta {porta}.")


async def _attiva_automazioni_cliente(hass: HomeAssistant) -> None:
    """Attiva lo Scheduler, usato dalla pagina 'Le mie automazioni' del cliente."""
    if hass.config_entries.async_entries("scheduler"):
        return
    try:
        res = await hass.config_entries.flow.async_init("scheduler", context={"source": "user"})
        if res.get("type") == "form":
            await hass.config_entries.flow.async_configure(res["flow_id"], {})
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Automazioni cliente non attivate: %s", err)


# Pagine del menu: (titolo, icona, solo tecnico, visibile nel menu)
PAGINE: dict[str, dict[str, Any]] = {
    "lovelace": {"title": "Casa", "icon": "mdi:home-variant", "show_in_sidebar": True},
    "home": {"show_in_sidebar": False, "require_admin": True},
    "map": {"require_admin": True},
    "energy": {"require_admin": True},
    "logbook": {"require_admin": True},
    "history": {"require_admin": True},
    "media-browser": {"require_admin": True},
    "todo": {"require_admin": True},
}


async def _imposta_pagine(hass: HomeAssistant) -> None:
    """La pagina MDM "Casa" è la pagina iniziale di tutti gli utenti."""
    from homeassistant.components.frontend import (
        DATA_PANELS,
        DATA_PANELS_CONFIG,
        DATA_PANELS_STORE,
    )
    from homeassistant.components.frontend.storage import async_system_store
    from homeassistant.const import EVENT_PANELS_UPDATED

    pannelli = hass.data.get(DATA_PANELS, {})
    config = hass.data[DATA_PANELS_CONFIG]
    cambiato = False
    for url, voluto in PAGINE.items():
        if url not in pannelli:
            continue
        attuale = dict(config.get(url, {}))
        nuovo = {**attuale, **voluto}
        if nuovo != attuale:
            config[url] = nuovo
            cambiato = True
    if cambiato:
        hass.data[DATA_PANELS_STORE].async_delay_save(lambda: hass.data[DATA_PANELS_CONFIG], 1)
        hass.bus.async_fire(EVENT_PANELS_UPDATED)

    sistema = await async_system_store(hass)

    @callback
    def _controlla() -> None:
        # la creazione del primo utente riscrive questi dati: rimetto "Casa"
        core = dict(sistema.data.get("core") or {})
        if core.get("default_panel") != "lovelace":
            core["default_panel"] = "lovelace"
            hass.async_create_task(sistema.async_set_item("core", core))

    _controlla()
    if not hass.data.get("mdm_pagina_iniziale"):
        hass.data["mdm_pagina_iniziale"] = True
        sistema.async_subscribe("core", _controlla)


async def _pagina_casa(hass: HomeAssistant) -> None:
    """Porta una sola volta la dashboard principale alla pagina Casa MDM."""
    from homeassistant.components.lovelace.const import LOVELACE_DATA

    fatto: Store = Store(hass, 1, "mdm_pagina_casa")
    if (await fatto.async_load() or {}).get("versione", 0) >= 1:
        return
    dash = hass.data[LOVELACE_DATA].dashboards.get(None)
    if dash is None:
        return
    try:
        vecchia = await dash.async_load(False)
    except Exception:  # noqa: BLE001  (nessuna configurazione salvata)
        vecchia = None
    if not (isinstance(vecchia, dict) and vecchia.get("strategy", {}).get("type") == "custom:mdm-casa"):
        await dash.async_save({"strategy": {"type": "custom:mdm-casa", "sottotitolo": "Benvenuto nel tuo MDM Impianti smart", "sfondo": "auto"}})
    await fatto.async_save({"versione": 1, "precedente": vecchia})


async def _aggiorna_di_notte(hass: HomeAssistant) -> None:
    """Aggiornamenti PRUDENTI: si installa solo una versione uscita da almeno N giorni.

    Le versioni nuove a volte hanno errori che vengono corretti nei giorni dopo.
    Ogni versione vista viene messa "in quarantena": si installa solo quando
    è disponibile da almeno `attesa_aggiornamenti_giorni` (casa.yaml, predefinito 10).
    Prima di aggiornare il motore viene fatto un backup; se il motore nuovo non parte,
    il sistema torna da solo alla versione di prima.
    """
    if not con_supervisor():
        return
    import time

    casa = hass.states.get("sensor.mdm_casa")
    attesa = 10
    try:
        if casa and casa.attributes.get("attesa_aggiornamenti_giorni") is not None:
            attesa = max(0, int(casa.attributes["attesa_aggiornamenti_giorni"]))
    except (TypeError, ValueError):
        pass
    soglia = attesa * 86400
    ora = time.time()

    archivio: Store = Store(hass, 1, "mdm_versioni_viste")
    viste: dict = await archivio.async_load() or {}

    def vista(parte: str, versione: str | None) -> float:
        if not versione:
            return ora
        viste.setdefault(parte, {})
        viste[parte].setdefault(versione, ora)
        return viste[parte][versione]

    def matura(parte: str, versione: str | None) -> bool:
        return bool(versione) and ora - vista(parte, versione) >= soglia

    def migliore(parte: str, attuale: str | None) -> str | None:
        """La versione più nuova (diversa da quella installata) già in prova da abbastanza giorni."""
        from awesomeversion import AwesomeVersion

        pronte = [v for v, q in (viste.get(parte) or {}).items() if ora - q >= soglia and v != attuale]
        try:
            pronte = [v for v in pronte if not attuale or AwesomeVersion(v) > AwesomeVersion(attuale)]
            return max(pronte, key=AwesomeVersion) if pronte else None
        except Exception:  # noqa: BLE001
            return None

    sup = Supervisor(hass)
    try:
        # App: motore congelato, non si aggiornano più da sole (le aggiorna il tecnico, a mano)
        # Sistema operativo
        sistema = await sup.get("/os/info")
        vista("os", sistema.get("version_latest"))
        scelta = migliore("os", sistema.get("version"))
        if scelta:
            _LOGGER.info("Aggiorno MDM Smart OS a %s (provata da %s giorni)", scelta, attesa)
            await archivio.async_save(viste)
            await sup.post("/os/update", {"version": scelta}, timeout=3600)  # riavvia da solo
            return
        # Motore
        motore = await sup.get("/core/info")
        vista("core", motore.get("version_latest"))
        scelta = migliore("core", motore.get("version"))
        if scelta:
            _LOGGER.info("Aggiorno MDM Smart a %s (provata da %s giorni)", scelta, attesa)
            await archivio.async_save(viste)
            await sup.post("/core/update", {"version": scelta, "backup": True}, timeout=3600)
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Aggiornamento notturno MDM: %s", err)
    await archivio.async_save(viste)


async def _pulisci_http(hass: HomeAssistant) -> None:
    """Rete: accesso da Cloudflare sempre permesso, vecchia riga yaml tolta."""
    from homeassistant.components.http.config import DATA_STORE
    from homeassistant.helpers import issue_registry as ir

    store = hass.data.get(DATA_STORE)
    if store is None or not store.yaml_migration_done:
        return

    # Il sistema mette le impostazioni importate "in prova" e le annulla se nessuno
    # le conferma: le confermo io, altrimenti da Cloudflare esce "400: Bad Request".
    proxy = ["127.0.0.1/32", "::1/128", "172.30.33.0/24"]

    def _ok(conf) -> bool:
        return bool(conf) and conf.get("use_x_forwarded_for") and all(p in (conf.get("trusted_proxies") or []) for p in proxy)

    riavvia = False
    pendente = store.pending
    if pendente and pendente.get("error") is None and _ok(pendente):
        await store.async_promote_pending()
        _LOGGER.info("Impostazioni di rete MDM confermate")
    elif not _ok(store.stable):
        nuova = {k: v for k, v in dict(store.stable).items() if k not in ("created_at", "error", "error_message")}
        nuova["use_x_forwarded_for"] = True
        nuova["trusted_proxies"] = sorted(set((nuova.get("trusted_proxies") or []) + proxy))
        await store.async_set_pending(nuova)
        await store.async_promote_pending()
        riavvia = True
        _LOGGER.warning("Impostazioni di rete MDM ripristinate: riavvio per applicarle")

    percorso = hass.config.path("configuration.yaml")

    def _togli() -> bool:
        with open(percorso, encoding="utf8") as f:
            righe = f.readlines()
        nuove = [r for r in righe if not r.startswith("http: !include mdm/http.yaml")]
        if nuove == righe:
            return False
        with open(percorso, "w", encoding="utf8") as f:
            f.writelines(nuove)
        return True

    if await hass.async_add_executor_job(_togli):
        _LOGGER.info("Configurazione rete MDM già salvata: riga http tolta")
    ir.async_delete_issue(hass, "http", "yaml_still_present_after_migration")
    if riavvia:
        await hass.services.async_call("homeassistant", "restart")


async def _accesso_remoto_sempre_attivo(sup: "Supervisor") -> None:
    for app in (await sup.get("/addons")).get("addons", []):
        if not str(app.get("slug", "")).endswith("_cloudflared"):
            continue
        info = await sup.get(f"/addons/{app['slug']}/info")
        opzioni = info.get("options") or {}
        if not (opzioni.get("external_hostname") or opzioni.get("tunnel_token")):
            return  # non ancora configurato
        if info.get("boot") != "auto" or not info.get("watchdog"):
            await sup.post(f"/addons/{app['slug']}/options", {"boot": "auto", "watchdog": True})
        if info.get("state") != "started":
            await sup.post(f"/addons/{app['slug']}/start", timeout=600)
        return
