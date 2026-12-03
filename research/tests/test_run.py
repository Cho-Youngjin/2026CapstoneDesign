"""run_experiment 끝까지: 가짜 재생 CLI(파일만 쓴다)와 가짜 서버로 돈다. 실제 dart·서버는 부르지 않는다."""
import json
from pathlib import Path

import pytest

from analysis.config import load_experiment
from analysis.geo import offset
from analysis.reconstruct import ServerUnavailable
from analysis.run import main, run_experiment, table_columns, write_tables
from conftest import LAT0, LNG0, T0, gps_row, make_session, write_csv


class FakeCli:
    """재생: 정답과 같은 직선 위의 점 3개(0·50·100초). steps: 걸음 10개."""

    def __init__(self):
        self.calls = []

    def replay(self, session_dir, spec, out, force=False):
        self.calls.append(("replay", spec.key))
        rows = []
        for k in (0, 50, 100):
            lat, lng = offset(LAT0, LNG0, k, 0)
            rows.append([T0 + k * 1000, lat, lng, 5.0, 10, "walking", "single"])
        write_csv(out / "fixes.csv", ["t_ms", "lat", "lng", "accuracy_m", "steps_since_prev", "state", "kind"], rows)
        write_csv(out / "stays.csv", ["arrive_ms", "leave_ms", "lat", "lng", "n_points"], [])
        (out / "summary.json").write_text(json.dumps({"total_fixes": 3, "fixes_per_hour": 108.0, "gps_on_s": 3.0,
                                                      "duration_s": 100.0}))
        return out

    def steps(self, session_dir, detector, out, detector_params=(), force=False):
        write_csv(out / "steps.csv", ["t_ms", "total_steps"], [[T0 + k * 1000, k + 1] for k in range(10)])
        write_csv(out / "step_states.csv", ["t_ms", "state", "cadence_hz"], [[T0, "walking", 1.0]])
        (out / "step_summary.json").write_text(json.dumps({
            "detector_id": detector, "total_steps": 10, "start_ms": T0, "end_ms": T0 + 100_000,
            "count_intervals": [{"start_ms": T0, "end_ms": T0 + 9000, "manual_steps": 8, "detected_steps": 10,
                                 "error_pct": 25.0}], "vehicle_intervals": []}))
        return out


class FakeClient:
    """straight는 북쪽 10m 평행선, osrm_match_radius는 모두 fallback(OSRM 꺼짐 흉내), hmm_steps는 서버 끊김."""

    def __init__(self):
        self.unavailable = False

    def reconstruct(self, fixes, stays, method, hmm=None):
        if method == "hmm_steps":
            raise ServerUnavailable("refused")
        a, b = offset(LAT0, LNG0, 0, 10), offset(LAT0, LNG0, 100, 10)
        return [{"kind": "walk", "coords": [{"lat": a[0], "lng": a[1]}, {"lat": b[0], "lng": b[1]}],
                 "fallback": method != "straight"}]


@pytest.fixture
def experiment(tmp_path):
    data = tmp_path / "data"
    make_session(data, "p1", gps=[gps_row(T0 + k * 1000, k, 0) for k in range(101)])
    make_session(data, "b1", battery=[[T0, 3_700_000, -150, 88, 30, 0], [T0 + 1_800_000, 3_696_300, -150, 88, 30, 0],
                                      [T0 + 3_600_000, 3_692_600, -150, 88, 30, 0]],
                 meta={"mode": "policy", "policy": {"policyId": "fixed_1m", "detectorId": "os"}})
    (tmp_path / "sessions.yaml").write_text(
        "sessions:\n  - {id: p1, use: pilot}\n  - {id: b1, use: battery}\n  - {id: gone, use: eval}\n",
        encoding="utf-8")
    (tmp_path / "experiments.yaml").write_text("""
sessions: sessions.yaml
data_dir: data
results_dir: results
runs:
  - policy: fixed_1m
step_detectors: [os]
truth: {min_hop_m: 0}
reconstruct:
  enabled: true
  methods: [straight, osrm_match_radius, hmm_steps]
plots: false
""", encoding="utf-8")
    return load_experiment(tmp_path / "experiments.yaml")


