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


_A = dict(sec=0, north=0, acc=5, steps=0, state="walking", kind="single")
_B = dict(sec=40, north=45, acc=5, steps=60, state="walking", kind="single")


def _pair(a=None, b=None):
    """기준 쌍(40초·45m·60걸음, 둘 다 단발·보행·오차 5m)에서 한 가지씩만 바꾼 두 측위."""
    cols = ("sec", "north", "acc", "steps", "state", "kind")
    return _fixes([tuple({**_A, **(a or {})}[c] for c in cols), tuple({**_B, **(b or {})}[c] for c in cols)])


@pytest.mark.parametrize("a, b", [
    ({}, {"sec": 130}),                        # 130초 사이: 120초를 넘는다(걸음 예산과 상관없는 쌍)
    ({"kind": "continuous"}, {}),              # 앞 측위가 연속 측위
    ({}, {"kind": "continuous"}),
    ({"state": "still"}, {}),                  # 앞 측위가 멈춤 상태
    ({}, {"state": "still"}),
    ({}, {"steps": 19}),                       # 19걸음: 걸음 예산으로 잰 측위가 아니다
    ({}, {"steps": float("nan")}),
    ({"acc": 20.5}, {}),                       # 오차 20m 초과
    ({}, {"acc": 20.5}),
    ({"acc": float("nan")}, {}),               # 오차를 모르면(NaN) 비교가 거짓이라 걸러지지 않던 자리
    ({}, {"acc": float("nan")}),
])
def test_budget_calibration_each_condition_alone_drops_the_pair(a, b):
    assert budget_calibration(_pair(), 50.0)["pairs"] == 1            # 기준 쌍은 센다
    assert budget_calibration(_pair(a, b), 50.0)["pairs"] == 0


def test_budget_calibration_keeps_pairs_at_the_limits():
    # 120초 · 20걸음 · 오차 20m는 포함한다(경계 위)
    c = budget_calibration(_pair({"acc": 20.0}, {"sec": 120, "steps": 20, "acc": 20.0}), 50.0)
    assert c["pairs"] == 1 and c["ratio_median"] == pytest.approx((20 + 45) / 50)


def _battery(*readings):
    """(초, 잔량 %) — battery.csv에서 읽은 잔량(재생기가 정책에 넘기는 값)."""
    return pd.DataFrame([{"t_ms": T0 + sec * 1000, "level_pct": pct} for sec, pct in readings])


def test_budget_calibration_uses_the_doubled_budget_under_low_battery():
    # 배터리 20% 미만이면 정책이 E를 2배로 쓴다: 오차 5m + 90m는 E 50의 1.9가 아니라 실제 예산 100의 0.95다
    pair = _pair(b={"north": 90})
    assert budget_calibration(pair, 50.0)["ratio_median"] == pytest.approx(1.9, abs=1e-3)
    low = budget_calibration(pair, 50.0, _battery((-60, 19)))
    assert low["pairs"] == 1 and low["ratio_median"] == pytest.approx(0.95, abs=1e-3) and low["exceed_rate"] == 0
    # 20%는 낮은 배터리가 아니다(정책은 '20 미만'), 쌍 뒤의 읽기는 이 쌍의 예산을 바꾸지 않는다
    assert budget_calibration(pair, 50.0, _battery((-60, 20), (40, 19)))["ratio_median"] == pytest.approx(1.9, abs=1e-3)
    # 쌍 사이에 20% 경계를 넘으면 어느 예산으로 쟀는지 모른다 — 그 쌍은 뺀다
    assert budget_calibration(pair, 50.0, _battery((-60, 21), (20, 19)))["pairs"] == 0
    assert budget_calibration(pair, 50.0, _battery((-60, 19), (20, 20)))["pairs"] == 0
    # 경계를 넘지 않는 잔량 변화는 상관없다
    assert budget_calibration(pair, 50.0, _battery((-60, 19), (20, 18)))["ratio_median"] == pytest.approx(0.95, abs=1e-3)


def test_stride_row_passes_battery_levels_to_the_budget_fit():
    pair = _pair(b={"north": 90})
    row = stride_row(pair, {"total_fixes": 2}, {"e_m": "50"}, _battery((-60, 10)))
    assert row["e_m"] == 50.0 and row["ratio_median"] == pytest.approx(0.95, abs=1e-3)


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


