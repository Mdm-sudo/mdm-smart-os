"""Impostazioni della pagina Casa di ogni cliente: /config/mdm/casa.yaml."""
from __future__ import annotations

import logging
import os
import shutil
from datetime import timedelta

from homeassistant.core import HomeAssistant
from homeassistant.helpers.event import async_track_time_interval

_LOGGER = logging.getLogger(__name__)
FILE = "mdm/casa.yaml"
MODELLO = "/usr/share/mdm/config/mdm/casa.yaml"
CHIAVI = ("sottotitolo", "consumo", "comandi", "nascondi", "stanze", "compleanni", "sfondo", "riscaldamento_cliente", "attesa_aggiornamenti_giorni", "ai", "ai_modello", "prezzo_kwh", "schede", "schede_tecnico", "titolo_schede", "avviso_aperture_minuti", "pagina_semplice", "centrale", "centrale_url", "centrale_telefoni")


async def avvia(hass: HomeAssistant) -> None:
    percorso = hass.config.path(FILE)
    ultimo = {"mtime": None}

    def _leggi():
        if not os.path.exists(percorso) and os.path.exists(MODELLO):
            os.makedirs(os.path.dirname(percorso), exist_ok=True)
            shutil.copyfile(MODELLO, percorso)
        try:
            mtime = os.path.getmtime(percorso)
        except OSError:
            return None, None
        if mtime == ultimo["mtime"]:
            return mtime, False
        from homeassistant.util.yaml import load_yaml_dict

        try:
            dati = load_yaml_dict(percorso) or {}
        except Exception as err:  # noqa: BLE001
            return mtime, err
        return mtime, dati

    async def aggiorna(_now=None) -> None:
        mtime, dati = await hass.async_add_executor_job(_leggi)
        if dati is False or mtime is None:
            return
        ultimo["mtime"] = mtime
        if isinstance(dati, Exception):
            _LOGGER.warning("casa.yaml non valido: %s", dati)
            hass.states.async_set("sensor.mdm_casa", "errore", {"friendly_name": "Impostazioni pagina Casa", "errore": str(dati)})
            return
        attributi = {k: dati.get(k) for k in CHIAVI if k in dati}
        if "consumo" in dati and dati.get("consumo") in (None, "", "nessuno", False):
            attributi["consumo"] = "nessuno"
        attributi["friendly_name"] = "Impostazioni pagina Casa"
        hass.states.async_set("sensor.mdm_casa", "ok", attributi)

    await aggiorna()
    async_track_time_interval(hass, aggiorna, timedelta(seconds=15))
