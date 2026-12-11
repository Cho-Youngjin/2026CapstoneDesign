"""표 기반 Q-학습으로 측위 시점을 배운다(2026-11-30 교수님 피드백: 룰 기반만으로는 약하다 → 학습 요소).

환경은 재생(footstep_core ReplayEngine)과 같은 측위 규칙을 쓴다. 시각 t에 요청하면 gps.csv에서 t 이후(같으면 그
시각) 첫 행을 받고, 15초 안에 없으면 실패다(ttff 0). 결정은 측위 응답(성공·실패)마다 한 번 내린다(준마르코프 결정 과정).

- 상태(4×4×3×3 = 144칸): 최근 60초 걸음 수 구간, 걸음으로 설명되지 않는 속도 구간(마지막 두 측위 사이 거리 − 걸음 수
  × 보폭, ÷ 시간), 마지막 측위 오차 구간, 연속 실패 수. 보폭은 여기와 아래 걸음 예산에 들어가는 학습 파라미터다.
- 행동: (최대 대기 w초, 걸음 예산 b m). 다음 요청은 w초 뒤, 또는 그 전에 '마지막 측위 오차 + 그 뒤 걸음 수 × 보폭 > b'가
  되는 때(D의 보행 예산과 같은 꼴, 마지막 측위 뒤 5초 안에는 재지 않는다). 실패가 이어지는 동안은 w만 쓴다.
- 보상: −(걷기·정지 구간 정답 점의 경로 오차 합, m·h) − λ × (요청 수 × 측위 1회 소모 0.17mAh).
  탈것 구간(board~alight) 정답 점은 오차에서 뺀다 — 교수님 피드백(11/30): 교통수단 구간 정확도는 챙기지 않는다.

보폭 변형(variant): none(걸음을 안 쓴다), fixed(0.75m), learned(D의 StrideLearner를 옮긴 것).
"""
from __future__ import annotations

import argparse
import json
import math
import random
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from .geo import LocalProjection, point_to_segments_distance
from .session import Interval, in_intervals, load_session, read_csv, truth_points, vehicle_intervals

ROOT = Path(__file__).resolve().parents[1]

FIX_TIMEOUT_MS = 15_000
MIN_GAP_MS = 5_000
FIX_MAH = 0.17           # 측위 1회 소모(집 밤 B−D 차이로 추정, 2026-11-30)
TRUTH_MAX_ACC_M = 20.0
STRIDE_M = 0.75

WAITS_S = (15, 30, 60, 120, 300, 600)
BUDGETS_M = (35.0, 50.0, 75.0, math.inf)
# run_episode의 raw_features 순서(Fitted Q Iteration 입력, analysis.fqi)
RAW_FEATURES = ("cadence_60s", "unexplained_speed", "last_accuracy", "failures", "since_fix_s", "turn_deg",
                "activity", "steps_since_fix")
# retry 안전장치 걸음 수: 가장 작은 걸음 예산(35m) ÷ 기본 보폭 0.75m의 올림(Options.retry)
RETRY_STEPS = 47
# cost=gpstime: 요청 하나 + GPS 켜진 초마다(analysis.energy_gps, 수면 체제 21회차 최소제곱, 2026-12-02)
GPS_REQ_MAH = 0.22
GPS_ON_MAH_PER_S = 0.0378

CAD_EDGES = (1, 21, 81)          # 최근 60초 걸음 수: 0 / 1~20 / 21~80 / 81~
SPEED_EDGES = (0.5, 3.0, 8.0)    # 걸음으로 설명되지 않는 속도(m/s)
ACC_EDGES = (10.0, 25.0)         # 마지막 측위 오차(m)
N_STATES = 4 * 4 * 3 * 3

# 학습 추가(2026-12-01 밤, Options로 켠다). 기본 상태 뒤에 곱해 붙인다.
SINCE_EDGES = (60.0, 300.0, 900.0)   # 마지막 성공 측위 뒤 경과(초) — 실패가 이어질 때(지하철·실내) 구분
TURN_EDGES = (30.0, 90.0)            # 마지막 세 측위의 방향 변화(도) — 두 구간 모두 10m 이상일 때만, 아니면 0
ACTIVITY_CODES = {"STILL": 1, "WALKING": 2, "ON_FOOT": 2, "RUNNING": 2, "IN_VEHICLE": 3, "ON_BICYCLE": 3}
EXTRA_SIZES = {"since": 4, "turn": 3, "activity": 4}


@dataclass(frozen=True)
class Options:
    """학습 설정. 기본값이면 처음 설계와 똑같다.

    - extra: 상태에 더할 특징(since·turn·activity)
    - reward: 오차 점수 — linear(거리), square(거리² ÷ 10, 큰 오차 중시), hinge(2 × max(거리 − 5m, 0)),
      proxy·proxysq(정답 없이 걸은 거리와 측위 사이 직선 거리로 어림한 오차, proxy_span_error — 실사용 기록용)
    - cost: 측위 비용 — request(요청마다 0.17mAh), fail3x(실패는 GPS가 15초 켜져 3배)
    - stride_carry: learned 변형에서 보폭 초기값을 학습 세션들에서 미리 배운 값(같은 사람)으로 시작
    - retry: 실패가 이어지는 동안에도 실패 응답 뒤 RETRY_STEPS걸음을 걸으면 다시 잰다(안전장치, 2026-12-01). 기본 설계는
      실패 중 걸음으로 깨우지 않아, 두 번 실패 뒤 표가 600초 대기를 고르면 지하철에서 내려 걷는 10분(725걸음)을 재지
      않았다(LOSO 앙상블 표, 걷기 P95 264m). 이 실패를 본 뒤 더한 규칙이다(사후).
    """
    extra: tuple[str, ...] = ()
    reward: str = "linear"
    cost: str = "request"
    stride_carry: bool = False
    retry: bool = False
    veh_weight: float = 0.0     # 탈것 구간 정답 점의 오차를 이 비중으로 보상에 넣는다(연구 5번, 0이면 처음 설계대로 뺌)
    # 걷는 동안 걸음 확인 간격(초, 2026-12-04). 0이면 걸음을 읽기 시각에 그대로 본다(처음 설계·고정 표). 주면 폰 수면
    # 체제처럼 그 간격(새 걸음 60초 없으면 30초)의 격자 시각에만 걸음을 넘기는 세션으로 배운다(with_os_grid).
    grid_s: int = 0

    @property
    def n_states(self) -> int:
        n = N_STATES
        for e in self.extra:
            n *= EXTRA_SIZES[e]
        return n

    @property
    def tag(self) -> str:
        parts = list(self.extra)
        if self.reward != "linear":
            parts.append(self.reward)
        if self.cost != "request":
            parts.append(self.cost)
        if self.stride_carry:
            parts.append("carry")
        if self.retry:
            parts.append("retry")
        if self.veh_weight:
            parts.append(f"veh{self.veh_weight:g}")
        if self.grid_s:
            parts.append(f"grid{self.grid_s}")
        return "+".join(parts) or "base"


