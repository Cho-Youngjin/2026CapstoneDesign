"""표 고정 뒤 받은 정답 기록(use: holdout)의 사전 고정 평가 보고(docs/research/q-table-freeze.md).

analysis.run --config experiments_holdout.yaml이 만든 path_metrics.csv를 읽어, 고정 기록에 적은 그대로 보고한다.
- 주 지표: 측위/h, 걷기·정지 P95(local_straight, 탑승~하차 표시 구간 제외)
- 부 지표: 서버 hybrid 복원의 걷기 P95·탈것 P95
- 비교: Q 대 B·D·새 D 세션 짝, 정확한 부호순위 검정. 세션이 적어 p값은 약하다 — 세션별 값을 함께 낸다.
결과가 나빠도 표를 바꾸지 않는다.

사용(research/에서): python -m analysis.holdout_report [--results results/holdout]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from .qnested import wilcoxon_exact

Q = "q_table[os] table=fixed_since_sq_retry_l0.7_e5"
OTHERS = {"B": "fixed_30s", "D": "step_budget[os] e_m=50", "새 D": "step_budget[os] e_m=50 vehicle_gap_s=30"}
NAMES = {Q: "Q", **{v: k for k, v in OTHERS.items()}}
# (방법, 지표, 주/부)
METRICS = [("local_straight", "fixes_per_hour", "주"), ("local_straight", "walk_p95_m", "주"),
           ("hybrid", "walk_p95_m", "부"), ("hybrid", "vehicle_p95_m", "부")]


def per_session(pm: pd.DataFrame) -> pd.DataFrame:
    """세션 × 방식 표(주·부 지표)."""
    pm = pm[pm.run.isin(NAMES)]
    cols = []
    for method, metric, _ in METRICS:
        t = pm[pm.method == method].pivot_table(index="session", columns="run", values=metric)
        t.columns = [f"{NAMES[c]} {method} {metric}" for c in t.columns]
        cols.append(t)
    return pd.concat(cols, axis=1).sort_index()


def paired(pm: pd.DataFrame) -> pd.DataFrame:
    """Q 대 B·D·새 D: 짝 수, 중앙 차(Q−상대), Q가 작은 세션 수, 정확한 부호순위 p."""
    rows = []
    for method, metric, kind in METRICS:
        m = pm[pm.method == method]
        q = m[m.run == Q].set_index("session")[metric]
        for name, run in OTHERS.items():
            o = m[m.run == run].set_index("session")[metric]
            common = q.index.intersection(o.index)
            qa, oa = q.loc[common].to_numpy(dtype=float), o.loc[common].to_numpy(dtype=float)
            ok = np.isfinite(qa) & np.isfinite(oa)        # 두 쪽 값이 다 있는 짝만(중앙값도 같은 짝으로)
            qa, oa = qa[ok], oa[ok]
            d = qa - oa
            rows.append({"지표": f"{method} {metric}", "구분": kind, "상대": name, "n": len(d),
                         "Q 중앙": float(np.median(qa)) if len(d) else np.nan,
                         "상대 중앙": float(np.median(oa)) if len(d) else np.nan,
                         "중앙 차": float(np.median(d)) if len(d) else np.nan,
                         "Q 작음": int((d < 0).sum()), "p": wilcoxon_exact(d) if len(d) else np.nan})
    return pd.DataFrame(rows)


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--results", default="results/holdout")
    a = ap.parse_args(argv)
    res = Path(a.results)
    pm = pd.read_csv(res / "path_metrics.csv")
    pm = pm[pm.use == "holdout"]
    if pm.empty:
        print("holdout 세션 결과가 없습니다 — sessions.yaml에 use: holdout으로 등록하고 analysis.run을 먼저 돌리세요.")
        return 1
    table = per_session(pm)
    stats = paired(pm)
    table.to_csv(res / "holdout_sessions.csv")
    stats.to_csv(res / "holdout_paired.csv", index=False)
    print(f"holdout 세션 {table.shape[0]}개\n")
    print(table.round(1).to_string())
    print()
    print(stats.round(3).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
