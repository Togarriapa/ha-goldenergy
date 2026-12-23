"""Offline checks for statistics_points.py. Run: python tests/test_statistics.py (or pytest)."""

from datetime import date
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))
sys.path.append(str(Path(__file__).resolve().parents[1] / "custom_components" / "goldenergy"))

from _run import run_all  # noqa: E402
from statistics_points import Last, account_series, cost_points, cost_statistic_id, index_points, since_statistic_id  # noqa: E402

D = date


def test_daily_index_to_sums():
    pts = index_points([(D(2026, 12, 3), 15.0), (D(2026, 12, 1), 10.0), (D(2026, 12, 2), 12.5)])
    assert [(p["day"], p["state"], p["sum"]) for p in pts] == [
        (D(2026, 12, 1), 10.0, 0.0), (D(2026, 12, 2), 12.5, 2.5), (D(2026, 12, 3), 15.0, 5.0)
    ]
    assert index_points([]) == []
    # two readings the same day: the higher one wins
    assert index_points([(D(2026, 12, 1), 1.0), (D(2026, 12, 1), 3.0)])[0]["state"] == 3.0


def test_meter_reset_never_goes_negative():
    pts = index_points([(D(2026, 12, 1), 100.0), (D(2026, 12, 2), 110.0), (D(2026, 12, 3), 4.0), (D(2026, 12, 4), 9.0)])
    assert [p["sum"] for p in pts] == [0.0, 10.0, 10.0, 15.0]
    assert [p["state"] for p in pts] == [100.0, 110.0, 4.0, 9.0]  # state follows the real index


def test_incremental_after_last_stored_point():
    readings = [(D(2026, 12, d), float(10 + d)) for d in range(1, 8)]  # index 11..17
    full = index_points(readings)
    last = Last(D(2026, 12, 4), full[3]["sum"], full[3]["state"])
    rest = index_points(readings, last)
    assert rest == full[4:]  # exactly what a full run would add
    assert index_points(readings, Last(D(2026, 12, 7), full[6]["sum"], full[6]["state"])) == []  # idempotent
    # only the newest readings fetched
    got = index_points(readings[5:], last)
    assert [p["day"] for p in got] == [D(2026, 12, 6), D(2026, 12, 7)]
    assert [p["sum"] for p in got] == [5.0, 6.0]  # carries on from the stored state 14


def test_cost_spread_evenly_and_cumulative():
    inv = [
        {"amount": 31.0, "period_start": D(2026, 10, 1), "period_end": D(2026, 10, 31)},
        {"amount": 30.0, "period_start": D(2026, 11, 1), "period_end": D(2026, 11, 30)},
    ]
    pts = cost_points(inv)
    assert len(pts) == 61 and pts[0]["sum"] == 1.0 and pts[30]["sum"] == 31.0 and pts[-1]["sum"] == 61.0
    assert pts[-1]["day"] == D(2026, 11, 30)
    # a credit note over the same period cancels the invoice
    assert cost_points(inv[:1] + [{"amount": -31.0, "period_start": D(2026, 10, 1), "period_end": D(2026, 10, 31)}])[-1]["sum"] == 0
    # invoices without a period or amount are ignored
    assert cost_points([{"amount": 5, "period_start": None, "period_end": None}, {"amount": None, "period_start": D(2026, 1, 1), "period_end": D(2026, 1, 2)}]) == []


def test_cost_incremental():
    a = {"amount": 31.0, "period_start": D(2026, 10, 1), "period_end": D(2026, 10, 31)}
    b = {"amount": 30.0, "period_start": D(2026, 11, 1), "period_end": D(2026, 11, 30)}
    first = cost_points([a])
    last = Last(first[-1]["day"], first[-1]["sum"], first[-1]["state"])
    assert cost_points([a], last) == []  # nothing new
    assert cost_points([a, b], last) == cost_points([a, b])[31:]


def test_account_series_ids():
    elec = {"readings": [{"day": D(2026, 12, 2), "records": {2: 5, 4: 6}}, {"day": D(2026, 12, 1), "records": {2: 3, 4: 4}}],
            "registers": {2: "Vazio", 4: "Ponta"}}
    gas = {"readings": [{"day": D(2026, 12, 1), "records": {0: 10}}], "registers": {0: "Gas"}}
    series = {s.statistic_id: s for s in account_series("CG0000001", {"services": {"electricity": elec, "gas": gas}}, 11.2)}
    assert set(series) == {
        "goldenergy:electricity_cg0000001", "goldenergy:electricity_cg0000001_vazio", "goldenergy:electricity_cg0000001_ponta",
        "goldenergy:gas_cg0000001", "goldenergy:gas_energy_cg0000001",
    }
    assert series["goldenergy:electricity_cg0000001"].readings == [(D(2026, 12, 1), 7), (D(2026, 12, 2), 11)]
    assert series["goldenergy:electricity_cg0000001_ponta"].readings == [(D(2026, 12, 1), 4), (D(2026, 12, 2), 6)]
    assert series["goldenergy:gas_cg0000001"].unit == "m³" and series["goldenergy:gas_energy_cg0000001"].unit == "kWh"
    assert series["goldenergy:gas_energy_cg0000001"].readings == [(D(2026, 12, 1), 112.0)]
    # electricity only: no gas series; a single register: no per-register series
    only = account_series("CG0000001", {"services": {"electricity": {**elec, "registers": {2: "Vazio"}}}}, 11.2)
    assert [s.statistic_id for s in only] == ["goldenergy:electricity_cg0000001"]
    assert cost_statistic_id("CG0000001") == "goldenergy:cost_cg0000001"
    assert since_statistic_id("CG0000001", "gas") == "goldenergy:gas_cg0000001"


if __name__ == "__main__":
    run_all(globals())
