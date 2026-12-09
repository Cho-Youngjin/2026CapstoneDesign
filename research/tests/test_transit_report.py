import pandas as pd

from analysis import transit_report as tr


def _pm():
    rows = []
    for s, veh in (("s1", 500.0), ("s2", None)):
        for method, k in (("local_straight", 1.0), ("osrm_match_radius", 0.5), ("hybrid", 0.4), ("transit", 0.1)):
            rows.append({"session": s, "run": tr.Q, "method": method,
                         "vehicle_p95_m": None if veh is None else veh * k, "walk_p95_m": 5.0})
        rows.append({"session": s, "run": "fixed_30s", "method": "transit", "vehicle_p95_m": 1.0, "walk_p95_m": 1.0})
    return pd.DataFrame(rows)


def test_p95_table_keeps_only_q_and_orders_methods():
    t = tr.p95_table(_pm())
    assert list(t.columns) == [("vehicle_p95_m", m) for m in tr.METHODS] + [("walk_p95_m", m) for m in tr.METHODS]
    assert t.loc["s1", ("vehicle_p95_m", "transit")] == 50.0
    assert t.loc["s1", ("vehicle_p95_m", "local_straight")] == 500.0
    assert pd.isna(t.loc["s2", ("vehicle_p95_m", "transit")])


def test_vehicle_ways_names_mode_and_hides_route_number_by_default():
    segs = [{"kind": "walk", "coords": [], "fallback": False},
            {"kind": "vehicle", "coords": [], "fallback": False,
             "transit": {"mode": "subway", "ref": "2", "name": "x"}},
            {"kind": "vehicle", "coords": [], "fallback": False},
            {"kind": "vehicle", "coords": [], "fallback": True}]
    assert tr.vehicle_ways(segs) == ["지하철 노선", "차도", "직선"]
    assert tr.vehicle_ways(segs, with_ref=True) == ["지하철 노선 2", "차도", "직선"]
