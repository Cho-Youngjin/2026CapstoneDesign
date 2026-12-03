import numpy as np
import pandas as pd

from analysis import energy_pairs as ep


def test_loo_predict_exact_line():
    # y = 10 + 2x 위의 점은 한 점을 빼도 그대로 맞는다
    df = pd.DataFrame({"x": [1.0, 2.0, 3.0, 4.0], "mah_per_h": [12.0, 14.0, 16.0, 18.0]})
    coef, pred = ep.loo_predict(df, ["x"])
    assert np.allclose(coef, [10, 2]) and np.allclose(pred, df.mah_per_h)


def test_plan_table_direction_and_policy():
    df = pd.DataFrame({
        "session": ["20261202-101548-policy", "20261202-160110-policy", "20261201-205657-policy",
                    "20261203-090000-policy", "20261203-230000-policy"],
        "method": ["q_table[os] table=x", "fixed_30s", "q_table[os] table=y", "step_budget[os] e_m=50", "fixed_1m @home"],
        "scene": [None, None, None, None, "home"],
    })
    t = ep.plan_table(df, "2026-12-02")
    assert list(t.session) == ["20261202-101548-policy", "20261202-160110-policy"]   # 12/1·D·집 정지 제외
    assert list(t.policy) == ["Q", "B"] and list(t.direction) == ["가는 길", "오는 길"] and list(t.day) == ["12/02"] * 2


def test_direction_prefers_course_text():
    # 오후 출발이어도 course에 '가는 길'이 적혀 있으면 가는 길이다
    assert ep.direction("20261203-141333-policy", "통학 가는 길 (B fixed_30s)") == "가는 길"
    assert ep.direction("20261203-141333-policy", None) == "오는 길"
    assert ep.direction("20261202-101548-policy", "") == "가는 길"
