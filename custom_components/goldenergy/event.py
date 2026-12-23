"""Goldenergy event entity: fires when a new invoice shows up."""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import GoldenergyConfigEntry
from .entity import GoldenergyEntity

NEW_INVOICE = "new_invoice"


async def async_setup_entry(
    hass: HomeAssistant, entry: GoldenergyConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(GoldenergyNewInvoice(coordinator, a) for a in coordinator.data["accounts"])


class GoldenergyNewInvoice(GoldenergyEntity, EventEntity):
    _attr_translation_key = NEW_INVOICE
    _attr_event_types = [NEW_INVOICE]

    def __init__(self, coordinator, account: str) -> None:
        super().__init__(coordinator, account, NEW_INVOICE)
        self._last_data: dict | None = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._fire_new()  # an invoice that arrived while Home Assistant was down

    @callback
    def _handle_coordinator_update(self) -> None:
        self._fire_new()
        super()._handle_coordinator_update()

    def _fire_new(self) -> None:
        # A failed refresh re-runs the listeners with the same data: nothing new then.
        if self.coordinator.data is self._last_data:
            return
        self._last_data = self.coordinator.data
        for invoice in (self.account_data or {}).get("new_invoices", []):
            self._trigger_event(
                NEW_INVOICE,
                {"amount": invoice["amount"], "due_date": invoice["due"].isoformat() if invoice["due"] else None, "document": invoice["document"]},
            )
