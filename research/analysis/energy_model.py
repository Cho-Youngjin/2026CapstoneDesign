"""배터리 추정 모델의 계수 맞추기·예측·검증(2026-11-21 배터리 추정 모델 설계 3·4장).

회차가 적어(체제마다 십여 개) 항을 물리적으로 가장 큰 몫만 남겼다. 계수는 모두 0 이상(소모가 음수일 수 없다)이고,
회차 시간(h)으로 가중한 최소제곱으로 맞춘다. scipy가 없어 열이 적은 비음수 최소제곱(nnls)을 직접 푼다.
"""
from __future__ import annotations

import itertools
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
import pandas as pd

# 모델의 항과 그 특징값 열(energy.py가 센다). base는 상수항 — 그 체제의 기록 고정 소모다.
TERMS = ["base", "requests", "continuous", "os_steps", "activity", "accel"]
TERM_FEATURE = {"requests": "requests_per_h", "continuous": "continuous_share", "os_steps": "os_steps",
                "activity": "activity", "accel": "accel"}
TERM_UNIT = {"base": "mAh/h", "requests": "mAh/요청", "continuous": "mAh/h(연속 측위 켜짐 1시간당)",
             "os_steps": "mAh/h", "activity": "mAh/h", "accel": "mAh/h"}
FIT_COLS = ["term", "coef", "unit", "status", "support_runs", "support_methods", "condition", "flags"]
LOO_COLS = ["session", "method", "measured", "predicted", "error", "rel_error", "reason"]
LOMO_COLS = ["method", "n_runs", "measured", "predicted", "error", "rel_error", "reason"]
MAX_NNLS_COLS = 8
MAX_CONDITION = 1e8     # 열을 단위 길이로 맞춘 설계 행렬의 조건수가 이보다 크면 일차종속으로 본다
# 위의 1e8은 '정확한' 일차종속만 잡는다. 거의 일차종속(예: 요청 수가 60·61회뿐인 두 회차로 측위 1회 비용과 걸음 센서
# 비용을 가르는 경우)이면 항은 맞췄다고 나오는데 계수 분할은 잡음에 휘둘려 엉터리다(측위 0·걸음 센서 20 같은). 맞춘
# 설계의 조건수(열 단위 길이)가 30을 넘으면 심한 다중공선성으로 보는 흔한 경험칙(Belsley·Kuh·Welsch)에 따라 그 맞추기에
# 'weak'를 달아 표·요약에 드러낸다. 항을 빼지는 않는다 — 데이터가 모이기 전(수면 체제 회차가 아직 없을 때) 정한 값이다.
WEAK_CONDITION = 30.0
AT_BOUND = 1e-9         # 맞춘 계수가 이 이하면 0 이상 제약에 걸려 있다(at_bound) — 그 항의 근거가 없다는 신호
# 시간당 이보다 적은 단발 측위(1시간 주기 E는 1~2회)는 측위 1회 비용을 따로 맞추지 못해도 상수항에 묻어 둔다 —
# 측위 1회가 0.1~0.5 mAh라면 시간당 3 mAh 이하로, 기록 고정 소모(수십 mAh/h)에 비해 작다.
NEGLIGIBLE_REQUESTS_PER_H = 6.0


