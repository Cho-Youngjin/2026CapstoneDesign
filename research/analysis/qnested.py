"""Q-학습 설정 고르기까지 포함한 중첩 교차검증(2026-12-02). 사후 선택 편향 없이 "고르는 방법"의 성능을 잰다.

바깥: 평가용 세션 하나(k)를 뺀다. 안쪽: 남은 13세션을 3겹으로 나눠 후보 설정마다 (안쪽 학습 = 두 겹 + pilot → 남은 겹)
점수를 낸다. 고르는 규칙(미리 정함): 안쪽 평균 측위/h가 같은 세션의 D(step_budget e_m=50) 평균 이하인 후보 중 안쪽 걷기
P95 평균이 가장 작은 것. 없으면 측위/h가 가장 적은 것. 고른 설정을 k를 뺀 모든 세션 + pilot으로 씨앗 3개 평균(앙상블)
표로 배워 k에서 잰다. k는 고르기·학습 어디에도 쓰이지 않는다.

사용(research/에서): python -m analysis.qnested --jobs 6 --out results/qlearn/nested.csv
"""
from __future__ import annotations

import argparse
import itertools
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from . import qlearn as ql

CANDIDATES = [(v, tag, lam) for v in ("fixed", "learned")
              for tag in ("retry", "since+retry", "square+retry", "since+square+retry")
              for lam in (0.5, 0.7, 1.0)]
INNER_FOLDS = 3
OUTER_SEEDS = 3

_W: dict = {}


def _init():
    _W["ev"], _W["pilot"] = ql.load_all()


def _inner(job):
    """(바깥 k, 안쪽 겹 f, 후보) → 안쪽 시험 세션마다 지표."""
    k, f, (variant, tag, lam) = job
    ev, pilot = _W["ev"], _W["pilot"]
    rest = [i for i in range(len(ev)) if i != k]
    test = [i for j, i in enumerate(rest) if j % INNER_FOLDS == f]
    train = [ev[i] for i in rest if i not in test] + pilot
    opts = ql.options_from_tag(tag)
    q = ql.train(train, variant, lam, epochs=120, seed=0, opts=opts)
    out = []
    for i in test:
        r = ql.evaluate(ev[i], q, variant, lam, opts=opts)
        d = ql.replay_row(ev[i], ql.ROOT / "results/replay" / ev[i].sid / ql.BASELINES["D"])
        out.append({"outer": k, "fold": f, "session": ev[i].sid, "variant": variant, "opts": tag, "lam": lam,
                    "fixes_per_hour": r["fixes_per_hour"], "walk_p95_m": r["walk_p95_m"],
                    "d_fixes_per_hour": d["fixes_per_hour"]})
    return out


def choose(inner: pd.DataFrame) -> tuple:
    g = inner.groupby(["variant", "opts", "lam"]).agg(fph=("fixes_per_hour", "mean"), p95=("walk_p95_m", "mean"),
                                                       dfph=("d_fixes_per_hour", "mean")).reset_index()
    ok = g[g.fph <= g.dfph]
    row = ok.sort_values("p95").iloc[0] if len(ok) else g.sort_values("fph").iloc[0]
    return row.variant, row.opts, float(row.lam)


def _outer(job):
    k, (variant, tag, lam) = job
    ev, pilot = _W["ev"], _W["pilot"]
    opts = ql.options_from_tag(tag)
    train = [s for i, s in enumerate(ev) if i != k] + pilot
    q = ql.train_ensemble(train, variant, lam, OUTER_SEEDS, opts=opts)
    r = ql.evaluate(ev[k], q, variant, lam, opts=opts)
    row = {"session": ev[k].sid, "variant": variant, "opts": tag, "lam": lam, "fixes_per_hour": r["fixes_per_hour"],
           "walk_p95_m": r["walk_p95_m"], "walk_mean_m": r["walk_mean_m"]}
    for name, key in ql.BASELINES.items():
        b = ql.replay_row(ev[k], ql.ROOT / "results/replay" / ev[k].sid / key)
        row[f"{name}_fixes_per_hour"] = b["fixes_per_hour"]
        row[f"{name}_walk_p95_m"] = b["walk_p95_m"]
    return row


def wilcoxon_exact(d) -> float:
    d = np.asarray([x for x in d if x != 0 and np.isfinite(x)])
    n = len(d)
    if n == 0:
        return 1.0
    r = pd.Series(np.abs(d)).rank().to_numpy()
    w, tot = r[d > 0].sum(), r.sum()
    hits = sum(abs(sum(rr for rr, b in zip(r, s) if b) - tot / 2) >= abs(w - tot / 2) - 1e-9
               for s in itertools.product((0, 1), repeat=n))
    return hits / 2 ** n


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--out", default=str(ql.ROOT / "results/qlearn/nested.csv"))
    a = ap.parse_args(argv)
    ev, _ = ql.load_all()
    jobs = [(k, f, c) for k in range(len(ev)) for f in range(INNER_FOLDS) for c in CANDIDATES]
    with ProcessPoolExecutor(a.jobs, initializer=_init) as pool:
        inner = pd.DataFrame([r for rows in pool.map(_inner, jobs, chunksize=1) for r in rows])
        out = Path(a.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        inner.to_csv(out.with_name(out.stem + "_inner.csv"), index=False)
        picks = [(k, choose(inner[inner.outer == k])) for k in range(len(ev))]
        rows = list(pool.map(_outer, picks, chunksize=1))
    df = pd.DataFrame(rows)
    df.to_csv(out, index=False)
    print("바깥 겹마다 고른 설정:")
    print(df.groupby(["variant", "opts", "lam"]).size().to_string())
    print(f"\n고른 설정의 held-out: 측위/h 평균 {df.fixes_per_hour.mean():.1f}, 걷기 P95 평균 {df.walk_p95_m.mean():.1f} "
          f"중앙 {df.walk_p95_m.median():.1f} 최대 {df.walk_p95_m.max():.1f}")
    for name in ql.BASELINES:
        for m in ("fixes_per_hour", "walk_p95_m"):
            d = (df[m] - df[f"{name}_{m}"]).to_numpy()
            print(f"  대 {name:9s} {m:15s} 평균차 {np.nanmean(d):+6.1f} 중앙차 {np.nanmedian(d):+6.1f} "
                  f"Q작음 {(d < 0).sum()}/{np.isfinite(d).sum()} p={wilcoxon_exact(d):.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
