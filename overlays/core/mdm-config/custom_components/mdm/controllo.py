"""MDM Smart: controllo automatico del sistema, ogni mattina.

Guarda riparazioni/avvisi, integrazioni in errore, riscaldamento fermo,
dispositivi importanti non raggiungibili e batterie scariche. Solo se trova
qualcosa manda un riepilogo al tecnico: notifiche del sistema, telefoni dei
tecnici e, se impostato in mdm/avvisi.txt, ntfy (vale per tutti gli impianti).
Si può lanciare anche a mano: azione mdm.controlla_sistema.
"""
from __future__ import annotations

import logging
import os
from datetime import timedelta

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_change
from homeassistant.util import dt as dt_util

_LOGGER = logging.getLogger(__name__)
ERRORE = {ConfigEntryState.SETUP_ERROR, ConfigEntryState.SETUP_RETRY, ConfigEntryState.MIGRATION_ERROR, ConfigEntryState.FAILED_UNLOAD}


def _nome(hass, eid):
    st = hass.states.get(eid)
    return st.name if st else eid


async def controlla(hass: HomeAssistant) -> list[str]:
    righe: list[str] = []
    adesso = dt_util.utcnow()

    # 1) riparazioni e avvisi (quelli non ignorati)
    for issue in ir.async_get(hass).issues.values():
        if not issue.active or issue.dismissed_version is not None:
            continue
        titolo = issue.translation_key or issue.issue_id
        grave = "🔴" if issue.severity in (ir.IssueSeverity.ERROR, ir.IssueSeverity.CRITICAL) else "🟠"
        righe.append(f"{grave} Avviso «{titolo}» ({issue.domain}): vedi Impostazioni → Riparazioni")

    # 2) integrazioni che non partono
    for entry in hass.config_entries.async_entries():
        if entry.state in ERRORE and not entry.disabled_by:
            righe.append(f"🔴 Integrazione «{entry.title}» ({entry.domain}) non funziona: {entry.reason or entry.state.value}")

    # 3) riscaldamento: il cervello gira? i suoi dispositivi rispondono?
    importanti: set[str] = set()
    for st in hass.states.async_all("sensor"):
        if not st.entity_id.startswith("sensor.riscaldamento_"):
            continue
        visto = max(st.last_updated, getattr(st, "last_reported", st.last_updated))
        if adesso - visto > timedelta(minutes=20):
            righe.append(f"🔴 Riscaldamento «{st.name}» fermo da {int((adesso - visto).total_seconds() // 60)} minuti (Node-RED non gira?)")
        for chiave in ("valvole", "clima", "caldaia", "sonde", "sonde_termo", "aiuto_aria"):
            v = st.attributes.get(chiave)
            for x in ([v] if isinstance(v, str) else (v or [])):
                if isinstance(x, str) and "." in x:
                    importanti.add(x)
    importanti.update(s.entity_id for s in hass.states.async_all("alarm_control_panel"))
    for eid in sorted(importanti):
        st = hass.states.get(eid)
        if st is None:
            righe.append(f"🔴 {eid} non esiste più (rinominato o tolto?)")
        elif st.state in ("unavailable", "unknown") and adesso - st.last_changed > timedelta(hours=1):
            righe.append(f"🔴 {_nome(hass, eid)} non risponde da {int((adesso - st.last_changed).total_seconds() // 3600)} ore")

    # 4) batterie scariche
    for st in hass.states.async_all(("sensor", "binary_sensor")):
        if st.attributes.get("device_class") != "battery":
            continue
        if st.domain == "binary_sensor" and st.state == "on":
            righe.append(f"🔋 {st.name}: batteria scarica")
        elif st.domain == "sensor":
            try:
                if float(st.state) <= 15:
                    righe.append(f"🔋 {st.name}: {float(st.state):.0f}%")
            except ValueError:
                pass

    # 5) spazio sul disco
    try:
        libero = os.statvfs(hass.config.config_dir)
        gb = libero.f_bavail * libero.f_frsize / 1e9
        if gb < 3:
            righe.append(f"🟠 Poco spazio sul NUC: {gb:.1f} GB liberi")
    except OSError:
        pass
    return righe


async def invia(hass: HomeAssistant, righe: list[str], anche_se_vuoto: bool = False) -> None:
    casa = hass.config.location_name or "MDM Smart"
    if not righe:
        if anche_se_vuoto:
            persistent_notification.async_create(hass, "Tutto a posto ✅", title=f"Controllo sistema · {casa}", notification_id="mdm_controllo")
        return
    testo = "\n".join(righe[:25]) + (f"\n… e altri {len(righe) - 25}" if len(righe) > 25 else "")
    persistent_notification.async_create(hass, testo, title=f"Controllo sistema · {casa}", notification_id="mdm_controllo")
    # telefoni dei tecnici (utenti amministratori con l'app)
    from homeassistant.util import slugify

    for entry in hass.config_entries.async_entries("mobile_app"):
        uid = entry.data.get("user_id")
        utente = await hass.auth.async_get_user(uid) if uid else None
        if not utente or not utente.is_admin:
            continue
        srv = "mobile_app_" + slugify(entry.data.get("device_name", ""))
        if hass.services.has_service("notify", srv):
            try:
                await hass.services.async_call("notify", srv, {"title": f"MDM · controllo {casa}", "message": testo, "data": {"tag": "mdm_controllo"}})
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("Riepilogo controllo non inviato a %s: %s", srv, err)
    # ntfy del tecnico (arriva da tutti gli impianti)
    def _argomento() -> str | None:
        try:
            with open(hass.config.path("mdm/avvisi.txt"), encoding="utf8") as f:
                return f.readline().strip() or None
        except OSError:
            return None

    argomento = await hass.async_add_executor_job(_argomento)
    if argomento:
        try:
            await async_get_clientsession(hass).post(
                f"https://ntfy.sh/{argomento}", data=f"{casa}\n{testo}".encode("utf8"),
                headers={"Title": f"MDM - controllo {casa}", "Tags": "wrench"}, timeout=15)
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Riepilogo ntfy non inviato: %s", err)


def avvia(hass: HomeAssistant) -> None:
    async def ogni_mattina(_now) -> None:
        try:
            await invia(hass, await controlla(hass))
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Controllo sistema")

    async def a_mano(_call: ServiceCall) -> None:
        await invia(hass, await controlla(hass), anche_se_vuoto=True)

    async_track_time_change(hass, ogni_mattina, hour=7, minute=45, second=0)
    hass.services.async_register("mdm", "controlla_sistema", a_mano)