def test_run_experiment_end_to_end_with_fakes(experiment):
    cli = FakeCli()
    t = run_experiment(experiment, cli, FakeClient())
    p = t["path_metrics"].set_index("method")
    # local_straight: 점이 정답 직선 위 → 0m. straight: 10m 평행선 → 10m
    assert list(p.index) == ["local_straight", "straight"]
    assert p.loc["local_straight", "mean_m"] == pytest.approx(0.0, abs=0.01)
    assert p.loc["straight", "p95_m"] == pytest.approx(10.0, abs=0.01)
    assert p.loc["straight", "fixes_per_hour"] == 108.0
    reasons = " ".join(t["skipped"]["reason"])
    assert "fallback" in reasons and "refused" in reasons and "폴더 없음" in reasons
    assert t["stay_metrics"]["stays_detected"].tolist() == [0]
    assert t["step_metrics"]["count_error_pct"].tolist() == [25.0]
    assert t["step_counts_by_carry"]["carry"].tolist() == ["hand"]
    assert t["battery_runs"]["method"].tolist() == ["fixed_1m"]
    assert t["battery_summary"]["mah_per_h_mean"].iloc[0] == pytest.approx(7.4)
    write_tables(t, experiment.results_dir)
    assert (experiment.results_dir / "path_metrics.csv").exists()


def test_sleep_runs_are_measured_from_the_dumps_folder(experiment):
    # 수면 회차는 battery.dumps 폴더의 batterystats 이력(전하량 갱신 시각)으로 잰다. T0 = 2026-11-09 21:00 KST 무렵.
    from datetime import datetime, timedelta, timezone
    root = experiment.data_dir.parent
    rows = [[T0, 3_700_000, -150, 88, 30, 0], [T0 + 1_800_000, 3_696_300, -150, 88, 30, 0],
            [T0 + 3_600_000, 3_692_600, -150, 88, 30, 0]]
    make_session(experiment.data_dir, "b1", battery=rows,
                 meta={"mode": "policy", "cpu": {"mode": "sleep"}, "policy": {"policyId": "fixed_1m", "detectorId": "os"}})
    kst = timezone(timedelta(hours=9))
    lines = [f"  {datetime.fromtimestamp((T0 + k * 600_000) / 1000, kst):%m-%d %H:%M:%S}.000 090 charge={3700 - 4 * k}"
             for k in range(7)]
    (root / "dumps").mkdir()
    (root / "dumps" / "batterystats-x.txt").write_text("Battery History:\n" + "\n".join(lines) + "\n", encoding="utf-8")
    cfg = root / "experiments.yaml"
    cfg.write_text(cfg.read_text(encoding="utf-8") + "battery: {dumps: dumps}\n", encoding="utf-8")
    t = run_experiment(load_experiment(cfg), FakeCli(), client=None)
    r = t["battery_runs"].iloc[0]
    assert r["mah_source"] == "gauge" and r["hours"] == pytest.approx(1.0) and r["mah_per_h"] == pytest.approx(24.0)
    assert t["battery_summary"]["n_gauge"].tolist() == [1]


def test_stops_in_the_session_list_are_left_out_of_the_battery_rate(experiment):
    from datetime import datetime, timedelta, timezone
    M = 60_000
    iso = lambda k: datetime.fromtimestamp((T0 + k * M) / 1000, timezone(timedelta(hours=9))).isoformat()
    # 10분마다 10, 10, 1, 1, 10, 10 mAh. 20~40분은 중간 체류
    charge, rows = 3_700_000, []
    for k, used in enumerate([0, 10_000, 10_000, 1_000, 1_000, 10_000, 10_000]):
        charge -= used
        rows.append([T0 + k * 10 * M, charge, -150, 88, 30, 0])
    make_session(experiment.data_dir, "b1", battery=rows,
                 meta={"mode": "policy", "policy": {"policyId": "fixed_1m", "detectorId": "os"}})
    exp = _rewrite_sessions(experiment, "sessions:\n  - {id: b1, use: battery, stops: [{from: '%s', to: '%s'}]}\n"
                            % (iso(20), iso(40)))
    r = run_experiment(exp, FakeCli(), client=None)["battery_runs"].iloc[0]
    # 계단 맞춤: 앞 구간 10~20분, 뒤 구간 50~60분 → 20 mAh ÷ 20분
    assert r["mah_per_h"] == pytest.approx(60.0) and r["hours"] == pytest.approx(20 / 60)


