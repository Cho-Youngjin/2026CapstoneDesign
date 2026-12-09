"""탈것 노선 매칭(transit) 재검증 보고(설계 docs/superpowers/specs/2026-12-09-transit-matching-design.md 5장).

analysis.run --config experiments_transit.yaml이 만든 path_metrics.csv와 transit 복원 캐시를 읽어
- 세션 × 방법(local_straight·osrm_match_radius·hybrid·transit)의 탈것·걷기 P95(m)
- 세션마다 탈것 구간을 이은 방식(지하철·버스 등 노선 / 차도 / 직선)
을 보인다. 노선 번호·이름은 사는 곳과 통학 경로가 드러나므로 --with-ref일 때만 보이고, 문서에는 적지 않는다.

사용(research/에서): python -m analysis.transit_report --results results/transit [--with-ref]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

Q = "q_table[os] table=fixed_since_sq_retry_l0.7_e5"
RUN_KEY = "q_table-os-table=fixed_since_sq_retry_l0.7_e5-ttff0"
METHODS = ["local_straight", "osrm_match_radius", "hybrid", "transit"]
METRICS = ["vehicle_p95_m", "walk_p95_m"]
MODE_KO = {"subway": "지하철", "train": "철도", "light_rail": "경전철", "tram": "트램", "monorail": "모노레일",
           "bus": "버스"}


def p95_table(pm: pd.DataFrame) -> pd.DataFrame:
    """Q 재생만, 행 세션 × 열 (지표, 방법). 열 순서는 METRICS × METHODS다."""
    pm = pm[(pm.run == Q) & pm.method.isin(METHODS)]
    t = pm.pivot_table(index="session", columns="method", values=METRICS, dropna=False)
    cols = pd.MultiIndex.from_tuples([(v, m) for v in METRICS for m in METHODS])
    return t.reindex(columns=cols).sort_index()


def vehicle_ways(segments: list[dict], with_ref: bool = False) -> list[str]:
    """탈것 구간마다 '<종류> 노선', '차도'(노선 없이 이음), '직선'(fallback) 중 하나."""
    out = []
    for s in segments:
        if s.get("kind") != "vehicle":
            continue
        t = s.get("transit")
        if t:
            label = f"{MODE_KO.get(t.get('mode'), t.get('mode'))} 노선"
            ref = t.get("ref") or t.get("name")
            out.append(f"{label} {ref}" if with_ref and ref else label)
        else:
            out.append("직선" if s.get("fallback") else "차도")
    return out


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--results", default="results/transit", help="analysis.run 결과 폴더")
    ap.add_argument("--with-ref", action="store_true", help="노선 번호·이름도 보인다(문서에는 적지 않는다)")
    a = ap.parse_args(argv)
    results = Path(a.results)
    pm = pd.read_csv(results / "path_metrics.csv")
    with pd.option_context("display.width", 220, "display.max_columns", 20):
        print(p95_table(pm).round(1).to_string())
    for sid in sorted(pm.session.unique()):
        f = results / "recon" / sid / RUN_KEY / "transit.json"
        if not f.exists():
            print(f"{sid}: transit 복원 없음")
            continue
        ways = vehicle_ways(json.loads(f.read_text(encoding="utf-8")), a.with_ref)
        print(f"{sid}: 탈것 구간 {len(ways)}개 — {', '.join(ways) if ways else '없음'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
