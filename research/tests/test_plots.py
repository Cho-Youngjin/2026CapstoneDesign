import warnings

import pandas as pd

from analysis.plots import make_all, plot_reconstruct, plot_tradeoff


def _path_rows():
    rows = []
    for run, policy, params, fph in [("fixed_1m", "fixed_1m", "", 60.0),
                                     ("step_budget[os] e_m=50", "step_budget", "e_m=50", 70.0)]:
        for method, p95 in [("local_straight", 20.0), ("straight", 18.0)]:
            rows.append({"session": "p1", "use": "pilot", "run": run, "policy": policy, "detector": "os",
                         "params": params, "ttff": 0.0, "method": method, "fixes_per_hour": fph, "p95_m": p95})
    return pd.DataFrame(rows)


def _tables(**over):
    t = {"path_metrics": _path_rows(),
         "stay_metrics": pd.DataFrame([{"use": "pilot", "run": "fixed_1m", "policy": "fixed_1m", "detector": "os",
                                        "params": "", "ttff": 0.0, "stay_f1": 0.5}]),
         "step_metrics": pd.DataFrame([{"use": "pilot", "detector": "os", "count_abs_error_pct": 5.0,
                                        "vehicle_false_steps": None}]),
         "battery_summary": pd.DataFrame([{"method": "fixed_1m", "n": 3, "mah_per_h_mean": 180.0,
                                           "mah_per_h_std": 5.0}])}
    t.update(over)
    return t


def test_make_all_writes_six_pngs(tmp_path):
    files = make_all(_tables(), tmp_path)
    assert [f.name for f in files] == ["1_tradeoff_fixes.png", "1_tradeoff_mah.png", "2_battery.png",
                                       "3_stay_f1.png", "4_steps.png", "5_reconstruct.png"]
    assert all(f.stat().st_size > 1000 for f in files)


def test_plots_skip_when_no_data(tmp_path):
    empty = pd.DataFrame(columns=["use", "run", "policy", "detector", "params", "ttff", "method", "p95_m",
                                  "fixes_per_hour"])
    files = make_all(_tables(path_metrics=empty, stay_metrics=pd.DataFrame(columns=["use", "run", "stay_f1"]),
                             step_metrics=pd.DataFrame(), battery_summary=pd.DataFrame(columns=["method"])), tmp_path)
    assert files == []


def test_reconstruct_plot_needs_two_methods(tmp_path):
    one = _path_rows()
    one = one[one["method"] == "local_straight"]
    assert plot_reconstruct(one, tmp_path / "x.png") is None
    assert plot_tradeoff(one, tmp_path / "t.png") is not None


def test_pick_method_prefers_coverage_then_order():
    from analysis.plots import pick_method
    df = pd.DataFrame([{"run": "a", "method": "hmm_steps", "p95_m": 1.0},
                       {"run": "a", "method": "straight", "p95_m": 2.0},
                       {"run": "b", "method": "straight", "p95_m": 2.0},
                       {"run": "b", "method": "local_straight", "p95_m": 2.0},
                       {"run": "a", "method": "local_straight", "p95_m": 2.0}])
    assert pick_method(df) == "straight"          # 두 재생에 다 있는 것 중 PREFERRED가 앞선 것
    assert pick_method(df[df["run"] == "a"]) == "hmm_steps"


def test_family_and_main_runs():
    from analysis.plots import family, main_runs
    assert family("hourly", "os") == family("continuous_10m", "os") == "현재 앱"
    assert family("fixed_5m", "os") == "fixed"
    assert family("step_budget", "adaptive") == "step_budget[adaptive]"
    df = pd.DataFrame([
        {"run": "step_budget[adaptive] e_m=50", "policy": "step_budget", "detector": "adaptive", "params": "e_m=50",
         "ttff": 0.0},
        {"run": "step_budget[adaptive] e_m=50 use_steps=false", "policy": "step_budget", "detector": "adaptive",
         "params": "e_m=50 use_steps=false", "ttff": 0.0},
        {"run": "step_budget[adaptive] e_m=50 stay.use_still=false", "policy": "step_budget",
         "detector": "adaptive", "params": "e_m=50", "ttff": 0.0},
        {"run": "fixed_1m ttff=5", "policy": "fixed_1m", "detector": "os", "params": "", "ttff": 5.0},
        {"run": "fixed_1m", "policy": "fixed_1m", "detector": "os", "params": "", "ttff": 0.0},
    ])
    assert main_runs(df)["run"].tolist() == ["step_budget[adaptive] e_m=50", "fixed_1m"]


