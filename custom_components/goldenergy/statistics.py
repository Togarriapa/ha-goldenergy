"""Import readings and invoices as external long-term statistics (Energy dashboard)."""

from __future__ import annotations

from datetime import date
import logging
from typing import Any

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import StatisticData, StatisticMeanType, StatisticMetaData
from homeassistant.components.recorder.statistics import async_add_external_statistics, get_last_statistics
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .statistics_points import Last, account_series, cost_points, cost_statistic_id, index_points, since_statistic_id

_LOGGER = logging.getLogger(__name__)


async def async_last(hass: HomeAssistant, statistic_id: str) -> Last | None:
    rows = await get_instance(hass).async_add_executor_job(
        get_last_statistics, hass, 1, statistic_id, True, {"state", "sum"}
    )
    row = (rows.get(statistic_id) or [None])[0]
    if not row or row.get("sum") is None:
        return None
    start = row["start"]
    start = start if hasattr(start, "astimezone") else dt_util.utc_from_timestamp(start)
    return Last(dt_util.as_local(start).date(), float(row["sum"]), float(row.get("state") or 0))


async def async_last_day(hass: HomeAssistant, account: str, energy: str) -> date | None:
    last = await async_last(hass, since_statistic_id(account, energy))
    return last.day if last else None


def _metadata(statistic_id: str, name: str, unit: str, unit_class: str | None) -> StatisticMetaData:
    return StatisticMetaData(
        has_sum=True,
        mean_type=StatisticMeanType.NONE,
        name=name,
        source=DOMAIN,
        statistic_id=statistic_id,
        unit_class=unit_class,
        unit_of_measurement=unit,
    )


def _stats(points: list[dict[str, Any]]) -> list[StatisticData]:
    # Midnight local time is hourly aligned in UTC for Portugal's whole-hour offsets.
    return [
        StatisticData(start=dt_util.start_of_local_day(p["day"]), state=p["state"], sum=p["sum"])
        for p in points
    ]


async def async_import(hass: HomeAssistant, data: dict[str, Any], gas_factor: float) -> None:
    """Add the points newer than what is stored; safe to run on every refresh."""
    for account, acct in data["accounts"].items():
        for series in account_series(account, acct, gas_factor):
            points = index_points(series.readings, await async_last(hass, series.statistic_id))
            if points:
                async_add_external_statistics(
                    hass, _metadata(series.statistic_id, series.name, series.unit, series.unit_class), _stats(points)
                )
        cost_id = cost_statistic_id(account)
        points = cost_points(acct["invoices"], await async_last(hass, cost_id))
        if points:
            async_add_external_statistics(
                hass, _metadata(cost_id, f"Goldenergy cost {account}", "EUR", None), _stats(points)
            )
