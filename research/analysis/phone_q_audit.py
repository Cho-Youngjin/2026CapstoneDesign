"""폰에서 돈 Q 회차가 표대로 움직였는지 점검한다(2026-12-03).

폰 정책 회차에는 걸음 하나하나의 시각이 없고(깨울 때마다 묶음 수만 wakes.csv에 남는다) 그래서 Dart 재생으로 측위 시각을
그대로 다시 만들 수 없다. 대신 기록에서 정책이 본 사건을 되살려 점검한다.

- 응답 시각: 요청 뒤 첫 행동(actions.csv)의 시각. 응답을 기다리는 동안 정책은 아무 행동도 내지 않으므로(_awaiting) 정확하다.
- 고른 대기: 응답 때 건 wake_at의 (예약 시각 − 행동 시각)을 표의 대기 목록에 맞춘다.
- 상태: QTablePolicy._features와 같은 규칙. 걸음 누적은 wakes.csv 묶음을 (깨운 시각 − 가장 오래된 걸음 지연)~깨운 시각에
  고르게 펴서 근사한다 → 60초 걸음 수 경계 근처에서는 칸이 하나 어긋날 수 있다.
- 요청 이유: 정책 깨우기(wakeups.csv 태그와 같은 시각)면 대기, 아니면 걸음(실패 중이면 retry 안전장치, 아니면 걸음 예산).
- 이동 상태 이름: fixes.csv state와 되살린 이름을 견준다(상태 되살리기가 맞는지 보는 곁 점검).

좌표는 출력하지 않는다. 사용(research/에서): python -m analysis.phone_q_audit data/sessions/20261202-101548-policy
"""
from __future__ import annotations

import argparse
import functools
import json
import math
import re
import sys
from bisect import bisect_right
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT.parent / "packages/footstep_core/lib/src/policies/q_tables.dart"
STRIDE_M = 0.75
CADENCE_EDGES, SPEED_EDGES, ACC_EDGES, SINCE_EDGES = [1, 21, 81], [0.5, 3, 8], [10, 25], [60, 300, 900]


@functools.lru_cache(maxsize=None)
def load_table(name: str, path: Path = TABLES) -> dict:
    """q_tables.dart에서 표 하나(변형·대기·예산·행동·특징·retry)를 읽는다."""
    text = path.read_text(encoding="utf-8")
    m = re.search(r"'" + re.escape(name) + r"': QTable\((.*?)\n  \),", text, re.S)
    if not m:
        raise KeyError(f"q_tables.dart에 표 {name}가 없습니다")
    body = m.group(1)

    def lst(key):
        return re.search(key + r": \[(.*?)\]", body, re.S).group(1)
    waits = [int(x) for x in lst("waitsS").split(",")]
    budgets = [math.inf if "infinity" in x else float(x) for x in lst("budgetsM").split(",")]
    actions = [int(x) for x in lst("actions").split(",") if x.strip()]
    extra = re.findall(r"'(\w+)'", lst("extra")) if "extra:" in body else []
    variant = re.search(r"variant: '(\w+)'", body).group(1)
    return {"variant": variant, "waits": waits, "budgets": budgets, "actions": actions, "extra": extra,
            "retry": "retry: true" in body}


def resolve_table(name: str, policy: dict) -> dict:
    """meta.json policy에 실려 온 서버 표(qTables, 2026-12-11)를 먼저 찾고, 없으면 q_tables.dart에서 읽는다.
    서버 표 JSON(QTable.toJson)을 load_table과 같은 모양으로 바꾼다 — 예산 null은 무한대다."""
    embedded = (policy.get("qTables") or {}).get(name)
    if embedded is None:
        return load_table(name)
    return {"variant": embedded["variant"], "waits": [int(w) for w in embedded["waitsS"]],
            "budgets": [math.inf if b is None else float(b) for b in embedded["budgetsM"]],
            "actions": [int(a) for a in embedded["actions"]], "extra": list(embedded.get("extra") or []),
            "retry": bool(embedded.get("retry", False))}


def bucket(v: float, edges) -> int:
    return sum(1 for e in edges if e <= v)


def hav(a, b, c, d) -> float:
    r = 6371000.0
    p1, p2 = math.radians(a), math.radians(c)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(d - b) / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


