"""Self-check for the parts of api.py that do not need the network.

Run: python tests/test_api.py  (needs aiohttp installed, nothing else)
"""

from datetime import date
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "goldenergy"))

from api import electricity_service, last_months, parse_summary  # noqa: E402

# Shapes as the customer portal reads them (values made up).
DETAIL = {
    "billingAccountNo": "CG0000001",
    "balanceAmount": 9.41,
    "nextReadingDate": "2027-01-05T00:00:00",
    "consumptionPointAddresses": [
        {"services": [{"no": "GAS1", "type": 0}, {"no": "EL1", "type": 2}]}
    ],
}
DOCS = {"items": [{"amount": 9.41, "postingDate": "2026-12-08T00:00:00", "dueDate": "2026-12-31T00:00:00", "charged": False, "documentNo": 123}]}
READING = {"reading": {"date": "2026-12-15T00:00:00", "meterSerialNo": "M1", "records": [{"type": 1, "description": "Vazio", "value": 3}, {"type": 2, "description": "Ponta", "value": 3}]}}
CHART = {"items": [
    {"date": "2026-10-01T00:00:00", "energies": [{"energyType": 1, "meters": [{"realKWh": 50, "estimatedKWH": 0}]}]},
    {"date": "2026-11-01T00:00:00", "energies": [
        {"energyType": 0, "meters": [{"realM3": 7, "estimatedM3": 0}]},
        {"energyType": 1, "meters": [{"realKWh": 40, "estimatedKWH": 5}]},
    ]},
]}

assert electricity_service(DETAIL)["no"] == "EL1"
assert last_months(date(2026, 12, 23), 6) == (date(2026, 6, 1), date(2026, 11, 30))
assert last_months(date(2027, 3, 2), 6) == (date(2026, 9, 1), date(2027, 2, 28))

s = parse_summary(DETAIL, DOCS, READING, CHART)
assert s["account"] == "CG0000001" and s["balance"] == 9.41
assert s["invoice_amount"] == 9.41 and s["invoice_status"] == "pending"
assert s["invoice_due"] == date(2026, 12, 31) and s["next_reading_date"] == date(2027, 1, 5)
assert s["reading_values"] == {"Vazio": 3, "Ponta": 3} and s["reading_meter"] == "M1"
assert s["month_kwh"] == 45 and s["month"] == date(2026, 11, 1), s  # gas (energyType 0) left out

empty = parse_summary({"billingAccountNo": "X"}, None, None, None)
assert empty["invoice_status"] is None and empty["month_kwh"] is None and empty["reading_values"] == {}

print("ok")
