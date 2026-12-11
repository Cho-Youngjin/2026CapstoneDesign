"""배터리 지표(설계 7-2, battery-experiment-guide): 정책 실행 세션의 시간당 mAh와 GPS 사용 시간."""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from .session import BATTERY_COLUMNS, read_csv, read_meta

RESTARTED = "restarted by system"
# 수면 체제에서 알람을 걸지 못해 깨움 체제처럼 돈 회차(2026-11-20 수면 체제 설계 6장). 비교에서 뺀다.
FALLBACK = "fallback awake"
# 기록 체제(meta.json의 cpu.mode). 깨움은 기록 내내 wakelock, 수면은 정확 알람으로 필요할 때만 깨운다.
AWAKE, SLEEP = "awake", "sleep"

# 도착(until) 뒤 이만큼은 걸어 들어가 자리를 잡는 시간으로 보고 체류 구간에서 뺀다.
STILL_SETTLE_MS = 120_000
# 체류 구간이 이보다 짧으면 전하량 계단(3.7mAh) 오차가 커서 재지 않는다.
STILL_MIN_MS = 600_000


def regime(meta: dict) -> str:
    """기록 체제(2026-11-20 수면 체제 설계 7장): meta.json의 cpu.mode. cpu가 없는 예전 세션은 깨움(awake)이다.
    cpu가 dict가 아닌 깨진 meta도 없을 때처럼 awake로 읽는다 — AttributeError는 run.py의 SESSION_ERRORS에 없어 배치 전체가 멈춘다."""
    cpu = meta.get("cpu")
    if not isinstance(cpu, dict):
        return AWAKE
    return str(cpu.get("mode") or AWAKE)


def exclusion_reason(meta: dict) -> str | None:
    """비교에서 뺄 회차의 이유. 시스템이 기록 서비스를 다시 띄운 회차는 정책이 처음부터 다시 돌고
    (battery-experiment-guide 5절), 수면 체제에서 알람을 걸지 못한 회차는 깨움 체제로 돌았다(fallback awake)."""
    for e in meta.get("errors") or []:
        message = str(e.get("message", ""))
        for reason in (RESTARTED, FALLBACK):
            if reason in message:
                return reason
    return None


def longest_unplugged(battery: pd.DataFrame) -> pd.DataFrame:
    """plugged = 0인 행이 가장 길게 이어진 묶음. 충전 중 행은 전하량이 늘어 계산에서 뺀다."""
    unplugged = (battery["plugged"].to_numpy() == 0)
    best, best_len, start = (0, 0), 0, None
    for k, flag in enumerate(list(unplugged) + [False]):
        if flag and start is None:
            start = k
        elif not flag and start is not None:
            if k - start > best_len:
                best, best_len = (start, k), k - start
            start = None
    return battery.iloc[best[0]:best[1]].reset_index(drop=True)


def charge_rate(battery: pd.DataFrame, align_steps: bool = True) -> dict:
    """시간당 mAh = 전하량 감소 ÷ 시간.

    이 기종은 전하량이 3.7mAh 계단으로 줄어든다. align_steps면 첫 계단이 바뀐 행 ~ 마지막 계단이 바뀐 행 사이로
    재 양자화 오차를 줄인다(device-check.md). 계단 변화가 두 번 미만이면 처음 ~ 끝 행으로 잰다.
    t0_ms·t1_ms는 실제로 잰 구간의 양 끝 행 시각이다 — 배터리 추정 모델(energy.py)이 같은 구간에서 측위 사용량을 센다.
    """
    out = {"rows": int(len(battery)), "hours": None, "mah_used": None, "mah_per_h": None, "aligned": False,
           "t0_ms": None, "t1_ms": None}
    if len(battery) < 2:
        return out
    t = battery["t_ms"].to_numpy(dtype="int64")
    c = battery["charge_uah"].to_numpy(dtype=float)
    i, j = 0, len(battery) - 1
    if align_steps:
        changed = np.flatnonzero(np.diff(c) != 0) + 1
        if len(changed) >= 2:
            i, j = int(changed[0]), int(changed[-1])
            out["aligned"] = True
    hours = (t[j] - t[i]) / 3_600_000
    if hours <= 0:
        return out
    out["hours"] = hours
    out["t0_ms"], out["t1_ms"] = int(t[i]), int(t[j])
    out["mah_used"] = (c[i] - c[j]) / 1000
    # 전하량이 오히려 늘었으면(충전 등) 소모율이 아니므로 음수 대신 None으로 둔다(요약에서 값 없는 회차로 빠진다).
    out["mah_per_h"] = out["mah_used"] / hours if out["mah_used"] >= 0 else None
    return out


