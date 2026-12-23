"""Goldenergy sensors: balance, latest invoice, meter reading and monthly consumption."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
)
from homeassistant.const import UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import GoldenergyConfigEntry
from .const import DOMAIN


@dataclass(frozen=True, kw_only=True)
class GoldenergySensorDescription(SensorEntityDescription):
    value_fn: Callable[[dict[str, Any]], Any]
    attrs_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None


SENSORS = (
    GoldenergySensorDescription(
        key="balance",
        translation_key="balance",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="EUR",
        value_fn=lambda d: d["balance"],
    ),
    GoldenergySensorDescription(
        key="invoice_amount",
        translation_key="invoice_amount",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="EUR",
        value_fn=lambda d: d["invoice_amount"],
        attrs_fn=lambda d: {"issued": d["invoice_issued"], "document": d["invoice_document"]},
    ),
    GoldenergySensorDescription(
        key="invoice_due",
        translation_key="invoice_due",
        device_class=SensorDeviceClass.DATE,
        value_fn=lambda d: d["invoice_due"],
    ),
    GoldenergySensorDescription(
        key="invoice_status",
        translation_key="invoice_status",
        device_class=SensorDeviceClass.ENUM,
        options=["paid", "pending"],
        value_fn=lambda d: d["invoice_status"],
    ),
    GoldenergySensorDescription(
        key="reading_date",
        translation_key="reading_date",
        device_class=SensorDeviceClass.DATE,
        value_fn=lambda d: d["reading_date"],
        attrs_fn=lambda d: {"meter": d["reading_meter"], **d["reading_values"]},
    ),
    GoldenergySensorDescription(
        key="next_reading_date",
        translation_key="next_reading_date",
        device_class=SensorDeviceClass.DATE,
        value_fn=lambda d: d["next_reading_date"],
    ),
    GoldenergySensorDescription(
        key="month_kwh",
        translation_key="month_kwh",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda d: d["month_kwh"],
        attrs_fn=lambda d: {"month": d["month"]},
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: GoldenergyConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities(GoldenergySensor(entry.runtime_data, desc) for desc in SENSORS)


class GoldenergySensor(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True
    entity_description: GoldenergySensorDescription

    def __init__(self, coordinator, description: GoldenergySensorDescription) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        account = coordinator.data["account"]
        self._attr_unique_id = f"{account}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, account)},
            name=f"Goldenergy {account}",
            manufacturer="Goldenergy",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        fn = self.entity_description.attrs_fn
        return fn(self.coordinator.data) if fn else None