def test_stay_f1_uses_main_runs_only(tmp_path, monkeypatch):
    from analysis import plots
    rows = [
        {"use": "pilot", "run": "fixed_1m", "policy": "fixed_1m", "detector": "os", "params": "", "ttff": 0.0,
         "stay_f1": 0.5},
        {"use": "pilot", "run": "fixed_1m ttff=5", "policy": "fixed_1m", "detector": "os", "params": "", "ttff": 5.0,
         "stay_f1": 0.9},
        {"use": "pilot", "run": "step_budget[os] e_m=50 stay.use_still=false", "policy": "step_budget",
         "detector": "os", "params": "e_m=50", "ttff": 0.0, "stay_f1": 0.1},
    ]
    seen = {}
    monkeypatch.setattr(plots, "_bars", lambda ax, labels, values, color: seen.update(labels=list(labels)))
    assert plots.plot_stay_f1(pd.DataFrame(rows), tmp_path / "s.png") is not None
    assert seen["labels"] == ["fixed_1m"]


def test_warns_when_no_korean_font(monkeypatch):
    from analysis import plots
    monkeypatch.setattr(plots, "_korean_fonts", lambda: [])
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        family = plots._font_family()
    assert family == ["DejaVu Sans"]
    assert any("한글" in str(w.message) for w in caught)
    monkeypatch.setattr(plots, "_korean_fonts", lambda: ["Malgun Gothic"])
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert plots._font_family() == ["Malgun Gothic", "DejaVu Sans"]


def test_reconstruct_plot_compares_methods_on_shared_sessions_only(tmp_path, monkeypatch):
    """A는 두 세션(P95 1·101), B는 쉬운 세션 하나만 성공했다. 같은 입력인 쉬운 세션만 비교해야 한다."""
    rows = []
    for session, method, p95 in [("s1", "straight", 1.0), ("s2", "straight", 101.0), ("s1", "nearest", 2.0)]:
        rows.append({"session": session, "use": "pilot", "run": "fixed_1m", "policy": "fixed_1m", "detector": "os",
                     "params": "", "ttff": 0.0, "method": method, "fixes_per_hour": 60.0, "p95_m": p95})
    shown = {}
    import matplotlib.axes
    orig = matplotlib.axes.Axes.barh

    def spy(self, y, width, *a, **k):
        shown["values"] = dict(zip(y, width))
        return orig(self, y, width, *a, **k)

    monkeypatch.setattr(matplotlib.axes.Axes, "barh", spy)
    assert plot_reconstruct(pd.DataFrame(rows), tmp_path / "r.png") is not None
    assert shown["values"] == {"straight": 1.0, "nearest": 2.0}      # 평균 51이 아니라 공유 세션 값 1


def test_make_all_removes_stale_figures_of_skipped_plots(tmp_path):
    stale = tmp_path / "5_reconstruct.png"
    stale.write_bytes(b"old")
    one_method = _path_rows()
    one_method = one_method[one_method["method"] == "local_straight"]    # 방법 하나뿐이라 5번 그래프는 건너뛴다
    files = make_all(_tables(path_metrics=one_method), tmp_path)
    assert "5_reconstruct.png" not in [f.name for f in files]
    assert not stale.exists()


