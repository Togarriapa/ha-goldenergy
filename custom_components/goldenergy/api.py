"""Small async client for the Goldenergy customer-area API.

No Home Assistant imports, so it can be tested on its own. Endpoints and fields
come from the customer portal's own scripts (clientes.goldenergy.pt, 2026-12).
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta
import re
from typing import Any

import aiohttp

BASE_URL = "https://api-clientes-bc.goldenergy.pt/api"
TIMEOUT = aiohttp.ClientTimeout(total=30)

ELECTRICITY = "electricity"
GAS = "gas"
# service.type values, as the portal's dashboard reads them
SERVICE_TYPES = {ELECTRICITY: (2, 3), GAS: (0, 1)}
ENERGY_TYPE = {GAS: 0, ELECTRICITY: 1}  # EnergyType / energyType in the API
TARIFFS = {1: "simples", 2: "bi_horario", 3: "tri_horario"}  # shortcut: from the portal's labels, only 1 seen live

PAGE_SIZE = 50
MAX_PAGES = 10
MAX_HISTORY_DAYS = 400  # first run backfills this far back
REF_TOLERANCE = timedelta(days=3)  # how far a reading may sit from an invoice period edge
ERR_ABOVE_AVERAGE = "1"
ERR_BELOW_LAST = "2"

# Awaitable(account_no, energy) -> day of the newest statistic already stored, or None
SinceFn = Callable[[str, str], Awaitable[date | None]]


class ApiError(Exception):
    """The API could not be reached or answered with an error."""


class AuthError(ApiError):
    """Login was refused."""


class ReadingRefused(ApiError):
    """The API answered a submitted reading with hasError (HTTP 200)."""

    def __init__(self, code: str | None, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


class GoldenergyClient:
    """Logs in with client number (or NIF) and password, then reads account data."""

    def __init__(self, session: aiohttp.ClientSession, code: str, password: str) -> None:
        self._session = session
        self._code = code
        self._password = password
        self._token: str | None = None

    async def login(self) -> None:
        # The website sends a reCAPTCHA token to /rtoken; /token is the plain route without one.
        body = await self._request(
            "post", "user-auth/token", json={"code": self._code, "password": self._password}
        )
        token = (body.get("result") or {}).get("token")
        if not token:
            raise AuthError(body.get("errorCode") or "login refused")
        self._token = token

    async def _call(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        if self._token is None:
            await self.login()
        try:
            return await self._request(method, path, **kwargs)
        except AuthError:
            await self.login()  # token expired: log in again once
            return await self._request(method, path, **kwargs)

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        return (await self._call("get", path, params=params)).get("result")

    async def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {self._token}"} if self._token else {}
        try:
            async with self._session.request(
                method, f"{BASE_URL}/{path}", headers=headers, timeout=TIMEOUT, **kwargs
            ) as resp:
                if resp.status in (401, 403):
                    raise AuthError(f"{path}: HTTP {resp.status}")
                if resp.status != 200:
                    raise ApiError(f"{path}: HTTP {resp.status}")
                return await resp.json(content_type=None) or {}
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise ApiError(f"{path}: {err}") from err

    async def fetch_data(self, since: SinceFn, today: date | None = None) -> dict[str, Any]:
        """Everything the entities need, for every account that has gas or electricity."""
        today = today or date.today()
        result = await self._get("billingAccounts/groupedservices-list") or {}
        # Skip electric-mobility-only accounts, as the portal does.
        accounts = [
            a for a in result.get("billingAccounts") or [] if a.get("hasUtilitiesServices") is not False
        ]
        if not accounts:
            raise ApiError("no Goldenergy account found")
        # Ended contracts stay in the list; keep them only if nothing else is left.
        live = [a for a in accounts if not (_date(a.get("endDate")) or today) < today]
        live = live or [max(accounts, key=lambda a: a.get("initDate") or "")]
        return {
            "accounts": {
                a["billingAccountNo"]: await self._fetch_account(a["billingAccountNo"], since, today)
                for a in live
            }
        }

    async def _fetch_account(self, account_no: str, since: SinceFn, today: date) -> dict[str, Any]:
        detail = await self._get(
            "billingAccounts/groupedservices-single", {"BillingAccountNo": account_no}
        ) or {}
        docs = await self._get(
            "account-documents/calc-docs", {"BillingAccountNo": account_no, "PageSize": PAGE_SIZE}
        )
        invoices = parse_invoices(docs)
        # The newest invoice's price needs readings back to its period start.
        priced = next((i for i in invoices if i["amount"] and i["period_start"]), None)

        services: dict[str, dict[str, Any]] = {}
        chart = None
        # shortcut: one service per energy (the first); extend if an account ever holds two meters of one kind.
        for service in account_services(detail):
            energy = service_energy(service)
            if energy is None or energy in services:
                continue
            query = {"BillingAccountNo": account_no, "ServiceNo": service["no"]}
            full = await self._get("services/single", query) or {}
            wanted = await since(account_no, energy)
            if priced:
                edge = priced["period_start"] - REF_TOLERANCE
                wanted = min(wanted, edge) if wanted else edge
            readings = await self._readings(query, energy, wanted, today)
            services[energy] = parse_service(energy, service["no"], full, readings)
            if energy == ELECTRICITY:
                begin, end = last_months(today, 6)
                chart = await self._get(
                    "consumptions/chart-info",
                    {**query, "InitDate": begin.isoformat(), "EndDate": end.isoformat()},
                )
        return parse_summary(detail, docs, services, chart, today)

    async def _readings(
        self, query: dict[str, Any], energy: str, wanted: date | None, today: date
    ) -> list[dict[str, Any]]:
        """Readings newest first, paged back to `wanted` (default: the history cap)."""
        floor = today - timedelta(days=MAX_HISTORY_DAYS)
        wanted = max(wanted or floor, floor)
        items: list[dict[str, Any]] = []
        for index in range(MAX_PAGES):
            page = await self._get(
                "readings/pagelist",
                {**query, "EnergyType": ENERGY_TYPE[energy], "PageSize": PAGE_SIZE, "PageIndex": index},
            ) or {}
            batch = page.get("items") or []
            items += batch
            oldest = _date(batch[-1].get("date")) if batch else None
            if not batch or len(batch) < PAGE_SIZE or (oldest and oldest <= wanted):
                break
        return parse_readings(items, energy)

    async def submit_reading(
        self,
        *,
        account_no: str,
        service_no: str,
        energy: str,
        meter_no: str,
        day: date,
        records: list[dict[str, int]],
        confirm_above_average: bool = False,
    ) -> None:
        """Communicate a meter reading; raises ReadingRefused when the API says no."""
        body = reading_body(account_no, service_no, energy, meter_no, day, records, confirm_above_average)
        check_reading_response(await self._call("post", "readings/communication", json=body))


def reading_body(
    account_no: str,
    service_no: str,
    energy: str,
    meter_no: str,
    day: date,
    records: list[dict[str, int]],
    confirm_above_average: bool = False,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "billingAccountNo": account_no,
        "ServiceNo": service_no,
        "bcServiceType": ENERGY_TYPE[energy],
        "reading": {
            "energyType": ENERGY_TYPE[energy],
            "meterNo": meter_no,
            "date": day.isoformat(),
            "records": records,
        },
    }
    if confirm_above_average:
        body["ignoreAboveAverageConsumptionValidation"] = True
    return body


def check_reading_response(envelope: dict[str, Any]) -> None:
    """A refusal is HTTP 200 with hasError: code "1" above average, "2" below the last reading."""
    if not envelope.get("hasError"):
        return
    code = envelope.get("errorCode")
    raise ReadingRefused(
        None if code is None else str(code),
        " ".join(str(envelope.get("message") or "").split()),  # messages are padded with odd spaces
    )


def account_services(detail: dict[str, Any]) -> list[dict[str, Any]]:
    return [s for cpa in detail.get("consumptionPointAddresses") or [] for s in cpa.get("services") or []]


def service_energy(service: dict[str, Any]) -> str | None:
    return next((e for e, types in SERVICE_TYPES.items() if service.get("type") in types), None)


def last_months(today: date, count: int) -> tuple[date, date]:
    """First and last day of the `count` full months before `today`'s month (as the portal asks)."""
    end = today.replace(day=1) - timedelta(days=1)
    month = end.month - count + 1
    year = end.year + (month - 1) // 12
    return date(year, (month - 1) % 12 + 1, 1), end


