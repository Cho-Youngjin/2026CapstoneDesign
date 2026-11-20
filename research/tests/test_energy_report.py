"""배터리 추정 모델 결과표(2026-11-21 설계 5장)."""
import pandas as pd
import pytest

from analysis.energy_report import (ENERGY_RUN_COLS, ESTIMATE_COLS, POLICY_COLS, energy_tables, policy_table,
                                    select_runs)
from analysis.energy_model import fit_energy

CFG = {"regime": "sleep", "min_hours": 0.4, "min_support": 2, "bootstrap": 40, "seed": 0}
STATS = {"targets": ["step_budget[os] e_m=50"], "use": ["eval"], "bootstrap": 50, "seed": 0}
TRUE = {"base": 40.0, "requests": 0.25, "continuous": 60.0, "os_steps": 5.0, "activity": 3.0}


def _battery(session, method, r=0.0, u=0.0, s=0, a=0, hours=1.0, regime="sleep", excluded=None, noise=0.0):
    y = TRUE["base"] + TRUE["requests"] * r + TRUE["continuous"] * u + TRUE["os_steps"] * s + TRUE["activity"] * a
    return {"session": session, "method": method, "regime": regime, "excluded": excluded, "mah_per_h": y + noise,
            "window_start_ms": 0, "window_end_ms": int(hours * 3_600_000), "hours": hours, "requests": r * hours,
            "requests_per_h": r, "continuous_share": u, "fixes_per_h": r, "req_duration_s": 3.0 if r else None,
            "os_steps": s, "activity": a, "accel": 0, "wakes_per_h": None}


def _batteries():
    return [_battery("e1", "hourly", 1.0, hours=2.0), _battery("e2", "hourly", 1.0, noise=1.0),
            _battery("b1", "fixed_30s", 120.0, noise=-1.0), _battery("b2", "fixed_30s", 120.0, noise=1.0),
            _battery("d1", "step_budget[os] e_m=50", 80.0, s=1), _battery("d2", "step_budget[os] e_m=50", 70.0, s=1),
            _battery("a1", "continuous_10m", u=1.0), _battery("a2", "continuous_10m", u=1.0, noise=2.0),
            _battery("c1", "activity_gated", u=0.7, a=1), _battery("c2", "activity_gated", u=0.5, a=1),
            # 맞추기에 쓰지 않는 회차들
            _battery("old", "continuous_10m", u=1.0, regime="awake"),
            _battery("leak", "fixed_30s", 120.0, excluded="gps_leak:full"),
            _battery("walk15", "step_budget[os] e_m=50", 90.0, s=1, hours=0.25)]


def _replay(session, use, run, policy, detector, r=0.0, u=0.0, s=0, a=0, accel=0, params=""):
    return {"session": session, "use": use, "run": run, "policy": policy, "detector": detector, "params": params,
            "ttff": 0.0, "hours": 1.0, "requests": r, "requests_per_h": r, "continuous_share": u, "fixes_per_h": r,
            "req_duration_s": 1.0 if r else None, "os_steps": s, "activity": a, "accel": accel}


def _replays():
    rows = []
    for k, (rb, rd, rt) in enumerate([(110.0, 90.0, 140.0), (120.0, 70.0, 160.0), (115.0, 60.0, 150.0)]):
        sid = f"s{k}"
        rows += [_replay(sid, "eval", "fixed_30s", "fixed_30s", "os", r=rb),
                 _replay(sid, "eval", "step_budget[os] e_m=50", "step_budget", "os", r=rd, s=1, params="e_m=50"),
                 _replay(sid, "eval", "time_speed e_m=50", "time_speed", "os", r=rt, params="e_m=50"),
                 _replay(sid, "eval", "step_budget[adaptive] e_m=50", "step_budget", "adaptive", r=rd, accel=1,
                         params="e_m=50")]
    rows.append(_replay("p0", "pilot", "fixed_30s", "fixed_30s", "os", r=999.0))      # 범위(eval) 밖
    return rows


def test_select_runs_reasons_in_order():
    runs = select_runs(pd.DataFrame(_batteries()), "sleep", 0.4).set_index("session")
    assert runs.loc["old", "why_not"] == "regime:awake"
    assert runs.loc["leak", "why_not"] == "gps_leak:full"
    assert runs.loc["walk15", "why_not"] == "short"
    assert runs["why_not"].isna().sum() == 10


