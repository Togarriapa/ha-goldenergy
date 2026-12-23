"""One coordinator for the whole config entry: every account, statistics and new-invoice tracking."""

from __future__ import annotations

from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import ApiError, AuthError, GoldenergyClient
from .const import CONF_GAS_FACTOR, DEFAULT_GAS_FACTOR, DOMAIN
from .statistics import async_import, async_last_day

_LOGGER = logging.getLogger(__name__)
SEEN_LIMIT = 200  # document numbers remembered per account


class GoldenergyCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(hours=6),  # bills change a few times a month, readings daily
        )
        self.client = GoldenergyClient(
            async_get_clientsession(hass), entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD]
        )
        self.gas_factor = float(entry.options.get(CONF_GAS_FACTOR, DEFAULT_GAS_FACTOR))
        self._store = Store[dict[str, list[str]]](hass, 1, f"{DOMAIN}.{entry.entry_id}.seen")
        self._seen: dict[str, list[str]] | None = None  # account -> invoice document numbers already announced

    async def _async_setup(self) -> None:
        self._seen = await self._store.async_load() or {}

    async def _async_update_data(self) -> dict[str, Any]:
        async def since(account: str, energy: str):
            return await async_last_day(self.hass, account, energy)

        try:
            data = await self.client.fetch_data(since)
        except AuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except ApiError as err:
            raise UpdateFailed(str(err)) from err

        data["gas_factor"] = self.gas_factor
        self._track_invoices(data)
        try:
            await async_import(self.hass, data, self.gas_factor)
        except Exception:  # noqa: BLE001 - statistics must never take the sensors down
            _LOGGER.exception("Importing Goldenergy statistics failed")
        return data

    def _track_invoices(self, data: dict[str, Any]) -> None:
        """Put the invoices not seen before in acct['new_invoices'] (none for an account's first load)."""
        assert self._seen is not None
        for account, acct in data["accounts"].items():
            docs = [i["document"] for i in acct["invoices"] if i["document"]]
            known = self._seen.get(account)
            acct["new_invoices"] = (
                [] if known is None
                else [i for i in reversed(acct["invoices"]) if i["document"] and i["document"] not in known]
            )
            self._seen[account] = list(dict.fromkeys(docs + (known or [])))[:SEEN_LIMIT]
        self._store.async_delay_save(lambda: self._seen, 1)
