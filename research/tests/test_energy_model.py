"""배터리 추정 모델의 계수 맞추기·예측·검증(2026-11-21 설계 3·4장). 답을 손으로 셀 수 있는 합성 회차만 쓴다."""
import numpy as np
import pandas as pd
import pytest

import analysis.energy_model as energy_model
from analysis.energy_model import (FIT_COLS, WEAK_CONDITION, bootstrap_fits, fit_energy, fit_table,
                                   leave_one_method_out, leave_one_out, needed_terms, nnls, predict_energy)

# 참값: 기본 40 mAh/h, 측위 1회 0.25 mAh, 연속 측위 60 mAh/h, 걸음 센서(os) 5 mAh/h, 활동 인식 3 mAh/h
TRUE = {"base": 40.0, "requests": 0.25, "continuous": 60.0, "os_steps": 5.0, "activity": 3.0}


def _run(session, method, requests_per_h=0.0, continuous_share=0.0, os_steps=0, activity=0, hours=1.0,
         noise=0.0, requests=None, req_duration_s=None):
    y = (TRUE["base"] + TRUE["requests"] * requests_per_h + TRUE["continuous"] * continuous_share
         + TRUE["os_steps"] * os_steps + TRUE["activity"] * activity + noise)
    return {"session": session, "method": method, "hours": hours, "mah_per_h": y,
            "requests_per_h": requests_per_h, "continuous_share": continuous_share, "os_steps": os_steps,
            "activity": activity, "accel": 0,
            "requests": requests if requests is not None else requests_per_h * hours,
            "req_duration_s": req_duration_s}


def _runs():
    return pd.DataFrame([
        _run("e1", "hourly", 1.0, hours=2.0), _run("e2", "hourly", 1.0, hours=1.0),
        _run("b1", "fixed_30s", 120.0), _run("b2", "fixed_30s", 118.0),
        _run("d1", "step_budget[os] e_m=50", 80.0, os_steps=1), _run("d2", "step_budget[os] e_m=50", 60.0, os_steps=1),
        _run("a1", "continuous_10m", continuous_share=1.0), _run("a2", "continuous_10m", continuous_share=1.0),
        _run("c1", "activity_gated", continuous_share=0.7, activity=1),
        _run("c2", "activity_gated", continuous_share=0.5, activity=1),
    ])


def test_nnls_matches_least_squares_when_unconstrained_and_clips_negative_terms():
    a = np.array([[1.0, 0.0], [1.0, 1.0], [1.0, 2.0]])
    assert nnls(a, np.array([1.0, 3.0, 5.0])) == pytest.approx([1.0, 2.0])
    # 최소제곱 기울기가 음수(−1)면 0으로 묶고 남은 열로 다시 푼다: 평균 2
    assert nnls(a, np.array([3.0, 2.0, 1.0])) == pytest.approx([2.0, 0.0])
    # 두 열이 같으면(일차종속) 한 열만 쓴 해를 낸다
    x = nnls(np.array([[1.0, 1.0], [2.0, 2.0]]), np.array([2.0, 4.0]))
    assert x @ np.array([1.0, 1.0]) == pytest.approx(2.0) and (x >= 0).all()
    with pytest.raises(ValueError):
        nnls(np.ones((3, 9)), np.ones(3))


def test_fit_recovers_true_coefficients_from_noise_free_runs():
    fit = fit_energy(_runs(), regime="sleep")
    for term, value in TRUE.items():
        assert fit.coef[term] == pytest.approx(value, abs=1e-6), term
    assert fit.status["accel"] == "off"                                # 수면 체제는 가속도 항을 넣지 않는다
    # 1시간 주기(시간당 1회)는 측위 비용이 꼭 필요한 회차로 세지 않는다(NEGLIGIBLE_REQUESTS_PER_H)
    assert fit.support["requests"] == {"fixed_30s": 2, "step_budget[os] e_m=50": 2}
    assert fit.n_runs == 10 and needed_terms({"requests_per_h": 1.0}) == set()
    assert needed_terms({"requests_per_h": 60.0, "os_steps": 1}) == {"requests", "os_steps"}


