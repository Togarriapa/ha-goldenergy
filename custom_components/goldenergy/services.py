"""The goldenergy.submit_reading service."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.util import dt as dt_util

from .api import ELECTRICITY, ERR_ABOVE_AVERAGE, ERR_BELOW_LAST, GAS, ApiError, ReadingRefused
from .const import DOMAIN

ATTR_DEVICE_ID = "device_id"
ATTR_ENTRY_ID = "config_entry_id"

SUBMIT_SCHEMA = vol.All(
    vol.Schema(
        {
            vol.Exclusive(ATTR_DEVICE_ID, "target"): cv.string,
            vol.Exclusive(ATTR_ENTRY_ID, "target"): cv.string,
            vol.Optional("energy", default=ELECTRICITY): vol.In([ELECTRICITY, GAS]),
            vol.Required("values"): vol.All(cv.ensure_list, [vol.All(vol.Coerce(int), vol.Range(min=0))]),
            vol.Optional("date"): cv.date,
            vol.Optional("confirm_above_average", default=False): cv.boolean,
        }
    ),
    cv.has_at_least_one_key(ATTR_DEVICE_ID, ATTR_ENTRY_ID),
)


def _error(key: str, **placeholders: Any) -> ServiceValidationError:
    return ServiceValidationError(translation_domain=DOMAIN, translation_key=key, translation_placeholders={k: str(v) for k, v in placeholders.items()})


def _target(hass: HomeAssistant, call: ServiceCall, energy: str):
    """The (coordinator, account number) the call is about."""
    entries = {e.entry_id: e for e in hass.config_entries.async_loaded_entries(DOMAIN)}
    device_id = call.data.get(ATTR_DEVICE_ID)
    if device_id:
        device = dr.async_get(hass).async_get(device_id)
        account = next((i[1] for i in (device.identifiers if device else ()) if i[0] == DOMAIN), None)
        entry = next((entries[c] for c in (device.config_entries if device else ()) if c in entries), None)
        if not account or not entry:
            raise _error("unknown_target")
        return entry.runtime_data, account
    entry = entries.get(call.data[ATTR_ENTRY_ID])
    if not entry:
        raise _error("unknown_target")
    accounts = [a for a, d in entry.runtime_data.data["accounts"].items() if energy in d["services"]]
    if len(accounts) != 1:
        raise _error("no_service" if not accounts else "ambiguous_account", energy=energy)
    return entry.runtime_data, accounts[0]


async def _submit(call: ServiceCall) -> None:
    hass = call.hass
    energy = call.data["energy"]
    coordinator, account = _target(hass, call, energy)
    acct = coordinator.data["accounts"].get(account)
    svc = acct["services"].get(energy) if acct else None
    if not svc or not svc["meter_no"]:
        raise _error("no_service", energy=energy)
    values = call.data["values"]
    if len(values) != len(svc["record_types"]):
        raise _error(
            "invalid_values",
            count=len(values),
            expected=len(svc["record_types"]),
            registers=", ".join(svc["registers"].values()),
        )
    records = [{"type": t, "value": v} for t, v in zip(svc["record_types"], values, strict=True)]
    try:
        await coordinator.client.submit_reading(
            account_no=account,
            service_no=svc["service_no"],
            energy=energy,
            meter_no=svc["meter_no"],
            day=call.data.get("date") or dt_util.now().date(),
            records=records,
            confirm_above_average=call.data["confirm_above_average"],
        )
    except ReadingRefused as err:
        if err.code == ERR_ABOVE_AVERAGE:
            raise _error("above_average") from err
        if err.code == ERR_BELOW_LAST:
            raise _error("below_last") from err
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="reading_rejected", translation_placeholders={"message": err.message or "?"}
        ) from err
    except ApiError as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="api_error", translation_placeholders={"error": str(err)}
        ) from err
    await coordinator.async_request_refresh()


def async_register_services(hass: HomeAssistant) -> None:
    hass.services.async_register(DOMAIN, "submit_reading", _submit, schema=SUBMIT_SCHEMA)
