"""걷는 동안 걸음 확인 깨우기 간격을 늘리면 정확도·측위 수·배터리가 어떻게 바뀌는가(2026-12-03).

1) 깨우기 한 번의 소모: 수면 체제 배터리 회차(analysis.energy_pairs의 results/energy_pairs.csv)에
   mAh/h = 기본 + a × 요청/h + b × GPS 켜진 초/h + c × 움직임 + d × 걸음 확인 깨우기/h(wakes.csv 행 수)를 맞춘다.
2) 재생(experiments_grid.yaml → results/grid): Q 고정 표·D를 걷는 동안 격자 5~30초(새 걸음 60초 없으면 30초)로 돌린 결과.
   격자 깨우기 수는 재생기 _adaptiveGrid와 같은 규칙으로 세션 OS 걸음 기록에서 센다.
3) 예상 배터리 차(5초 격자 대비) = d × Δ깨우기/h + 0.33 × Δ측위/h(성공 측위 한 번 ≈ 0.33 mAh, analysis.energy_gps).

사용(research/에서): python -m analysis.run --config experiments_grid.yaml → python -m analysis.wake_grid
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from .config import load_sessions
from .energy_pairs import loo_predict

FIX_MAH = 0.33
GRID_RE = re.compile(r"grid=(\d+)s/(\d+)s@(\d+)s")


def phone_wake_rates(df: pd.DataFrame, data_dir: Path, sessions: dict) -> pd.DataFrame:
    """회차마다 걸음 확인 깨우기(wakes.csv 행)/h. 도착 시각(until)에서 자른다."""
    rates = []
    for sid in df.session:
        d = data_dir / sid
        w = pd.read_csv(d / "wakes.csv") if (d / "wakes.csv").exists() else pd.DataFrame(columns=["t_ms"])
        until = sessions[sid].get("until_ms")
        if until:
            w = w[w.t_ms <= until]
        meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        hours = None
        if len(w) >= 2:
            start = pd.Timestamp(meta["startedAt"]).value // 1_000_000
            end = until or (pd.Timestamp(meta["endedAt"]).value // 1_000_000 if meta.get("endedAt") else w.t_ms.max())
            hours = (end - start) / 3.6e6
        rates.append(len(w) / hours if hours else np.nan)
    return df.assign(hb_per_h=rates)


def fit_wake_cost(energy_csv: Path, data_dir: Path, sessions_file: Path) -> tuple[dict, float, int]:
    df = pd.read_csv(energy_csv)
    df = phone_wake_rates(df, data_dir, {s["id"]: s for s in load_sessions(sessions_file)}).dropna(subset=["hb_per_h"])
    cols = ["requests_per_h", "gps_on_s_per_h", "moving", "hb_per_h"]
    coef, pred = loo_predict(df, cols)
    return dict(zip(["기본"] + cols, coef)), float(np.mean(np.abs(pred - df.mah_per_h))), len(df)


def grid_ticks(steps: pd.DataFrame, start: int, end: int, active: int, idle: int, idle_after: int) -> int:
    """재생기 _adaptiveGrid와 같은 규칙의 격자 깨우기 수(시작 뒤 ~ 끝)."""
    steps = steps.sort_values("t_ms", kind="stable")
    t_arr = steps.t_ms.to_numpy()
    kinds = steps.kind.astype(str).to_numpy()
    vals = pd.to_numeric(steps.value, errors="coerce").to_numpy()
    n, i, ticks = len(steps), 0, 0
    last_step, last_count, t = start, None, start
    while True:
        stepped = False
        while i < n and t_arr[i] <= t:
            if kinds[i] == "count" and not np.isnan(vals[i]):
                if last_count is not None and vals[i] > last_count:
                    stepped = True
                    last_step = max(last_step, t_arr[i])
                last_count = vals[i]
            i += 1
        if start < t <= end:
            ticks += 1
        if t >= end and i >= n:
            break
        t += active if stepped or t - last_step < idle_after else idle
    return ticks


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    coef, loo, n = fit_wake_cost(Path("results/energy_pairs.csv"), Path("data/sessions"), Path("sessions.yaml"))
    per_wake = coef["hb_per_h"]
    print(f"폰 {n}회차 맞춤: " + ", ".join(f"{k} {v:.4f}" for k, v in coef.items()) + f" | LOO {loo:.2f} mAh/h")

    pm = pd.read_csv("results/grid/path_metrics.csv")
    pm = pm[(pm.method == "local_straight") & (pm.use == "eval")]
    rows = []
    cache: dict[tuple, int] = {}
    for r in pm.itertuples():
        m = GRID_RE.search(r.run)
        if not m:
            continue
        active, idle, idle_after = (int(x) * 1000 for x in m.groups())
        key = (r.session, active, idle, idle_after)
        if key not in cache:
            steps = pd.read_csv(Path("data/sessions") / r.session / "os_steps.csv")
            # 재생기와 같은 시작·끝(재생 결과 summary.json)
            out = next((Path("results/grid/replay") / r.session).glob(f"q_table*-g{active}-gi{idle}-ga{idle_after}"))
            summ = json.loads((out / "summary.json").read_text(encoding="utf-8"))
            cache[key] = grid_ticks(steps, int(summ["start_ms"]), int(summ["end_ms"]), active, idle, idle_after)
        rows.append({"session": r.session, "policy": r.run.split(" grid=")[0], "grid_s": active // 1000,
                     "hours": r.duration_s / 3600, "fixes_per_hour": r.fixes_per_hour, "walk_p95_m": r.walk_p95_m,
                     "ticks_per_h": cache[key] / (r.duration_s / 3600)})
    d = pd.DataFrame(rows)
    d.to_csv("results/grid/wake_grid_sessions.csv", index=False)
    agg = d.groupby(["policy", "grid_s"]).agg(fixes_per_h=("fixes_per_hour", "mean"), walk_p95_mean=("walk_p95_m", "mean"),
                                              walk_p95_med=("walk_p95_m", "median"), walk_p95_max=("walk_p95_m", "max"),
                                              wakes_per_h=("ticks_per_h", "mean")).reset_index()
    base = agg[agg.grid_s == 5].set_index("policy")
    agg["d_wakes"] = agg.wakes_per_h - agg.policy.map(base.wakes_per_h)
    agg["d_fixes"] = agg.fixes_per_h - agg.policy.map(base.fixes_per_h)
    agg["d_mah_h"] = per_wake * agg.d_wakes + FIX_MAH * agg.d_fixes
    print(agg.round(2).to_string(index=False))
    b = pm[pm.run == "fixed_30s"]
    if len(b):
        print(f"B(fixed_30s): 측위 {b.fixes_per_hour.mean():.1f}/h, 걷기 P95 평균 {b.walk_p95_m.mean():.1f}·중앙 "
              f"{b.walk_p95_m.median():.1f}")
    # 세션 짝: 5초 대비 걷기 P95가 나빠진 세션 수
    for pol in d.policy.unique():
        p = d[d.policy == pol].pivot(index="session", columns="grid_s", values="walk_p95_m")
        print(pol, {g: f"나빠짐 {(p[g] > p[5] + 0.5).sum()}/{len(p)}" for g in p.columns if g != 5})
    agg.to_csv("results/grid/wake_grid.csv", index=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
