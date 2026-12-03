"""배터리 추정 모델 결과표(2026-11-21 설계 5장)."""
import json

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


def test_select_runs_rejects_non_finite_rate_and_hours():
    rows = [_battery("nan_rate", "m"), _battery("inf_rate", "m"), _battery("nan_hours", "m"),
            _battery("inf_hours", "m"), _battery("ok", "m")]
    rows[0]["mah_per_h"] = float("nan")
    rows[1]["mah_per_h"] = float("inf")
    rows[2]["hours"] = float("nan")
    rows[3]["hours"] = float("inf")
    runs = select_runs(pd.DataFrame(rows), "sleep", 0.4).set_index("session")
    assert runs["why_not"].to_dict() == {"nan_rate": "no_rate", "inf_rate": "no_rate", "nan_hours": "short",
                                         "inf_hours": "bad_hours", "ok": None}
    tables, summary = energy_tables(rows, [], None, CFG, STATS)         # 무한대 회차가 모델을 깨지 않는다
    assert summary["n_runs"] == 1 and summary["coef"]["base"] == pytest.approx(40.0)


def test_energy_tables_end_to_end():
    battery_summary = pd.DataFrame([{"method": "fixed_30s", "regime": "sleep", "n": 2, "mah_per_h_mean": 70.0},
                                    {"method": "fixed_30s", "regime": "awake", "n": 1, "mah_per_h_mean": 150.0}])
    tables, summary = energy_tables(_batteries(), _replays(), battery_summary, CFG, STATS)
    runs = tables["energy_runs"].set_index("session")
    assert list(tables["energy_runs"].columns) == ENERGY_RUN_COLS
    assert runs.loc["b1", "fitted"] == pytest.approx(70.0, abs=1.5) and runs.loc["old", "fitted"] is None
    # b1(잡음 -1)을 빼면 같은 방식의 남은 회차 b2(잡음 +1)가 그 몫을 정한다 — 참값 70이 아니라 b2쪽(≈71)으로 예측하고,
    # 반대로 b2를 빼면 b1쪽(≈69)이다. 실수 열에서 NaN은 `is not None`을 통과하므로 값을 직접 확인한다.
    assert runs.loc["b1", "loo_predicted"] == pytest.approx(71.0, abs=0.5)
    assert runs.loc["b2", "loo_predicted"] == pytest.approx(69.0, abs=0.5)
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


def _full_fit():
    """합성 회차 전체(맞추기 후보 10개)로 맞춘 모델 — 모든 재생 설정을 추정할 수 있다."""
    runs = select_runs(pd.DataFrame(_batteries()), "sleep", 0.4)
    return fit_energy(runs[runs["why_not"].isna()].reset_index(drop=True), "sleep", 2)


def test_policy_table_interval_needs_at_least_half_of_the_replicates_to_estimate():
    # 부트스트랩 모델 100개 중 추정을 내는 것(None이 아닌 모델)이 절반 미만이면 구간을 비우고, 정확히 절반이면 채운다.
    est, fit = pd.DataFrame(_replays()), _full_fit()

    def row(ok: int, total: int = 100):
        t = policy_table(est, fit, [fit] * ok + [None] * (total - ok), None, "sleep").set_index("run")
        return t.loc["time_speed e_m=50"]

    below = row(49)
    assert below["est_mah_per_h"] == pytest.approx(40 + 0.25 * 150, abs=1.5)       # 점 추정은 그대로 있다
    assert pd.isna(below["est_lo"]) and pd.isna(below["est_hi"])
    half = row(50)
    assert half["est_lo"] <= half["est_mah_per_h"] <= half["est_hi"]
    assert half["est_hi"] - half["est_lo"] > 0                                     # 세션을 다시 뽑은 만큼 폭이 있다
    assert pd.isna(row(0)["est_lo"])                                               # 추정하는 모델이 하나도 없다
    t = policy_table(est, fit, [], None, "sleep").set_index("run")                 # 부트스트랩을 껐다
    assert t.loc["time_speed e_m=50", "est_mah_per_h"] > 0 and pd.isna(t.loc["time_speed e_m=50", "est_lo"])


