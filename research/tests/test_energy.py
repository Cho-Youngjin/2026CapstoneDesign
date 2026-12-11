"""배터리 추정 모델의 특징값(2026-11-21 설계 2장): 폰 회차와 재생 결과를 같은 규칙으로 센다."""
import json

import pandas as pd
import pytest

from analysis.battery import charge_rate, measured_windows, read_battery
from analysis.energy import gps_usage, phone_features, replay_features, sensor_flags
from conftest import T0, make_session, write_csv

H = 3_600_000
M = 60_000


def _actions(rows):
    return pd.DataFrame(rows, columns=["t_ms", "action"])


def _fixes(rows):
    return pd.DataFrame(rows, columns=["t_ms", "kind"])


def test_sensor_flags_follow_app_rules():
    assert sensor_flags("step_budget", "os") == {"os_steps": 1, "accel": 0, "activity": 0}
    assert sensor_flags("time_speed_still", "adaptive") == {"os_steps": 0, "accel": 1, "activity": 0}
    assert sensor_flags("activity_gated", "os") == {"os_steps": 0, "accel": 0, "activity": 1}
    # 걸음을 쓰지 않는 정책은 감지기를 골라도 센서를 켜지 않는다(앱 PolicySensorNeeds)
    assert sensor_flags("time_speed", "adaptive") == {"os_steps": 0, "accel": 0, "activity": 0}
    assert sensor_flags("fixed_30s", "os") == {"os_steps": 0, "accel": 0, "activity": 0}
    # Q 표는 보폭 변형이 none이 아닐 때만 걸음 센서를 켠다(앱 _qTableUsesSteps)
    q = {"table": "fixed_since_sq_retry_l0.7_e5"}
    assert sensor_flags("q_table", "os", q) == {"os_steps": 1, "accel": 0, "activity": 0}
    assert sensor_flags("q_table", "os", {"table": "none_l1"})["os_steps"] == 0
    assert sensor_flags("q_table", "os", {"table": "없는_표"})["os_steps"] == 0
    assert sensor_flags("q_table", "os")["os_steps"] == 0


def test_gps_usage_counts_requests_and_continuous_share_inside_window():
    # 0분에 연속 측위를 켜고 30분에 끈다. 단발 요청은 10·20·50·70분(70분은 구간 밖).
    actions = _actions([[T0, "start_continuous"], [T0 + 10 * M, "request_fix"], [T0 + 20 * M, "request_fix"],
                        [T0 + 30 * M, "stop_continuous"], [T0 + 50 * M, "request_fix"],
                        [T0 + 70 * M, "request_fix"]])
    # 10분 요청은 4초 뒤 응답, 20분 요청은 응답 없음(실패 = 15초), 50분 요청은 1초 뒤 응답
    fixes = _fixes([[T0 + 10 * M + 4000, "single"], [T0 + 15 * M, "continuous"], [T0 + 50 * M + 1000, "single"]])
    u = gps_usage(actions, fixes, T0 + 5 * M, T0 + 65 * M)        # 1시간 구간
    assert u["hours"] == pytest.approx(1.0)
    assert u["requests"] == 3 and u["requests_per_h"] == pytest.approx(3.0)
    assert u["continuous_share"] == pytest.approx(25 / 60)          # 5~30분
    assert u["fixes_per_h"] == pytest.approx(3.0)
    assert u["req_duration_s"] == pytest.approx((4 + 15 + 1) / 3)


def test_gps_usage_open_continuous_runs_to_window_end_and_restart_keeps_it_on():
    actions = _actions([[T0 - 10 * M, "start_continuous"], [T0 + 20 * M, "start_continuous"]])
    u = gps_usage(actions, _fixes([]), T0, T0 + H)
    assert u["continuous_share"] == pytest.approx(1.0)
    assert u["requests"] == 0 and u["req_duration_s"] is None


