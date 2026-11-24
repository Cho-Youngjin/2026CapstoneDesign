"""중간 체류(sessions.yaml의 stops)를 뺀 이동 구간만 잰다: 출발 ~ 목적지 도착, 중간 체류 제외(2026-11-24)."""
import json
from datetime import datetime, timezone

import pytest

from analysis.battery import battery_run, measured_windows, read_battery, read_meta
from analysis.energy import phone_features
from analysis.gauge import gauge_rate
from conftest import T0, make_session, write_csv

M = 60_000
# 0~20분 이동(40 mAh), 20~50분 식당(10 mAh), 50~60분 이동(30 mAh), 60분 도착, 그 뒤 60~90분 체류(15 mAh)
SAMPLES = [(T0, 1000), (T0 + 10 * M, 980), (T0 + 20 * M, 960), (T0 + 30 * M, 957), (T0 + 40 * M, 953),
           (T0 + 50 * M, 950), (T0 + 60 * M, 920), (T0 + 70 * M, 915), (T0 + 80 * M, 910), (T0 + 90 * M, 905)]
STOPS = [(T0 + 20 * M, T0 + 50 * M)]


class FakeGauge:
    def rate(self, start_ms, end_ms):
        return gauge_rate(SAMPLES, start_ms, end_ms)


def _session(tmp_path, cpu="sleep", name="s"):
    value = {t: c for t, c in SAMPLES}
    rows = [[t, value[t] * 1000, -1, 88, 30, 0] for t, _ in SAMPLES]
    ended = datetime.fromtimestamp((T0 + 90 * M) / 1000, timezone.utc).isoformat().replace("+00:00", "Z")
    meta = {"mode": "policy", "policy": {"policyId": "fixed_30s", "detectorId": "os"}, "endedAt": ended}
    if cpu:
        meta["cpu"] = {"mode": cpu}
    d = make_session(tmp_path, name, battery=rows, meta=meta)
    write_csv(d / "actions.csv", ["t_ms", "action", "args"],
              [[T0 + k * M, "request_fix", ""] for k in (5, 25, 35, 55, 70)])
    write_csv(d / "fixes.csv", ["t_ms", "lat", "lng", "accuracy_m", "steps_since_prev", "state", "kind"],
              [[T0 + 5 * M + 2000, 0, 0, 5, 0, "still", "single"], [T0 + 55 * M + 4000, 0, 0, 5, 0, "still", "single"]])
    write_csv(d / "wakes.csv", ["t_ms", "reason", "scheduled_ms", "delay_ms", "steps", "oldest_step_lag_ms", "held_ms"],
              [[T0 + k * M, "alarm", T0 + k * M, 0, 0, "", 5] for k in (5, 15, 30, 55)])
    return d


def test_moving_rate_leaves_out_the_stop(tmp_path):
    r = battery_run(_session(tmp_path), until_ms=T0 + 60 * M, stops_ms=STOPS, gauge=FakeGauge())
    assert r["hours"] == pytest.approx(0.5) and r["mah_used"] == pytest.approx(70.0)
    assert r["mah_per_h"] == pytest.approx(140.0) and r["mah_source"] == "gauge"


def test_without_stops_the_stop_is_part_of_the_run(tmp_path):
    r = battery_run(_session(tmp_path), until_ms=T0 + 60 * M, gauge=FakeGauge())
    assert r["hours"] == pytest.approx(1.0) and r["mah_used"] == pytest.approx(80.0)


def test_stay_covers_the_stop_and_the_time_after_arrival(tmp_path):
    r = battery_run(_session(tmp_path), until_ms=T0 + 60 * M, stops_ms=STOPS, gauge=FakeGauge())
    # 22~50분(959.4 → 950) + 62~90분(919 → 905)
    assert r["still_hours"] == pytest.approx(56 / 60)
    assert r["still_mah_per_h"] == pytest.approx((9.4 + 14.0) / (56 / 60))


def test_stop_is_measured_as_stay_even_without_until(tmp_path):
    r = battery_run(_session(tmp_path), stops_ms=STOPS, gauge=FakeGauge())
    assert r["still_hours"] == pytest.approx(28 / 60) and r["still_mah_per_h"] == pytest.approx(9.4 / (28 / 60))


def test_stops_invalidate_the_whole_session_gps_estimate(tmp_path):
    d = _session(tmp_path)
    (d / "summary.json").write_text(json.dumps({"gps_on_s": 99.0}), encoding="utf-8")
    assert battery_run(d, gauge=FakeGauge())["gps_on_s_est"] == 99.0
    assert battery_run(d, stops_ms=STOPS, gauge=FakeGauge())["gps_on_s_est"] is None


def test_awake_run_leaves_out_the_stop_with_step_alignment(tmp_path):
    r = battery_run(_session(tmp_path, cpu=None), until_ms=T0 + 60 * M, stops_ms=STOPS)
    # 계단 맞춤: 0~20분 구간은 10~20분(20 mAh), 50~60분 구간은 행이 둘뿐이라 처음~끝(30 mAh)
    assert r["mah_source"] == "battery_csv" and r["hours"] == pytest.approx(20 / 60)
    assert r["mah_used"] == pytest.approx(50.0) and r["aligned"] is False


def test_unmeasurable_part_gives_no_rate(tmp_path):
    # 이동 구간 하나를 잴 수 없으면 나머지만으로 값을 내지 않는다(조용히 다른 구간을 재지 않는다).
    r = battery_run(_session(tmp_path), until_ms=T0 + 60 * M, stops_ms=[(T0 + 20 * M, T0 + 59 * M)])
    assert r["mah_per_h"] is None and r["hours"] is None


def test_phone_features_count_only_the_moving_windows(tmp_path):
    d = _session(tmp_path)
    windows = measured_windows(read_battery(d), T0 + 60 * M, True, read_meta(d), FakeGauge(), STOPS)
    assert windows == [(T0, T0 + 20 * M), (T0 + 50 * M, T0 + 60 * M)]
    f = phone_features(d, until_ms=T0 + 60 * M, gauge=FakeGauge(), stops_ms=STOPS)
    assert (f["window_start_ms"], f["window_end_ms"]) == (T0, T0 + 60 * M)
    assert f["hours"] == pytest.approx(0.5) and f["requests"] == 2 and f["requests_per_h"] == pytest.approx(4.0)
    assert f["req_duration_s"] == pytest.approx(3.0) and f["fixes_per_h"] == pytest.approx(4.0)
    assert f["wakes_per_h"] == pytest.approx(3 / 0.5)        # 5·15·55분. 식당의 30분은 뺀다
