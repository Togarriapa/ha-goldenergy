"""Goldenergy sensors: account money, invoices, and per-meter indexes and consumption."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfEnergy, UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import GoldenergyConfigEntry
from .api import ELECTRICITY, GAS, TARIFFS
from .coordinator import GoldenergyCoordinator
from .entity import GoldenergyEntity

KWH = UnitOfEnergy.KILO_WATT_HOUR
M3 = UnitOfVolume.CUBIC_METERS


@dataclass(frozen=True, kw_only=True)
class GoldenergySensorDescription(SensorEntityDescription):
    # (account data, service data or None, gas kWh per m³)
    value_fn: Callable[[dict[str, Any], dict[str, Any] | None, float], Any]
    attrs_fn: Callable[[dict[str, Any], dict[str, Any] | None, float], dict[str, Any]] | None = None
    energy: str | None = None  # set: one entity per account that has this service
    placeholders: dict[str, str] | None = None


def _money(key: str, **kwargs: Any) -> GoldenergySensorDescription:
    return GoldenergySensorDescription(
        key=key,
        translation_key=key,
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="EUR",
        value_fn=lambda d, s, f: d[key],
        **kwargs,
    )


def _consumption(s: dict[str, Any] | None) -> dict[str, Any] | None:
    return s["consumption"] if s else None


def _period(s: dict[str, Any] | None, scale: float = 1.0) -> dict[str, Any]:
    c = _consumption(s)
    if not c:
        return {}
    return {
        "period_start": c["start"],
        "period_end": c["end"],
        **{s["registers"].get(t, str(t)): round(v * scale, 3) for t, v in c["registers"].items()},
    }


ACCOUNT_SENSORS = (
    _money("balance"),
    _money(
        "invoice_amount",
        attrs_fn=lambda d, s, f: {"issued": d["invoice_issued"], "document": d["invoice_document"]},
    ),
    GoldenergySensorDescription(
        key="invoice_due",
        translation_key="invoice_due",
        device_class=SensorDeviceClass.DATE,
        value_fn=lambda d, s, f: d["invoice_due"],
    ),
    GoldenergySensorDescription(
        key="invoice_status",
        translation_key="invoice_status",
        device_class=SensorDeviceClass.ENUM,
        options=["paid", "pending"],
        value_fn=lambda d, s, f: d["invoice_status"],
    ),
    GoldenergySensorDescription(
        key="next_reading_date",
        translation_key="next_reading_date",
        device_class=SensorDeviceClass.DATE,
        value_fn=lambda d, s, f: d["next_reading_date"],
    ),
    _money("amount_owed"),
    _money("billed_12m"),
)

PRICE_SENSOR = GoldenergySensorDescription(
    key="price_per_kwh",
    translation_key="price_per_kwh",
    native_unit_of_measurement="EUR/kWh",
    state_class=SensorStateClass.MEASUREMENT,
    suggested_display_precision=4,
    value_fn=lambda d, s, f: d["price_per_kwh"],
)

# Kept from 0.2.0 with their old unique ids (no energy prefix).
LEGACY_ELECTRICITY_SENSORS = (
    GoldenergySensorDescription(
        key="reading_date",
        translation_key="reading_date",
        device_class=SensorDeviceClass.DATE,
        value_fn=lambda d, s, f: d["reading_date"],
        attrs_fn=lambda d, s, f: {"meter": d["reading_meter"], **d["reading_values"]},
    ),
    GoldenergySensorDescription(
        key="month_kwh",
        translation_key="month_kwh",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=KWH,
        value_fn=lambda d, s, f: d["month_kwh"],
        attrs_fn=lambda d, s, f: {"month": d["month"]},
    ),
)

SERVICE_SENSORS: tuple[GoldenergySensorDescription, ...] = (
    GoldenergySensorDescription(
        key="electricity_meter_index",
        translation_key="electricity_meter_index",
        energy=ELECTRICITY,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=KWH,
        value_fn=lambda d, s, f: s["index_total"],
    ),
    GoldenergySensorDescription(
        key="electricity_last_consumption",
        translation_key="electricity_last_consumption",
        energy=ELECTRICITY,
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=KWH,
        value_fn=lambda d, s, f: (_consumption(s) or {}).get("total"),
        attrs_fn=lambda d, s, f: _period(s),
    ),
    GoldenergySensorDescription(
        key="electricity_power",
        translation_key="electricity_power",
        energy=ELECTRICITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        native_unit_of_measurement="kVA",  # no device class: HA lists no kVA unit for apparent power
        value_fn=lambda d, s, f: s["power_kva"],
    ),
    GoldenergySensorDescription(
        key="electricity_tariff",
        translation_key="electricity_tariff",
        energy=ELECTRICITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        device_class=SensorDeviceClass.ENUM,
        options=list(TARIFFS.values()),
        value_fn=lambda d, s, f: s["tariff"],
        attrs_fn=lambda d, s, f: {"cycle": s["tariff_cycle"]},
    ),
    GoldenergySensorDescription(
        key="gas_meter_index",
        translation_key="gas_meter_index",
        energy=GAS,
        device_class=SensorDeviceClass.GAS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=M3,
        value_fn=lambda d, s, f: s["index_total"],
    ),
    GoldenergySensorDescription(
        key="gas_meter_index_energy",
        translation_key="gas_meter_index_energy",
        energy=GAS,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=KWH,
        suggested_display_precision=1,
        value_fn=lambda d, s, f: None if s["index_total"] is None else s["index_total"] * f,
    ),
    GoldenergySensorDescription(
        key="gas_last_consumption",
        translation_key="gas_last_consumption",
        energy=GAS,
        device_class=SensorDeviceClass.GAS,
        native_unit_of_measurement=M3,
        value_fn=lambda d, s, f: (_consumption(s) or {}).get("total"),
        attrs_fn=lambda d, s, f: _period(s),
    ),
    GoldenergySensorDescription(
        key="gas_last_consumption_energy",
        translation_key="gas_last_consumption_energy",
        energy=GAS,
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=KWH,
        suggested_display_precision=1,
        value_fn=lambda d, s, f: None if not _consumption(s) else _consumption(s)["total"] * f,
        attrs_fn=lambda d, s, f: _period(s, f),
    ),
)


def register_description(energy: str, rtype: int, label: str) -> GoldenergySensorDescription:
    """Meter index of one register (a tariff period), also fit for the Energy dashboard."""
    return GoldenergySensorDescription(
        key=f"{energy}_index_{rtype}",
        translation_key="register_index",
        placeholders={"register": label},
        energy=energy,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=KWH,
        value_fn=lambda d, s, f: (s["last"] or {"records": {}})["records"].get(rtype),
    )


async def async_setup_entry(
    hass: HomeAssistant, entry: GoldenergyConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    entities = []
    for account, acct in coordinator.data["accounts"].items():
        services = acct["services"]
        descriptions: list[GoldenergySensorDescription] = list(ACCOUNT_SENSORS)
        if ELECTRICITY in services:
            descriptions += LEGACY_ELECTRICITY_SENSORS
            if len(services) == 1:
                descriptions.append(PRICE_SENSOR)
        descriptions += [d for d in SERVICE_SENSORS if d.energy in services]
        for energy, svc in services.items():
            if len(svc["registers"]) > 1:
                descriptions += [register_description(energy, t, label) for t, label in svc["registers"].items()]
        entities += [GoldenergySensor(coordinator, account, d) for d in descriptions]
    async_add_entities(entities)


class GoldenergySensor(GoldenergyEntity, SensorEntity):
    entity_description: GoldenergySensorDescription

    def __init__(
        self, coordinator: GoldenergyCoordinator, account: str, description: GoldenergySensorDescription
    ) -> None:
        # Account-level and legacy keys keep the 0.2.0 id "<account>_<key>".
        super().__init__(coordinator, account, description.key)
        self.entity_description = description
        if description.placeholders:  # HA formats names with these, so never None
            self._attr_translation_placeholders = description.placeholders

    def _args(self) -> tuple[dict[str, Any], dict[str, Any] | None, float] | None:
        acct = self.account_data
        if acct is None:
            return None
        energy = self.entity_description.energy
        return acct, acct["services"].get(energy) if energy else None, self.coordinator.data["gas_factor"]

    @property
    def native_value(self) -> Any:
        args = self._args()
        energy = self.entity_description.energy
        if args is None or (energy and args[1] is None):
            return None
        return self.entity_description.value_fn(*args)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        fn, args = self.entity_description.attrs_fn, self._args()
        return fn(*args) if fn and args and (args[1] or not self.entity_description.energy) else None
