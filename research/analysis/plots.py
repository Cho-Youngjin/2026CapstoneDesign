"""그래프 6종(설계 7-3, 6번은 2026-11-21 배터리 추정 모델 설계). 값이 없는 그래프는 만들지 않는다. 평가용(eval) 행이 있으면 그것만, 없으면 예비용으로 그리고 제목에 적는다."""
from __future__ import annotations

import re
import warnings
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

from .battery import method_label  # noqa: E402
from .energy import FEATURES  # noqa: E402
from .energy_report import _scope as _energy_scope  # noqa: E402  (policy_table과 같은 범위 규칙)

# 범주 색은 정해 둔 순서로만 쓴다(같은 방법은 그래프마다 같은 색).
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]
OTHER = "#8a8a85"   # 8개를 넘는 계열은 새 색을 만들지 않고 '기타' 회색으로 묶는다
INK, MUTED, GRID = "#1f1f1e", "#6b6a64", "#e4e3de"
# 배터리–오차 곡선의 계열(정책 묶음). 같은 계열의 E·주기 변형을 한 선으로 잇는다.
FAMILY_ORDER = ["step_budget[adaptive]", "step_budget[os]", "현재 앱", "fixed", "time_speed", "time_speed_still[os]",
                "speed_adaptive", "still_suppress[os]", "activity_gated"]
METHOD_ORDER = ["local_straight", "straight", "nearest", "osrm_match", "osrm_match_radius", "hmm_steps", "hmm_nosteps"]
PREFERRED = ["hmm_steps", "osrm_match_radius", "straight", "local_straight"]

# 한글 글꼴: 이 PC에 있는 것만 넣는다(없는 이름을 넣으면 그릴 때마다 경고가 난다).
_KOREAN_FONTS = ["Malgun Gothic", "AppleGothic", "NanumGothic"]


def _korean_fonts() -> list[str]:
    installed = {f.name for f in font_manager.fontManager.ttflist}
    return [f for f in _KOREAN_FONTS if f in installed]


def _font_family() -> list[str]:
    found = _korean_fonts()
    if not found:
        # 글꼴이 없으면 한글이 네모(두부)로 찍힌 그림이 조용히 나오므로 미리 알린다
        warnings.warn("한글 글꼴(Malgun Gothic·AppleGothic·NanumGothic)이 없어 그래프의 한글이 네모로 보일 수 있습니다.",
                      stacklevel=2)
    return found + ["DejaVu Sans"]


plt.rcParams.update({
    "font.family": _font_family(),
    "axes.unicode_minus": False, "axes.edgecolor": MUTED, "axes.labelcolor": INK, "text.color": INK,
    "xtick.color": MUTED, "ytick.color": MUTED, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8,
    "axes.spines.top": False, "axes.spines.right": False, "figure.dpi": 120, "savefig.bbox": "tight",
})


