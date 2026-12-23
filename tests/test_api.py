"""Offline checks for api.py: parsing, money maths, tariff mapping, reading submission.

Run: python tests/test_api.py  (needs aiohttp installed, nothing else; also works under pytest)
"""

import asyncio
from datetime import date
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))
# append: calendar.py in the package must not shadow the stdlib module
sys.path.append(str(Path(__file__).resolve().parents[1] / "custom_components" / "goldenergy"))

from _run import run_all  # noqa: E402
import api  # noqa: E402
from api import (  # noqa: E402
    GoldenergyClient, ReadingRefused, amount_owed, billed_last_12_months, check_reading_response,
    consumption_between, consumption_since_previous, invoice_summary, last_months, parse_invoices,
    parse_power, parse_readings, parse_service, parse_summary, price_per_kwh, reading_body, tariff_name,
)

TODAY = date(2026, 12, 23)


def _items(days_values, meter="CNTELE0000001"):
    """Readings newest first, one per (iso day, [vazio, ponta, cheia])."""
    return [
        {
            "date": f"{d}T00:00:00", "cancelled": False, "meterNo": meter, "meterSerialNo": "SERIAL1",
            "records": [
                {"type": t, "description": n, "value": v, "unitOfMeasure": "kWh"}
                for t, n, v in zip((2, 4, 5), ("Vazio", "Ponta", "Cheia"), vals)
            ],
        }
        for d, vals in days_values
    ]


# Shapes as the customer portal returns them (values made up).
ELEC_READINGS = _items([
    ("2026-12-15", (30, 30, 50)), ("2026-12-14", (30, 30, 50)), ("2026-12-07", (20, 20, 40)),
    ("2026-12-06", (19, 19, 39)), ("2026-11-06", (0, 0, 0)),
])
ELEC_DETAIL = {
    "electricity": {
        "power": "1,15 kVA", "tariffType": 1, "cycle": 0,
        "meter": {"meterNo": "CNTELE0000001", "serialNo": "SERIAL1", "recordTypes": [2, 4, 5], "smartMeter": True},
    }
}
GAS_DETAIL = {
    "gas": {"energyType": 0, "escalao": "1", "meter": {"meterNo": "CNTGAS0000001", "serialNo": "G1", "recordTypes": [0]}}
}
GAS_READINGS = [
    {"date": "2026-12-01T00:00:00", "meterNo": "CNTGAS0000001", "records": [{"type": 0, "description": "", "value": 130}]},
    {"date": "2026-11-01T00:00:00", "meterNo": "CNTGAS0000001", "records": [{"type": 0, "description": "", "value": 100}]},
]
DOCS = {"items": [
    {"amount": 9.41, "remainingAmount": 9.41, "postingDate": "2026-12-08T00:00:00", "dueDate": "2026-12-31T00:00:00",
     "charged": False, "documentNo": "DR0000002", "billingPeriodInitDate": "2026-11-06T00:00:00", "billingPeriodEndDate": "2026-12-05T00:00:00"},
    {"amount": 8.45, "remainingAmount": 0, "postingDate": "2026-11-08T00:00:00", "dueDate": "2026-12-01T00:00:00",
     "charged": True, "documentNo": "DR0000001", "billingPeriodInitDate": "2026-10-06T00:00:00", "billingPeriodEndDate": "2026-11-05T00:00:00"},
    {"amount": 7.0, "remainingAmount": 0, "postingDate": "2025-11-08T00:00:00", "dueDate": "2025-12-01T00:00:00",
     "charged": True, "documentNo": "DR0000000", "billingPeriodInitDate": "2025-10-06T00:00:00", "billingPeriodEndDate": "2025-11-05T00:00:00"},
]}
CHART = {"items": [
    {"date": "2026-10-01T00:00:00", "energies": [{"energyType": 1, "meters": [{"realKWh": 50, "estimatedKWH": 0}]}]},
    {"date": "2026-11-01T00:00:00", "energies": [
        {"energyType": 0, "meters": [{"realM3": 7, "estimatedM3": 0}]},
        {"energyType": 1, "meters": [{"realKWh": 40, "estimatedKWH": 5}]},
    ]},
]}