def test_predict_reasons():
    fit = fit_energy(_runs())
    assert predict_energy(fit, {"requests_per_h": 60.0, "os_steps": 1})[0] == pytest.approx(40 + 15 + 5)
    assert predict_energy(fit, {"accel": 1, "requests_per_h": 60.0}) == (None, "awake_only")
    assert predict_energy(None, {"requests_per_h": 1.0}) == (None, "no_fit")
    without_c = fit_energy(_runs()[~_runs()["method"].eq("activity_gated")])
    assert without_c.status["activity"] == "unsupported"
    assert predict_energy(without_c, {"continuous_share": 0.6, "activity": 1}) == (None, "unidentified:activity")
    # 깨움 체제 모델에서는 가속도 항도 지지 회차가 있어야 맞춘다
    assert predict_energy(fit_energy(_runs(), regime="awake"), {"accel": 1}) == (None, "unidentified:accel")


def test_runs_needing_an_unfitted_term_leave_the_fit():
    # D 두 회차의 요청 수가 같으면 측위 비용과 걸음 센서 비용을 가를 수 없다(일차종속). 걸음 센서 항을 빼면 D는
    # 설명할 수 없는 회차라 맞추기에서 빠지고, 남은 E로 상수항만 맞춘다 — D의 몫이 상수항에 섞이지 않는다.
    runs = pd.DataFrame([_run("e1", "hourly", 1.0), _run("e2", "hourly", 1.0),
                         _run("d1", "d", 60.0, os_steps=1), _run("d2", "d", 60.0, os_steps=1)])
    fit = fit_energy(runs)
    assert fit.status["os_steps"] == "collinear" and fit.status["requests"] == "unsupported"
    assert fit.sessions == ["e1", "e2"] and fit.coef["base"] == pytest.approx(40.25)
    # 설명할 수 있는 회차가 하나도 없으면 모델이 없다
    only_d = pd.DataFrame([_run("d1", "d", 60.0, os_steps=1), _run("d2", "d", 60.0, os_steps=1)])
    assert fit_energy(only_d) is None


def test_requests_fallback_uses_gnss_time_equivalence():
    # 단발 측위 방식이 하나도 없고(지지 부족) 연속 측위 비용과 폰의 평균 측위 대기(6초)만 알 때
    runs = pd.DataFrame([_run("a1", "continuous_10m", continuous_share=1.0),
                         _run("a2", "continuous_10m", continuous_share=0.5),
                         _run("e1", "hourly", 1.0, requests=1, req_duration_s=6.0)])
    fit = fit_energy(runs)
    assert fit.status["requests"] == "fallback"
    assert fit.req_duration_s == pytest.approx(6.0)
    assert fit.coef["requests"] == pytest.approx(fit.coef["continuous"] * 6 / 3600)


def test_weights_follow_hours():
    # 같은 방식 두 회차가 어긋나면 긴 회차 쪽으로 맞춘다: (2 × 50 + 1 × 44) / 3 = 48
    runs = pd.DataFrame([_run("e1", "hourly", hours=2.0, noise=10.0), _run("e2", "hourly", hours=1.0, noise=4.0)])
    assert fit_energy(runs).coef["base"] == pytest.approx(48.0)


