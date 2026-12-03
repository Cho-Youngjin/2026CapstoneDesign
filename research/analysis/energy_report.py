"""배터리 추정 모델 결과표(2026-11-21 배터리 추정 모델 설계 5장).

energy_runs       배터리 회차마다 맞추기에 썼는지(안 썼으면 이유)·특징값·맞춘 값·한 회차 빼기(LOO) 예측
energy_fit        항마다 계수·단위·상태·지지 회차(맞추기에 쓴 회차에서 센다)·조건수와 표시(weak·at_bound)
energy_lomo       방식 하나 빼기(LOMO) — 재지 않은 방식을 추정하는 상황의 검증
energy_estimates  재생(세션 × 설정)마다 특징값과 추정 시간당 mAh(못 내면 이유)
energy_policy     설정마다 세션 평균 추정과 95% 구간(회차·세션 부트스트랩), 같은 이름의 실측
energy_paired     추정 시간당 mAh의 세션 짝 비교(stats.target 기준). 구간은 세션을 다시 뽑은 변동만 반영한다 — 계수는 맞춘 값으로
                  고정이라 계수의 불확실성은 들어 있지 않다(그건 energy_policy의 est_lo·est_hi와 LOMO 오차가 다룬다)
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .energy import FEATURE_COLS, FEATURES
from .energy_model import (LOMO_COLS, bootstrap_fits, fit_energy, fit_table, input_problem, leave_one_method_out,
                           leave_one_out, needed_terms, predict_energy)
from .stats import PAIRED_COLS, paired_stats

RUN_INPUT_COLS = ["session", "method", "regime", "excluded", "mah_per_h", "window_start_ms", "window_end_ms",
                  *FEATURE_COLS, "wakes_per_h"]
ENERGY_RUN_COLS = RUN_INPUT_COLS[:4] + ["used", "why_not"] + RUN_INPUT_COLS[4:] + ["fitted", "loo_predicted",
                                                                                  "loo_reason"]
REPLAY_INPUT_COLS = ["session", "use", "run", "policy", "detector", "params", "ttff", *FEATURE_COLS]
ESTIMATE_COLS = REPLAY_INPUT_COLS + ["est_mah_per_h", "reason"]
POLICY_COLS = ["run", "policy", "detector", "params", "ttff", "scope", "n_sessions", "est_mah_per_h", "est_lo",
               "est_hi", "reason", "measured_n", "measured_mah_per_h", "interval_reason"]
GROUP_KEYS = ["run", "policy", "detector", "params", "ttff"]


def _frame(rows: list[dict], columns: list[str]) -> pd.DataFrame:
    """정해 둔 열 순서의 표. 행이 없어도 머리줄은 같다(뒤 단계와 CSV가 열 이름을 찾을 수 있게)."""
    df = pd.DataFrame(rows)
    for c in columns:
        if c not in df:
            df[c] = None
    return df[columns].reset_index(drop=True)


def select_runs(runs: pd.DataFrame, regime: str, min_hours: float) -> pd.DataFrame:
    """배터리 회차마다 맞추기 후보가 아닌 이유(why_not, 후보면 None)를 붙인다. 이유는 앞에서부터 하나만 적는다:
    다른 체제(regime:<체제>) → 제외된 회차(excluded 값 그대로) → 시간당 mAh 없음·무한대(no_rate) → min_hours보다 짧음
    (short) → 시간이 무한대(bad_hours) → actions.csv나 잰 구간이 없어 특징값이 없음(no_features)."""
    def reason(r) -> str | None:
        if r["regime"] != regime:
            return f"regime:{r['regime']}"
        if isinstance(r["excluded"], str) and r["excluded"]:
            return r["excluded"]
        if input_problem(r) == "no_rate":       # NaN뿐 아니라 무한대도 맞출 수 없다
            return "no_rate"
        if pd.isna(r["hours"]) or float(r["hours"]) < min_hours:
            return "short"
        if input_problem(r):                    # 남은 것은 시간이 무한대(NaN·짧음은 위에서 걸렸다)
            return "bad_hours"
        if pd.isna(r["requests_per_h"]):
            return "no_features"
        return None
    runs = runs.copy()
    runs["why_not"] = pd.Series([reason(r) for _, r in runs.iterrows()], index=runs.index, dtype=object)
    return runs


def _scope(estimates: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    """그래프와 같은 규칙: 평가용(eval) 세션이 하나라도 있으면 그것만, 없으면 예비용 전체."""
    if (estimates["use"] == "eval").any():
        return estimates[estimates["use"] == "eval"], "eval"
    return estimates, "pilot"


def _measured(battery_summary: pd.DataFrame | None, regime: str) -> dict:
    """방식 이름 → (회차 수, 실측 평균 시간당 mAh). 같은 체제만. regime 열이 없는 예전 표는 모두 깨움 체제다.
    battery_summary는 맞추기 후보와 따로 만든 요약이라 회차 수에는 min_hours보다 짧은 회차도 들어 있을 수 있다 — 모델이
    맞추기에 쓴 회차 수와 다를 수 있다(맞추기에 쓴 회차는 energy_runs의 used)."""
    if battery_summary is None or battery_summary.empty:
        return {}
    bs = battery_summary
    if "regime" in bs:
        bs = bs[bs["regime"] == regime]
    elif regime != "awake":
        return {}
    return {str(m): (int(n), float(v)) for m, n, v in zip(bs["method"], bs["n"], bs["mah_per_h_mean"])}


def policy_table(estimates: pd.DataFrame, fit, fits: list, battery_summary: pd.DataFrame | None, regime: str,
                 seed: int = 0) -> pd.DataFrame:
    """설정(run)마다 범위 세션들의 평균 추정과 95% 구간. 추정은 특징값에 대해 선형이라 세션 평균 = 평균 특징값의
    추정이다. 구간은 부트스트랩 모델(fits)마다 세션도 복원 추출해 낸 추정의 2.5·97.5백분위다. 절반 넘는 모델이 그
    설정을 추정하지 못하면 구간을 비운다.

    구간이 없으면 interval_reason에 이유를 적는다(구간이 있으면 None) — 구간이 비었다는 사실만으로는 '구간이 없다'와
    '구간이 좁다'를 가를 수 없다. no_bootstrap: 부트스트랩 모델이 없다(끄거나 맞출 회차가 없음), unstable: 모델 절반
    미만이 추정해 구간을 믿지 못함, 그 밖에는 점 추정을 못 낸 이유(reason)와 같다. 특징값이 빠진 재생 행은 0으로
    채워 평균에 섞지 않고 뺀다(그 행의 추정은 energy_estimates에서 no_features). 설정의 모든 행이 그렇다면 추정 없음.
    measured_n은 battery_summary의 회차 수라 min_hours보다 짧은 회차도 셀 수 있다(_measured 참고)."""
    if estimates.empty:
        return _frame([], POLICY_COLS)
    est, scope = _scope(estimates)
    measured = _measured(battery_summary, regime)
    rng = np.random.default_rng(seed + 1)
    rows = []
    for key, g in est.groupby(GROUP_KEYS, sort=True, dropna=False):
        feats = g[FEATURES].astype(float)
        have = feats.notna().all(axis=1)
        g, feats = g[have], feats[have].to_numpy()
        lo = hi = None
        if g.empty:
            point, reason = None, "no_features"
        else:
            point, reason = predict_energy(fit, dict(zip(FEATURES, feats.mean(axis=0))))
        interval_reason = reason          # 추정이 없으면 점 추정을 못 낸 이유가 곧 구간이 없는 이유다
        if point is not None:
            interval_reason = "no_bootstrap"
            if fits:
                vals = []
                for b in fits:
                    idx = rng.integers(0, len(g), len(g))
                    p, _ = predict_energy(b, dict(zip(FEATURES, feats[idx].mean(axis=0))))
                    if p is not None:
                        vals.append(p)
                if len(vals) * 2 >= len(fits):
                    lo, hi = float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))
                    interval_reason = None
                else:
                    interval_reason = "unstable"
        n, value = measured.get(str(key[0]), (0, None))
        rows.append({**dict(zip(GROUP_KEYS, key)), "scope": scope, "n_sessions": int(g["session"].nunique()),
                     "est_mah_per_h": point, "est_lo": lo, "est_hi": hi, "reason": reason,
                     "measured_n": n, "measured_mah_per_h": value, "interval_reason": interval_reason})
    return _frame(rows, POLICY_COLS)


def _finite(value) -> float | None:
    """JSON에 쓸 수 있는 실수(NaN·무한대는 None)."""
    value = float(value)
    return value if np.isfinite(value) else None


def summarize(fit, runs: pd.DataFrame, loo: pd.DataFrame, regime: str, lomo: pd.DataFrame | None = None) -> dict:
    """보고서·발표에 옮길 숫자(energy_summary.json). 맞춘 회차가 없으면 status = no_runs. runs는 used 열이 붙은
    energy_runs 표다(methods는 실제로 맞추기에 들어간 회차만 센다).

    loo_*는 회차 하나씩 빼고 맞힌 오차, lomo_*는 방식 하나를 통째로 빼고 맞힌 오차다(lomo 표가 있을 때). '재지 않은
    방식도 추정할 수 있다'는 주장은 LOMO에 기댄다 — LOO는 같은 방식의 다른 회차가 남아 있어 더 후하다. lomo_n은
    예측을 낸 방식 수, lomo_total은 방식 수다(차이가 클수록 모델이 못 맞히는 방식이 많다). 오차는 방식마다 그 방식
    회차들의 평균(measured)과 예측의 차이를 한 번씩 센다."""
    used = runs[runs["used"]] if len(runs) else runs
    out = {"regime": regime, "status": "no_runs" if fit is None else "fitted",
           "n_runs": 0 if fit is None else fit.n_runs,
           "methods": {str(m): int(n) for m, n in used.groupby("method").size().items()} if len(used) else {},
           "coef": {} if fit is None else dict(fit.coef), "term_status": {} if fit is None else dict(fit.status),
           "loo_total": int(len(loo)), "loo_n": 0, "loo_mae": None, "loo_mean_abs_rel": None,
           "loo_max_abs_rel": None,
           "lomo_total": 0 if lomo is None else int(len(lomo)), "lomo_n": 0, "lomo_mae": None,
           "lomo_mean_abs_rel": None,
           "req_duration_s": None if fit is None else fit.req_duration_s,
           "req_equiv_s": None,
           # 식별 가능성: 맞춘 설계의 조건수(> 30이면 weak — 계수 분할을 믿기 어렵다)와 계수가 0에 걸린 맞춘 항
           "condition": None if fit is None else fit.condition, "weak": False if fit is None else fit.weak,
           "at_bound": [] if fit is None else fit.at_bound}
    ok = loo[loo["predicted"].notna()]
    if len(ok):
        rel = ok["rel_error"].astype(float).abs()
        out.update(loo_n=int(len(ok)), loo_mae=float(ok["error"].astype(float).abs().mean()),
                   loo_mean_abs_rel=float(rel.mean()), loo_max_abs_rel=float(rel.max()))
    if lomo is not None and len(lomo):
        ok = lomo[lomo["predicted"].notna()]
        if len(ok):
            out.update(lomo_n=int(len(ok)), lomo_mae=_finite(ok["error"].astype(float).abs().mean()),
                       lomo_mean_abs_rel=_finite(ok["rel_error"].astype(float).abs().mean()))
    if fit is not None and fit.status.get("requests") == "fitted" and fit.coef.get("continuous"):
        # 단발 측위 1회 비용을 '연속 측위 몇 초어치'로 바꾼 값. 폰의 평균 측위 대기(req_duration_s)보다 크면 단발
        # 측위에 GNSS 켜짐 말고도 드는 몫(깨움·CPU 붙잡기·시동)이 있다는 뜻이다.
        out["req_equiv_s"] = 3600 * fit.coef["requests"] / fit.coef["continuous"]
    return out


def energy_tables(battery_rows: list[dict], replay_rows: list[dict], battery_summary: pd.DataFrame | None,
                  cfg: dict, stats: dict) -> tuple[dict[str, pd.DataFrame], dict]:
    """run.py가 모은 행으로 결과표 여섯 개와 요약을 만든다. cfg = experiments.yaml의 energy 블록(regime, min_hours,
    min_support, bootstrap, seed), stats = stats 블록(targets, use, bootstrap, seed).
    energy_paired의 구간은 세션을 다시 뽑은 변동만 반영한다(계수의 불확실성은 들어 있지 않다). 특징값이 빠진 재생 행은
    추정 없이 reason = no_features다."""
    regime, min_support = cfg["regime"], cfg["min_support"]
    runs = select_runs(_frame(battery_rows, RUN_INPUT_COLS), regime, cfg["min_hours"])
    candidates = runs[runs["why_not"].isna()].reset_index(drop=True)
    fit = fit_energy(candidates, regime, min_support)
    runs["used"] = runs["session"].astype(str).isin(fit.sessions if fit else [])
    fitted_terms = {t for t, s in (fit.status if fit else {}).items() if s == "fitted"}
    for i in runs.index[runs["why_not"].isna() & ~runs["used"]]:
        # 후보였지만 꼭 필요한 항을 못 맞춰 맞추기에서 빠진 회차(예: 걸음 센서 항의 근거가 D 한 회차뿐)
        missing = sorted(needed_terms(runs.loc[i]) - fitted_terms)
        runs.loc[i, "why_not"] = "unfitted:" + ",".join(missing) if missing else "unfitted"
    loo = leave_one_out(candidates, regime, min_support)
    for col in ("fitted", "loo_predicted", "loo_reason"):
        runs[col] = pd.Series([None] * len(runs), index=runs.index, dtype=object)
    picked = runs.index[runs["used"]]
    runs.loc[picked, "fitted"] = [predict_energy(fit, runs.loc[i])[0] for i in picked]
    by_session = loo.set_index("session")
    for i in runs.index[runs["session"].isin(by_session.index)]:
        runs.loc[i, "loo_predicted"] = by_session.loc[runs.loc[i, "session"], "predicted"]
        runs.loc[i, "loo_reason"] = by_session.loc[runs.loc[i, "session"], "reason"]

    est = _frame(replay_rows, REPLAY_INPUT_COLS)
    # 특징값이 빠진 재생 행은 0으로 채워 추정하지 않는다(채우면 '측위를 안 하는 정책'의 값처럼 보이는 엉터리 추정이 된다)
    preds = [(None, "no_features") if r[FEATURES].isna().any() else predict_energy(fit, r) for _, r in est.iterrows()]
    est["est_mah_per_h"] = [p for p, _ in preds]
    est["reason"] = [why for _, why in preds]
    fits = bootstrap_fits(candidates, regime, min_support, cfg["bootstrap"], cfg["seed"])

    paired = _frame([], PAIRED_COLS)
    if est["est_mah_per_h"].notna().any():
        frame = est.assign(method="energy_model")
        parts = [paired_stats(frame, t, stats["use"], ["est_mah_per_h"], stats["bootstrap"], stats["seed"])
                 for t in stats.get("targets") or []]
        parts = [p for p in parts if not p.empty]
        if parts:
            paired = pd.concat(parts, ignore_index=True)
    lomo = leave_one_method_out(candidates, regime, min_support) if len(candidates) else _frame([], LOMO_COLS)
    tables = {"energy_runs": runs[ENERGY_RUN_COLS], "energy_fit": fit_table(fit), "energy_lomo": lomo,
              "energy_estimates": est[ESTIMATE_COLS],
              "energy_policy": policy_table(est, fit, fits, battery_summary, regime, cfg["seed"]),
              "energy_paired": paired}
    return tables, summarize(fit, runs, loo, regime, lomo)
