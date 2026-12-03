"""개인 보폭 학습 평가(2026-11-21 개인 보폭 학습 설계 5장).

stride_runs     step_budget 재생(세션 × 설정)마다 E·초기 보폭·학습 여부·분위수, 배운 보폭과 표본 수(summary.json의
                policy_stats), 보행 예산 측위의 '앞 측위 오차 + 그 뒤 이동 거리'를 E로 나눈 값의 분포(예산 맞춤)
stride_choice   pilot 세션만 보고 고른 학습판(설계에 미리 적은 규칙)

예산 맞춤: step_budget은 '앞 측위 오차 + 걸음 수 × 보폭 > E'일 때 잰다. 재생의 측위는 1초 정답 행이라, 다음 측위까지
실제로 옮긴 거리(직선)를 알 수 있다. (앞 측위 오차 + 실제 이동) ÷ E가 1을 넘으면 그 사이 실제 불확실성이 예산을 넘었다는
뜻이다 — 보폭을 실제보다 작게 잡을수록 자주 넘는다. 좌표는 거리 계산에만 쓰고 결과에는 남기지 않는다.

밝혀 둘 것: 아래 쌍 조건(CAL_*)은 첫 실행(모든 세션 출력)을 본 뒤 걸음 예산과 상관없는 쌍을 빼려고 정했다 — 평가 지표
정의를 전체 자료를 보고 다듬은 것이다(설계 6장). 분위수는 choose_quantile이 pilot 행만 보고 고른다.

배터리: 정책은 배터리가 LOW_BATTERY_PCT 미만이면 E를 LOW_BATTERY_FACTOR배로 쓴다(재생기가 battery.csv의 잔량을 넘긴다).
그 구간의 쌍은 실제로 쓴 예산으로 나눈다 — E로 나누면 예산 안의 측위가 넘은 것으로 셈된다. 쌍 사이에 경계를 넘은 쌍은
어느 예산으로 쟀는지 몰라 뺀다(잔량은 1%씩 내려가니 경계를 넘을 때 한두 쌍이다).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .geo import distance_m
from .session import BATTERY_COLUMNS, read_csv

CAL_MIN_STEPS = 20          # 이보다 적게 걸은 쌍은 걸음 예산으로 잰 측위가 아니다(멈춤 확인 등)
CAL_MAX_GAP_S = 120         # 두 측위 사이가 이보다 길면 걷기만 이어졌다고 보기 어렵다
CAL_MAX_ACCURACY_M = 20.0   # 두 측위 모두 이 오차 이하(보폭 학습의 사슬 점·정답 경로와 같은 기준)
LOW_BATTERY_PCT = 20        # StepBudgetPolicy.lowBatteryPct: 잔량이 이 값 미만이면 정책이 E를 키운다
LOW_BATTERY_FACTOR = 2      # 그때 E에 곱하는 값(StepBudgetPolicy._budget)
STRIDE_COLS = ["session", "use", "run", "detector", "ttff", "e_m", "stride_m", "stride_learn", "stride_q",
               "learned_m", "samples", "fixes", "pairs", "ratio_median", "ratio_p90", "exceed_rate"]


def battery_levels(session_dir: Path) -> pd.DataFrame:
    """세션 폴더 battery.csv의 시각·잔량(재생기가 정책에 넘기는 값). 잔량이 빈 행은 재생기처럼 버린다."""
    return read_csv(Path(session_dir) / "battery.csv", BATTERY_COLUMNS, ["t_ms", "level_pct"],
                    required=["t_ms", "level_pct"])


def _pair_budget(battery: pd.DataFrame | None, t0: int, t1: int, e_m: float) -> float | None:
    """t0~t1 쌍에 정책이 쓴 예산. 앞 측위 때 잔량(그 시각까지의 마지막 읽기, 없으면 낮지 않음)과 쌍 사이 읽기가 모두
    낮거나 모두 낮지 않으면 그 예산이고, 섞였으면 None(뺀다). 뒤 측위 시각의 읽기는 재생기가 측위 응답 뒤에 넘긴다."""
    if battery is None or battery.empty:
        return e_m
    t = battery["t_ms"].to_numpy()
    low = battery["level_pct"].to_numpy() < LOW_BATTERY_PCT
    before = np.nonzero(t <= t0)[0]
    flags = ([bool(low[before[-1]])] if len(before) else [False]) + [bool(x) for x in low[(t > t0) & (t < t1)]]
    if len(set(flags)) > 1:
        return None
    return e_m * (LOW_BATTERY_FACTOR if flags[0] else 1)


def budget_calibration(fixes: pd.DataFrame, e_m: float, battery: pd.DataFrame | None = None) -> dict:
    """보행 예산 측위 쌍마다 (앞 측위 오차 + 두 측위 사이 직선거리) ÷ 예산. 쌍은 이웃한 두 단발 측위가 모두 walking
    상태이고, 뒤 측위까지 CAL_MIN_STEPS걸음 이상 걸었고, CAL_MAX_GAP_S초 안이고, 두 오차가 CAL_MAX_ACCURACY_M 이하인
    것이다. 예산은 E이고, battery(t_ms·level_pct)를 주면 낮은 배터리 구간은 정책처럼 키운 E로 나눈다(경계를 넘은 쌍은
    뺀다). pairs·ratio_median·ratio_p90·exceed_rate(1을 넘은 비율)를 돌려준다. 쌍이 없으면 값은 None."""
    f = fixes.sort_values("t_ms", kind="stable").reset_index(drop=True)
    if battery is not None and not battery.empty:
        battery = battery.sort_values("t_ms", kind="stable").reset_index(drop=True)
    ratios = []
    for k in range(1, len(f)):
        a, b = f.iloc[k - 1], f.iloc[k]
        if a["kind"] != "single" or b["kind"] != "single" or a["state"] != "walking" or b["state"] != "walking":
            continue
        if pd.isna(b["steps_since_prev"]) or float(b["steps_since_prev"]) < CAL_MIN_STEPS:
            continue
        if (b["t_ms"] - a["t_ms"]) / 1000 > CAL_MAX_GAP_S:
            continue
        # '> 한도'로 거르면 NaN(오차를 모름)은 비교가 거짓이라 통과해 비율이 NaN이 된다 — '≤ 한도'가 아니면 뺀다.
        if not (a["accuracy_m"] <= CAL_MAX_ACCURACY_M and b["accuracy_m"] <= CAL_MAX_ACCURACY_M):
            continue
        budget = _pair_budget(battery, int(a["t_ms"]), int(b["t_ms"]), e_m)
        if budget is None:
            continue
        moved = distance_m(float(a["lat"]), float(a["lng"]), float(b["lat"]), float(b["lng"]))
        ratios.append((float(a["accuracy_m"]) + moved) / budget)
    r = np.array(ratios)
    if len(r) == 0:
        return {"pairs": 0, "ratio_median": None, "ratio_p90": None, "exceed_rate": None}
    return {"pairs": int(len(r)), "ratio_median": float(np.median(r)), "ratio_p90": float(np.percentile(r, 90)),
            "exceed_rate": float((r > 1).mean())}


def stride_row(fixes: pd.DataFrame, summary: dict, params: dict, battery: pd.DataFrame | None = None) -> dict:
    """재생 하나의 행. params는 실험 설정의 정책 파라미터(문자열 k=v, RunSpec.params). 학습판의 분위수는 주지 않으면
    정책 기본값 0.75다. battery는 세션의 잔량(battery_levels) — 예산 맞춤이 낮은 배터리 구간의 키운 E를 쓴다."""
    learn = str(params.get("stride_learn", "false")).lower() in ("true", "1")
    stats = summary.get("policy_stats") or {}
    e_m = float(params.get("e_m", 50))
    return {"e_m": e_m, "stride_m": float(params.get("stride_m", 0.75)), "stride_learn": learn,
            "stride_q": float(params.get("stride_q", 0.75)) if learn else None,
            "learned_m": stats.get("stride_learned_m"), "samples": stats.get("stride_samples"),
            "fixes": summary.get("total_fixes"), **budget_calibration(fixes, e_m, battery)}


def posthoc_note() -> str:
    """stride_choice에 남기는 밝힘(설계 6장). 쌍 조건은 계획 때 모든 세션의 첫 출력을 본 뒤 정했다."""
    return (f"예산 맞춤 쌍 조건({CAL_MIN_STEPS}걸음 · {CAL_MAX_GAP_S}초 · 오차 {CAL_MAX_ACCURACY_M:g}m)은 계획 단계에서 "
            "모든 세션의 출력을 본 뒤 걸음 예산과 상관없는 쌍(멈춤 확인, 큰 오차)을 빼려고 정했다 — 평가 지표 정의를 "
            "전체 자료를 보고 다듬은 것이다(설계 6장). 분위수는 pilot 행만 보는 규칙(choose_quantile)이 고른다.")


def _difference_text(diff: float) -> str:
    """학습판 − 고정판 초과율을 말로: 양수는 높다, 음수는 낮다(부호를 글자 앞에 두지 않는다)."""
    if round(diff, 3) == 0:
        return "고정판과 같다"
    return f"고정판보다 {abs(diff):.3f} {'높다' if diff > 0 else '낮다'}"


def _pooled_exceed(rows: pd.DataFrame, run: str) -> tuple[float | None, int]:
    g = rows[(rows["run"] == run) & (rows["pairs"] > 0)]
    pairs = int(g["pairs"].sum())
    if pairs == 0:
        return None, 0
    return float((g["exceed_rate"].astype(float) * g["pairs"]).sum() / pairs), pairs


def choose_quantile(rows: pd.DataFrame, fixed_run: str, learn_run: str, fallback_run: str,
                    max_extra_exceed: float = 0.05) -> dict:
    """설계 5장의 미리 정한 규칙(pilot 세션만 본다): 학습판(learn_run, 분위수 0.75)의 보행 예산 초과율(pilot 세션의
    쌍을 모두 모은 비율)이 고정 보폭판(fixed_run)보다 max_extra_exceed 넘게 높으면 더 큰 분위수판(fallback_run)을
    고른다. 아니면 learn_run이다. 쌍이 없어 견줄 수 없으면 learn_run을 그대로 쓰고 그렇게 적는다 — decided_by가
    "rule"이면 규칙이 견주어 고른 것, "no_comparison"이면 견주지 못해 기본값을 둔 것이다(결과를 읽는 쪽이 구별한다).

    두 판의 행이 모두 있는 pilot 세션만 견준다. 재생 하나가 실패하면 run_experiment는 그 세션의 그 판만 건너뛰어, 따로
    모으면 서로 다른 세션 묶음을 견주게 된다. 한 판만 있어 뺀 세션은 pilot_sessions_unmatched와 reason에 남긴다.
    fallback_run의 행은 보지 않는다(규칙은 고를 이름으로만 쓴다)."""
    pilot = rows[rows["use"] == "pilot"] if len(rows) else rows
    unmatched: list[str] = []
    if len(pilot):
        with_fixed = set(pilot.loc[pilot["run"] == fixed_run, "session"])
        both = with_fixed & set(pilot.loc[pilot["run"] == learn_run, "session"])
        in_rule = pilot[pilot["run"].isin([fixed_run, learn_run])]
        unmatched = sorted(str(s) for s in set(in_rule["session"]) - both)
        pilot = pilot[pilot["session"].isin(both)]
    fixed, n_fixed = _pooled_exceed(pilot, fixed_run) if len(pilot) else (None, 0)
    learn, n_learn = _pooled_exceed(pilot, learn_run) if len(pilot) else (None, 0)
    if fixed is None or learn is None:
        decided_by = "no_comparison"
        chosen, why = learn_run, "pilot 보행 예산 측위 쌍이 없어 견주지 못했다 — 기본 학습판"
    elif learn - fixed > max_extra_exceed:
        decided_by = "rule"
        chosen, why = fallback_run, f"학습판 초과율이 {_difference_text(learn - fixed)}(> {max_extra_exceed})"
    else:
        decided_by = "rule"
        chosen, why = learn_run, f"학습판 초과율이 {_difference_text(learn - fixed)}(≤ {max_extra_exceed})"
    if unmatched:
        why += f" — 한 판만 재생돼 뺀 pilot 세션: {', '.join(unmatched)}"
    return {"chosen_run": chosen, "decided_by": decided_by, "reason": why, "fixed_run": fixed_run,
            "learn_run": learn_run, "fallback_run": fallback_run, "max_extra_exceed": max_extra_exceed,
            "pilot_exceed_fixed": fixed, "pilot_exceed_learn": learn, "pilot_pairs_fixed": n_fixed,
            "pilot_pairs_learn": n_learn,
            "pilot_sessions": sorted(str(s) for s in pilot["session"].unique()) if len(pilot) else [],
            "pilot_sessions_unmatched": unmatched,
            "note": posthoc_note()}