class StepCurve:
    """wakes.csv 묶음으로 근사한 누적 걸음. known_at(t)까지 전달된 걸음만 본다(정책이 그 시각에 알던 것).

    wakes.csv의 steps는 걸음 센서 이벤트 수(누적값 이벤트 + 감지 이벤트)라 실제 걸음보다 많다(12/2 Q 회차 3,501 대 2,140).
    그래서 두 성공 측위 사이 묶음들을 fixes.csv steps_since_prev(앱이 센 그 사이 걸음)에 맞게 비례로 줄인다."""

    def __init__(self, wakes: pd.DataFrame, fixes: pd.DataFrame | None = None):
        raw = wakes[wakes.steps.fillna(0) > 0][["t_ms", "steps", "oldest_step_lag_ms"]].copy()
        raw["n"] = raw.steps.astype(float)
        if fixes is not None and len(fixes):
            edges = list(fixes.t_ms)
            raw["k"] = [bisect_right(edges, t - 1) for t in raw.t_ms]   # k번째 측위 '까지'의 걸음(그 측위 응답 시각 포함)
            want = list(fixes.steps_since_prev.fillna(0)) + [None]
            sums = raw.groupby("k").n.sum()
            ratios = [want[k] / sums[k] for k in sums.index if want[k] is not None and sums[k] > 0]
            default = float(np.median(ratios)) if ratios else 1.0
            raw["n"] = [n * (want[k] / sums[k] if want[k] is not None and sums[k] > 0 else default)
                        for n, k in zip(raw.n, raw.k)]
        times, totals, delivered = [], [], []
        acc = 0.0
        total = 0
        for r in raw.itertuples():
            lag = float(r.oldest_step_lag_ms) if pd.notna(r.oldest_step_lag_ms) else 0.0
            start = acc
            acc += r.n
            n = int(round(acc)) - int(round(start))
            for k in range(n):
                total += 1
                times.append(r.t_ms - lag + lag * (k + 1) / n)
                totals.append(total)
                delivered.append(r.t_ms)
        self.t = np.array(times)
        self.total = np.array(totals)
        self.delivered = np.array(delivered)

    def total_at(self, t: float, known_at: float) -> int:
        ok = (self.t <= t) & (self.delivered <= known_at)
        return int(self.total[ok].max()) if ok.any() else 0

    def known_total(self, known_at: float) -> int:
        ok = self.delivered <= known_at
        return int(self.total[ok].max()) if ok.any() else 0