def _date(value: Any) -> date | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date()
    except ValueError:
        return None


def invoice_summary(invoice: dict[str, Any]) -> str:
    """Calendar title, e.g. 'Goldenergy invoice €12.34 (unpaid)'."""
    amount = invoice.get("amount")
    money = f" €{amount:.2f}" if amount is not None else ""
    return f"Goldenergy invoice{money} ({'paid' if invoice.get('paid') else 'unpaid'})"


def parse_power(text: Any) -> float | None:
    """'1,15 kVA' -> 1.15"""
    match = re.search(r"\d+(?:[.,]\d+)?", str(text or ""))
    return float(match.group().replace(",", ".")) if match else None


def tariff_name(tariff_type: Any) -> str | None:
    """simples / bi_horario / tri_horario, or None for a code not seen before."""
    return TARIFFS.get(tariff_type)


def parse_invoices(docs: Any) -> list[dict[str, Any]]:
    """Invoices newest first (by posting date)."""
    invoices = [
        {
            "amount": i.get("amount"),
            "remaining": i.get("remainingAmount") or 0,
            "due": _date(i.get("dueDate")),
            "posted": _date(i.get("postingDate")),
            "paid": bool(i.get("charged")),
            "document": i.get("documentNo"),
            "period_start": _date(i.get("billingPeriodInitDate")),
            "period_end": _date(i.get("billingPeriodEndDate")),
        }
        for i in (docs or {}).get("items") or []
    ]
    return sorted(invoices, key=lambda i: i["posted"] or date.min, reverse=True)