def _energy_policy():
    return pd.DataFrame([
        {"run": "fixed_1m", "est_mah_per_h": 60.0, "est_lo": 55.0, "est_hi": 66.0, "measured_mah_per_h": None},
        {"run": "step_budget[os] e_m=50", "est_mah_per_h": 50.0, "est_lo": 45.0, "est_hi": 58.0,
         "measured_mah_per_h": 52.0},
    ])


def test_energy_tradeoff_labels_estimates_and_measured(tmp_path, monkeypatch):
    from analysis import plots
    import matplotlib.axes
    seen = {"measured": []}
    orig_legend, orig_scatter = matplotlib.axes.Axes.legend, matplotlib.axes.Axes.scatter

    def legend(self, *a, **k):
        seen["labels"] = [h.get_label() for h in k.get("handles", [])]
        return orig_legend(self, *a, **k)

    def scatter(self, x, y, *a, **k):
        seen["measured"] += list(x)
        return orig_scatter(self, x, y, *a, **k)

    monkeypatch.setattr(matplotlib.axes.Axes, "legend", legend)
    monkeypatch.setattr(matplotlib.axes.Axes, "scatter", scatter)
    out = plots.plot_energy_tradeoff(_path_rows(), _energy_policy(), tmp_path / "e.png", n_runs=12)
    assert out is not None and out.stat().st_size > 1000
    assert "빈 점·점선 = 추정(모델)" in seen["labels"] and "찬 점 = 실측" in seen["labels"]
    assert seen["measured"] == [52.0]                      # 실측은 실측이 있는 설정만 찬 점으로 찍는다


def test_energy_tradeoff_marks_points_without_an_interval_distinctly(tmp_path, monkeypatch):
    """구간이 없는 추정을 폭 0짜리 막대로 그리면 '아주 좁은 구간'처럼 보인다. 마름모로 따로 그리고 범례에 적는다."""
    from analysis import plots
    import matplotlib.axes
    seen = {"bars": [], "diamonds": [], "labels": []}
    orig_bars, orig_plot, orig_legend = (matplotlib.axes.Axes.hlines, matplotlib.axes.Axes.plot,
                                         matplotlib.axes.Axes.legend)

    def hlines(self, y, xmin, xmax, *a, **k):
        seen["bars"] += list(zip(xmin, xmax))                    # 가로 막대(구간) = (왼쪽 끝, 오른쪽 끝)
        return orig_bars(self, y, xmin, xmax, *a, **k)

    def plot(self, x, y, *a, **k):
        if k.get("marker") == "D":
            seen["diamonds"] += list(x)
        return orig_plot(self, x, y, *a, **k)

    def legend(self, *a, **k):
        seen["labels"] = [h.get_label() for h in k.get("handles", [])]
        return orig_legend(self, *a, **k)

    monkeypatch.setattr(matplotlib.axes.Axes, "hlines", hlines)
    monkeypatch.setattr(matplotlib.axes.Axes, "plot", plot)
    monkeypatch.setattr(matplotlib.axes.Axes, "legend", legend)
    policy = _energy_policy().assign(interval_reason=["unstable", None])     # fixed_1m은 구간이 없다
    policy.loc[0, ["est_lo", "est_hi"]] = None
    assert plots.plot_energy_tradeoff(_path_rows(), policy, tmp_path / "a.png") is not None
    assert seen["bars"] == [(45.0, 58.0)] and seen["diamonds"] == [60.0]    # 구간이 있는 점만 가로 막대를 건다
    assert any("구간 없음" in label for label in seen["labels"])
    # 구간이 다 있으면 마름모도 범례 항목도 없다
    seen.update(bars=[], diamonds=[], labels=[])
    full = _energy_policy().assign(interval_reason=[None, None])
    assert plots.plot_energy_tradeoff(_path_rows(), full, tmp_path / "b.png") is not None
    assert sorted(seen["bars"]) == [(45.0, 58.0), (55.0, 66.0)] and seen["diamonds"] == []
    assert not any("구간 없음" in label for label in seen["labels"])
    # interval_reason 열이 없는 표(예전 결과)도 est_lo·est_hi가 비었으면 구간 없음으로 본다
    seen.update(bars=[], diamonds=[], labels=[])
    legacy = _energy_policy()
    legacy.loc[1, ["est_lo", "est_hi"]] = None
    assert plots.plot_energy_tradeoff(_path_rows(), legacy, tmp_path / "c.png") is not None
    assert seen["bars"] == [(55.0, 66.0)] and seen["diamonds"] == [50.0]


