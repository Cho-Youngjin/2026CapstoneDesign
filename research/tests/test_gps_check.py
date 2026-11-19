import json
from datetime import datetime

from analysis.gps_check import check_run, on_seconds, parse_history

DUMP = """﻿Battery History [Format: 2] (7% used):
  11-19 14:00:00.000 RESET:TIME: 2026-11-19-14-00-00-000
  11-19 14:00:00.000 100 status=discharging +running -screen
  11-19 14:10:00.000 090 +gps +screen
  11-19 14:10:30.000 090 -screen
  11-19 14:40:00.000 088 -gps
  11-19 14:50:00.000 087 +gps gps_signal_quality=good
Per-PID Stats:
  11-19 15:00:00.000 080 -gps
"""


def t(hm: str) -> datetime:
    return datetime.strptime(f"2026-11-19 {hm}", "%Y-%m-%d %H:%M")


def test_parse_history_reads_only_the_history_block():
    events = parse_history(DUMP.splitlines(), 2026)
    assert [(e[1], e[2]) for e in events] == [("", None), ("screen", False), ("gps", True), ("screen", True),
                                              ("screen", False), ("gps", False), ("gps", True), ("", None)]
    # 앞뒤 항목은 기록이 덮는 범위다(Per-PID 뒤 줄은 기록이 아니다)
    assert events[0][0] == t("14:00") and events[-1][0] == t("14:50")


def test_on_seconds_counts_overlap_and_state_at_start():
    events = parse_history(DUMP.splitlines(), 2026)
    assert on_seconds(events, "gps", t("14:05"), t("14:45")) == 30 * 60
    # 시작할 때 이미 켜져 있던 상태를 이어받는다(14:20에 켜져 있음)
    assert on_seconds(events, "gps", t("14:20"), t("14:30")) == 10 * 60
    assert on_seconds(events, "screen", t("14:00"), t("14:20")) == 30
    # 기록이 시작되기 전이나 덤프 뒤 구간은 알 수 없다(0%로 보이면 안 된다)
    assert on_seconds(events, "gps", t("13:00"), t("14:20")) is None
    assert on_seconds(events, "gps", t("14:45"), t("15:05")) is None


def test_check_run_uses_until_and_local_offset(tmp_path):
    d = tmp_path / "s"
    d.mkdir()
    # 14:05~14:45 현지(UTC+9) 기록, 14:35에 도착(until)
    (d / "meta.json").write_text(json.dumps({"startedAt": "2026-11-19T05:05:00Z", "endedAt": "2026-11-19T05:45:00Z",
                                             "policy": {"policyId": "fixed_30s"}}), encoding="utf-8")
    (d / "summary.json").write_text(json.dumps({"gps_on_s": 300.0}), encoding="utf-8")
    events = parse_history(DUMP.splitlines(), 2026)
    until_ms = int(datetime.fromisoformat("2026-11-19T14:35:00+09:00").timestamp() * 1000)
    r = check_run(d, events, until_ms, 9)
    assert r["policy"] == "fixed_30s" and r["sys_gps_s"] == 25 * 60
    assert abs(r["sys_gps_share"] - 25 / 30) < 1e-9 and r["screen_s"] == 30
    # 잘랐으면 세션 전체의 앱 GPS 시간과 비교할 수 없어 비운다
    assert r["app_gps_s"] is None
    assert check_run(d, events, None, 9)["app_gps_s"] == 300.0