def _elec():
    return parse_service("electricity", "S0000000001", ELEC_DETAIL, parse_readings(ELEC_READINGS, "electricity"))


def test_dates_and_helpers():
    assert last_months(date(2026, 12, 23), 6) == (date(2026, 6, 1), date(2026, 11, 30))
    assert last_months(date(2027, 3, 2), 6) == (date(2026, 9, 1), date(2027, 2, 28))
    assert parse_power("1,15 kVA") == 1.15 and parse_power("6.9 kVA") == 6.9 and parse_power(None) is None
    assert invoice_summary({"amount": 9.41, "paid": False}) == "Goldenergy invoice €9.41 (unpaid)"
    assert invoice_summary({"amount": None, "paid": True}) == "Goldenergy invoice (paid)"


def test_tariff_mapping():
    assert [tariff_name(i) for i in (1, 2, 3)] == ["simples", "bi_horario", "tri_horario"]
    assert tariff_name(9) is None and tariff_name(None) is None
    assert _elec()["tariff"] == "simples" and _elec()["power_kva"] == 1.15 and _elec()["tariff_cycle"] == 0


def test_service_types():
    assert api.service_energy({"type": 2}) == api.service_energy({"type": 3}) == "electricity"
    assert api.service_energy({"type": 1}) == "gas" and api.service_energy({"type": 9}) is None


def test_readings_and_consumption():
    svc = _elec()
    assert svc["record_types"] == [2, 4, 5] and svc["registers"] == {2: "Vazio", 4: "Ponta", 5: "Cheia"}
    assert svc["index_total"] == 110 and svc["meter_no"] == "CNTELE0000001"
    c = svc["consumption"]  # Dec 15 vs Dec 14 is the newest pair
    assert c["total"] == 0 and c["start"] == date(2026, 12, 14) and c["end"] == date(2026, 12, 15)
    # cancelled readings and a duplicate day are dropped
    raw = ELEC_READINGS[:1] + [{**ELEC_READINGS[0], "cancelled": True}] + _items([("2026-12-15", (1, 1, 1))])
    assert len(parse_readings(raw, "electricity")) == 1
    r = parse_readings(ELEC_READINGS, "electricity")
    assert consumption_since_previous(r[1:])["total"] == 30
    # a meter swap gives no figure
    swapped = parse_readings(_items([("2026-12-02", (1, 1, 1))], meter="OTHER") + _items([("2026-12-01", (9, 9, 9))]), "electricity")
    assert consumption_since_previous(swapped) is None


def test_gas_service():
    svc = parse_service("gas", "S0000000002", GAS_DETAIL, parse_readings(GAS_READINGS, "gas"))
    assert svc["record_types"] == [0] and svc["registers"] == {0: "Gas"} and svc["index_total"] == 130
    assert svc["consumption"]["total"] == 30 and svc["tariff"] is None and svc["power_kva"] is None


def test_money_maths():
    inv = parse_invoices(DOCS)
    assert [i["document"] for i in inv] == ["DR0000002", "DR0000001", "DR0000000"]  # newest first
    assert amount_owed(inv) == 9.41
    assert amount_owed([{"paid": False, "remaining": 1.1}, {"paid": False, "remaining": 2.2}, {"paid": True, "remaining": 5}]) == 3.3
    assert billed_last_12_months(inv, TODAY) == 17.86  # the 2025-11-08 invoice is older than a year
    assert amount_owed([]) == 0 and billed_last_12_months([], TODAY) == 0


def test_price_per_kwh():
    inv = parse_invoices(DOCS)
    elec = _elec()
    # period Nov 6 .. Dec 5 -> readings nearest Nov 6 (0) and Dec 6 (77): 9.41 / 77
    assert consumption_between(elec["readings"], date(2026, 11, 6), date(2026, 12, 6)) == 77
    assert price_per_kwh(inv, elec) == round(9.41 / 77, 4)
    assert price_per_kwh(inv, None) is None
    assert price_per_kwh(inv, {**elec, "readings": elec["readings"][:2]}) is None  # readings do not reach the period
    assert price_per_kwh([{**inv[0], "amount": 0}], elec) is None


