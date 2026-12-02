"""MDM Smart: consumi di energia della casa.

Dal sensore di POTENZA del contatore generale (W) calcola da solo:
- Energia casa (kWh, totale: va anche nel pannello Energia e nelle statistiche)
- Energia oggi / mese (kWh)
- Costo oggi / mese (EUR, prezzo da mdm/casa.yaml -> prezzo_kwh, predefinito 0,30)
Il sensore di potenza si sceglie in casa.yaml (consumo: sensor.xxx) oppure viene trovato da solo.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta

from homeassistant.components.sensor import RestoreSensor, SensorDeviceClass, SensorStateClass
from homeassistant.const import UnitOfEnergy
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.util import dt as dt_util

_LOGGER = logging.getLogger(__name__)
PREZZO = 0.30
NOMI_CONTATORE = re.compile(r"casa|total|generale|contatore|quadro|rete|grid|house|home|consum|lettura|shelly_?em|_em_|3em|pro_?em", re.I)


def trova_potenza(hass: HomeAssistant) -> str | None:
    casa = hass.states.get("sensor.mdm_casa")
    scelto = casa and casa.attributes.get("consumo")
    if scelto and scelto != "nessuno" and hass.states.get(scelto):
        return scelto
    for s in hass.states.async_all("sensor"):
        if s.entity_id.startswith("sensor.mdm_") or s.attributes.get("device_class") != "power":
            continue
        if NOMI_CONTATORE.search(f"{s.entity_id} {s.name}"):
            return s.entity_id
    return None


def prezzo(hass: HomeAssistant) -> float:
    casa = hass.states.get("sensor.mdm_casa")
    try:
        return float(casa.attributes.get("prezzo_kwh")) if casa and casa.attributes.get("prezzo_kwh") is not None else PREZZO
    except (TypeError, ValueError):
        return PREZZO


async def async_setup_platform(hass: HomeAssistant, config, async_add_entities, discovery_info=None) -> None:
    totale = EnergiaCasa(hass)
    oggi = Periodo(hass, totale, "oggi", "Energia oggi")
    mese = Periodo(hass, totale, "mese", "Energia mese")
    async_add_entities([totale, oggi, mese, Costo(hass, oggi, "Costo energia oggi"), Costo(hass, mese, "Costo energia mese")])


class EnergiaCasa(RestoreSensor):
    _attr_name = "Energia casa"
    _attr_unique_id = "mdm_energia_casa"
    _attr_icon = "mdi:lightning-bolt"
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_suggested_display_precision = 2

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._kwh = 0.0
        self._ultima: tuple[datetime, float] | None = None
        self._potenza: str | None = None
        self._annulla = None
        self.ascoltatori: list = []

    async def async_added_to_hass(self) -> None:
        dati = await self.async_get_last_sensor_data()
        if dati and dati.native_value is not None:
            try:
                self._kwh = float(dati.native_value)
            except (TypeError, ValueError):
                pass
        self._attr_native_value = round(self._kwh, 3)
        self.async_on_remove(async_track_time_interval(self.hass, self._ogni_minuto, timedelta(minutes=1)))
        await self._ogni_minuto()

    async def _ogni_minuto(self, _now=None) -> None:
        nuovo = trova_potenza(self.hass)
        if nuovo != self._potenza:
            if self._annulla:
                self._annulla()
            self._potenza = nuovo
            self._ultima = None
            if nuovo:
                self._annulla = async_track_state_change_event(self.hass, [nuovo], self._cambia)
                _LOGGER.info("Consumi MDM: uso il sensore di potenza %s", nuovo)
        self._accumula()

    @callback
    def _cambia(self, _event: Event) -> None:
        self._accumula()

    @callback
    def _accumula(self) -> None:
        if not self._potenza:
            return
        st = self.hass.states.get(self._potenza)
        try:
            watt = float(st.state)
            if st.attributes.get("unit_of_measurement") == "kW":
                watt *= 1000
        except (AttributeError, TypeError, ValueError):
            self._ultima = None
            return
        ora = dt_util.utcnow()
        if self._ultima:
            q, w = self._ultima
            ore = (ora - q).total_seconds() / 3600
            if 0 < ore <= 0.25 and watt >= 0 and w >= 0:  # buchi lunghi (sensore spento) non contano
                self._kwh += (w + watt) / 2 * ore / 1000
        self._ultima = (ora, watt)
        self._attr_native_value = round(self._kwh, 3)
        self._attr_extra_state_attributes = {"sensore_potenza": self._potenza, "potenza_w": watt}
        self.async_write_ha_state()
        for f in self.ascoltatori:
            f()

    @property
    def kwh(self) -> float:
        return self._kwh


class Periodo(RestoreSensor):
    _attr_icon = "mdi:calendar-today"
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_suggested_display_precision = 2

    def __init__(self, hass: HomeAssistant, totale: EnergiaCasa, tipo: str, nome: str) -> None:
        self.hass, self.totale, self.tipo = hass, totale, tipo
        self._attr_name = nome
        self._attr_unique_id = f"mdm_energia_{tipo}"
        self._base: float | None = None
        self._inizio: str | None = None
        self.ascoltatori: list = []

    def _chiave(self) -> str:
        n = dt_util.now()
        return n.strftime("%Y-%m-%d") if self.tipo == "oggi" else n.strftime("%Y-%m")

    async def async_added_to_hass(self) -> None:
        stato = await self.async_get_last_state()
        if stato and stato.attributes.get("inizio") == self._chiave() and stato.attributes.get("base") is not None:
            self._base, self._inizio = float(stato.attributes["base"]), stato.attributes["inizio"]
        self.totale.ascoltatori.append(self._aggiorna)
        self._aggiorna()

    @callback
    def _aggiorna(self) -> None:
        if self._inizio != self._chiave() or self._base is None:
            self._inizio, self._base = self._chiave(), self.totale.kwh
            self._attr_last_reset = dt_util.now().replace(hour=0, minute=0, second=0, microsecond=0) if self.tipo == "oggi" else dt_util.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        self._attr_native_value = round(max(0.0, self.totale.kwh - self._base), 3)
        self._attr_extra_state_attributes = {"inizio": self._inizio, "base": self._base}
        if self.hass:
            self.async_write_ha_state()
        for f in self.ascoltatori:
            f()


class Costo(RestoreSensor):
    _attr_icon = "mdi:currency-eur"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = "EUR"
    _attr_suggested_display_precision = 2

    def __init__(self, hass: HomeAssistant, periodo: Periodo, nome: str) -> None:
        self.hass, self.periodo = hass, periodo
        self._attr_name = nome
        self._attr_unique_id = "mdm_costo_" + periodo.tipo

    async def async_added_to_hass(self) -> None:
        self.periodo.ascoltatori.append(self._aggiorna)
        self._aggiorna()

    @callback
    def _aggiorna(self) -> None:
        p = prezzo(self.hass)
        try:
            self._attr_native_value = round(float(self.periodo.native_value or 0) * p, 2)
        except (TypeError, ValueError):
            self._attr_native_value = None
        self._attr_extra_state_attributes = {"prezzo_kwh": p}
        if self.hass:
            self.async_write_ha_state()