def test_energy_tables_end_to_end():
    battery_summary = pd.DataFrame([{"method": "fixed_30s", "regime": "sleep", "n": 2, "mah_per_h_mean": 70.0},
                                    {"method": "fixed_30s", "regime": "awake", "n": 1, "mah_per_h_mean": 150.0}])
    tables, summary = energy_tables(_batteries(), _replays(), battery_summary, CFG, STATS)
    runs = tables["energy_runs"].set_index("session")
    assert list(tables["energy_runs"].columns) == ENERGY_RUN_COLS
    assert runs.loc["b1", "fitted"] == pytest.approx(70.0, abs=1.5) and runs.loc["old", "fitted"] is None
    assert runs.loc["b1", "loo_predicted"] is not None
    # 회차가 둘뿐인 방식(D·C)은 하나를 빼면 걸음 센서·활동 인식 항의 지지 회차가 1개라 예측하지 못한다(이유를 남긴다)
    assert runs.loc["d1", "loo_reason"] == "unidentified:os_steps"
    assert runs.loc["c2", "loo_reason"] == "unidentified:activity"
    assert summary["status"] == "fitted" and summary["n_runs"] == 10
    assert (summary["loo_total"], summary["loo_n"]) == (10, 6)
    assert summary["methods"]["fixed_30s"] == 2
    assert summary["req_equiv_s"] == pytest.approx(3600 * summary["coef"]["requests"] / summary["coef"]["continuous"])
    assert summary["condition"] < 30 and summary["weak"] is False and summary["at_bound"] == []
    fit_rows = tables["energy_fit"].set_index("term")
    assert fit_rows.loc["requests", "support_runs"] == 4 and fit_rows.loc["os_steps", "support_runs"] == 2
    assert fit_rows.loc["base", "condition"] == pytest.approx(summary["condition"]) and (fit_rows["flags"] == "").all()

    est = tables["energy_estimates"]
    assert list(est.columns) == ESTIMATE_COLS
    adaptive = est[est["run"] == "step_budget[adaptive] e_m=50"]
    assert adaptive["reason"].eq("awake_only").all() and adaptive["est_mah_per_h"].isna().all()

    pol = tables["energy_policy"].set_index("run")
    assert list(tables["energy_policy"].columns) == POLICY_COLS
    ts = pol.loc["time_speed e_m=50"]
    assert ts["scope"] == "eval" and ts["n_sessions"] == 3
    assert ts["est_mah_per_h"] == pytest.approx(40 + 0.25 * 150, abs=1.5)
    assert ts["est_lo"] <= ts["est_mah_per_h"] <= ts["est_hi"]
    assert pol.loc["fixed_30s", "measured_n"] == 2 and pol.loc["fixed_30s", "measured_mah_per_h"] == 70.0
    assert pol.loc["time_speed e_m=50", "measured_n"] == 0
    assert pol.loc["step_budget[adaptive] e_m=50", "reason"] == "awake_only"

    paired = tables["energy_paired"]
    assert set(paired["baseline"]) == {"fixed_30s", "time_speed e_m=50"}      # 추정이 없는 adaptive판은 짝이 없다
    row = paired[paired["baseline"] == "fixed_30s"].iloc[0]
    assert row["metric"] == "est_mah_per_h" and row["wins"] == 3               # 세 세션 모두 제안이 덜 쓴다
    assert not tables["energy_lomo"].empty and not tables["energy_fit"].empty


def test_energy_tables_flag_a_weakly_identified_split():
    # 걸음 정책 두 회차의 요청 수가 거의 같다(60·61): 측위 1회 비용과 걸음 센서 비용이 둘 다 '맞춤'으로 나오지만 분할은
    # 엉터리다(측위 0 · 걸음 센서 21). 요약과 계수표가 그 사실을 드러낸다.
    weak = [_battery("e1", "hourly", 1.0, noise=3.0), _battery("e2", "hourly", 1.0, noise=-4.0),
            _battery("d1", "step_budget[os] e_m=50", 60.0, s=1, noise=4.0),
            _battery("d2", "step_budget[os] e_m=50", 61.0, s=1, noise=-3.0)]
    tables, summary = energy_tables(weak, [], None, CFG, STATS)
    assert summary["status"] == "fitted" and summary["weak"] is True
    assert summary["condition"] == pytest.approx(275.0, rel=0.01) and summary["at_bound"] == ["requests"]
    assert summary["term_status"]["requests"] == "fitted" and summary["term_status"]["os_steps"] == "fitted"
    flags = tables["energy_fit"].set_index("term")["flags"]
    assert flags["requests"] == "weak · at_bound" and flags["os_steps"] == "weak" and flags["accel"] == ""
    # 맞추기에 쓴 회차 4개 모두 근거: 측위 비용은 D 두 회차가 근거로 센다
    assert tables["energy_fit"].set_index("term").loc["requests", "support_runs"] == 2
    no_fit = energy_tables([], [], None, CFG, STATS)[1]
    assert (no_fit["condition"], no_fit["weak"], no_fit["at_bound"]) == (None, False, [])


def test_energy_tables_without_sleep_runs_keep_headers_and_explain():
    awake_only = [_battery("old", "continuous_10m", u=1.0, regime="awake")]
    tables, summary = energy_tables(awake_only, _replays(), None, CFG, STATS)
    assert summary["status"] == "no_runs" and summary["n_runs"] == 0
    assert tables["energy_fit"].empty and tables["energy_lomo"].empty and tables["energy_paired"].empty
    est = tables["energy_estimates"]
    assert est["est_mah_per_h"].isna().all() and set(est["reason"]) == {"no_fit"}
    assert tables["energy_policy"]["est_lo"].isna().all()
    empty, s2 = energy_tables([], [], None, CFG, STATS)
    assert all(list(empty[k].columns) for k in empty) and s2["status"] == "no_runs"


def test_policy_table_interval_needs_most_bootstrap_fits():
    est = pd.DataFrame(_replays())
    fit = fit_energy(pd.DataFrame([_battery("e1", "hourly", 1.0), _battery("e2", "hourly", 1.0)]))
    # 기본·단발 측위 계수를 맞출 회차가 hourly뿐이면 requests는 지지 부족(같은 방식 2회차라도 값이 같아 일차종속)
    t = policy_table(est, fit, [fit] * 4, None, "sleep").set_index("run")
    assert t.loc["fixed_30s", "reason"] in {"unidentified:requests"}
    assert pd.isna(t.loc["fixed_30s", "est_lo"])