def test_leave_one_out_and_method_out():
    runs = _runs()
    loo = leave_one_out(runs).set_index("session")
    assert len(loo) == 10
    # .max()는 NaN을 건너뛰므로(예전에는 10행 중 6행만 확인됐다) 행마다 이유와 값을 따로 확인한다.
    # D·C는 회차가 둘뿐이라 하나를 빼면 걸음 센서·활동 인식 항의 근거가 1개 — 예측하지 못한다.
    unidentified = {"d1": "unidentified:os_steps", "d2": "unidentified:os_steps",
                    "c1": "unidentified:activity", "c2": "unidentified:activity"}
    assert loo["reason"].dropna().to_dict() == unidentified
    assert loo.loc[list(unidentified), "predicted"].isna().all() and loo.loc[list(unidentified), "error"].isna().all()
    rest = loo.drop(index=list(unidentified))
    assert len(rest) == 6 and rest["predicted"].notna().all() and rest["error"].notna().all()
    assert rest["error"].abs().max() == pytest.approx(0, abs=1e-6)         # 잡음이 없으면 맞힌다
    assert rest["predicted"].to_dict() == pytest.approx({"e1": 40.25, "e2": 40.25, "b1": 70.0, "b2": 69.5,
                                                         "a1": 100.0, "a2": 100.0})
    one_a = runs[runs["session"] != "a2"]
    loo1 = leave_one_out(one_a).set_index("session")
    # 회차가 하나뿐인 a1을 빼도 c 회차들의 연속 측위 비율 차이로 continuous를 맞춰 예측한다
    assert loo1.loc["a1", "predicted"] == pytest.approx(100.0)
    lomo = leave_one_method_out(runs).set_index("method")
    # D를 통째로 빼면 걸음 센서 항의 근거가 없다 — 재지 않은 os 정책은 추정할 수 없다는 뜻이다
    assert lomo.loc["step_budget[os] e_m=50", "reason"] == "unidentified:os_steps"
    assert lomo.loc["fixed_30s", "predicted"] == pytest.approx(lomo.loc["fixed_30s", "measured"])
    assert set(lomo.columns) >= {"n_runs", "rel_error"}
    # 방식마다 이유와 값을 따로 확인한다(NaN이 빠진 채 통과하지 않게)
    assert lomo["reason"].dropna().to_dict() == {"step_budget[os] e_m=50": "unidentified:os_steps",
                                                 "activity_gated": "unidentified:activity"}
    ok = lomo.drop(index=["step_budget[os] e_m=50", "activity_gated"])
    assert ok["predicted"].to_dict() == pytest.approx({"continuous_10m": 100.0, "fixed_30s": 69.75, "hourly": 40.25})
    assert lomo["n_runs"].to_dict() == {"activity_gated": 2, "continuous_10m": 2, "fixed_30s": 2, "hourly": 2,
                                        "step_budget[os] e_m=50": 2}


def test_loo_and_lomo_never_see_the_held_out_run():
    # 잡음이 있는 두 회차(50·44)의 모델에서 하나를 빼면 남은 하나의 값이 그대로 예측이다. 뺀 회차가 맞추기에 새어 들면
    # (시간 가중 평균 48 등) 두 값 사이가 나온다.
    runs = pd.DataFrame([_run("e1", "hourly", hours=2.0, noise=10.0), _run("e2", "hourly_b", hours=1.0, noise=4.0)])
    loo = leave_one_out(runs).set_index("session")
    assert loo.loc["e1", "predicted"] == pytest.approx(44.0) and loo.loc["e1", "error"] == pytest.approx(-6.0)
    assert loo.loc["e2", "predicted"] == pytest.approx(50.0) and loo.loc["e2", "rel_error"] == pytest.approx(6 / 44)
    lomo = leave_one_method_out(runs).set_index("method")
    assert lomo.loc["hourly", "predicted"] == pytest.approx(44.0)
    assert lomo.loc["hourly_b", "predicted"] == pytest.approx(50.0)


def test_fit_table_and_bootstrap():
    fit = fit_energy(_runs())
    t = fit_table(fit).set_index("term")
    assert t.loc["base", "support_runs"] == 10 and t.loc["accel", "status"] == "off"
    assert t.loc["requests", "support_methods"] == "fixed_30s(2) · step_budget[os] e_m=50(2)"
    assert fit_table(None).empty and list(fit_table(None).columns)[0] == "term"
    noisy = _runs()
    noisy["mah_per_h"] += np.where(np.arange(len(noisy)) % 2 == 0, 2.0, -2.0)
    fits = bootstrap_fits(noisy, reps=30, seed=3)
    assert len(fits) == 30 and all(f is not None for f in fits)
    again = bootstrap_fits(noisy, reps=30, seed=3)
    assert [f.coef["base"] for f in fits] == [f.coef["base"] for f in again]       # 시드가 같으면 같다
    assert bootstrap_fits(noisy.iloc[0:0], reps=5) == []


