"""sessions.yaml·experiments.yaml 읽기(설계 7-1). 경로는 모두 설정 파일이 있는 폴더 기준이다."""
from __future__ import annotations

import itertools
import math
import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import yaml

from .replay import RunSpec

# holdout: Q 표를 고정한 뒤(docs/research/q-table-freeze.md) 받은 정답 기록. 학습·설정 고르기(qlearn·qnested·tune)는
# pilot·eval만 읽으므로 holdout은 experiments_holdout.yaml로 한 번만 평가한다.
USES = {"pilot", "eval", "battery", "holdout"}
# 배터리 회차인데 시스템 GPS가 정책과 상관없이 켜져 있던 정도(sessions.yaml 머리말 참고). 이런 회차는 정책 비교에서 뺀다.
GPS_LEAK = {None, "full", "partial"}
# 통학이 아닌 배터리 회차(집에 둔 정지, 주말 외출). 방식 이름 뒤에 @장면을 붙여 통학 회차와 따로 요약한다.
SCENES = {None, "home", "outing"}


def load_sessions(path: Path) -> list[dict]:
    """세션 목록. use는 pilot(파라미터 정하기)·eval(평가, 파라미터를 정할 때 보지 않는다)·battery(배터리 실험)·
    holdout(표 고정 뒤 받은 정답 기록, 사전 고정 평가에만 쓴다)."""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    out = []
    for s in data.get("sessions") or []:
        if s.get("use") not in USES:
            raise ValueError(f"세션 {s.get('id')}: use는 {sorted(USES)} 중 하나여야 합니다")
        if s.get("gps_leak") not in GPS_LEAK:
            raise ValueError(f"세션 {s.get('id')}: gps_leak은 full·partial 중 하나이거나 비워야 합니다")
        if s.get("scene") not in SCENES:
            raise ValueError(f"세션 {s.get('id')}: scene은 home·outing 중 하나이거나 비워야 합니다")
        out.append({"id": str(s["id"]), "use": s["use"], "course": s.get("course"), "carry": s.get("carry"),
                    "note": s.get("note"), "until_ms": _until_ms(s),
                    "still_until_ms": _until_ms(s, "still_until"), "stops_ms": _stops_ms(s),
                    "gps_leak": s.get("gps_leak"), "scene": s.get("scene")})
    ids = [s["id"] for s in out]
    if len(ids) != len(set(ids)):
        raise ValueError("sessions.yaml에 같은 id가 두 번 있습니다")
    return out


def _until_ms(s: dict, key: str = "until") -> int | None:
    """배터리 회차를 이 시각에서 자른다(도착한 뒤 [기록 종료]를 늦게 누른 회차). 시간대가 붙은 ISO 시각만 받는다
    — 'YYYY-MM-DDTHH:MM:SS+09:00'. 시간대가 없으면 PC 시간대로 읽혀 회차가 엉뚱하게 잘릴 수 있어 오류로 멈춘다."""
    v = s.get(key)
    if v is None:
        return None
    t = v if isinstance(v, datetime) else datetime.fromisoformat(str(v))
    if t.tzinfo is None:
        raise ValueError(f"세션 {s.get('id')}: {key}에는 시간대를 붙인다(예: 2026-11-17T17:12:30+09:00)")
    return int(t.timestamp() * 1000)


def _stops_ms(s: dict) -> list[tuple[int, int]]:
    """이동 중간의 체류 구간 stops: [{from, to}](시간대가 붙은 ISO 시각). 시간순이고 겹치지 않으며 until 앞에서 끝나야 한다."""
    out = []
    for stop in s.get("stops") or []:
        a, b = (_until_ms({"id": s.get("id"), **stop}, k) for k in ("from", "to"))
        if a is None or b is None or a >= b or (out and a < out[-1][1]):
            raise ValueError(f"세션 {s.get('id')}: stops는 from < to이고 시간순으로 겹치지 않아야 합니다: {stop}")
        out.append((a, b))
    until = _until_ms(s)
    if out and until is not None and out[-1][1] >= until:
        raise ValueError(f"세션 {s.get('id')}: stops는 until 앞에서 끝나야 합니다")
    return out


def _as_list(v) -> list:
    if v is None:
        return [None]
    return list(v) if isinstance(v, (list, tuple)) else [v]


def _grid(d: dict | None) -> list[tuple]:
    """{k: 값 또는 값 목록} → 모든 조합의 (이름, 값) 튜플 목록. 값은 CLI에 그대로 넘기려고 문자열로 바꾼다."""
    if not d:
        return [()]
    keys = sorted(d)
    combos = itertools.product(*[_as_list(d[k]) for k in keys])
    return [tuple((k, _str(v)) for k, v in zip(keys, combo)) for combo in combos]


