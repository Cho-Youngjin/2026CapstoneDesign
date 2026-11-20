"""배터리 추정 모델의 계수 맞추기·예측·검증(2026-11-21 설계 3·4장). 답을 손으로 셀 수 있는 합성 회차만 쓴다."""
import numpy as np
import pandas as pd
import pytest

from analysis.energy_model import (bootstrap_fits, fit_energy, fit_table, leave_one_method_out, leave_one_out,
                                   needed_terms, nnls, predict_energy)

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
    loo = leave_one_out(runs)
    assert len(loo) == 10 and loo["error"].abs().max() == pytest.approx(0, abs=1e-6)   # 잡음이 없으면 맞힌다
    one_a = runs[runs["session"] != "a2"]
    loo1 = leave_one_out(one_a).set_index("session")
    # 회차가 하나뿐인 a1을 빼도 c 회차들의 연속 측위 비율 차이로 continuous를 맞춰 예측한다
    assert loo1.loc["a1", "predicted"] == pytest.approx(100.0)
    lomo = leave_one_method_out(runs).set_index("method")
    # D를 통째로 빼면 걸음 센서 항의 근거가 없다 — 재지 않은 os 정책은 추정할 수 없다는 뜻이다
    assert lomo.loc["step_budget[os] e_m=50", "reason"] == "unidentified:os_steps"
    assert lomo.loc["fixed_30s", "predicted"] == pytest.approx(lomo.loc["fixed_30s", "measured"])
    assert set(lomo.columns) >= {"n_runs", "rel_error"}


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