def test_bootstrap_resamples_within_each_method_keeping_its_size(monkeypatch):
    # 방식마다 회차 수 그대로(복원 추출), 다른 방식의 회차는 섞이지 않는다 — 맞추기로 넘어가는 표를 가로채 확인한다
    seen = []
    real = energy_model.fit_energy

    def spy(frame, *args, **kwargs):
        seen.append(frame)
        return real(frame, *args, **kwargs)

    monkeypatch.setattr(energy_model, "fit_energy", spy)
    runs = _runs()
    runs.loc[len(runs)] = _run("a3", "continuous_10m", continuous_share=1.0)        # 방식마다 회차 수가 같지 않게
    bootstrap_fits(runs, reps=25, seed=7)
    assert len(seen) == 25
    original = runs.groupby("method")["session"].apply(set).to_dict()
    for frame in seen:
        assert frame.groupby("method").size().to_dict() == runs.groupby("method").size().to_dict()
        for method, sessions in frame.groupby("method")["session"].apply(set).items():
            assert sessions <= original[method]


def test_min_support_counts_distinct_sessions_not_resampled_duplicates():
    # 같은 D 회차를 두 번 뽑은 표본은 걸음 센서 근거가 회차 하나뿐이다 — 두 번 센 '2개'로 맞춘다고 하면 안 된다
    base = _runs()
    d1 = base[base["session"] == "d1"]
    dup = pd.concat([base[~base["session"].isin(["d1", "d2"])], d1, d1], ignore_index=True)     # d1이 두 번, d2는 없다
    assert (dup["session"] == "d1").sum() == 2 and not (dup["session"] == "d2").any()
    fit = fit_energy(dup)
    assert fit.status["os_steps"] == "unsupported" and "d1" not in fit.sessions
    # 부트스트랩 표본에서도 항을 맞췄다면 서로 다른 회차가 min_support개 이상이다
    fits = bootstrap_fits(_runs(), reps=60, seed=1)
    assert any(f.status["os_steps"] == "unsupported" for f in fits)             # 같은 D를 두 번 뽑은 표본이 있다
    for f in fits:
        if f.status["os_steps"] == "fitted":
            assert {"d1", "d2"} <= set(f.sessions)
        for term in ("requests", "continuous", "os_steps", "activity"):
            if f.status[term] == "fitted":
                assert sum(f.support[term].values()) >= 2, term


def test_support_columns_agree_with_status():
    # 맞추기에 실제로 쓴 회차에서 센다: 못 맞춘 항은 근거 회차 0, 맞춘 항은 min_support 이상, base는 쓴 회차 전부
    runs = pd.DataFrame([_run("e1", "hourly", 1.0), _run("e2", "hourly", 1.0),
                         _run("d1", "d", 60.0, os_steps=1), _run("d2", "d", 60.0, os_steps=1)])
    fit = fit_energy(runs)
    t = fit_table(fit).set_index("term")
    assert t.loc["requests", "status"] == "unsupported" and t.loc["requests", "support_runs"] == 0
    assert t.loc["os_steps", "status"] == "collinear" and t.loc["os_steps", "support_runs"] == 0
    assert t.loc["base", "support_runs"] == 2 and t.loc["base", "support_methods"] == "hourly(2)"
    full = fit_table(fit_energy(_runs())).set_index("term")
    assert full.loc["base", "support_runs"] == 10
    assert full.loc["base", "support_methods"] == ("activity_gated(2) · continuous_10m(2) · fixed_30s(2) · "
                                                   "hourly(2) · step_budget[os] e_m=50(2)")
    for table in (t, full):
        for term, row in table.iterrows():
            if row["status"] == "fitted" and term != "base":
                assert row["support_runs"] >= 2, term
            elif row["status"] in ("unsupported", "collinear", "off"):
                assert row["support_runs"] == 0 and row["support_methods"] == "", term