def test_parse_summary():
    s = parse_summary({"billingAccountNo": "CG0000001", "balanceAmount": 9.41, "nextReadingDate": "2027-01-05T00:00:00"},
                      DOCS, {"electricity": _elec()}, CHART, TODAY)
    assert s["account"] == "CG0000001" and s["balance"] == 9.41
    assert s["invoice_amount"] == 9.41 and s["invoice_status"] == "pending" and s["invoice_document"] == "DR0000002"
    assert s["invoice_due"] == date(2026, 12, 31) and s["next_reading_date"] == date(2027, 1, 5)
    assert s["reading_values"] == {"Vazio": 30, "Ponta": 30, "Cheia": 50} and s["reading_meter"] == "SERIAL1"
    assert s["month_kwh"] == 45 and s["month"] == date(2026, 11, 1)  # gas (energyType 0) left out
    assert s["amount_owed"] == 9.41 and s["billed_12m"] == 17.86 and s["price_per_kwh"] == round(9.41 / 77, 4)
    # gas and electricity on one account: no single price per kWh
    gas = parse_service("gas", "S2", GAS_DETAIL, parse_readings(GAS_READINGS, "gas"))
    both = parse_summary({"billingAccountNo": "X"}, DOCS, {"electricity": _elec(), "gas": gas}, None, TODAY)
    assert both["price_per_kwh"] is None and set(both["services"]) == {"electricity", "gas"}
    empty = parse_summary({"billingAccountNo": "X"}, None, {}, None, TODAY)
    assert empty["invoice_status"] is None and empty["month_kwh"] is None and empty["reading_values"] == {}
    assert empty["amount_owed"] is None and empty["billed_12m"] is None and empty["services"] == {}


# --- client against a fake session -------------------------------------------------------------

class _Resp:
    def __init__(self, status, body):
        self.status, self._body = status, body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def json(self, content_type=None):
        return self._body


class FakeSession:
    """Answers by path; `routes[path]` is a result, or a callable(params) -> result."""

    def __init__(self, routes, post_envelope=None):
        self.routes, self.post_envelope, self.calls = routes, post_envelope, []

    def request(self, method, url, headers=None, timeout=None, json=None, params=None):
        path = url.split("/api/", 1)[1]
        self.calls.append((method, path, json, params))
        if path == "user-auth/token":
            return _Resp(200, {"result": {"token": "t"}})
        if method == "post":
            return _Resp(200, self.post_envelope)
        route = self.routes[path]
        return _Resp(200, {"result": route(params) if callable(route) else route})


def _account(no, services):
    return {"billingAccountNo": no, "initDate": "2025-11-06T00:00:00", "endDate": None, "hasUtilitiesServices": True,
            "consumptionPointAddresses": [{"services": services}]}


def test_fetch_multi_account_with_gas():
    routes = {
        "billingAccounts/groupedservices-list": {"billingAccounts": [
            _account("CG0000001", [{"no": "S0000000001", "type": 2}]),
            _account("CG0000002", [{"no": "S0000000002", "type": 2}, {"no": "S0000000003", "type": 1}]),
            {**_account("CG0000003", []), "hasUtilitiesServices": False},  # e-mobility only
            {**_account("CG0000004", [{"no": "S0000000009", "type": 2}]), "endDate": "2026-01-01T00:00:00"},  # ended
        ]},
        "billingAccounts/groupedservices-single": lambda p: {
            "billingAccountNo": p["BillingAccountNo"], "balanceAmount": 0,
            "consumptionPointAddresses": [{"services": [{"no": "S0000000001", "type": 2}] if p["BillingAccountNo"] == "CG0000001"
                                           else [{"no": "S0000000002", "type": 2}, {"no": "S0000000003", "type": 1}]}],
        },
        "account-documents/calc-docs": DOCS,
        "services/single": lambda p: ELEC_DETAIL if p["ServiceNo"] != "S0000000003" else GAS_DETAIL,
        "readings/pagelist": lambda p: {"items": ELEC_READINGS if p["EnergyType"] == 1 else GAS_READINGS},
        "consumptions/chart-info": CHART,
    }
    session = FakeSession(routes)

    async def since(account, energy):
        return None

    data = asyncio.run(GoldenergyClient(session, "u", "p").fetch_data(since, TODAY))
    assert list(data["accounts"]) == ["CG0000001", "CG0000002"]
    assert set(data["accounts"]["CG0000001"]["services"]) == {"electricity"}  # no gas entities
    assert set(data["accounts"]["CG0000002"]["services"]) == {"electricity", "gas"}
    gas_calls = [c for c in session.calls if c[1] == "readings/pagelist" and c[3]["EnergyType"] == 0]
    assert len(gas_calls) == 1 and gas_calls[0][3]["ServiceNo"] == "S0000000003"


