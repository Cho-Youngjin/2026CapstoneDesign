"""batterystats 이력의 charge= 값(전하량 게이지가 갱신된 시각)으로 수면 체제 회차의 mAh를 잰다.

수면 체제에서는 폰이 자는 동안 전하량이 약 10분에 한 번만 갱신된다(2026-11-23 S23 통학 D). battery.csv는 30초마다 적지만
값이 10분 동안 같아서, 계단 맞춤(battery.charge_rate)은 40분 회차의 앞뒤를 크게 잘라 낸다(45분 중 29분만 쟀다).
이력에는 갱신 시각이 그대로 남으므로 회차 전체 구간을 잰다.

- 구간 양 끝의 값은 앞뒤 갱신 사이를 시간으로 잇는다. 한 갱신 사이(약 10분) 안에서는 소모가 고르다고 보는 셈이다.
  화면을 켜면 게이지가 바로 갱신되므로 [기록 시작]·[기록 종료] 근처에는 대개 갱신이 있다.
- 구간 안에서 값이 늘면(충전) 그 앞까지만 잰다.
- 앞뒤 갱신이 없거나, 사이가 15분을 넘거나, 뒤 갱신에서 값이 늘었으면(충전) 잇지 않고 구간 안쪽 갱신부터 잰다.
- 값은 정수 mAh로 내려 적혀 있어(계단 3.7 mAh) 차이에 몇 mAh 오차가 남는다.

이력의 시각은 폰 현지 시각이고 연도가 없다. 연도는 이력의 RESET:TIME에서 읽고(해를 넘기면 다음 해), 없으면 잴 구간의 연도로 본다.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

_LINE = re.compile(r"^\s+(\d\d-\d\d \d\d:\d\d:\d\d\.\d{3}) \d+ (.*)$")
_CHARGE = re.compile(r"\bcharge=(\d+)")
_RESET = re.compile(r"RESET:TIME: (\d{4}-\d\d-\d\d-\d\d-\d\d-\d\d)")
# 게이지 갱신 사이가 이보다 길면(보통 약 10분) 그 사이 값을 잇지 않는다.
MAX_GAP_MS = 900_000


def charge_samples(lines, year: int, utc_offset_h: float = 9.0) -> list[tuple[int, int]]:
    """'Battery History'의 charge= 값을 (epoch ms, mAh) 시간순으로 돌려준다. 값이 바뀐 때만 적힌다.

    year는 RESET:TIME이 없는 덤프에만 쓴다."""
    tz = timezone(timedelta(hours=utc_offset_h))
    out, inside, reset = [], False, None
    for line in lines:
        if line.lstrip("\ufeff").startswith("Battery History"):
            inside = True
            continue
        if not inside:
            continue
        if line.startswith(("Per-PID", "Daily stats")):
            break
        if rm := _RESET.search(line):
            reset = datetime.strptime(rm.group(1), "%Y-%m-%d-%H-%M-%S").replace(tzinfo=tz)
            continue
        m = _LINE.match(line)
        c = _CHARGE.search(m.group(2)) if m else None
        if c is None:
            continue
        base = reset.year if reset else year
        t = datetime.strptime(f"{base}-{m.group(1)}", "%Y-%m-%d %H:%M:%S.%f").replace(tzinfo=tz)
        if reset and t < reset - timedelta(days=1):      # 해를 넘긴 이력
            t = t.replace(year=base + 1)
        out.append((round(t.timestamp() * 1000), int(c.group(1))))
    return sorted(out, key=lambda s: s[0])


def _value_at(samples, t_ms: int) -> float | None:
    """t_ms의 전하량(앞뒤 갱신 사이를 이은 값). 이을 수 없으면 None."""
    before = after = None
    for s in samples:
        if s[0] <= t_ms:
            before = s
        if s[0] >= t_ms:
            after = s
            break
    if before is not None and before[0] == t_ms:
        return float(before[1])
    if before is None or after is None or after[0] - before[0] > MAX_GAP_MS or after[1] > before[1]:
        return None
    share = (t_ms - before[0]) / (after[0] - before[0])
    return before[1] + (after[1] - before[1]) * share


def gauge_rate(samples, start_ms: int, end_ms: int) -> dict | None:
    """[start_ms, end_ms]의 시간당 mAh. charge_rate와 같은 키를 낸다. 잴 수 없으면 None.

    끝을 이을 수 없으면 구간 안의 첫·마지막 갱신으로 당긴다(t0_ms·t1_ms가 실제로 잰 구간)."""
    inner = [s for s in samples if start_ms <= s[0] <= end_ms]
    points = [(t, v) for t in (start_ms, end_ms) if (v := _value_at(samples, t)) is not None]
    points = sorted({*points, *((t, float(c)) for t, c in inner)})
    rise = next((k for k in range(1, len(points)) if points[k][1] > points[k - 1][1]), len(points))
    points = points[:rise]
    if len(points) < 2:
        return None
    (t0, c0), (t1, c1) = points[0], points[-1]
    if t1 <= t0:
        return None
    hours = (t1 - t0) / 3_600_000
    return {"rows": len(points), "hours": hours, "mah_used": c0 - c1, "mah_per_h": (c0 - c1) / hours,
            "aligned": False, "t0_ms": t0, "t1_ms": t1}


class GaugeLog:
    """덤프 여러 개에서 구간을 덮는 이력을 찾아 잰다."""

    def __init__(self, paths, utc_offset_h: float = 9.0):
        self.paths = [Path(p) for p in paths]
        self.utc_offset_h = utc_offset_h
        self._cache: dict[tuple[Path, int], list[tuple[int, int]]] = {}

    @classmethod
    def from_dir(cls, directory: Path, utc_offset_h: float = 9.0) -> "GaugeLog":
        return cls(sorted(Path(directory).glob("batterystats-*.txt")), utc_offset_h)

    def _samples(self, path: Path, year: int):
        key = (path, year)
        if key not in self._cache:
            lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
            self._cache[key] = charge_samples(lines, year, self.utc_offset_h)
        return self._cache[key]

    def rate(self, start_ms: int, end_ms: int) -> dict | None:
        """가장 긴 구간을 잴 수 있는 덤프의 결과. 덮는 덤프가 없으면 None."""
        tz = timezone(timedelta(hours=self.utc_offset_h))
        year = datetime.fromtimestamp(start_ms / 1000, tz).year
        best = None
        for path in self.paths:
            r = gauge_rate(self._samples(path, year), start_ms, end_ms)
            if r is not None and (best is None or r["hours"] > best["hours"]):
                best = r
        return best
