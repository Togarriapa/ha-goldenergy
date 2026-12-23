"""Shared base for the Goldenergy entities of one billing account."""

from __future__ import annotations

from typing import Any

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import GoldenergyCoordinator


class GoldenergyEntity(CoordinatorEntity[GoldenergyCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: GoldenergyCoordinator, account: str, unique_suffix: str) -> None:
        super().__init__(coordinator)
        self.account = account
        self._attr_unique_id = f"{account}_{unique_suffix}"  # same scheme as 0.2.0
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, account)},
            name=f"Goldenergy {account}",
            manufacturer="Goldenergy",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def account_data(self) -> dict[str, Any] | None:
        return self.coordinator.data["accounts"].get(self.account)

    @property
    def available(self) -> bool:
        return super().available and self.account_data is not None
