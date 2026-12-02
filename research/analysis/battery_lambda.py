"""배터리 잔량에 따라 λ(측위 아끼는 정도)를 바꾸는 정책을 '여행 하루' 시뮬레이션으로 견준다 — 연구 6번(2026-12-02).

세션 하나는 1~3시간이라 그 안에서 잔량이 20%를 넘나드는 일이 거의 없다. 그래서 평가용 세션들을 무작위로 이어 12시간
여행 하루를 만들고, 세션마다(1~3시간 단위로) 쓸 표의 λ를 고른다. 세션·λ마다 값은 한 세션씩 빼는 평가(LOSO) 결과를 쓴다.

- 소모(mAh) = 시간 × 기본 + 요청 × 0.22 + GPS 켜짐 초 × 0.0378 (analysis.energy_gps 켜짐 모델, 수면 체제 21회차)
- 정책: fixed(λ 하나 내내) · threshold(지금 폰 구현: 20% 미만이면 큰 λ 표) · budget(남은 mAh ÷ 남은 시간으로 고름:
  예상 소모가 남은 양 − 예비 5%에 들어가는 가장 작은 λ)
- 결과: 12시간을 다 기록했는가(배터리가 0이 되기 전), 기록한 시간의 걷기 P95 평균(시간 가중)

전제(단순화): 배터리는 이 앱의 기록과 폰 기본 소모(기본 항)에만 쓰인다. 용량 3,900mAh(S23).
사용(research/에서): python -m analysis.battery_lambda --csv results/qlearn/add_lamgrid.csv
"""
from __future__ import annotations

import argparse
import random
import sys

import numpy as np
import pandas as pd

from . import qlearn as ql

CAPACITY_MAH = 3900
BASE_MAH_H, REQ_MAH, ON_MAH_S = 39.25, 0.2218, 0.0378
DAY_H = 12.0
RESERVE = 0.05


def session_table(csv: str) -> pd.DataFrame:
    df = pd.read_csv(csv)
    df = df[df.variant == "fixed"]
    ev, _ = ql.load_all()
    hours = {s.sid: s.hours for s in ev}
    g = df.groupby(["session", "lam"]).agg(rph=("requests_per_hour", "mean"), gps_on=("gps_on_s", "mean"),
                                           p95=("walk_p95_m", "mean")).reset_index()
    g["hours"] = g.session.map(hours)
    g["mah"] = g.hours * BASE_MAH_H + g.rph * g.hours * REQ_MAH + g.gps_on * ON_MAH_S
    return g


def lam_rates(tab: pd.DataFrame) -> dict:
    """λ별 평균 mAh/h(시간 가중)."""
    return {lam: d.mah.sum() / d.hours.sum() for lam, d in tab.groupby("lam")}


def simulate(tab: pd.DataFrame, start_pct: float, policy: str, lams: list[float], rng: random.Random,
             rate: dict, by: dict) -> dict:
    sessions = sorted(tab.session.unique())
    left = CAPACITY_MAH * start_pct / 100
    t, p95_h, rec_h = 0.0, 0.0, 0.0
    lo, hi = min(lams), max(lams)
    while t < DAY_H - 1e-9:
        sid = rng.choice(sessions)
        if policy.startswith("fixed"):
            lam = float(policy[5:])
        elif policy == "threshold":
            lam = hi if left / CAPACITY_MAH < 0.20 else 0.7
        else:  # budget
            remain_h = DAY_H - t
            usable = left - CAPACITY_MAH * RESERVE
            fit = [x for x in sorted(lams) if rate[x] * remain_h <= usable]
            lam = fit[0] if fit else hi
        r = by[(sid, lam)]
        h = min(r.hours, DAY_H - t)
        use = r.mah * h / r.hours
        if use >= left:            # 이 세션 중간에 꺼진다
            h *= left / use
            p95_h += r.p95 * h
            rec_h += h
            return {"survived": False, "recorded_h": t + h, "p95": p95_h / rec_h}
        left -= use
        p95_h += r.p95 * h
        rec_h += h
        t += h
    return {"survived": True, "recorded_h": DAY_H, "p95": p95_h / rec_h, "end_pct": 100 * left / CAPACITY_MAH}


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--csv", default=str(ql.ROOT / "results/qlearn/add_lamgrid.csv"))
    ap.add_argument("--days", type=int, default=2000)
    a = ap.parse_args(argv)
    tab = session_table(a.csv)
    lams = sorted(tab.lam.unique())
    print("λ별 평균 소모(mAh/h):", {lam: round(d.mah.sum() / d.hours.sum(), 1) for lam, d in tab.groupby("lam")},
          "| 걷기 P95 평균:", tab.groupby("lam").p95.mean().round(1).to_dict())
    rate = lam_rates(tab)
    by = {(r.session, r.lam): r for r in tab.itertuples()}
    rows = []
    policies = [f"fixed{x:g}" for x in lams] + ["threshold", "budget"]
    for start in (15, 18, 20, 25, 30):
        for pol in policies:
            rng = random.Random(0)
            res = [simulate(tab, start, pol, lams, rng, rate, by) for _ in range(a.days)]
            rows.append({"start_%": start, "policy": pol, "survive_%": 100 * np.mean([r["survived"] for r in res]),
                         "recorded_h": np.mean([r["recorded_h"] for r in res]), "walk_p95": np.mean([r["p95"] for r in res])})
    out = pd.DataFrame(rows)
    out.to_csv(ql.ROOT / "results/qlearn/battery_lambda.csv", index=False)
    print(out.round(1).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