def current_rate(battery: pd.DataFrame, unit: str = "uA") -> float | None:
    """전류 평균의 크기(mA) ≈ 시간당 mAh. 교차 확인용. 이 기종(SM-S911N)은 current_ua 열이 실제로 mA다."""
    if battery.empty:
        return None
    factor = {"uA": 1 / 1000, "mA": 1.0}[unit]
    current = pd.to_numeric(battery["current_ua"], errors="coerce").dropna()
    if current.empty:      # 전류를 못 재는 기종: 전류 지표만 비우고 전하량 지표는 그대로 낸다
        return None
    return float(np.abs(current.to_numpy(dtype=float)).mean() * factor)


_DURATION = re.compile(r"(\d+)(h|ms|m|s)")


def parse_duration_ms(text: str) -> int:
    """batterystats 시간 표기('1h 2m 3s 456ms')를 밀리초로."""
    scale = {"h": 3_600_000, "m": 60_000, "s": 1000, "ms": 1}
    return sum(int(n) * scale[u] for n, u in _DURATION.findall(text))


_GPS_LINE = re.compile(r"Sensor GPS:\s*((?:\d+(?:h|ms|m|s)\s*)+)")
_UID_LINE = re.compile(r"^\s*(?:Uid\s+)?(u\d+a\d+|\d+):\s*$")
_STATS_SECTION = re.compile(r"Statistics since")
_TOP_LEVEL_INDENT = 2      # uid·패키지 헤더 줄은 들여쓰기가 2칸 이하이고, 그 안의 'Sensor GPS' 같은 줄은 더 깊다


def gps_seconds_from_batterystats(text: str, package: str | None = None) -> dict:
    """dumpsys batterystats 출력에서 'Sensor GPS: … realtime' 줄의 시간을 더한다(최선 노력, 형식이 기종·버전마다 다르다).

    - gps_s_total: 모든 앱의 합
    - gps_s_app: package의 'Apk <package>:' 줄이 든 Uid 묶음의 합. 못 찾으면 None
      (패키지 이름이 그냥 들어 있는 줄이나 'com.x.app.debug' 같은 다른 패키지로는 앱 uid로 치지 않는다)
    - 'Statistics since …' 구간이 여럿이면 첫 구간만 쓴다(같은 센서 시간이 구간마다 겹쳐 두 번 더해지는 것을 막는다)
    """
    lines = text.splitlines()
    starts = [k for k, line in enumerate(lines) if _STATS_SECTION.search(line)]
    if len(starts) > 1:
        lines = lines[:starts[1]]
    apk_line = re.compile(rf"^\s*Apk\s+{re.escape(package)}:") if package else None
    total = 0
    per_uid: dict[str, int] = {}
    uid_packages: dict[str, set[str]] = {}
    uid = None
    for line in lines:
        m = _UID_LINE.match(line)
        if m:
            uid = m.group(1)
            continue
        # uid 정규식에 안 맞는 다른 최상위 헤더(다른 형식의 Uid 줄 등)를 만나면 앞 uid를 이어 쓰지 않는다.
        if line.strip() and len(line) - len(line.lstrip()) <= _TOP_LEVEL_INDENT:
            uid = None
        if uid is not None and apk_line and apk_line.match(line):
            uid_packages.setdefault(uid, set()).add(package)
        g = _GPS_LINE.search(line)
        if g:
            ms = parse_duration_ms(g.group(1))
            total += ms
            if uid is not None:
                per_uid[uid] = per_uid.get(uid, 0) + ms
    app = None
    if package:
        uids = [u for u, pk in uid_packages.items() if package in pk]
        if uids:
            app = sum(per_uid.get(u, 0) for u in uids) / 1000
    return {"gps_s_total": total / 1000 if total else None, "gps_s_app": app}


def method_label(policy_id: str, detector_id: str | None = None, params: dict | None = None,
                 q_table_version: str | None = None) -> str:
    """방식 이름. 재생 결과와 배터리 실험을 같은 이름으로 잇는다. 걸음 감지기는 걸음 정책일 때만 붙인다.
    서버에서 받은 표로 잰 회차(meta.json policy.qTableVersion, 2026-12-11)는 이름 끝에 @버전을 붙인다 — table=server라도
    묶음이 다르면 다른 정책이라 함께 평균하지 않는다."""
    label = policy_id
    if policy_id in {"time_speed_still", "still_suppress", "step_trigger", "step_budget", "q_table"} and detector_id:
        label += f"[{detector_id}]"
    if params:
        label += " " + " ".join(f"{k}={params[k]}" for k in sorted(params))
    if q_table_version:
        label += f" @{q_table_version}"
    return label


