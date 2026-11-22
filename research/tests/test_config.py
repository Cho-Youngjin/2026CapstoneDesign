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
    assert all(s["use"] in {"pilot", "eval", "battery"} for s in load_sessions(exp.sessions_file))
    assert any(r.policy == "step_budget" and r.detector == "os" and r.os_grid_ms == 5000 for r in exp.runs)
    # 걸음 확인 적응 간격(2026-11-22)과 같은 조건의 재생도 하나 있다
    adaptive = [r for r in exp.runs if r.os_grid_idle_ms]
    assert [(r.policy, r.detector, r.params, r.os_grid_ms, r.os_grid_idle_ms, r.os_grid_idle_after_ms)
            for r in adaptive] == [("step_budget", "os", (("e_m", "50"),), 5000, 30000, 60000)]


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


def test_overrides(tmp_path):
    exp = load_experiment(RESEARCH / "experiments.yaml", data_dir=tmp_path / "d", results_dir=tmp_path / "r")
    assert exp.data_dir == tmp_path / "d" and exp.results_dir == tmp_path / "r"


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
