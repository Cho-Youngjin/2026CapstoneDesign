"""배터리 회차별 예상 대 실측과 3일 계획(12/2~) Q·B 짝 비교(2026-12-03).

1) 켜짐 모델(analysis.energy_gps)에 '움직임'(통학·외출 = 1, 집 정지 = 0) 항을 더해, 회차마다 그 회차를 뺀 맞춤으로
   예상 mAh/h를 내고 실측과의 차(잔차)를 본다. 잔차 = 요청 수·GPS 켜짐 시간으로 설명되지 않는 소모(달리기·화면·CPU 등).
2) 3일 계획 통학 회차(가는 길 = 13시 전 출발)를 날짜·방향별로 놓고 Q 대 B를 실측·예상·잔차로 견준다.
   같은 날은 방향이 다르고, 같은 방향은 날이 다르다 — 회차가 적어 검정 대신 값과 방향만 낸다.

사용(research/에서): python -m analysis.energy_pairs [--since 2026-12-02]
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from .config import load_experiment, load_sessions
from .energy import sensor_flags
from .energy_gps import collect

KST = timezone(timedelta(hours=9))
MODELS = {"요청": ["requests_per_h"], "켜짐": ["requests_per_h", "gps_on_s_per_h"],
          "켜짐+움직임": ["requests_per_h", "gps_on_s_per_h", "moving"],
          # 걸음 센서를 켠 정책(D·Q)이 움직이는 동안: 걸음 센서 + 걷는 동안 5초마다 깨우기(수면 체제 격자)의 몫(2026-12-03)
          "켜짐+움직임+걸음": ["requests_per_h", "gps_on_s_per_h", "moving", "steps_moving"]}
BEST = "켜짐+움직임+걸음"


def loo_predict(df: pd.DataFrame, cols: list[str]) -> tuple[np.ndarray, np.ndarray]:
    """전체 맞춤 계수와 회차마다 그 회차를 뺀 맞춤의 예측."""
    x = np.column_stack([np.ones(len(df))] + [df[c].to_numpy(float) for c in cols])
    y = df.mah_per_h.to_numpy(float)
    coef = np.linalg.lstsq(x, y, rcond=None)[0]
    pred = np.empty(len(df))
    for i in range(len(df)):
        m = np.arange(len(df)) != i
        pred[i] = x[i] @ np.linalg.lstsq(x[m], y[m], rcond=None)[0]
    return coef, pred


def start_kst(session_id: str) -> datetime:
    return datetime.strptime(session_id[:15], "%Y%m%d-%H%M%S").replace(tzinfo=KST)


def direction(session_id: str, course) -> str:
    """방향: sessions.yaml course의 '가는 길'·'오는 길'. 적혀 있지 않으면 출발 시각(13시 전 = 가는 길)으로 어림한다
    — 오후에 학교로 가는 날도 있어(12/3 B 14:13) 시각만으로는 틀린다."""
    text = str(course or "")
    for d in ("가는 길", "오는 길"):
        if d in text:
            return d
    return "가는 길" if start_kst(session_id).hour < 13 else "오는 길"


def plan_table(df: pd.DataFrame, since: str) -> pd.DataFrame:
    """3일 계획 통학 회차(집 정지·외출 제외, Q·B만)."""
    d = df[(df.session >= since.replace("-", "")) & (df.scene.isna())].copy()
    d = d[d.method.str.startswith("q_table") | d.method.str.startswith("fixed_30s")]
    d["policy"] = np.where(d.method.str.startswith("q_table"), "Q", "B")
    d["day"] = [start_kst(s).strftime("%m/%d") for s in d.session]
    courses = d["course"] if "course" in d else pd.Series([None] * len(d), index=d.index)
    d["direction"] = [direction(s, c) for s, c in zip(d.session, courses)]
    return d


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default="experiments.yaml")
    ap.add_argument("--since", default="2026-12-02")
    a = ap.parse_args(argv)
    df = collect(Path(a.config))
    exp = load_experiment(Path(a.config))
    listed = {s["id"]: s for s in load_sessions(exp.sessions_file)}

    def os_steps(sid: str) -> float:
        p = json.loads((exp.data_dir / sid / "meta.json").read_text(encoding="utf-8")).get("policy") or {}
        return float(sensor_flags(str(p.get("policyId", "")), p.get("detectorId"), p.get("policyParams"))["os_steps"])
    df["os_steps"] = df.session.map(os_steps)
    df["scene"] = df.session.map(lambda i: listed[i].get("scene"))
    df["course"] = df.session.map(lambda i: listed[i].get("course"))
    # scene 표시가 생기기 전(11/21·11/25)의 집 정지 회차는 course가 '집,'으로 시작한다
    home = (df.scene == "home") | df.session.map(lambda i: str(listed[i].get("course") or "").startswith("집,"))
    df["moving"] = (~home).astype(float)
    df["steps_moving"] = df.os_steps * df.moving
    print(f"수면 체제 배터리 회차 {len(df)}개")
    for name, cols in MODELS.items():
        coef, pred = loo_predict(df, cols)
        terms = ", ".join(f"{c} {v:.4f}" for c, v in zip(["기본"] + cols, coef))
        print(f"{name}: {terms} | LOO 평균 절대 오차 {np.mean(np.abs(pred - df.mah_per_h)):.1f} mAh/h")
        df[f"pred_{name}"] = pred
    best = BEST
    df["resid"] = df.mah_per_h - df[f"pred_{best}"]
    out = Path("results/energy_pairs.csv")
    df.to_csv(out, index=False)
    show = ["session", "method", "scene", "hours", "requests_per_h", "gps_on_s_per_h", "mah_per_h", f"pred_{best}", "resid"]
    print("\n회차별 예상(한 회차 뺀 맞춤) 대 실측:")
    print(df[show].sort_values("session").round(1).to_string(index=False))

    plan = plan_table(df, a.since)
    print(f"\n3일 계획 통학 회차({a.since}~): {len(plan)}개")
    if plan.empty:
        return 0
    cols = ["day", "direction", "policy", "hours", "requests_per_h", "gps_on_s_per_h", "mah_per_h", f"pred_{best}", "resid"]
    print(plan.sort_values(["day", "direction"])[cols].round(1).to_string(index=False))
    agg = plan.groupby(["direction", "policy"]).agg(n=("session", "count"), mah_per_h=("mah_per_h", "mean"),
                                                     pred=(f"pred_{best}", "mean"), resid=("resid", "mean")).round(1)
    print("\n방향별 평균:")
    print(agg.to_string())
    piv = plan.pivot_table(index="direction", columns="policy", values=["mah_per_h", f"pred_{best}"], aggfunc="mean")
    print()
    for direction in piv.index:
        row = piv.loc[direction]
        if pd.notna(row.get(("mah_per_h", "Q"))) and pd.notna(row.get(("mah_per_h", "B"))):
            print(f"Q − B ({direction}): 실측 {row[('mah_per_h', 'Q')] - row[('mah_per_h', 'B')]:+.1f}, 모델 예상 차(요청·켜짐·걸음 센서) "
                  f"{row[(f'pred_{best}', 'Q')] - row[(f'pred_{best}', 'B')]:+.1f} mAh/h")
        else:
            print(f"Q − B ({direction}): 아직 짝 없음")
    # 방향을 섞은 전체: 같은 날 Q·B는 방향이 달라 날마다의 차가 방향 차를 품는다 — 방향별 짝이 생기기 전 참고용
    q, b = plan[plan.policy == "Q"], plan[plan.policy == "B"]
    if len(q) and len(b):
        print(f"전체 평균(방향 섞임) Q {q.mah_per_h.mean():.1f} 대 B {b.mah_per_h.mean():.1f} mAh/h, "
              f"예상 Q {q[f'pred_{best}'].mean():.1f} 대 B {b[f'pred_{best}'].mean():.1f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