def test_scene_runs_are_summarized_apart_from_commute_runs(experiment):
    rows = [[T0, 3_700_000, -150, 88, 30, 0], [T0 + 1_800_000, 3_696_300, -150, 88, 30, 0],
            [T0 + 3_600_000, 3_692_600, -150, 88, 30, 0]]
    make_session(experiment.data_dir, "b2", battery=rows,
                 meta={"mode": "policy", "policy": {"policyId": "fixed_1m", "detectorId": "os"}})
    exp = _rewrite_sessions(experiment, "sessions:\n  - {id: b1, use: battery}\n  - {id: b2, use: battery, scene: home}\n")
    t = run_experiment(exp, FakeCli(), client=None)
    assert t["battery_runs"]["method"].tolist() == ["fixed_1m", "fixed_1m @home"]
    assert t["battery_summary"]["method"].tolist() == ["fixed_1m", "fixed_1m @home"]
    assert t["battery_summary"]["n"].tolist() == [1, 1]


def test_road_truth_columns_come_from_the_matcher(experiment):
    # 도로가 정답보다 북쪽 10m에 있다고 흉내 낸다. straight 복원(북쪽 10m 평행선)은 도로 정답과 0m가 된다.
    def matcher(points):
        return [dict(zip(("lat", "lng"), offset(p["lat"], p["lng"], 0, 10))) for p in points]

    t = run_experiment(experiment, FakeCli(), FakeClient(), matcher=matcher)
    p = t["path_metrics"].set_index("method")
    assert p.loc["straight", "road_p95_m"] == pytest.approx(0.0, abs=0.01)
    assert p.loc["local_straight", "road_p95_m"] == pytest.approx(10.0, abs=0.01)
    assert p.loc["straight", "road_matched_share"] == pytest.approx(1.0)
    assert (experiment.results_dir / "road_truth" / "p1.csv").exists()
    # 도로에 못 닿으면 그 세션은 road_ 열만 비우고 건너뛴 이유를 남긴다
    from analysis.road_truth import RoadTruthUnavailable

    def down(points):
        raise RoadTruthUnavailable("꺼짐")
    t = run_experiment(experiment, FakeCli(), FakeClient(), force=True, matcher=down)
    assert t["path_metrics"]["road_p95_m"].isna().all()
    assert "road_truth" in t["skipped"]["what"].tolist()


def test_run_without_server_reports_local_only(experiment):
    t = run_experiment(experiment, FakeCli(), client=None)
    assert t["path_metrics"]["method"].tolist() == ["local_straight"]


def test_reconstruct_cache_is_reused(experiment):
    client = FakeClient()
    run_experiment(experiment, FakeCli(), client)
    cache = experiment.results_dir / "recon" / "p1" / "fixed_1m-os-ttff0" / "straight.json"
    assert cache.exists()
    client.reconstruct = lambda *a, **k: pytest.fail("캐시가 있으면 서버를 부르지 않는다")
    experiment.reconstruct["methods"] = [{"name": "straight", "method": "straight", "hmm": None}]
    t = run_experiment(experiment, FakeCli(), client)
    assert "straight" in t["path_metrics"]["method"].tolist()


def test_main_with_no_reconstruct(experiment, monkeypatch, capsys):
    import analysis.run as run_mod
    monkeypatch.setattr(run_mod, "DartCli", lambda *a, **k: FakeCli())
    code = main(["--config", str(experiment.base / "experiments.yaml"), "--no-reconstruct", "--no-plots"])
    assert code == 0
    assert "local_straight" in capsys.readouterr().out


