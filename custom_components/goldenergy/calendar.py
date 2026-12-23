"""Goldenergy calendar: invoice due dates and the next meter reading date, as all-day events."""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import GoldenergyConfigEntry
from .api import invoice_summary
from .entity import GoldenergyEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: GoldenergyConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(GoldenergyInvoices(coordinator, a) for a in coordinator.data["accounts"])


def account_events(data: dict) -> list[CalendarEvent]:
    days = [(i["due"], invoice_summary(i)) for i in data["invoices"] if i["due"]]
    if data["next_reading_date"]:
        days.append((data["next_reading_date"], "Goldenergy meter reading due"))
    return [
        CalendarEvent(start=day, end=day + timedelta(days=1), summary=summary)
        for day, summary in sorted(days, key=lambda e: e[0])
    ]


class GoldenergyInvoices(GoldenergyEntity, CalendarEntity):
    _attr_translation_key = "invoices"

    def __init__(self, coordinator, account: str) -> None:
        super().__init__(coordinator, account, "invoices_calendar")

    @property
    def event(self) -> CalendarEvent | None:
        """The current or next event."""
        today = dt_util.now().date()
        events = account_events(self.account_data) if self.account_data else []
        return next((e for e in events if e.end > today), None)

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        events = account_events(self.account_data) if self.account_data else []
        return [e for e in events if e.start < end_date.date() and e.end > start_date.date()]
