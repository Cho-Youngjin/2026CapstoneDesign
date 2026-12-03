"""정답도 도로에 맞춘 지표(2026-11-27): 1초 정답 점을 OSRM /match로 도로 위에 놓고 복원 경로와 견준다."""
import pandas as pd
import pytest

from analysis.geo import offset
from analysis.road_truth import OsrmMatcher, road_metrics, road_truth, snap_truth
from conftest import LAT0, LNG0, T0

M = 60_000


def _truth(points, acc=5.0):
    rows = []
    for t, e, n in points:
        lat, lng = offset(LAT0, LNG0, e, n)
        rows.append({"t_ms": t, "lat": lat, "lng": lng, "accuracy_m": acc})
    return pd.DataFrame(rows)


def _seg(points):
    coords = []
    for e, n in points:
        lat, lng = offset(LAT0, LNG0, e, n)
        coords.append({"lat": lat, "lng": lng})
    return {"kind": "walk", "coords": coords, "fallback": False}


class ShiftMatcher:
    """도로가 정답보다 북쪽 5m에 있다고 흉내 낸다. 3번째 점마다 못 맞춘다(None)."""

    def __init__(self):
        self.sizes = []

    def __call__(self, points):
        self.sizes.append(len(points))
        out = []
        for k, p in enumerate(points):
            if k % 3 == 2:
                out.append(None)
                continue
            lat, lng = offset(p["lat"], p["lng"], 0, 5)
            out.append({"lat": lat, "lng": lng})
        return out


def test_snap_truth_matches_in_chunks_keeps_time_and_drops_unmatched():
    truth = _truth([(T0 + k * 1000, k, 0) for k in range(250)])
    m = ShiftMatcher()
    snapped = snap_truth(truth, m, chunk=100)
    assert m.sizes == [100, 100, 50]
    kept = [k for k in range(250) if (k % 100) % 3 != 2]
    assert snapped["t_ms"].tolist() == [T0 + k * 1000 for k in kept]
    assert snapped.attrs["matched_share"] == pytest.approx(len(kept) / 250)


def test_road_metrics_measure_the_path_against_the_road_truth():
    # 정답 GPS는 y=0, 도로는 y=5. 도로 위 복원 경로(y=5)는 GPS 정답과는 5m, 도로 정답과는 0m다.
    truth = _truth([(T0 + k * 1000, k, 0) for k in range(101)])
    road = snap_truth(truth, lambda pts: [dict(zip(("lat", "lng"), offset(p["lat"], p["lng"], 0, 5))) for p in pts])
    r = road_metrics(road, [_seg([(0, 5), (100, 5)])], [])
    assert r["road_p95_m"] == pytest.approx(0.0, abs=0.01) and r["road_mean_m"] == pytest.approx(0.0, abs=0.01)
    assert r["road_walk_p95_m"] == pytest.approx(0.0, abs=0.01) and r["road_vehicle_p95_m"] is None
    assert r["road_matched_share"] == pytest.approx(1.0)


def test_road_metrics_are_empty_without_road_truth():
    r = road_metrics(None, [_seg([(0, 5), (100, 5)])], [])
    assert set(r) >= {"road_mean_m", "road_p95_m", "road_walk_p95_m", "road_vehicle_p95_m", "road_matched_share"}
    assert all(v is None for v in r.values())


def test_osrm_matcher_builds_the_request_and_reads_tracepoints():
    seen = {}

    def get(url, params, timeout):
        seen.update(url=url, params=params)
        return {"code": "Ok", "tracepoints": [{"location": [127.0, 37.5]}, None]}

    pts = [{"t_ms": T0, "lat": 37.4, "lng": 126.9, "accuracy_m": 3.0},
           {"t_ms": T0 + 1500, "lat": 37.41, "lng": 126.91, "accuracy_m": 80.0}]
    out = OsrmMatcher("http://osrm:5000/", get=get)(pts)
    assert out == [{"lat": 37.5, "lng": 127.0}, None]
    assert seen["url"] == "http://osrm:5000/match/v1/foot/126.9,37.4;126.91,37.41"
    # 초 단위 시각(오름차순), 반경은 정확도를 5~50m로 자른다
    assert seen["params"]["timestamps"] == f"{T0 // 1000};{T0 // 1000 + 1}"
    assert seen["params"]["radiuses"] == "5.0;50.0"


def test_osrm_matcher_gives_none_for_a_failed_chunk():
    m = OsrmMatcher("http://osrm:5000", get=lambda url, params, timeout: {"code": "NoMatch"})
    assert m([{"t_ms": T0, "lat": 37.4, "lng": 126.9, "accuracy_m": 3.0}]) == [None]


def test_road_truth_is_cached_per_session(tmp_path):
    truth = _truth([(T0 + k * 1000, k, 0) for k in range(10)])
    m = ShiftMatcher()
    cache = tmp_path / "road" / "s.csv"
    first = road_truth(truth, m, cache)
    again = road_truth(truth, lambda pts: pytest.fail("캐시가 있으면 다시 부르지 않는다"), cache)
    assert again["t_ms"].tolist() == first["t_ms"].tolist()
    assert again.attrs["matched_share"] == pytest.approx(first.attrs["matched_share"])
    assert len(road_truth(truth, m, cache, force=True)) == len(first)
