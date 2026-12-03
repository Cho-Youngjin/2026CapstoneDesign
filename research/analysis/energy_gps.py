"""배터리 = 기본 + 요청 수 + GPS 켜짐 시간 직선 모델(2026-12-02, 연구 3번).

지금 Q 보상은 측위 요청 하나를 0.17mAh로 똑같이 친다. 그런데 실패하는 요청은 GPS가 15초 내내 켜져 있다
(12/1 성수 B: 요청 194회 중 103회 실패 → 90 mAh/h). 수면 체제 배터리 회차로 두 모델을 견준다.

- 요청 모델: mAh/h = 기본 + a × 요청/h
- 켜짐 모델: mAh/h = 기본 + a × 요청/h + b × GPS 켜짐 초/h (요청 대기 시간 합 + 연속 측위 시간)

연속 측위 정책(A continuous_10m, C activity_gated)은 GPS를 계속 켜 두는 다른 방식이라 뺀다. 한 회차씩 빼고 맞춰
예측 오차(LOO)를 본다. 사용(research/에서): python -m analysis.energy_gps
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from .battery import battery_run
from .config import load_experiment, load_sessions
from .energy import phone_features
from .gauge import GaugeLog

CONTINUOUS = ("continuous_10m", "activity_gated")


def collect(config: Path) -> pd.DataFrame:
    exp = load_experiment(config)
    gauge = GaugeLog.from_dir(exp.battery["dumps"]) if exp.battery["dumps"] else None
    rows = []
    for s in load_sessions(exp.sessions_file):
        if s["use"] != "battery":
            continue
        sdir = exp.data_dir / s["id"]
        try:
            run = battery_run(sdir, exp.battery["current_units"], exp.battery["align_steps"], exp.battery["package"],
                              s.get("until_ms"), s.get("still_until_ms"), gauge, s["stops_ms"])
            feats = phone_features(sdir, s.get("until_ms"), exp.battery["align_steps"], gauge, s["stops_ms"])
        except Exception as e:  # noqa: BLE001 — 회차 하나가 깨져도 나머지로 맞춘다
            print(f"건너뜀 {s['id']}: {type(e).__name__}", file=sys.stderr)
            continue
        if feats is None or run.get("excluded") or s.get("gps_leak") or run.get("regime") != "sleep":
            continue
        if any(run["method"].startswith(c) for c in CONTINUOUS) or not run.get("hours") or run["hours"] < 0.4:
            continue
        wait = feats.get("req_duration_s") or 0.0
        rows.append({"session": s["id"], "method": run["method"] + (f" @{s['scene']}" if s.get("scene") else ""),
                     "hours": run["hours"], "mah_per_h": run["mah_per_h"], "requests_per_h": feats["requests_per_h"],
                     "gps_on_s_per_h": feats["requests_per_h"] * wait + feats["continuous_share"] * 3600,
                     "fixes_per_h": feats["fixes_per_h"]})
    return pd.DataFrame(rows)


def fit(df: pd.DataFrame, cols: list[str]) -> tuple[np.ndarray, float]:
    """최소제곱 계수(기본 먼저)와 한 회차씩 뺀 예측의 평균 절대 오차(mAh/h)."""
    x = np.column_stack([np.ones(len(df))] + [df[c].to_numpy(float) for c in cols])
    y = df.mah_per_h.to_numpy(float)
    coef = np.linalg.lstsq(x, y, rcond=None)[0]
    errs = []
    for i in range(len(df)):
        m = np.arange(len(df)) != i
        c = np.linalg.lstsq(x[m], y[m], rcond=None)[0]
        errs.append(abs(x[i] @ c - y[i]))
    return coef, float(np.mean(errs))


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    df = collect(Path("experiments.yaml"))
    out = Path("results/energy_gps_runs.csv")
    df.to_csv(out, index=False)
    print(f"회차 {len(df)}개 ({', '.join(sorted(df.method.unique()))})")
    for name, cols in (("요청 모델", ["requests_per_h"]), ("켜짐 모델", ["requests_per_h", "gps_on_s_per_h"]),
                       ("켜짐만", ["gps_on_s_per_h"])):
        coef, loo = fit(df, cols)
        terms = ", ".join(f"{c} {v:.4f}" for c, v in zip(["기본"] + cols, coef))
        print(f"{name}: {terms} | LOO 평균 절대 오차 {loo:.1f} mAh/h")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