def _rewrite_sessions(experiment, text):
    experiment.sessions_file.write_text(text, encoding="utf-8")
    return load_experiment(experiment.base / "experiments.yaml")


def test_end_to_end_columns_match_fixed_headers(experiment):
    """빈 표에 쓰는 고정 머리줄(table_columns)이 실제 행의 열과 같아야 한다 — 어긋나면 빈 표와 찬 표의 열이 달라진다."""
    t = run_experiment(experiment, FakeCli(), FakeClient())
    for name, cols in table_columns().items():
        assert list(t[name].columns) == cols, name


def test_broken_session_does_not_abort_batch(experiment, tmp_path):
    data = tmp_path / "data"
    make_session(data, "badmeta", gps=[gps_row(T0 + k * 1000, k, 0) for k in range(5)])
    (data / "badmeta" / "meta.json").write_text("{bad", encoding="utf-8")
    make_session(data, "badbat", battery=[[T0, 1, 1, 1, 1, 0]])
    (data / "badbat" / "meta.json").write_text("{bad", encoding="utf-8")
    make_session(data, "nosummary", gps=[gps_row(T0 + k * 1000, k, 0) for k in range(5)])
    exp = _rewrite_sessions(experiment, "sessions:\n  - {id: badmeta, use: pilot}\n  - {id: badbat, use: battery}\n"
                                        "  - {id: nosummary, use: pilot}\n  - {id: p1, use: pilot}\n")

    class BrokenSummaryCli(FakeCli):
        def replay(self, session_dir, spec, out, force=False):
            super().replay(session_dir, spec, out, force)
            if Path(session_dir).name == "nosummary":
                (out / "summary.json").write_text("{not json", encoding="utf-8")
            return out

    t = run_experiment(exp, BrokenSummaryCli(), client=None)
    # 망가진 세션은 skipped로 가고, 멀쩡한 p1은 끝까지 돌아 지표가 나온다
    assert set(t["skipped"]["session"]) >= {"badmeta", "badbat", "nosummary"}
    assert set(t["path_metrics"]["session"]) == {"p1"}
    assert "p1" in t["step_metrics"]["session"].tolist()


def test_metric_error_is_isolated(experiment, monkeypatch):
    import analysis.run as run_mod
    real = run_mod.path_metrics
    calls = {"n": 0}

    def flaky(*a, **k):
        calls["n"] += 1
        if calls["n"] == 1:
            raise ValueError("지표 오류")
        return real(*a, **k)

    monkeypatch.setattr(run_mod, "path_metrics", flaky)
    t = run_experiment(experiment, FakeCli(), FakeClient())
    assert "지표 오류" in " ".join(t["skipped"]["reason"])
    assert "straight" in t["path_metrics"]["method"].tolist()      # 첫 방법이 실패해도 다음 방법은 돈다


class CountingClient:
    def __init__(self, fallback):
        self.fallback, self.calls = fallback, []

    def reconstruct(self, fixes, stays, method, hmm=None):
        self.calls.append((method, hmm))
        a, b = offset(LAT0, LNG0, 0, 10), offset(LAT0, LNG0, 100, 10)
        return [{"kind": "walk", "coords": [{"lat": a[0], "lng": a[1]}, {"lat": b[0], "lng": b[1]}],
                 "fallback": self.fallback}]


def test_all_fallback_response_is_not_cached(experiment):
    experiment.reconstruct["methods"] = [{"name": "osrm_match_radius", "method": "osrm_match_radius", "hmm": None}]
    down = CountingClient(fallback=True)
    run_experiment(experiment, FakeCli(), down)
    assert not list((experiment.results_dir / "recon").rglob("osrm_match_radius*.json"))
    # OSRM을 켠 뒤 다시 돌리면 서버를 다시 불러 진짜 결과를 받는다
    up = CountingClient(fallback=False)
    t = run_experiment(experiment, FakeCli(), up)
    assert up.calls and "osrm_match_radius" in t["path_metrics"]["method"].tolist()


