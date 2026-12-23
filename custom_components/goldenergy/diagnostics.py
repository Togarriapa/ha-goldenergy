"""Diagnostics for Goldenergy, with personal data removed."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from . import GoldenergyConfigEntry

REDACT = {
    CONF_USERNAME, CONF_PASSWORD, "unique_id", "title",
    "cpe", "cui", "nif", "alias",
    "address", "postCode", "city", "doorNo", "email", "phone", "mobile", "name",
    "customerNo", "customer_no",
    "serial", "meter_no", "reading_meter", "serialNo", "meterNo", "meterSerialNo",
}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: GoldenergyConfigEntry) -> dict[str, Any]:
    data = entry.runtime_data.data
    return {
        "entry": async_redact_data(entry.as_dict(), REDACT),
        # Accounts are listed by position so the account numbers stay out of the report.
        "accounts": [async_redact_data(a, REDACT | {"account"}) for a in data["accounts"].values()],
        "gas_factor": data["gas_factor"],
    }
