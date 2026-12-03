"""폰에서 정답 없이 계속 배우기(온라인 Q-학습, 대리 보상) 시뮬레이션 — 연구 2번(2026-12-02).

실사용자 기록에는 1초 GPS 정답이 없어 서버에서 다시 시뮬레이션할 수 없다(정책이 고른 측위만 남는다). 대신 폰이 자기가 겪는
측위마다 대리 보상(proxy_span_error: 걸은 거리 대 측위 사이 직선 거리)으로 표를 조금씩 고치면, 그 사람에게 맞춰질 수 있다.

1. 처음 표: pilot 세션만(평가용 팀원과 다른 사람 포함)으로 정답 보상으로 배운다(서버가 내려주는 표 역할).
2. 팀원의 평가용 14세션을 시각순으로 지나며:
   - frozen: 처음 표 그대로
   - online_proxy: 세션마다 대리 보상으로 α·ε를 작게 두고 고치며 쓴다(다음 세션으로 이어진다)
   - online_truth: 같은 방식이되 정답 보상(상한 — 실제 폰에서는 못 한다)
   각 세션에서 실제로 잰 측위로 진짜 걷기 오차를 잰다(학습 중 탐험으로 잰 측위까지 포함 — 폰이 실제로 내는 경로).

사용(research/에서): python -m analysis.qonline --seeds 3 --out results/qlearn/online.csv
"""
from __future__ import annotations

import argparse
import random
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from . import qlearn as ql

VARIANT, LAM, TAG = "fixed", 0.7, "since+square+retry"
ALPHA, EPS = 0.05, 0.03


def _run(job) -> list[dict]:
    seed, eps, alpha = job
    ev, pilot = ql.load_all()
    ev = sorted(ev, key=lambda s: s.sid)
    opts = ql.options_from_tag(TAG)
    q0 = ql.train(pilot, VARIANT, LAM, epochs=120, seed=seed, opts=opts)
    tables = {"frozen": q0, "online_proxy": q0.copy(), "online_truth": q0.copy()}
    rewards = {"frozen": opts, "online_proxy": replace(opts, reward="proxysq"), "online_truth": opts}
    rng = random.Random(1000 + seed)
    rows = []
    for n, ss in enumerate(ev):
        for name, q in tables.items():
            learn = name != "frozen"
            res = ql.run_episode(ss, q, VARIANT, LAM, opts=rewards[name], rng=rng if learn else None,
                                 eps=eps if learn else 0.0, alpha=alpha if learn else 0.0)
            idx = np.array(res.fixes, dtype=int)
            w = ql.walk_error(ss, ss.gps_t[idx], ss.gps_xy[idx])
            rows.append({"seed": seed, "eps": eps, "alpha": alpha, "order": n, "session": ss.sid, "mode": name,
                         "fixes_per_hour": len(idx) / ss.hours, **w})
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--eps", type=float, default=EPS)
    ap.add_argument("--alpha", type=float, default=ALPHA)
    ap.add_argument("--out", default=str(ql.ROOT / "results/qlearn/online.csv"))
    a = ap.parse_args(argv)
    with ProcessPoolExecutor(a.seeds) as pool:
        df = pd.DataFrame([r for rows in pool.map(_run, [(s, a.eps, a.alpha) for s in range(a.seeds)]) for r in rows])
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, index=False)
    df["half"] = np.where(df.order < 7, "앞 7세션", "뒤 7세션")
    print(df.groupby(["mode", "half"]).agg(fph=("fixes_per_hour", "mean"), p95=("walk_p95_m", "mean"),
                                           p95_med=("walk_p95_m", "median")).round(1).to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
