"""서버 학습(2단계): 세션 선별, 표 되돌리기, 바꿀지 정하는 규칙, 묶음·보고서 쓰기."""
import json
import math
from datetime import datetime, timezone

import numpy as np
import pytest

from analysis import server_train as st
from analysis.qlearn import BASE, Options, actions_for, export_json, train
from conftest import T0, gps_row, make_session, write_csv


def _iso(t_ms):
    return datetime.fromtimestamp(t_ms / 1000, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _walk_session(root, name, minutes=12, steps_per_s=2, mode="groundTruth", ended=True):
    """동쪽으로 1m/s 걷는 세션. 1초마다 GPS, 10초마다 걸음 누적값."""
    n = minutes * 60
    gps = [gps_row(T0 + k * 1000, k, 0.0) for k in range(n + 1)]
    meta = {"mode": mode, "startedAt": _iso(T0), "endedAt": _iso(T0 + n * 1000) if ended else None}
    d = make_session(root, name=name, gps=gps, meta=meta)
    write_csv(d / "os_steps.csv", ["t_ms", "kind", "value"],
              [[T0 + k * 1000, "count", k * steps_per_s] for k in range(0, n + 1, 10)])
    return d


def test_선별은_짧은_걸음없는_정책모드_비정상종료_숨은_폴더를_뺀다(tmp_path):
    _walk_session(tmp_path, "20261120-000000-groundTruth")
    _walk_session(tmp_path, "20261120-010000-groundTruth", minutes=5)
    _walk_session(tmp_path, "20261120-020000-groundTruth", steps_per_s=0)
    _walk_session(tmp_path, "20261120-030000-policy", mode="policy")
    _walk_session(tmp_path, "20261120-040000-groundTruth", ended=False)
    _walk_session(tmp_path, ".incoming-x")
    (tmp_path / "loose.txt").write_text("x", encoding="utf-8")
    kept, skipped = st.select_sessions(tmp_path)
    assert [s.sid for s in kept] == ["20261120-000000-groundTruth"]
    reasons = {row["session"]: row["reason"] for row in skipped}
    assert set(reasons) == {"20261120-010000-groundTruth", "20261120-020000-groundTruth",
                            "20261120-030000-policy", "20261120-040000-groundTruth"}
    assert "분" in reasons["20261120-010000-groundTruth"]
    assert "걸음" in reasons["20261120-020000-groundTruth"]


def test_정답점이_드문_세션은_뺀다(tmp_path):
    d = _walk_session(tmp_path, "20261120-000000-groundTruth")
    rows = [gps_row(T0 + k * 1000, k, 0.0, acc=50.0 if k % 5 else 5.0) for k in range(721)]
    write_csv(d / "gps.csv", ["t_ms", "fix_t_ms", "lat", "lng", "accuracy_m", "speed_mps", "bearing_deg",
                              "altitude_m"], rows)
    kept, skipped = st.select_sessions(tmp_path)
    assert kept == [] and "정답" in skipped[0]["reason"]


def test_묶음의_표를_Q로_되돌리면_행동과_특징이_같다(tmp_path):
    opts = Options(extra=("since",), retry=True)
    q = np.random.default_rng(0).random((opts.n_states, len(actions_for("fixed"))))
    bundle = export_json([("a", "fixed", 0.7, q, opts)], tmp_path / "b.json", default="a")
    back, o = st.table_q(bundle["tables"]["a"])
    assert (back.argmax(axis=1) == q.argmax(axis=1)).all()
    assert o.extra == ("since",) and o.retry


def test_표_되돌리기는_대기_예산_상태수가_다르면_거절한다():
    good = {"variant": "fixed", "lam": 1.0, "waitsS": [15, 30, 60, 120, 300, 600],
            "budgetsM": [35.0, 50.0, 75.0, None], "actions": [0] * 144, "extra": [], "retry": False}
    q, o = st.table_q(good)
    assert q.shape == (144, 24) and o == BASE
    with pytest.raises(ValueError):
        st.table_q({**good, "waitsS": [10, 30, 60, 120, 300, 600]})
    with pytest.raises(ValueError):
        st.table_q({**good, "actions": [0] * 10})
    with pytest.raises(ValueError):
        st.table_q({**good, "actions": [99] * 144})


@pytest.mark.parametrize("cand,cur,n,ok", [
    ({"walkP95Median": 11.0, "fixesPerHour": 110.0}, {"walkP95Median": 10.0, "fixesPerHour": 100.0}, 5, True),
    ({"walkP95Median": 11.1, "fixesPerHour": 90.0}, {"walkP95Median": 10.0, "fixesPerHour": 100.0}, 5, False),
    ({"walkP95Median": 9.0, "fixesPerHour": 110.5}, {"walkP95Median": 10.0, "fixesPerHour": 100.0}, 5, False),
    ({"walkP95Median": 50.0, "fixesPerHour": 500.0}, None, 5, True),
    ({"walkP95Median": 1.0, "fixesPerHour": 1.0}, None, 4, False),
])
def test_바꿀지는_세션_수와_10퍼센트_경계로_정한다(cand, cur, n, ok):
    accepted, reason = st.decide(cand, cur, n)
    assert accepted is ok and reason


def test_run은_묶음과_보고서를_쓰고_지금_표와_견준다(tmp_path):
    sessions = tmp_path / "sessions"
    for h in range(5):
        _walk_session(sessions, f"20261120-0{h}0000-groundTruth")
    current = tmp_path / "latest.json"
    out, report = tmp_path / "candidate.json", tmp_path / "report.json"
    st.main(["--sessions", str(sessions), "--current", str(current), "--out", str(out), "--report", str(report),
             "--seeds", "1", "--epochs", "2"])
    rep = json.loads(report.read_text(encoding="utf-8"))
    bundle = json.loads(out.read_text(encoding="utf-8"))
    assert rep["accepted"] is True and rep["current"] is None and len(rep["sessions"]) == 5
    assert rep["version"] == bundle["version"]
    assert bundle["default"] == st.DEFAULT_NAME and bundle["low"] == st.LOW_NAME
    assert set(bundle["tables"]) == {st.DEFAULT_NAME, st.LOW_NAME}
    assert math.isfinite(rep["candidate"]["walkP95Median"]) and rep["candidate"]["fixesPerHour"] > 0

    # 같은 묶음을 지금 표로 두고 다시 배우면 같은 표라 통과하고, 지금 표의 점수도 남는다.
    current.write_text(out.read_text(encoding="utf-8"), encoding="utf-8")
    st.main(["--sessions", str(sessions), "--current", str(current), "--out", str(out), "--report", str(report),
             "--seeds", "1", "--epochs", "2"])
    rep2 = json.loads(report.read_text(encoding="utf-8"))
    assert rep2["accepted"] is True
    assert rep2["current"]["version"] == bundle["version"]
    assert rep2["current"]["walkP95Median"] == pytest.approx(rep2["candidate"]["walkP95Median"])


def test_run은_지금_표가_있는데_견줄_수_없으면_거절한다(tmp_path):
    sessions = tmp_path / "sessions"
    for h in range(5):
        _walk_session(sessions, f"20261120-0{h}0000-groundTruth")
    current = tmp_path / "latest.json"
    other_grid = {"variant": "fixed", "lam": 1.0, "waitsS": [10, 30, 60, 120, 300, 600],
                  "budgetsM": [35.0, 50.0, 75.0, None], "actions": [0] * 144, "extra": [], "retry": False}
    current.write_text(json.dumps({"version": "x", "default": "a", "low": None, "tables": {"a": other_grid}}),
                       encoding="utf-8")
    out, report = tmp_path / "c.json", tmp_path / "r.json"
    st.main(["--sessions", str(sessions), "--current", str(current), "--out", str(out), "--report", str(report),
             "--seeds", "1", "--epochs", "2"])
    rep = json.loads(report.read_text(encoding="utf-8"))
    assert rep["accepted"] is False and "견줄 수 없음" in rep["reason"]
    current.write_text("{broken", encoding="utf-8")
    st.main(["--sessions", str(sessions), "--current", str(current), "--out", str(out), "--report", str(report),
             "--seeds", "1", "--epochs", "2"])
    assert json.loads(report.read_text(encoding="utf-8"))["accepted"] is False


def test_run은_세션이_모자라면_묶음은_쓰지_않고_떨어뜨린다(tmp_path):
    sessions = tmp_path / "sessions"
    _walk_session(sessions, "20261120-000000-groundTruth")
    out, report = tmp_path / "candidate.json", tmp_path / "report.json"
    st.main(["--sessions", str(sessions), "--current", str(tmp_path / "none.json"), "--out", str(out),
             "--report", str(report), "--seeds", "1", "--epochs", "2"])
    rep = json.loads(report.read_text(encoding="utf-8"))
    assert rep["accepted"] is False and "5" in rep["reason"]
    assert not out.exists()


def test_같은_세션_같은_설정이면_연구_PC_학습과_같은_표다(tmp_path):
    sessions = tmp_path / "sessions"
    for h in range(5):
        _walk_session(sessions, f"20261120-0{h}0000-groundTruth")
    kept, _ = st.select_sessions(sessions)
    opts = Options(extra=("since",), reward="square", retry=True)
    q = train(kept, "fixed", 0.7, epochs=2, seed=0, opts=opts)
    out, report = tmp_path / "c.json", tmp_path / "r.json"
    st.main(["--sessions", str(sessions), "--current", str(tmp_path / "none.json"), "--out", str(out),
             "--report", str(report), "--seeds", "1", "--epochs", "2"])
    got = json.loads(out.read_text(encoding="utf-8"))["tables"][st.DEFAULT_NAME]["actions"]
    assert got == [int(a) for a in q.argmax(axis=1)]
