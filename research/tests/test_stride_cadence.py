import numpy as np
import pandas as pd

from analysis import stride_cadence as sc


def test_loso_linear_wins_when_stride_follows_cadence():
    # 보폭이 걸음 빈도에 정확히 비례하는 가짜 창: linear가 0에 가깝고 fixed·const보다 작다
    rng = np.random.default_rng(0)
    rows = []
    for s in ("a", "b", "c"):
        hz = rng.uniform(1.5, 3.0, 20)
        stride = 0.2 + 0.3 * hz
        steps = np.full(20, 40.0)
        rows.append(pd.DataFrame({"session": s, "cadence_hz": hz, "stride_m": stride, "steps": steps,
                                  "chord_m": steps * stride}))
    res = sc.loso(pd.concat(rows, ignore_index=True))
    m = res.groupby("model").mae_m.mean()
    assert m["linear"] < 1e-6 < m["const"] and m["const"] < m["fixed"] + 10
    assert set(res.model) == {"fixed", "const", "linear"} and len(res) == 9