def read_battery(session_dir: Path) -> pd.DataFrame:
    """세션 폴더의 battery.csv. 순간 전류를 못 재는 기종은 current_ua가 비어 있다. 전하량 지표는 전류 없이도 구할 수
    있으니 전류 칸이 비었다고 행을 버리지 않는다(전류 지표는 current_rate가 빈 칸만 빼고 센다)."""
    return read_csv(Path(session_dir) / "battery.csv", BATTERY_COLUMNS,
                    ["t_ms", "charge_uah", "current_ua", "plugged"], required=["t_ms", "charge_uah", "plugged"])


def _ended_ms(meta: dict) -> int | None:
    ended = meta.get("endedAt")
    if not ended:
        return None
    return round(datetime.fromisoformat(str(ended).replace("Z", "+00:00")).timestamp() * 1000)


def measured_rate(seg: pd.DataFrame, meta: dict, align_steps: bool = True, gauge=None,
                  start_ms: int | None = None, end_ms: int | None = None) -> dict:
    """가장 긴 충전기 분리 구간의 시간당 mAh(charge_rate + source).

    수면 체제이고 gauge(GaugeLog)가 있으면 전하량 게이지의 갱신 시각으로 구간 전체를 잰다(gauge.py). start_ms·end_ms는
    분리 구간이 seg의 처음·끝에 닿아 있을 때 쓸 구간 끝이다(없으면 그 행의 시각). 덤프가 없거나 battery.csv보다 짧게만
    덮으면 계단 맞춤 값을 쓴다."""
    run = longest_unplugged(seg)
    rate = {**charge_rate(run, align_steps), "source": "battery_csv"}
    if gauge is None or regime(meta) != SLEEP or run.empty:
        return rate
    t, all_t = run["t_ms"].to_numpy(dtype="int64"), seg["t_ms"].to_numpy(dtype="int64")
    lo = start_ms if start_ms is not None and t[0] == all_t[0] else int(t[0])
    hi = end_ms if end_ms is not None and t[-1] == all_t[-1] else int(t[-1])
    g = gauge.rate(lo, hi)
    if g is None or (rate["hours"] is not None and g["hours"] < rate["hours"]):
        return rate
    return {**g, "source": "gauge"}


def _min_ms(*values: int | None) -> int | None:
    known = [v for v in values if v is not None]
    return min(known) if known else None


def _between(battery: pd.DataFrame, lo: int | None, hi: int | None) -> pd.DataFrame:
    t = battery["t_ms"]
    keep = (t >= lo if lo is not None else True) & (t <= hi if hi is not None else True)
    return battery[keep].reset_index(drop=True) if lo is not None or hi is not None else battery


def _combine(rates: list[dict]) -> dict:
    """구간들을 이어 붙인 시간당 mAh. 한 구간이라도 잴 수 없으면 값을 내지 않는다(나머지만 조용히 재지 않는다)."""
    if len(rates) == 1:
        return rates[0]
    sources = {r["source"] for r in rates}
    out = {"hours": None, "mah_used": None, "mah_per_h": None, "aligned": all(r["aligned"] for r in rates),
           "source": sources.pop() if len(sources) == 1 else "mixed"}
    if any(r["mah_per_h"] is None for r in rates):
        return out
    out["hours"] = sum(r["hours"] for r in rates)
    out["mah_used"] = sum(r["mah_used"] for r in rates)
    out["mah_per_h"] = out["mah_used"] / out["hours"]
    return out


def moving_rates(battery: pd.DataFrame, meta: dict, until_ms: int | None = None, align_steps: bool = True,
                 gauge=None, stops_ms=()) -> list[dict]:
    """출발 ~ 목적지 도착(until, 없으면 기록 종료)에서 중간 체류(stops)를 뺀 구간마다의 measured_rate."""
    ends = [*(s for s, _ in stops_ms), until_ms]
    starts = [None, *(e for _, e in stops_ms)]
    ended = _ended_ms(meta)
    return [measured_rate(_between(battery, lo, hi), meta, align_steps, gauge, start_ms=lo, end_ms=_min_ms(hi, ended))
            for lo, hi in zip(starts, ends)]


