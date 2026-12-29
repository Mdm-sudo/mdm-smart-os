"""MDM Smart: i valori del riscaldamento scelti dal cliente/tecnico restano uguali.

I comandi del riscaldamento (orari sveglia/letto/doccia, temperature, interruttori)
sono creati con un valore iniziale: a ogni riavvio (anche per un aggiornamento)
Home Assistant li rimetteva al valore iniziale. Qui ricordo l'ultimo valore scelto
e lo rimetto subito dopo ogni avvio.
"""
from __future__ import annotations

import logging
import re

from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, Event, HomeAssistant, callback
from homeassistant.helpers.storage import Store

_LOGGER = logging.getLogger(__name__)

RISCALDAMENTO = re.compile(
    r"^(input_datetime\.riscaldamento_.+"
    r"|input_boolean\.riscaldamento_.+"
    r"|input_boolean\..+_termo_automatico"
    r"|input_number\..+_(comfort|notte|fuori_casa|doccia|termo_max|termo_min|minima|accendi_sotto|spegni_sopra))$"
)


async def avvia(hass: HomeAssistant) -> None:
    store: Store = Store(hass, 1, "mdm_valori_riscaldamento")
    valori: dict[str, str] = (await store.async_load()) or {}
    pronto = {"si": False}

    @callback
    def cambiato(event: Event) -> None:
        nuovo, vecchio = event.data.get("new_state"), event.data.get("old_state")
        if not pronto["si"] or nuovo is None or vecchio is None:
            return  # all'avvio i valori nascono "iniziali": non li ricordo
        eid = nuovo.entity_id
        if not RISCALDAMENTO.match(eid) or nuovo.state in ("unknown", "unavailable") or nuovo.state == valori.get(eid):
            return
        valori[eid] = nuovo.state
        store.async_delay_save(lambda: valori, 5)

    hass.bus.async_listen("state_changed", cambiato)

    async def rimetti(_event=None) -> None:
        for eid, valore in list(valori.items()):
            st = hass.states.get(eid)
            if st is None or st.state == valore:
                continue
            dominio = eid.split(".")[0]
            try:
                if dominio == "input_number":
                    await hass.services.async_call(dominio, "set_value", {"entity_id": eid, "value": float(valore)}, blocking=True)
                elif dominio == "input_datetime":
                    await hass.services.async_call(dominio, "set_datetime", {"entity_id": eid, "time": valore}, blocking=True)
                elif dominio == "input_boolean":
                    await hass.services.async_call(dominio, "turn_on" if valore == "on" else "turn_off", {"entity_id": eid}, blocking=True)
                _LOGGER.info("Riscaldamento: rimesso %s a %s dopo il riavvio", eid, valore)
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("Non riesco a rimettere %s: %s", eid, err)
        pronto["si"] = True

    if hass.state is CoreState.running:
        await rimetti()
    else:
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, rimetti)
