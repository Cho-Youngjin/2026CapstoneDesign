import pandas as pd

from analysis import phone_q_audit as pa


def test_load_frozen_table_shape():
    t = pa.load_table("fixed_since_sq_retry_l0.7_e5")
    assert t["waits"] == [15, 30, 60, 120, 300, 600]
    assert t["budgets"][-1] == float("inf") and len(t["budgets"]) == 4
    assert t["extra"] == ["since"] and t["retry"] is True
    assert len(t["actions"]) == 144 * 4


def test_step_curve_scales_to_fix_counts():
    # 센서 이벤트가 실제 걸음의 2배로 남은 묶음: 측위 사이 걸음(steps_since_prev)에 맞춰 줄인다
    wakes = pd.DataFrame({"t_ms": [1000, 2000, 3000], "steps": [10, 10, 4], "oldest_step_lag_ms": [500, 500, 0]})
    fixes = pd.DataFrame({"t_ms": [0, 2500], "steps_since_prev": [0, 10]})
    c = pa.StepCurve(wakes, fixes)
    assert c.known_total(2500) == 10            # 두 번째 측위까지 10걸음
    assert c.total_at(1000, 1000) == 5          # 첫 묶음은 그 절반
    assert c.known_total(999) == 0              # 전달되기 전에는 모른다
    assert c.known_total(3000) == 12            # 마지막 묶음은 다른 구간의 비율(0.5)로 줄인다


SERVER_TABLE = {'variant': 'fixed', 'lam': 0.7, 'waitsS': [15, 30, 60, 120, 300, 600], 'budgetsM': [35.0, 50.0, 75.0, None], 'actions': [5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5], 'extra': ['since'], 'retry': True}


def test_resolve_table_uses_embedded_server_table_first():
    t = pa.resolve_table("server", {"qTables": {"server": SERVER_TABLE}})
    assert t["variant"] == "fixed" and t["waits"] == [15, 30, 60, 120, 300, 600]
    assert t["budgets"][-1] == float("inf") and t["actions"] == [5] * 576
    assert t["extra"] == ["since"] and t["retry"] is True


def test_resolve_table_falls_back_to_dart_tables():
    assert pa.resolve_table("fixed_since_sq_retry_l0.7_e5", {}) == pa.load_table("fixed_since_sq_retry_l0.7_e5")