BASE = Options()


def proxy_span_error(chord_m: float, walked_m: float, dt_s: float, square: bool = False,
                     vehicle_mps: float = 3.0) -> float:
    """정답 없이 두 측위 사이 직선 경로의 오차를 어림한다(2026-12-02, 연구 2번 — 폰·서버가 실사용 기록만으로 배울 보상).

    걸은 거리 L(걸음 × 보폭)이 두 측위 사이 직선 거리 C보다 길면 그 사이 경로가 휘었다. 가장 단순한 모양(꼭짓점 하나인
    이등변 삼각형)으로 보면 직선에서 가장 먼 거리는 h = √(L² − C²) ÷ 2이고, 1초마다 정답 점이 있다고 칠 때 거리 합은
    평균 h/2 × 초(제곱 보상이면 h²/3 ÷ 10 × 초)다. 걸음으로 설명되지 않는 속도가 vehicle_mps 이상이면 탈것으로 보고
    0으로 둔다(정답 보상도 탈것 구간을 뺀다 — 여기서는 정책이 아는 것만 쓴다)."""
    dt_s = max(dt_s, 1.0)
    if max(chord_m - walked_m, 0.0) / dt_s >= vehicle_mps:
        return 0.0
    h = math.sqrt(max(walked_m * walked_m - chord_m * chord_m, 0.0)) / 2
    return dt_s * (h * h / 3 / 10 if square else h / 2)


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """footstep_core geo.dart의 haversineMeters와 같은 식(반지름 6,371,008.8m). 정책 안의 거리를 Dart와 똑같이 재야
    배운 표가 재생에서 같은 측위를 낸다(평면 근사로는 보폭 학습 경계에서 걸음 하나가 갈렸다, 2026-12-01)."""
    r = math.radians
    s_lat = math.sin(r(lat2 - lat1) / 2)
    s_lng = math.sin(r(lng2 - lng1) / 2)
    a = s_lat * s_lat + math.cos(r(lat1)) * math.cos(r(lat2)) * s_lng * s_lng
    return 2 * 6371008.8 * math.asin(min(1.0, math.sqrt(a)))


def actions_for(variant: str) -> list[tuple[int, float]]:
    budgets = (math.inf,) if variant == "none" else BUDGETS_M
    return [(w, b) for w in WAITS_S for b in budgets]


# ---------------------------------------------------------------- 데이터


@dataclass
class SimSession:
    sid: str
    start_ms: int
    end_ms: int
    gps_t: np.ndarray
    gps_xy: np.ndarray
    gps_acc: np.ndarray
    gps_ll: np.ndarray         # (위도, 경도) — 정책 안의 거리는 Dart와 같은 haversine으로 잰다
    step_t: np.ndarray
    step_cum: np.ndarray
    truth_t: np.ndarray        # 정확도 20m 이하 정답 점 전부
    truth_xy: np.ndarray
    truth_veh: np.ndarray      # 그 점이 탈것 구간인가
    proj: LocalProjection
    vehicles: list[Interval] = field(default_factory=list)
    act_t: np.ndarray = field(default_factory=lambda: np.zeros(0))     # 구글 활동 인식(activity.csv)
    act_code: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=int))
    # 걸음 확인 격자(with_os_grid): 읽기마다 정책에 넘어가는 시각. None이면 읽기 시각 그대로 넘긴다(처음 설계).
    deliver_t: np.ndarray | None = None
    grid_ms: int = 0
    # 재생기의 재생 범위(SessionData.startMs·endMs): 센서 기록(gps·accel·os_steps·activity·battery)의 가장 이른·늦은 시각.
    # 격자는 이 시작 시각부터 센다. 0이면 start_ms·end_ms를 쓴다.
    data_start_ms: int = 0
    data_end_ms: int = 0

    def activity_before(self, t_ms: float) -> int:
        """t_ms 직전 활동 인식 결과: 0 모름, 1 정지, 2 걷기, 3 탈것."""
        i = int(np.searchsorted(self.act_t, t_ms, side="left")) - 1
        return int(self.act_code[i]) if i >= 0 else 0

    @property
    def hours(self) -> float:
        return (self.end_ms - self.start_ms) / 3.6e6

    def cum_at(self, t_ms: float) -> float:
        """t_ms까지 정책에 넘어간 누적 걸음(그 시각 포함). 격자가 있으면 넘긴 시각(deliver_t)으로 센다."""
        times = self.step_t if self.deliver_t is None else self.deliver_t
        i = int(np.searchsorted(times, t_ms, side="right")) - 1
        return float(self.step_cum[i]) if i >= 0 else 0.0

    def cum_read_at(self, t_ms: float) -> float:
        """읽기 시각이 t_ms 이하인 누적 걸음. 정책의 최근 60초 걸음은 걸음 기록의 읽기 시각으로 센다(QTablePolicy
        _totalAt — OS 감지기는 묶인 걸음을 읽은 시각에 둔다). 격자가 없으면 cum_at과 같다."""
        i = int(np.searchsorted(self.step_t, t_ms, side="right")) - 1
        return float(self.step_cum[i]) if i >= 0 else 0.0

    def cum_before(self, t_ms: float) -> float:
        """t_ms 직전까지의 누적 걸음(그 시각 기록은 뺀다). 재생은 같은 시각의 측위 응답을 걸음 기록보다 먼저 넘기므로,
        측위 시각에 정책이 아는 걸음은 이것이다(2026-12-01 Dart 재생과 대조해 맞춤)."""
        i = int(np.searchsorted(self.step_t, t_ms, side="left")) - 1
        return float(self.step_cum[i]) if i >= 0 else 0.0

    def time_reaching(self, target: float) -> float:
        """정책에 넘어간 누적 걸음 수가 target 이상이 되는 첫 시각(격자가 있으면 그 읽기를 넘긴 격자 시각). 없으면 inf."""
        j = int(np.searchsorted(self.step_cum, target, side="left"))
        if j >= len(self.step_t):
            return math.inf
        return float(self.step_t[j] if self.deliver_t is None else self.deliver_t[j])

    def dist(self, i: int, j: int) -> float:
        return haversine_m(*self.gps_ll[i], *self.gps_ll[j])

    def request(self, t_ms: float) -> tuple[float, int | None]:
        """재생과 같은 응답: t 이후 첫 GPS 행이 15초 안이면 (그 시각, 행), 아니면 (t + 15초, None)."""
        i = int(np.searchsorted(self.gps_t, t_ms, side="left"))
        if i < len(self.gps_t) and self.gps_t[i] <= t_ms + FIX_TIMEOUT_MS:
            return float(self.gps_t[i]), i
        return t_ms + FIX_TIMEOUT_MS, None