def test_stale_all_fallback_cache_is_ignored(experiment):
    """수정 전 실행이 남긴 전부-fallback 캐시도 믿지 않는다."""
    experiment.reconstruct["methods"] = [{"name": "osrm_match_radius", "method": "osrm_match_radius", "hmm": None}]
    cache = experiment.results_dir / "recon" / "p1" / "fixed_1m-os-ttff0" / "osrm_match_radius.json"
    cache.parent.mkdir(parents=True)
    cache.write_text(json.dumps([{"kind": "walk", "coords": [], "fallback": True}]), encoding="utf-8")
    up = CountingClient(fallback=False)
    run_experiment(experiment, FakeCli(), up)
    assert up.calls


def test_cache_key_includes_hmm_params(experiment):
    def methods(beta):
        return [{"name": "hmm_steps", "method": "hmm_steps", "hmm": {"beta": beta}}]

    client = CountingClient(fallback=False)
    experiment.reconstruct["methods"] = methods(5)
    run_experiment(experiment, FakeCli(), client)
    run_experiment(experiment, FakeCli(), client)                  # 같은 조정값: 캐시 재사용
    assert [c[1] for c in client.calls] == [{"beta": 5}]
    experiment.reconstruct["methods"] = methods(10)
    run_experiment(experiment, FakeCli(), client)                  # 조정값이 바뀌면 다시 받는다
    assert [c[1] for c in client.calls] == [{"beta": 5}, {"beta": 10}]


def test_empty_tables_keep_fixed_headers(experiment, monkeypatch):
    import pandas as pd
    import analysis.run as run_mod
    monkeypatch.setattr(run_mod, "DartCli", lambda *a, **k: FakeCli())
    code = main(["--config", str(experiment.base / "experiments.yaml"), "--no-reconstruct", "--no-plots",
                 "--session", "gone"])
    assert code == 0
    for name, cols in table_columns().items():
        df = pd.read_csv(experiment.results_dir / f"{name}.csv")
        assert df.empty and list(df.columns) == cols, name
    assert "mean_m" in pd.read_csv(experiment.results_dir / "path_metrics.csv").columns
    assert "mah_per_h" in pd.read_csv(experiment.results_dir / "battery_runs.csv").columns


def test_unknown_session_id_is_an_error(experiment, monkeypatch, capsys):
    import analysis.run as run_mod
    monkeypatch.setattr(run_mod, "DartCli", lambda *a, **k: FakeCli())
    with pytest.raises(SystemExit) as e:
        main(["--config", str(experiment.base / "experiments.yaml"), "--no-reconstruct", "--no-plots",
              "--session", "typo"])
    assert e.value.code != 0
    assert "typo" in capsys.readouterr().err


def test_help_mentions_cwd_relative_dirs(capsys):
    with pytest.raises(SystemExit):
        main(["--help"])
    out = " ".join(capsys.readouterr().out.split())
    assert out.count("현재 디렉터리 기준") >= 2


