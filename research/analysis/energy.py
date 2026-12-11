"""배터리 추정 모델(2026-11-21 설계): 실기기로 잰 몇 방식의 시간당 mAh로 계수를 맞춰, 재생만 한 방식의 시간당 mAh를 추정한다.

    시간당 mAh ≈ 기본 + 측위1회비용 × 시간당 단발 측위 요청 + 연속비용 × 연속 측위 켜짐 비율
                 + 걸음센서(os) + 활동인식 + 가속도(깨움 체제만)

특징값은 폰 회차(정책 실행 모드 세션)와 재생 결과에서 같은 파일(actions.csv·fixes.csv)로 같은 규칙으로 센다. 좌표는
읽지 않는다. 단발 측위의 GPS 켜짐 시간은 쓰지 않는다 — 재생(ttff 0)은 요청 뒤 다음 1초 행을 바로 돌려줘 폰의 실제
측위 대기(수 초~제한 시간 15초)를 재현하지 못한다. 요청 수는 정책의 결정이라 두 쪽이 같은 뜻이다.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .battery import measured_windows, read_battery
from .session import read_meta

# 걸음 정보를 쓰는 정책(앱 policy_choice.dart의 PolicySensorNeeds.stepPolicyIds와 같아야 한다). 폰은 이 정책만 걸음
# 감지기의 센서를 켠다 — os 감지기면 걸음 센서와 5초 깨움(수면 체제), 가속도 감지기면 가속도(깨움 체제).
STEP_POLICIES = frozenset({"time_speed_still", "still_suppress", "step_trigger", "step_budget"})
REQUEST_TIMEOUT_MS = 15_000     # RequestFix 기본 제한 시간(policy_action.dart)
FEATURES = ["requests_per_h", "continuous_share", "os_steps", "activity", "accel"]
FEATURE_COLS = ["hours", "requests", "requests_per_h", "continuous_share", "fixes_per_h", "req_duration_s",
                "os_steps", "activity", "accel"]


def sensor_flags(policy: str, detector: str | None, params: dict | None = None, q_tables: dict | None = None) -> dict:
    """정책이 폰에서 켜는 센서(앱 PolicySensorNeeds.of와 같은 규칙). 값은 0/1.
    q_table은 표의 보폭 변형이 none이 아니면 걸음을 쓴다(앱 _qTableUsesSteps, 2026-12-01).
    q_tables: meta.json policy.qTables(서버에서 받아 실은 표, 2026-12-11) — 앱처럼 상수 표보다 먼저 찾는다."""
    steps = policy in STEP_POLICIES or (policy == "q_table"
                                        and _q_table_uses_steps((params or {}).get("table"), q_tables))
    return {"os_steps": int(steps and detector == "os"), "accel": int(steps and detector not in (None, "os")),
            "activity": int(policy == "activity_gated")}


def _q_table_uses_steps(name, q_tables: dict | None = None) -> bool:
    """실어 온 서버 표 또는 q_tables.dart의 그 표 변형이 none이 아닌가. 모르는 표면 앱처럼 걸음을 켜지 않는다."""
    embedded = (q_tables or {}).get(name)
    if embedded is not None:
        return embedded.get("variant") != "none"
    from .phone_q_audit import load_table   # 순환 없음 — 늦게 읽어 energy만 쓰는 곳은 Dart 파일을 열지 않는다
    try:
        return load_table(str(name))["variant"] != "none"
    except (KeyError, OSError):
        return False


def _overlap(a: int, b: int, t0: int, t1: int) -> int:
    return max(0, min(b, t1) - max(a, t0))


def gps_usage(actions: pd.DataFrame, fixes: pd.DataFrame, t0_ms: int, t1_ms: int,
              timeout_ms: int = REQUEST_TIMEOUT_MS) -> dict:
    """[t0_ms, t1_ms) 동안의 측위 사용량. actions는 t_ms·action, fixes는 t_ms·kind 열이 있으면 된다.

    - requests: 그 구간에 낸 request_fix 수. 정책들은 응답을 기다리는 동안 다시 요청하지 않아 행 수가 곧 요청 수다
      (2026-11-21 확인: 재생 270개·폰 13개 모두 행 수 = summary.json fix_requests).
    - continuous_share: start_continuous ~ 다음 stop_continuous(없으면 구간 끝)가 구간과 겹친 시간 ÷ 구간 길이.
      켜진 채 다시 켜면 그대로 켜져 있다(재생기·실행기와 같다). 구간 앞에서 켠 것도 겹친 만큼 센다.
    - fixes_per_h: 그 구간 fixes.csv 행 수(단발 + 연속). 모델에는 넣지 않는 참고값이다.
    - req_duration_s: 요청부터 응답(다음 요청 전, 제한 시간 안의 첫 단발 측위 행)까지 평균 초. 응답이 없으면 제한
      시간으로 센다. 폰에서만 뜻이 있다(재생은 ttff 0이라 거의 1초).
    """
    span = t1_ms - t0_ms
    if span <= 0:
        raise ValueError(f"측위 사용량을 셀 구간이 비었습니다: {t0_ms}~{t1_ms}")
    a = actions.sort_values("t_ms", kind="stable")
    times = a["t_ms"].to_numpy(dtype="int64")
    names = a["action"].astype(str).to_numpy()
    on_ms, since = 0, None
    for t, name in zip(times, names):
        if name == "start_continuous" and since is None:
            since = int(t)
        elif name == "stop_continuous" and since is not None:
            on_ms += _overlap(since, int(t), t0_ms, t1_ms)
            since = None
    if since is not None:
        on_ms += _overlap(since, t1_ms, t0_ms, t1_ms)
    req = np.sort(times[(names == "request_fix") & (times >= t0_ms) & (times < t1_ms)])
    singles = np.sort(fixes.loc[fixes["kind"] == "single", "t_ms"].to_numpy(dtype="int64"))
    durations = []
    for k, r in enumerate(req):
        nxt = req[k + 1] if k + 1 < len(req) else None
        i = np.searchsorted(singles, r, side="left")
        ok = i < len(singles) and singles[i] <= r + timeout_ms and (nxt is None or singles[i] < nxt)
        durations.append((singles[i] - r) if ok else timeout_ms)
    f = fixes["t_ms"].to_numpy(dtype="int64")
    hours = span / 3_600_000
    return {"hours": hours, "requests": int(len(req)), "requests_per_h": len(req) / hours,
            "continuous_share": on_ms / span, "fixes_per_h": int(((f >= t0_ms) & (f < t1_ms)).sum()) / hours,
            "req_duration_s": float(np.mean(durations)) / 1000 if durations else None}


def _combine_usage(parts: list[dict]) -> dict:
    """중간 체류로 나뉜 이동 구간들의 gps_usage를 하나로 합친다(비율은 시간, 요청 대기는 요청 수로 가중)."""
    if len(parts) == 1:
        return parts[0]
    hours = sum(p["hours"] for p in parts)
    requests = sum(p["requests"] for p in parts)
    waits = sum(p["req_duration_s"] * p["requests"] for p in parts if p["requests"])
    return {"hours": hours, "requests": requests, "requests_per_h": requests / hours,
            "continuous_share": sum(p["continuous_share"] * p["hours"] for p in parts) / hours,
            "fixes_per_h": sum(p["fixes_per_h"] * p["hours"] for p in parts) / hours,
            "req_duration_s": waits / requests if requests else None}


def read_actions(run_dir: Path) -> pd.DataFrame | None:
    """actions.csv의 t_ms·action. 파일이 없거나 행이 없으면 None — 모든 정책은 시작할 때 할 일을 하나 이상 내므로
    빈 파일은 '할 일 없음'이 아니라 기록이 없는 것이다. 두 열 중 하나가 빠진 예전 파일도 기록이 없는 것으로 본다
    (usecols에 없는 열을 적으면 pandas가 오류를 내므로 있는 열만 읽고 확인한다)."""
    path = Path(run_dir) / "actions.csv"
    if not path.exists() or path.stat().st_size == 0:
        return None
    a = pd.read_csv(path, usecols=lambda c: c in ("t_ms", "action"), dtype={"action": str})
    if not {"t_ms", "action"} <= set(a.columns):
        return None
    a["t_ms"] = pd.to_numeric(a["t_ms"], errors="coerce")
    a = a.dropna(subset=["t_ms"]).astype({"t_ms": "int64"})
    return a if len(a) else None


def read_fix_kinds(run_dir: Path) -> pd.DataFrame:
    """fixes.csv의 t_ms·kind만 읽는다(좌표 열은 읽지 않는다). 파일이 없거나 두 열 중 하나가 빠진 예전 파일이면 빈 표."""
    path = Path(run_dir) / "fixes.csv"
    empty = pd.DataFrame({"t_ms": pd.Series(dtype="int64"), "kind": pd.Series(dtype=str)})
    if not path.exists() or path.stat().st_size == 0:
        return empty
    f = pd.read_csv(path, usecols=lambda c: c in ("t_ms", "kind"), dtype={"kind": str})
    if not {"t_ms", "kind"} <= set(f.columns):
        return empty
    f["t_ms"] = pd.to_numeric(f["t_ms"], errors="coerce")
    return f.dropna(subset=["t_ms"]).astype({"t_ms": "int64"})


def replay_features(out_dir: Path, summary: dict, policy: str, detector: str) -> dict | None:
    """재생 결과 폴더 하나의 특징값(세션 전체 [start_ms, end_ms]). actions.csv가 없으면 None."""
    actions = read_actions(out_dir)
    if actions is None:
        return None
    usage = gps_usage(actions, read_fix_kinds(out_dir), int(summary["start_ms"]), int(summary["end_ms"]))
    return {**usage, **sensor_flags(policy, detector, summary.get("policy_params"))}


def phone_features(session_dir: Path, until_ms: int | None = None, align_steps: bool = True,
                   gauge=None, stops_ms=()) -> dict | None:
    """폰 배터리 회차 하나의 특징값. battery_run이 시간당 mAh를 잰 바로 그 구간에서 센다. 잴 구간이나 actions.csv가
    없으면 None. wakes_per_h는 수면 체제 wakes.csv의 깬 횟수(참고값, 모델에는 넣지 않는다)."""
    session_dir = Path(session_dir)
    meta = read_meta(session_dir)
    windows = measured_windows(read_battery(session_dir), until_ms, align_steps, meta, gauge, stops_ms)
    actions = read_actions(session_dir)
    if windows is None or actions is None:
        return None
    policy = meta.get("policy") or {}
    fixes = read_fix_kinds(session_dir)
    row = {"window_start_ms": windows[0][0], "window_end_ms": windows[-1][1],
           **_combine_usage([gps_usage(actions, fixes, t0, t1) for t0, t1 in windows]),
           **sensor_flags(str(policy.get("policyId", "")), policy.get("detectorId"), policy.get("policyParams"),
                         policy.get("qTables"))}
    wakes = session_dir / "wakes.csv"
    row["wakes_per_h"] = None
    if wakes.exists() and wakes.stat().st_size > 0:
        w = pd.to_numeric(pd.read_csv(wakes, usecols=["t_ms"])["t_ms"], errors="coerce").dropna()
        row["wakes_per_h"] = sum(int(((w >= t0) & (w < t1)).sum()) for t0, t1 in windows) / row["hours"]
    return row
