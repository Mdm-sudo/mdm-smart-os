"""MDM Smart: avvisi degli impianti dei clienti verso il NUC del tecnico.

- Sul NUC del tecnico (casa.yaml: `centrale: true`) si apre un indirizzo segreto
  che riceve gli avvisi; ogni avviso compare nelle notifiche e arriva sul telefono
  del tecnico tramite l'app MDM (casa.yaml: `centrale_telefoni`).
- Sui NUC dei clienti (casa.yaml: `centrale_url: https://.../api/webhook/...`)
  ogni avviso per il tecnico (controllo del mattino, accessi col tecnico)
  viene mandato anche lì.
"""
from __future__ import annotations

import logging
import secrets

from homeassistant.components import persistent_notification
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

_LOGGER = logging.getLogger(__name__)
FILE_ID = "mdm/centrale-id.txt"


def _casa(hass: HomeAssistant) -> dict:
    st = hass.states.get("sensor.mdm_casa")
    return dict(st.attributes) if st else {}


async def telefoni(hass: HomeAssistant, titolo: str, testo: str, tag: str = "mdm") -> None:
    """Notifica sui telefoni del tecnico: quelli scritti in casa.yaml (centrale_telefoni),
    altrimenti quelli degli utenti amministratori."""
    from homeassistant.util import slugify

    scelti = _casa(hass).get("centrale_telefoni") or []
    if isinstance(scelti, str):
        scelti = [scelti]
    servizi = [s.split(".", 1)[-1] for s in scelti if s]
    if not servizi:
        for entry in hass.config_entries.async_entries("mobile_app"):
            uid = entry.data.get("user_id")
            utente = await hass.auth.async_get_user(uid) if uid else None
            if utente and utente.is_admin:
                servizi.append("mobile_app_" + slugify(entry.data.get("device_name", "")))
    for srv in servizi:
        if not hass.services.has_service("notify", srv):
            _LOGGER.warning("Telefono del tecnico non trovato: notify.%s", srv)
            continue
        try:
            await hass.services.async_call("notify", srv, {"title": titolo, "message": testo, "data": {"tag": tag, "channel": "Tecnico"}})
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Notifica a %s non inviata: %s", srv, err)


async def inoltra(hass: HomeAssistant, titolo: str, testo: str) -> None:
    """Manda l'avviso al NUC del tecnico, se questo impianto ne ha uno impostato."""
    url = str(_casa(hass).get("centrale_url") or "").strip()
    if not url.startswith("http"):
        return
    try:
        await async_get_clientsession(hass).post(
            url, json={"casa": hass.config.location_name or "Impianto MDM", "titolo": titolo, "testo": testo}, timeout=20)
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Avviso al NUC del tecnico non inviato: %s", err)


async def avvia(hass: HomeAssistant) -> None:
    """Sul NUC del tecnico apre l'indirizzo che riceve gli avvisi degli impianti."""
    if _casa(hass).get("centrale") is not True:
        return
    from aiohttp import web

    from homeassistant.components import webhook

    def _id() -> tuple[str, bool]:
        percorso = hass.config.path(FILE_ID)
        try:
            with open(percorso, encoding="utf8") as f:
                v = f.read().strip()
            if v:
                return v, False
        except OSError:
            pass
        v = "mdm_avvisi_" + secrets.token_hex(16)
        with open(percorso, "w", encoding="utf8") as f:
            f.write(v)
        return v, True

    wid, nuovo = await hass.async_add_executor_job(_id)

    async def ricevi(hass: HomeAssistant, webhook_id: str, request) -> web.Response:
        try:
            dati = await request.json()
        except ValueError:
            return web.Response(status=400)
        casa = str(dati.get("casa") or "Impianto")[:80]
        titolo = str(dati.get("titolo") or "Avviso")[:120]
        testo = str(dati.get("testo") or "")[:3000]
        persistent_notification.async_create(hass, testo, title=f"{casa} · {titolo}", notification_id=f"mdm_impianto_{casa}_{titolo}"[:200])
        await telefoni(hass, f"{casa} · {titolo}", testo, tag=f"mdm_{casa}")
        return web.Response(status=200)

    webhook.async_register(hass, "mdm", "Avvisi degli impianti MDM", wid, ricevi, allowed_methods=["POST"], local_only=False)
    base = (hass.config.external_url or "https://IL-TUO-INDIRIZZO").rstrip("/")
    if nuovo:
        persistent_notification.async_create(
            hass,
            "Questo NUC riceve gli avvisi degli impianti dei clienti.\n\n"
            f"Nel casa.yaml di ogni cliente scrivi:\n\ncentrale_url: {base}/api/webhook/{wid}\n\n"
            "(l'indirizzo è segreto: non darlo a nessuno)",
            title="MDM · centrale avvisi attiva", notification_id="mdm_centrale")