def data_range_ms(path: Path) -> tuple[int, int]:
    """재생기 SessionData.startMs·endMs와 같은 범위: 센서 파일 다섯의 시각 열 최솟값·최댓값(읽지 못하는 시각은 뺀다).
    기록이 없으면 (0, 0)."""
    lo, hi = math.inf, -math.inf
    for name in ("gps.csv", "accel.csv", "os_steps.csv", "activity.csv", "battery.csv"):
        f = path / name
        # 0바이트 파일(adb pull이 끊긴 경우)·t_ms 열이 없는 파일은 read_csv처럼 빈 기록으로 본다.
        if not f.exists() or f.stat().st_size == 0:
            continue
        try:
            raw = pd.read_csv(f, usecols=["t_ms"], dtype=str, on_bad_lines="skip")["t_ms"]
        except ValueError:
            continue
        t = pd.to_numeric(raw, errors="coerce").dropna()
        if len(t):
            lo, hi = min(lo, float(t.min())), max(hi, float(t.max()))
    return (int(lo), int(hi)) if math.isfinite(lo) else (0, 0)


def load_sim_session(path: Path) -> SimSession:
    sess = load_session(path)
    gps = sess.gps.sort_values("t_ms", kind="stable").reset_index(drop=True)
    proj = LocalProjection(float(gps["lat"].iloc[0]), float(gps["lng"].iloc[0]))
    steps = read_csv(path / "os_steps.csv", ["t_ms", "kind", "value"], ["t_ms"])
    steps = steps[steps["kind"] == "count"].copy()
    steps["value"] = pd.to_numeric(steps["value"], errors="coerce")
    steps = steps.dropna(subset=["value"])
    if len(steps):
        # 부팅 뒤 누적값이라 재부팅하면 줄어든다: 차이만 모으고 음수는 0으로 둔다.
        inc = np.clip(np.diff(steps["value"].to_numpy(dtype=float), prepend=steps["value"].iloc[0]), 0, None)
        step_t, step_cum = steps["t_ms"].to_numpy(dtype=float), np.cumsum(inc)
    else:
        step_t, step_cum = np.array([0.0]), np.array([0.0])
    truth = truth_points(gps, TRUTH_MAX_ACC_M)
    veh = vehicle_intervals(sess)
    act = read_csv(path / "activity.csv", ["t_ms", "type", "confidence"], ["t_ms"])
    data_start, data_end = data_range_ms(path)
    return SimSession(
        data_start_ms=data_start, data_end_ms=data_end,
        act_t=act["t_ms"].to_numpy(dtype=float),
        act_code=np.array([ACTIVITY_CODES.get(str(x).upper(), 0) for x in act["type"]], dtype=int),
        sid=sess.session_id, start_ms=int(sess.start_ms), end_ms=int(sess.end_ms),
        gps_t=gps["t_ms"].to_numpy(dtype=float), gps_xy=proj.to_xy(gps["lat"].to_numpy(), gps["lng"].to_numpy()),
        gps_acc=gps["accuracy_m"].to_numpy(dtype=float), gps_ll=gps[["lat", "lng"]].to_numpy(dtype=float),
        step_t=step_t, step_cum=step_cum,
        truth_t=truth["t_ms"].to_numpy(dtype=float),
        truth_xy=proj.to_xy(truth["lat"].to_numpy(), truth["lng"].to_numpy()).reshape(-1, 2),
        truth_veh=in_intervals(truth["t_ms"].to_numpy(), veh), proj=proj, vehicles=veh)


GRID_IDLE_MS = 30_000        # 폰 수면 체제: 새 걸음이 GRID_IDLE_AFTER_MS 없으면 이 간격으로 깬다(cpu_mode.dart)
GRID_IDLE_AFTER_MS = 60_000


def grid_deliver_times(step_t: np.ndarray, step_inc: np.ndarray, start: float, end: float, active: int,
                       idle: int = GRID_IDLE_MS, idle_after: int = GRID_IDLE_AFTER_MS) -> np.ndarray:
    """재생기 _adaptiveGrid(replay_engine.dart)와 같은 규칙으로 걸음 읽기마다 정책에 넘길 격자 시각을 정한다.

    시작 시각부터 격자 시각을 차례로 정하며 읽기 시각 이후(같으면 그 시각) 첫 격자 시각에 넘긴다. 다음 간격은 그 격자에
    새 걸음(누적값이 는 읽기, 첫 읽기는 기준)을 넘겼거나 마지막 새 걸음이 idle_after 안쪽이면 active, 아니면 idle이다."""
    if active <= 0 or idle <= 0 or idle_after <= 0:
        raise ValueError(f"격자 간격은 양수여야 합니다: {active}, {idle}, {idle_after}")
    deliver = np.empty(len(step_t), dtype=float)
    n, i, t, last_step = len(step_t), 0, float(start), float(start)
    while True:
        stepped = False
        while i < n and step_t[i] <= t:
            deliver[i] = t
            if step_inc[i] > 0:
                stepped = True
                last_step = max(last_step, float(step_t[i]))
            i += 1
        if t >= end and i >= n:
            break
        t += active if stepped or t - last_step < idle_after else idle
    return deliver


def with_os_grid(ss: SimSession, active_ms: int) -> SimSession:
    """걷는 동안 active_ms마다(새 걸음 60초 없으면 30초) 깨어 걸음을 넘기는 폰 수면 체제 세션(2026-12-04).
    active_ms가 0이면 그대로(읽기 시각에 넘긴다)."""
    if not active_ms:
        return ss
    inc = np.diff(ss.step_cum, prepend=0.0)
    start = ss.data_start_ms or ss.start_ms
    end = ss.data_end_ms or ss.end_ms
    deliver = grid_deliver_times(ss.step_t, inc, start, end, active_ms)
    return replace(ss, deliver_t=deliver, grid_ms=int(active_ms))


# ---------------------------------------------------------------- 보폭 학습(footstep_core StrideLearner와 같은 규칙)


