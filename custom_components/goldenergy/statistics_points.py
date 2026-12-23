"""Turn readings and invoices into long-term statistic points. No Home Assistant imports.

A point is {"day", "state", "sum"}; the HA side stamps it at local midnight of `day`.
"""

from __future__ import annotations

from datetime import date, timedelta
import re
from typing import Any, NamedTuple

ELECTRICITY = "electricity"
GAS = "gas"
HISTORY_DAYS = 400


class Last(NamedTuple):
    """The newest point already stored for a statistic."""

    day: date
    sum: float
    state: float


class Series(NamedTuple):
    statistic_id: str
    name: str
    unit: str  # "kWh", "m³" or "EUR"
    unit_class: str | None
    readings: list[tuple[date, float]]  # (day, index) oldest first; empty for cost


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def index_points(readings: list[tuple[date, float]], last: Last | None = None) -> list[dict[str, Any]]:
    """Cumulative points from (day, meter index) pairs, one per day, oldest first.

    sum = consumption since the first reading ever imported (0 for it); a step
    where the index drops (meter change or reset) adds 0, so sum never falls.
    With `last`, only days after last.day are returned and sum carries on from it.
    """
    best: dict[date, float] = {}
    for day, value in readings:
        best[day] = max(value, best.get(day, value))
    prev = last.state if last else None
    total = last.sum if last else 0.0
    points = []
    for day in sorted(best):
        value = best[day]
        if last and day <= last.day:
            prev = value  # already stored; just the reference for the next step
            continue
        if prev is not None:
            total += max(value - prev, 0.0)
        prev = value
        points.append({"day": day, "state": round(value, 3), "sum": round(total, 3)})
    return points


def cost_points(invoices: list[dict[str, Any]], last: Last | None = None) -> list[dict[str, Any]]:
    """Each invoice's amount spread evenly over its billing period, as a running total per day.

    Overlapping periods add up, so a credit note cancels the invoice it corrects.
    shortcut: an invoice that only covers days up to last.day is never added; fine while
    invoices arrive in period order.
    """
    daily: dict[date, float] = {}
    for inv in invoices:
        start, end, amount = inv.get("period_start"), inv.get("period_end"), inv.get("amount")
        if not start or not end or end < start or amount is None:
            continue
        days = (end - start).days + 1
        for n in range(days):
            daily[start + timedelta(days=n)] = daily.get(start + timedelta(days=n), 0.0) + amount / days
    if not daily:
        return []
    first = last.day + timedelta(days=1) if last else min(daily)
    total = last.sum if last else 0.0
    points = []
    for n in range((max(daily) - first).days + 1):
        day = first + timedelta(days=n)
        total += daily.get(day, 0.0)
        points.append({"day": day, "state": round(total, 4), "sum": round(total, 4)})
    return points


def account_series(account: str, data: dict[str, Any], gas_factor: float) -> list[Series]:
    """Every statistic one account's data feeds (no cost; see `cost_statistic_id`)."""
    key = slug(account)
    series = []
    for energy, svc in data["services"].items():
        by_day: dict[int | None, list[tuple[date, float]]] = {None: []}
        for reading in svc["readings"]:
            by_day[None].append((reading["day"], sum(reading["records"].values())))
            for rtype, value in reading["records"].items():
                by_day.setdefault(rtype, []).append((reading["day"], value))
        total = sorted(by_day.pop(None))
        if energy == ELECTRICITY:
            series.append(Series(f"goldenergy:electricity_{key}", f"Goldenergy electricity {account}", "kWh", "energy", total))
            if len(svc["registers"]) > 1:  # per tariff period: vazio, ponta, cheia...
                for rtype, label in svc["registers"].items():
                    name = slug(label) or f"r{rtype}"
                    series.append(Series(f"goldenergy:electricity_{key}_{name}", f"Goldenergy electricity {label} {account}", "kWh", "energy", sorted(by_day.get(rtype, []))))
        elif energy == GAS:
            series.append(Series(f"goldenergy:gas_{key}", f"Goldenergy gas {account}", "m³", "volume", total))
            series.append(Series(f"goldenergy:gas_energy_{key}", f"Goldenergy gas energy {account}", "kWh", "energy", [(d, v * gas_factor) for d, v in total]))
    return series


def cost_statistic_id(account: str) -> str:
    return f"goldenergy:cost_{slug(account)}"


def since_statistic_id(account: str, energy: str) -> str:
    """The statistic whose newest day tells the client how far back to read."""
    return f"goldenergy:{energy}_{slug(account)}"
