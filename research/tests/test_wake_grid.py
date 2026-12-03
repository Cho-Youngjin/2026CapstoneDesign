import pandas as pd

from analysis.wake_grid import grid_ticks


def _steps(times_counts):
    return pd.DataFrame([{"t_ms": t, "kind": "count", "value": str(c)} for t, c in times_counts])


def test_grid_ticks_idle_session_uses_idle_interval():
    # 걸음이 없으면 시작 뒤 60초까지는 걷는 간격(5초), 그 뒤로는 30초 간격
    steps = _steps([(0, 100)])
    n = grid_ticks(steps, 0, 300_000, 5_000, 30_000, 60_000)
    # 5,10,...,60 (12번) → 다음은 65? 60에서 t-last=60 ≥ 60 → 30초 간격: 90,120,...,300 (8번)
    assert n == 12 + 8


def test_grid_ticks_walking_keeps_active_interval():
    # 1초마다 걸음이 늘면 내내 5초 간격
    steps = _steps([(t, 100 + t // 1000) for t in range(0, 300_001, 1000)])
    assert grid_ticks(steps, 0, 300_000, 5_000, 30_000, 60_000) == 60
    assert grid_ticks(steps, 0, 300_000, 15_000, 30_000, 60_000) == 20
