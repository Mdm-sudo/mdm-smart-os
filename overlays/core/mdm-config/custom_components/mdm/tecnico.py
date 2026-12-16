"""MDM Smart: account del tecnico.

- Al primo avvio non si crea nessun utente dal browser: il sistema crea da solo
  l'account "tecnico" (amministratore) e chiude la procedura iniziale.
- La password del tecnico si sceglie SOLO con la tastiera collegata al NUC
  (console MDM, comando "mdm-tecnico").
- Ogni accesso o tentativo di accesso con l'utente tecnico manda un avviso.
"""
from __future__ import annotations

import logging
import secrets
from datetime import datetime
from typing import Any

from homeassistant.components import persistent_notification
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

_LOGGER = logging.getLogger(__name__)

UTENTE = "tecnico"
NOME = "Tecnico MDM"
NOME_DA_REGISTRARE = "Tecnico MDM (da registrare)"
FILE_AVVISI = "mdm/avvisi.txt"  # facoltativo: una riga con l'argomento ntfy.sh del tecnico


def _provider(hass: HomeAssistant):
    return hass.auth.get_auth_provider("homeassistant", None)


async def _utente_tecnico(hass: HomeAssistant):
    for u in await hass.auth.async_get_users():
        for c in u.credentials:
            if c.auth_provider_type == "homeassistant" and c.data.get("username") == UTENTE:
                return u
    return None


async def prepara(hass: HomeAssistant) -> None:
    """Primo avvio: crea il tecnico e salta la creazione dell'utente dal browser."""
    prov = _provider(hass)
    if prov is None:
        return
    utenti = [u for u in await hass.auth.async_get_users() if not u.system_generated]
    if not any(u.is_owner for u in utenti) and await _utente_tecnico(hass) is None:
        from homeassistant.auth.const import GROUP_ID_ADMIN

        await prov.async_initialize()
        await prov.async_add_auth(UTENTE, secrets.token_urlsafe(48))  # nessuno la conosce
        utente = await hass.auth.async_create_user(NOME_DA_REGISTRARE, group_ids=[GROUP_ID_ADMIN])
        cred = await prov.async_get_or_create_credentials({"username": UTENTE})
        await hass.auth.async_link_user(utente, cred)
        _LOGGER.info("Creato l'account tecnico: la password si sceglie dalla tastiera del NUC")
    await _chiudi_procedura_iniziale(hass)


async def _chiudi_procedura_iniziale(hass: HomeAssistant) -> None:
    from homeassistant.components import onboarding
    from homeassistant.components.onboarding.const import STEPS

    dati = hass.data.get(onboarding.DOMAIN)
    if dati is None or dati.onboarded:
        return
    try:
        await hass.config.async_update(
            country="IT", currency="EUR", language="it", time_zone="Europe/Rome", unit_system="metric"
        )
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("Impostazioni Italia: %s", err)
    dati.steps["done"] = list(STEPS)
    store = onboarding.OnboardingStorage(hass, onboarding.STORAGE_VERSION, onboarding.STORAGE_KEY, private=True)
    await store.async_save(dati.steps)
    dati.onboarded = True
    for ascoltatore in list(dati.listeners):
        try:
            ascoltatore()
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Procedura iniziale")
    _LOGGER.info("Procedura iniziale chiusa: nessun utente creato dal browser")


async def avvisa(hass: HomeAssistant, testo: str) -> None:
    """Avviso al tecnico: notifica nel sistema e, se impostato, sul telefono (ntfy)."""
    ora = datetime.now().strftime("%d/%m %H:%M")
    casa = hass.config.location_name or "MDM Smart"
    messaggio = f"{casa} · {ora}\n{testo}"
    persistent_notification.async_create(hass, messaggio, title="Sicurezza tecnico", notification_id=f"mdm_sicurezza_{ora}")
    _LOGGER.warning("Sicurezza tecnico: %s", testo)

    def _argomento() -> str | None:
        try:
            with open(hass.config.path(FILE_AVVISI), encoding="utf8") as f:
                riga = f.readline().strip()
            return riga or None
        except OSError:
            return None

    from . import centrale

    await centrale.inoltra(hass, "Accesso tecnico", testo)
    argomento = await hass.async_add_executor_job(_argomento)
    if not argomento:
        return
    try:
        await async_get_clientsession(hass).post(
            f"https://ntfy.sh/{argomento}",
            data=messaggio.encode("utf8"),
            headers={"Title": "MDM Smart - accesso tecnico", "Priority": "high", "Tags": "warning"},
            timeout=15,
        )
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Avviso al telefono non inviato: %s", err)


def sorveglia(hass: HomeAssistant) -> None:
    """Avvisa a ogni accesso, password sbagliata o cambio password del tecnico."""
    prov = _provider(hass)
    if prov is None or getattr(prov, "_mdm_sorvegliato", False):
        return
    prov._mdm_sorvegliato = True

    originale_login = prov.async_validate_login
    originale_cambio = prov.async_change_password
    originale_token = hass.auth.async_create_refresh_token

    async def validate_login(username: str, password: str) -> None:
        try:
            await originale_login(username, password)
        except Exception:
            if username.strip().casefold() == UTENTE:
                hass.async_create_task(avvisa(hass, "⚠️ Tentativo di accesso con l'utente tecnico: password sbagliata."))
            raise

    async def change_password(username: str, new_password: str) -> None:
        await originale_cambio(username, new_password)
        if username.strip().casefold() == UTENTE:
            utente = await _utente_tecnico(hass)
            if utente and utente.name != NOME:
                await hass.auth.async_update_user(utente, name=NOME)
            hass.async_create_task(avvisa(hass, "🔑 La password del tecnico è stata impostata o cambiata dalla tastiera del NUC."))

    async def create_refresh_token(user, *args: Any, **kwargs: Any):
        token = await originale_token(user, *args, **kwargs)
        try:
            if not user.system_generated and any(
                c.auth_provider_type == "homeassistant" and c.data.get("username") == UTENTE for c in user.credentials
            ):
                hass.async_create_task(avvisa(hass, "🔓 Accesso eseguito con l'utente tecnico. Se non sei stato tu, cambia subito la password dalla tastiera del NUC."))
        except Exception:  # noqa: BLE001
            pass
        return token

    prov.async_validate_login = validate_login
    prov.async_change_password = change_password
    hass.auth.async_create_refresh_token = create_refresh_token
