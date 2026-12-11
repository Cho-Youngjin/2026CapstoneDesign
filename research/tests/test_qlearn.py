"""Q-학습 시뮬레이터: 재생과 같은 측위 응답, 걸음 예산 깨우기, 탈것 구간을 오차에서 빼는 보상."""
import json
import math

import numpy as np
import pytest

from analysis.qlearn import (N_STATES, Options, StrideLearner, actions_for, carried_stride, export_dart, export_json,
                             data_range_ms, grid_deliver_times, load_sim_session, main, options_from_tag, run_episode, train, walk_error,
                             with_os_grid)
from analysis.geo import offset
from conftest import LAT0, LNG0, T0, gps_row, make_session, write_csv


def _session(tmp_path, gps, marks=None, steps=None, end_s=None):
    d = make_session(tmp_path, gps=gps, marks=marks,
                     meta={"startedAt": None, "endedAt": None})
    write_csv(d / "os_steps.csv", ["t_ms", "kind", "value"], steps or [[T0, "count", 0]])
    ss = load_sim_session(d)
    if end_s is not None:
        ss.end_ms = T0 + end_s * 1000
    return ss


def test_요청은_그_시각_뒤_15초_안의_첫_GPS_행을_받고_없으면_실패다(tmp_path):
    ss = _session(tmp_path, [gps_row(T0, 0, 0), gps_row(T0 + 20_000, 10, 0)])
    assert ss.request(T0) == (T0, 0)
    assert ss.request(T0 + 1) == (T0 + 1 + 15_000, None)        # 다음 행은 20초 뒤: 실패
    assert ss.request(T0 + 6_000) == (T0 + 20_000, 1)           # 14초 뒤 행은 받는다


def test_고정_30초_행동은_요청_시각부터_30초마다_잰다(tmp_path):
    ss = _session(tmp_path, [gps_row(T0 + k * 1000, k, 0) for k in range(121)], end_s=120)
    acts = actions_for("fixed")
    q = np.zeros((N_STATES, len(acts)))
    res = run_episode(ss, q, "fixed", 0.0, fixed_action=acts.index((30, math.inf)), wait_from_request=True)
    assert [int(ss.gps_t[i] - T0) for i in res.fixes] == [0, 30_000, 60_000, 90_000]


def test_걸음_예산을_넘으면_대기_전에_깨운다(tmp_path):
    # 1초에 1걸음씩 걷는다. 오차 5m + 걸음 × 0.75m > 35m → 41걸음째(41초)에 깨운다(대기 600초보다 먼저).
    gps = [gps_row(T0 + k * 1000, k * 0.75, 0) for k in range(200)]
    steps = [[T0 + k * 1000, "count", k] for k in range(200)]
    ss = _session(tmp_path, gps, steps=steps, end_s=60)
    acts = actions_for("fixed")
    q = np.zeros((N_STATES, len(acts)))
    res = run_episode(ss, q, "fixed", 0.0, fixed_action=acts.index((600, 35.0)))
    assert [int(ss.gps_t[i] - T0) for i in res.fixes] == [0, 41_000]


def test_탈것_구간_정답_점은_보상의_오차에서_뺀다(tmp_path):
    # 0~100초 동쪽으로 직선, 그 사이 북쪽으로 크게 휘는 탈것 구간(40~60초).
    gps = []
    for k in range(101):
        north = 300.0 if 40 <= k <= 60 else 0.0
        gps.append(gps_row(T0 + k * 1000, k, north))
    marks = [[T0 + 40_000, "board", "bus"], [T0 + 60_000, "alight", "bus"]]
    with_veh = _session(tmp_path / "a", gps, marks=marks, end_s=100)
    no_veh = _session(tmp_path / "b", gps, end_s=100)
    acts = actions_for("fixed")
    a = acts.index((600, math.inf))
    r_veh = run_episode(with_veh, np.zeros((N_STATES, len(acts))), "fixed", 0.0, fixed_action=a).total_reward
    r_all = run_episode(no_veh, np.zeros((N_STATES, len(acts))), "fixed", 0.0, fixed_action=a).total_reward
    # 측위는 0초 하나뿐이라 걷기 점 k(초)는 그 점까지 k m 떨어져 있다. 탈것 구간(40~60초) 점은 세지 않는다.
    walk = [k for k in range(1, 101) if not 40 <= k <= 60]
    assert math.isclose(r_veh, -sum(walk) / 3600, rel_tol=1e-6)
    # 탈것 표시가 없으면 북쪽 300m 점들도 오차가 된다.
    veh = sum(math.hypot(k, 300) for k in range(40, 61))
    assert math.isclose(r_all, -(sum(walk) + veh) / 3600, rel_tol=1e-6)
    assert walk_error(with_veh, np.array([T0]), np.array([[0.0, 0.0]]))["walk_p95_m"] <= 100


