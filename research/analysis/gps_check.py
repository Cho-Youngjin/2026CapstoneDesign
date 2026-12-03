"""배터리 회차 검증: 기록하는 동안 시스템 GPS가 실제로 얼마나 켜져 있었나, CPU가 얼마나 깨어 있었나(batterystats 기록으로).

앱이 세는 GPS 켜짐(summary.json의 gps_on_s)은 앱이 요청한 시간이다. 다른 요청(앱이 앞서 열고 해제하지 못한 위치 요청 등)이
GPS를 켜 두면 앱 숫자로는 보이지 않는다. 2026-11-19에 정책 실행 회차 내내 GPS가 켜져 있던 것을 이 방법으로 찾았다
(packages/geolocator_android/PATCHED.md). 회차를 비교에 쓰기 전에 한 번씩 돌린다.

CPU 가동(running)은 수면 체제(2026-11-20 설계)가 CPU를 재웠다는 1차 증거다. 깨움 체제 회차는 기록 내내 wakelock을 잡아
거의 100%이고, 수면 체제 회차는 무기록과 비슷해야 한다. +running 횟수는 CPU가 깬 횟수(알람 등)다.

    adb shell dumpsys batterystats > data/batterystats-YYYYMMDD-HHMM.txt     # 그날 저녁, 다음 완충 전에
    .venv/Scripts/python -m analysis.gps_check data/batterystats-YYYYMMDD-HHMM.txt      # research/에서 돌린다

세션이 아닌 구간(무기록·Doze 강제 등)은 --window로 그 구간만 본다(폰 현지 시각, 연도는 --year):

    .venv/Scripts/python -m analysis.gps_check data/batterystats-YYYYMMDD-HHMM.txt --window "11-21 10:00" "11-21 11:00"

삼성 폰은 100% 충전 뒤 충전기를 뽑을 때 기록을 지우므로 그날 회차는 그날(다음 완충 전) 덤프에만 남는다.
기록 시각은 폰의 현지 시각이고 연도가 없다. 세션 시각(UTC)을 --utc-offset(기본 +9시간) 만큼 옮겨 맞춘다.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .battery import regime
from .config import load_sessions

_LINE = re.compile(r"^\s+(\d\d-\d\d \d\d:\d\d:\d\d\.\d{3}) \d+ (.*)$")
TOGGLES = ("gps", "screen", "running")


def parse_history(lines, year: int) -> list[tuple[datetime, str, bool | None]]:
    """'Battery History'의 +gps/-gps·+screen/-screen·+running/-running 바뀜을 (현지 시각, 이름, 켜짐)으로 돌려준다.

    기록이 어디까지 덮는지 알 수 있게 첫 줄과 마지막 줄 시각을 ("", None) 항목으로 앞뒤에 넣는다."""
    events, inside, first, last = [], False, None, None
    for line in lines:
        if line.lstrip("\ufeff").startswith("Battery History"):
            inside = True
            continue
        if not inside:
            continue
        if line.startswith(("Per-PID", "Daily stats")):
            break
        m = _LINE.match(line)
        if not m:
            continue
        t = datetime.strptime(f"{year}-{m.group(1)}", "%Y-%m-%d %H:%M:%S.%f")
        first = first or t
        last = t
        for tok in m.group(2).split():
            if tok[:1] in "+-" and tok[1:] in TOGGLES:
                events.append((t, tok[1:], tok[0] == "+"))
    if first is None:
        return []
    return [(first, "", None), *events, (last, "", None)]


def _covers(events, start: datetime, end: datetime) -> bool:
    return bool(events) and events[0][0] <= start and events[-1][0] >= end


def on_seconds(events, key: str, start: datetime, end: datetime) -> float | None:
    """[start, end) 동안 key가 켜져 있던 초. 기록이 구간을 다 덮지 못하면(덤프 전후) 알 수 없어 None."""
    own = [(t, on) for t, k, on in events if k == key]
    if not _covers(events, start, end):
        return None
    state = False
    for t, on in own:
        if t <= start:
            state = on
    total, last = 0.0, start
    for t, on in own:
        if t <= start or t >= end:
            continue
        if state:
            total += (t - last).total_seconds()
        state, last = on, t
    if state:
        total += (end - last).total_seconds()
    return total


def count_on(events, key: str, start: datetime, end: datetime) -> int | None:
    """[start, end) 동안 key가 켜진(+) 횟수 — running이면 CPU가 깬 횟수다. 기록이 구간을 다 덮지 못하면 None."""
    if not _covers(events, start, end):
        return None
    return sum(1 for t, k, on in events if k == key and on and start <= t < end)


def check_run(session_dir: Path, events, until_ms: int | None, utc_offset_h: float) -> dict:
    meta = json.loads((session_dir / "meta.json").read_text(encoding="utf-8"))
    shift = timedelta(hours=utc_offset_h)

    def local(iso: str) -> datetime:
        return (datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(timezone.utc) + shift).replace(tzinfo=None)

    start = local(meta["startedAt"])
    end = local(meta["endedAt"]) if meta.get("endedAt") else None
    if until_ms is not None:
        cut = (datetime.fromtimestamp(until_ms / 1000, timezone.utc) + shift).replace(tzinfo=None)
        end = cut if end is None else min(end, cut)
    row = {"session": session_dir.name, "policy": (meta.get("policy") or {}).get("policyId"), "regime": regime(meta),
           "start": start, "end": end, "sys_gps_s": None, "sys_gps_share": None, "screen_s": None,
           "running_s": None, "running_share": None, "running_ups": None, "app_gps_s": None}
    if end is None or end <= start:
        return row
    span = (end - start).total_seconds()
    gps = on_seconds(events, "gps", start, end)
    running = on_seconds(events, "running", start, end)
    row.update(sys_gps_s=gps, sys_gps_share=None if gps is None else gps / span,
               screen_s=on_seconds(events, "screen", start, end),
               running_s=running, running_share=None if running is None else running / span,
               running_ups=count_on(events, "running", start, end))
    summary = session_dir / "summary.json"
    if summary.exists() and until_ms is None:
        row["app_gps_s"] = json.loads(summary.read_text(encoding="utf-8")).get("gps_on_s")
    return row


def check_window(events, start: datetime, end: datetime) -> dict | None:
    """세션이 아닌 구간(무기록·Doze 강제 등) [start, end)의 시스템 GPS·화면·CPU 가동. 폰 현지 시각이다.

    세션(meta.json)이 없어도 돌리려고 check_run과 같은 on_seconds·count_on으로 구간만 잰다. 덤프가 구간을 다 덮지
    못하면 알 수 없어 None이다(0%로 보이면 안 된다)."""
    if end <= start or not _covers(events, start, end):
        return None
    span = (end - start).total_seconds()
    gps = on_seconds(events, "gps", start, end)
    running = on_seconds(events, "running", start, end)
    ups = count_on(events, "running", start, end)
    return {"start": start, "end": end, "sys_gps_s": gps, "sys_gps_share": gps / span,
            "screen_s": on_seconds(events, "screen", start, end),
            "running_s": running, "running_share": running / span,
            "running_ups": ups, "running_ups_per_h": ups / (span / 3600)}


def _local_time(text: str, year: int) -> datetime:
    """--window 값 "MM-DD HH:MM"(폰 현지 시각, 연도는 --year)."""
    return datetime.strptime(f"{year}-{text}", "%Y-%m-%d %H:%M")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m analysis.gps_check", description=__doc__.splitlines()[0])
    ap.add_argument("dump", help="adb shell dumpsys batterystats 출력 파일")
    ap.add_argument("--sessions", default="sessions.yaml")
    ap.add_argument("--data-dir", default="data/sessions")
    ap.add_argument("--year", type=int, default=datetime.now().year)
    ap.add_argument("--utc-offset", type=float, default=9.0, help="폰 현지 시각과 UTC의 차이(시간)")
    ap.add_argument("--window", nargs=2, metavar=("START", "END"),
                    help='세션 대신 이 구간만 본다. 폰 현지 시각 "MM-DD HH:MM" 둘(무기록·Doze 강제처럼 세션이 없는 구간용)')
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    lines = Path(args.dump).read_text(encoding="utf-8-sig", errors="replace").splitlines()
    events = parse_history(lines, args.year)
    if not events:
        print("Battery History에서 GPS·화면·CPU 기록을 찾지 못했습니다.")
        return 1
    print(f"기록 범위: {events[0][0]:%m-%d %H:%M} ~ {events[-1][0]:%m-%d %H:%M}")
    if args.window:
        try:
            start, end = (_local_time(x, args.year) for x in args.window)
        except ValueError:
            ap.error('--window는 "MM-DD HH:MM" 형식의 시각 둘이어야 합니다(예: --window "11-21 10:00" "11-21 11:00")')
        w = check_window(events, start, end)
        label = f"구간 {start:%m-%d %H:%M} ~ {end:%m-%d %H:%M}"
        if w is None:
            print(f"{label}: 알 수 없음(끝이 시작보다 늦지 않거나 덤프의 기록이 이 구간을 다 덮지 않음)")
            return 1
        print(f"{label}: 시스템 GPS {w['sys_gps_share']:.0%} ({w['sys_gps_s']:.0f}초), 화면 {w['screen_s']:.0f}초, "
              f"CPU 가동 {w['running_share']:.0%} (+running {w['running_ups']}회, 시간당 {w['running_ups_per_h']:.0f}회)")
        return 0
    for s in load_sessions(Path(args.sessions)):
        if s["use"] != "battery":
            continue
        sdir = Path(args.data_dir) / s["id"]
        if not (sdir / "meta.json").exists():
            continue
        r = check_run(sdir, events, s.get("until_ms"), args.utc_offset)
        if r["sys_gps_share"] is None:
            continue
        app = "" if r["app_gps_s"] is None else f", 앱이 센 GPS {r['app_gps_s']:.0f}초"
        cpu = ""
        if r["running_share"] is not None:
            hours = (r["end"] - r["start"]).total_seconds() / 3600
            cpu = (f", CPU 가동 {r['running_share']:.0%} (+running {r['running_ups']}회, "
                   f"시간당 {r['running_ups'] / hours:.0f}회)")
        print(f"{r['session']} {r['policy']}[{r['regime']}]: 시스템 GPS {r['sys_gps_share']:.0%} "
              f"({r['sys_gps_s']:.0f}초){app}, 화면 {r['screen_s'] or 0:.0f}초{cpu}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
