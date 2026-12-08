"""MDM Smart: le parti MDM (grafica, pagina Casa, integrazione) si aggiornano da sole.

Ogni notte (e poco dopo l'accensione) controlla il canale MDM su GitHub Pages.
Se c'è una versione più nuova la scarica, controlla l'impronta (sha256),
la installa in /config e riavvia. I dati del cliente non vengono toccati.
"""
from __future__ import annotations

import hashlib
import io
import logging
import os
import shutil
import tarfile
import tempfile
from datetime import timedelta

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_call_later, async_track_time_change

_LOGGER = logging.getLogger(__name__)

CANALE = "https://mdm-sudo.github.io/mdm-smart-os/"
PARTI_CARTELLE = ("www/mdm", "custom_components/mdm", "custom_components/scheduler", "custom_components/localthings")
PARTI_FILE = ("themes/mdm.yaml",)


def _versione_installata(config_dir: str) -> int:
    try:
        with open(os.path.join(config_dir, "mdm", ".versione"), encoding="utf8") as f:
            return int(f.read().strip() or 0)
    except (OSError, ValueError):
        return 0


def _installa(config_dir: str, dati: bytes, versione: int) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(fileobj=io.BytesIO(dati), mode="r:gz") as tar:
            tar.extractall(tmp, filter="data")  # niente percorsi fuori dalla cartella
        for parte in PARTI_CARTELLE:
            sorgente = os.path.join(tmp, parte)
            if os.path.isdir(sorgente):
                shutil.copytree(sorgente, os.path.join(config_dir, parte), dirs_exist_ok=True)
        for parte in PARTI_FILE:
            sorgente = os.path.join(tmp, parte)
            if os.path.isfile(sorgente):
                os.makedirs(os.path.dirname(os.path.join(config_dir, parte)), exist_ok=True)
                shutil.copyfile(sorgente, os.path.join(config_dir, parte))
    os.makedirs(os.path.join(config_dir, "mdm"), exist_ok=True)
    with open(os.path.join(config_dir, "mdm", ".versione"), "w", encoding="utf8") as f:
        f.write(str(versione))


async def controlla(hass: HomeAssistant, riavvia: bool = True) -> bool:
    sessione = async_get_clientsession(hass)
    try:
        async with sessione.get(CANALE + "mdm-config.json", timeout=30) as r:
            r.raise_for_status()
            info = await r.json(content_type=None)
        versione = int(info["versione"])
        if versione <= await hass.async_add_executor_job(_versione_installata, hass.config.config_dir):
            return False
        async with sessione.get(CANALE + info.get("file", "mdm-config.tar.gz"), timeout=120) as r:
            r.raise_for_status()
            dati = await r.read()
        if hashlib.sha256(dati).hexdigest() != info["sha256"]:
            _LOGGER.warning("Aggiornamento MDM scartato: impronta non valida")
            return False
        await hass.async_add_executor_job(_installa, hass.config.config_dir, dati, versione)
    except Exception as err:  # noqa: BLE001
        _LOGGER.info("Aggiornamento MDM non controllato: %s", err)
        return False
    _LOGGER.warning("Parti MDM aggiornate alla versione %s", versione)
    if riavvia:
        await hass.services.async_call("homeassistant", "restart")
    return True


def avvia(hass: HomeAssistant) -> None:
    async def _dopo_accensione(_now) -> None:
        await controlla(hass)

    async def _di_notte(_now) -> None:
        await controlla(hass)

    async_call_later(hass, timedelta(minutes=3), _dopo_accensione)
    async_track_time_change(hass, _di_notte, hour=3, minute=20, second=0)