def test_veh_weight는_탈것_구간_오차를_그_비중으로_넣는다(tmp_path):
    gps = []
    for k in range(101):
        gps.append(gps_row(T0 + k * 1000, k, 300.0 if 40 <= k <= 60 else 0.0))
    marks = [[T0 + 40_000, "board", "bus"], [T0 + 60_000, "alight", "bus"]]
    ss = _session(tmp_path, gps, marks=marks, end_s=100)
    acts = actions_for("fixed")
    a = acts.index((600, math.inf))
    q = np.zeros((N_STATES, len(acts)))
    walk = [k for k in range(1, 101) if not 40 <= k <= 60]
    veh = sum(math.hypot(k, 300) for k in range(40, 61))
    r = run_episode(ss, q, "fixed", 0.0, fixed_action=a, opts=Options(veh_weight=0.3)).total_reward
    assert math.isclose(r, -(sum(walk) + 0.3 * veh) / 3600, rel_tol=1e-6)
    rs = run_episode(ss, q, "fixed", 0.0, fixed_action=a, opts=Options(reward="square", veh_weight=0.3)).total_reward
    vsq = sum(k * k + 300 * 300 for k in range(40, 61))
    assert math.isclose(rs, -(sum(k * k for k in walk) + 0.3 * vsq) / 10 / 3600, rel_tol=1e-6)
    assert options_from_tag(Options(veh_weight=0.3).tag).veh_weight == 0.3


def test_보폭_학습기는_곧게_걸은_사슬에서_걸음당_거리를_배운다():
    learner = StrideLearner(initial=0.75)
    for k in range(12):                    # 북쪽으로 40m마다(50걸음) 측위, 오차 3m — 보폭 약 0.8m
        lat, lng = offset(LAT0, LNG0, 0.0, k * 40.0)
        learner.on_fix((k * 40_000.0, lat, lng, 3.0), steps=50, walking_only=k > 0)
    assert abs(learner.stride - 0.8) < 1e-3


def test_보상_변형은_큰_오차에_더_무게를_준다(tmp_path):
    # 측위는 0초 하나뿐, 걷기 점 k(초)는 그 점까지 k m.
    gps = [gps_row(T0 + k * 1000, k, 0) for k in range(31)]
    ss = _session(tmp_path, gps, end_s=30)
    acts = actions_for("fixed")
    a = acts.index((600, math.inf))
    q = np.zeros((N_STATES, len(acts)))
    sq = run_episode(ss, q, "fixed", 0.0, fixed_action=a, opts=Options(reward="square")).total_reward
    hi = run_episode(ss, q, "fixed", 0.0, fixed_action=a, opts=Options(reward="hinge")).total_reward
    assert math.isclose(sq, -sum(k * k / 10 for k in range(1, 31)) / 3600, rel_tol=1e-6)
    assert math.isclose(hi, -sum(2 * max(k - 5, 0) for k in range(1, 31)) / 3600, rel_tol=1e-6)


def test_fail3x는_실패한_측위를_세_배로_센다(tmp_path):
    ss = _session(tmp_path, [gps_row(T0, 0, 0), gps_row(T0 + 100_000, 0, 0)], end_s=40)
    acts = actions_for("fixed")
    a = acts.index((15, math.inf))
    q = np.zeros((N_STATES, len(acts)))
    base = run_episode(ss, q, "fixed", 1.0, fixed_action=a)
    f3 = run_episode(ss, q, "fixed", 1.0, fixed_action=a, opts=Options(cost="fail3x"))
    fails = base.requests - len(base.fixes)
    assert fails > 0
    assert math.isclose(f3.total_reward - base.total_reward, -2 * 0.17 * fails, rel_tol=1e-9)