class StrideLearner:
    max_acc, min_steps, min_legs, max_gap_steps = 20.0, 60, 2, 180
    min_baseline, acc_factor, min_straight, max_speed = 50.0, 3.0, 0.95, 2.5
    sample_min, sample_max, lo, hi, window, min_samples = 0.4, 1.4, 0.5, 1.2, 15, 3

    def __init__(self, initial: float = STRIDE_M, quantile: float = 0.75):
        self.initial, self.q = initial, quantile
        self.samples: list[float] = []
        self._restart(None)

    @property
    def stride(self) -> float:
        if len(self.samples) < self.min_samples:
            return self.initial
        return float(np.clip(np.quantile(self.samples, self.q), self.lo, self.hi))

    def _restart(self, fix):
        good = fix is not None and fix[3] <= self.max_acc
        self.start = self.last = fix if good else None
        self.steps = self.legs = 0
        self.path = 0.0
        self.pending = 0.0

    def on_fix(self, fix, steps: float, walking_only: bool):
        """fix = (t, 위도, 경도, 오차). 거리는 Dart와 같은 haversine으로 잰다."""
        if not walking_only or self.start is None or self.last is None:
            return self._restart(fix)
        self.pending += steps
        if self.pending > self.max_gap_steps:
            return self._restart(fix)
        if not fix[3] <= self.max_acc:
            return
        self.path += haversine_m(self.last[1], self.last[2], fix[1], fix[2])
        self.steps += self.pending
        self.legs += 1
        self.pending = 0.0
        self.last = fix
        base = haversine_m(self.start[1], self.start[2], fix[1], fix[2])
        if (self.legs < self.min_legs or self.steps < self.min_steps
                or base < max(self.min_baseline, self.acc_factor * (self.start[3] + fix[3]))):
            return
        secs = (fix[0] - self.start[0]) / 1000
        sample = base / self.steps
        if (self.path > 0 and base / self.path >= self.min_straight and secs > 0 and base / secs <= self.max_speed
                and self.sample_min <= sample <= self.sample_max):
            self.samples.append(sample)
            self.samples = self.samples[-self.window:]
        self._restart(fix)


# ---------------------------------------------------------------- 환경 한 바퀴


def _bucket(value: float, edges) -> int:
    return int(np.searchsorted(edges, value, side="right"))


@dataclass
class EpisodeResult:
    fixes: list[int]
    requests: int
    gps_on_s: float
    total_reward: float
    stride: float = STRIDE_M
    stride_samples: int = 0


