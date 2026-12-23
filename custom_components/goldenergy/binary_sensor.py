"""Goldenergy binary sensor: on while the newest invoice is not paid."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import GoldenergyConfigEntry
from .const import DOMAIN


async def async_setup_entry(
    hass: HomeAssistant, entry: GoldenergyConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([GoldenergyInvoiceUnpaid(entry.runtime_data)])


class GoldenergyInvoiceUnpaid(CoordinatorEntity, BinarySensorEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "invoice_unpaid"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        account = coordinator.data["account"]
        self._attr_unique_id = f"{account}_invoice_unpaid"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, account)},
            name=f"Goldenergy {account}",
            manufacturer="Goldenergy",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def is_on(self) -> bool | None:
        status = self.coordinator.data["invoice_status"]
        return None if status is None else status != "paid"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        d = self.coordinator.data
        due = d["invoice_due"]
        return {
            "amount": d["invoice_amount"],
            "due_date": due,
            "overdue": bool(due and self.is_on and due < dt_util.now().date()),
        }
