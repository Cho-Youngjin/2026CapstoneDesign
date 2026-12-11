"""서버 학습(2단계, 2026-12-11): 서버가 받은 정답 기록 세션들로 Q 표 묶음을 다시 배우고, 지금 표와 견줘 바꿀지 정한다.

Spring 서버(QTableTrainingService)가 하위 프로세스로 부른다. 학습은 qlearn과 같은 코드·같은 설정(고정 표,
q-table-freeze.md)이라 재생과의 일치가 그대로 이어진다. 여기서 더하는 것은 세 가지다.

- 세션 선별: 서버에는 사람이 고른 path_metrics.csv가 없어, 정상 종료·길이·정답 점 밀도·걸음 수로 자동으로 고른다.
  기존 학습 세션 18개는 모두 통과하고 몇 초짜리·걸음 0 세션은 빠진다(2026-12-11 확인).
- 비교: 새 표와 지금 표(latest.json의 기본 표)를 같은 세션으로 재생해 걷기 P95 중앙값·시간당 측위를 잰다.
  학습에 쓴 세션으로 재는 것이라 일반화 보장은 아니고, 망가진 표가 폰에 바로 가는 것을 막는 안전장치다.
- 묶음·보고서 쓰기: 통과 여부와 관계없이 보고서를 쓰고, 세션이 모자라지 않으면 묶음도 쓴다(서버가 통과일 때만 바꾼다).

    python -m analysis.server_train --sessions <세션 폴더들> --current <latest.json> --out <candidate.json> \
        --report <train-report.json> [--seeds 5] [--epochs 120]
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

from .qlearn import (BUDGETS_M, WAITS_S, Options, SimSession, actions_for, evaluate, export_json, load_sim_session,
                     options_from_tag, train_ensemble, with_os_grid)
from .session import read_meta

# 고정 표와 같은 설정(q_tables.dart의 두 표). 이름도 같게 두어 qtable_bundle check로 상수 표와 견줄 수 있다.
DEFAULT_NAME = "fixed_since_sq_retry_l0.7_e5"
LOW_NAME = "fixed_since_sq_retry_l1_e5"
SPECS = ((DEFAULT_NAME, "fixed", 0.7, "since+square+retry"), (LOW_NAME, "fixed", 1.0, "since+square+retry"))

MIN_MINUTES = 10.0
MIN_TRUTH_PER_S = 0.3     # 정확도 20m 이하 정답 점 밀도. 기존 학습 세션의 최솟값은 0.35였다.
MIN_STEPS = 100
MIN_SESSIONS = 5
TOLERANCE = 0.10          # 걷기 P95 중앙값·시간당 측위가 지금 표보다 이 비율 넘게 나빠지면 바꾸지 않는다.


def check_session(path: Path) -> tuple[SimSession | None, str | None]:
    """세션 폴더 하나를 읽어 학습에 쓸 수 있으면 (세션, None), 아니면 (None, 이유)."""
    meta = read_meta(path)
    if meta.get("mode") != "groundTruth":
        return None, f"정답 기록이 아님(mode={meta.get('mode')})"
    if not meta.get("endedAt"):
        return None, "정상 종료되지 않음"
    try:
        ss = load_sim_session(path)
    except Exception as e:  # 깨진 CSV 등 — 서버는 한 세션 때문에 학습 전체를 멈추지 않는다
        return None, f"읽지 못함({type(e).__name__})"
    ss.sid = path.name
    minutes = ss.hours * 60
    if minutes < MIN_MINUTES:
        return None, f"{minutes:.1f}분으로 짧음(최소 {MIN_MINUTES:g}분)"
    density = len(ss.truth_t) / (ss.hours * 3600)
    if density < MIN_TRUTH_PER_S:
        return None, f"정답 점이 초당 {density:.2f}개로 드묾(최소 {MIN_TRUTH_PER_S})"
    if ss.step_cum[-1] < MIN_STEPS:
        return None, f"걸음 {int(ss.step_cum[-1])}개로 적음(최소 {MIN_STEPS})"
    return ss, None


def select_sessions(root: Path) -> tuple[list[SimSession], list[dict]]:
    """root 아래 세션 폴더(이름순)를 고른다. '.'으로 시작하는 폴더(서버가 푸는 중인 임시 폴더)와 파일은 보지 않는다."""
    kept, skipped = [], []
    for d in sorted(p for p in Path(root).iterdir() if p.is_dir() and not p.name.startswith(".")):
        ss, reason = check_session(d)
        if ss is None:
            skipped.append({"session": d.name, "reason": reason})
        else:
            kept.append(ss)
    return kept, skipped


def table_q(table: dict) -> tuple[np.ndarray, Options]:
    """묶음의 표 하나를 run_episode가 쓰는 Q(고른 행동만 1)와 Options로 되돌린다. 이 시뮬레이터와 대기·예산·상태 수가
    다르면 같은 정책으로 잴 수 없어 ValueError."""
    variant = table["variant"]
    budgets = [math.inf if b is None else float(b) for b in table["budgetsM"]]
    expect_budgets = [math.inf] if variant == "none" else list(BUDGETS_M)
    if list(table["waitsS"]) != list(WAITS_S) or budgets != expect_budgets:
        raise ValueError("대기·걸음 예산이 시뮬레이터와 다릅니다")
    opts = options_from_tag("+".join(list(table.get("extra", [])) + (["retry"] if table.get("retry") else [])))
    actions = np.asarray(table["actions"], dtype=int)
    n_actions = len(actions_for(variant))
    if len(actions) != opts.n_states or actions.min() < 0 or actions.max() >= n_actions:
        raise ValueError(f"상태 {len(actions)}개·행동 범위가 맞지 않습니다(상태 {opts.n_states}, 행동 {n_actions})")
    q = np.zeros((opts.n_states, n_actions))
    q[np.arange(opts.n_states), actions] = 1.0
    return q, opts


def score(sessions: list[SimSession], q: np.ndarray, variant: str, lam: float, opts: Options) -> dict:
    """세션마다 재생해 걷기 P95의 중앙값과 시간당 측위의 평균(qlearn.summarize의 walk_p95_med·fph_mean)."""
    rows = [evaluate(with_os_grid(ss, opts.grid_s * 1000), q, variant, lam, opts=opts) for ss in sessions]
    return {"walkP95Median": round(float(np.nanmedian([r["walk_p95_m"] for r in rows])), 2),
            "fixesPerHour": round(float(np.mean([r["fixes_per_hour"] for r in rows])), 1)}


def decide(candidate: dict, current: dict | None, n_sessions: int) -> tuple[bool, str]:
    """바꿀지 정한다. 세션이 MIN_SESSIONS개 미만이면 거절, 지금 표가 없으면 통과, 있으면 두 지표가 모두
    (1 + TOLERANCE)배 이내여야 통과."""
    if n_sessions < MIN_SESSIONS:
        return False, f"학습에 쓸 세션이 {n_sessions}개라 모자람(최소 {MIN_SESSIONS}개)"
    if current is None:
        return True, "지금 표가 없어 새 표를 그대로 씀"
    limit = 1 + TOLERANCE
    worse = []
    if candidate["walkP95Median"] > current["walkP95Median"] * limit:
        worse.append(f"걷기 P95 중앙값 {current['walkP95Median']} → {candidate['walkP95Median']}m")
    if candidate["fixesPerHour"] > current["fixesPerHour"] * limit:
        worse.append(f"시간당 측위 {current['fixesPerHour']} → {candidate['fixesPerHour']}회")
    if worse:
        return False, f"지금 표보다 {TOLERANCE:.0%} 넘게 나빠짐: " + ", ".join(worse)
    return True, f"지금 표보다 {TOLERANCE:.0%} 넘게 나빠지지 않음"


def _current_score(path: Path, sessions: list[SimSession]) -> tuple[dict | None, str | None]:
    """지금 묶음의 기본 표 점수. 파일이 없으면 (None, None), 읽지 못하거나 견줄 수 없으면 (None, 이유)."""
    if not path.is_file():
        return None, None
    try:
        bundle = json.loads(path.read_text(encoding="utf-8"))
        table = bundle["tables"][bundle["default"]]
        q, opts = table_q(table)
    except (ValueError, KeyError, TypeError) as e:
        return None, f"지금 표와 견줄 수 없음({e})"
    return {"version": bundle.get("version"), **score(sessions, q, table["variant"], float(table["lam"]), opts)}, None


def run(sessions_dir: Path, current: Path, out: Path, report: Path, seeds: int = 5, epochs: int = 120) -> dict:
    started = time.monotonic()
    sessions, skipped = select_sessions(sessions_dir)
    rep: dict = {"version": None, "accepted": False, "reason": "", "sessions": [s.sid for s in sessions],
                 "skipped": skipped, "candidate": None, "current": None, "seeds": seeds, "epochs": epochs}
    if len(sessions) < MIN_SESSIONS:
        rep["accepted"], rep["reason"] = decide({}, None, len(sessions))
    else:
        entries = []
        for name, variant, lam, tag in SPECS:
            opts = options_from_tag(tag)
            q = train_ensemble(sessions, variant, lam, seeds, epochs=epochs, opts=opts)
            entries.append((name, variant, lam, q, opts))
        bundle = export_json(entries, out, default=DEFAULT_NAME, low=LOW_NAME)
        name, variant, lam, q, opts = entries[0]
        rep["version"] = bundle["version"]
        rep["candidate"] = score(sessions, q, variant, lam, opts)
        rep["current"], note = _current_score(current, sessions)
        if note:
            # 지금 표가 있는데 견줄 수 없으면(대기·예산 칸이 다르거나 파일이 깨짐) 안전장치를 건너뛰지 않고 거절한다.
            # 조건 없이 통과시키는 것은 지금 표 파일이 아예 없을 때뿐이다.
            rep["accepted"], rep["reason"] = False, f"{note}라 바꾸지 않음"
        else:
            rep["accepted"], rep["reason"] = decide(rep["candidate"], rep["current"], len(sessions))
    rep["seconds"] = round(time.monotonic() - started, 1)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(rep, ensure_ascii=False, allow_nan=False, indent=1), encoding="utf-8")
    return rep


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sessions", required=True, help="세션 폴더들이 있는 폴더(서버 qtable.sessions-dir)")
    ap.add_argument("--current", required=True, help="지금 내려주는 묶음(latest.json). 없어도 된다")
    ap.add_argument("--out", required=True, help="새 묶음을 쓸 곳")
    ap.add_argument("--report", required=True, help="보고서를 쓸 곳")
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--epochs", type=int, default=120)
    args = ap.parse_args(argv)
    if args.seeds < 1 or args.epochs < 1:
        ap.error("--seeds·--epochs는 1 이상이어야 합니다")
    rep = run(Path(args.sessions), Path(args.current), Path(args.out), Path(args.report), args.seeds, args.epochs)
    print(f"세션 {len(rep['sessions'])}개(빠짐 {len(rep['skipped'])}), 통과 {rep['accepted']}: {rep['reason']}"
          f" ({rep['seconds']}초)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