def _drawn_energy_axes(monkeypatch, tmp_path, policy, path=None, **kwargs):
    """그림 6을 그린 뒤 (파일 경로, 그 축)을 돌려준다(저장하며 닫힌 그림의 축도 데이터는 남아 있다). 안 그렸으면 둘 다 None."""
    from analysis import plots
    grabbed = []
    orig = plots._save
    monkeypatch.setattr(plots, "_save", lambda fig, out: (grabbed.append(fig), orig(fig, out))[1])
    out = plots.plot_energy_tradeoff(_path_rows() if path is None else path, policy, tmp_path / "i.png", **kwargs)
    return out, (grabbed[0].axes[0] if grabbed else None)


def _interval_spans(ax):
    """가로 막대(구간)마다 (왼쪽 끝, 오른쪽 끝). 막대는 LineCollection의 선분이다."""
    from matplotlib.collections import LineCollection
    return sorted((float(s[:, 0].min()), float(s[:, 0].max()))
                  for c in ax.collections if isinstance(c, LineCollection) for s in c.get_segments())


def _estimate_marker_xs(ax):
    return sorted(float(x) for line in ax.lines if line.get_marker() == "o" for x in line.get_xdata())


def test_energy_tradeoff_draws_interval_endpoints_even_when_they_miss_the_estimate(tmp_path, monkeypatch):
    """백분위 부트스트랩 구간은 점 추정을 품지 않을 수 있다. 음수 오차를 0으로 잘라 구간을 점까지 늘리면
    [70, 80]이 [60, 80]으로 보인다 — 구간 끝은 점과 따로 그대로 그린다."""
    policy = _energy_policy().assign(interval_reason=[None, None])
    policy.loc[0, ["est_lo", "est_hi"]] = [70.0, 80.0]        # fixed_1m: 구간이 추정(60)보다 위
    policy.loc[1, ["est_lo", "est_hi"]] = [40.0, 45.0]        # step_budget: 구간이 추정(50)보다 아래
    out, ax = _drawn_energy_axes(monkeypatch, tmp_path, policy)
    assert out is not None
    assert _interval_spans(ax) == [(40.0, 45.0), (70.0, 80.0)]
    assert _estimate_marker_xs(ax) == [50.0, 60.0]            # 추정 표시는 구간과 상관없이 점 추정 자리다
    _, ax = _drawn_energy_axes(monkeypatch, tmp_path, _energy_policy())       # 점을 품은 보통 구간은 그대로다
    assert _interval_spans(ax) == [(45.0, 58.0), (55.0, 66.0)]
    assert _estimate_marker_xs(ax) == [50.0, 60.0]


def _session_path_rows(spec):
    """spec = [(세션, 설정, 사용처, P95)] → 복원 방법 하나(straight)의 경로 오차 행."""
    return pd.DataFrame([
        {"session": s, "use": use, "run": run, "policy": run.split("[")[0].split(" ")[0], "detector": "os",
         "params": "e_m=50" if run.startswith("step_budget") else "", "ttff": 0.0, "method": "straight",
         "fixes_per_hour": 60.0, "p95_m": p95} for s, run, use, p95 in spec])


def _session_estimates(spec):
    """spec = [(세션, 설정, 사용처)] → 특징값이 다 있는 재생 행(energy_estimates)."""
    return pd.DataFrame([{"session": s, "use": use, "run": run, "requests_per_h": 60.0, "continuous_share": 0.0,
                          "os_steps": 0, "activity": 0, "accel": 0, "est_mah_per_h": 55.0} for s, run, use in spec])


