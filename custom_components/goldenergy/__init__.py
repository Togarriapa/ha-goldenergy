"""Goldenergy customer-area data in Home Assistant."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .coordinator import GoldenergyCoordinator
from .services import async_register_services

PLATFORMS = [Platform.BINARY_SENSOR, Platform.CALENDAR, Platform.EVENT, Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type GoldenergyConfigEntry = ConfigEntry[GoldenergyCoordinator]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async_register_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: GoldenergyConfigEntry) -> bool:
    coordinator = GoldenergyCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    accounts = set(coordinator.data["accounts"])

    @callback
    def reload_on_new_account() -> None:
        # Entities are made per account at setup, so a new account needs a reload.
        if set(coordinator.data["accounts"]) != accounts:
            hass.config_entries.async_schedule_reload(entry.entry_id)

    entry.async_on_unload(coordinator.async_add_listener(reload_on_new_account))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: GoldenergyConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