def amount_owed(invoices: list[dict[str, Any]]) -> float:
    return round(sum(i["remaining"] for i in invoices if not i["paid"]), 2)


def billed_last_12_months(invoices: list[dict[str, Any]], today: date) -> float:
    since = today - timedelta(days=365)
    return round(sum(i["amount"] or 0 for i in invoices if i["posted"] and i["posted"] > since), 2)


def parse_readings(items: list[dict[str, Any]], energy: str) -> list[dict[str, Any]]:
    """One reading per day (the highest), newest first; cancelled ones dropped."""
    by_day: dict[date, dict[str, Any]] = {}
    for item in items:
        day = _date(item.get("date"))
        records = {
            r["type"]: r["value"]
            for r in item.get("records") or []
            if r.get("type") is not None and r.get("value") is not None
        }
        if item.get("cancelled") or not day or not records:
            continue
        reading = {
            "day": day,
            "meter_no": item.get("meterNo"),
            "serial": item.get("meterSerialNo"),
            "records": records,
            "labels": {
                r["type"]: register_label(energy, r["type"], r.get("description"))
                for r in item.get("records") or []
                if r.get("type") in records
            },
        }
        if day not in by_day or sum(records.values()) > sum(by_day[day]["records"].values()):
            by_day[day] = reading
    return sorted(by_day.values(), key=lambda r: r["day"], reverse=True)


def register_label(energy: str, record_type: int, description: Any = None) -> str:
    return str(description or "").strip() or ("Gas" if energy == GAS else f"R{record_type}")