def run_episode(ss: SimSession, q: np.ndarray, variant: str, lam: float, *, eps: float = 0.0,
                alpha: float = 0.0, gamma: float = 0.9, rng: random.Random | None = None,
                fixed_action: int | None = None, wait_from_request: bool = False,
                trace: list | None = None, opts: Options = BASE, stride_init: float = STRIDE_M,
                chooser=None, transitions: list | None = None) -> EpisodeResult:
    """한 세션을 처음부터 끝까지 돈다. alpha > 0이면 Q를 제자리에서 고친다. fixed_action이면 그 행동만 쓴다(검증용).

    대기 w는 응답 시각부터 잰다. wait_from_request면 요청 시각부터 잰다(Dart 고정 간격 정책과 같다, 검증용).
    trace를 주면 결정마다 (응답 시각, 상태, 행동, 다음 요청 시각)을 붙인다(학습된 표 설명·Dart 정책 대조용).
    chooser(raw 특징 벡터) → 행동 번호를 주면 표 대신 그것으로 고른다(Fitted Q Iteration, analysis.fqi). transitions를 주면
    (앞 raw, 앞 행동, 보상, 지금 raw, 끝남)을 붙인다 — 연속 특징은 raw_features 순서(RAW_FEATURES)다."""
    acts = actions_for(variant)
    use_steps = variant != "none"
    learner = StrideLearner(initial=stride_init) if variant == "learned" else None
    fixes: list[int] = []
    known: dict[int, float] = {}   # 측위마다 그 응답 때 정책이 알던 누적 걸음
    by_step = False                # 지금 요청을 걸음 예산이 바로 깨웠는가
    requests, failures, gps_on_ms, total = 0, 0, 0.0, 0.0
    prev_s = prev_a = prev_raw = None
    eval_mask = ~ss.truth_veh
    t_req = float(ss.start_ms)

    def stride() -> float:
        return learner.stride if learner else STRIDE_M

    def span_error(t0: float, t1: float, a_xy, b_xy) -> float:
        if opts.reward.startswith("proxy"):
            return 0.0      # 정답을 쓰지 않는다. 대리 오차는 측위가 잡힐 때 따로 더한다(proxy_span_error)
        span = (ss.truth_t > t0) & (ss.truth_t <= t1)
        sel = span if opts.veh_weight else eval_mask & span
        if not sel.any():
            return 0.0
        d = point_to_segments_distance(ss.truth_xy[sel], a_xy[None], b_xy[None])
        if opts.veh_weight:
            d = d * np.where(ss.truth_veh[sel], math.sqrt(opts.veh_weight) if opts.reward == "square" else opts.veh_weight, 1.0)
        if opts.reward == "square":
            d = d * d / 10
        elif opts.reward == "hinge":
            d = 2 * np.maximum(d - 5, 0)
        return float(d.sum())

    def known_at(t_out: float, t_req: float) -> float:
        """응답 시각에 정책이 아는 누적 걸음. 재생은 같은 밀리초의 걸음 기록을 미리 잡힌 측위 응답보다 늦게 넘긴다.
        단 그 걸음이 요청을 깨웠고 응답이 같은 밀리초면 걸음이 먼저다(2026-12-01 Dart 재생과 대조해 맞춤)."""
        if ss.deliver_t is not None:
            # 격자: 그 격자 시각의 걸음 묶음을 넘긴 뒤 측위 응답을 받는다(재생기 _scheduledFirst, 폰 WakeCycle).
            return ss.cum_at(t_out)
        return ss.cum_at(t_out) if by_step and t_out == t_req else ss.cum_before(t_out)

    def features(t: float, now_total: float) -> int:
        cad = now_total - ss.cum_read_at(t - 60_000) if use_steps else 0.0
        if len(fixes) >= 2:
            i, j = fixes[-2], fixes[-1]
            dt = max((ss.gps_t[j] - ss.gps_t[i]) / 1000, 1.0)
            dist = ss.dist(i, j)
            walked = (known[j] - known[i]) * stride() if use_steps else 0.0
            speed = max(dist - walked, 0.0) / dt
        else:
            speed = 0.0
        acc = ss.gps_acc[fixes[-1]] if fixes else 99.0
        s = (((_bucket(cad, CAD_EDGES) * 4 + _bucket(speed, SPEED_EDGES)) * 3 + _bucket(acc, ACC_EDGES)) * 3
             + min(failures, 2))
        for e in opts.extra:
            if e == "since":
                b = _bucket((t - ss.gps_t[fixes[-1]]) / 1000 if fixes else 1e9, SINCE_EDGES)
            elif e == "turn":
                b = 0
                if len(fixes) >= 3:
                    p, m, n = (ss.gps_xy[k] for k in fixes[-3:])
                    v1, v2 = m - p, n - m
                    n1, n2 = float(np.hypot(*v1)), float(np.hypot(*v2))
                    if n1 >= 10 and n2 >= 10:
                        ang = math.degrees(math.acos(float(np.clip(v1 @ v2 / (n1 * n2), -1, 1))))
                        b = _bucket(ang, TURN_EDGES)
            else:  # activity
                b = ss.activity_before(t)
            s = s * EXTRA_SIZES[e] + b
        return s

    def raw_features(t: float, now_total: float) -> np.ndarray:
        """구간으로 나누지 않은 연속 특징(RAW_FEATURES 순서). 표 상태와 같은 값을 쓰되 칸으로 자르지 않는다."""
        cad = now_total - ss.cum_read_at(t - 60_000) if use_steps else 0.0
        speed = 0.0
        if len(fixes) >= 2:
            i, j = fixes[-2], fixes[-1]
            dt = max((ss.gps_t[j] - ss.gps_t[i]) / 1000, 1.0)
            walked = (known[j] - known[i]) * stride() if use_steps else 0.0
            speed = max(ss.dist(i, j) - walked, 0.0) / dt
        acc = ss.gps_acc[fixes[-1]] if fixes else 99.0
        since = (t - ss.gps_t[fixes[-1]]) / 1000 if fixes else 3600.0
        turn = 0.0
        if len(fixes) >= 3:
            p, m, n = (ss.gps_xy[k] for k in fixes[-3:])
            v1, v2 = m - p, n - m
            n1, n2 = float(np.hypot(*v1)), float(np.hypot(*v2))
            if n1 >= 10 and n2 >= 10:
                turn = math.degrees(math.acos(float(np.clip(v1 @ v2 / (n1 * n2), -1, 1))))
        steps_since = now_total - known[fixes[-1]] if fixes and use_steps else 0.0
        return np.array([cad, min(speed, 40.0), min(acc, 99.0), min(failures, 5), min(since, 3600.0), turn,
                         float(ss.activity_before(t)), min(steps_since, 2000.0)], dtype=float)

    def choose(s: int) -> int:
        if fixed_action is not None:
            return fixed_action
        if rng is not None and eps > 0 and rng.random() < eps:
            return rng.randrange(len(acts))
        row = q[s]
        best = np.flatnonzero(row == row.max())
        return int(best[0]) if rng is None else int(rng.choice(list(best)))

    # 알려진 차이(2026-12-03 Codex 리뷰): 세션 끝 15초 안에 낸 요청이 끝을 넘겨 실패하면, 재생기는 끝에서 멈추지만 여기서는
    # 그 실패 응답까지 처리하고 GPS 시간도 끝 너머까지 센다(세션당 최대 15초, 측위 시각에는 영향 없음 — 14/14 일치).
    # 고정 표(docs/research/q-table-freeze.md)가 이 규칙으로 배워졌으므로 재현을 위해 그대로 둔다.
    while t_req < ss.end_ms:
        requests += 1
        t_out, idx = ss.request(t_req)
        gps_on_ms += t_out - t_req
        err = 0.0
        now_total = known_at(t_out, t_req)
        if idx is not None:
            known[idx] = now_total
            if fixes:
                last = fixes[-1]
                err = span_error(ss.gps_t[last], t_out, ss.gps_xy[last], ss.gps_xy[idx])
                if learner is not None:
                    steps = now_total - known[last]
                    secs = max((t_out - ss.gps_t[last]) / 1000, 1.0)
                    learner.on_fix((t_out, *ss.gps_ll[idx], ss.gps_acc[idx]), steps,
                                   walking_only=failures == 0 and steps / secs >= 1.2)
            else:
                err = span_error(-math.inf, t_out, ss.gps_xy[idx], ss.gps_xy[idx])
            fixes.append(idx)
            failures = 0
        else:
            failures += 1
        if opts.reward.startswith("proxy") and idx is not None and len(fixes) >= 2:
            err = proxy_span_error(ss.dist(fixes[-2], idx), (now_total - known[fixes[-2]]) * stride(),
                                   (t_out - ss.gps_t[fixes[-2]]) / 1000, square=opts.reward == "proxysq")
        if opts.cost == "gpstime":
            # 2026-12-02 연구 3번: 수면 체제 배터리 회차로 맞춘 '요청 + GPS 켜짐 시간' 모델(analysis.energy_gps)
            cost = GPS_REQ_MAH + GPS_ON_MAH_PER_S * (t_out - t_req) / 1000
        else:
            cost = FIX_MAH * (3 if opts.cost == "fail3x" and idx is None else 1)
        reward = -(err / 3600 + lam * cost)
        total += reward
        s = features(t_out, now_total)
        raw = raw_features(t_out, now_total) if (chooser is not None or transitions is not None) else None
        if transitions is not None and prev_raw is not None:
            transitions.append((prev_raw, prev_a, reward, raw, False))
        if alpha > 0 and prev_s is not None:
            q[prev_s, prev_a] += alpha * (reward + gamma * q[s].max() - q[prev_s, prev_a])
        a = chooser(raw) if chooser is not None else choose(s)
        w, b = acts[a]
        t_next = (t_req if wait_from_request else t_out) + w * 1000
        by_step = False
        if opts.retry and use_steps and failures > 0:
            # 안전장치: 실패 응답 뒤 RETRY_STEPS걸음을 걸으면(응답 뒤 5초 전이면 5초에) 대기보다 먼저 다시 잰다.
            t_step = ss.time_reaching(now_total + RETRY_STEPS)
            t_retry = max(t_step, t_out + MIN_GAP_MS)
            if t_retry < t_next:
                by_step = t_retry == t_step
                t_next = t_retry
        if math.isfinite(b) and use_steps and failures == 0 and fixes:
            last = fixes[-1]
            need = b - ss.gps_acc[last]
            steps_needed = max(math.floor(need / stride()) + 1, 1) if need > 0 else 1
            t_step = ss.time_reaching(known[last] + steps_needed)
            t_budget = max(t_step, ss.gps_t[last] + MIN_GAP_MS, t_out)
            if t_budget < t_next:
                # 걸음이 바로 깨운 요청인가: 걸음 시각에 그대로 잰다(5초 최소 간격·응답 전 초과로 미룬 것은 아니다).
                by_step = t_budget == t_step and t_step >= t_out and t_step >= ss.gps_t[last] + MIN_GAP_MS
                t_next = t_budget
        if trace is not None:
            trace.append((t_out, s, a, t_next))
        prev_s, prev_a, t_req, prev_raw = s, a, t_next, raw

    # 끝: 마지막 측위 뒤 정답 점은 마지막 측위 점까지 거리로 센다(다음 상태가 없는 마지막 보상).
    if fixes:
        last = fixes[-1]
        tail = span_error(ss.gps_t[last], math.inf, ss.gps_xy[last], ss.gps_xy[last])
        total -= tail / 3600
        if alpha > 0 and prev_s is not None:
            q[prev_s, prev_a] += alpha * (-tail / 3600 - q[prev_s, prev_a])
        if transitions is not None and prev_raw is not None:
            transitions.append((prev_raw, prev_a, -tail / 3600, prev_raw, True))
    return EpisodeResult(fixes, requests, gps_on_ms / 1000, total,
                         learner.stride if learner else STRIDE_M, len(learner.samples) if learner else 0)