def measured_windows(battery: pd.DataFrame, until_ms: int | None = None, align_steps: bool = True,
                     meta: dict | None = None, gauge=None, stops_ms=()) -> list[tuple[int, int]] | None:
    """battery_run이 시간당 mAh를 잰 구간들 [(t0_ms, t1_ms)] — until·중간 체류 자르기·가장 긴 충전기 분리 구간·계단
    맞춤을 같은 순서로 한다. 한 구간이라도 잴 수 없으면(행 2개 미만, 시간 0) None."""
    rates = moving_rates(battery, meta or {}, until_ms, align_steps, gauge, stops_ms)
    if any(r["t0_ms"] is None for r in rates):
        return None
    return [(r["t0_ms"], r["t1_ms"]) for r in rates]


def battery_run(session_dir: Path, current_units: dict | None = None, align_steps: bool = True,
                package: str = "com.travelfootsteps.app", until_ms: int | None = None,
                still_until_ms: int | None = None, gauge=None, stops_ms=()) -> dict:
    """배터리 실험 한 회(정책 실행 세션 폴더 하나).

    until_ms가 있으면 그 뒤 battery.csv 행을 버린다 — 도착한 뒤 [기록 종료]를 늦게 눌러 이동하지 않은 시간이 섞인 회차를
    이동 구간만으로 잰다(sessions.yaml의 until). summary.json의 GPS 켜짐 추정은 세션 전체 값이라 이때는 비운다.
    도착 뒤 2분부터 끝까지가 10분 이상이면 그 구간을 체류 소모(still_mah_per_h)로 따로 잰다 — 여행의 하루는 이동과
    머묾이 섞여 있어, 방식마다 머무는 동안 얼마나 쓰는지가 하루 소모를 크게 바꾼다. 체류 뒤 다시 움직였으면
    still_until_ms(sessions.yaml의 still_until)에서 체류 구간을 끝낸다.
    stops_ms(sessions.yaml의 stops)는 이동 중간의 체류 구간이다. 이동 소모에서 빼고(출발 ~ 목적지 도착, 중간 체류 제외)
    도착 뒤 체류와 함께 체류 소모로 잰다. 이때도 GPS 켜짐 추정은 비운다.
    """
    session_dir = Path(session_dir)
    meta = read_meta(session_dir)
    policy = meta.get("policy") or {}
    battery = read_battery(session_dir)
    full = battery
    if until_ms is not None:
        battery = battery[battery["t_ms"] <= until_ms].reset_index(drop=True)
    run = longest_unplugged(battery)
    ended_ms = _ended_ms(meta)
    device = meta.get("deviceModel", "")
    unit = (current_units or {}).get(device, "uA")
    row = {"session": meta.get("sessionId", session_dir.name), "device": device,
           "method": method_label(policy.get("policyId", meta.get("mode", "?")), policy.get("detectorId"),
                                  policy.get("policyParams"), policy.get("qTableVersion")),
           "regime": regime(meta), "excluded": exclusion_reason(meta), "until_ms": until_ms}
    rate = _combine(moving_rates(battery, meta, until_ms, align_steps, gauge, stops_ms))
    # 수면 체제의 current_ua는 CPU가 깨어 있는 순간에만 읽혀 실제보다 크게 나온다(설계 2026-11-20 7장). 평균을 내지 않는다.
    current = current_rate(run, unit) if row["regime"] == AWAKE else None
    row.update({"hours": rate["hours"], "mah_used": rate["mah_used"], "mah_per_h": rate["mah_per_h"],
                "aligned": rate["aligned"], "mah_source": rate["source"], "current_ma": current})
    row.update({"still_hours": None, "still_mah_per_h": None})
    stays = list(stops_ms) + ([(until_ms, still_until_ms)] if until_ms is not None else [])
    srates = []
    for arrive, leave in stays:
        start = arrive + STILL_SETTLE_MS
        seg = _between(full, start, leave)
        still = longest_unplugged(seg)
        if len(still) >= 2 and int(still["t_ms"].iloc[-1]) - int(still["t_ms"].iloc[0]) >= STILL_MIN_MS:
            srates.append(measured_rate(seg, meta, align_steps, gauge, start_ms=start, end_ms=_min_ms(leave, ended_ms)))
    if srates:
        srate = _combine(srates)
        row.update({"still_hours": srate["hours"], "still_mah_per_h": srate["mah_per_h"]})
    stats = session_dir / "batterystats.txt"
    if stats.exists():
        row.update(gps_seconds_from_batterystats(stats.read_text(encoding="utf-8", errors="replace"), package))
    else:
        row.update({"gps_s_total": None, "gps_s_app": None})
    summary = session_dir / "summary.json"
    if summary.exists() and until_ms is None and not stops_ms:
        row["gps_on_s_est"] = json.loads(summary.read_text(encoding="utf-8")).get("gps_on_s")
    else:
        row["gps_on_s_est"] = None
    return row


