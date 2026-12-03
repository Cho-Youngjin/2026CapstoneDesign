from datetime import datetime, timezone

import pandas as pd
import pytest

from analysis.battery import battery_run, battery_summary, measured_windows, read_battery, read_meta
from analysis.energy import phone_features
from analysis.gauge import GaugeLog, charge_samples, gauge_rate
from conftest import T0, make_session, write_csv

M = 60_000

DUMP = """﻿Battery History [Format: 2] (7% used):
  11-19 14:00:00.000 RESET:TIME: 2026-11-19-14-00-00-000
  11-19 14:00:05.000 100 status=discharging charge=3000 +running
  11-19 14:10:00.500 090 +gps
  11-19 14:10:05.000 090 charge=2990 -running
Per-PID Stats:
  11-19 15:00:00.000 080 charge=1000
"""


def _ms(text):
    """폰 현지 시각(UTC+9) → epoch ms."""
    return int(datetime.strptime(text + "+0900", "%Y-%m-%d %H:%M:%S%z").timestamp() * 1000)


def test_charge_samples_read_only_charge_values_of_the_history_block():
    assert charge_samples(DUMP.splitlines(), 2026, utc_offset_h=9.0) == [
        (_ms("2026-11-19 14:00:05"), 3000), (_ms("2026-11-19 14:10:05"), 2990)]


def test_charge_samples_take_the_year_from_the_reset_line():
    lines = DUMP.splitlines()                                         # RESET:TIME이 2026년이다
    assert charge_samples(lines, 2031)[0] == (_ms("2026-11-19 14:00:05"), 3000)
    bare = [x for x in lines if "RESET" not in x]
    assert charge_samples(bare, 2031)[0] == (_ms("2031-11-19 14:00:05"), 3000)


def test_charge_samples_roll_over_new_year():
    lines = ["Battery History:", "  12-31 23:50:00.000 RESET:TIME: 2026-12-31-23-50-00-000",
             "  12-31 23:55:00.000 090 charge=3000", "  01-01 00:05:00.000 090 charge=2990"]
    assert charge_samples(lines, 2026) == [(_ms("2026-12-31 23:55:00"), 3000), (_ms("2027-01-01 00:05:00"), 2990)]


def test_gauge_log_does_not_match_the_same_day_of_another_year(tmp_path):
    def dump(name, year, last):
        (tmp_path / name).write_text(
            f"Battery History:\n  11-19 13:59:00.000 RESET:TIME: {year}-11-19-13-59-00-000\n"
            f"  11-19 14:00:00.000 090 charge=3000\n  11-19 14:10:00.000 090 charge={last}\n", encoding="utf-8")
    dump("batterystats-20251119.txt", 2025, 2900)
    dump("batterystats-20261119.txt", 2026, 2990)
    r = GaugeLog.from_dir(tmp_path).rate(_ms("2026-11-19 14:00:00"), _ms("2026-11-19 14:10:00"))
    assert r["mah_used"] == pytest.approx(10.0)


def test_gauge_rate_interpolates_both_ends_between_updates():
    # 자는 동안 10분마다 갱신된다. 시작(5분)·끝(15분)의 값은 앞뒤 갱신 사이를 잇는다: 995 → 985.
    r = gauge_rate([(T0, 1000), (T0 + 10 * M, 990), (T0 + 20 * M, 980)], T0 + 5 * M, T0 + 15 * M)
    assert (r["t0_ms"], r["t1_ms"]) == (T0 + 5 * M, T0 + 15 * M)
    assert r["mah_used"] == pytest.approx(10.0) and r["mah_per_h"] == pytest.approx(60.0)


def test_gauge_rate_covers_the_fast_first_minutes_that_step_alignment_drops():
    # 앞 10분에 22 mAh, 그 뒤 20분에 10 mAh. 첫 갱신 변화부터 재면 앞 10분을 잃는다.
    r = gauge_rate([(T0, 1000), (T0 + 10 * M, 978), (T0 + 20 * M, 973), (T0 + 30 * M, 968)], T0, T0 + 30 * M)
    assert r["mah_per_h"] == pytest.approx(32 / 0.5)