def _str(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def expand_runs(runs: list[dict], default_ttff) -> list[RunSpec]:
    """runs 항목마다 detector·params·detector_params·stay_params·ttff·os_grid_ms·os_grid_idle_ms·os_grid_idle_after_ms의
    목록을 모두 곱해 재생 설정을 만든다."""
    out: list[RunSpec] = []
    for r in runs:
        for det, p, dp, sp, ttff, grid, idle, idle_after in itertools.product(
                _as_list(r.get("detector", "os")), _grid(r.get("params")), _grid(r.get("detector_params")),
                _grid(r.get("stay_params")), _as_list(r.get("ttff", default_ttff)),
                _as_list(r.get("os_grid_ms", 0)), _as_list(r.get("os_grid_idle_ms", 0)),
                _as_list(r.get("os_grid_idle_after_ms", 0))):
            spec = RunSpec(r["policy"], det or "os", p, dp, float(ttff or 0), sp, int(grid or 0),
                           os_grid_idle_ms=int(idle or 0), os_grid_idle_after_ms=int(idle_after or 0))
            if spec not in out:
                out.append(spec)
    return out


def _methods(items) -> list[dict]:
    """복원 방법. 문자열이면 그 method, 사전이면 {name, method, hmm}(같은 method를 조정값만 바꿔 여러 번 쓸 때)."""
    out = []
    for m in items or []:
        if isinstance(m, str):
            out.append({"name": m, "method": m, "hmm": None})
        else:
            out.append({"name": m.get("name", m["method"]), "method": m["method"], "hmm": m.get("hmm")})
    return out


@dataclass
class Experiment:
    base: Path
    sessions_file: Path
    data_dir: Path
    results_dir: Path
    package_dir: Path
    dart: str | None
    uses: list[str]
    runs: list[RunSpec]
    step_detectors: list[str]
    truth_max_accuracy_m: float = 20
    truth_min_hop_m: float = 10
    stay_min_truth_s: float = 600
    stay_min_overlap: float = 0.5
    stay_max_distance_m: float = 100
    local_straight: bool = True
    reconstruct: dict = field(default_factory=dict)
    battery: dict = field(default_factory=dict)
    tune: dict = field(default_factory=dict)
    stats: dict = field(default_factory=dict)
    plots: bool = True
    energy: dict | None = None      # 배터리 추정 모델 설정. None이면 모델을 돌리지 않는다(2026-11-21 설계 6장)
    stride: dict | None = None      # 개인 보폭 학습 평가 설정. None이면 stride 표를 내지 않는다(2026-11-21 설계 5장)


def load_experiment(path: Path, data_dir: Path | None = None, results_dir: Path | None = None) -> Experiment:
    path = Path(path).resolve()
    base = path.parent
    c = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    truth = c.get("truth") or {}
    stays = c.get("stays") or {}
    rec = c.get("reconstruct") or {}
    bat = c.get("battery") or {}
    tune = c.get("tune") or {}
    st = c.get("stats") or {}
    ttff = c.get("ttff", 0)
    runs = expand_runs(c.get("runs") or [], ttff)
    return Experiment(
        base=base,
        sessions_file=base / c.get("sessions", "sessions.yaml"),
        data_dir=Path(data_dir) if data_dir else base / c.get("data_dir", "data/sessions"),
        results_dir=Path(results_dir) if results_dir else base / c.get("results_dir", "results"),
        package_dir=base / c.get("footstep_core", "../packages/footstep_core"),
        dart=c.get("dart"),
        uses=list(c.get("use", ["pilot", "eval"])),
        runs=runs,
        step_detectors=list(c.get("step_detectors", ["os", "brajdic", "adaptive"])),
        truth_max_accuracy_m=float(truth.get("max_accuracy_m", 20)),
        truth_min_hop_m=float(truth.get("min_hop_m", 10)),
        stay_min_truth_s=float(stays.get("min_truth_stay_s", 600)),
        stay_min_overlap=float(stays.get("min_overlap", 0.5)),
        stay_max_distance_m=float(stays.get("max_distance_m", 100)),
        local_straight=bool(c.get("local_straight", True)),
        reconstruct={"enabled": bool(rec.get("enabled", False)),
                     # Windows가 9090을 예약할 때가 있어 다른 포트로 띄운 서버를 환경변수로 가리킨다(토큰과 같은 방식).
                     "server_url": os.environ.get("TF_SERVER_URL") or rec.get("server_url", "http://localhost:9090"),
                     # 실제 토큰을 YAML(저장소에 커밋됨)에 적지 않게 환경변수가 우선한다. YAML 기본값은 로컬 더미 토큰이다.
                     "token": os.environ.get("TF_TOKEN") or rec.get("token", "dev-fake-token"),
                     # 정답 점을 도로에 맞출 OSRM(road_truth.py). 서버 복원을 켤 때만 쓴다.
                     "osrm_url": os.environ.get("TF_OSRM_URL") or rec.get("osrm_url", "http://localhost:5001"),
                     "timeout_s": float(rec.get("timeout_s", 120)),
                     "skip_all_fallback": bool(rec.get("skip_all_fallback", True)),
                     "methods": _methods(rec.get("methods", ["straight", "osrm_match_radius", "hmm_steps"]))},
        battery={"use": list(bat.get("use", ["battery"])),
                 "current_units": dict(bat.get("current_units") or {}),
                 "align_steps": bool(bat.get("align_steps", True)),
                 "dumps": base / bat["dumps"] if bat.get("dumps") else None,
                 "package": bat.get("package", "com.travelfootsteps.app"),
                 "baseline": bat.get("baseline"),
                 "day": dict(bat["day"]) if bat.get("day") else None},
        tune={"runs": expand_runs(tune.get("runs") or [], ttff),
              "betas": [float(b) for b in tune.get("betas", [2, 5, 10, 20, 50])],
              "sigmas": [float(s) for s in tune.get("sigmas", [3, 5, 10])]},
        stats={"targets": _targets(st.get("target")),
               "use": list(st.get("use", ["eval"])),
               "metrics": list(st.get("metrics", ["p95_m", "gps_on_s", "fixes"])),
               "bootstrap": int(st.get("bootstrap", 2000)),
               "seed": int(st.get("seed", 0))},
        plots=bool(c.get("plots", True)),
        energy=_energy(c.get("energy")),
        stride=_stride(c.get("stride"), runs),
    )


STRIDE_RUN_KEYS = ("fixed_run", "learn_run", "fallback_run")


def _stride(s: dict | None, runs: list[RunSpec]) -> dict | None:
    """개인 보폭 학습 평가 설정(2026-11-21 설계 5장). 블록이 없으면 None이라 stride_runs·stride_choice를 내지 않는다.
    세 재생 이름(고정판·학습판·큰 분위수판)은 꼭 적고 서로 달라야 하며, 모두 runs가 만드는 재생 이름이어야 한다 —
    아니면 무엇을 견줄지 몰라 멈춘다(이름이 틀려 견줄 쌍이 없으면 pilot 규칙이 조용히 기본 학습판을 고르기 때문이다).
    max_extra_exceed(허용하는 초과율 차이)는 0 이상의 유한한 수다."""
    if s is None:
        return None
    if not isinstance(s, dict):
        raise ValueError(f"stride는 {', '.join(STRIDE_RUN_KEYS)}를 적은 사전이어야 합니다: {s!r}")
    missing = [k for k in STRIDE_RUN_KEYS if not s.get(k)]
    if missing:
        raise ValueError(f"stride 블록에 {', '.join(missing)}가 없습니다")
    names = {k: str(s[k]) for k in STRIDE_RUN_KEYS}
    if len(set(names.values())) != len(names):
        raise ValueError("stride의 fixed_run·learn_run·fallback_run은 서로 달라야 합니다: " +
                         ", ".join(f"{k}={v!r}" for k, v in names.items()))
    try:
        extra = float(s.get("max_extra_exceed", 0.05))
    except (TypeError, ValueError):
        raise ValueError(f"stride.max_extra_exceed는 숫자여야 합니다: {s.get('max_extra_exceed')!r}") from None
    if not math.isfinite(extra) or extra < 0:
        raise ValueError(f"stride.max_extra_exceed는 0 이상의 유한한 수여야 합니다: {extra}")
    labels = {r.label for r in runs}
    absent = [f"{k}={v!r}" for k, v in names.items() if v not in labels]
    if absent:
        have = list(dict.fromkeys(r.label for r in runs if r.policy == "step_budget"))
        raise ValueError(f"stride의 {', '.join(absent)}가 runs의 재생 이름에 없습니다 — step_budget 재생: {have}")
    return {**names, "max_extra_exceed": extra}


def _targets(value) -> list[str]:
    """stats.target: 제안 방식 하나(문자열) 또는 여럿(목록). 짝 비교는 목록의 방식마다 한 번씩 돈다."""
    if value is None:
        return []
    return [str(v) for v in value] if isinstance(value, (list, tuple)) else [str(value)]


ENERGY_REGIMES = {"sleep", "awake"}


def _energy(e: dict | None) -> dict | None:
    """배터리 추정 모델 설정(2026-11-21 설계 6장). 블록이 없으면 None이라 모델을 돌리지 않는다(기존 결과 그대로)."""
    if e is None:
        return None
    regime = str(e.get("regime", "sleep"))
    if regime not in ENERGY_REGIMES:
        raise ValueError(f"energy.regime은 {sorted(ENERGY_REGIMES)} 중 하나여야 합니다: {regime}")
    return {"regime": regime, "min_hours": float(e.get("min_hours", 0.4)),
            "min_support": int(e.get("min_support", 2)), "bootstrap": int(e.get("bootstrap", 2000)),
            "seed": int(e.get("seed", 0)), "plot_extra_runs": [str(r) for r in e.get("plot_extra_runs") or []]}
