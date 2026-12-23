"""Goldenergy calendar: one all-day event on each invoice's due date."""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import GoldenergyConfigEntry
from .api import invoice_summary
from .const import DOMAIN


async def async_setup_entry(
    hass: HomeAssistant, entry: GoldenergyConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([GoldenergyInvoices(entry.runtime_data)])


def invoice_events(invoices: list[dict]) -> list[CalendarEvent]:
    return sorted(
        (
            CalendarEvent(
                start=i["due"],
                end=i["due"] + timedelta(days=1),
                summary=invoice_summary(i),
            )
            for i in invoices
            if i["due"]
        ),
        key=lambda e: e.start,
    )


class GoldenergyInvoices(CoordinatorEntity, CalendarEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "invoices"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        account = coordinator.data["account"]
        self._attr_unique_id = f"{account}_invoices_calendar"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, account)},
            name=f"Goldenergy {account}",
            manufacturer="Goldenergy",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def event(self) -> CalendarEvent | None:
        """The current or next invoice due date."""
        today = dt_util.now().date()
        return next((e for e in invoice_events(self.coordinator.data["invoices"]) if e.end > today), None)

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        return [
            e
            for e in invoice_events(self.coordinator.data["invoices"])
            if e.start < end_date.date() and e.end > start_date.date()
        ]