def test_reading_pages_stop_at_wanted_day():
    pages = []

    def page(p):
        pages.append(p["PageIndex"])
        base = date(2026, 12, 22).toordinal() - p["PageIndex"] * 50
        return {"items": [{"date": f"{date.fromordinal(base - n).isoformat()}T00:00:00", "meterNo": "M", "records": [{"type": 1, "value": base - n}]} for n in range(50)]}

    client = GoldenergyClient(FakeSession({"readings/pagelist": page}), "u", "p")
    got = asyncio.run(client._readings({}, "electricity", date(2026, 12, 1), TODAY))
    assert pages == [0] and len(got) == 50  # day 50 back is older than the wanted day: one page enough
    pages.clear()
    got = asyncio.run(client._readings({}, "electricity", date(2026, 9, 1), TODAY))
    assert pages == [0, 1, 2] and len(got) == 150  # needs three pages to reach September
    pages.clear()
    asyncio.run(client._readings({}, "electricity", None, TODAY))
    assert pages[-1] == 7  # 400 days back at 50 per page


def test_submit_reading_body_and_errors():
    body = reading_body("CG0000001", "S0000000001", "electricity", "CNTELE0000001", date(2026, 12, 23),
                        [{"type": 2, "value": 1}, {"type": 4, "value": 2}], False)
    assert body == {
        "billingAccountNo": "CG0000001", "ServiceNo": "S0000000001", "bcServiceType": 1,
        "reading": {"energyType": 1, "meterNo": "CNTELE0000001", "date": "2026-12-23",
                    "records": [{"type": 2, "value": 1}, {"type": 4, "value": 2}]},
    }
    gas = reading_body("CG0000002", "S0000000003", "gas", "CNTGAS0000001", date(2026, 12, 23), [{"type": 0, "value": 5}], True)
    assert gas["bcServiceType"] == 0 and gas["ignoreAboveAverageConsumptionValidation"] is True

    check_reading_response({"hasError": False})
    for code, expect in (("1", "1"), (2, "2"), (None, None)):
        try:
            check_reading_response({"hasError": True, "errorCode": code, "message": "a  b\u00a0c"})
        except ReadingRefused as err:
            assert err.code == expect and err.message == "a b c"
        else:
            raise AssertionError("no error raised")

    for envelope, code in (({"hasError": False, "result": True}, "ok"), ({"hasError": True, "errorCode": "1", "message": "m"}, "1")):
        session = FakeSession({}, post_envelope=envelope)
        client = GoldenergyClient(session, "u", "p")
        call = client.submit_reading(account_no="CG0000001", service_no="S0000000001", energy="electricity",
                                     meter_no="CNTELE0000001", day=date(2026, 12, 23), records=[{"type": 2, "value": 1}])
        if code == "ok":
            asyncio.run(call)
        else:
            try:
                asyncio.run(call)
            except ReadingRefused as err:
                assert err.code == "1"
            else:
                raise AssertionError("no error raised")
        sent = [c for c in session.calls if c[1] == "readings/communication"]
        assert len(sent) == 1 and sent[0][0] == "post" and sent[0][2]["ServiceNo"] == "S0000000001"


if __name__ == "__main__":
    run_all(globals())
