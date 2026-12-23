"""Goldenergy binary sensor: on while the newest invoice is not paid."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import GoldenergyConfigEntry
from .entity import GoldenergyEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: GoldenergyConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(GoldenergyInvoiceUnpaid(coordinator, a) for a in coordinator.data["accounts"])


class GoldenergyInvoiceUnpaid(GoldenergyEntity, BinarySensorEntity):
    _attr_translation_key = "invoice_unpaid"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator, account: str) -> None:
        super().__init__(coordinator, account, "invoice_unpaid")

    @property
    def is_on(self) -> bool | None:
        status = self.account_data["invoice_status"] if self.account_data else None
        return None if status is None else status != "paid"

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        d = self.account_data
        if d is None:
            return None
        due = d["invoice_due"]
        return {
            "amount": d["invoice_amount"],
            "due_date": due,
            "overdue": bool(due and self.is_on and due < dt_util.now().date()),
        }