def test_choose_quantile_compares_only_pilot_sessions_with_both_runs():
    # p2는 학습판 재생이, p3는 고정판 재생이 실패해 행이 없다. 두 판을 다른 세션 묶음으로 모으면 학습판 쪽에만 p3(0.9)가
    # 들어가 초과율이 0.57로 부풀어 분위수 0.9판을 고른다 — 두 판이 다 있는 p1만 견주면 0.20 대 0.24다.
    rows = pd.DataFrame([{"session": s, "use": "pilot", "run": r, "pairs": 10, "exceed_rate": e}
                         for s, r, e in [("p1", "fixed", 0.20), ("p1", "learn", 0.24),
                                         ("p2", "fixed", 0.20), ("p3", "learn", 0.90)]])
    out = choose_quantile(rows, "fixed", "learn", "learn q9")
    assert out["chosen_run"] == "learn" and out["decided_by"] == "rule"
    assert out["pilot_sessions"] == ["p1"] and out["pilot_sessions_unmatched"] == ["p2", "p3"]
    assert out["pilot_pairs_fixed"] == 10 and out["pilot_pairs_learn"] == 10
    assert "p2" in out["reason"] and "p3" in out["reason"]
    # 두 판이 다 있는 세션이 없으면 견주지 못한 것이다
    alone = choose_quantile(rows[rows["session"] != "p1"], "fixed", "learn", "learn q9")
    assert alone["decided_by"] == "no_comparison" and alone["pilot_sessions"] == []
    assert alone["pilot_sessions_unmatched"] == ["p2", "p3"]
    # 모두 짝이 맞으면 뺀 세션이 없다
    assert choose_quantile(_rows(0.20, 0.24), "fixed", "learn", "learn q9")["pilot_sessions_unmatched"] == []


def test_choose_quantile_says_whether_the_rule_or_the_default_decided():
    assert choose_quantile(_rows(0.20, 0.24), "fixed", "learn", "learn q9")["decided_by"] == "rule"
    assert choose_quantile(_rows(0.20, 0.30), "fixed", "learn", "learn q9")["decided_by"] == "rule"
    empty = pd.DataFrame(columns=["session", "use", "run", "pairs", "exceed_rate"])
    assert choose_quantile(empty, "fixed", "learn", "learn q9")["decided_by"] == "no_comparison"
    # 고정판이나 학습판 쪽만 쌍이 없어도 견주지 못한 것이다(쌍 0개인 행은 세지 않는다)
    no_fixed = _rows(0.20, 0.30)
    no_fixed.loc[no_fixed["run"] == "fixed", "pairs"] = 0
    out = choose_quantile(no_fixed, "fixed", "learn", "learn q9")
    assert out["decided_by"] == "no_comparison" and out["chosen_run"] == "learn"
    # 이름이 맞지 않아 행이 없는 경우도 같다(config가 먼저 막지만 표만 보고도 드러난다)
    assert choose_quantile(_rows(0.20, 0.30), "no such run", "learn", "learn q9")["decided_by"] == "no_comparison"


def test_choose_quantile_reason_reads_right_when_learning_is_lower():
    lower = choose_quantile(_rows(0.24, 0.20), "fixed", "learn", "learn q9")
    assert lower["chosen_run"] == "learn"
    assert "0.040 낮다" in lower["reason"] and "높다" not in lower["reason"] and "-0.0" not in lower["reason"]
    assert "0.040 높다" in choose_quantile(_rows(0.20, 0.24), "fixed", "learn", "learn q9")["reason"]
    assert "같다" in choose_quantile(_rows(0.20, 0.20), "fixed", "learn", "learn q9")["reason"]


def test_choose_quantile_carries_the_post_hoc_disclosure():
    note = choose_quantile(_rows(0.20, 0.24), "fixed", "learn", "learn q9")["note"]
    # 쌍 조건의 숫자와 '모든 세션을 본 뒤에 정했다'는 사실이 결과 파일 안에 남는다(설계 6장)
    assert "20걸음" in note and "120초" in note and "20m" in note and "모든 세션" in note and "본 뒤" in note