def test_policy_table_explains_why_an_interval_is_missing():
    # 구간이 비었다는 사실만으로는 '구간이 없다'와 '좁다'를 가를 수 없다 — interval_reason이 이유를 적는다(구간이 있으면 None).
    assert POLICY_COLS[-1] == "interval_reason" and POLICY_COLS[-2:] == ["measured_mah_per_h", "interval_reason"]
    est, fit = pd.DataFrame(_replays()), _full_fit()

    def row(fits):
        return policy_table(est, fit, fits, None, "sleep").set_index("run").loc["time_speed e_m=50"]

    assert row([fit] * 50 + [None] * 50)["interval_reason"] is None               # 절반이 추정해 구간이 있다
    assert row([fit] * 49 + [None] * 51)["interval_reason"] == "unstable"         # 절반 미만이라 불안정
    assert row([None] * 10)["interval_reason"] == "unstable"
    assert row([])["interval_reason"] == "no_bootstrap"                           # 부트스트랩을 껐거나 맞출 회차가 없다
    # 점 추정이 없는 설정은 그 이유를 그대로 적는다
    thin = fit_energy(pd.DataFrame([_battery("e1", "hourly", 1.0), _battery("e2", "hourly", 1.0)]))
    t = policy_table(est, thin, [thin] * 4, None, "sleep").set_index("run")
    assert t.loc["fixed_30s", "interval_reason"] == t.loc["fixed_30s", "reason"] == "unidentified:requests"
    tables, _ = energy_tables(_batteries(), _replays(), None, CFG, STATS)
    pol = tables["energy_policy"].set_index("run")
    assert pol.loc["time_speed e_m=50", "interval_reason"] is None
    assert pol.loc["step_budget[adaptive] e_m=50", "interval_reason"] == "awake_only"
    assert pol["interval_reason"].isna().sum() == pol["est_lo"].notna().sum()     # 이유가 없는 설정 = 구간이 있는 설정
    off, _ = energy_tables(_batteries(), _replays(), None, {**CFG, "bootstrap": 0}, STATS)
    assert off["energy_policy"].set_index("run").loc["time_speed e_m=50", "interval_reason"] == "no_bootstrap"


def test_summary_reports_leave_one_method_out_errors():
    # 1시간 주기 두 방식(50.25·44.25 mAh/h)만 있으면 한 방식을 빼면 남은 방식의 값이 그대로 예측이다: 오차는 ∓6.
    two = [_battery("e1", "hourly", 1.0, hours=2.0, noise=10.0), _battery("e2", "hourly_b", 1.0, noise=4.0)]
    tables, summary = energy_tables(two, [], None, CFG, STATS)
    assert (summary["lomo_total"], summary["lomo_n"]) == (2, 2)
    assert summary["lomo_mae"] == pytest.approx(6.0)
    assert summary["lomo_mean_abs_rel"] == pytest.approx((6 / 50.25 + 6 / 44.25) / 2)
    assert summary["loo_n"] == 2 and summary["loo_mae"] == pytest.approx(6.0)        # 예전 열쇠는 그대로 있다
    full_tables, full = energy_tables(_batteries(), _replays(), None, CFG, STATS)
    lomo = full_tables["energy_lomo"]
    ok = lomo[lomo["predicted"].notna()]
    assert (full["lomo_total"], full["lomo_n"]) == (len(lomo), len(ok)) == (5, 3)    # D·C는 방식째 빼면 항을 못 맞춘다
    assert full["lomo_mae"] == pytest.approx(ok["error"].astype(float).abs().mean())
    assert full["lomo_mean_abs_rel"] == pytest.approx(ok["rel_error"].astype(float).abs().mean())
    assert 0 <= full["lomo_mae"] < 5 and full["loo_n"] == 6
    # 방식이 하나뿐이면 빼고 나면 맞출 회차가 없어 LOMO 예측이 없다 — 값은 null(None)이다
    lone = energy_tables([_battery("e1", "hourly", 1.0), _battery("e2", "hourly", 1.0)], [], None, CFG, STATS)[1]
    assert (lone["lomo_total"], lone["lomo_n"], lone["lomo_mae"], lone["lomo_mean_abs_rel"]) == (1, 0, None, None)
    none = energy_tables([], [], None, CFG, STATS)[1]
    assert (none["lomo_total"], none["lomo_n"], none["lomo_mae"], none["lomo_mean_abs_rel"]) == (0, 0, None, None)
    for s in (summary, full, lone, none):
        json.loads(json.dumps(s, allow_nan=False))                                    # 표준 JSON으로 쓸 수 있다


