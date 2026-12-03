"""걸음 빈도에 따라 보폭을 바꾸면 걸은 거리 어림이 나아지는가(2026-12-03, 추가 연구 5번).

정답 기록(평가용 14 + pilot)의 걷기 구간을 30초 창으로 잘라, 정답 직선 거리(곧게 걸은 창만) ÷ 걸음 수 = 보폭,
걸음 수 ÷ 초 = 걸음 빈도(Hz)를 잰다. 세 모델로 창의 걸은 거리를 어림해 한 세션씩 빼는 평가로 견준다.
- fixed: 0.75m (지금 Q 표)
- const: 학습 세션들의 보폭 중앙값(같은 사람 상수 보폭)
- linear: 보폭 = a + b × 걸음 빈도 (Weinberg 계열의 단순형)

창 조건: 탈것 구간과 안 겹침, 정답 점 정확도 10m 이하, 걸음 ≥ 20, 직선 거리 ≥ 15m, 직선 ÷ 경로 ≥ 0.9.
사용(research/에서): python -m analysis.stride_cadence
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from . import qlearn as ql

WINDOW_S = 30
MIN_STEPS, MIN_CHORD_M, MIN_STRAIGHT, MAX_ACC = 20, 15.0, 0.9, 10.0


def windows(ss: ql.SimSession) -> pd.DataFrame:
    """세션 하나의 30초 창(겹치지 않게)."""
    rows = []
    good = ss.gps_acc <= MAX_ACC
    t, xy = ss.gps_t[good], ss.gps_xy[good]
    if len(t) < 2:
        return pd.DataFrame()
    for t0 in np.arange(ss.start_ms, ss.end_ms - WINDOW_S * 1000, WINDOW_S * 1000):
        t1 = t0 + WINDOW_S * 1000
        if any(v.start_ms < t1 and v.end_ms > t0 for v in ss.vehicles):
            continue
        sel = (t >= t0) & (t <= t1)
        if sel.sum() < WINDOW_S // 2:
            continue
        p = xy[sel]
        tt = t[sel]
        steps = ss.cum_at(tt[-1]) - ss.cum_at(tt[0])
        chord = float(np.hypot(*(p[-1] - p[0])))
        path = float(np.hypot(*np.diff(p, axis=0).T).sum())
        if steps < MIN_STEPS or chord < MIN_CHORD_M or path <= 0 or chord / path < MIN_STRAIGHT:
            continue
        secs = (tt[-1] - tt[0]) / 1000
        rows.append({"session": ss.sid, "t0": t0, "steps": steps, "secs": secs, "chord_m": chord,
                     "cadence_hz": steps / secs, "stride_m": chord / steps, "speed_mps": chord / secs})
    return pd.DataFrame(rows)


def loso(df: pd.DataFrame) -> pd.DataFrame:
    """세션마다 다른 세션으로 맞춘 모델로 그 세션 창의 걸은 거리를 어림한다."""
    out = []
    for sid in df.session.unique():
        tr, te = df[df.session != sid], df[df.session == sid]
        b, a = np.polyfit(tr.cadence_hz, tr.stride_m, 1)
        const = float(tr.stride_m.median())
        for name, stride in (("fixed", np.full(len(te), ql.STRIDE_M)), ("const", np.full(len(te), const)),
                             ("linear", a + b * te.cadence_hz.to_numpy())):
            err = te.steps.to_numpy() * stride - te.chord_m.to_numpy()
            out.append({"session": sid, "model": name, "n": len(te), "mae_m": float(np.mean(np.abs(err))),
                        "bias_m": float(np.mean(err)), "rel_mae_pct": float(np.mean(np.abs(err) / te.chord_m) * 100)})
    return pd.DataFrame(out)


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ev, pilot = ql.load_all()
    df = pd.concat([windows(s) for s in ev + pilot], ignore_index=True)
    df.to_csv(ql.ROOT / "results/qlearn/stride_cadence_windows.csv", index=False)
    print(f"창 {len(df)}개, 세션 {df.session.nunique()}개")
    print("걸음 빈도(Hz) 분위:", df.cadence_hz.quantile([0.05, 0.25, 0.5, 0.75, 0.95]).round(2).to_dict())
    print("보폭(m) 분위:", df.stride_m.quantile([0.05, 0.25, 0.5, 0.75, 0.95]).round(3).to_dict())
    b, a = np.polyfit(df.cadence_hz, df.stride_m, 1)
    r = float(np.corrcoef(df.cadence_hz, df.stride_m)[0, 1])
    print(f"전체 맞춤: 보폭 = {a:.3f} + {b:.3f} × 걸음 빈도, 상관 {r:.2f}")
    fast = df[df.cadence_hz >= 2.2]
    print(f"빠른 창(≥2.2Hz, 뛰기 근처) {len(fast)}개, 보폭 중앙 {fast.stride_m.median() if len(fast) else float('nan'):.3f}")
    res = loso(df)
    res.to_csv(ql.ROOT / "results/qlearn/stride_cadence_loso.csv", index=False)
    w = res.assign(w_abs=res.mae_m * res.n, w_rel=res.rel_mae_pct * res.n).groupby("model")
    summary = pd.DataFrame({"창 가중 MAE(m)": w.w_abs.sum() / w.n.sum(), "창 가중 상대 오차(%)": w.w_rel.sum() / w.n.sum(),
                            "세션 중앙 MAE(m)": res.groupby("model").mae_m.median()}).round(2)
    print(summary.to_string())
    piv = res.pivot(index="session", columns="model", values="mae_m")
    print(f"linear가 const보다 작은 세션 {(piv.linear < piv.const).sum()}/{len(piv)}, "
          f"const가 fixed보다 작은 세션 {(piv.const < piv.fixed).sum()}/{len(piv)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