def _scope(df: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    if df.empty or "use" not in df:
        return df, ""
    if (df["use"] == "eval").any():
        return df[df["use"] == "eval"], "평가용"
    return df, "예비용"


def _color(i: int) -> str:
    return SERIES[i] if i < len(SERIES) else OTHER


def family(policy: str, detector: str) -> str:
    """현재 앱 방식(hourly·continuous_10m)과 고정 주기 셋은 한 계열로 묶는다."""
    if policy in ("hourly", "continuous_10m"):
        return "현재 앱"
    if policy.startswith("fixed_"):
        return "fixed"
    return method_label(policy, detector)


def main_runs(df: pd.DataFrame) -> pd.DataFrame:
    """곡선에는 본 실험만 넣는다: ttff 0, 파라미터가 없거나 e_m 하나뿐이고 감지기·머문 곳 설정을 바꾸지 않은 재생.
    절제 실험·ttff 민감도는 표(path_metrics.csv)로 본다."""
    def is_main(r) -> bool:
        params = r["params"] if isinstance(r["params"], str) else ""
        if r["ttff"] != 0 or not re.fullmatch(r"(e_m=\S+)?", params):
            return False
        return r["run"] == (method_label(r["policy"], r["detector"]) + (f" {params}" if params else ""))
    return df[df.apply(is_main, axis=1)] if not df.empty else df


def _save(fig, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out)
    plt.close(fig)
    return out


def prefer_sleep(battery: pd.DataFrame) -> pd.DataFrame:
    """배터리 요약에서 한 체제만 고른다(2026-11-20 수면 체제 설계: 깨움·수면을 섞지 않는다). 수면 체제 행이 있으면
    그것만, 없으면(예전 표·깨움 회차뿐) 그대로 쓴다."""
    if "regime" not in battery or not (battery["regime"] == "sleep").any():
        return battery
    return battery[battery["regime"] == "sleep"]


def pick_method(df: pd.DataFrame) -> str:
    """곡선에 쓸 복원 방법: 지표가 나온 재생이 가장 많은 방법, 같으면 PREFERRED 순서(제안 → 앱 기본 → 직선)."""
    covered = df.dropna(subset=["p95_m"]).groupby("method")["run"].nunique()
    rank = {m: k for k, m in enumerate(PREFERRED)}
    return sorted(covered.index, key=lambda m: (-covered[m], rank.get(m, len(rank)), m))[0]


def plot_tradeoff(path: pd.DataFrame, out: Path, x: str = "fixes_per_hour", battery: pd.DataFrame | None = None):
    """1. 배터리–오차 곡선: 계열마다 (시간당 측위 횟수 또는 실기기 mAh, 경로 오차 P95)를 x순으로 잇는다.
    복원 방법은 하나만 쓴다(pick_method). y는 시간 단위 측위(hourly)의 수백 m와 나머지 수 m가 함께 보이게 로그 눈금이다."""
    df, scope = _scope(path)
    if df.empty or df["p95_m"].isna().all():
        return None
    method = pick_method(df)
    df = main_runs(df[df["method"] == method])
    g = df.groupby(["run", "policy", "detector"], sort=True).agg(x=(x, "mean"), y=("p95_m", "mean")).reset_index()
    xlabel = "시간당 측위 횟수"
    if battery is not None:
        if battery.empty:
            return None
        chosen = prefer_sleep(battery)
        g = g.merge(chosen.rename(columns={"method": "run"}), on="run")
        g["x"] = g["mah_per_h_mean"]
        sleep = "regime" in chosen and (chosen["regime"] == "sleep").any()
        xlabel = "시간당 mAh (실기기, 수면 체제)" if sleep else "시간당 mAh (실기기)"
    g = g.dropna(subset=["x", "y"])
    if g.empty:
        return None
    g["family"] = [family(p, d) for p, d in zip(g["policy"], g["detector"])]
    names = [f for f in FAMILY_ORDER if f in set(g["family"])] + sorted(set(g["family"]) - set(FAMILY_ORDER))
    fig, ax = plt.subplots(figsize=(8, 5))
    for i, name in enumerate(names):
        f = g[g["family"] == name].sort_values("x")
        color = _color(i)
        label = name if i < len(SERIES) else f"기타: {name}"
        # 현재 앱 계열은 서로 다른 두 방식(1시간 주기·연속)이라 선으로 잇지 않는다
        ax.plot(f["x"], f["y"], color=color, linewidth=2, linestyle="none" if name == "현재 앱" else "-", marker="o", markersize=7, markeredgecolor="white",
                markeredgewidth=1.5, label=label, zorder=3)
    ax.set_yscale("log")
    ax.set_xlabel(xlabel)
    ax.set_ylabel("경로 오차 P95 (m, 로그)")
    ax.legend(frameon=False, fontsize=8, loc="upper right")
    ax.set_title(f"수집량–경로 오차 ({method}, {scope} 세션 평균)", loc="left")
    return _save(fig, out)


def plot_battery(summary: pd.DataFrame, out: Path):
    """2. 방식별 시간당 mAh(평균 ± 표준편차, 실기기). 체제(깨움·수면)가 둘이면 막대 이름에 체제를 붙인다."""
    if summary.empty:
        return None
    s = summary.sort_values("mah_per_h_mean")
    labels = list(s["method"])
    if "regime" in s and s["regime"].nunique() > 1:
        # 두 체제의 같은 방식을 한 막대로 보이지 않게 이름에 체제를 붙인다
        labels = [f"{m} · {'수면' if r == 'sleep' else '깨움'}" for m, r in zip(s["method"], s["regime"])]
    fig, ax = plt.subplots(figsize=(8, 0.5 * len(s) + 1.5))
    std = pd.to_numeric(s["mah_per_h_std"], errors="coerce").fillna(0)
    ax.barh(labels, s["mah_per_h_mean"], xerr=std, color=SERIES[0], height=0.6,
            error_kw={"ecolor": INK, "elinewidth": 1, "capsize": 3})
    for y, (v, n) in enumerate(zip(s["mah_per_h_mean"], s["n"])):
        ax.annotate(f"{v:.0f} (n={n})", (v, y), textcoords="offset points", xytext=(6, -3), fontsize=8, color=INK)
    ax.set_xlabel("시간당 mAh")
    ax.grid(axis="y", visible=False)
    ax.set_title("방식별 배터리 소모", loc="left")
    return _save(fig, out)


def _bars(ax, labels, values, color):
    ax.barh(labels, values, color=color, height=0.6)
    ax.grid(axis="y", visible=False)


def plot_stay_f1(stays: pd.DataFrame, out: Path):
    """3. 머문 곳 F1(방식·오류 예산별, 세션 평균)."""
    df, scope = _scope(stays)
    if df.empty:
        return None
    df = main_runs(df)   # 그래프 1과 같이 본 실험만(절제·ttff 재생은 표로 본다)
    if df.empty or df["stay_f1"].isna().all():
        return None
    g = df.groupby("run")["stay_f1"].mean().dropna().sort_values()
    fig, ax = plt.subplots(figsize=(8, 0.4 * len(g) + 1.5))
    _bars(ax, g.index, g.values, SERIES[2])
    ax.set_xlim(0, 1)
    ax.set_xlabel("머문 곳 F1")
    ax.set_title(f"머문 곳 검출 ({scope} 세션 평균)", loc="left")
    return _save(fig, out)


def plot_steps(steps: pd.DataFrame, out: Path):
    """4. 걸음 감지 방법별 오차와 탈것 구간 가짜 걸음 수(두 값은 단위가 달라 그래프를 나눈다)."""
    df, scope = _scope(steps)
    if df.empty:
        return None
    panels = [(c, t) for c, t in [("count_abs_error_pct", "걸음 수 오차 |%|"), ("vehicle_false_steps", "탈것 구간 가짜 걸음")]
              if c in df and df[c].notna().any()]
    if not panels:
        return None
    fig, axes = plt.subplots(1, len(panels), figsize=(5 * len(panels), 3.5), squeeze=False)
    for ax, (col, title) in zip(axes[0], panels):
        g = df.groupby("detector")[col].mean().dropna()
        _bars(ax, g.index, g.values, SERIES[1])
        ax.set_title(title, loc="left")
    fig.suptitle(f"걸음 감지 방법 비교 ({scope} 세션 평균)", x=0.01, ha="left")
    return _save(fig, out)


def plot_reconstruct(path: pd.DataFrame, out: Path):
    """5. 복원 방법별 경로 오차 P95(같은 입력). 본 실험 재생 중 모든 방법이 돈 재생만 골라, 방법마다 그 재생들의
    P95 중앙값을 막대로 그린다(시간 단위 측위의 수백 m가 평균을 끌지 않게 중앙값). 방법이 하나뿐이면 그리지 않는다."""
    df, scope = _scope(path)
    if df.empty or df["p95_m"].isna().all():
        return None
    g = main_runs(df).groupby(["session", "run", "method"])["p95_m"].mean().unstack("method")
    if g.shape[1] < 2:
        return None
    # 방법마다 성공한 (세션, 재생)이 다르면 방법별 값이 서로 다른 입력을 비교하게 된다(쉬운 세션만 푼 방법이 유리해진다).
    # 모든 방법이 값을 낸 (세션, 재생) 쌍만 남긴다.
    g = g.dropna()
    if g.empty:
        return None
    order = [m for m in METHOD_ORDER if m in g.columns] + sorted(m for m in g.columns if m not in METHOD_ORDER)
    med = g[order].median()
    fig, ax = plt.subplots(figsize=(8, 0.45 * len(order) + 1.5))
    ax.barh(order[::-1], med[order[::-1]].values, color=SERIES[0], height=0.6)
    for y, v in enumerate(med[order[::-1]].values):
        ax.annotate(f"{v:.1f}", (v, y), textcoords="offset points", xytext=(6, -3), fontsize=8, color=INK)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("경로 오차 P95 중앙값 (m)")
    ax.set_title(f"복원 방법별 경로 오차 (같은 입력 {len(g)}개, {scope} 세션)", loc="left")
    return _save(fig, out)


REGIME_NAME = {"sleep": "수면", "awake": "깨움"}


def energy_family(run: str, policy: str, detector: str) -> str:
    """그림 6의 계열. 보폭 학습판(stride_learn=true)은 같은 정책의 고정 보폭판과 다른 선으로 잇는다."""
    name = family(policy, detector)
    return f"{name} 보폭 학습" if "stride_learn=true" in str(run) else name


def _energy_sessions(estimates: pd.DataFrame) -> dict[str, frozenset]:
    """설정(run)마다 energy_policy의 추정에 들어간 세션 집합. policy_table과 같은 규칙이다 — 평가용(eval)이 하나라도 있으면
    그것만, 특징값이 다 있는 행만."""
    est, _ = _energy_scope(estimates)
    have = est[FEATURES].astype(float).notna().all(axis=1)
    return {run: frozenset(g["session"]) for run, g in est[have].groupby("run")}


def plot_energy_tradeoff(path: pd.DataFrame, energy_policy: pd.DataFrame | None, out: Path,
                         extra_runs=(), n_runs: int | None = None, regime: str = "sleep", weak: bool = False,
                         estimates: pd.DataFrame | None = None):
    """6. 배터리(추정)–오차: 재생 설정을 추정 시간당 mAh(빈 점·점선, 가로 막대 = 95% 구간)에 놓는다. 같은 이름의
    실측이 있는 설정은 실측 시간당 mAh(찬 점)를 같은 높이에 찍고 추정과 회색 선으로 이어, 모델이 얼마나 어긋나는지
    보이게 한다. 95% 구간을 못 낸 추정(energy_policy의 interval_reason이 있음)은 폭 0짜리 막대로 그리면 아주 좁은 구간처럼
    보이므로 빈 마름모로 따로 그리고 범례에 '구간 없음'을 적는다. 세로는 그림 1과 같은 경로 오차 P95(로그)다. 본 실험
    (main_runs)과 extra_runs(예: 보폭 학습판)만 그린다.
    추정이 하나도 없으면(배터리 회차가 아직 없음) 그리지 않는다. weak(모델 설계가 거의 일차종속)이면 제목에 경고를 붙인다 —
    계수 분할을 믿기 어려운 추정이 믿을 만한 것처럼 보이지 않게 한다.
    estimates(energy_estimates 표)를 주면 한 설정의 두 값(추정 = 재생한 세션들의 평균, 경로 오차 = 복원에 성공한 세션들의
    평균)이 같은 세션 집합일 때만 점을 찍는다. 복원이 일부 세션에서 실패했거나 두 쪽의 범위(평가용·예비용)가 다르면 한
    점에 다른 세션의 값이 섞이므로 그 설정은 빼고 제목에 개수를 적는다. 주지 않으면 이 검사를 하지 않는다."""
    if energy_policy is None or energy_policy.empty or energy_policy["est_mah_per_h"].isna().all():
        return None
    df, scope = _scope(path)
    if df.empty or df["p95_m"].isna().all():
        return None
    method = pick_method(df)
    df = df[df["method"] == method]
    shown = pd.concat([main_runs(df), df[df["run"].isin(list(extra_runs))]]).drop_duplicates()
    scored = shown.dropna(subset=["p95_m"])         # y 평균에 실제로 들어가는 (세션, 재생)만
    g = scored.groupby(["run", "policy", "detector"], sort=True).agg(y=("p95_m", "mean")).reset_index()
    cols = ["run", "est_mah_per_h", "est_lo", "est_hi", "measured_mah_per_h"]
    g = g.merge(energy_policy[cols + (["interval_reason"] if "interval_reason" in energy_policy else [])], on="run")
    g = g.dropna(subset=["est_mah_per_h", "y"])
    mismatched = 0
    if estimates is not None:
        path_sessions = {run: frozenset(s["session"]) for run, s in scored.groupby("run")}
        energy_sessions = _energy_sessions(estimates)
        same = [path_sessions.get(r) == energy_sessions.get(r) for r in g["run"]]
        mismatched = len(same) - sum(same)
        g = g[same]
    if g.empty:
        return None
    # 구간이 없는 추정(interval_reason이 있음, 예전 표는 est_lo·est_hi가 빔)을 폭 0짜리 막대로 그리면 아주 좁은 구간처럼
    # 보인다 — 아래에서 마름모로 따로 그린다.
    g["no_interval"] = g["est_lo"].isna() | g["est_hi"].isna()
    if "interval_reason" in g:
        g["no_interval"] |= g["interval_reason"].notna()
    g["family"] = [energy_family(r, p, d) for r, p, d in zip(g["run"], g["policy"], g["detector"])]
    names = [f for f in FAMILY_ORDER if f in set(g["family"])] + sorted(set(g["family"]) - set(FAMILY_ORDER))
    fig, ax = plt.subplots(figsize=(8, 5))
    handles = []
    for i, name in enumerate(names):
        f = g[g["family"] == name].sort_values("est_mah_per_h")
        color = _color(i)
        linestyle = "none" if name == "현재 앱" else "--"
        face = dict(markerfacecolor="white", markeredgecolor=color, markeredgewidth=1.5, markersize=7)
        ax.plot(f["est_mah_per_h"].to_numpy(dtype=float), f["y"].to_numpy(dtype=float), color=color, linewidth=1.5,
                linestyle=linestyle, zorder=2)                                          # 계열을 잇는 선만
        has = f[~f["no_interval"]]
        x, y = has["est_mah_per_h"].to_numpy(dtype=float), has["y"].to_numpy(dtype=float)
        lo, hi = has["est_lo"].to_numpy(dtype=float), has["est_hi"].to_numpy(dtype=float)
        # 구간 끝은 점 추정과 따로 그대로 그린다. 백분위 부트스트랩 구간은 점 추정을 품지 않을 수 있는데, errorbar의 xerr로
        # 그리면 점에서 잰 음수 길이를 0으로 잘라 구간이 점까지 늘어나 보인다(추정 60·구간 [70, 80]이 [60, 80]으로).
        ax.hlines(y, lo, hi, color=color, linewidth=0.8, zorder=3)
        ax.plot(np.r_[lo, hi], np.r_[y, y], color=color, linestyle="none", marker="|", markersize=4,
                markeredgewidth=0.8, zorder=3)                                                  # 양 끝 마디
        ax.plot(x, y, color=color, linestyle="none", marker="o", zorder=3, **face)
        lack = f[f["no_interval"]]
        ax.plot(lack["est_mah_per_h"].to_numpy(dtype=float), lack["y"].to_numpy(dtype=float), color=color,
                linestyle="none", marker="D", zorder=3, **{**face, "markersize": 6})
        handles.append(Line2D([], [], color=color, linewidth=1.5, linestyle=linestyle, marker="o",
                              label=name if i < len(SERIES) else f"기타: {name}", **face))
        m = f.dropna(subset=["measured_mah_per_h"])
        for x0, x1, y in zip(m["est_mah_per_h"], m["measured_mah_per_h"], m["y"]):
            ax.plot([x0, x1], [y, y], color=MUTED, linewidth=1, zorder=2)
        ax.scatter(m["measured_mah_per_h"], m["y"], color=color, s=49, edgecolors="white", linewidths=1.5, zorder=4)
    handles += [Line2D([], [], marker="o", linestyle="--", color=INK, markerfacecolor="white",
                       label="빈 점·점선 = 추정(모델)"),
                Line2D([], [], marker="o", linestyle="none", color=INK, label="찬 점 = 실측")]
    if g["no_interval"].any():
        handles.append(Line2D([], [], marker="D", linestyle="none", color=INK, markerfacecolor="white", markersize=6,
                              label="빈 마름모 = 추정만(구간 없음)"))
    ax.legend(handles=handles, frameon=False, fontsize=8, loc="upper right")
    ax.set_yscale("log")
    runs_note = f", 회차 {n_runs}개" if n_runs else ""
    ax.set_xlabel(f"시간당 mAh — 추정({REGIME_NAME.get(regime, regime)} 체제 모델{runs_note}), 찬 점은 실측")
    ax.set_ylabel("경로 오차 P95 (m, 로그)")
    title = f"배터리(추정)–경로 오차 ({method}, {scope} 세션 평균)"
    if weak:
        title += "\n주의: 모델 설계가 거의 일차종속이라 추정의 항별 분할을 믿기 어렵다"
    if mismatched:
        title += f"\n추정과 경로 오차의 세션이 달라 뺀 설정 {mismatched}개"
    ax.set_title(title, loc="left")
    return _save(fig, out)


def make_all(tables: dict, fig_dir: Path, energy_extra_runs=()) -> list[Path]:
    fig_dir = Path(fig_dir)
    energy_runs = tables.get("energy_runs")
    n_runs = int(energy_runs["used"].sum()) if energy_runs is not None and len(energy_runs) else None
    energy_summary = tables.get("energy_summary") or {}
    regime = energy_summary.get("regime", "sleep")
    weak = bool(energy_summary.get("weak"))
    plans = [
        ("1_tradeoff_fixes.png", lambda out: plot_tradeoff(tables["path_metrics"], out)),
        ("1_tradeoff_mah.png", lambda out: plot_tradeoff(tables["path_metrics"], out, battery=tables["battery_summary"])),
        ("2_battery.png", lambda out: plot_battery(tables["battery_summary"], out)),
        ("3_stay_f1.png", lambda out: plot_stay_f1(tables["stay_metrics"], out)),
        ("4_steps.png", lambda out: plot_steps(tables["step_metrics"], out)),
        ("5_reconstruct.png", lambda out: plot_reconstruct(tables["path_metrics"], out)),
        ("6_tradeoff_energy.png", lambda out: plot_energy_tradeoff(tables["path_metrics"], tables.get("energy_policy"),
                                                                   out, energy_extra_runs, n_runs, regime, weak,
                                                                   tables.get("energy_estimates"))),
    ]
    made = []
    for name, draw in plans:
        out = fig_dir / name
        result = draw(out)
        if result is None:
            # 이번 데이터로는 그리지 않는 그래프인데 이전 실행의 그림이 남아 있으면 지금 결과인 줄 알고 보게 된다.
            out.unlink(missing_ok=True)
        else:
            made.append(result)
    return made