def audit(session_dir: Path) -> tuple[pd.DataFrame, dict]:
    meta = json.loads((session_dir / "meta.json").read_text(encoding="utf-8"))
    params = meta["policy"]["policyParams"]
    table = resolve_table(params["table"], meta["policy"])
    # 배터리 20% 미만이면 폰은 table_low를 쓴다(QTablePolicy.lowBatteryPct). battery.csv의 마지막 잔량으로 판단한다.
    low = resolve_table(params["table_low"], meta["policy"]) if params.get("table_low") else None
    bat = pd.read_csv(session_dir / "battery.csv") if (session_dir / "battery.csv").exists() else pd.DataFrame()
    bat_t = bat.t_ms.to_numpy() if len(bat) else np.zeros(0)
    bat_pct = bat.level_pct.to_numpy() if len(bat) else np.zeros(0)

    def active_table(t_ms: float) -> tuple[dict, bool]:
        i = int(np.searchsorted(bat_t, t_ms, side="right")) - 1
        is_low = low is not None and i >= 0 and bat_pct[i] < 20
        return (low if is_low else table), is_low

    acts = pd.read_csv(session_dir / "actions.csv")
    fixes = pd.read_csv(session_dir / "fixes.csv")
    wakes = pd.read_csv(session_dir / "wakes.csv")
    wakeups = pd.read_csv(session_dir / "wakeups.csv")
    steps = StepCurve(wakes, fixes)
    fix_by_t = {int(r.t_ms): r for r in fixes.itertuples()}
    wake_times = set(int(t) for t in wakeups.t_ms)
    nb = len(table["budgets"])

    rows = []
    prev_fix = last_fix = None
    tot_prev = tot_last = 0
    failures = 0
    a = acts.reset_index(drop=True)
    for i, r in a.iterrows():
        if r.action != "request_fix":
            continue
        req_t = int(r.t_ms)
        if failures > 0 and req_t not in wake_times and i > 0:
            reason = "retry"
        elif i == 0:
            reason = "start"
        elif any(abs(req_t - w) <= 2 for w in wake_times):
            reason = "timer"
        else:
            reason = "steps"
        nxt = a.iloc[i + 1] if i + 1 < len(a) else None
        if nxt is None:
            break
        res_t = int(nxt.t_ms)
        # fixes.csv 시각과 다음 행동 시각은 1~2ms 어긋날 수 있다(같은 응답 처리 안에서 시계를 따로 읽는다)
        fx = next((fix_by_t[t] for t in range(res_t - 20, res_t + 21) if t in fix_by_t), None)
        if fx is not None:
            prev_fix, tot_prev = last_fix, tot_last
            last_fix, tot_last = fx, steps.total_at(res_t, res_t)
            failures = 0
        else:
            failures += 1
        cadence = steps.total_at(res_t, res_t) - steps.total_at(res_t - 60000, res_t)
        speed = 0.0
        if prev_fix is not None and last_fix is not None:
            dt = max((last_fix.t_ms - prev_fix.t_ms) / 1000, 1.0)
            dist = hav(prev_fix.lat, prev_fix.lng, last_fix.lat, last_fix.lng)
            speed = max(dist - (tot_last - tot_prev) * STRIDE_M, 0.0) / dt
        acc = last_fix.accuracy_m if last_fix is not None else 99.0
        label = "vehicle" if speed >= 3 else "walking" if cadence >= 21 else "still"
        s = ((bucket(cadence, CADENCE_EDGES) * 4 + bucket(speed, SPEED_EDGES)) * 3 + bucket(acc, ACC_EDGES)) * 3 \
            + min(failures, 2)
        if "since" in table["extra"]:
            since = 1e9 if last_fix is None else (res_t - last_fix.t_ms) / 1000
            s = s * 4 + bucket(since, SINCE_EDGES)
        tab, is_low = active_table(res_t)
        act = tab["actions"][s]
        pred_wait = tab["waits"][act // nb]
        pred_budget = tab["budgets"][act % nb]
        obs_wait = None
        if nxt.action == "wake_at":
            target = int(re.search(r"t_ms=(\d+)", str(nxt.args)).group(1))
            d = (target - res_t) / 1000
            near = min(table["waits"], key=lambda w: abs(w - d))
            obs_wait = near if abs(near - d) < 0.5 else None    # 대기 목록에 없으면 걸음 예산 즉시(마지막 측위 + 5초)
        rows.append({"req_t": req_t, "result_t": res_t, "ok": fx is not None, "reason": reason,
                     "failures": failures, "low_table": is_low, "cadence60": cadence, "speed": round(speed, 2), "state": s,
                     "pred_wait_s": pred_wait, "pred_budget_m": pred_budget, "obs_wait_s": obs_wait,
                     "match": obs_wait == pred_wait if obs_wait is not None else None,
                     "label": label, "phone_label": getattr(fx, "state", None) if fx is not None else None})
    df = pd.DataFrame(rows)
    judged = df[df.match.notna()]
    lab = df[df.phone_label.notna() & (df.phone_label != "unknown")]
    summary = {
        "requests": int((acts.action == "request_fix").sum()), "results": len(df), "failures": int((~df.ok).sum()),
        "reasons": df.reason.value_counts().to_dict(),
        "wait_judged": len(judged), "wait_match": int(judged.match.sum()),
        "label_judged": len(lab), "label_match": int((lab.label == lab.phone_label).sum()),
        "retry_after_failure": int((df.reason == "retry").sum()),
    }
    return df, summary


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("session")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    df, summary = audit(Path(a.session))
    if a.out:
        df.drop(columns=[]).to_csv(a.out, index=False)
    print(json.dumps(summary, ensure_ascii=False))
    mism = df[df.match == False]  # noqa: E712
    if len(mism):
        print("대기 불일치(시각 순):")
        print(mism[["result_t", "ok", "failures", "cadence60", "speed", "pred_wait_s", "obs_wait_s"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
