from pathlib import Path

import pytest

from analysis.config import expand_runs, load_experiment, load_sessions
from analysis.replay import RunSpec

RESEARCH = Path(__file__).resolve().parents[1]


def test_expand_runs_grid_and_dedup():
    runs = expand_runs([
        {"policy": "step_budget", "detector": ["os", "adaptive"], "params": {"e_m": [25, 50], "use_steps": False}},
        {"policy": "fixed_1m", "ttff": [0, 5]},
        {"policy": "fixed_1m"},                               # 앞과 같은 조합은 한 번만
    ], default_ttff=0)
    assert len(runs) == 4 + 2
    assert runs[0] == RunSpec("step_budget", "os", (("e_m", "25"), ("use_steps", "false")), (), 0.0, ())
    assert [r.ttff for r in runs[4:]] == [0.0, 5.0]


def test_load_sessions_validates(tmp_path):
    p = tmp_path / "s.yaml"
    p.write_text("sessions:\n  - {id: a, use: pilot}\n  - {id: b, use: eval, course: x}\n", encoding="utf-8")
    assert [s["use"] for s in load_sessions(p)] == ["pilot", "eval"]
    p.write_text("sessions:\n  - {id: h, use: holdout}\n", encoding="utf-8")
    assert [s["use"] for s in load_sessions(p)] == ["holdout"]
    p.write_text("sessions:\n  - {id: a, use: test}\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_sessions(p)
    p.write_text("sessions:\n  - {id: a, use: pilot}\n  - {id: a, use: eval}\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_sessions(p)


def test_load_sessions_until(tmp_path):
    p = tmp_path / "s.yaml"
    p.write_text("sessions:\n  - {id: a, use: battery, until: '2026-11-17T17:12:30+09:00'}\n  - {id: b, use: battery}\n",
                 encoding="utf-8")
    a, b = load_sessions(p)
    assert a["until_ms"] == 1794903150000 and b["until_ms"] is None and a["still_until_ms"] is None
    # 시간대 없는 시각은 PC 시간대로 읽혀 엉뚱하게 잘릴 수 있어 받지 않는다
    p.write_text("sessions:\n  - {id: a, use: battery, until: '2026-11-17T17:12:30'}\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_sessions(p)


def test_load_sessions_stops(tmp_path):
    p = tmp_path / "s.yaml"
    one = "{from: '2026-11-24T17:58:00+09:00', to: '2026-11-24T18:32:00+09:00'}"
    p.write_text("sessions:\n  - {id: a, use: battery, until: '2026-11-24T18:42:00+09:00', stops: [" + one + "]}\n"
                 "  - {id: b, use: battery}\n", encoding="utf-8")
    a, b = load_sessions(p)
    assert a["stops_ms"] == [(1795510680000, 1795512720000)] and b["stops_ms"] == []


@pytest.mark.parametrize("stops", [
    "[{from: '2026-11-24T17:58:00', to: '2026-11-24T18:32:00+09:00'}]",                 # 시간대 없음
    "[{from: '2026-11-24T18:32:00+09:00', to: '2026-11-24T17:58:00+09:00'}]",           # 거꾸로
    "[{from: '2026-11-24T17:58:00+09:00'}]",                                            # 끝이 없음
    "[{from: '2026-11-24T17:58:00+09:00', to: '2026-11-24T18:50:00+09:00'}]",           # until을 넘음
    "[{from: '2026-11-24T18:00:00+09:00', to: '2026-11-24T18:20:00+09:00'},"
    " {from: '2026-11-24T18:10:00+09:00', to: '2026-11-24T18:30:00+09:00'}]",           # 겹침
])
def test_load_sessions_rejects_bad_stops(tmp_path, stops):
    p = tmp_path / "s.yaml"
    p.write_text("sessions:\n  - {id: a, use: battery, until: '2026-11-24T18:42:00+09:00', stops: " + stops + "}\n",
                 encoding="utf-8")
    with pytest.raises(ValueError):
        load_sessions(p)


def test_load_sessions_scene(tmp_path):
    p = tmp_path / "s.yaml"
    p.write_text("sessions:\n  - {id: a, use: battery, scene: home}\n  - {id: b, use: battery}\n", encoding="utf-8")
    a, b = load_sessions(p)
    assert a["scene"] == "home" and b["scene"] is None
    # 오타는 조용히 통과하면 통학 평균에 섞이므로 멈춘다
    p.write_text("sessions:\n  - {id: a, use: battery, scene: hom}\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_sessions(p)


def test_load_sessions_gps_leak(tmp_path):
    p = tmp_path / "s.yaml"
    p.write_text("sessions:\n  - {id: a, use: battery, gps_leak: full}\n  - {id: b, use: battery}\n", encoding="utf-8")
    a, b = load_sessions(p)
    assert a["gps_leak"] == "full" and b["gps_leak"] is None
    # 오타(true 등)는 조용히 통과하면 오염된 회차가 요약에 섞이므로 멈춘다
    p.write_text("sessions:\n  - {id: a, use: battery, gps_leak: true}\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_sessions(p)


def test_repo_config_files_load():
    exp = load_experiment(RESEARCH / "experiments.yaml")
    assert exp.sessions_file == RESEARCH / "sessions.yaml"
    assert exp.data_dir == RESEARCH / "data" / "sessions"
    assert exp.truth_max_accuracy_m == 20
    assert {m["name"] for m in exp.reconstruct["methods"]} >= {"straight", "osrm_match_radius", "hmm_steps"}
    assert exp.tune["betas"] == [2, 5, 10, 20, 50] and exp.tune["sigmas"] == [3, 5, 10]
    assert any(r.policy == "step_budget" and r.detector == "adaptive" for r in exp.runs)
    assert all(s["use"] in {"pilot", "eval", "battery", "holdout"} for s in load_sessions(exp.sessions_file))
    assert any(r.policy == "step_budget" and r.detector == "os" and r.os_grid_ms == 5000 for r in exp.runs)
    assert exp.energy["regime"] == "sleep" and exp.energy["min_support"] == 2      # 배터리 추정 모델(2026-11-21)
    assert exp.stats["targets"] == ["step_budget[os] e_m=50", "step_budget[os] e_m=50 stride_learn=true"]
    labels = {r.label for r in exp.runs}                                            # 보폭 학습(2026-11-21)
    assert {exp.stride["fixed_run"], exp.stride["learn_run"], exp.stride["fallback_run"]} <= labels
    assert set(exp.energy["plot_extra_runs"]) <= labels
    assert exp.battery["dumps"] == RESEARCH / "data"                                # 수면 회차의 전하량 이력(2026-11-24)
    # 걸음 확인 적응 간격(2026-11-22)과 같은 조건의 재생: D와 새 D(탈것 최소 간격 30초, 5507b0b)
    adaptive = [r for r in exp.runs if r.os_grid_idle_ms]
    assert [(r.policy, r.detector, r.params, r.os_grid_ms, r.os_grid_idle_ms, r.os_grid_idle_after_ms)
            for r in adaptive] == [("step_budget", "os", (("e_m", "50"),), 5000, 30000, 60000),
                                   ("step_budget", "os", (("e_m", "50"), ("vehicle_gap_s", "30")), 5000, 30000, 60000)]


def test_holdout_config_matches_freeze():
    """사전 고정 평가 설정(docs/research/q-table-freeze.md): holdout만, ttff 0, Q 고정 표 대 B·D·새 D."""
    exp = load_experiment(RESEARCH / "experiments_holdout.yaml")
    assert exp.uses == ["holdout"] and exp.battery["use"] == []
    assert all(r.ttff == 0 for r in exp.runs)
    main = [r for r in exp.runs if not r.os_grid_ms]
    assert {r.label for r in main} == {"fixed_30s", "step_budget[os] e_m=50",
                                       "step_budget[os] e_m=50 vehicle_gap_s=30",
                                       "q_table[os] table=fixed_since_sq_retry_l0.7_e5"}
    # 2026-12-04 holdout을 받은 뒤·결과를 보기 전에 더한 추가 비교(q-table-freeze.md). 주 비교와 통계 대상은 그대로다.
    extra = [r for r in exp.runs if r.os_grid_ms]
    assert {r.label for r in extra} == {"q_table[os] table=fixed_since_sq_retry_l0.7_e5 grid=5s/30s@60s",
                                        "q_table[os] table=fixed_since_sq_retry_grid30_l0.7_e5 grid=30s/30s@60s"}
    assert exp.stats["targets"] == ["q_table[os] table=fixed_since_sq_retry_l0.7_e5"]
    assert exp.stats["use"] == ["holdout"]


def test_token_env_overrides_yaml(tmp_path, monkeypatch):
    cfg = tmp_path / "e.yaml"
    cfg.write_text("reconstruct:\n  token: from-yaml\n", encoding="utf-8")
    monkeypatch.delenv("TF_TOKEN", raising=False)
    assert load_experiment(cfg).reconstruct["token"] == "from-yaml"
    monkeypatch.setenv("TF_TOKEN", "from-env")
    assert load_experiment(cfg).reconstruct["token"] == "from-env"
    monkeypatch.delenv("TF_TOKEN")
    cfg.write_text("reconstruct: {}\n", encoding="utf-8")
    assert load_experiment(cfg).reconstruct["token"] == "dev-fake-token"


def test_battery_dumps_folder_is_optional_and_relative_to_the_file(tmp_path):
    cfg = tmp_path / "e.yaml"
    cfg.write_text("battery: {align_steps: true}\n", encoding="utf-8")
    assert load_experiment(cfg).battery["dumps"] is None
    cfg.write_text("battery: {dumps: d}\n", encoding="utf-8")
    assert load_experiment(cfg).battery["dumps"] == tmp_path / "d"


def test_server_url_env_overrides_yaml(tmp_path, monkeypatch):
    # 이 PC는 Windows가 9090을 예약할 때가 있어 다른 포트로 띄운 서버를 yaml을 고치지 않고 가리킨다.
    cfg = tmp_path / "e.yaml"
    cfg.write_text("reconstruct:\n  server_url: http://localhost:9090\n", encoding="utf-8")
    monkeypatch.delenv("TF_SERVER_URL", raising=False)
    assert load_experiment(cfg).reconstruct["server_url"] == "http://localhost:9090"
    monkeypatch.setenv("TF_SERVER_URL", "http://localhost:18090")
    assert load_experiment(cfg).reconstruct["server_url"] == "http://localhost:18090"


def test_osrm_url_for_road_truth(tmp_path, monkeypatch):
    cfg = tmp_path / "e.yaml"
    cfg.write_text("reconstruct: {}\n", encoding="utf-8")
    monkeypatch.delenv("TF_OSRM_URL", raising=False)
    assert load_experiment(cfg).reconstruct["osrm_url"] == "http://localhost:5001"
    monkeypatch.setenv("TF_OSRM_URL", "http://localhost:5555")
    assert load_experiment(cfg).reconstruct["osrm_url"] == "http://localhost:5555"


def test_overrides(tmp_path):
    exp = load_experiment(RESEARCH / "experiments.yaml", data_dir=tmp_path / "d", results_dir=tmp_path / "r")
    assert exp.data_dir == tmp_path / "d" and exp.results_dir == tmp_path / "r"


def test_energy_block_is_optional_and_validated(tmp_path):
    cfg = tmp_path / "e.yaml"
    cfg.write_text("stats: {target: a}\n", encoding="utf-8")
    exp = load_experiment(cfg)
    assert exp.energy is None                       # 블록이 없으면 배터리 추정 모델을 돌리지 않는다
    assert exp.stats["targets"] == ["a"]
    cfg.write_text("energy: {min_hours: 0.5, plot_extra_runs: [x]}\nstats: {target: [a, b]}\n", encoding="utf-8")
    exp = load_experiment(cfg)
    assert exp.energy == {"regime": "sleep", "min_hours": 0.5, "min_support": 2, "bootstrap": 2000, "seed": 0,
                          "plot_extra_runs": ["x"]}
    assert exp.stats["targets"] == ["a", "b"]       # 제안 방식이 여럿이면 짝 비교를 방식마다 낸다
    cfg.write_text("energy: {regime: deep}\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_experiment(cfg)
    cfg.write_text("plots: false\n", encoding="utf-8")
    assert load_experiment(cfg).stats["targets"] == []


STRIDE_RUNS = """runs:
  - {policy: step_budget, params: {e_m: 50, stride_learn: [false, true]}}
  - {policy: step_budget, params: {e_m: 50, stride_learn: true, stride_q: 0.9}}
"""
FIXED = "step_budget[os] e_m=50 stride_learn=false"
LEARN = "step_budget[os] e_m=50 stride_learn=true"
Q9 = "step_budget[os] e_m=50 stride_learn=true stride_q=0.9"


def _stride_cfg(tmp_path, stride: str):
    cfg = tmp_path / "e.yaml"
    cfg.write_text(f"plots: false\n{STRIDE_RUNS}stride: {stride}\n", encoding="utf-8")
    return cfg


def test_stride_block_is_optional_and_needs_three_runs(tmp_path):
    cfg = tmp_path / "e.yaml"
    cfg.write_text("plots: false\n", encoding="utf-8")
    assert load_experiment(cfg).stride is None          # 블록이 없으면 보폭 학습 표를 내지 않는다
    cfg = _stride_cfg(tmp_path, f"{{fixed_run: '{FIXED}', learn_run: '{LEARN}', fallback_run: '{Q9}'}}")
    assert load_experiment(cfg).stride == {"fixed_run": FIXED, "learn_run": LEARN, "fallback_run": Q9,
                                           "max_extra_exceed": 0.05}
    with pytest.raises(ValueError, match="fallback_run"):
        load_experiment(_stride_cfg(tmp_path, f"{{fixed_run: '{FIXED}', learn_run: '{LEARN}'}}"))


def test_stride_run_names_must_be_configured_runs(tmp_path):
    # 이름이 runs에 없으면 pilot 규칙이 조용히 '견주지 못함'으로 빠지므로, 재생을 돌리기 전에 멈춘다
    with pytest.raises(ValueError, match="no such run") as e:
        load_experiment(_stride_cfg(tmp_path, f"{{fixed_run: '{FIXED}', learn_run: '{LEARN}', "
                                              "fallback_run: 'no such run'}"))
    assert "fallback_run" in str(e.value) and FIXED in str(e.value)      # 고칠 수 있게 있는 이름을 보여 준다
    with pytest.raises(ValueError, match="fixed_run"):
        load_experiment(_stride_cfg(tmp_path, f"{{fixed_run: 'step_budget[os] e_m=50', learn_run: '{LEARN}', "
                                              f"fallback_run: '{Q9}'}}"))


@pytest.mark.parametrize("block", ["[a, b, c]", "just a string", "3"])
def test_stride_block_must_be_a_mapping(tmp_path, block):
    with pytest.raises(ValueError, match="사전"):                          # AttributeError가 아니라 알아볼 오류
        load_experiment(_stride_cfg(tmp_path, block))


@pytest.mark.parametrize("value", ["-0.01", ".nan", ".inf", "abc", "[0.1]"])
def test_stride_max_extra_exceed_must_be_finite_and_not_negative(tmp_path, value):
    names = f"fixed_run: '{FIXED}', learn_run: '{LEARN}', fallback_run: '{Q9}'"
    with pytest.raises(ValueError, match="max_extra_exceed"):
        load_experiment(_stride_cfg(tmp_path, f"{{{names}, max_extra_exceed: {value}}}"))
    assert load_experiment(_stride_cfg(tmp_path, f"{{{names}, max_extra_exceed: 0}}")).stride["max_extra_exceed"] == 0


def test_stride_run_names_must_differ(tmp_path):
    # 이름이 같으면 학습판 대 고정판을 자기 자신과 견주거나, 큰 분위수판이 학습판과 같아진다
    for names in (f"fixed_run: '{LEARN}', learn_run: '{LEARN}', fallback_run: '{Q9}'",
                  f"fixed_run: '{FIXED}', learn_run: '{LEARN}', fallback_run: '{LEARN}'",
                  f"fixed_run: '{FIXED}', learn_run: '{FIXED}', fallback_run: '{FIXED}'"):
        with pytest.raises(ValueError, match="서로 달라야"):
            load_experiment(_stride_cfg(tmp_path, f"{{{names}}}"))


def test_expand_runs_os_grid():
    runs = expand_runs([{"policy": "step_budget", "detector": "os", "params": {"e_m": 50},
                         "os_grid_ms": [0, 5000]}], default_ttff=0)
    assert [r.os_grid_ms for r in runs] == [0, 5000]
    assert expand_runs([{"policy": "fixed_1m"}], default_ttff=0)[0].os_grid_ms == 0


def test_expand_runs_os_grid_idle():
    runs = expand_runs([{"policy": "step_budget", "detector": "os", "params": {"e_m": 50}, "os_grid_ms": 5000,
                         "os_grid_idle_ms": 30000, "os_grid_idle_after_ms": 60000}], default_ttff=0)
    assert [(r.os_grid_ms, r.os_grid_idle_ms, r.os_grid_idle_after_ms) for r in runs] == [(5000, 30000, 60000)]
    plain = expand_runs([{"policy": "step_budget", "os_grid_ms": 5000}], default_ttff=0)[0]
    assert (plain.os_grid_idle_ms, plain.os_grid_idle_after_ms) == (0, 0)
    with pytest.raises(ValueError, match="os_grid_idle"):
        expand_runs([{"policy": "step_budget", "os_grid_ms": 5000, "os_grid_idle_ms": 30000}], default_ttff=0)
