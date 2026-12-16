"""MDM Smart: niente nomi e loghi Home Assistant negli aggiornamenti di sistema.

Le schede "aggiornamento" del sistema (core, OS, supervisor) mostravano
"Home Assistant Core 2026.x" con il logo HA. Qui cambio nomi e logo
(dispositivi e titoli) con quelli MDM, a ogni avvio.
"""
from __future__ import annotations

import logging

from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)
LOGO = "/static/icons/favicon-192x192.png"
NOMI = {"core": "MDM Smart Home", "OS": "MDM Smart OS", "supervisor": "MDM Sistema", "host": "MDM NUC"}


def _patch_classi() -> None:
    try:
        from homeassistant.components.hassio import update as hu
    except Exception:  # noqa: BLE001
        return
    for nome, titolo in (("SupervisorCoreUpdateEntity", NOMI["core"]), ("SupervisorOSUpdateEntity", NOMI["OS"]),
                         ("SupervisorSupervisorUpdateEntity", NOMI["supervisor"])):
        cls = getattr(hu, nome, None)
        if cls is None:
            continue
        cls._attr_title = titolo
        cls.entity_picture = property(lambda self: LOGO)


def _nascondi_aggiornamenti(hass: HomeAssistant) -> None:
    """Motore congelato: nessuna scheda "aggiornamento" (sistema e app), per nessuno.
    Le versioni le decide MDM dal suo canale e le installa di notte da solo."""
    from homeassistant.helpers import entity_registry as er

    reg = er.async_get(hass)
    for ent in list(reg.entities.values()):
        if ent.domain == "update" and ent.platform == "hassio" and ent.disabled_by is None:
            reg.async_update_entity(ent.entity_id, disabled_by=er.RegistryEntryDisabler.INTEGRATION)


def _rinomina_dispositivi(hass: HomeAssistant) -> None:
    from homeassistant.helpers import device_registry as dr

    reg = dr.async_get(hass)
    for dev in list(reg.devices.values()):
        for dominio, ident in dev.identifiers:
            if dominio == "hassio" and ident in NOMI and dev.name_by_user != NOMI[ident]:
                reg.async_update_device(dev.id, name_by_user=NOMI[ident])


async def avvia(hass: HomeAssistant) -> None:
    await hass.async_add_executor_job(_patch_classi)

    async def dopo(_event=None) -> None:
        _patch_classi()
        try:
            _nascondi_aggiornamenti(hass)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Schede aggiornamento: %s", err)
        try:
            _rinomina_dispositivi(hass)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Nomi dispositivi di sistema: %s", err)
        # riscrivo subito lo stato delle schede di aggiornamento con nomi e logo MDM
        comp = hass.data.get("entity_components", {}).get("update")
        for ent in list(getattr(comp, "entities", []) or []):
            if type(ent).__name__.startswith("Supervisor") and not type(ent).__name__.startswith("SupervisorAddon"):
                ent.async_write_ha_state()

    from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
    from homeassistant.core import CoreState

    if hass.state is CoreState.running:
        await dopo()
    else:
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, dopo)