def test_gauge_rate_stops_at_the_last_update_when_nothing_follows_the_end():
    r = gauge_rate([(T0, 1000), (T0 + 10 * M, 990)], T0, T0 + 14 * M)
    assert (r["t0_ms"], r["t1_ms"]) == (T0, T0 + 10 * M)
    assert r["mah_per_h"] == pytest.approx(60.0)


def test_gauge_rate_does_not_interpolate_into_charging():
    r = gauge_rate([(T0, 1000), (T0 + 10 * M, 990), (T0 + 16 * M, 1005)], T0, T0 + 14 * M)
    assert r["t1_ms"] == T0 + 10 * M and r["mah_used"] == pytest.approx(10.0)


def test_gauge_rate_stops_before_a_charge_increase_inside_the_window():
    # 마지막 battery.csv 행 뒤, [기록 종료] 전에 충전기를 꽂았다. 첫·끝 값만 보면 줄어 있어 그냥 지나간다.
    r = gauge_rate([(T0, 1000), (T0 + 10 * M, 990), (T0 + 20 * M, 980), (T0 + 21 * M, 981)], T0, T0 + 25 * M)
    assert r["t1_ms"] == T0 + 20 * M and r["mah_used"] == pytest.approx(20.0)
    # 잠깐 충전한 뒤 다시 줄어도 충전 앞까지만 잰다
    r = gauge_rate([(T0, 1000), (T0 + 10 * M, 990), (T0 + 12 * M, 995), (T0 + 22 * M, 985)], T0, T0 + 22 * M)
    assert r["t1_ms"] == T0 + 10 * M and r["mah_used"] == pytest.approx(10.0)


def test_gauge_rate_does_not_interpolate_over_a_long_silence():
    # 갱신 사이가 15분을 넘으면 그 사이 값을 모른다. 안쪽 갱신부터 잰다.
    r = gauge_rate([(T0 - 40 * M, 1010), (T0 + 5 * M, 1000), (T0 + 15 * M, 990)], T0, T0 + 15 * M)
    assert r["t0_ms"] == T0 + 5 * M and r["mah_used"] == pytest.approx(10.0)


def test_gauge_rate_needs_two_points():
    assert gauge_rate([(T0 + M, 1000)], T0, T0 + 10 * M) is None
    assert gauge_rate([], T0, T0 + 10 * M) is None


def test_gauge_log_uses_the_dump_that_covers_the_window(tmp_path):
    (tmp_path / "batterystats-a.txt").write_text(
        "Battery History:\n  11-19 14:00:00.000 090 charge=3000\n  11-19 14:10:00.000 090 charge=2990\n",
        encoding="utf-8")
    (tmp_path / "batterystats-b.txt").write_text(
        "Battery History:\n  11-19 14:00:00.000 090 charge=3000\n  11-19 14:10:00.000 090 charge=2990\n"
        "  11-19 14:20:00.000 090 charge=2970\n", encoding="utf-8")
    log = GaugeLog.from_dir(tmp_path)
    r = log.rate(_ms("2026-11-19 14:00:00"), _ms("2026-11-19 14:20:00"))
    assert r["mah_per_h"] == pytest.approx(90.0)
    assert log.rate(_ms("2026-11-20 14:00:00"), _ms("2026-11-20 14:20:00")) is None


class FakeGauge:
    """구간을 그대로 받아 적고 정해 둔 전하량 이력으로 잰다."""

    def __init__(self, samples):
        self.samples = samples

    def rate(self, start_ms, end_ms):
        return gauge_rate(self.samples, start_ms, end_ms)


POLICY = {"policyId": "step_budget", "detectorId": "os", "policyParams": {"e_m": "50"}}
# 폰이 자서 battery.csv 전하량이 10분에 한 번만 바뀐다. 계단 맞춤은 10~20분만 잰다.
ROWS = [[T0 + k * 5 * M, c, -1, 88, 30, 0] for k, c in enumerate([1_000_000, 1_000_000, 978_000, 978_000, 973_000,
                                                                  973_000, 973_000])]
SAMPLES = [(T0, 1000), (T0 + 10 * M, 978), (T0 + 20 * M, 973), (T0 + 30 * M, 968)]


