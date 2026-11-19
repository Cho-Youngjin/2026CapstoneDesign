"""배터리 회차 검증: 기록하는 동안 시스템 GPS가 실제로 얼마나 켜져 있었나(batterystats 기록으로).

앱이 세는 GPS 켜짐(summary.json의 gps_on_s)은 앱이 요청한 시간이다. 다른 요청(앱이 앞서 열고 해제하지 못한 위치 요청 등)이
GPS를 켜 두면 앱 숫자로는 보이지 않는다. 2026-11-19에 정책 실행 회차 내내 GPS가 켜져 있던 것을 이 방법으로 찾았다
(packages/geolocator_android/PATCHED.md). 회차를 비교에 쓰기 전에 한 번씩 돌린다.

    adb shell dumpsys batterystats > data/batterystats-YYYYMMDD.txt     # 그날 저녁, 다음 완충 전에
    .venv/Scripts/python -m analysis.gps_check data/batterystats-YYYYMMDD.txt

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

from .config import load_sessions

_LINE = re.compile(r"^\s+(\d\d-\d\d \d\d:\d\d:\d\d\.\d{3}) \d+ (.*)$")
TOGGLES = ("gps", "screen")


def parse_history(lines, year: int) -> list[tuple[datetime, str, bool | None]]:
    """'Battery History'의 +gps/-gps·+screen/-screen 바뀜을 (현지 시각, 이름, 켜짐)으로 돌려준다.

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


def on_seconds(events, key: str, start: datetime, end: datetime) -> float | None:
    """[start, end) 동안 key가 켜져 있던 초. 기록이 구간을 다 덮지 못하면(덤프 전후) 알 수 없어 None."""
    own = [(t, on) for t, k, on in events if k == key]
    if not events or events[0][0] > start or events[-1][0] < end:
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
    row = {"session": session_dir.name, "policy": (meta.get("policy") or {}).get("policyId"),
           "start": start, "end": end, "sys_gps_s": None, "sys_gps_share": None, "screen_s": None,
           "app_gps_s": None}
    if end is None or end <= start:
        return row
    span = (end - start).total_seconds()
    gps = on_seconds(events, "gps", start, end)
    row.update(sys_gps_s=gps, sys_gps_share=None if gps is None else gps / span,
               screen_s=on_seconds(events, "screen", start, end))
    summary = session_dir / "summary.json"
    if summary.exists() and until_ms is None:
        row["app_gps_s"] = json.loads(summary.read_text(encoding="utf-8")).get("gps_on_s")
    return row


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m analysis.gps_check", description=__doc__.splitlines()[0])
    ap.add_argument("dump", help="adb shell dumpsys batterystats 출력 파일")
    ap.add_argument("--sessions", default="sessions.yaml")
    ap.add_argument("--data-dir", default="data/sessions")
    ap.add_argument("--year", type=int, default=datetime.now().year)
    ap.add_argument("--utc-offset", type=float, default=9.0, help="폰 현지 시각과 UTC의 차이(시간)")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    lines = Path(args.dump).read_text(encoding="utf-8-sig", errors="replace").splitlines()
    events = parse_history(lines, args.year)
    if not events:
        print("Battery History에서 GPS·화면 기록을 찾지 못했습니다.")
        return 1
    print(f"기록 범위: {events[0][0]:%m-%d %H:%M} ~ {events[-1][0]:%m-%d %H:%M}")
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
        print(f"{r['session']} {r['policy']}: 시스템 GPS {r['sys_gps_share']:.0%} ({r['sys_gps_s']:.0f}초){app}, "
              f"화면 {r['screen_s'] or 0:.0f}초")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