def test_near_collinear_terms_are_flagged_weak_and_zero_coefficients_at_bound():
    # D 두 회차의 요청 수가 거의 같으면(60·61) 측위 1회 비용과 걸음 센서 비용을 가를 근거가 거의 없다. 조건수 1e8에는 안
    # 걸려 둘 다 맞췄다고 나오지만 분할은 엉터리다(측위 0·걸음 센서 20 — 참값은 0.25·5). 그 사실을 표에 드러낸다.
    runs = pd.DataFrame([_run("e1", "hourly", 1.0, noise=3.0), _run("e2", "hourly", 1.0, noise=-4.0),
                         _run("d1", "d", 60.0, os_steps=1, noise=4.0), _run("d2", "d", 61.0, os_steps=1, noise=-3.0)])
    fit = fit_energy(runs)
    assert fit.status["requests"] == "fitted" and fit.status["os_steps"] == "fitted"     # 일차종속 컷은 안 걸린다
    assert fit.condition == pytest.approx(275.0, rel=0.01) and fit.weak and WEAK_CONDITION == 30.0
    assert fit.coef["requests"] == 0.0 and fit.at_bound == ["requests"]
    assert fit.coef["os_steps"] == pytest.approx(20.9, abs=0.1)
    table = fit_table(fit)
    assert list(table.columns) == FIT_COLS and {"condition", "flags"} <= set(FIT_COLS)
    t = table.set_index("term")
    assert t.loc["requests", "flags"] == "weak · at_bound" and t.loc["os_steps", "flags"] == "weak"
    assert t.loc["base", "flags"] == "weak"
    assert t.loc["requests", "condition"] == pytest.approx(fit.condition)
    # 맞추지 않은 항(unsupported·off)에는 조건수도 표시도 없다
    assert t.loc["accel", "flags"] == "" and pd.isna(t.loc["accel", "condition"])


def test_rows_with_non_finite_hours_or_rate_are_left_out_of_the_fit():
    # 시간당 mAh나 시간이 NaN·무한대·0 이하인 행이 섞이면 설계 행렬이 NaN이 돼 nnls가 조용히 0 계수를 낸다(base = 0).
    # 그런 행은 맞추기에서 빼고(fit.sessions에 없다), 나머지로 맞춘 결과는 깨끗한 회차만 넣은 것과 같다.
    bad = pd.DataFrame([_run("x1", "hourly", 1.0), _run("x2", "hourly", 1.0), _run("x3", "hourly", 1.0),
                        _run("x4", "hourly", 1.0), _run("x5", "hourly", 1.0)])
    bad.loc[0, "mah_per_h"] = np.nan
    bad.loc[1, "mah_per_h"] = np.inf
    bad.loc[2, "hours"] = np.nan
    bad.loc[3, "hours"] = np.inf
    bad.loc[4, "hours"] = 0.0
    clean = fit_energy(_runs())
    fit = fit_energy(pd.concat([_runs(), bad], ignore_index=True))
    assert fit.sessions == clean.sessions and fit.n_runs == 10
    for term, value in clean.coef.items():
        assert fit.coef[term] == pytest.approx(value, abs=1e-9), term
    assert fit.coef["base"] == pytest.approx(40.0, abs=1e-6) and fit.condition == pytest.approx(clean.condition)
    assert fit_energy(bad) is None                                   # 맞출 수 있는 회차가 하나도 없으면 모델이 없다
    # 부트스트랩·LOO·LOMO도 같은 길로 간다 — 값이 있는 회차만 센다
    assert all(f is not None and f.coef["base"] > 0 for f in bootstrap_fits(pd.concat([_runs(), bad]), reps=5, seed=1))


def test_well_conditioned_fit_has_no_flags():
    fit = fit_energy(_runs())
    assert fit.condition < WEAK_CONDITION and not fit.weak and fit.at_bound == []
    t = fit_table(fit).set_index("term")
    assert (t["flags"] == "").all() and t.loc["base", "condition"] == pytest.approx(fit.condition)
    assert fit_energy(pd.DataFrame([_run("e1", "hourly", hours=2.0), _run("e2", "hourly", hours=1.0)])).condition \
        == pytest.approx(1.0)                                                      # 상수항만이면 설계 열이 하나다