def test_gpstime은_요청마다_기본에_GPS_켜진_초만큼_더한다(tmp_path):
    from analysis.qlearn import GPS_ON_MAH_PER_S, GPS_REQ_MAH
    ss = _session(tmp_path, [gps_row(T0, 0, 0), gps_row(T0 + 100_000, 0, 0)], end_s=40)
    acts = actions_for("fixed")
    a = acts.index((15, math.inf))
    q = np.zeros((N_STATES, len(acts)))
    base = run_episode(ss, q, "fixed", 1.0, fixed_action=a)
    gt = run_episode(ss, q, "fixed", 1.0, fixed_action=a, opts=Options(cost="gpstime"))
    # 요청 둘: 0초(바로 성공, 켜짐 0초), 15초(실패, 15초 켜짐)
    assert base.requests == gt.requests == 2
    want = (2 * GPS_REQ_MAH + GPS_ON_MAH_PER_S * 15) - 2 * 0.17
    assert math.isclose(base.total_reward - gt.total_reward, want, rel_tol=1e-9)
    assert options_from_tag(Options(cost="gpstime").tag).cost == "gpstime"


def test_추가_특징은_상태를_곱해_늘리고_범위_안에_둔다(tmp_path):
    gps = [gps_row(T0 + k * 1000, k if k < 100 else 100, 0 if k < 100 else k - 100) for k in range(300)]
    ss = _session(tmp_path, gps, end_s=290)
    opts = Options(extra=("since", "turn", "activity"))
    assert opts.n_states == N_STATES * 4 * 3 * 4
    acts = actions_for("fixed")
    tr = []
    run_episode(ss, np.zeros((opts.n_states, len(acts))), "fixed", 0.0, fixed_action=acts.index((15, math.inf)),
                opts=opts, trace=tr)
    states = {s for _, s, _, _ in tr}
    assert all(0 <= s < opts.n_states for s in states)
    # 동쪽으로 가다 북쪽으로 꺾는 곳에서만 꺾임 구간(30도 이상 → 1 이상)이 나온다.
    assert any(((s // 4) % 3) >= 1 for s in states)
    assert any(((s // 4) % 3) == 0 for s in states)


def test_이어_배운_보폭은_다른_세션들의_끝_보폭_중앙값이다(tmp_path):
    sessions = []
    for n, stride in enumerate((0.7, 0.8, 0.9)):
        # 초당 1.5걸음(보폭 학습은 초당 1.2걸음 이상만 걷기로 본다)
        gps = [gps_row(T0 + k * 1000, 0, 1.5 * k * stride, acc=3.0) for k in range(400)]
        steps = [[T0 + k * 1000, "count", int(1.5 * k)] for k in range(400)]
        sessions.append(_session(tmp_path / str(n), gps, steps=steps, end_s=399))
    assert abs(carried_stride(sessions) - 0.8) < 0.02


def test_옵션_이름표는_되돌릴_수_있고_내보낸_표에_특징이_남는다(tmp_path):
    for o in (Options(), Options(extra=("since",), reward="square"), Options(cost="fail3x", stride_carry=True)):
        assert options_from_tag(o.tag) == o
    out = tmp_path / "q_tables.dart"
    o = Options(extra=("since",))
    export_dart([("t", "fixed", 0.5, np.zeros((o.n_states, len(actions_for("fixed")))), o)], out)
    text = out.read_text(encoding="utf-8")
    assert "extra: ['since']," in text and text.count(", ") >= o.n_states - 1


def test_retry는_실패_중에도_47걸음마다_다시_잰다(tmp_path):
    # GPS는 200초부터만 잡힌다. 1초에 1걸음. 행동은 늘 (600초, 예산 없음).
    gps = [gps_row(T0 + k * 1000, k * 0.75, 0) for k in range(200, 701)]
    steps = [[T0 + k * 1000, "count", k] for k in range(800)]
    ss = _session(tmp_path, gps, steps=steps, end_s=700)
    ss.start_ms = T0          # 기록은 0초에 시작(첫 GPS 행보다 먼저)
    acts = actions_for("fixed")
    a = acts.index((600, math.inf))
    q = np.zeros((N_STATES, len(acts)))
    base = run_episode(ss, q, "fixed", 0.0, fixed_action=a)
    retry = run_episode(ss, q, "fixed", 0.0, fixed_action=a, opts=Options(retry=True))
    # 안전장치 없음: 0초 실패(15초) 뒤 615초까지 기다린다.
    assert int(ss.gps_t[base.fixes[0]] - T0) == 615_000
    # 안전장치: 실패 응답 때 걸음(15초 전까지 14) + 47 = 61걸음(61초)에 다시 → 76초 실패 → 122초 → 183초 → 244초 성공
    assert int(ss.gps_t[retry.fixes[0]] - T0) == 244_000
    assert retry.requests - len(retry.fixes) == 4
    assert options_from_tag(Options(retry=True).tag).retry


def test_대리_오차는_걸은_거리와_직선_거리의_차이로_휜_정도를_어림한다():
    from analysis.qlearn import proxy_span_error
    # 곧게 걸음(L = C): 0. 10초 동안 L 50m, C 30m → h = √(2500 − 900) / 2 = 20m, 평균 h/2 = 10m × 10초 = 100
    assert proxy_span_error(30.0, 30.0, 10) == 0.0
    assert math.isclose(proxy_span_error(30.0, 50.0, 10), 100.0)
    assert math.isclose(proxy_span_error(30.0, 50.0, 10, square=True), 10 * 400 / 3 / 10)
    # 걸음 없이 100초에 500m(5m/s) → 탈것으로 보고 0
    assert proxy_span_error(500.0, 0.0, 100) == 0.0
    assert options_from_tag("since+proxysq").reward == "proxysq"


def test_대리_보상은_정답을_보지_않는다(tmp_path):
    # 정답 점(1초 GPS)을 크게 흔들어도 대리 보상 합은 같다 — 측위 점 자체(요청 시각의 GPS 행)만 쓰기 때문
    steps = [[T0 + k * 1000, "count", k] for k in range(200)]
    gps = [gps_row(T0 + k * 1000, k * 0.75, 0) for k in range(200)]
    ss = _session(tmp_path, gps, steps=steps, end_s=190)
    acts = actions_for("fixed")
    a = acts.index((30, math.inf))
    q = np.zeros((N_STATES, len(acts)))
    r1 = run_episode(ss, q, "fixed", 0.0, fixed_action=a, opts=Options(reward="proxy")).total_reward
    ss.truth_xy = ss.truth_xy + 100.0
    r2 = run_episode(ss, q, "fixed", 0.0, fixed_action=a, opts=Options(reward="proxy")).total_reward
    assert r1 == r2


def test_학습은_같은_씨앗이면_같은_표를_낸다(tmp_path):
    gps = [gps_row(T0 + k * 1000, k, 0) for k in range(301)]
    ss = _session(tmp_path, gps, end_s=300)
    q1 = train([ss], "none", 0.3, epochs=3, seed=7)
    q2 = train([ss], "none", 0.3, epochs=3, seed=7)
    assert np.array_equal(q1, q2)


def test_격자_시각은_재생기_적응_격자와_같다():
    # 걸음이 없으면 시작 뒤 60초까지 걷는 간격, 그 뒤 30초 간격. 읽기는 그 시각 이후(같으면 그 시각) 첫 격자에 넘긴다.
    t = np.array([0.0, 7_000.0, 95_000.0])
    inc = np.array([0.0, 0.0, 3.0])            # 첫 읽기는 기준, 7초 읽기는 걸음 없음, 95초에 3걸음
    d = grid_deliver_times(t, inc, 0, 200_000, 10_000)
    # 격자: 0,10,...,60 → 60초에 마지막 새 걸음(시작)에서 60초라 30초 간격 → 90, 120 …
    assert d.tolist() == [0.0, 10_000.0, 120_000.0]


def test_격자에서는_걸음_예산이_그_걸음을_넘긴_격자_시각에_깨운다(tmp_path):
    # 1초에 1걸음, 41걸음째(41초)에 예산을 넘지만 10초 격자에서는 50초 격자에 넘어가 그때 잰다.
    gps = [gps_row(T0 + k * 1000, k * 0.75, 0) for k in range(200)]
    steps = [[T0 + k * 1000, "count", k] for k in range(200)]
    ss = _session(tmp_path, gps, steps=steps, end_s=60)
    assert ss.data_start_ms == T0
    acts = actions_for("fixed")
    q = np.zeros((N_STATES, len(acts)))
    a = acts.index((600, 35.0))
    assert [int(ss.gps_t[i] - T0) for i in run_episode(ss, q, "fixed", 0.0, fixed_action=a).fixes] == [0, 41_000]
    gs = with_os_grid(ss, 10_000)
    assert gs.grid_ms == 10_000 and ss.deliver_t is None       # 원래 세션은 그대로
    assert [int(gs.gps_t[i] - T0) for i in run_episode(gs, q, "fixed", 0.0, fixed_action=a).fixes] == [0, 50_000]
    # 최근 60초 걸음은 읽기 시각으로 센다: 45초 격자 전이라도 읽은 걸음 수는 그대로
    assert gs.cum_read_at(T0 + 45_000) == 45 and gs.cum_at(T0 + 45_000) == 40


def test_격자_간격은_옵션_이름표에_남고_되돌릴_수_있다():
    o = Options(extra=("since",), reward="square", retry=True, grid_s=15)
    assert o.tag == "since+square+retry+grid15"
    assert options_from_tag(o.tag) == o


def test_표_더하기는_있는_표를_그대로_두고_같은_이름은_거절한다(tmp_path):
    o = Options(extra=("since",), retry=True, grid_s=30)
    out = tmp_path / "q_tables.dart"
    q = np.zeros((o.n_states, len(actions_for("fixed"))))
    export_dart([("a", "fixed", 0.7, q, o)], out)
    before = out.read_text(encoding="utf-8")
    export_dart([("b", "fixed", 1.0, q, o)], out, append=True)
    text = out.read_text(encoding="utf-8")
    assert before[before.index("  'a': QTable("):before.rindex("};")] in text
    assert text.index("'a': QTable(") < text.index("'b': QTable(") and text.rstrip().endswith("};")
    with pytest.raises(ValueError):
        export_dart([("a", "fixed", 0.7, q, o)], out, append=True)


def test_격자_간격이_음수면_거절하고_빈_센서_파일은_빈_기록으로_본다(tmp_path):
    with pytest.raises(ValueError):
        grid_deliver_times(np.array([0.0]), np.array([0.0]), 0, 10_000, -5_000)
    with pytest.raises(SystemExit):
        main(["--loso", "--grid", "-1"])
    gps = [gps_row(T0 + k * 1000, k, 0) for k in range(10)]
    d = make_session(tmp_path, gps=gps, meta={"startedAt": None, "endedAt": None})
    write_csv(d / "os_steps.csv", ["t_ms", "kind", "value"], [[T0 - 500, "count", 0]])
    (d / "battery.csv").write_bytes(b"")                     # 0바이트
    write_csv(d / "activity.csv", ["type"], [["STILL"]])    # t_ms 열 없음
    assert data_range_ms(d) == (T0 - 500, T0 + 9_000)
    assert load_sim_session(d).data_start_ms == T0 - 500


def test_export_json_bundle(tmp_path):
    o = Options(extra=("since",), retry=True)
    q = np.zeros((o.n_states, len(actions_for("fixed"))))
    q[:, 5] = 1.0
    out = tmp_path / "b.json"
    export_json([("a", "fixed", 0.7, q, o), ("b", "fixed", 1.0, q, o)], out, default="a", low="b", version="v1")
    data = json.loads(out.read_text(encoding="utf-8"))
    assert (data["version"], data["default"], data["low"]) == ("v1", "a", "b")
    t = data["tables"]["a"]
    assert t["budgetsM"] == [35.0, 50.0, 75.0, None]
    assert t["waitsS"] == [15, 30, 60, 120, 300, 600]
    assert t["actions"] == [5] * o.n_states
    assert t["extra"] == ["since"] and t["retry"] is True and t["lam"] == 0.7


def test_export_json_rejects_missing_default(tmp_path):
    o = Options()
    q = np.zeros((o.n_states, len(actions_for("fixed"))))
    with pytest.raises(ValueError):
        export_json([("a", "fixed", 0.7, q, o)], tmp_path / "b.json", default="zz")