class EnergyCli(FakeCli):
    """FakeCli에 actions.csv(단발 요청 3번)와 summary.json의 시작·끝 시각을 더한다 — 배터리 추정 모델이 특징값을 센다."""

    def replay(self, session_dir, spec, out, force=False):
        super().replay(session_dir, spec, out, force)
        write_csv(out / "actions.csv", ["t_ms", "action", "args"],
                  [[T0 + k * 1000, "request_fix", "timeout_ms=15000"] for k in (0, 50, 99)])
        summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
        summary.update(start_ms=T0, end_ms=T0 + 100_000)
        (out / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
        return out


def _with_energy(experiment, regime):
    """fixture에 energy 블록을 더하고, 배터리 회차 b1(30~60분을 잰다)에 단발 요청 한 번(35분)을 남긴다."""
    cfg = experiment.base / "experiments.yaml"
    cfg.write_text(cfg.read_text(encoding="utf-8") + f"energy: {{regime: {regime}, min_support: 1, bootstrap: 20}}\n"
                   "stats: {target: fixed_1m, use: [pilot]}\n", encoding="utf-8")
    b1 = experiment.data_dir / "b1"
    write_csv(b1 / "actions.csv", ["t_ms", "action", "args"], [[T0 + 35 * 60_000, "request_fix", "timeout_ms=15000"]])
    write_csv(b1 / "fixes.csv", ["t_ms", "lat", "lng", "accuracy_m", "steps_since_prev", "state", "kind"], [])
    return load_experiment(cfg)


def test_energy_tables_only_when_configured(experiment):
    t = run_experiment(experiment, EnergyCli(), client=None)
    assert not any(name.startswith("energy") for name in t)


def test_energy_model_end_to_end_with_fakes(experiment):
    exp = _with_energy(experiment, "awake")
    t = run_experiment(exp, EnergyCli(), client=None)
    runs = t["energy_runs"].set_index("session")
    assert bool(runs.loc["b1", "used"]) and runs.loc["b1", "requests_per_h"] == pytest.approx(2.0)   # 1번 ÷ 0.5h
    est = t["energy_estimates"]
    assert est["run"].tolist() == ["fixed_1m"] and est["requests_per_h"].tolist() == [pytest.approx(108.0)]
    # 시간당 2회 측위는 상수항에 묻히고(7.4 mAh/h), 시간당 108회인 재생은 측위 1회 비용을 몰라 추정하지 않는다
    assert t["energy_fit"].set_index("term").loc["base", "coef"] == pytest.approx(7.4)
    assert est["reason"].tolist() == ["unidentified:requests"]
    assert t["energy_summary"]["status"] == "fitted" and t["energy_summary"]["n_runs"] == 1
    assert t["energy_summary"]["condition"] == pytest.approx(1.0) and t["energy_summary"]["weak"] is False
    write_tables(t, exp.results_dir)
    written = json.loads((exp.results_dir / "energy_summary.json").read_text(encoding="utf-8"))
    assert written["n_runs"] == 1 and written["at_bound"] == [] and written["weak"] is False
    assert (exp.results_dir / "energy_policy.csv").exists()


def test_write_tables_json_turns_nan_into_null(tmp_path):
    write_tables({"s": {"a": float("nan"), "b": [1.5, float("inf")], "c": {"d": None}}}, tmp_path)
    text = (tmp_path / "s.json").read_text(encoding="utf-8")
    assert "NaN" not in text and "Infinity" not in text      # 표준 JSON만 쓴다
    assert json.loads(text) == {"a": None, "b": [1.5, None], "c": {"d": None}}


def test_energy_without_runs_of_the_regime_says_why(experiment):
    from analysis.run import energy_line
    exp = _with_energy(experiment, "sleep")
    t = run_experiment(exp, EnergyCli(), client=None)
    assert t["energy_summary"]["status"] == "no_runs"
    assert t["energy_runs"]["why_not"].tolist() == ["regime:awake"]      # b1은 cpu가 없는 깨움 체제 회차다
    assert set(t["energy_estimates"]["reason"]) == {"no_fit"}
    assert "추정하지 않음" in energy_line(t["energy_summary"])


def test_energy_line_warns_about_weak_identification():
    from analysis.run import energy_line
    base = {"status": "fitted", "regime": "sleep", "n_runs": 4, "coef": {"base": 39.8, "requests": 0.0},
            "loo_n": 0, "loo_total": 4, "condition": 3.8, "weak": False, "at_bound": []}
    assert "주의" not in energy_line(base)                                    # 문제가 없으면 한 줄 그대로다
    line = energy_line({**base, "condition": 275.04, "weak": True, "at_bound": ["requests"]})
    assert "주의" in line and "조건수 275" in line and "계수가 0에 걸린 항: requests" in line


def test_energy_line_uses_the_model_weak_threshold(monkeypatch):
    from analysis import energy_model
    from analysis.run import energy_line
    weak = {"status": "fitted", "regime": "sleep", "n_runs": 4, "coef": {"base": 39.8}, "loo_n": 0, "loo_total": 4,
            "condition": 275.04, "weak": True, "at_bound": []}
    assert "조건수 275 > 30" in energy_line(weak)
    monkeypatch.setattr(energy_model, "WEAK_CONDITION", 12.0)         # 기준을 바꾸면 콘솔 문구도 따라간다
    assert "조건수 275 > 12" in energy_line(weak)


def test_energy_run_without_actions_is_skipped_visibly_and_keeps_its_battery_row(experiment):
    exp = _with_energy(experiment, "awake")
    before = run_experiment(exp, EnergyCli(), client=None)["battery_runs"].copy()
    (exp.data_dir / "b1" / "actions.csv").unlink()
    t = run_experiment(exp, EnergyCli(), client=None)
    skipped = t["skipped"]
    row = skipped[(skipped["session"] == "b1") & (skipped["what"] == "energy")]
    assert len(row) == 1 and "actions.csv 없음" in row.iloc[0]["reason"]
    assert t["battery_runs"].equals(before)                              # 배터리 지표 행은 그대로다
    runs = t["energy_runs"].set_index("session")
    assert runs.loc["b1", "why_not"] == "no_features" and not runs.loc["b1", "used"]
    assert t["energy_summary"]["status"] == "no_runs"


def test_replay_without_actions_keeps_an_estimate_row_with_no_features(experiment):
    """특징값을 못 센 재생도 energy_estimates에 행이 남아 reason = no_features로 보인다(skipped.csv의 줄과 짝)."""
    exp = _with_energy(experiment, "awake")
    t = run_experiment(exp, FakeCli(), client=None)          # FakeCli는 actions.csv를 쓰지 않는다
    est = t["energy_estimates"]
    assert est["run"].tolist() == ["fixed_1m"] and est["session"].tolist() == ["p1"]
    assert est["reason"].tolist() == ["no_features"] and est["est_mah_per_h"].isna().all()
    assert est["requests_per_h"].isna().all()
    skipped = t["skipped"]
    assert skipped[skipped["what"] == "fixed_1m / energy"]["reason"].str.contains("actions.csv 없음").all()
    assert t["energy_policy"].set_index("run").loc["fixed_1m", "interval_reason"] == "no_features"


def test_replay_feature_error_keeps_an_estimate_row_too(experiment, monkeypatch):
    import analysis.run as run_mod
    exp = _with_energy(experiment, "awake")

    def boom(*args, **kwargs):
        raise ValueError("깨진 actions.csv")

    monkeypatch.setattr(run_mod, "replay_features", boom)
    t = run_experiment(exp, EnergyCli(), client=None)
    assert t["energy_estimates"]["reason"].tolist() == ["no_features"]
    assert t["skipped"]["reason"].str.contains("ValueError: 깨진 actions.csv").any()
    assert t["path_metrics"]["method"].tolist() == ["local_straight"]       # 경로 지표는 그대로 낸다


class PilotOnlyEnergyCli(EnergyCli):
    """평가용 세션 e1의 재생에서는 actions.csv가 없다(특징값을 못 센다). 예비용 p1은 센다."""

    def replay(self, session_dir, spec, out, force=False):
        super().replay(session_dir, spec, out, force)
        if session_dir.name == "e1":
            (out / "actions.csv").unlink()
        return out


def test_missing_eval_features_do_not_switch_the_energy_scope_to_pilot(experiment):
    """평가용 재생이 전부 특징값을 못 셌는데 행이 사라지면 policy_table이 예비용 자료로 조용히 바뀐다(그림은 평가용 오차)."""
    make_session(experiment.data_dir, "e1", gps=[gps_row(T0 + k * 1000, k, 0) for k in range(101)])
    experiment = _rewrite_sessions(experiment, "sessions:\n  - {id: p1, use: pilot}\n  - {id: b1, use: battery}\n"
                                               "  - {id: e1, use: eval}\n")
    exp = _with_energy(experiment, "awake")
    t = run_experiment(exp, PilotOnlyEnergyCli(), client=None)
    est = t["energy_estimates"].set_index("session")
    assert est.loc["e1", "reason"] == "no_features" and est.loc["p1", "reason"] != "no_features"
    pol = t["energy_policy"].set_index("run")
    assert pol.loc["fixed_1m", "scope"] == "eval" and pol.loc["fixed_1m", "interval_reason"] == "no_features"


def test_stride_tables_for_step_budget_runs(experiment):
    cfg = experiment.base / "experiments.yaml"
    text = cfg.read_text(encoding="utf-8").replace(
        "runs:\n  - policy: fixed_1m\n",
        "runs:\n  - policy: fixed_1m\n  - policy: step_budget\n    params: {e_m: 50, stride_learn: [false, true]}\n"
        "  - policy: step_budget\n    params: {e_m: 50, stride_learn: true, stride_q: 0.9}\n")
    cfg.write_text(text + "stride: {fixed_run: 'step_budget[os] e_m=50 stride_learn=false', "
                          "learn_run: 'step_budget[os] e_m=50 stride_learn=true', "
                          "fallback_run: 'step_budget[os] e_m=50 stride_learn=true stride_q=0.9'}\n",
                   encoding="utf-8")
    exp = load_experiment(cfg)
    t = run_experiment(exp, FakeCli(), client=None)
    s = t["stride_runs"]
    assert s["run"].tolist() == ["step_budget[os] e_m=50 stride_learn=false", "step_budget[os] e_m=50 stride_learn=true",
                                 "step_budget[os] e_m=50 stride_learn=true stride_q=0.9"]
    assert s["stride_learn"].tolist() == [False, True, True] and s["pairs"].tolist() == [0, 0, 0]   # 가짜 측위는 10걸음씩
    assert t["stride_choice"]["chosen_run"] == "step_budget[os] e_m=50 stride_learn=true"
    write_tables(t, exp.results_dir)
    choice = json.loads((exp.results_dir / "stride_choice.json").read_text(encoding="utf-8"))
    assert choice["pilot_sessions"] == ["p1"] and choice["pilot_pairs_learn"] == 0
    # 쌍이 없어 규칙이 견주지 못했다는 것과 사후 결정 밝힘이 결과 파일에 남는다
    assert choice["decided_by"] == "no_comparison" and "모든 세션" in choice["note"]


def test_stride_line_tells_the_rule_choice_from_the_default():
    from analysis.run import stride_line
    base = {"chosen_run": "learn", "reason": "학습판 초과율이 고정판보다 0.043 높다(≤ 0.05)", "pilot_pairs_fixed": 40,
            "pilot_pairs_learn": 38}
    rule = stride_line({**base, "decided_by": "rule"})
    assert rule.startswith("[stride] pilot 규칙으로 고른 학습판: learn") and "0.043 높다" in rule
    default = stride_line({**base, "decided_by": "no_comparison", "reason": "pilot 보행 예산 측위 쌍이 없어 견주지 못했다 — 기본 학습판",
                           "pilot_pairs_fixed": 0, "pilot_pairs_learn": 12})
    # 규칙이 골랐다고 읽히면 안 된다: 견주지 못했고 기본 학습판을 그대로 둔다는 것, 쌍 수가 보인다
    assert "견주지 못했다" in default and "고른 것이 아니라" in default and "learn" in default
    assert "고정판 0" in default and "학습판 12" in default and "규칙으로 고른" not in default


def test_force_deletes_old_cache_even_when_new_response_is_all_fallback(experiment):
    experiment.reconstruct["methods"] = [{"name": "osrm_match_radius", "method": "osrm_match_radius", "hmm": None}]
    cache = experiment.results_dir / "recon" / "p1" / "fixed_1m-os-ttff0" / "osrm_match_radius.json"
    cache.parent.mkdir(parents=True)
    cache.write_text(json.dumps([{"kind": "walk", "coords": [], "fallback": False}]), encoding="utf-8")
    up = CountingClient(fallback=True)          # 새 응답은 전부 직선 대체라 캐시에 새로 쓰지 않는다
    run_experiment(experiment, FakeCli(), up, force=True)
    assert up.calls and not cache.exists()      # 그래도 묵은 캐시는 남지 않아야 한다