def consumption_since_previous(readings: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Difference between the newest two readings of the same meter; None if it went backwards."""
    if len(readings) < 2 or readings[0]["meter_no"] != readings[1]["meter_no"]:
        return None
    new, old = readings[0], readings[1]
    per_register = {t: v - old["records"][t] for t, v in new["records"].items() if t in old["records"]}
    total = sum(per_register.values())
    if not per_register or total < 0 or min(per_register.values()) < 0:
        return None
    return {"total": total, "registers": per_register, "start": old["day"], "end": new["day"]}


def consumption_between(readings: list[dict[str, Any]], start: date, end: date) -> float | None:
    """Index difference between the readings nearest `start` and `end` (same meter), else None."""

    def nearest(day: date) -> dict[str, Any] | None:
        close = [r for r in readings if abs(r["day"] - day) <= REF_TOLERANCE]
        return min(close, key=lambda r: abs(r["day"] - day), default=None)

    first, last = nearest(start), nearest(end)
    if not first or not last or first["meter_no"] != last["meter_no"] or last["day"] <= first["day"]:
        return None
    diff = sum(last["records"].values()) - sum(first["records"].values())
    return diff if diff >= 0 else None


def price_per_kwh(invoices: list[dict[str, Any]], electricity: dict[str, Any] | None) -> float | None:
    """Newest positive invoice's amount over the kWh read in its billing period.

    Readings are taken to be the index at the start of their date, so a period
    ending on day E is measured to E+1.
    """
    invoice = next((i for i in invoices if (i["amount"] or 0) > 0 and i["period_start"] and i["period_end"]), None)
    if not invoice or not electricity:
        return None
    kwh = consumption_between(
        electricity["readings"], invoice["period_start"], invoice["period_end"] + timedelta(days=1)
    )
    return round(invoice["amount"] / kwh, 4) if kwh else None


def parse_service(energy: str, service_no: str, detail: dict[str, Any], readings: list[dict[str, Any]]) -> dict[str, Any]:
    block = detail.get(energy) or {}
    meter = block.get("meter") or {}
    last = readings[0] if readings else None
    record_types = list(meter.get("recordTypes") or (last["records"] if last else []))
    labels = {t: (last or {}).get("labels", {}).get(t) or register_label(energy, t) for t in record_types}
    return {
        "energy": energy,
        "service_no": service_no,
        "meter_no": meter.get("meterNo") or (last or {}).get("meter_no"),
        "serial": meter.get("serialNo"),
        "record_types": record_types,
        "registers": labels,
        "smart_meter": meter.get("smartMeter"),
        "power_kva": parse_power(block.get("power")),
        "tariff": tariff_name(block.get("tariffType")),
        "tariff_cycle": block.get("cycle"),
        "readings": readings,
        "last": last,
        "index_total": sum(last["records"].values()) if last else None,
        "consumption": consumption_since_previous(readings),
    }


def parse_summary(
    detail: dict[str, Any],
    docs: Any,
    services: dict[str, dict[str, Any]],
    chart: Any,
    today: date,
) -> dict[str, Any]:
    invoices = parse_invoices(docs)
    invoice = invoices[0] if invoices else None  # newest
    electricity = services.get(ELECTRICITY)
    last_reading = electricity["last"] if electricity else None

    month_kwh = month = None
    chart_items = sorted((chart or {}).get("items") or [], key=lambda i: i.get("date") or "")
    for item in reversed(chart_items):
        energies = [e for e in item.get("energies") or [] if e.get("energyType") != 0]  # 0 = gas
        meters = [m for e in energies for m in e.get("meters") or []]
        if meters:
            month_kwh = sum((m.get("realKWh") or 0) + (m.get("estimatedKWH") or 0) for m in meters)
            month = _date(item.get("date"))
            break

    return {
        "account": detail.get("billingAccountNo"),
        "services": services,
        "balance": detail.get("balanceAmount"),
        "next_reading_date": _date(detail.get("nextReadingDate")),
        "invoices": invoices,
        "invoice_amount": invoice["amount"] if invoice else None,
        "invoice_issued": invoice["posted"] if invoice else None,
        "invoice_due": invoice["due"] if invoice else None,
        "invoice_status": (("paid" if invoice["paid"] else "pending") if invoice else None),
        "invoice_document": invoice["document"] if invoice else None,
        "amount_owed": amount_owed(invoices) if docs is not None else None,
        "billed_12m": billed_last_12_months(invoices, today) if docs is not None else None,
        # An invoice covering gas and electricity cannot be priced per kWh of one of them.
        "price_per_kwh": price_per_kwh(invoices, electricity) if len(services) == 1 else None,
        "reading_date": last_reading["day"] if last_reading else None,
        "reading_meter": last_reading["serial"] if last_reading else None,
        "reading_values": {
            last_reading["labels"][t]: v for t, v in last_reading["records"].items()
        } if last_reading else {},
        "month_kwh": month_kwh,
        "month": month,
    }