def test_replays_without_features_get_no_estimate_instead_of_zero_filled_ones():
    rows = [r for r in _replays() if r["use"] == "eval" and r["run"] == "fixed_30s"]      # s0·s1·s2 (r = 110·120·115)
    broken = {**_replay("s3", "eval", "fixed_30s", "fixed_30s", "os", r=0.0), "requests_per_h": None}
    only_broken = {**_replay("s3", "eval", "time_speed e_m=50", "time_speed", "os", r=0.0), "requests_per_h": None,
                   "continuous_share": None}
    tables, _ = energy_tables(_batteries(), rows + [broken, only_broken], None, CFG, STATS)
    est = tables["energy_estimates"].set_index(["session", "run"])
    assert est.loc[("s3", "fixed_30s"), "reason"] == "no_features" and pd.isna(est.loc[("s3", "fixed_30s"), "est_mah_per_h"])
    assert est.loc[("s0", "fixed_30s"), "reason"] is None and est.loc[("s0", "fixed_30s"), "est_mah_per_h"] > 0
    pol = tables["energy_policy"].set_index("run")
    # 평균은 특징값이 있는 세션들만으로 낸다 — 0으로 채워 세면 (110+120+115+0)/4가 돼 추정이 크게 낮아진다
    assert pol.loc["fixed_30s", "n_sessions"] == 3
    assert pol.loc["fixed_30s", "est_mah_per_h"] == pytest.approx(40 + 0.25 * 115, abs=1.5)
    t = pol.loc["time_speed e_m=50"]                                             # 특징값이 있는 행이 하나도 없다
    assert t["reason"] == "no_features" and t["interval_reason"] == "no_features" and pd.isna(t["est_mah_per_h"])
    assert t["n_sessions"] == 0


def test_why_not_lists_the_terms_a_lone_run_could_not_fit():
    # 걸음 센서·측위 비용을 근거로 삼을 D 회차가 하나뿐이면(min_support=2) 두 항 모두 맞추지 못하고, 그 항이 필요한
    # D 회차는 맞추기에서 빠진다. 이유는 못 맞춘 항을 알파벳 순으로 나열한다.
    batteries = [_battery("e1", "hourly", 1.0), _battery("e2", "hourly", 1.0), _battery("d1", "d", 80.0, s=1)]
    tables, summary = energy_tables(batteries, [], None, CFG, STATS)
    runs = tables["energy_runs"].set_index("session")
    assert runs.loc["d1", "why_not"] == "unfitted:os_steps,requests" and not runs.loc["d1", "used"]
    assert runs.loc[["e1", "e2"], "why_not"].isna().all() and runs.loc[["e1", "e2"], "used"].all()
    assert summary["n_runs"] == 2 and summary["term_status"]["os_steps"] == "unsupported"


def test_policy_table_falls_back_to_pilot_sessions_when_there_are_no_eval_rows():
    est = pd.DataFrame(_replays()).assign(use="pilot")           # 평가용(eval)이 하나도 없다 — p0도 범위에 든다
    t = policy_table(est, _full_fit(), [], None, "sleep").set_index("run")
    assert (t["scope"] == "pilot").all()
    assert t.loc["fixed_30s", "n_sessions"] == 4                 # s0·s1·s2·p0
    assert t.loc["fixed_30s", "est_mah_per_h"] == pytest.approx(40 + 0.25 * (110 + 120 + 115 + 999) / 4, abs=2.0)
    with_eval = policy_table(pd.DataFrame(_replays()), _full_fit(), [], None, "sleep").set_index("run")
    assert (with_eval["scope"] == "eval").all() and with_eval.loc["fixed_30s", "n_sessions"] == 3


def test_measured_values_of_a_summary_without_regime_column_count_as_awake():
    est, fit = pd.DataFrame(_replays()), _full_fit()
    old = pd.DataFrame([{"method": "fixed_30s", "n": 3, "mah_per_h_mean": 150.0}])      # regime 열이 없는 예전 표
    awake = policy_table(est, fit, [], old, "awake").set_index("run")
    assert awake.loc["fixed_30s", "measured_n"] == 3 and awake.loc["fixed_30s", "measured_mah_per_h"] == 150.0
    sleep = policy_table(est, fit, [], old, "sleep").set_index("run")                  # 수면 체제 모델과는 섞지 않는다
    assert sleep.loc["fixed_30s", "measured_n"] == 0 and pd.isna(sleep.loc["fixed_30s", "measured_mah_per_h"])
    none = policy_table(est, fit, [], pd.DataFrame(), "awake").set_index("run")
    assert none.loc["fixed_30s", "measured_n"] == 0
