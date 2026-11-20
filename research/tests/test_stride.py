"""개인 보폭 학습 평가(2026-11-21 설계 5장): 예산 맞춤 지표와 pilot 규칙."""
import pandas as pd
import pytest

from analysis.geo import offset
from analysis.stride import budget_calibration, choose_quantile, stride_row
from conftest import LAT0, LNG0, T0


def _fixes(rows):
    """rows: (초, 북쪽 m, 오차, 직전 뒤 걸음, 상태, 종류)."""
    out = []
    for sec, north, acc, steps, state, kind in rows:
        lat, lng = offset(LAT0, LNG0, 0.0, north)
        out.append({"t_ms": T0 + sec * 1000, "lat": lat, "lng": lng, "accuracy_m": acc,
                    "steps_since_prev": steps, "state": state, "kind": kind})
    return pd.DataFrame(out)


def test_budget_calibration_uses_walking_budget_pairs_only():
    f = _fixes([
        (0, 0, 5, 0, "walking", "single"),
        (40, 45, 5, 60, "walking", "single"),      # (5 + 45) / 50 = 1.0 — 넘지 않는다
        (80, 95, 5, 60, "walking", "single"),      # (5 + 50) / 50 = 1.1 — 넘는다
        (85, 96, 5, 2, "walking", "single"),       # 2걸음: 예산 측위가 아니다
        (125, 140, 30, 60, "walking", "single"),   # 오차 30m: 빼고
        (165, 180, 5, 60, "walking", "single"),    # 앞 측위 오차가 30m라 빼고
        (205, 220, 5, 60, "still", "single"),      # 멈춤 상태
        (400, 260, 5, 60, "walking", "single"),    # 195초 뒤: 빼고
        (440, 300, 5, 60, "walking", "continuous"),
    ])
    c = budget_calibration(f, 50.0)
    assert c["pairs"] == 2
    assert c["ratio_median"] == pytest.approx(1.05, abs=1e-3)
    assert c["exceed_rate"] == pytest.approx(0.5)
    assert budget_calibration(f.iloc[:1], 50.0) == {"pairs": 0, "ratio_median": None, "ratio_p90": None,
                                                    "exceed_rate": None}


def test_stride_row_reads_learned_stride_from_policy_stats():
    f = _fixes([(0, 0, 5, 0, "walking", "single"), (40, 40, 5, 60, "walking", "single")])
    learn = stride_row(f, {"total_fixes": 2, "policy_stats": {"stride_learned_m": 0.68, "stride_samples": 9}},
                       {"e_m": "50", "stride_learn": "true"})
    assert (learn["stride_learn"], learn["stride_q"], learn["learned_m"], learn["samples"]) == (True, 0.75, 0.68, 9)
    assert learn["stride_m"] == 0.75 and learn["pairs"] == 1 and learn["fixes"] == 2
    fixed = stride_row(f, {"total_fixes": 2}, {"e_m": "25", "stride_m": "0.9"})
    assert (fixed["stride_learn"], fixed["stride_q"], fixed["learned_m"], fixed["e_m"]) == (False, None, None, 25.0)


def _rows(pilot_fixed, pilot_learn, eval_learn=0.9):
    rows = []
    for session, use, run, exceed in [("p1", "pilot", "fixed", pilot_fixed), ("p2", "pilot", "fixed", pilot_fixed),
                                      ("p1", "pilot", "learn", pilot_learn), ("p2", "pilot", "learn", pilot_learn),
                                      ("e1", "eval", "learn", eval_learn), ("e1", "eval", "fixed", 0.0)]:
        rows.append({"session": session, "use": use, "run": run, "pairs": 10, "exceed_rate": exceed})
    return pd.DataFrame(rows)


def test_choose_quantile_follows_the_pilot_rule_only():
    keep = choose_quantile(_rows(0.20, 0.24), "fixed", "learn", "learn q9")
    assert keep["chosen_run"] == "learn" and keep["pilot_sessions"] == ["p1", "p2"]
    assert keep["pilot_exceed_fixed"] == pytest.approx(0.20) and keep["pilot_pairs_learn"] == 20
    up = choose_quantile(_rows(0.20, 0.30), "fixed", "learn", "learn q9")
    assert up["chosen_run"] == "learn q9"
    # 평가(eval) 세션은 아무리 나빠도 고르는 데 쓰지 않는다
    assert choose_quantile(_rows(0.20, 0.24, eval_learn=1.0), "fixed", "learn", "learn q9")["chosen_run"] == "learn"
    none = choose_quantile(pd.DataFrame(columns=["session", "use", "run", "pairs", "exceed_rate"]),
                           "fixed", "learn", "learn q9")
    assert none["chosen_run"] == "learn" and "견주지 못했다" in none["reason"]
