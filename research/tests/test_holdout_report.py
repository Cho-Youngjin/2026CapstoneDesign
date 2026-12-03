import pandas as pd

from analysis import holdout_report as hr


def _rows():
    rows = []
    for i, s in enumerate(["s1", "s2", "s3"]):
        for run, walk, fph in ((hr.Q, 3.0 + i, 80.0), ("fixed_30s", 5.0 + i, 120.0),
                               ("step_budget[os] e_m=50", 6.0 + i, 90.0),
                               ("step_budget[os] e_m=50 vehicle_gap_s=30", 6.0 + i, 70.0)):
            for method in ("local_straight", "hybrid"):
                rows.append({"session": s, "use": "holdout", "run": run, "method": method,
                             "fixes_per_hour": fph, "walk_p95_m": walk, "vehicle_p95_m": 10.0})
    return pd.DataFrame(rows)


def test_paired_counts_q_smaller():
    st = hr.paired(_rows())
    walk_b = st[(st["지표"] == "local_straight walk_p95_m") & (st["상대"] == "B")].iloc[0]
    assert walk_b["n"] == 3 and walk_b["Q 작음"] == 3 and walk_b["중앙 차"] == -2.0
    fph_new_d = st[(st["지표"] == "local_straight fixes_per_hour") & (st["상대"] == "새 D")].iloc[0]
    assert fph_new_d["Q 작음"] == 0 and fph_new_d["중앙 차"] == 10.0


def test_paired_medians_use_only_complete_pairs():
    # 상대 쪽 값이 빈 세션은 중앙값에서도 뺀다(Q [1, 100] 대 [3, NaN] → 짝 1개, Q 중앙 1)
    df = _rows()
    df = df[df.session.isin(["s1", "s2"])].copy()
    df.loc[(df.run == hr.Q) & (df.session == "s1"), "walk_p95_m"] = 1.0
    df.loc[(df.run == hr.Q) & (df.session == "s2"), "walk_p95_m"] = 100.0
    df.loc[(df.run == "fixed_30s") & (df.session == "s1"), "walk_p95_m"] = 3.0
    df.loc[(df.run == "fixed_30s") & (df.session == "s2"), "walk_p95_m"] = float("nan")
    st = hr.paired(df)
    r = st[(st["지표"] == "local_straight walk_p95_m") & (st["상대"] == "B")].iloc[0]
    assert r["n"] == 1 and r["Q 중앙"] == 1.0 and r["상대 중앙"] == 3.0 and r["중앙 차"] == -2.0


def test_per_session_columns():
    t = hr.per_session(_rows())
    assert list(t.index) == ["s1", "s2", "s3"]
    assert t.loc["s2", "Q local_straight walk_p95_m"] == 4.0
    assert t.loc["s1", "B hybrid vehicle_p95_m"] == 10.0


def test_main_without_holdout(tmp_path, capsys):
    df = _rows().assign(use="eval")
    df.to_csv(tmp_path / "path_metrics.csv", index=False)
    assert hr.main(["--results", str(tmp_path)]) == 1