def nnls(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """min ‖a·x − b‖ (x ≥ 0). 열이 적어(≤ 8) 가능한 지지 집합(0이 아닌 계수의 열)을 모두 풀어 잔차가 가장 작은
    해를 고른다 — 반복법 없이 정확한 해다. 최적해 중에는 지지 열이 일차독립인 것이 늘 있으므로(Lawson–Hanson)
    열이 일차종속인 부분집합은 건너뛴다. 잔차가 같으면 열이 적은 해가 이긴다(먼저 찾은 해를 바꾸지 않는다)."""
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    n = a.shape[1]
    if n > MAX_NNLS_COLS:
        raise ValueError(f"nnls는 열 {MAX_NNLS_COLS}개까지만 푼다: {n}")
    best, best_r = np.zeros(n), float(b @ b)
    for k in range(1, n + 1):
        for cols in itertools.combinations(range(n), k):
            sub = a[:, cols]
            if np.linalg.matrix_rank(sub) < k:
                continue
            x = np.linalg.lstsq(sub, b, rcond=None)[0]
            if (x < -1e-9).any():
                continue
            r = float(((sub @ x - b) ** 2).sum())
            if r < best_r - 1e-9 * max(1.0, best_r):
                best_r, best = r, np.zeros(n)
                best[list(cols)] = np.clip(x, 0.0, None)
    return best


@dataclass
class EnergyFit:
    regime: str
    coef: dict              # 맞춘 항(대체한 항 포함)의 계수. base는 늘 있다
    status: dict            # 항마다 fitted | fallback | unsupported | collinear | off
    support: dict           # 항마다 {방식: 그 항이 꼭 필요한 회차 수}. 실제로 맞추기에 쓴 회차에서 센다(status와 어긋나지 않게)
    sessions: list          # 실제로 맞추기에 들어간 회차(세션 id, 서로 다른 것만)
    req_duration_s: float | None    # 폰 단발 측위 요청의 평균 대기(초, 요청 수 가중). 대체 계수와 해석에 쓴다
    condition: float | None = None  # 맞춘 설계 행렬(열을 단위 길이로)의 조건수. 상수항만이면 1

    @property
    def n_runs(self) -> int:
        return len(self.sessions)

    @property
    def weak(self) -> bool:
        """조건수가 WEAK_CONDITION을 넘는다 — 맞춘 항들의 계수 분할을 믿기 어렵다(항 전체에 걸친 판정)."""
        return self.condition is not None and self.condition > WEAK_CONDITION

    def term_flags(self, term: str) -> list:
        """맞춘 항에 달 표시: weak(맞추기 전체가 약함), at_bound(계수가 0 이상 제약의 0에 걸림). 못 맞춘 항은 없다."""
        if self.status.get(term) != "fitted":
            return []
        return (["weak"] if self.weak else []) + (["at_bound"] if self.coef[term] <= AT_BOUND else [])

    @property
    def at_bound(self) -> list:
        """계수가 0에 걸린 맞춘 항(TERMS 순서)."""
        return [t for t in TERMS if "at_bound" in self.term_flags(t)]


def _value(row: Mapping, key: str) -> float:
    v = row.get(key)
    return 0.0 if v is None or pd.isna(v) else float(v)


def input_problem(row: Mapping) -> str | None:
    """맞추기에 쓸 수 없는 회차 값의 이유(없으면 None). 시간당 mAh가 NaN·무한대면 no_rate, 시간이 NaN·무한대이거나 0 이하면
    bad_hours. 이런 값이 설계 행렬에 들어가면 SVD가 죽거나(조건수) nnls가 조용히 0 계수(base = 0)를 낸다."""
    def number(key: str) -> float:
        try:
            return float(row.get(key))
        except (TypeError, ValueError):
            return float("nan")

    if not np.isfinite(number("mah_per_h")):
        return "no_rate"
    hours = number("hours")
    return None if np.isfinite(hours) and hours > 0 else "bad_hours"


def needed_terms(row: Mapping) -> set:
    """그 회차·재생의 소모를 설명하는 데 꼭 있어야 하는 항(상수항 말고). 단발 측위는 시간당
    NEGLIGIBLE_REQUESTS_PER_H회를 넘을 때만 꼭 필요하다고 본다."""
    need = {t for t in ("continuous", "os_steps", "activity", "accel") if _value(row, TERM_FEATURE[t]) > 0}
    if _value(row, "requests_per_h") > NEGLIGIBLE_REQUESTS_PER_H:
        need.add("requests")
    return need


def _condition(x: np.ndarray) -> float:
    """열을 단위 길이로 맞춘 행렬의 조건수. 행이 열보다 적거나 0인 열이 있으면 풀 수 없으니 무한대다."""
    norms = np.linalg.norm(x, axis=0)
    if x.shape[0] < x.shape[1] or (norms == 0).any():
        return float("inf")
    s = np.linalg.svd(x / norms, compute_uv=False)
    return float("inf") if s[-1] <= 0 else float(s[0] / s[-1])


def _design(rows: pd.DataFrame, terms: list) -> np.ndarray:
    """상수항 + 항마다 특징값 열, 행마다 √(회차 시간)을 곱한 가중 설계 행렬."""
    w = np.sqrt(rows["hours"].to_numpy(dtype=float))
    cols = [np.ones(len(rows))] + [rows[TERM_FEATURE[t]].astype(float).fillna(0).to_numpy() for t in terms]
    return np.column_stack(cols) * w[:, None]


def fit_energy(runs: pd.DataFrame, regime: str = "sleep", min_support: int = 2) -> EnergyFit | None:
    """맞추기 후보 회차(method·session·hours·mah_per_h와 특징값 열)로 계수를 맞춘다. 맞출 회차가 없으면 None.

    회차마다 꼭 필요한 항(needed_terms)이 모두 맞춘 항 안에 있어야 그 회차를 쓴다 — 설명하지 못하는 몫(예: 걸음 센서
    항을 못 맞췄는데 D 회차를 넣으면 그 몫이 상수항에 섞인다)이 다른 계수를 오염시키지 않게 한다. 아래를 더 바뀌지
    않을 때까지 되풀이한다.
    - 항이 꼭 필요한 회차가 min_support개보다 적으면 그 항을 뺀다(unsupported). 회차는 서로 다른 세션으로 센다 —
      부트스트랩이 같은 회차를 두 번 뽑아도 근거는 하나다.
    - 남은 항들이 일차종속이면(가중 설계 행렬의 조건수 > MAX_CONDITION) 그 항이 꼭 필요한 회차가 가장 적은 항부터
      뺀다(collinear). 상수항은 빼지 않는다.
    맞춘 설계의 조건수는 condition에 남긴다. WEAK_CONDITION을 넘으면 항은 그대로 두고 weak 표시만 한다(거의 일차종속).
    support는 위 되풀이가 끝난 뒤 실제로 맞추기에 쓴 회차에서 센다 — 못 맞춘 항은 근거 회차가 0으로 status와 어긋나지
    않는다(그 항이 필요해서 빠진 회차는 energy_runs의 why_not에 남는다).
    수면 체제에서는 accel 항을 처음부터 넣지 않는다(off) — 가속도 감지기 정책은 폰에서 깨움 체제로만 돈다.
    가중치는 회차 시간(h)이다 — 짧은 회차일수록 덜 믿는다는 뜻이다. 다만 이것은 수면 체제 자료를 보기 전에 정한 선택일
    뿐 통계적으로 유도한 값이 아니다: 전하량 계단 3.7mAh의 오차는 시간당 mAh로 환산하면 1/h로 줄어 그 오차만 보면
    역분산 가중(h²)이 맞고, 시간과 무관한 잡음(전류의 느린 변화 등)이 크면 균등 가중에 가깝다. h는 그 사이의 절충이며,
    자료를 본 뒤 바꾸지 않으려고 그대로 둔다(설계 문서의 사전 등록 상수). 계수는 모두 0 이상(nnls).
    requests를 못 맞췄는데 continuous는 맞췄고 폰의 평균 측위 대기를 알면, 'GNSS가 켜진 시간이 같으면 비용도 같다'고
    보고 requests = continuous × 평균 대기(h)로 대신한다(fallback). 단발 측위는 대기 동안 CPU도 붙잡으므로 실제보다
    작게 나오는 쪽이다.
    """
    if runs is None or runs.empty:
        return None
    runs = runs.reset_index(drop=True)
    # 시간·시간당 mAh가 유한한 양수가 아닌 행은 맞추기에서 뺀다(fit.sessions에 없다). energy_report의 select_runs가 먼저
    # 같은 이유(no_rate·bad_hours)로 후보에서 걸러 why_not에 남기고, 여기는 직접 부르는 쪽(부트스트랩·시험)의 안전장치다.
    runs = runs[[input_problem(r) is None for _, r in runs.iterrows()]].reset_index(drop=True)
    if runs.empty:
        return None
    needs = [needed_terms(r) for _, r in runs.iterrows()]
    sessions = runs["session"].astype(str).tolist()
    status = {"accel": "off"} if regime == "sleep" else {}
    active = [t for t in TERMS[1:] if t not in status]
    while True:
        keep = [i for i, need in enumerate(needs) if need <= set(active)]
        count = {t: len({sessions[i] for i in keep if t in needs[i]}) for t in active}
        lacking = [t for t in active if count[t] < min_support]
        if lacking:
            for t in lacking:
                active.remove(t)
                status[t] = "unsupported"
            continue
        if not keep:
            return None
        rows = runs.iloc[keep]
        condition = _condition(_design(rows, active))
        if active and condition > MAX_CONDITION:
            t = min(active, key=lambda term: (count[term], -TERMS.index(term)))
            active.remove(t)
            status[t] = "collinear"
            continue
        break
    # 맞추기에 쓴 회차에서 항마다 방식별 근거 회차(서로 다른 세션)를 센다. base는 쓴 회차 전부가 근거다.
    support = {t: {} for t in ["base", *TERM_FEATURE]}
    counted = set()
    for i in keep:
        for t in {"base", *needs[i]}:
            if (t, sessions[i]) not in counted:
                counted.add((t, sessions[i]))
                method = str(runs.loc[i, "method"])
                support[t][method] = support[t].get(method, 0) + 1
    x = nnls(_design(rows, active), rows["mah_per_h"].to_numpy(dtype=float) * np.sqrt(rows["hours"].to_numpy(float)))
    coef = {"base": float(x[0]), **{t: float(v) for t, v in zip(active, x[1:])}}
    status.update({"base": "fitted", **{t: "fitted" for t in active}})
    with_req = runs[(runs["requests"].fillna(0) > 0) & runs["req_duration_s"].notna()] \
        if {"requests", "req_duration_s"} <= set(runs.columns) else runs.iloc[0:0]
    req_duration = float((with_req["req_duration_s"] * with_req["requests"]).sum() / with_req["requests"].sum()) \
        if len(with_req) else None
    if "requests" not in coef and "continuous" in coef and req_duration is not None:
        coef["requests"] = coef["continuous"] * req_duration / 3600
        status["requests"] = "fallback"
    return EnergyFit(regime=regime, coef=coef, status=status, support=support,
                     sessions=list(dict.fromkeys(sessions[i] for i in keep)), req_duration_s=req_duration,
                     condition=float(condition))


def predict_energy(fit: EnergyFit | None, row: Mapping) -> tuple[float | None, str | None]:
    """한 행(회차 또는 재생)의 추정 시간당 mAh와, 못 내면 그 이유.
    no_fit: 맞춘 모델이 없다. awake_only: 수면 체제 모델인데 가속도 감지기 정책이다(폰에서 깨움 체제로만 돈다).
    unidentified:<항>: 그 행에 꼭 필요한 항을 맞추지 못했다(지지 회차 부족·일차종속)."""
    if fit is None:
        return None, "no_fit"
    if fit.regime == "sleep" and _value(row, "accel") > 0:
        return None, "awake_only"
    missing = [t for t in TERMS[1:] if t in needed_terms(row) and t not in fit.coef]
    if missing:
        return None, f"unidentified:{missing[0]}"
    total = fit.coef["base"] + sum(c * _value(row, TERM_FEATURE[t]) for t, c in fit.coef.items() if t != "base")
    return float(total), None


def fit_table(fit: EnergyFit | None) -> pd.DataFrame:
    """항마다 계수·단위·상태·지지 회차(방식별 수)·조건수·표시. 지지 회차는 맞추기에 쓴 회차에서 센다(못 맞춘 항은 0).
    조건수는 맞춘 설계 전체의 값이라 맞춘 항(fitted)에 같은 값이 놓이고, flags는 weak(조건수 > WEAK_CONDITION)와
    at_bound(계수가 0 이상 제약의 0에 걸림)를 ' · '로 잇는다. 못 맞춘 항은 둘 다 비운다."""
    if fit is None:
        return pd.DataFrame(columns=FIT_COLS)
    rows = []
    for term in TERMS:
        sup = fit.support.get(term, {})
        fitted = fit.status.get(term) == "fitted"
        rows.append({"term": term, "coef": fit.coef.get(term), "unit": TERM_UNIT[term],
                     "status": fit.status.get(term),
                     "support_runs": sum(sup.values()),
                     "support_methods": " · ".join(f"{m}({n})" for m, n in sorted(sup.items())),
                     "condition": fit.condition if fitted else None,
                     "flags": " · ".join(fit.term_flags(term))})
    return pd.DataFrame(rows, columns=FIT_COLS)


def _errors(measured: float, predicted: float | None) -> tuple:
    if predicted is None:
        return None, None
    return predicted - measured, (predicted - measured) / measured if measured else None


def leave_one_out(runs: pd.DataFrame, regime: str = "sleep", min_support: int = 2) -> pd.DataFrame:
    """회차 하나씩 빼고 맞춘 모델로 그 회차를 맞힌다. 뺀 회차가 어떤 항의 유일한 근거면 예측하지 못한다(reason)."""
    rows = []
    runs = runs.reset_index(drop=True)
    for i in range(len(runs)):
        rest = runs.drop(index=i)
        pred, reason = predict_energy(fit_energy(rest, regime, min_support), runs.iloc[i])
        measured = float(runs.loc[i, "mah_per_h"])
        err, rel = _errors(measured, pred)
        rows.append({"session": runs.loc[i, "session"], "method": runs.loc[i, "method"], "measured": measured,
                     "predicted": pred, "error": err, "rel_error": rel, "reason": reason})
    return pd.DataFrame(rows, columns=LOO_COLS)


def leave_one_method_out(runs: pd.DataFrame, regime: str = "sleep", min_support: int = 2) -> pd.DataFrame:
    """방식 하나의 회차를 모두 빼고 맞춘 모델로 그 방식을 맞힌다 — 재지 않은 방식을 추정하는 상황과 같다.
    measured·predicted는 그 방식 회차들의 평균이다. 한 회차라도 예측하지 못하면 그 이유를 남긴다."""
    rows = []
    for method, g in runs.groupby("method", sort=True):
        fit = fit_energy(runs[runs["method"] != method], regime, min_support)
        preds = [predict_energy(fit, r) for _, r in g.iterrows()]
        reason = next((why for _, why in preds if why), None)
        measured = float(g["mah_per_h"].mean())
        pred = None if reason else float(np.mean([p for p, _ in preds]))
        err, rel = _errors(measured, pred)
        rows.append({"method": method, "n_runs": len(g), "measured": measured, "predicted": pred, "error": err,
                     "rel_error": rel, "reason": reason})
    return pd.DataFrame(rows, columns=LOMO_COLS)


def bootstrap_fits(runs: pd.DataFrame, regime: str = "sleep", min_support: int = 2, reps: int = 2000,
                   seed: int = 0) -> list:
    """방식마다 회차를 복원 추출해(방식별 회차 수 그대로) 다시 맞춘 모델 reps개. 회차가 하나뿐인 방식은 늘 그
    회차가 뽑혀, 그 방식의 불확실성은 구간에 들어가지 않는다(설계 한계)."""
    if runs is None or runs.empty or reps <= 0:
        return []
    rng = np.random.default_rng(seed)
    groups = [g.index.to_numpy() for _, g in runs.reset_index(drop=True).groupby("method", sort=True)]
    base = runs.reset_index(drop=True)
    fits = []
    for _ in range(reps):
        idx = np.concatenate([g[rng.integers(0, len(g), len(g))] for g in groups])
        fits.append(fit_energy(base.iloc[idx], regime, min_support))
    return fits