def _iso(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat().replace("+00:00", "Z")


def _session(tmp_path, name, cpu, ended=T0 + 30 * M):
    meta = {"mode": "policy", "policy": POLICY, "startedAt": _iso(T0), "endedAt": _iso(ended)}
    if cpu:
        meta["cpu"] = cpu
    d = make_session(tmp_path, name, battery=ROWS, meta=meta)
    write_csv(d / "actions.csv", ["t_ms", "action", "args"], [[T0 + 2 * M, "request_fix", ""]])
    write_csv(d / "fixes.csv", ["t_ms", "lat", "lng", "accuracy_m", "steps_since_prev", "state", "kind"],
              [[T0 + 2 * M + 2000, 0, 0, 5, 0, "walking", "single"]])
    return d


def test_sleep_run_is_measured_over_the_whole_session_from_the_gauge(tmp_path):
    d = _session(tmp_path, "sl", {"mode": "sleep"})
    plain = battery_run(d)
    assert plain["mah_source"] == "battery_csv" and plain["hours"] == pytest.approx(10 / 60)
    r = battery_run(d, gauge=FakeGauge(SAMPLES))
    assert r["mah_source"] == "gauge" and r["hours"] == pytest.approx(0.5)
    assert r["mah_per_h"] == pytest.approx(64.0)


def test_awake_run_ignores_the_gauge(tmp_path):
    d = _session(tmp_path, "aw", None)
    r = battery_run(d, gauge=FakeGauge(SAMPLES))
    assert r["mah_source"] == "battery_csv" and r["hours"] == pytest.approx(10 / 60)


def test_sleep_run_without_a_covering_dump_keeps_battery_csv(tmp_path):
    d = _session(tmp_path, "nodump", {"mode": "sleep"})
    r = battery_run(d, gauge=FakeGauge([]))
    assert r["mah_source"] == "battery_csv" and r["hours"] == pytest.approx(10 / 60)


def test_dump_that_covers_less_than_battery_csv_is_not_used(tmp_path):
    # 회차 도중에 뜬 덤프는 앞부분만 덮는다. battery.csv로 더 길게 잴 수 있으면 그쪽을 쓴다.
    d = _session(tmp_path, "partial", {"mode": "sleep"})
    r = battery_run(d, gauge=FakeGauge([(T0, 1000), (T0 + 5 * M, 990)]))
    assert r["mah_source"] == "battery_csv" and r["hours"] == pytest.approx(10 / 60)


def test_sleep_until_cuts_the_gauge_window_and_measures_the_stay(tmp_path):
    d = _session(tmp_path, "until", {"mode": "sleep"})
    r = battery_run(d, gauge=FakeGauge(SAMPLES), until_ms=T0 + 15 * M)
    assert r["hours"] == pytest.approx(0.25) and r["mah_per_h"] == pytest.approx((22 + 2.5) / 0.25)
    # 도착 2분 뒤(17분)부터 끝(30분)까지 13분. 전하량은 974.5 → 968.
    assert r["still_hours"] == pytest.approx(13 / 60) and r["still_mah_per_h"] == pytest.approx(6.5 / (13 / 60))


def test_phone_features_count_usage_over_the_gauge_window(tmp_path):
    d = _session(tmp_path, "feat", {"mode": "sleep"})
    assert measured_windows(read_battery(d), meta=read_meta(d), gauge=FakeGauge(SAMPLES)) == [(T0, T0 + 30 * M)]
    f = phone_features(d, gauge=FakeGauge(SAMPLES))
    assert (f["window_start_ms"], f["window_end_ms"]) == (T0, T0 + 30 * M)
    assert f["requests"] == 1                        # 2분의 요청. 계단 맞춤 구간(10~20분)이면 0이다
    assert phone_features(d)["requests"] == 0


def test_battery_summary_counts_gauge_runs():
    runs = pd.DataFrame({"method": ["a", "a"], "regime": ["sleep"] * 2, "excluded": [None] * 2,
                         "mah_per_h": [60.0, 70.0], "aligned": [False, True], "current_ma": [None] * 2,
                         "gps_s_app": [None] * 2, "mah_source": ["gauge", "battery_csv"]})
    s = battery_summary(runs).iloc[0]
    assert s["n_gauge"] == 1 and s["n_aligned"] == 1