def carried_stride(sessions: list[SimSession]) -> float:
    """같은 사람의 다른 세션들에서 미리 배운 보폭(세션마다 끝 보폭의 중앙값, 표본 3개 이상인 세션만).
    배우는 동안의 측위는 고정 30초로 둔다 — 정책에 따라 표본이 달라지지 않게."""
    acts = actions_for("learned")
    a30 = acts.index((30, math.inf))
    q = np.zeros((N_STATES, len(acts)))
    vals = []
    for ss in sessions:
        r = run_episode(ss, q, "learned", 0.0, fixed_action=a30, wait_from_request=True)
        if r.stride_samples >= StrideLearner.min_samples:
            vals.append(r.stride)
    return float(np.median(vals)) if vals else STRIDE_M


def train(sessions: list[SimSession], variant: str, lam: float, epochs: int = 120, seed: int = 0,
          gamma: float = 0.9, opts: Options = BASE, stride_init: float = STRIDE_M) -> np.ndarray:
    rng = random.Random(seed)
    q = np.zeros((opts.n_states, len(actions_for(variant))))
    order = [with_os_grid(s, opts.grid_s * 1000) for s in sessions]
    for e in range(epochs):
        frac = e / max(epochs - 1, 1)
        eps = max(0.02, 0.3 * (1 - frac / 0.7))
        alpha = max(0.02, 0.2 * (1 - frac))
        rng.shuffle(order)
        for ss in order:
            run_episode(ss, q, variant, lam, eps=eps, alpha=alpha, gamma=gamma, rng=rng, opts=opts,
                        stride_init=stride_init)
    return q


# ---------------------------------------------------------------- 평가


def walk_error(ss: SimSession, fix_t: np.ndarray, fix_xy: np.ndarray) -> dict:
    """걷기·정지 정답 점마다 측위를 시각순 직선으로 이은 경로까지 가장 가까운 거리(path_metrics의 local_straight와 같다)."""
    pts = ss.truth_xy[~ss.truth_veh]
    if len(fix_xy) == 0 or len(pts) == 0:
        return {"walk_mean_m": np.nan, "walk_p95_m": np.nan}
    order = np.argsort(fix_t, kind="stable")
    xy = fix_xy[order]
    starts, ends = (xy[:-1], xy[1:]) if len(xy) > 1 else (xy, xy)
    d = point_to_segments_distance(pts, starts, ends)
    return {"walk_mean_m": float(d.mean()), "walk_p95_m": float(np.percentile(d, 95))}


def vehicle_error(ss: SimSession, fix_t: np.ndarray, fix_xy: np.ndarray) -> float:
    """탈것 구간 정답 점의 P95(측위를 시각순 직선으로 이은 경로까지). 탈것 구간이 없으면 NaN."""
    pts = ss.truth_xy[ss.truth_veh]
    if len(fix_xy) == 0 or len(pts) == 0:
        return float("nan")
    xy = fix_xy[np.argsort(fix_t, kind="stable")]
    starts, ends = (xy[:-1], xy[1:]) if len(xy) > 1 else (xy, xy)
    return float(np.percentile(point_to_segments_distance(pts, starts, ends), 95))


def evaluate(ss: SimSession, q: np.ndarray, variant: str, lam: float, opts: Options = BASE,
             stride_init: float = STRIDE_M) -> dict:
    res = run_episode(ss, q, variant, lam, opts=opts, stride_init=stride_init)
    idx = np.array(res.fixes, dtype=int)
    row = {"fixes_per_hour": len(idx) / ss.hours, "requests_per_hour": res.requests / ss.hours,
           "gps_on_s": res.gps_on_s, "stride_end": res.stride, "stride_init": stride_init}
    row.update(walk_error(ss, ss.gps_t[idx], ss.gps_xy[idx]))
    row["vehicle_p95_m"] = vehicle_error(ss, ss.gps_t[idx], ss.gps_xy[idx])
    veh = in_intervals(ss.gps_t[idx], ss.vehicles) if len(idx) else np.array([], bool)
    vh = sum(v.end_ms - v.start_ms for v in ss.vehicles) / 3.6e6
    row["vehicle_fixes_per_hour"] = veh.sum() / vh if vh > 0 else np.nan
    return row


def replay_row(ss: SimSession, replay_dir: Path) -> dict:
    """Dart 재생 결과(fixes.csv)를 같은 지표로 잰다 — 기존 정책과 견줄 기준."""
    f = pd.read_csv(replay_dir / "fixes.csv")
    xy = ss.proj.to_xy(f["lat"].to_numpy(), f["lng"].to_numpy()).reshape(-1, 2)
    row = {"fixes_per_hour": len(f) / ss.hours}
    row.update(walk_error(ss, f["t_ms"].to_numpy(dtype=float), xy))
    veh = in_intervals(f["t_ms"].to_numpy(), ss.vehicles)
    vh = sum(v.end_ms - v.start_ms for v in ss.vehicles) / 3.6e6
    row["vehicle_fixes_per_hour"] = veh.sum() / vh if vh > 0 else np.nan
    return row


def load_all(root: Path = ROOT) -> tuple[list[SimSession], list[SimSession]]:
    """평가용·pilot 세션(path_metrics.csv의 use)을 읽는다. sid는 세션 폴더 이름으로 둔다(재생 결과 폴더와 같다)."""
    pm = pd.read_csv(root / "results/path_metrics.csv")
    out = {}
    for use in ("eval", "pilot"):
        lst = []
        for sid in sorted(pm[pm.use == use].session.unique()):
            ss = load_sim_session(root / "data/sessions" / sid)
            ss.sid = sid
            lst.append(ss)
        out[use] = lst
    return out["eval"], out["pilot"]


BASELINES = {"B": "fixed_30s-os-ttff0", "D": "step_budget-os-e_m=50-ttff0",
             "D_vgap30": "step_budget-os-e_m=50-vehicle_gap_s=30-ttff0"}

_WORKER: dict = {}


def _init_worker():
    _WORKER["ev"], _WORKER["pilot"] = load_all()


def _fold(job: tuple) -> list[dict]:
    """한 세션씩 빼는 평가의 한 겹: test 세션을 뺀 나머지(평가용 + pilot)로 배우고 test로 잰다.
    job[6](eval_grids, 초 튜플)을 주면 test를 그 걸음 확인 간격마다 따로 잰다(행의 eval_grid_s). 없으면 배운 간격 하나."""
    k, variant, lam, epochs, seed = job[:5]
    opts = job[5] if len(job) > 5 else BASE
    eval_grids = job[6] if len(job) > 6 else (opts.grid_s,)
    ev, pilot = _WORKER["ev"], _WORKER["pilot"]
    test = ev[k]
    others = [s for i, s in enumerate(ev) if i != k]
    # 보폭 이어 배우기: 같은 사람(평가용 세션은 모두 같은 팀원)의 다른 세션에서 배운 보폭으로 시작한다. pilot은 다른 사람도
    # 섞여 있어 넣지 않는다.
    stride0 = carried_stride(others) if opts.stride_carry and variant == "learned" else STRIDE_M
    q = train(others + pilot, variant, lam, epochs=epochs, seed=seed, opts=opts, stride_init=stride0)
    rows = []
    for g in eval_grids:
        row = {"session": test.sid, "variant": variant, "opts": opts.tag, "lam": lam, "seed": seed, "eval_grid_s": g}
        row.update(evaluate(with_os_grid(test, g * 1000), q, variant, lam, opts=opts, stride_init=stride0))
        rows.append(row)
    return rows