def test_gps_usage_response_belongs_to_one_request_only():
    # 두 요청 사이(5초 간격)에 단발 측위가 하나뿐이면 두 번째 요청의 응답이다. 첫 요청은 실패(15초)로 센다.
    actions = _actions([[T0, "request_fix"], [T0 + 5000, "request_fix"]])
    u = gps_usage(actions, _fixes([[T0 + 6000, "single"]]), T0, T0 + H)
    assert u["req_duration_s"] == pytest.approx((15 + 1) / 2)


def test_gps_usage_rejects_empty_window():
    with pytest.raises(ValueError):
        gps_usage(_actions([]), _fixes([]), T0, T0)


def test_charge_rate_reports_measured_window():
    b = pd.DataFrame([[T0, 3_700_000, -1, 88, 30, 0], [T0 + H // 4, 3_696_300, -1, 88, 30, 0],
                      [T0 + 3 * H // 4, 3_692_600, -1, 88, 30, 0], [T0 + H, 3_692_600, -1, 88, 30, 0]],
                     columns=["t_ms", "charge_uah", "current_ua", "level_pct", "temp_c", "plugged"])
    r = charge_rate(b)
    assert (r["t0_ms"], r["t1_ms"]) == (T0 + H // 4, T0 + 3 * H // 4)
    assert (charge_rate(b, align_steps=False)["t0_ms"], charge_rate(b, align_steps=False)["t1_ms"]) == (T0, T0 + H)
    assert charge_rate(b.iloc[:1])["t0_ms"] is None


def _policy_session(tmp_path, name, policy, actions, fixes, cpu=None, wakes=None, battery=None):
    rows = battery or [[T0 + k * 30 * M, 3_700_000 - k * 3_700, -100, 88, 30, 0] for k in range(5)]
    meta = {"mode": "policy", "policy": policy}
    if cpu:
        meta["cpu"] = cpu
    d = make_session(tmp_path, name, battery=rows, meta=meta)
    write_csv(d / "actions.csv", ["t_ms", "action", "args"], [[t, a, ""] for t, a in actions])
    write_csv(d / "fixes.csv", ["t_ms", "lat", "lng", "accuracy_m", "steps_since_prev", "state", "kind"],
              [[t, 0, 0, 5, 0, "walking", k] for t, k in fixes])
    if wakes is not None:
        write_csv(d / "wakes.csv", ["t_ms", "reason", "scheduled_ms", "delay_ms", "steps", "oldest_step_lag_ms",
                                    "held_ms"], [[t, "alarm", t, 0, 0, "", 5] for t in wakes])
    return d


def test_phone_features_use_the_same_window_as_battery_run(tmp_path):
    # 전하량 계단이 30분마다 바뀌어 잰 구간은 30~120분(1.5시간). 그 앞(10분)·뒤(130분) 요청은 세지 않는다.
    actions = [(T0 + 10 * M, "request_fix"), (T0 + 40 * M, "request_fix"), (T0 + 100 * M, "request_fix"),
               (T0 + 130 * M, "request_fix")]
    fixes = [(T0 + 40 * M + 2000, "single"), (T0 + 100 * M + 2000, "single")]
    wakes = [T0 + 31 * M, T0 + 61 * M, T0 + 125 * M]
    d = _policy_session(tmp_path, "d", {"policyId": "step_budget", "detectorId": "os", "policyParams": {"e_m": "50"}},
                        actions, fixes, cpu={"mode": "sleep"}, wakes=wakes)
    assert measured_windows(read_battery(d)) == [(T0 + 30 * M, T0 + 120 * M)]
    f = phone_features(d)
    assert (f["window_start_ms"], f["window_end_ms"]) == (T0 + 30 * M, T0 + 120 * M)
    assert f["requests"] == 2 and f["requests_per_h"] == pytest.approx(2 / 1.5)
    assert f["req_duration_s"] == pytest.approx(2.0)
    assert f["os_steps"] == 1 and f["activity"] == 0 and f["accel"] == 0
    assert f["wakes_per_h"] == pytest.approx(2 / 1.5)
    # until로 자르면(80분) 잰 구간도 30~60분이 된다
    assert phone_features(d, until_ms=T0 + 80 * M)["window_end_ms"] == T0 + 60 * M


def test_phone_features_need_actions(tmp_path):
    d = _policy_session(tmp_path, "a", {"policyId": "continuous_10m", "detectorId": "os"},
                        [(T0, "start_continuous")], [])
    assert phone_features(d)["continuous_share"] == pytest.approx(1.0)
    assert phone_features(d)["wakes_per_h"] is None            # 깨움 체제 세션에는 wakes.csv가 없다
    (d / "actions.csv").unlink()
    assert phone_features(d) is None


def test_legacy_csv_missing_a_column_counts_as_no_data(tmp_path):
    from analysis.energy import read_actions, read_fix_kinds
    out = tmp_path / "legacy"
    write_csv(out / "actions.csv", ["t_ms", "args"], [[T0, ""]])               # action 열이 없는 예전 파일
    write_csv(out / "fixes.csv", ["t_ms", "lat", "lng"], [[T0, 0, 0]])          # kind 열이 없는 예전 파일
    assert read_actions(out) is None
    kinds = read_fix_kinds(out)
    assert kinds.empty and list(kinds.columns) == ["t_ms", "kind"]
    summary = {"start_ms": T0, "end_ms": T0 + H}
    assert replay_features(out, summary, "fixed_30s", "os") is None            # 죽지 않고 '기록 없음'이다
    # actions.csv는 온전하고 fixes.csv만 kind가 없으면 요청 수는 세고, 응답을 못 찾았으니 대기는 제한 시간(15초)이다
    write_csv(out / "actions.csv", ["t_ms", "action", "args"], [[T0, "request_fix", ""]])
    f = replay_features(out, summary, "fixed_30s", "os")
    assert f["requests"] == 1 and f["req_duration_s"] == pytest.approx(15.0)
    # 폰 회차도 같다: actions.csv의 열이 빠졌으면 None
    d = _policy_session(tmp_path, "p", {"policyId": "continuous_10m", "detectorId": "os"}, [(T0, "start_continuous")], [])
    assert phone_features(d) is not None
    write_csv(d / "actions.csv", ["t_ms", "args"], [[T0, ""]])
    assert phone_features(d) is None


def test_replay_features_cover_the_whole_session(tmp_path):
    out = tmp_path / "replay"
    write_csv(out / "actions.csv", ["t_ms", "action", "args"],
              [[T0, "request_fix", ""], [T0 + 30 * M, "request_fix", ""]])
    write_csv(out / "fixes.csv", ["t_ms", "lat", "lng", "accuracy_m", "steps_since_prev", "state", "kind"],
              [[T0 + 1000, 0, 0, 5, 0, "walking", "single"]])
    summary = {"start_ms": T0, "end_ms": T0 + H}
    f = replay_features(out, summary, "fixed_30s", "os")
    assert f["requests_per_h"] == pytest.approx(2.0) and f["hours"] == pytest.approx(1.0)
    assert f["os_steps"] == 0
    (out / "actions.csv").unlink()
    assert replay_features(out, summary, "fixed_30s", "os") is None


def test_sensor_flags_reads_embedded_server_table():
    tables = {"server": {'variant': 'fixed', 'lam': 0.7, 'waitsS': [15, 30, 60, 120, 300, 600], 'budgetsM': [35.0, 50.0, 75.0, None], 'actions': [5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5], 'extra': ['since'], 'retry': True}}
    assert sensor_flags("q_table", "os", {"table": "server"}, tables)["os_steps"] == 1
    none_table = dict(tables["server"], variant="none")
    assert sensor_flags("q_table", "os", {"table": "server"}, {"server": none_table})["os_steps"] == 0
    assert sensor_flags("q_table", "os", {"table": "server"})["os_steps"] == 0