def _mean_ci(values: np.ndarray, reps: int = 2000, seed: int = 0) -> tuple[float | None, float | None]:
    """회차 평균의 부트스트랩 95% 구간(시드 고정). 회차가 2개 미만이면 없다."""
    if len(values) < 2:
        return (None, None)
    rng = np.random.default_rng(seed)
    means = [values[rng.integers(0, len(values), len(values))].mean() for _ in range(reps)]
    return (float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5)))


def battery_summary(runs: pd.DataFrame, baseline: str | None = None, day: dict | None = None) -> pd.DataFrame:
    """방식·체제마다 평균 ± 표준편차(표본, ddof=1)와 부트스트랩 95% 구간. 제외된 회차와 값이 없는 회차는 빼고 센다.

    깨움(awake)·수면(sleep) 체제는 고정 소모가 달라 한 평균에 섞지 않는다(2026-11-20 수면 체제 설계 7장). regime 열이
    없는 표(예전 결과)는 모두 깨움으로 본다.
    n_aligned는 n회차 중 전하량 계단에 맞춰 잰(aligned) 회차 수, n_gauge는 게이지 갱신 시각으로 잰 수면 회차 수다(gauge.py).
    둘의 합이 n보다 작으면 일부는 처음~끝 행으로 쟀다는 뜻이다.
    baseline(GPS를 거의 안 쓰는 기준 방식, 예: hourly)이 있으면 net_mah_per_h = 평균 − 같은 체제의 기준 평균(앱 고정
    소모를 뺀 위치 수집 몫)을 낸다. day = {moving_h, still_h}가 있으면 이동·체류 소모로 하루 예상 소모(day_mah)를 낸다.
    """
    cols = ["method", "regime", "n", "n_aligned", "n_gauge", "mah_per_h_mean", "mah_per_h_std", "mah_per_h_lo", "mah_per_h_hi",
            "net_mah_per_h", "still_n", "still_mah_per_h_mean", "day_mah", "current_ma_mean", "gps_s_app_mean"]
    if runs.empty:
        return pd.DataFrame(columns=cols)
    ok = runs[runs["excluded"].isna() & runs["mah_per_h"].notna()].copy()
    ok["regime"] = ok["regime"].fillna(AWAKE) if "regime" in ok else AWAKE
    base_means = {}
    if baseline:
        for reg, g in ok[ok["method"] == baseline].groupby("regime"):
            base_means[reg] = float(g["mah_per_h"].mean())
    rows = []
    for (method, reg), g in ok.groupby(["method", "regime"], sort=True):
        v = g["mah_per_h"].to_numpy(float)
        lo, hi = _mean_ci(v)
        still = pd.to_numeric(g["still_mah_per_h"], errors="coerce").dropna() if "still_mah_per_h" in g \
            else pd.Series(dtype=float)
        still_mean = float(still.mean()) if len(still) else None
        day_mah = None
        if day and still_mean is not None:
            day_mah = float(v.mean() * float(day.get("moving_h", 0)) + still_mean * float(day.get("still_h", 0)))
        base_mean = base_means.get(reg)
        rows.append({"method": method, "regime": reg, "n": len(g),
                     "n_aligned": int(g["aligned"].fillna(False).astype(bool).sum()) if "aligned" in g else 0,
                     "n_gauge": int((g["mah_source"] == "gauge").sum()) if "mah_source" in g else 0,
                     "mah_per_h_mean": float(v.mean()),
                     "mah_per_h_std": g["mah_per_h"].std(ddof=1) if len(g) > 1 else None,
                     "mah_per_h_lo": lo, "mah_per_h_hi": hi,
                     "net_mah_per_h": float(v.mean()) - base_mean if base_mean is not None else None,
                     "still_n": int(len(still)), "still_mah_per_h_mean": still_mean, "day_mah": day_mah,
                     "current_ma_mean": g["current_ma"].mean(),
                     "gps_s_app_mean": g["gps_s_app"].mean() if g["gps_s_app"].notna().any() else None})
    return pd.DataFrame(rows, columns=cols)