def run_loso(variants, lams, epochs: int, seeds: int, jobs: int, out: Path, opts: Options = BASE,
             baselines: bool = True, eval_grids: tuple[int, ...] | None = None) -> pd.DataFrame:
    from concurrent.futures import ProcessPoolExecutor
    ev, _ = load_all()
    grids = eval_grids or (opts.grid_s,)
    work = [(k, v, lam, epochs, s, opts, grids) for v in variants for lam in lams for s in range(seeds)
            for k in range(len(ev))]
    with ProcessPoolExecutor(max_workers=jobs, initializer=_init_worker) as pool:
        rows = [row for fold in pool.map(_fold, work, chunksize=1) for row in fold]
    for name, key in (BASELINES.items() if baselines else []):
        for ss in ev:
            r = {"session": ss.sid, "variant": name, "opts": "", "lam": np.nan, "seed": 0}
            r.update(replay_row(ss, ROOT / "results/replay" / ss.sid / key))
            rows.append(r)
    df = pd.DataFrame(rows)
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, index=False)
    return df


def summarize(df: pd.DataFrame) -> pd.DataFrame:
    keys = ["variant", "opts", "lam"] if "opts" in df else ["variant", "lam"]
    if "eval_grid_s" in df:
        keys.append("eval_grid_s")
    g = df.groupby(keys, dropna=False)
    return g.agg(n=("session", "count"), fph_mean=("fixes_per_hour", "mean"), fph_med=("fixes_per_hour", "median"),
                 veh_fph=("vehicle_fixes_per_hour", "mean"), walk_p95_med=("walk_p95_m", "median"),
                 walk_p95_mean=("walk_p95_m", "mean"), walk_mean=("walk_mean_m", "mean")).round(1)


DART_TABLES = ROOT.parent / "packages/footstep_core/lib/src/policies/q_tables.dart"


def options_from_tag(tag: str) -> Options:
    """Options.tag를 되돌린다(예: 'since+square' → since 특징 + 제곱 보상). ''·'base'는 기본값."""
    parts = [t for t in tag.split("+") if t and t != "base"]
    return Options(extra=tuple(t for t in parts if t in EXTRA_SIZES),
                   reward=next((t for t in parts if t in ("square", "hinge", "proxy", "proxysq")), "linear"),
                   cost=next((t for t in parts if t in ("fail3x", "gpstime")), "request"), stride_carry="carry" in parts,
                   retry="retry" in parts,
                   veh_weight=next((float(t[3:]) for t in parts if t.startswith("veh")), 0.0),
                   grid_s=next((int(t[4:]) for t in parts if t.startswith("grid")), 0))


def train_ensemble(sessions: list[SimSession], variant: str, lam: float, n_seeds: int, epochs: int = 120,
                   opts: Options = BASE) -> np.ndarray:
    """씨앗 0..n_seeds-1로 따로 배운 Q 값의 평균(n_seeds=1이면 씨앗 0 표 그대로). 2026-12-01: 모든 세션으로 배운 씨앗 0
    표 하나가 지하철 세션에서 걷기 P95 250m로 무너졌다(씨앗 1·2는 4·5m) — 드물게 지나는 상태의 행동이 씨앗마다 흔들린다.
    평균하면 그 흔들림이 줄어든다."""
    return np.mean([train(sessions, variant, lam, epochs=epochs, seed=s, opts=opts) for s in range(n_seeds)], axis=0)


