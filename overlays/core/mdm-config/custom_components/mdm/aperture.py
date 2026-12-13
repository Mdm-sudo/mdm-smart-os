"""MDM Smart: avviso se una porta o una finestra resta aperta troppo a lungo.

Vale per tutti i sensori porta/finestra della casa. Il tempo si sceglie in
mdm/casa.yaml (avviso_aperture_minuti, predefinito 30; 0 = nessun avviso).
Avviso una volta per ogni apertura, sui telefoni con l'app e nelle notifiche.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

_LOGGER = logging.getLogger(__name__)
CLASSI = {"door": "Porta", "window": "Finestra", "garage_door": "Basculante", "opening": "Apertura"}
PREDEFINITO = 30


def _minuti(hass: HomeAssistant) -> int:
    casa = hass.states.get("sensor.mdm_casa")
    v = casa.attributes.get("avviso_aperture_minuti") if casa else None
    try:
        return int(PREDEFINITO if v is None else v)
    except (TypeError, ValueError):
        return PREDEFINITO


def _e_apertura(st) -> bool:
    return st is not None and st.domain == "binary_sensor" and st.attributes.get("device_class") in CLASSI


async def avvia(hass: HomeAssistant) -> None:
    timer: dict[str, CALLBACK_TYPE] = {}

    async def avvisa(eid: str, minuti: int) -> None:
        st = hass.states.get(eid)
        if not _e_apertura(st) or st.state != "on":
            return
        nome = st.name
        testo = f"{nome} è aperta da più di {minuti} minuti" if CLASSI[st.attributes["device_class"]] != "Basculante" else f"{nome} è aperto da più di {minuti} minuti"
        try:
            await hass.services.async_call("persistent_notification", "create",
                                           {"title": "MDM Smart · Aperture", "message": testo, "notification_id": f"mdm_aperta_{eid}"})
            for srv in sorted(hass.services.async_services().get("notify", {})):
                if srv.startswith("mobile_app_"):
                    await hass.services.async_call("notify", srv, {"title": "MDM Smart", "message": testo,
                                                                   "data": {"tag": f"mdm_aperta_{eid}", "channel": "Aperture"}})
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Avviso apertura non inviato: %s", err)

    def programma(eid: str, da_quando) -> None:
        if eid in timer:
            timer.pop(eid)()
        minuti = _minuti(hass)
        if minuti <= 0:
            return
        mancano = max(5.0, (da_quando + timedelta(minutes=minuti) - dt_util.utcnow()).total_seconds())

        @callback
        def scatta(_now) -> None:
            timer.pop(eid, None)
            hass.async_create_task(avvisa(eid, minuti))

        timer[eid] = async_call_later(hass, mancano, scatta)

    @callback
    def cambiato(event: Event) -> None:
        nuovo = event.data.get("new_state")
        if not _e_apertura(nuovo):
            return
        eid = nuovo.entity_id
        vecchio = event.data.get("old_state")
        if nuovo.state == "on" and (vecchio is None or vecchio.state != "on"):
            programma(eid, nuovo.last_changed)
        elif nuovo.state != "on":
            if eid in timer:
                timer.pop(eid)()
            if nuovo.state == "off":
                hass.async_create_task(hass.services.async_call(
                    "persistent_notification", "dismiss", {"notification_id": f"mdm_aperta_{eid}"}))

    hass.bus.async_listen("state_changed", cambiato)
    # quelle già aperte all'avvio
    for st in hass.states.async_all("binary_sensor"):
        if _e_apertura(st) and st.state == "on":
            programma(st.entity_id, st.last_changed)