def test_energy_tradeoff_draws_only_runs_whose_error_and_energy_cover_the_same_sessions(tmp_path, monkeypatch):
    """복원이 일부 세션에서 실패하면 경로 오차는 살아남은 세션만, 추정은 재생한 모든 세션을 평균한다. 한 점에 서로 다른
    세션 집합의 두 값이 섞이지 않도록 세션이 다른 설정은 그리지 않는다."""
    from analysis import plots
    import matplotlib.axes
    step = "step_budget[os] e_m=50"
    path = _session_path_rows([("s1", "fixed_1m", "pilot", 20.0), ("s2", "fixed_1m", "pilot", 22.0),
                               ("s1", step, "pilot", 10.0)])                 # s2의 step_budget 복원은 실패했다
    both = [(s, run, "pilot") for s in ("s1", "s2") for run in ("fixed_1m", step)]
    titles = []
    orig = matplotlib.axes.Axes.set_title
    monkeypatch.setattr(matplotlib.axes.Axes, "set_title", lambda self, label, *a, **k: (titles.append(label),
                                                                                     orig(self, label, *a, **k))[1])
    out, ax = _drawn_energy_axes(monkeypatch, tmp_path, _energy_policy(), path=path,
                                 estimates=_session_estimates(both))
    assert out is not None
    assert _estimate_marker_xs(ax) == [60.0]                                  # fixed_1m만: step_budget은 세션이 다르다
    assert "세션이 달라 뺀 설정 1개" in titles[-1]
    # 같은 세션이면 둘 다 그린다(제목에 뺀 설정 이야기도 없다)
    titles.clear()
    full = _session_path_rows([("s1", "fixed_1m", "pilot", 20.0), ("s2", "fixed_1m", "pilot", 22.0),
                               ("s1", step, "pilot", 10.0), ("s2", step, "pilot", 12.0)])
    out, ax = _drawn_energy_axes(monkeypatch, tmp_path, _energy_policy(), path=full, estimates=_session_estimates(both))
    assert _estimate_marker_xs(ax) == [50.0, 60.0] and "뺀 설정" not in titles[-1]
    # 추정을 낸 세션도 경로 오차의 세션과 같아야 한다: s2의 step_budget 특징값을 못 셌다면 양쪽 다 s1뿐이라 그린다
    nofeat = _session_estimates(both)
    nofeat.loc[(nofeat["session"] == "s2") & (nofeat["run"] == step), "requests_per_h"] = None
    out, ax = _drawn_energy_axes(monkeypatch, tmp_path, _energy_policy(), path=path, estimates=nofeat)
    assert _estimate_marker_xs(ax) == [50.0, 60.0]
    # 추정 표가 없으면(예전 호출) 이 검사를 하지 않는다
    out, ax = _drawn_energy_axes(monkeypatch, tmp_path, _energy_policy(), path=path)
    assert _estimate_marker_xs(ax) == [50.0, 60.0]


def test_energy_tradeoff_does_not_mix_eval_errors_with_pilot_energy(tmp_path, monkeypatch):
    """경로 오차는 평가용 세션, 추정은 예비용 세션으로 낸 범위 불일치도 세션 집합이 달라 걸러진다. 맞는 설정이 하나도
    없으면 그리지 않는다."""
    path = _session_path_rows([("e1", "fixed_1m", "eval", 20.0), ("e1", "step_budget[os] e_m=50", "eval", 10.0)])
    pilot_only = _session_estimates([("p1", "fixed_1m", "pilot"), ("p1", "step_budget[os] e_m=50", "pilot")])
    out, ax = _drawn_energy_axes(monkeypatch, tmp_path, _energy_policy(), path=path, estimates=pilot_only)
    assert out is None and ax is None