def export_dart(entries: list[tuple], path: Path = DART_TABLES, append: bool = False) -> None:
    """배운 표를 Dart 상수로 쓴다(QTablePolicy가 읽는다). 상태마다 Q가 가장 큰 행동(같으면 앞 번호) — run_episode와 같다.
    append면 있는 표는 그대로 두고 새 표만 끝에 더한다(고정 표를 다시 배우지 않으려고). 같은 이름이 있으면 거절한다."""
    budgets = ", ".join("double.infinity" if math.isinf(b) else f"{b:.1f}" for b in BUDGETS_M)
    lines = [
        "// 생성 파일 — 손으로 고치지 않는다. research에서 `python -m analysis.qlearn --export ...`로 다시 만든다.",
        "// 표마다 평가용 14세션 + pilot 세션 전체로 배웠다(Q-학습 120바퀴, 씨앗 0. 이름이 _e5로 끝나면 씨앗 0~4의 Q 평균).",
        "// 이름에 grid가 있으면 그 걸음 확인 간격(초)의 격자로 배운 표다(폰에서는 hb_s를 같은 값으로 준다, 2026-12-04).",
        "import 'q_table_policy.dart';",
        "",
        "const qTables = <String, QTable>{",
    ]
    if append:
        text = path.read_text(encoding="utf-8")
        for name, *_ in entries:
            if f"  '{name}': QTable(" in text:
                raise ValueError(f"q_tables.dart에 이미 표 {name}가 있습니다")
        body = text[text.index("const qTables = <String, QTable>{\n") + len("const qTables = <String, QTable>{\n"):
                    text.rindex("};")]
        lines += body.rstrip("\n").split("\n")
    for name, variant, lam, q, *rest in entries:
        opts = rest[0] if rest else BASE
        b = budgets if variant != "none" else "double.infinity"
        acts = ", ".join(str(int(a)) for a in q.argmax(axis=1))
        lines += [f"  '{name}': QTable(", f"    variant: '{variant}',", f"    lam: {lam},",
                  f"    waitsS: [{', '.join(str(w) for w in WAITS_S)}],", f"    budgetsM: [{b}],",
                  f"    actions: [{acts}],"]
        if opts.extra:
            lines.append("    extra: [" + ", ".join(f"'{e}'" for e in opts.extra) + "],")
        if opts.retry:
            lines.append("    retry: true,")
        lines.append("  ),")
    lines += ["};", ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def table_dict(variant: str, lam: float, q: np.ndarray, opts: Options = BASE) -> dict:
    """배운 표 하나를 JSON용 dict로(footstep_core QTable.fromJson이 읽는다). 행동 고르기는 export_dart와 같다.
    걸음 예산 무한대는 JSON에 쓸 수 없어 None(null)로 쓴다."""
    budgets = [None if math.isinf(b) else float(b) for b in BUDGETS_M] if variant != "none" else [None]
    return {"variant": variant, "lam": float(lam), "waitsS": list(WAITS_S), "budgetsM": budgets,
            "actions": [int(a) for a in q.argmax(axis=1)], "extra": list(opts.extra), "retry": bool(opts.retry)}


def export_json(entries: list[tuple], path: Path, default: str, low: str | None = None,
                version: str | None = None) -> dict:
    """배운 표들을 서버용 묶음 JSON 하나로 쓴다(2026-12-11, 서버 배포 1단계). 서버 qtable.dir/latest.json에 두면
    앱이 GET /api/qtables/latest로 받아 table=server(기본)·table_low=server_low(부족)로 쓴다."""
    tables = {name: table_dict(variant, lam, q, rest[0] if rest else BASE) for name, variant, lam, q, *rest in entries}
    if default not in tables:
        raise ValueError(f"기본 표 {default}가 내보낼 표에 없습니다: {list(tables)}")
    if low is not None and low not in tables:
        raise ValueError(f"부족 표 {low}가 내보낼 표에 없습니다: {list(tables)}")
    bundle = {"version": version or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
              "default": default, "low": low, "tables": tables}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(bundle, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    return bundle

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--export", default="", help="이름=변형:λ[:옵션][:seeds=N] 를 쉼표로(예: fixed_l0.5=fixed:0.5). "
                                                  "전체 세션으로 배워 Dart로 쓴다. seeds=N이면 씨앗 N개의 Q 평균")
    ap.add_argument("--validate", action="store_true", help="고정 30초를 시뮬레이터로 돌려 Dart 재생 B와 견준다")
    ap.add_argument("--loso", action="store_true", help="한 세션씩 빼는 평가")
    ap.add_argument("--variants", default="none,fixed,learned")
    ap.add_argument("--lams", default="0.03,0.1,0.3,1,3")
    ap.add_argument("--epochs", type=int, default=120)
    ap.add_argument("--seeds", type=int, default=1)
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--out", default=str(ROOT / "results/qlearn/loso.csv"))
    ap.add_argument("--extra", default="", help="상태에 더할 특징: since,turn,activity")
    ap.add_argument("--reward", default="linear", choices=["linear", "square", "hinge", "proxy", "proxysq"])
    ap.add_argument("--cost", default="request", choices=["request", "fail3x", "gpstime"])
    ap.add_argument("--carry", action="store_true", help="learned 보폭을 같은 사람의 다른 세션에서 배운 값으로 시작")
    ap.add_argument("--retry", action="store_true", help="실패 중에도 걸음 47개마다 다시 재는 안전장치")
    ap.add_argument("--veh-weight", type=float, default=0.0, help="탈것 구간 오차를 보상에 넣는 비중(0이면 뺌)")
    ap.add_argument("--no-baselines", action="store_true")
    ap.add_argument("--grid", type=int, default=0, help="걷는 동안 걸음 확인 간격(초)으로 배운다. 0이면 읽기 시각 그대로")
    ap.add_argument("--append", action="store_true", help="--export 때 있는 표를 두고 새 표만 더한다")
    ap.add_argument("--json-out", default="", help="--export 표를 q_tables.dart 대신 서버용 묶음 JSON으로 쓴다")
    ap.add_argument("--json-default", default="", help="묶음의 기본 표 이름(없으면 --export 첫 표)")
    ap.add_argument("--json-low", default="", help="묶음의 배터리 부족 표 이름(없으면 없음)")
    ap.add_argument("--eval-grids", default="", help="LOSO에서 test를 잴 걸음 확인 간격(초)들, 쉼표로. 없으면 --grid")
    args = ap.parse_args(argv)
    if args.grid < 0 or any(int(x) < 0 for x in args.eval_grids.split(",") if x):
        ap.error("--grid·--eval-grids는 0(격자 없음) 이상이어야 합니다")
    opts = Options(extra=tuple(x for x in args.extra.split(",") if x), reward=args.reward, cost=args.cost,
                   stride_carry=args.carry, retry=args.retry, veh_weight=args.veh_weight, grid_s=args.grid)
    if args.loso:
        eval_grids = tuple(int(x) for x in args.eval_grids.split(",") if x) or None
        df = run_loso(args.variants.split(","), [float(x) for x in args.lams.split(",")], args.epochs, args.seeds,
                      args.jobs, Path(args.out), opts=opts, baselines=not args.no_baselines, eval_grids=eval_grids)
        pd.set_option("display.width", 200)
        print(summarize(df).to_string())
        return
    ev, pilot = load_all()
    if args.export:
        entries = []
        for item in args.export.split(","):
            name, spec = item.split("=", 1)
            variant, lam, *rest = spec.split(":")
            tag = next((r for r in rest if not r.startswith("seeds=")), None)
            n_seeds = int(next((r[len("seeds="):] for r in rest if r.startswith("seeds=")), 1))
            o = options_from_tag(tag) if tag else BASE
            if o.stride_carry:
                raise SystemExit("carry 표는 내보내지 않는다(초기 보폭을 Dart에 넣는 길이 아직 없다)")
            entries.append((name, variant, float(lam), train_ensemble(ev + pilot, variant, float(lam), n_seeds,
                                                                      epochs=args.epochs, opts=o), o))
        if args.json_out:
            bundle = export_json(entries, Path(args.json_out), default=args.json_default or entries[0][0],
                                 low=args.json_low or None)
            print(f"{args.json_out} 에 표 {len(entries)}개 묶음을 썼다 (version {bundle['version']})")
        else:
            export_dart(entries, append=args.append)
            print(f"{DART_TABLES} 에 {len(entries)}개 표를 {'더했다' if args.append else '썼다'}")
        return
    if args.validate:
        acts = actions_for("fixed")
        a30 = acts.index((30, math.inf))
        rows = []
        for ss in ev:
            sim = evaluate_fixed(ss, a30)
            dart = replay_row(ss, ROOT / "results/replay" / ss.sid / "fixed_30s-os-ttff0")
            rows.append({"session": ss.sid[:15], "sim_fph": sim["fixes_per_hour"], "dart_fph": dart["fixes_per_hour"],
                         "sim_p95": sim["walk_p95_m"], "dart_p95": dart["walk_p95_m"]})
        print(pd.DataFrame(rows).round(1).to_string(index=False))


def evaluate_fixed(ss: SimSession, action: int) -> dict:
    q = np.zeros((N_STATES, len(actions_for("fixed"))))
    res = run_episode(ss, q, "fixed", 0.0, fixed_action=action, wait_from_request=True)
    idx = np.array(res.fixes, dtype=int)
    row = {"fixes_per_hour": len(idx) / ss.hours}
    row.update(walk_error(ss, ss.gps_t[idx], ss.gps_xy[idx]))
    return row


if __name__ == "__main__":
    main()
