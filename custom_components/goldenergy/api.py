"""Small async client for the Goldenergy customer-area API.

No Home Assistant imports, so it can be tested on its own. Endpoints and fields
come from the customer portal's own scripts (clientes.goldenergy.pt, 2026-12).
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta
from typing import Any

import aiohttp

BASE_URL = "https://api-clientes-bc.goldenergy.pt/api"
TIMEOUT = aiohttp.ClientTimeout(total=30)

# service.type values, as the portal's dashboard reads them
ELECTRICITY_TYPES = (2, 3)


class ApiError(Exception):
    """The API could not be reached or answered with an error."""


class AuthError(ApiError):
    """Login was refused."""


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

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        if self._token is None:
            await self.login()
        try:
            body = await self._request("get", path, params=params)
        except AuthError:
            await self.login()  # token expired: log in again once
            body = await self._request("get", path, params=params)
        return body.get("result")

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

    async def fetch_summary(self, today: date | None = None) -> dict[str, Any]:
        """Everything the sensors need for the newest active account."""
        result = await self._get("billingAccounts/groupedservices-list") or {}
        # Skip electric-mobility-only accounts, as the portal does.
        accounts = [
            a for a in result.get("billingAccounts") or [] if a.get("hasUtilitiesServices") is not False
        ]
        if not accounts:
            raise ApiError("no Goldenergy account found")
        # shortcut: only the newest account; add one device per account if anyone has several.
        account_no = max(accounts, key=lambda a: a.get("initDate") or "")["billingAccountNo"]

        detail = await self._get(
            "billingAccounts/groupedservices-single", {"BillingAccountNo": account_no}
        ) or {}
        docs = await self._get(
            "account-documents/calc-docs", {"BillingAccountNo": account_no, "PageSize": 12}
        )

        reading = chart = None
        service = electricity_service(detail)
        if service:
            query = {"BillingAccountNo": account_no, "ServiceNo": service["no"]}
            reading = await self._get("readings/last", query)
            begin, end = last_months(today or date.today(), 6)
            chart = await self._get(
                "consumptions/chart-info",
                {**query, "InitDate": begin.isoformat(), "EndDate": end.isoformat()},
            )

        return parse_summary(detail, docs, reading, chart)


def electricity_service(detail: dict[str, Any]) -> dict[str, Any] | None:
    services = [
        s for cpa in detail.get("consumptionPointAddresses") or [] for s in cpa.get("services") or []
    ]
    return next((s for s in services if s.get("type") in ELECTRICITY_TYPES), None)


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


def parse_summary(
    detail: dict[str, Any], docs: Any, reading: Any, chart: Any
) -> dict[str, Any]:
    items = (docs or {}).get("items") or []
    invoice = max(items, key=lambda i: i.get("postingDate") or "", default=None)  # newest
    last_reading = (reading or {}).get("reading")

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
        "balance": detail.get("balanceAmount"),
        "next_reading_date": _date(detail.get("nextReadingDate")),
        "invoices": [
            {"amount": i.get("amount"), "due": _date(i.get("dueDate")), "paid": bool(i.get("charged")),
             "document": i.get("documentNo")}
            for i in items
        ],
        "invoice_amount": invoice.get("amount") if invoice else None,
        "invoice_issued": _date(invoice.get("postingDate")) if invoice else None,
        "invoice_due": _date(invoice.get("dueDate")) if invoice else None,
        "invoice_status": (("paid" if invoice.get("charged") else "pending") if invoice else None),
        "invoice_document": invoice.get("documentNo") if invoice else None,
        "reading_date": _date(last_reading.get("date")) if last_reading else None,
        "reading_meter": last_reading.get("meterSerialNo") if last_reading else None,
        "reading_values": {
            r.get("description") or str(r.get("type")): r.get("value")
            for r in (last_reading or {}).get("records") or []
        },
        "month_kwh": month_kwh,
        "month": month,
    }