def test_make_all_passes_the_estimates_to_figure_6(tmp_path):
    step = "step_budget[os] e_m=50"
    path = _session_path_rows([("s1", "fixed_1m", "pilot", 20.0), ("s1", step, "pilot", 10.0)])
    both = _session_estimates([(s, run, "pilot") for s in ("s1", "s2") for run in ("fixed_1m", step)])
    files = make_all(_tables(path_metrics=path, energy_policy=_energy_policy(), energy_estimates=both), tmp_path)
    assert "6_tradeoff_energy.png" not in [f.name for f in files]         # 세션이 s2까지 달라 그릴 설정이 없다
    files = make_all(_tables(path_metrics=path, energy_policy=_energy_policy()), tmp_path)
    assert files[-1].name == "6_tradeoff_energy.png"


def test_energy_tradeoff_skips_without_estimates_and_make_all_adds_figure_6(tmp_path):
    from analysis import plots
    none = _energy_policy().assign(est_mah_per_h=None)
    assert plots.plot_energy_tradeoff(_path_rows(), none, tmp_path / "e.png") is None
    assert plots.plot_energy_tradeoff(_path_rows(), None, tmp_path / "e.png") is None
    files = make_all(_tables(energy_policy=_energy_policy()), tmp_path)
    assert files[-1].name == "6_tradeoff_energy.png"
    assert plots.energy_family("step_budget[os] e_m=50 stride_learn=true", "step_budget", "os") == \
        "step_budget[os] 보폭 학습"


def test_energy_tradeoff_warns_when_fit_is_weak(tmp_path, monkeypatch):
    """모델 설계가 약하면(weak) 제목에 경고가 붙고, 아니면 붙지 않는다. make_all은 energy_summary에서 weak을 넘긴다."""
    from analysis import plots
    import matplotlib.axes
    titles = []
    orig = matplotlib.axes.Axes.set_title

    def spy(self, label, *a, **k):
        titles.append(label)
        return orig(self, label, *a, **k)

    monkeypatch.setattr(matplotlib.axes.Axes, "set_title", spy)
    assert plots.plot_energy_tradeoff(_path_rows(), _energy_policy(), tmp_path / "a.png") is not None
    assert plots.plot_energy_tradeoff(_path_rows(), _energy_policy(), tmp_path / "b.png", weak=True) is not None
    assert "주의" not in titles[0] and "주의" in titles[1] and "일차종속" in titles[1]
    titles.clear()
    make_all(_tables(energy_policy=_energy_policy(), energy_summary={"regime": "sleep", "weak": True}), tmp_path)
    assert any("주의" in t for t in titles)
    titles.clear()
    make_all(_tables(energy_policy=_energy_policy(), energy_summary={"regime": "sleep", "weak": False}), tmp_path)
    assert not any("주의" in t for t in titles)


def test_battery_plots_do_not_mix_regimes(tmp_path, monkeypatch):
    from analysis import plots
    summary = pd.DataFrame([
        {"method": "fixed_1m", "regime": "awake", "n": 3, "mah_per_h_mean": 180.0, "mah_per_h_std": 5.0},
        {"method": "fixed_1m", "regime": "sleep", "n": 2, "mah_per_h_mean": 90.0, "mah_per_h_std": 4.0},
    ])
    assert plots.prefer_sleep(summary)["mah_per_h_mean"].tolist() == [90.0]
    assert plots.prefer_sleep(summary[summary["regime"] == "awake"])["mah_per_h_mean"].tolist() == [180.0]
    assert plots.prefer_sleep(_tables()["battery_summary"])["mah_per_h_mean"].tolist() == [180.0]   # regime 없는 예전 표

    seen = {}
    import matplotlib.axes
    orig = matplotlib.axes.Axes.barh

    def spy(self, y, width, *a, **k):
        seen["labels"] = list(y)
        return orig(self, y, width, *a, **k)

    monkeypatch.setattr(matplotlib.axes.Axes, "barh", spy)
    assert plots.plot_battery(summary, tmp_path / "b.png") is not None
    assert seen["labels"] == ["fixed_1m · 수면", "fixed_1m · 깨움"]          # 시간당 mAh 오름차순
    assert plot_tradeoff(_path_rows(), tmp_path / "t.png", battery=summary) is not None
