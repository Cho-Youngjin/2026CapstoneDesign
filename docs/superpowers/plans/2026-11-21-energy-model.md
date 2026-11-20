# 배터리 추정 모델 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 실측한 배터리 회차(같은 기록 체제)로 간단한 구성요소 모델을 맞춰, 재생만 한 모든 방식의 시간당 mAh를 '추정'으로 내고(실측과 나눠 표시), 검증(LOO·LOMO)·95% 구간·세션 짝 비교·그림 6(배터리 추정–오차)을 만든다.

**Architecture:** `research/analysis`에 모듈 셋을 더한다 — `energy.py`(폰 회차와 재생 결과에서 같은 규칙으로 특징값을 센다), `energy_model.py`(비음수 최소제곱·맞출 수 없는 항 처리·예측·LOO·LOMO·부트스트랩), `energy_report.py`(결과표 여섯 개와 요약). `run.py`는 `experiments.yaml`에 `energy` 블록이 있을 때만 이것을 부르고, `plots.py`가 그림 6을 그린다. 블록이 없으면 결과 파일은 이전과 같다.

**Tech Stack:** Python 3 + numpy 2.2.6·pandas 2.3.3·matplotlib 3.10.9·PyYAML 6.0.3·pytest 9.2.0(`research/.venv`). 새 패키지 없음 — scipy가 없어 비음수 최소제곱을 직접 푼다.

**설계 문서(근거):** `docs/superpowers/specs/2026-11-21-energy-model-design.md`. 연구 설계 `docs/superpowers/specs/2026-11-07-footstep-research-implementation-design.md` 7장(분석)과 수면 체제 설계 `2026-11-20-cpu-sleep-recording-design.md` 7장(체제 구분)을 따른다.

**실행 방식:** 태스크마다 새 서브에이전트(구현자 effort xhigh)가 하나씩 맡는다. 각 태스크는 이 머리말·Global Constraints와 자기 태스크 글만 보고 끝낼 수 있게 썼다. Task 6은 컨트롤러가 한다. 이 계획 다음에 `docs/superpowers/plans/2026-11-21-stride-learning.md`를 실행한다(그 계획의 research 태스크가 이 계획의 `stats.target` 목록·`write_tables`의 JSON·`energy.plot_extra_runs`를 쓴다).

**설계 검증(계획을 쓰며 저장소 밖 임시 사본에서 돌려 봄, 커밋하지 않음):** 이 계획의 '새 파일'과 '찾을 글 → 바꿀 글'은 생성 스크립트가 저장소 원본에 차례로 적용해 본 그대로다(찾을 글이 파일에 한 번씩만 있는 것까지 확인).
- research `pytest`: 기존 135 → Task 1 뒤 144 → Task 2 뒤 152 → Task 3 뒤 156 → Task 4 뒤 160 → Task 5 뒤 162 통과.
- 실제 로컬 자료(배터리 회차 9개, 모두 깨움 체제 — GPS 누수로 6개 제외)로 전체 분석을 돌림: `regime: sleep`이면 `status = no_runs`, 재생 318행의 추정이 모두 `no_fit`, 그림 6 없음, `skipped.csv`의 energy 행 0건. `regime: awake`면 A 2회(연속 비율이 둘 다 1)·D 1회로는 맞출 항이 없어 모델이 없다.
- 합성 수면 체제 회차 16개(참값 base 40·c_req 0.25·c_cont 60·k_os 5·k_act 3, 잡음 4mAh/h): 계수가 참값 근처, LOO 오차 대개 ±5mAh/h, 부트스트랩 2000회 약 10초, 방식별 구간(설정 59개 × 세션 7개) 약 5초.

## 설계에서 비어 있던 곳 — 이 계획이 정한 것

설계와 어긋나지 않는 가장 단순한 쪽으로 정했다.

1. **파일 나눔:** 특징값(`energy.py`) · 모델(`energy_model.py`) · 결과표(`energy_report.py`). 앞 둘은 서로 모르고, 결과표가 둘을 잇는다.
2. **측정 구간:** `charge_rate`가 쓰던 행(계단이 처음·마지막으로 바뀐 행)의 시각을 `t0_ms`·`t1_ms`로 더 돌려준다. `battery_run`은 이 키를 행에 옮기지 않으므로 `battery_runs.csv`의 열은 그대로다. 같은 순서(until 자르기 → 가장 긴 충전기 분리 구간 → 계단 맞춤)를 `measured_window`가 한 번 더 한다.
3. **오류를 따로 잡는다:** 폰 회차·재생의 특징값을 못 세도(깨진 `actions.csv` 등) `battery_runs`·`path_metrics` 행은 그대로 남는다. 특징값 쪽만 `skipped.csv`에 `energy`로 남긴다.
4. **요약은 JSON:** `run_experiment`가 돌려주는 표 묶음에 dict(`energy_summary`)도 넣고, `write_tables`가 dict는 `<이름>.json`으로 쓴다.
5. **`stats.target`은 문자열 또는 목록:** 설정을 읽을 때 목록(`stats["targets"]`)으로 맞춘다. 문자열 하나면 예전과 같은 `paired_stats.csv`다. 추정 배터리의 짝 비교(`energy_paired.csv`)도 이 목록을 쓴다.
6. **그림 6의 계열 이름:** 다음 계획(보폭 학습)의 재생(`stride_learn=true`)은 같은 정책의 고정 보폭판과 다른 선으로 잇도록 `' 보폭 학습'`을 붙인다. 지금은 그런 재생이 없어 효과가 없다.
7. **실측과 추정을 잇는 이름:** `battery_summary`의 `method`(meta.json의 정책·감지기·파라미터로 만든 이름)와 재생 `run` 이름이 같을 때만 실측을 붙인다(그림 1 mAh판과 같은 규칙).

## Global Constraints

- 작업 브랜치는 `energy`(이미 체크아웃됨)다. 브랜치를 바꾸거나 새로 만들지 않는다. `energy`에는 이 계획과 상관없는 커밋 `f844fd5`(research/sessions.yaml에 11/20 배터리 D 등록)가 이미 있다 — 그대로 둔다.
- `cpusleep`에는 `energy`를 만든 뒤의 커밋이 있다(재생기 격자 수정 `90f14de` 등, 이 계획의 파일과는 겹치지 않는다). 합칠지는 컨트롤러가 정한다. 구현자는 브랜치를 합치지 않는다.
- 이 PC에서 Bash 도구는 쓰지 않는다(고장). 명령은 PowerShell로 한다. 저장소 루트는 `C:\Users\조영진\OneDrive\Desktop\travel-footsteps`다.
- 시험 명령은 `research/`에서 `.\.venv\Scripts\python.exe -m pytest`다(`pytest.ini`가 `-q`를 붙인다). 파일 하나만: `.\.venv\Scripts\python.exe -m pytest tests/test_energy.py`.
- 새 Python 패키지를 더하지 않는다(`requirements.txt`: numpy·pandas·matplotlib·PyYAML·requests·pytest). scipy를 쓰지 않는다.
- 커밋 메시지는 한국어, 저장소 관례의 머리말(`research: …`, `docs: …`). `Co-Authored-By`·`Claude-Session` 같은 AI 트레일러를 절대 넣지 않는다. 커밋한 뒤 `git log -1 --format=%B`로 확인한다.
- `git add`는 파일을 하나씩 지정한다(`git add -A`·`git add .` 금지). 커밋하지 않는 것: `docs/presentation/`, `research/data/`, `research/results/`, `research/.venv/`, 비밀 파일.
- 실제 좌표·위치 기록을 출력하거나 커밋하지 않는다. 시험은 합성 좌표만 쓴다. 특징값 코드는 `fixes.csv`의 좌표 열을 읽지 않는다.
- `energy` 블록이 없으면 기존 결과(표·열·값·그림)가 바뀌지 않아야 한다. 기존 시험은 이 계획이 명시한 것 말고는 고치지 않고 통과해야 한다.
- 코드 주석은 한국어로 '왜'를 적는다(기존 코드와 같은 문체). 식별자는 영어.
- 작업 폴더의 파일은 줄 끝이 CRLF다(git autocrlf). 줄 끝을 바꾸지 않는다 — 기존 파일은 Edit 도구로 '찾을 글 → 바꿀 글'을 그대로 고친다.
- 한 번에 한 구현자만 작업 폴더를 고친다.

---

## 파일 구조

```
research/
  analysis/battery.py        charge_rate의 t0_ms·t1_ms, read_battery, measured_window (Task 1)
  analysis/energy.py         새 파일: sensor_flags, gps_usage, read_actions, read_fix_kinds, replay_features, phone_features (Task 1)
  analysis/energy_model.py   새 파일: nnls, EnergyFit, needed_terms, fit_energy, predict_energy, fit_table,
                             leave_one_out, leave_one_method_out, bootstrap_fits (Task 2)
  analysis/energy_report.py  새 파일: select_runs, policy_table, summarize, energy_tables (Task 3)
  analysis/stats.py          LOWER_IS_BETTER에 est_mah_per_h (Task 3)
  analysis/config.py         Experiment.energy, _energy, stats.targets(_targets) (Task 4)
  analysis/run.py            특징값 모으기, energy_tables, write_tables(JSON), energy_line (Task 4), make_all 인자 (Task 5)
  analysis/plots.py          energy_family, plot_energy_tradeoff, make_all의 6번 그림 (Task 5)
  experiments.yaml           energy 블록 (Task 4)
  tests/test_energy.py (Task 1), tests/test_energy_model.py (Task 2), tests/test_energy_report.py (Task 3)
  tests/test_config.py, tests/test_run.py (Task 4), tests/test_plots.py (Task 5)
docs/
  research/analysis-guide.md (Task 4·5)
  superpowers/specs/2026-11-07-footstep-research-implementation-design.md 7-3 (Task 5)
```

---

### Task 1: research — 배터리 측정 구간과 특징값(`energy.py`)

**Files:**
- Modify: `research/analysis/battery.py`
- Create: `research/analysis/energy.py`
- Test: `research/tests/test_energy.py`

**Interfaces:**
- Consumes: 없음(독립).
- Produces:
  - `battery.charge_rate(...)`의 결과 dict에 `t0_ms`·`t1_ms`(잰 구간 양 끝 행 시각, int 또는 None)가 더 있다. `battery_run`의 행 키는 그대로다.
  - `battery.read_battery(session_dir: Path) -> pd.DataFrame`, `battery.measured_window(battery: pd.DataFrame, until_ms: int | None = None, align_steps: bool = True) -> tuple[int, int] | None`.
  - `energy.STEP_POLICIES: frozenset[str]`, `energy.REQUEST_TIMEOUT_MS = 15000`, `energy.FEATURES = ["requests_per_h", "continuous_share", "os_steps", "activity", "accel"]`, `energy.FEATURE_COLS = ["hours", "requests", "requests_per_h", "continuous_share", "fixes_per_h", "req_duration_s", "os_steps", "activity", "accel"]`.
  - `energy.sensor_flags(policy: str, detector: str | None) -> dict` — `{"os_steps": 0|1, "accel": 0|1, "activity": 0|1}`.
  - `energy.gps_usage(actions, fixes, t0_ms: int, t1_ms: int, timeout_ms: int = 15000) -> dict` — 키 `hours, requests, requests_per_h, continuous_share, fixes_per_h, req_duration_s`. 빈 구간이면 `ValueError`.
  - `energy.read_actions(run_dir) -> pd.DataFrame | None`(t_ms·action, 없거나 빈 파일이면 None), `energy.read_fix_kinds(run_dir) -> pd.DataFrame`(t_ms·kind).
  - `energy.replay_features(out_dir, summary: dict, policy: str, detector: str) -> dict | None` — `gps_usage`(세션 전체 `start_ms`~`end_ms`) + `sensor_flags`. `actions.csv`가 없으면 None.
  - `energy.phone_features(session_dir, until_ms: int | None = None, align_steps: bool = True) -> dict | None` — `window_start_ms`·`window_end_ms` + `gps_usage`(잰 구간) + `sensor_flags`(meta.json의 policy) + `wakes_per_h`(수면 체제 `wakes.csv`, 없으면 None). 잰 구간이나 `actions.csv`가 없으면 None.

규칙(설계 2장): 요청 수 = 구간 안 `request_fix` 행 수. 연속 측위 켜짐 = `start_continuous`~다음 `stop_continuous`(없으면 구간 끝)가 구간과 겹친 시간(켜진 채 다시 켜면 그대로 켜져 있다). 측위 대기 = 요청부터 '다음 요청 전, 제한 시간 안의 첫 단발 측위'까지, 없으면 15초. 센서 표시는 앱 `PolicySensorNeeds`와 같다(걸음 정책 + os = 걸음 센서, 걸음 정책 + 그 밖 감지기 = 가속도, `activity_gated` = 활동 인식).

- [ ] **Step 1: 실패하는 시험 작성**

`research/tests/test_energy.py`를 만든다:

```python
"""배터리 추정 모델의 특징값(2026-11-21 설계 2장): 폰 회차와 재생 결과를 같은 규칙으로 센다."""
import json

import pandas as pd
import pytest

from analysis.battery import charge_rate, measured_window, read_battery
from analysis.energy import gps_usage, phone_features, replay_features, sensor_flags
from conftest import T0, make_session, write_csv

H = 3_600_000
M = 60_000


def _actions(rows):
    return pd.DataFrame(rows, columns=["t_ms", "action"])


def _fixes(rows):
    return pd.DataFrame(rows, columns=["t_ms", "kind"])


def test_sensor_flags_follow_app_rules():
    assert sensor_flags("step_budget", "os") == {"os_steps": 1, "accel": 0, "activity": 0}
    assert sensor_flags("time_speed_still", "adaptive") == {"os_steps": 0, "accel": 1, "activity": 0}
    assert sensor_flags("activity_gated", "os") == {"os_steps": 0, "accel": 0, "activity": 1}
    # 걸음을 쓰지 않는 정책은 감지기를 골라도 센서를 켜지 않는다(앱 PolicySensorNeeds)
    assert sensor_flags("time_speed", "adaptive") == {"os_steps": 0, "accel": 0, "activity": 0}
    assert sensor_flags("fixed_30s", "os") == {"os_steps": 0, "accel": 0, "activity": 0}


def test_gps_usage_counts_requests_and_continuous_share_inside_window():
    # 0분에 연속 측위를 켜고 30분에 끈다. 단발 요청은 10·20·50·70분(70분은 구간 밖).
    actions = _actions([[T0, "start_continuous"], [T0 + 10 * M, "request_fix"], [T0 + 20 * M, "request_fix"],
                        [T0 + 30 * M, "stop_continuous"], [T0 + 50 * M, "request_fix"],
                        [T0 + 70 * M, "request_fix"]])
    # 10분 요청은 4초 뒤 응답, 20분 요청은 응답 없음(실패 = 15초), 50분 요청은 1초 뒤 응답
    fixes = _fixes([[T0 + 10 * M + 4000, "single"], [T0 + 15 * M, "continuous"], [T0 + 50 * M + 1000, "single"]])
    u = gps_usage(actions, fixes, T0 + 5 * M, T0 + 65 * M)        # 1시간 구간
    assert u["hours"] == pytest.approx(1.0)
    assert u["requests"] == 3 and u["requests_per_h"] == pytest.approx(3.0)
    assert u["continuous_share"] == pytest.approx(25 / 60)          # 5~30분
    assert u["fixes_per_h"] == pytest.approx(3.0)
    assert u["req_duration_s"] == pytest.approx((4 + 15 + 1) / 3)


def test_gps_usage_open_continuous_runs_to_window_end_and_restart_keeps_it_on():
    actions = _actions([[T0 - 10 * M, "start_continuous"], [T0 + 20 * M, "start_continuous"]])
    u = gps_usage(actions, _fixes([]), T0, T0 + H)
    assert u["continuous_share"] == pytest.approx(1.0)
    assert u["requests"] == 0 and u["req_duration_s"] is None


def test_gps_usage_response_belongs_to_one_request_only():
    # 두 요청 사이(5초 간격)에 단발 측위가 하나뿐이면 두 번째 요청의 응답이다. 첫 요청은 실패(15초)로 센다.
    actions = _actions([[T0, "request_fix"], [T0 + 5000, "request_fix"]])
    u = gps_usage(actions, _fixes([[T0 + 6000, "single"]]), T0, T0 + H)
    assert u["req_duration_s"] == pytest.approx((15 + 1) / 2)


def test_gps_usage_rejects_empty_window():
    with pytest.raises(ValueError):
        gps_usage(_actions([]), _fixes([]), T0, T0)


def test_charge_rate_reports_measured_window():
    b = pd.DataFrame([[T0, 3_700_000, -1, 88, 30, 0], [T0 + H // 4, 3_696_300, -1, 88, 30, 0],
                      [T0 + 3 * H // 4, 3_692_600, -1, 88, 30, 0], [T0 + H, 3_692_600, -1, 88, 30, 0]],
                     columns=["t_ms", "charge_uah", "current_ua", "level_pct", "temp_c", "plugged"])
    r = charge_rate(b)
    assert (r["t0_ms"], r["t1_ms"]) == (T0 + H // 4, T0 + 3 * H // 4)
    assert (charge_rate(b, align_steps=False)["t0_ms"], charge_rate(b, align_steps=False)["t1_ms"]) == (T0, T0 + H)
    assert charge_rate(b.iloc[:1])["t0_ms"] is None


def _policy_session(tmp_path, name, policy, actions, fixes, cpu=None, wakes=None, battery=None):
    rows = battery or [[T0 + k * 30 * M, 3_700_000 - k * 3_700, -100, 88, 30, 0] for k in range(5)]
    meta = {"mode": "policy", "policy": policy}
    if cpu:
        meta["cpu"] = cpu
    d = make_session(tmp_path, name, battery=rows, meta=meta)
    write_csv(d / "actions.csv", ["t_ms", "action", "args"], [[t, a, ""] for t, a in actions])
    write_csv(d / "fixes.csv", ["t_ms", "lat", "lng", "accuracy_m", "steps_since_prev", "state", "kind"],
              [[t, 0, 0, 5, 0, "walking", k] for t, k in fixes])
    if wakes is not None:
        write_csv(d / "wakes.csv", ["t_ms", "reason", "scheduled_ms", "delay_ms", "steps", "oldest_step_lag_ms",
                                    "held_ms"], [[t, "alarm", t, 0, 0, "", 5] for t in wakes])
    return d


def test_phone_features_use_the_same_window_as_battery_run(tmp_path):
    # 전하량 계단이 30분마다 바뀌어 잰 구간은 30~120분(1.5시간). 그 앞(10분)·뒤(130분) 요청은 세지 않는다.
    actions = [(T0 + 10 * M, "request_fix"), (T0 + 40 * M, "request_fix"), (T0 + 100 * M, "request_fix"),
               (T0 + 130 * M, "request_fix")]
    fixes = [(T0 + 40 * M + 2000, "single"), (T0 + 100 * M + 2000, "single")]
    wakes = [T0 + 31 * M, T0 + 61 * M, T0 + 125 * M]
    d = _policy_session(tmp_path, "d", {"policyId": "step_budget", "detectorId": "os", "policyParams": {"e_m": "50"}},
                        actions, fixes, cpu={"mode": "sleep"}, wakes=wakes)
    assert measured_window(read_battery(d)) == (T0 + 30 * M, T0 + 120 * M)
    f = phone_features(d)
    assert (f["window_start_ms"], f["window_end_ms"]) == (T0 + 30 * M, T0 + 120 * M)
    assert f["requests"] == 2 and f["requests_per_h"] == pytest.approx(2 / 1.5)
    assert f["req_duration_s"] == pytest.approx(2.0)
    assert f["os_steps"] == 1 and f["activity"] == 0 and f["accel"] == 0
    assert f["wakes_per_h"] == pytest.approx(2 / 1.5)
    # until로 자르면(80분) 잰 구간도 30~60분이 된다
    assert phone_features(d, until_ms=T0 + 80 * M)["window_end_ms"] == T0 + 60 * M


def test_phone_features_need_actions(tmp_path):
    d = _policy_session(tmp_path, "a", {"policyId": "continuous_10m", "detectorId": "os"},
                        [(T0, "start_continuous")], [])
    assert phone_features(d)["continuous_share"] == pytest.approx(1.0)
    assert phone_features(d)["wakes_per_h"] is None            # 깨움 체제 세션에는 wakes.csv가 없다
    (d / "actions.csv").unlink()
    assert phone_features(d) is None


def test_replay_features_cover_the_whole_session(tmp_path):
    out = tmp_path / "replay"
    write_csv(out / "actions.csv", ["t_ms", "action", "args"],
              [[T0, "request_fix", ""], [T0 + 30 * M, "request_fix", ""]])
    write_csv(out / "fixes.csv", ["t_ms", "lat", "lng", "accuracy_m", "steps_since_prev", "state", "kind"],
              [[T0 + 1000, 0, 0, 5, 0, "walking", "single"]])
    summary = {"start_ms": T0, "end_ms": T0 + H}
    f = replay_features(out, summary, "fixed_30s", "os")
    assert f["requests_per_h"] == pytest.approx(2.0) and f["hours"] == pytest.approx(1.0)
    assert f["os_steps"] == 0
    (out / "actions.csv").unlink()
    assert replay_features(out, summary, "fixed_30s", "os") is None
```

- [ ] **Step 2: 실패 확인**

Run (`research/`에서): `.\.venv\Scripts\python.exe -m pytest tests/test_energy.py`
Expected: FAIL — `ImportError: cannot import name 'measured_window' from 'analysis.battery'` (수집 단계 오류).

- [ ] **Step 3: `battery.py` 고치기**

`research/analysis/battery.py`에서 네 군데를 고친다.

(a) `charge_rate` 문서와 결과 dict:

찾을 글:

```python
    재 양자화 오차를 줄인다(device-check.md). 계단 변화가 두 번 미만이면 처음 ~ 끝 행으로 잰다.
    """
    out = {"rows": int(len(battery)), "hours": None, "mah_used": None, "mah_per_h": None, "aligned": False}
```

바꿀 글:

```python
    재 양자화 오차를 줄인다(device-check.md). 계단 변화가 두 번 미만이면 처음 ~ 끝 행으로 잰다.
    t0_ms·t1_ms는 실제로 잰 구간의 양 끝 행 시각이다 — 배터리 추정 모델(energy.py)이 같은 구간에서 측위 사용량을 센다.
    """
    out = {"rows": int(len(battery)), "hours": None, "mah_used": None, "mah_per_h": None, "aligned": False,
           "t0_ms": None, "t1_ms": None}
```

(b) 같은 함수에서 잰 구간의 시각을 남긴다:

찾을 글:

```python
    out["hours"] = hours
    out["mah_used"] = (c[i] - c[j]) / 1000
```

바꿀 글:

```python
    out["hours"] = hours
    out["t0_ms"], out["t1_ms"] = int(t[i]), int(t[j])
    out["mah_used"] = (c[i] - c[j]) / 1000
```

(c) `battery_run` 바로 위에 두 함수를 더한다:

찾을 글:

```python
def battery_run(session_dir: Path, current_units: dict | None = None, align_steps: bool = True,
```

바꿀 글:

```python
def read_battery(session_dir: Path) -> pd.DataFrame:
    """세션 폴더의 battery.csv. 순간 전류를 못 재는 기종은 current_ua가 비어 있다. 전하량 지표는 전류 없이도 구할 수
    있으니 전류 칸이 비었다고 행을 버리지 않는다(전류 지표는 current_rate가 빈 칸만 빼고 센다)."""
    return read_csv(Path(session_dir) / "battery.csv", BATTERY_COLUMNS,
                    ["t_ms", "charge_uah", "current_ua", "plugged"], required=["t_ms", "charge_uah", "plugged"])


def measured_window(battery: pd.DataFrame, until_ms: int | None = None,
                    align_steps: bool = True) -> tuple[int, int] | None:
    """battery_run이 시간당 mAh를 잰 구간 [t0_ms, t1_ms] — until 자르기·가장 긴 충전기 분리 구간·계단 맞춤을 같은
    순서로 한다. 잴 수 없으면(행 2개 미만, 시간 0) None."""
    if until_ms is not None:
        battery = battery[battery["t_ms"] <= until_ms].reset_index(drop=True)
    rate = charge_rate(longest_unplugged(battery), align_steps)
    if rate["t0_ms"] is None:
        return None
    return rate["t0_ms"], rate["t1_ms"]


def battery_run(session_dir: Path, current_units: dict | None = None, align_steps: bool = True,
```

(d) `battery_run`이 `read_battery`를 쓰게 한다(동작은 그대로):

찾을 글:

```python
    battery = read_csv(session_dir / "battery.csv", BATTERY_COLUMNS, ["t_ms", "charge_uah", "current_ua", "plugged"],
                      # 순간 전류를 못 재는 기종은 current_ua가 비어 있다. 전하량 지표는 전류 없이도 구할 수 있으니
                      # 전류 칸이 비었다고 행을 버리지 않는다(전류 지표는 current_rate가 빈 칸만 빼고 센다).
                      required=["t_ms", "charge_uah", "plugged"])
```

바꿀 글:

```python
    battery = read_battery(session_dir)
```

- [ ] **Step 4: `energy.py` 만들기**

`research/analysis/energy.py`:

```python
"""배터리 추정 모델(2026-11-21 설계): 실기기로 잰 몇 방식의 시간당 mAh로 계수를 맞춰, 재생만 한 방식의 시간당 mAh를 추정한다.

    시간당 mAh ≈ 기본 + 측위1회비용 × 시간당 단발 측위 요청 + 연속비용 × 연속 측위 켜짐 비율
                 + 걸음센서(os) + 활동인식 + 가속도(깨움 체제만)

특징값은 폰 회차(정책 실행 모드 세션)와 재생 결과에서 같은 파일(actions.csv·fixes.csv)로 같은 규칙으로 센다. 좌표는
읽지 않는다. 단발 측위의 GPS 켜짐 시간은 쓰지 않는다 — 재생(ttff 0)은 요청 뒤 다음 1초 행을 바로 돌려줘 폰의 실제
측위 대기(수 초~제한 시간 15초)를 재현하지 못한다. 요청 수는 정책의 결정이라 두 쪽이 같은 뜻이다.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .battery import measured_window, read_battery
from .session import read_meta

# 걸음 정보를 쓰는 정책(앱 policy_choice.dart의 PolicySensorNeeds.stepPolicyIds와 같아야 한다). 폰은 이 정책만 걸음
# 감지기의 센서를 켠다 — os 감지기면 걸음 센서와 5초 깨움(수면 체제), 가속도 감지기면 가속도(깨움 체제).
STEP_POLICIES = frozenset({"time_speed_still", "still_suppress", "step_trigger", "step_budget"})
REQUEST_TIMEOUT_MS = 15_000     # RequestFix 기본 제한 시간(policy_action.dart)
FEATURES = ["requests_per_h", "continuous_share", "os_steps", "activity", "accel"]
FEATURE_COLS = ["hours", "requests", "requests_per_h", "continuous_share", "fixes_per_h", "req_duration_s",
                "os_steps", "activity", "accel"]


def sensor_flags(policy: str, detector: str | None) -> dict:
    """정책이 폰에서 켜는 센서(앱 PolicySensorNeeds.of와 같은 규칙). 값은 0/1."""
    steps = policy in STEP_POLICIES
    return {"os_steps": int(steps and detector == "os"), "accel": int(steps and detector not in (None, "os")),
            "activity": int(policy == "activity_gated")}


def _overlap(a: int, b: int, t0: int, t1: int) -> int:
    return max(0, min(b, t1) - max(a, t0))


def gps_usage(actions: pd.DataFrame, fixes: pd.DataFrame, t0_ms: int, t1_ms: int,
              timeout_ms: int = REQUEST_TIMEOUT_MS) -> dict:
    """[t0_ms, t1_ms) 동안의 측위 사용량. actions는 t_ms·action, fixes는 t_ms·kind 열이 있으면 된다.

    - requests: 그 구간에 낸 request_fix 수. 정책들은 응답을 기다리는 동안 다시 요청하지 않아 행 수가 곧 요청 수다
      (2026-11-21 확인: 재생 270개·폰 13개 모두 행 수 = summary.json fix_requests).
    - continuous_share: start_continuous ~ 다음 stop_continuous(없으면 구간 끝)가 구간과 겹친 시간 ÷ 구간 길이.
      켜진 채 다시 켜면 그대로 켜져 있다(재생기·실행기와 같다). 구간 앞에서 켠 것도 겹친 만큼 센다.
    - fixes_per_h: 그 구간 fixes.csv 행 수(단발 + 연속). 모델에는 넣지 않는 참고값이다.
    - req_duration_s: 요청부터 응답(다음 요청 전, 제한 시간 안의 첫 단발 측위 행)까지 평균 초. 응답이 없으면 제한
      시간으로 센다. 폰에서만 뜻이 있다(재생은 ttff 0이라 거의 1초).
    """
    span = t1_ms - t0_ms
    if span <= 0:
        raise ValueError(f"측위 사용량을 셀 구간이 비었습니다: {t0_ms}~{t1_ms}")
    a = actions.sort_values("t_ms", kind="stable")
    times = a["t_ms"].to_numpy(dtype="int64")
    names = a["action"].astype(str).to_numpy()
    on_ms, since = 0, None
    for t, name in zip(times, names):
        if name == "start_continuous" and since is None:
            since = int(t)
        elif name == "stop_continuous" and since is not None:
            on_ms += _overlap(since, int(t), t0_ms, t1_ms)
            since = None
    if since is not None:
        on_ms += _overlap(since, t1_ms, t0_ms, t1_ms)
    req = np.sort(times[(names == "request_fix") & (times >= t0_ms) & (times < t1_ms)])
    singles = np.sort(fixes.loc[fixes["kind"] == "single", "t_ms"].to_numpy(dtype="int64"))
    durations = []
    for k, r in enumerate(req):
        nxt = req[k + 1] if k + 1 < len(req) else None
        i = np.searchsorted(singles, r, side="left")
        ok = i < len(singles) and singles[i] <= r + timeout_ms and (nxt is None or singles[i] < nxt)
        durations.append((singles[i] - r) if ok else timeout_ms)
    f = fixes["t_ms"].to_numpy(dtype="int64")
    hours = span / 3_600_000
    return {"hours": hours, "requests": int(len(req)), "requests_per_h": len(req) / hours,
            "continuous_share": on_ms / span, "fixes_per_h": int(((f >= t0_ms) & (f < t1_ms)).sum()) / hours,
            "req_duration_s": float(np.mean(durations)) / 1000 if durations else None}


def read_actions(run_dir: Path) -> pd.DataFrame | None:
    """actions.csv의 t_ms·action. 파일이 없거나 행이 없으면 None — 모든 정책은 시작할 때 할 일을 하나 이상 내므로
    빈 파일은 '할 일 없음'이 아니라 기록이 없는 것이다."""
    path = Path(run_dir) / "actions.csv"
    if not path.exists() or path.stat().st_size == 0:
        return None
    a = pd.read_csv(path, usecols=["t_ms", "action"], dtype={"action": str})
    a["t_ms"] = pd.to_numeric(a["t_ms"], errors="coerce")
    a = a.dropna(subset=["t_ms"]).astype({"t_ms": "int64"})
    return a if len(a) else None


def read_fix_kinds(run_dir: Path) -> pd.DataFrame:
    """fixes.csv의 t_ms·kind만 읽는다(좌표 열은 읽지 않는다). 파일이 없으면 빈 표."""
    path = Path(run_dir) / "fixes.csv"
    if not path.exists() or path.stat().st_size == 0:
        return pd.DataFrame({"t_ms": pd.Series(dtype="int64"), "kind": pd.Series(dtype=str)})
    f = pd.read_csv(path, usecols=["t_ms", "kind"], dtype={"kind": str})
    f["t_ms"] = pd.to_numeric(f["t_ms"], errors="coerce")
    return f.dropna(subset=["t_ms"]).astype({"t_ms": "int64"})


def replay_features(out_dir: Path, summary: dict, policy: str, detector: str) -> dict | None:
    """재생 결과 폴더 하나의 특징값(세션 전체 [start_ms, end_ms]). actions.csv가 없으면 None."""
    actions = read_actions(out_dir)
    if actions is None:
        return None
    usage = gps_usage(actions, read_fix_kinds(out_dir), int(summary["start_ms"]), int(summary["end_ms"]))
    return {**usage, **sensor_flags(policy, detector)}


def phone_features(session_dir: Path, until_ms: int | None = None, align_steps: bool = True) -> dict | None:
    """폰 배터리 회차 하나의 특징값. battery_run이 시간당 mAh를 잰 바로 그 구간에서 센다. 잴 구간이나 actions.csv가
    없으면 None. wakes_per_h는 수면 체제 wakes.csv의 깬 횟수(참고값, 모델에는 넣지 않는다)."""
    session_dir = Path(session_dir)
    window = measured_window(read_battery(session_dir), until_ms, align_steps)
    actions = read_actions(session_dir)
    if window is None or actions is None:
        return None
    t0, t1 = window
    policy = read_meta(session_dir).get("policy") or {}
    row = {"window_start_ms": t0, "window_end_ms": t1,
           **gps_usage(actions, read_fix_kinds(session_dir), t0, t1),
           **sensor_flags(str(policy.get("policyId", "")), policy.get("detectorId"))}
    wakes = session_dir / "wakes.csv"
    row["wakes_per_h"] = None
    if wakes.exists() and wakes.stat().st_size > 0:
        w = pd.to_numeric(pd.read_csv(wakes, usecols=["t_ms"])["t_ms"], errors="coerce").dropna()
        row["wakes_per_h"] = int(((w >= t0) & (w < t1)).sum()) / row["hours"]
    return row
```

- [ ] **Step 5: 통과 확인**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_energy.py tests/test_battery.py`
Expected: PASS (30 passed).
Run: `.\.venv\Scripts\python.exe -m pytest`
Expected: 144 passed.

- [ ] **Step 6: 커밋**

```powershell
git add research/analysis/battery.py
git add research/analysis/energy.py
git add research/tests/test_energy.py
git commit -m "research: 배터리 추정 모델의 특징값 — 폰 회차(배터리를 잰 바로 그 구간)와 재생 결과에서 같은 규칙으로 단발 측위 요청 수·연속 측위 켜짐 비율·센서 표시를 센다(좌표 열은 읽지 않는다)"
git log -1 --format=%B
```

---

### Task 2: research — 모델 맞추기·예측·검증(`energy_model.py`)

**Files:**
- Create: `research/analysis/energy_model.py`
- Test: `research/tests/test_energy_model.py`

**Interfaces:**
- Consumes: 특징값 열 이름(Task 1의 `requests_per_h`·`continuous_share`·`os_steps`·`activity`·`accel`·`requests`·`req_duration_s`). 이 모듈은 `energy.py`를 import하지 않는다.
- Produces:
  - `TERMS = ["base", "requests", "continuous", "os_steps", "activity", "accel"]`, `TERM_FEATURE`, `TERM_UNIT`, `FIT_COLS`, `LOO_COLS`, `LOMO_COLS`, `NEGLIGIBLE_REQUESTS_PER_H = 6.0`, `MAX_CONDITION = 1e8`.
  - `nnls(a, b) -> np.ndarray` — min ‖a·x − b‖, x ≥ 0(열 8개 이하, 넘으면 `ValueError`).
  - `@dataclass EnergyFit(regime: str, coef: dict, status: dict, support: dict, sessions: list, req_duration_s: float | None)`, 속성 `n_runs`.
  - `needed_terms(row) -> set` — 시간당 6회를 넘는 단발 측위면 `requests`, 연속 비율 > 0이면 `continuous`, 표시가 1이면 그 센서 항.
  - `fit_energy(runs: pd.DataFrame, regime: str = "sleep", min_support: int = 2) -> EnergyFit | None` — runs 열: `session, method, hours, mah_per_h` + 특징값.
  - `predict_energy(fit, row) -> tuple[float | None, str | None]` — 이유: `no_fit`, `awake_only`, `unidentified:<항>`.
  - `fit_table(fit) -> pd.DataFrame`(열 `FIT_COLS`), `leave_one_out(runs, regime, min_support) -> pd.DataFrame`(열 `LOO_COLS`), `leave_one_method_out(runs, regime, min_support) -> pd.DataFrame`(열 `LOMO_COLS`), `bootstrap_fits(runs, regime, min_support, reps=2000, seed=0) -> list`.

규칙(설계 3장): 회차마다 꼭 필요한 항이 모두 맞춘 항 안에 있어야 그 회차를 쓴다. 바뀌지 않을 때까지 — 꼭 필요한 회차가 `min_support`보다 적은 항은 뺀다(`unsupported`), 가중 설계 행렬의 조건수가 1e8을 넘으면 꼭 필요한 회차가 가장 적은 항부터 뺀다(`collinear`, 같으면 `TERMS`에서 뒤쪽 항). 수면 체제는 `accel`을 처음부터 넣지 않는다(`off`). 가중치 √(시간), 계수 0 이상. `requests`를 못 맞췄는데 `continuous`를 맞췄고 폰의 평균 측위 대기를 알면 `c_req = c_cont × 대기 ÷ 3600`(`fallback`).

- [ ] **Step 1: 실패하는 시험 작성**

`research/tests/test_energy_model.py`를 만든다:

```python
"""배터리 추정 모델의 계수 맞추기·예측·검증(2026-11-21 설계 3·4장). 답을 손으로 셀 수 있는 합성 회차만 쓴다."""
import numpy as np
import pandas as pd
import pytest

from analysis.energy_model import (bootstrap_fits, fit_energy, fit_table, leave_one_method_out, leave_one_out,
                                   needed_terms, nnls, predict_energy)

# 참값: 기본 40 mAh/h, 측위 1회 0.25 mAh, 연속 측위 60 mAh/h, 걸음 센서(os) 5 mAh/h, 활동 인식 3 mAh/h
TRUE = {"base": 40.0, "requests": 0.25, "continuous": 60.0, "os_steps": 5.0, "activity": 3.0}


def _run(session, method, requests_per_h=0.0, continuous_share=0.0, os_steps=0, activity=0, hours=1.0,
         noise=0.0, requests=None, req_duration_s=None):
    y = (TRUE["base"] + TRUE["requests"] * requests_per_h + TRUE["continuous"] * continuous_share
         + TRUE["os_steps"] * os_steps + TRUE["activity"] * activity + noise)
    return {"session": session, "method": method, "hours": hours, "mah_per_h": y,
            "requests_per_h": requests_per_h, "continuous_share": continuous_share, "os_steps": os_steps,
            "activity": activity, "accel": 0,
            "requests": requests if requests is not None else requests_per_h * hours,
            "req_duration_s": req_duration_s}


def _runs():
    return pd.DataFrame([
        _run("e1", "hourly", 1.0, hours=2.0), _run("e2", "hourly", 1.0, hours=1.0),
        _run("b1", "fixed_30s", 120.0), _run("b2", "fixed_30s", 118.0),
        _run("d1", "step_budget[os] e_m=50", 80.0, os_steps=1), _run("d2", "step_budget[os] e_m=50", 60.0, os_steps=1),
        _run("a1", "continuous_10m", continuous_share=1.0), _run("a2", "continuous_10m", continuous_share=1.0),
        _run("c1", "activity_gated", continuous_share=0.7, activity=1),
        _run("c2", "activity_gated", continuous_share=0.5, activity=1),
    ])


def test_nnls_matches_least_squares_when_unconstrained_and_clips_negative_terms():
    a = np.array([[1.0, 0.0], [1.0, 1.0], [1.0, 2.0]])
    assert nnls(a, np.array([1.0, 3.0, 5.0])) == pytest.approx([1.0, 2.0])
    # 최소제곱 기울기가 음수(−1)면 0으로 묶고 남은 열로 다시 푼다: 평균 2
    assert nnls(a, np.array([3.0, 2.0, 1.0])) == pytest.approx([2.0, 0.0])
    # 두 열이 같으면(일차종속) 한 열만 쓴 해를 낸다
    x = nnls(np.array([[1.0, 1.0], [2.0, 2.0]]), np.array([2.0, 4.0]))
    assert x @ np.array([1.0, 1.0]) == pytest.approx(2.0) and (x >= 0).all()
    with pytest.raises(ValueError):
        nnls(np.ones((3, 9)), np.ones(3))


def test_fit_recovers_true_coefficients_from_noise_free_runs():
    fit = fit_energy(_runs(), regime="sleep")
    for term, value in TRUE.items():
        assert fit.coef[term] == pytest.approx(value, abs=1e-6), term
    assert fit.status["accel"] == "off"                                # 수면 체제는 가속도 항을 넣지 않는다
    # 1시간 주기(시간당 1회)는 측위 비용이 꼭 필요한 회차로 세지 않는다(NEGLIGIBLE_REQUESTS_PER_H)
    assert fit.support["requests"] == {"fixed_30s": 2, "step_budget[os] e_m=50": 2}
    assert fit.n_runs == 10 and needed_terms({"requests_per_h": 1.0}) == set()
    assert needed_terms({"requests_per_h": 60.0, "os_steps": 1}) == {"requests", "os_steps"}


def test_predict_reasons():
    fit = fit_energy(_runs())
    assert predict_energy(fit, {"requests_per_h": 60.0, "os_steps": 1})[0] == pytest.approx(40 + 15 + 5)
    assert predict_energy(fit, {"accel": 1, "requests_per_h": 60.0}) == (None, "awake_only")
    assert predict_energy(None, {"requests_per_h": 1.0}) == (None, "no_fit")
    without_c = fit_energy(_runs()[~_runs()["method"].eq("activity_gated")])
    assert without_c.status["activity"] == "unsupported"
    assert predict_energy(without_c, {"continuous_share": 0.6, "activity": 1}) == (None, "unidentified:activity")
    # 깨움 체제 모델에서는 가속도 항도 지지 회차가 있어야 맞춘다
    assert predict_energy(fit_energy(_runs(), regime="awake"), {"accel": 1}) == (None, "unidentified:accel")


def test_runs_needing_an_unfitted_term_leave_the_fit():
    # D 두 회차의 요청 수가 같으면 측위 비용과 걸음 센서 비용을 가를 수 없다(일차종속). 걸음 센서 항을 빼면 D는
    # 설명할 수 없는 회차라 맞추기에서 빠지고, 남은 E로 상수항만 맞춘다 — D의 몫이 상수항에 섞이지 않는다.
    runs = pd.DataFrame([_run("e1", "hourly", 1.0), _run("e2", "hourly", 1.0),
                         _run("d1", "d", 60.0, os_steps=1), _run("d2", "d", 60.0, os_steps=1)])
    fit = fit_energy(runs)
    assert fit.status["os_steps"] == "collinear" and fit.status["requests"] == "unsupported"
    assert fit.sessions == ["e1", "e2"] and fit.coef["base"] == pytest.approx(40.25)
    # 설명할 수 있는 회차가 하나도 없으면 모델이 없다
    only_d = pd.DataFrame([_run("d1", "d", 60.0, os_steps=1), _run("d2", "d", 60.0, os_steps=1)])
    assert fit_energy(only_d) is None


def test_requests_fallback_uses_gnss_time_equivalence():
    # 단발 측위 방식이 하나도 없고(지지 부족) 연속 측위 비용과 폰의 평균 측위 대기(6초)만 알 때
    runs = pd.DataFrame([_run("a1", "continuous_10m", continuous_share=1.0),
                         _run("a2", "continuous_10m", continuous_share=0.5),
                         _run("e1", "hourly", 1.0, requests=1, req_duration_s=6.0)])
    fit = fit_energy(runs)
    assert fit.status["requests"] == "fallback"
    assert fit.req_duration_s == pytest.approx(6.0)
    assert fit.coef["requests"] == pytest.approx(fit.coef["continuous"] * 6 / 3600)


def test_weights_follow_hours():
    # 같은 방식 두 회차가 어긋나면 긴 회차 쪽으로 맞춘다: (2 × 50 + 1 × 44) / 3 = 48
    runs = pd.DataFrame([_run("e1", "hourly", hours=2.0, noise=10.0), _run("e2", "hourly", hours=1.0, noise=4.0)])
    assert fit_energy(runs).coef["base"] == pytest.approx(48.0)


def test_leave_one_out_and_method_out():
    runs = _runs()
    loo = leave_one_out(runs)
    assert len(loo) == 10 and loo["error"].abs().max() == pytest.approx(0, abs=1e-6)   # 잡음이 없으면 맞힌다
    one_a = runs[runs["session"] != "a2"]
    loo1 = leave_one_out(one_a).set_index("session")
    # 회차가 하나뿐인 a1을 빼도 c 회차들의 연속 측위 비율 차이로 continuous를 맞춰 예측한다
    assert loo1.loc["a1", "predicted"] == pytest.approx(100.0)
    lomo = leave_one_method_out(runs).set_index("method")
    # D를 통째로 빼면 걸음 센서 항의 근거가 없다 — 재지 않은 os 정책은 추정할 수 없다는 뜻이다
    assert lomo.loc["step_budget[os] e_m=50", "reason"] == "unidentified:os_steps"
    assert lomo.loc["fixed_30s", "predicted"] == pytest.approx(lomo.loc["fixed_30s", "measured"])
    assert set(lomo.columns) >= {"n_runs", "rel_error"}


def test_fit_table_and_bootstrap():
    fit = fit_energy(_runs())
    t = fit_table(fit).set_index("term")
    assert t.loc["base", "support_runs"] == 10 and t.loc["accel", "status"] == "off"
    assert t.loc["requests", "support_methods"] == "fixed_30s(2) · step_budget[os] e_m=50(2)"
    assert fit_table(None).empty and list(fit_table(None).columns)[0] == "term"
    noisy = _runs()
    noisy["mah_per_h"] += np.where(np.arange(len(noisy)) % 2 == 0, 2.0, -2.0)
    fits = bootstrap_fits(noisy, reps=30, seed=3)
    assert len(fits) == 30 and all(f is not None for f in fits)
    again = bootstrap_fits(noisy, reps=30, seed=3)
    assert [f.coef["base"] for f in fits] == [f.coef["base"] for f in again]       # 시드가 같으면 같다
    assert bootstrap_fits(noisy.iloc[0:0], reps=5) == []
```

- [ ] **Step 2: 실패 확인**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_energy_model.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'analysis.energy_model'`.

- [ ] **Step 3: 구현**

`research/analysis/energy_model.py`:

```python
"""배터리 추정 모델의 계수 맞추기·예측·검증(2026-11-21 배터리 추정 모델 설계 3·4장).

회차가 적어(체제마다 십여 개) 항을 물리적으로 가장 큰 몫만 남겼다. 계수는 모두 0 이상(소모가 음수일 수 없다)이고,
회차 시간(h)으로 가중한 최소제곱으로 맞춘다. scipy가 없어 열이 적은 비음수 최소제곱(nnls)을 직접 푼다.
"""
from __future__ import annotations

import itertools
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
import pandas as pd

# 모델의 항과 그 특징값 열(energy.py가 센다). base는 상수항 — 그 체제의 기록 고정 소모다.
TERMS = ["base", "requests", "continuous", "os_steps", "activity", "accel"]
TERM_FEATURE = {"requests": "requests_per_h", "continuous": "continuous_share", "os_steps": "os_steps",
                "activity": "activity", "accel": "accel"}
TERM_UNIT = {"base": "mAh/h", "requests": "mAh/요청", "continuous": "mAh/h(연속 측위 켜짐 1시간당)",
             "os_steps": "mAh/h", "activity": "mAh/h", "accel": "mAh/h"}
FIT_COLS = ["term", "coef", "unit", "status", "support_runs", "support_methods"]
LOO_COLS = ["session", "method", "measured", "predicted", "error", "rel_error", "reason"]
LOMO_COLS = ["method", "n_runs", "measured", "predicted", "error", "rel_error", "reason"]
MAX_NNLS_COLS = 8
MAX_CONDITION = 1e8     # 열을 단위 길이로 맞춘 설계 행렬의 조건수가 이보다 크면 일차종속으로 본다
# 시간당 이보다 적은 단발 측위(1시간 주기 E는 1~2회)는 측위 1회 비용을 따로 맞추지 못해도 상수항에 묻어 둔다 —
# 측위 1회가 0.1~0.5 mAh라면 시간당 3 mAh 이하로, 기록 고정 소모(수십 mAh/h)에 비해 작다.
NEGLIGIBLE_REQUESTS_PER_H = 6.0


def nnls(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """min ‖a·x − b‖ (x ≥ 0). 열이 적어(≤ 8) 가능한 지지 집합(0이 아닌 계수의 열)을 모두 풀어 잔차가 가장 작은
    해를 고른다 — 반복법 없이 정확한 해다. 최적해 중에는 지지 열이 일차독립인 것이 늘 있으므로(Lawson–Hanson)
    열이 일차종속인 부분집합은 건너뛴다. 잔차가 같으면 열이 적은 해가 이긴다(먼저 찾은 해를 바꾸지 않는다)."""
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    n = a.shape[1]
    if n > MAX_NNLS_COLS:
        raise ValueError(f"nnls는 열 {MAX_NNLS_COLS}개까지만 푼다: {n}")
    best, best_r = np.zeros(n), float(b @ b)
    for k in range(1, n + 1):
        for cols in itertools.combinations(range(n), k):
            sub = a[:, cols]
            if np.linalg.matrix_rank(sub) < k:
                continue
            x = np.linalg.lstsq(sub, b, rcond=None)[0]
            if (x < -1e-9).any():
                continue
            r = float(((sub @ x - b) ** 2).sum())
            if r < best_r - 1e-9 * max(1.0, best_r):
                best_r, best = r, np.zeros(n)
                best[list(cols)] = np.clip(x, 0.0, None)
    return best


@dataclass
class EnergyFit:
    regime: str
    coef: dict              # 맞춘 항(대체한 항 포함)의 계수. base는 늘 있다
    status: dict            # 항마다 fitted | fallback | unsupported | collinear | off
    support: dict           # 항마다 {방식: 그 항이 꼭 필요한 회차 수}(맞추기 후보 회차 전체에서 센다)
    sessions: list          # 실제로 맞추기에 들어간 회차(세션 id)
    req_duration_s: float | None    # 폰 단발 측위 요청의 평균 대기(초, 요청 수 가중). 대체 계수와 해석에 쓴다

    @property
    def n_runs(self) -> int:
        return len(self.sessions)


def _value(row: Mapping, key: str) -> float:
    v = row.get(key)
    return 0.0 if v is None or pd.isna(v) else float(v)


def needed_terms(row: Mapping) -> set:
    """그 회차·재생의 소모를 설명하는 데 꼭 있어야 하는 항(상수항 말고). 단발 측위는 시간당
    NEGLIGIBLE_REQUESTS_PER_H회를 넘을 때만 꼭 필요하다고 본다."""
    need = {t for t in ("continuous", "os_steps", "activity", "accel") if _value(row, TERM_FEATURE[t]) > 0}
    if _value(row, "requests_per_h") > NEGLIGIBLE_REQUESTS_PER_H:
        need.add("requests")
    return need


def _condition(x: np.ndarray) -> float:
    """열을 단위 길이로 맞춘 행렬의 조건수. 행이 열보다 적거나 0인 열이 있으면 풀 수 없으니 무한대다."""
    norms = np.linalg.norm(x, axis=0)
    if x.shape[0] < x.shape[1] or (norms == 0).any():
        return float("inf")
    s = np.linalg.svd(x / norms, compute_uv=False)
    return float("inf") if s[-1] <= 0 else float(s[0] / s[-1])


def _design(rows: pd.DataFrame, terms: list) -> np.ndarray:
    """상수항 + 항마다 특징값 열, 행마다 √(회차 시간)을 곱한 가중 설계 행렬."""
    w = np.sqrt(rows["hours"].to_numpy(dtype=float))
    cols = [np.ones(len(rows))] + [rows[TERM_FEATURE[t]].astype(float).fillna(0).to_numpy() for t in terms]
    return np.column_stack(cols) * w[:, None]


def fit_energy(runs: pd.DataFrame, regime: str = "sleep", min_support: int = 2) -> EnergyFit | None:
    """맞추기 후보 회차(method·session·hours·mah_per_h와 특징값 열)로 계수를 맞춘다. 맞출 회차가 없으면 None.

    회차마다 꼭 필요한 항(needed_terms)이 모두 맞춘 항 안에 있어야 그 회차를 쓴다 — 설명하지 못하는 몫(예: 걸음 센서
    항을 못 맞췄는데 D 회차를 넣으면 그 몫이 상수항에 섞인다)이 다른 계수를 오염시키지 않게 한다. 아래를 더 바뀌지
    않을 때까지 되풀이한다.
    - 항이 꼭 필요한 회차가 min_support개보다 적으면 그 항을 뺀다(unsupported).
    - 남은 항들이 일차종속이면(가중 설계 행렬의 조건수 > MAX_CONDITION) 그 항이 꼭 필요한 회차가 가장 적은 항부터
      뺀다(collinear). 상수항은 빼지 않는다.
    수면 체제에서는 accel 항을 처음부터 넣지 않는다(off) — 가속도 감지기 정책은 폰에서 깨움 체제로만 돈다.
    가중치는 회차 시간(h)이다(짧은 회차일수록 전하량 계단 3.7mAh 오차가 커서 덜 믿는다). 계수는 모두 0 이상(nnls).
    requests를 못 맞췄는데 continuous는 맞췄고 폰의 평균 측위 대기를 알면, 'GNSS가 켜진 시간이 같으면 비용도 같다'고
    보고 requests = continuous × 평균 대기(h)로 대신한다(fallback). 단발 측위는 대기 동안 CPU도 붙잡으므로 실제보다
    작게 나오는 쪽이다.
    """
    if runs is None or runs.empty:
        return None
    runs = runs.reset_index(drop=True)
    needs = [needed_terms(r) for _, r in runs.iterrows()]
    support = {t: {} for t in TERM_FEATURE}
    for method, need in zip(runs["method"], needs):
        for t in need:
            support[t][str(method)] = support[t].get(str(method), 0) + 1
    status = {"accel": "off"} if regime == "sleep" else {}
    active = [t for t in TERMS[1:] if t not in status]
    while True:
        keep = [i for i, need in enumerate(needs) if need <= set(active)]
        count = {t: sum(1 for i in keep if t in needs[i]) for t in active}
        weak = [t for t in active if count[t] < min_support]
        if weak:
            for t in weak:
                active.remove(t)
                status[t] = "unsupported"
            continue
        if not keep:
            return None
        rows = runs.iloc[keep]
        if active and _condition(_design(rows, active)) > MAX_CONDITION:
            t = min(active, key=lambda term: (count[term], -TERMS.index(term)))
            active.remove(t)
            status[t] = "collinear"
            continue
        break
    x = nnls(_design(rows, active), rows["mah_per_h"].to_numpy(dtype=float) * np.sqrt(rows["hours"].to_numpy(float)))
    coef = {"base": float(x[0]), **{t: float(v) for t, v in zip(active, x[1:])}}
    status.update({"base": "fitted", **{t: "fitted" for t in active}})
    with_req = runs[(runs["requests"].fillna(0) > 0) & runs["req_duration_s"].notna()] \
        if {"requests", "req_duration_s"} <= set(runs.columns) else runs.iloc[0:0]
    req_duration = float((with_req["req_duration_s"] * with_req["requests"]).sum() / with_req["requests"].sum()) \
        if len(with_req) else None
    if "requests" not in coef and "continuous" in coef and req_duration is not None:
        coef["requests"] = coef["continuous"] * req_duration / 3600
        status["requests"] = "fallback"
    return EnergyFit(regime=regime, coef=coef, status=status, support=support,
                     sessions=[str(s) for s in rows["session"]], req_duration_s=req_duration)


def predict_energy(fit: EnergyFit | None, row: Mapping) -> tuple[float | None, str | None]:
    """한 행(회차 또는 재생)의 추정 시간당 mAh와, 못 내면 그 이유.
    no_fit: 맞춘 모델이 없다. awake_only: 수면 체제 모델인데 가속도 감지기 정책이다(폰에서 깨움 체제로만 돈다).
    unidentified:<항>: 그 행에 꼭 필요한 항을 맞추지 못했다(지지 회차 부족·일차종속)."""
    if fit is None:
        return None, "no_fit"
    if fit.regime == "sleep" and _value(row, "accel") > 0:
        return None, "awake_only"
    missing = [t for t in TERMS[1:] if t in needed_terms(row) and t not in fit.coef]
    if missing:
        return None, f"unidentified:{missing[0]}"
    total = fit.coef["base"] + sum(c * _value(row, TERM_FEATURE[t]) for t, c in fit.coef.items() if t != "base")
    return float(total), None


def fit_table(fit: EnergyFit | None) -> pd.DataFrame:
    """항마다 계수·단위·상태·지지 회차(방식별 수)."""
    if fit is None:
        return pd.DataFrame(columns=FIT_COLS)
    rows = []
    for term in TERMS:
        sup = {} if term == "base" else fit.support.get(term, {})
        rows.append({"term": term, "coef": fit.coef.get(term), "unit": TERM_UNIT[term],
                     "status": fit.status.get(term),
                     "support_runs": fit.n_runs if term == "base" else sum(sup.values()),
                     "support_methods": "모든 회차" if term == "base" else
                     " · ".join(f"{m}({n})" for m, n in sorted(sup.items()))})
    return pd.DataFrame(rows, columns=FIT_COLS)


def _errors(measured: float, predicted: float | None) -> tuple:
    if predicted is None:
        return None, None
    return predicted - measured, (predicted - measured) / measured if measured else None


def leave_one_out(runs: pd.DataFrame, regime: str = "sleep", min_support: int = 2) -> pd.DataFrame:
    """회차 하나씩 빼고 맞춘 모델로 그 회차를 맞힌다. 뺀 회차가 어떤 항의 유일한 근거면 예측하지 못한다(reason)."""
    rows = []
    runs = runs.reset_index(drop=True)
    for i in range(len(runs)):
        rest = runs.drop(index=i)
        pred, reason = predict_energy(fit_energy(rest, regime, min_support), runs.iloc[i])
        measured = float(runs.loc[i, "mah_per_h"])
        err, rel = _errors(measured, pred)
        rows.append({"session": runs.loc[i, "session"], "method": runs.loc[i, "method"], "measured": measured,
                     "predicted": pred, "error": err, "rel_error": rel, "reason": reason})
    return pd.DataFrame(rows, columns=LOO_COLS)


def leave_one_method_out(runs: pd.DataFrame, regime: str = "sleep", min_support: int = 2) -> pd.DataFrame:
    """방식 하나의 회차를 모두 빼고 맞춘 모델로 그 방식을 맞힌다 — 재지 않은 방식을 추정하는 상황과 같다.
    measured·predicted는 그 방식 회차들의 평균이다. 한 회차라도 예측하지 못하면 그 이유를 남긴다."""
    rows = []
    for method, g in runs.groupby("method", sort=True):
        fit = fit_energy(runs[runs["method"] != method], regime, min_support)
        preds = [predict_energy(fit, r) for _, r in g.iterrows()]
        reason = next((why for _, why in preds if why), None)
        measured = float(g["mah_per_h"].mean())
        pred = None if reason else float(np.mean([p for p, _ in preds]))
        err, rel = _errors(measured, pred)
        rows.append({"method": method, "n_runs": len(g), "measured": measured, "predicted": pred, "error": err,
                     "rel_error": rel, "reason": reason})
    return pd.DataFrame(rows, columns=LOMO_COLS)


def bootstrap_fits(runs: pd.DataFrame, regime: str = "sleep", min_support: int = 2, reps: int = 2000,
                   seed: int = 0) -> list:
    """방식마다 회차를 복원 추출해(방식별 회차 수 그대로) 다시 맞춘 모델 reps개. 회차가 하나뿐인 방식은 늘 그
    회차가 뽑혀, 그 방식의 불확실성은 구간에 들어가지 않는다(설계 한계)."""
    if runs is None or runs.empty or reps <= 0:
        return []
    rng = np.random.default_rng(seed)
    groups = [g.index.to_numpy() for _, g in runs.reset_index(drop=True).groupby("method", sort=True)]
    base = runs.reset_index(drop=True)
    fits = []
    for _ in range(reps):
        idx = np.concatenate([g[rng.integers(0, len(g), len(g))] for g in groups])
        fits.append(fit_energy(base.iloc[idx], regime, min_support))
    return fits
```

- [ ] **Step 4: 통과 확인**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_energy_model.py`
Expected: PASS (8 passed).
Run: `.\.venv\Scripts\python.exe -m pytest`
Expected: 152 passed.

- [ ] **Step 5: 커밋**

```powershell
git add research/analysis/energy_model.py
git add research/tests/test_energy_model.py
git commit -m "research: 배터리 추정 모델 — 회차 시간으로 가중한 비음수 최소제곱(scipy 없이 지지 집합을 모두 푼다), 근거 회차가 모자라거나 일차종속인 항은 빼고 그 항이 필요한 회차도 맞추기에서 뺀다, 단발 측위 비용은 GNSS 시간 등가로만 대신한다, LOO·방식 하나 빼기·방식별 부트스트랩"
git log -1 --format=%B
```

---

### Task 3: research — 결과표(`energy_report.py`)

**Files:**
- Create: `research/analysis/energy_report.py`
- Modify: `research/analysis/stats.py`
- Test: `research/tests/test_energy_report.py`

**Interfaces:**
- Consumes: Task 1의 `FEATURES`·`FEATURE_COLS`, Task 2의 `fit_energy`·`predict_energy`·`needed_terms`·`fit_table`·`leave_one_out`·`leave_one_method_out`·`bootstrap_fits`·`LOMO_COLS`, 기존 `stats.paired_stats`·`PAIRED_COLS`.
- Produces:
  - `RUN_INPUT_COLS`, `ENERGY_RUN_COLS`, `REPLAY_INPUT_COLS`, `ESTIMATE_COLS`, `POLICY_COLS`.
  - `select_runs(runs, regime: str, min_hours: float) -> pd.DataFrame` — `why_not` 열(후보면 None): `regime:<체제>` → `excluded` 값 → `no_rate` → `short` → `no_features` 순서.
  - `policy_table(estimates, fit, fits: list, battery_summary, regime: str, seed: int = 0) -> pd.DataFrame`.
  - `summarize(fit, runs, loo, regime) -> dict` — 키 `regime, status(fitted|no_runs), n_runs, methods, coef, term_status, loo_total, loo_n, loo_mae, loo_mean_abs_rel, loo_max_abs_rel, req_duration_s, req_equiv_s`.
  - `energy_tables(battery_rows: list[dict], replay_rows: list[dict], battery_summary, cfg: dict, stats: dict) -> tuple[dict[str, pd.DataFrame], dict]` — 표 키 `energy_runs, energy_fit, energy_lomo, energy_estimates, energy_policy, energy_paired`. `cfg` = `{regime, min_hours, min_support, bootstrap, seed}`(Task 4의 설정), `stats` = `{targets, use, bootstrap, seed}`.
  - `stats.LOWER_IS_BETTER`에 `est_mah_per_h`(짝 비교에서 낮을수록 좋다).

`energy_runs`의 `used`는 실제로 맞추기에 들어간 회차다. 후보였지만 꼭 필요한 항을 못 맞춰 빠진 회차는 `why_not = unfitted:<항>`이다. `energy_policy`의 범위는 그래프와 같다(평가용 세션이 하나라도 있으면 eval만, 없으면 예비용 전체).

- [ ] **Step 1: 실패하는 시험 작성**

`research/tests/test_energy_report.py`를 만든다:

```python
"""배터리 추정 모델 결과표(2026-11-21 설계 5장)."""
import pandas as pd
import pytest

from analysis.energy_report import (ENERGY_RUN_COLS, ESTIMATE_COLS, POLICY_COLS, energy_tables, policy_table,
                                    select_runs)
from analysis.energy_model import fit_energy

CFG = {"regime": "sleep", "min_hours": 0.4, "min_support": 2, "bootstrap": 40, "seed": 0}
STATS = {"targets": ["step_budget[os] e_m=50"], "use": ["eval"], "bootstrap": 50, "seed": 0}
TRUE = {"base": 40.0, "requests": 0.25, "continuous": 60.0, "os_steps": 5.0, "activity": 3.0}


def _battery(session, method, r=0.0, u=0.0, s=0, a=0, hours=1.0, regime="sleep", excluded=None, noise=0.0):
    y = TRUE["base"] + TRUE["requests"] * r + TRUE["continuous"] * u + TRUE["os_steps"] * s + TRUE["activity"] * a
    return {"session": session, "method": method, "regime": regime, "excluded": excluded, "mah_per_h": y + noise,
            "window_start_ms": 0, "window_end_ms": int(hours * 3_600_000), "hours": hours, "requests": r * hours,
            "requests_per_h": r, "continuous_share": u, "fixes_per_h": r, "req_duration_s": 3.0 if r else None,
            "os_steps": s, "activity": a, "accel": 0, "wakes_per_h": None}


def _batteries():
    return [_battery("e1", "hourly", 1.0, hours=2.0), _battery("e2", "hourly", 1.0, noise=1.0),
            _battery("b1", "fixed_30s", 120.0, noise=-1.0), _battery("b2", "fixed_30s", 120.0, noise=1.0),
            _battery("d1", "step_budget[os] e_m=50", 80.0, s=1), _battery("d2", "step_budget[os] e_m=50", 70.0, s=1),
            _battery("a1", "continuous_10m", u=1.0), _battery("a2", "continuous_10m", u=1.0, noise=2.0),
            _battery("c1", "activity_gated", u=0.7, a=1), _battery("c2", "activity_gated", u=0.5, a=1),
            # 맞추기에 쓰지 않는 회차들
            _battery("old", "continuous_10m", u=1.0, regime="awake"),
            _battery("leak", "fixed_30s", 120.0, excluded="gps_leak:full"),
            _battery("walk15", "step_budget[os] e_m=50", 90.0, s=1, hours=0.25)]


def _replay(session, use, run, policy, detector, r=0.0, u=0.0, s=0, a=0, accel=0, params=""):
    return {"session": session, "use": use, "run": run, "policy": policy, "detector": detector, "params": params,
            "ttff": 0.0, "hours": 1.0, "requests": r, "requests_per_h": r, "continuous_share": u, "fixes_per_h": r,
            "req_duration_s": 1.0 if r else None, "os_steps": s, "activity": a, "accel": accel}


def _replays():
    rows = []
    for k, (rb, rd, rt) in enumerate([(110.0, 90.0, 140.0), (120.0, 70.0, 160.0), (115.0, 60.0, 150.0)]):
        sid = f"s{k}"
        rows += [_replay(sid, "eval", "fixed_30s", "fixed_30s", "os", r=rb),
                 _replay(sid, "eval", "step_budget[os] e_m=50", "step_budget", "os", r=rd, s=1, params="e_m=50"),
                 _replay(sid, "eval", "time_speed e_m=50", "time_speed", "os", r=rt, params="e_m=50"),
                 _replay(sid, "eval", "step_budget[adaptive] e_m=50", "step_budget", "adaptive", r=rd, accel=1,
                         params="e_m=50")]
    rows.append(_replay("p0", "pilot", "fixed_30s", "fixed_30s", "os", r=999.0))      # 범위(eval) 밖
    return rows


def test_select_runs_reasons_in_order():
    runs = select_runs(pd.DataFrame(_batteries()), "sleep", 0.4).set_index("session")
    assert runs.loc["old", "why_not"] == "regime:awake"
    assert runs.loc["leak", "why_not"] == "gps_leak:full"
    assert runs.loc["walk15", "why_not"] == "short"
    assert runs["why_not"].isna().sum() == 10


def test_energy_tables_end_to_end():
    battery_summary = pd.DataFrame([{"method": "fixed_30s", "regime": "sleep", "n": 2, "mah_per_h_mean": 70.0},
                                    {"method": "fixed_30s", "regime": "awake", "n": 1, "mah_per_h_mean": 150.0}])
    tables, summary = energy_tables(_batteries(), _replays(), battery_summary, CFG, STATS)
    runs = tables["energy_runs"].set_index("session")
    assert list(tables["energy_runs"].columns) == ENERGY_RUN_COLS
    assert runs.loc["b1", "fitted"] == pytest.approx(70.0, abs=1.5) and runs.loc["old", "fitted"] is None
    assert runs.loc["b1", "loo_predicted"] is not None
    # 회차가 둘뿐인 방식(D·C)은 하나를 빼면 걸음 센서·활동 인식 항의 지지 회차가 1개라 예측하지 못한다(이유를 남긴다)
    assert runs.loc["d1", "loo_reason"] == "unidentified:os_steps"
    assert runs.loc["c2", "loo_reason"] == "unidentified:activity"
    assert summary["status"] == "fitted" and summary["n_runs"] == 10
    assert (summary["loo_total"], summary["loo_n"]) == (10, 6)
    assert summary["methods"]["fixed_30s"] == 2
    assert summary["req_equiv_s"] == pytest.approx(3600 * summary["coef"]["requests"] / summary["coef"]["continuous"])

    est = tables["energy_estimates"]
    assert list(est.columns) == ESTIMATE_COLS
    adaptive = est[est["run"] == "step_budget[adaptive] e_m=50"]
    assert adaptive["reason"].eq("awake_only").all() and adaptive["est_mah_per_h"].isna().all()

    pol = tables["energy_policy"].set_index("run")
    assert list(tables["energy_policy"].columns) == POLICY_COLS
    ts = pol.loc["time_speed e_m=50"]
    assert ts["scope"] == "eval" and ts["n_sessions"] == 3
    assert ts["est_mah_per_h"] == pytest.approx(40 + 0.25 * 150, abs=1.5)
    assert ts["est_lo"] <= ts["est_mah_per_h"] <= ts["est_hi"]
    assert pol.loc["fixed_30s", "measured_n"] == 2 and pol.loc["fixed_30s", "measured_mah_per_h"] == 70.0
    assert pol.loc["time_speed e_m=50", "measured_n"] == 0
    assert pol.loc["step_budget[adaptive] e_m=50", "reason"] == "awake_only"

    paired = tables["energy_paired"]
    assert set(paired["baseline"]) == {"fixed_30s", "time_speed e_m=50"}      # 추정이 없는 adaptive판은 짝이 없다
    row = paired[paired["baseline"] == "fixed_30s"].iloc[0]
    assert row["metric"] == "est_mah_per_h" and row["wins"] == 3               # 세 세션 모두 제안이 덜 쓴다
    assert not tables["energy_lomo"].empty and not tables["energy_fit"].empty


def test_energy_tables_without_sleep_runs_keep_headers_and_explain():
    awake_only = [_battery("old", "continuous_10m", u=1.0, regime="awake")]
    tables, summary = energy_tables(awake_only, _replays(), None, CFG, STATS)
    assert summary["status"] == "no_runs" and summary["n_runs"] == 0
    assert tables["energy_fit"].empty and tables["energy_lomo"].empty and tables["energy_paired"].empty
    est = tables["energy_estimates"]
    assert est["est_mah_per_h"].isna().all() and set(est["reason"]) == {"no_fit"}
    assert tables["energy_policy"]["est_lo"].isna().all()
    empty, s2 = energy_tables([], [], None, CFG, STATS)
    assert all(list(empty[k].columns) for k in empty) and s2["status"] == "no_runs"


def test_policy_table_interval_needs_most_bootstrap_fits():
    est = pd.DataFrame(_replays())
    fit = fit_energy(pd.DataFrame([_battery("e1", "hourly", 1.0), _battery("e2", "hourly", 1.0)]))
    # 기본·단발 측위 계수를 맞출 회차가 hourly뿐이면 requests는 지지 부족(같은 방식 2회차라도 값이 같아 일차종속)
    t = policy_table(est, fit, [fit] * 4, None, "sleep").set_index("run")
    assert t.loc["fixed_30s", "reason"] in {"unidentified:requests"}
    assert pd.isna(t.loc["fixed_30s", "est_lo"])
```

- [ ] **Step 2: 실패 확인**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_energy_report.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'analysis.energy_report'`.

- [ ] **Step 3: `stats.py` 고치기**

`research/analysis/stats.py`:

찾을 글:

```python
LOWER_IS_BETTER = {"p95_m", "mean_m", "gps_on_s", "fixes", "fixes_per_hour", "walk_p95_m", "vehicle_p95_m",
                   "abs_dist_err_pct"}
```

바꿀 글:

```python
LOWER_IS_BETTER = {"p95_m", "mean_m", "gps_on_s", "fixes", "fixes_per_hour", "walk_p95_m", "vehicle_p95_m",
                   "abs_dist_err_pct", "est_mah_per_h"}
```

- [ ] **Step 4: `energy_report.py` 만들기**

`research/analysis/energy_report.py`:

```python
"""배터리 추정 모델 결과표(2026-11-21 배터리 추정 모델 설계 5장).

energy_runs       배터리 회차마다 맞추기에 썼는지(안 썼으면 이유)·특징값·맞춘 값·한 회차 빼기(LOO) 예측
energy_fit        항마다 계수·단위·상태·지지 회차
energy_lomo       방식 하나 빼기(LOMO) — 재지 않은 방식을 추정하는 상황의 검증
energy_estimates  재생(세션 × 설정)마다 특징값과 추정 시간당 mAh(못 내면 이유)
energy_policy     설정마다 세션 평균 추정과 95% 구간(회차·세션 부트스트랩), 같은 이름의 실측
energy_paired     추정 시간당 mAh의 세션 짝 비교(stats.target 기준)
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .energy import FEATURE_COLS, FEATURES
from .energy_model import (LOMO_COLS, bootstrap_fits, fit_energy, fit_table, leave_one_method_out, leave_one_out,
                           needed_terms, predict_energy)
from .stats import PAIRED_COLS, paired_stats

RUN_INPUT_COLS = ["session", "method", "regime", "excluded", "mah_per_h", "window_start_ms", "window_end_ms",
                  *FEATURE_COLS, "wakes_per_h"]
ENERGY_RUN_COLS = RUN_INPUT_COLS[:4] + ["used", "why_not"] + RUN_INPUT_COLS[4:] + ["fitted", "loo_predicted",
                                                                                  "loo_reason"]
REPLAY_INPUT_COLS = ["session", "use", "run", "policy", "detector", "params", "ttff", *FEATURE_COLS]
ESTIMATE_COLS = REPLAY_INPUT_COLS + ["est_mah_per_h", "reason"]
POLICY_COLS = ["run", "policy", "detector", "params", "ttff", "scope", "n_sessions", "est_mah_per_h", "est_lo",
               "est_hi", "reason", "measured_n", "measured_mah_per_h"]
GROUP_KEYS = ["run", "policy", "detector", "params", "ttff"]


def _frame(rows: list[dict], columns: list[str]) -> pd.DataFrame:
    """정해 둔 열 순서의 표. 행이 없어도 머리줄은 같다(뒤 단계와 CSV가 열 이름을 찾을 수 있게)."""
    df = pd.DataFrame(rows)
    for c in columns:
        if c not in df:
            df[c] = None
    return df[columns].reset_index(drop=True)


def select_runs(runs: pd.DataFrame, regime: str, min_hours: float) -> pd.DataFrame:
    """배터리 회차마다 맞추기 후보가 아닌 이유(why_not, 후보면 None)를 붙인다. 이유는 앞에서부터 하나만 적는다:
    다른 체제(regime:<체제>) → 제외된 회차(excluded 값 그대로) → 시간당 mAh 없음(no_rate) → min_hours보다 짧음
    (short) → actions.csv나 잰 구간이 없어 특징값이 없음(no_features)."""
    def reason(r) -> str | None:
        if r["regime"] != regime:
            return f"regime:{r['regime']}"
        if isinstance(r["excluded"], str) and r["excluded"]:
            return r["excluded"]
        if pd.isna(r["mah_per_h"]):
            return "no_rate"
        if pd.isna(r["hours"]) or float(r["hours"]) < min_hours:
            return "short"
        if pd.isna(r["requests_per_h"]):
            return "no_features"
        return None
    runs = runs.copy()
    runs["why_not"] = pd.Series([reason(r) for _, r in runs.iterrows()], index=runs.index, dtype=object)
    return runs


def _scope(estimates: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    """그래프와 같은 규칙: 평가용(eval) 세션이 하나라도 있으면 그것만, 없으면 예비용 전체."""
    if (estimates["use"] == "eval").any():
        return estimates[estimates["use"] == "eval"], "eval"
    return estimates, "pilot"


def _measured(battery_summary: pd.DataFrame | None, regime: str) -> dict:
    """방식 이름 → (회차 수, 실측 평균 시간당 mAh). 같은 체제만. regime 열이 없는 예전 표는 모두 깨움 체제다."""
    if battery_summary is None or battery_summary.empty:
        return {}
    bs = battery_summary
    if "regime" in bs:
        bs = bs[bs["regime"] == regime]
    elif regime != "awake":
        return {}
    return {str(m): (int(n), float(v)) for m, n, v in zip(bs["method"], bs["n"], bs["mah_per_h_mean"])}


def policy_table(estimates: pd.DataFrame, fit, fits: list, battery_summary: pd.DataFrame | None, regime: str,
                 seed: int = 0) -> pd.DataFrame:
    """설정(run)마다 범위 세션들의 평균 추정과 95% 구간. 추정은 특징값에 대해 선형이라 세션 평균 = 평균 특징값의
    추정이다. 구간은 부트스트랩 모델(fits)마다 세션도 복원 추출해 낸 추정의 2.5·97.5백분위다. 절반 넘는 모델이 그
    설정을 추정하지 못하면 구간을 비운다."""
    if estimates.empty:
        return _frame([], POLICY_COLS)
    est, scope = _scope(estimates)
    measured = _measured(battery_summary, regime)
    rng = np.random.default_rng(seed + 1)
    rows = []
    for key, g in est.groupby(GROUP_KEYS, sort=True, dropna=False):
        feats = g[FEATURES].astype(float).fillna(0).to_numpy()
        point, reason = predict_energy(fit, dict(zip(FEATURES, feats.mean(axis=0))))
        lo = hi = None
        if point is not None and fits:
            vals = []
            for b in fits:
                idx = rng.integers(0, len(g), len(g))
                p, _ = predict_energy(b, dict(zip(FEATURES, feats[idx].mean(axis=0))))
                if p is not None:
                    vals.append(p)
            if len(vals) * 2 >= len(fits):
                lo, hi = float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))
        n, value = measured.get(str(key[0]), (0, None))
        rows.append({**dict(zip(GROUP_KEYS, key)), "scope": scope, "n_sessions": int(g["session"].nunique()),
                     "est_mah_per_h": point, "est_lo": lo, "est_hi": hi, "reason": reason,
                     "measured_n": n, "measured_mah_per_h": value})
    return _frame(rows, POLICY_COLS)


def summarize(fit, runs: pd.DataFrame, loo: pd.DataFrame, regime: str) -> dict:
    """보고서·발표에 옮길 숫자(energy_summary.json). 맞춘 회차가 없으면 status = no_runs. runs는 used 열이 붙은
    energy_runs 표다(methods는 실제로 맞추기에 들어간 회차만 센다)."""
    used = runs[runs["used"]] if len(runs) else runs
    out = {"regime": regime, "status": "no_runs" if fit is None else "fitted",
           "n_runs": 0 if fit is None else fit.n_runs,
           "methods": {str(m): int(n) for m, n in used.groupby("method").size().items()} if len(used) else {},
           "coef": {} if fit is None else dict(fit.coef), "term_status": {} if fit is None else dict(fit.status),
           "loo_total": int(len(loo)), "loo_n": 0, "loo_mae": None, "loo_mean_abs_rel": None,
           "loo_max_abs_rel": None, "req_duration_s": None if fit is None else fit.req_duration_s,
           "req_equiv_s": None}
    ok = loo[loo["predicted"].notna()]
    if len(ok):
        rel = ok["rel_error"].astype(float).abs()
        out.update(loo_n=int(len(ok)), loo_mae=float(ok["error"].astype(float).abs().mean()),
                   loo_mean_abs_rel=float(rel.mean()), loo_max_abs_rel=float(rel.max()))
    if fit is not None and fit.status.get("requests") == "fitted" and fit.coef.get("continuous"):
        # 단발 측위 1회 비용을 '연속 측위 몇 초어치'로 바꾼 값. 폰의 평균 측위 대기(req_duration_s)보다 크면 단발
        # 측위에 GNSS 켜짐 말고도 드는 몫(깨움·CPU 붙잡기·시동)이 있다는 뜻이다.
        out["req_equiv_s"] = 3600 * fit.coef["requests"] / fit.coef["continuous"]
    return out


def energy_tables(battery_rows: list[dict], replay_rows: list[dict], battery_summary: pd.DataFrame | None,
                  cfg: dict, stats: dict) -> tuple[dict[str, pd.DataFrame], dict]:
    """run.py가 모은 행으로 결과표 여섯 개와 요약을 만든다. cfg = experiments.yaml의 energy 블록(regime, min_hours,
    min_support, bootstrap, seed), stats = stats 블록(targets, use, bootstrap, seed)."""
    regime, min_support = cfg["regime"], cfg["min_support"]
    runs = select_runs(_frame(battery_rows, RUN_INPUT_COLS), regime, cfg["min_hours"])
    candidates = runs[runs["why_not"].isna()].reset_index(drop=True)
    fit = fit_energy(candidates, regime, min_support)
    runs["used"] = runs["session"].astype(str).isin(fit.sessions if fit else [])
    fitted_terms = {t for t, s in (fit.status if fit else {}).items() if s == "fitted"}
    for i in runs.index[runs["why_not"].isna() & ~runs["used"]]:
        # 후보였지만 꼭 필요한 항을 못 맞춰 맞추기에서 빠진 회차(예: 걸음 센서 항의 근거가 D 한 회차뿐)
        missing = sorted(needed_terms(runs.loc[i]) - fitted_terms)
        runs.loc[i, "why_not"] = "unfitted:" + ",".join(missing) if missing else "unfitted"
    loo = leave_one_out(candidates, regime, min_support)
    for col in ("fitted", "loo_predicted", "loo_reason"):
        runs[col] = pd.Series([None] * len(runs), index=runs.index, dtype=object)
    picked = runs.index[runs["used"]]
    runs.loc[picked, "fitted"] = [predict_energy(fit, runs.loc[i])[0] for i in picked]
    by_session = loo.set_index("session")
    for i in runs.index[runs["session"].isin(by_session.index)]:
        runs.loc[i, "loo_predicted"] = by_session.loc[runs.loc[i, "session"], "predicted"]
        runs.loc[i, "loo_reason"] = by_session.loc[runs.loc[i, "session"], "reason"]

    est = _frame(replay_rows, REPLAY_INPUT_COLS)
    preds = [predict_energy(fit, r) for _, r in est.iterrows()]
    est["est_mah_per_h"] = [p for p, _ in preds]
    est["reason"] = [why for _, why in preds]
    fits = bootstrap_fits(candidates, regime, min_support, cfg["bootstrap"], cfg["seed"])

    paired = _frame([], PAIRED_COLS)
    if est["est_mah_per_h"].notna().any():
        frame = est.assign(method="energy_model")
        parts = [paired_stats(frame, t, stats["use"], ["est_mah_per_h"], stats["bootstrap"], stats["seed"])
                 for t in stats.get("targets") or []]
        parts = [p for p in parts if not p.empty]
        if parts:
            paired = pd.concat(parts, ignore_index=True)
    tables = {"energy_runs": runs[ENERGY_RUN_COLS], "energy_fit": fit_table(fit),
              "energy_lomo": leave_one_method_out(candidates, regime, min_support) if len(candidates)
              else _frame([], LOMO_COLS),
              "energy_estimates": est[ESTIMATE_COLS],
              "energy_policy": policy_table(est, fit, fits, battery_summary, regime, cfg["seed"]),
              "energy_paired": paired}
    return tables, summarize(fit, runs, loo, regime)
```

- [ ] **Step 5: 통과 확인**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_energy_report.py tests/test_stats.py`
Expected: PASS (7 passed).
Run: `.\.venv\Scripts\python.exe -m pytest`
Expected: 156 passed.

- [ ] **Step 6: 커밋**

```powershell
git add research/analysis/energy_report.py
git add research/analysis/stats.py
git add research/tests/test_energy_report.py
git commit -m "research: 배터리 추정 결과표 — 회차별 사용 여부와 이유·LOO, 계수표, 방식 하나 빼기, 재생마다 추정과 못 낸 이유, 설정별 세션 평균 추정과 회차·세션 부트스트랩 95% 구간(실측과 다른 열), 추정 배터리 짝 비교"
git log -1 --format=%B
```

---

### Task 4: research — 설정·실행 연결(`energy` 블록, `stats.target` 목록)

**Files:**
- Modify: `research/analysis/config.py`, `research/analysis/run.py`, `research/experiments.yaml`
- Test: `research/tests/test_config.py`, `research/tests/test_run.py`
- Docs: `docs/research/analysis-guide.md`

**Interfaces:**
- Consumes: Task 1의 `phone_features`·`replay_features`, Task 3의 `energy_tables`.
- Produces:
  - `Experiment.energy: dict | None` — `{"regime", "min_hours", "min_support", "bootstrap", "seed", "plot_extra_runs"}` 또는 None(블록 없음). `regime`이 `sleep`·`awake`가 아니면 `ValueError`.
  - `Experiment.stats["targets"]: list[str]`(예전 `stats["target"]` 대신). `stats.target`이 문자열이면 한 개짜리 목록, 없으면 빈 목록.
  - `run_experiment(...)`가 돌려주는 dict: `energy` 블록이 있으면 `energy_runs`·`energy_fit`·`energy_lomo`·`energy_estimates`·`energy_policy`·`energy_paired`(DataFrame)와 `energy_summary`(dict)가 더 있다. `skipped`는 늘 마지막 키다.
  - `write_tables(tables: dict, results_dir)` — dict 값은 `<이름>.json`으로 쓴다.
  - `energy_line(summary: dict) -> str` — 콘솔 한 줄.

- [ ] **Step 1: 실패하는 시험 작성**

(a) `research/tests/test_config.py`의 `def test_expand_runs_os_grid():` 바로 위에 시험을 더한다:

찾을 글:

```python
def test_expand_runs_os_grid():
```

바꿀 글:

```python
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


def test_expand_runs_os_grid():
```

(b) 같은 파일 `test_repo_config_files_load`의 마지막 줄 뒤에 확인을 더한다:

찾을 글:

```python
    assert any(r.policy == "step_budget" and r.detector == "os" and r.os_grid_ms == 5000 for r in exp.runs)
```

바꿀 글:

```python
    assert any(r.policy == "step_budget" and r.detector == "os" and r.os_grid_ms == 5000 for r in exp.runs)
    assert exp.energy["regime"] == "sleep" and exp.energy["min_support"] == 2      # 배터리 추정 모델(2026-11-21)
    assert exp.stats["targets"] == ["step_budget[os] e_m=50"]
```

(c) `research/tests/test_run.py`의 `def test_force_deletes_old_cache_even_when_new_response_is_all_fallback(experiment):` 바로 위에 더한다:

찾을 글:

```python
def test_force_deletes_old_cache_even_when_new_response_is_all_fallback(experiment):
```

바꿀 글:

```python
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
    write_tables(t, exp.results_dir)
    assert json.loads((exp.results_dir / "energy_summary.json").read_text(encoding="utf-8"))["n_runs"] == 1
    assert (exp.results_dir / "energy_policy.csv").exists()


def test_energy_without_runs_of_the_regime_says_why(experiment):
    from analysis.run import energy_line
    exp = _with_energy(experiment, "sleep")
    t = run_experiment(exp, EnergyCli(), client=None)
    assert t["energy_summary"]["status"] == "no_runs"
    assert t["energy_runs"]["why_not"].tolist() == ["regime:awake"]      # b1은 cpu가 없는 깨움 체제 회차다
    assert set(t["energy_estimates"]["reason"]) == {"no_fit"}
    assert "추정하지 않음" in energy_line(t["energy_summary"])


def test_force_deletes_old_cache_even_when_new_response_is_all_fallback(experiment):
```

- [ ] **Step 2: 실패 확인**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_config.py tests/test_run.py`
Expected: FAIL — `AttributeError: 'Experiment' object has no attribute 'energy'`, `KeyError: 'targets'` 등.

- [ ] **Step 3: `config.py` 고치기**

`research/analysis/config.py`에서 세 군데를 고친다.

(a) `Experiment` 끝에 필드를 더한다:

찾을 글:

```python
    plots: bool = True
```

바꿀 글:

```python
    plots: bool = True
    energy: dict | None = None      # 배터리 추정 모델 설정. None이면 모델을 돌리지 않는다(2026-11-21 설계 6장)
```

(b) `load_experiment`의 `stats`:

찾을 글:

```python
        stats={"target": st.get("target"),
```

바꿀 글:

```python
        stats={"targets": _targets(st.get("target")),
```

(c) `load_experiment` 끝과 그 뒤에 도우미 함수를 더한다:

찾을 글:

```python
        plots=bool(c.get("plots", True)),
    )
```

바꿀 글:

```python
        plots=bool(c.get("plots", True)),
        energy=_energy(c.get("energy")),
    )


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
```

- [ ] **Step 4: `run.py` 고치기**

`research/analysis/run.py`에서 일곱 군데를 고친다.

(a) import:

찾을 글:

```python
from .config import Experiment, load_experiment, load_sessions
```

바꿀 글:

```python
from .config import Experiment, load_experiment, load_sessions
from .energy import phone_features, replay_features
from .energy_report import energy_tables
```

(b) 모을 목록:

찾을 글:

```python
    path_rows, stay_rows, step_rows, carry_rows, skipped, battery_rows = [], [], [], [], [], []
```

바꿀 글:

```python
    path_rows, stay_rows, step_rows, carry_rows, skipped, battery_rows = [], [], [], [], [], []
    energy_battery, energy_replay = [], []     # 배터리 추정 모델 입력(exp.energy가 있을 때만 모은다)
```

(c) 배터리 회차(특징값은 배터리 지표와 따로 잡는다):

찾을 글:

```python
        if s["use"] in exp.battery["use"]:
            try:
                row = battery_run(sdir, exp.battery["current_units"], exp.battery["align_steps"],
                                  exp.battery["package"], s.get("until_ms"), s.get("still_until_ms"))
                # 시스템 GPS가 새는 위치 요청 때문에 켜져 있던 회차는 정책을 잰 것이 아니라 요약에서 뺀다(행은 남긴다).
                if s.get("gps_leak") and not row["excluded"]:
                    row["excluded"] = f"gps_leak:{s['gps_leak']}"
                battery_rows.append({**row, "use": s["use"]})
            except SESSION_ERRORS as e:
                skipped.append({"session": s["id"], "what": "battery", "reason": f"{type(e).__name__}: {e}"})
```

바꿀 글:

```python
        if s["use"] in exp.battery["use"]:
            row = None
            try:
                row = battery_run(sdir, exp.battery["current_units"], exp.battery["align_steps"],
                                  exp.battery["package"], s.get("until_ms"), s.get("still_until_ms"))
                # 시스템 GPS가 새는 위치 요청 때문에 켜져 있던 회차는 정책을 잰 것이 아니라 요약에서 뺀다(행은 남긴다).
                if s.get("gps_leak") and not row["excluded"]:
                    row["excluded"] = f"gps_leak:{s['gps_leak']}"
                battery_rows.append({**row, "use": s["use"]})
            except SESSION_ERRORS as e:
                skipped.append({"session": s["id"], "what": "battery", "reason": f"{type(e).__name__}: {e}"})
            if row is not None and exp.energy is not None:
                # 배터리 지표와 따로 잡는다: actions.csv가 깨져도 battery_runs 행은 그대로 남아야 한다.
                try:
                    feats = phone_features(sdir, s.get("until_ms"), exp.battery["align_steps"]) or {}
                except SESSION_ERRORS as e:
                    skipped.append({"session": s["id"], "what": "energy", "reason": f"{type(e).__name__}: {e}"})
                    feats = {}
                energy_battery.append({**{k: row[k] for k in ("session", "method", "regime", "excluded", "hours",
                                                              "mah_per_h")}, **feats})
```

(d) 재생마다(경로 지표와 따로 잡는다):

찾을 글:

```python
            stay_rows.append(stay_row)
            for m in methods:
```

바꿀 글:

```python
            stay_rows.append(stay_row)
            if exp.energy is not None:
                # 경로 지표와 따로 잡는다: 특징값을 못 세도(예전 결과 폴더에 actions.csv가 없음) 경로 지표는 낸다.
                try:
                    feats = replay_features(out, summary, spec.policy, spec.detector)
                    if feats is None:
                        skipped.append({"session": s["id"], "what": f"{spec.label} / energy",
                                        "reason": "actions.csv 없음"})
                    else:
                        energy_replay.append({**{k: run_info[k] for k in ("session", "use", "run", "policy",
                                                                          "detector", "params", "ttff")}, **feats})
                except SESSION_ERRORS as e:
                    skipped.append({"session": s["id"], "what": f"{spec.label} / energy",
                                    "reason": f"{type(e).__name__}: {e}"})
            for m in methods:
```

(e) 표 묶음(짝 비교는 `targets` 목록마다, 배터리 추정 표):

찾을 글:

```python
    st = exp.stats
    paired = paired_stats(path, st["target"], st["use"], st["metrics"], st["bootstrap"], st["seed"]) \
        if st.get("target") else pd.DataFrame(columns=PAIRED_COLS)
    return {"path_metrics": path, "paired_stats": paired,
            "stay_metrics": _frame(stay_rows, cols["stay_metrics"]),
            "step_metrics": _frame(step_rows, cols["step_metrics"]),
            "step_counts_by_carry": _frame(carry_rows, cols["step_counts_by_carry"]),
            "battery_runs": runs,
            "battery_summary": battery_summary(runs, exp.battery.get("baseline"), exp.battery.get("day")),
            "skipped": pd.DataFrame(skipped, columns=SKIPPED_COLS)}
```

바꿀 글:

```python
    st = exp.stats
    # 제안 방식(stats.target)이 여럿이면 방식마다 짝 비교를 내 이어 붙인다. 하나면 예전과 같은 표다.
    parts = [paired_stats(path, t, st["use"], st["metrics"], st["bootstrap"], st["seed"]) for t in st["targets"]]
    parts = [p for p in parts if not p.empty]
    paired = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=PAIRED_COLS)
    summary = battery_summary(runs, exp.battery.get("baseline"), exp.battery.get("day"))
    tables = {"path_metrics": path, "paired_stats": paired,
              "stay_metrics": _frame(stay_rows, cols["stay_metrics"]),
              "step_metrics": _frame(step_rows, cols["step_metrics"]),
              "step_counts_by_carry": _frame(carry_rows, cols["step_counts_by_carry"]),
              "battery_runs": runs,
              "battery_summary": summary}
    if exp.energy is not None:
        energy, energy_summary = energy_tables(energy_battery, energy_replay, summary, exp.energy, st)
        tables.update(energy)
        tables["energy_summary"] = energy_summary
    tables["skipped"] = pd.DataFrame(skipped, columns=SKIPPED_COLS)
    return tables
```

(f) `write_tables`가 dict를 JSON으로 쓰고, 콘솔 한 줄 함수를 더한다:

찾을 글:

```python
def write_tables(tables: dict[str, pd.DataFrame], results_dir: Path) -> None:
    results_dir.mkdir(parents=True, exist_ok=True)
    for name, df in tables.items():
        df.to_csv(results_dir / f"{name}.csv", index=False, encoding="utf-8")


def _print_summary(tables: dict[str, pd.DataFrame]) -> None:
```

바꿀 글:

```python
def write_tables(tables: dict, results_dir: Path) -> None:
    """표는 <이름>.csv, 요약(dict, 예: energy_summary)은 <이름>.json으로 쓴다."""
    results_dir.mkdir(parents=True, exist_ok=True)
    for name, df in tables.items():
        if isinstance(df, dict):
            (results_dir / f"{name}.json").write_text(json.dumps(df, ensure_ascii=False, indent=2), encoding="utf-8")
        else:
            df.to_csv(results_dir / f"{name}.csv", index=False, encoding="utf-8")


def energy_line(summary: dict) -> str:
    """배터리 추정 모델 한 줄 요약(콘솔). 맞추지 못했으면 그 까닭을 쓴다."""
    if summary["status"] != "fitted":
        return f"[energy] 추정하지 않음: {summary['regime']} 체제에서 맞추기에 쓸 배터리 회차가 없다(energy_runs.csv의 why_not)"
    coef = ", ".join(f"{k} {v:.3g}" for k, v in summary["coef"].items())
    loo = (f"LOO {summary['loo_n']}/{summary['loo_total']}회차 평균 |오차| {summary['loo_mae']:.1f} mAh/h "
           f"({summary['loo_mean_abs_rel'] * 100:.0f}%)") if summary["loo_n"] else "LOO 예측 없음"
    return f"[energy] {summary['regime']} 체제 회차 {summary['n_runs']}개로 맞춤 — {coef}; {loo}"


def _print_summary(tables: dict) -> None:
```

(g) 콘솔 요약:

찾을 글:

```python
            print(f"\n[{name}] {len(tables[name])}행")
    if not tables["skipped"].empty:
```

바꿀 글:

```python
            print(f"\n[{name}] {len(tables[name])}행")
    if "energy_summary" in tables:
        print("\n" + energy_line(tables["energy_summary"]))
    if not tables["skipped"].empty:
```

- [ ] **Step 5: `experiments.yaml`에 `energy` 블록을 더한다**

`research/experiments.yaml` 끝(`plots: true` 뒤)에 덧붙인다:

```yaml

energy:                     # 배터리 추정 모델(2026-11-21 설계). 이 블록이 없으면 돌지 않는다
  regime: sleep             # 이 체제의 배터리 회차로만 맞춘다(깨움·수면을 섞지 않는다)
  min_hours: 0.4            # 이보다 짧은 회차는 맞추기에서 뺀다(전하량 계단 3.7mAh 오차)
  min_support: 2            # 항마다 그 항이 꼭 필요한 회차가 이만큼 있어야 맞춘다
  bootstrap: 2000           # 방식별 95% 구간(회차·세션 부트스트랩)
  seed: 0
  plot_extra_runs: []       # 본 실험이 아니어도 그림 6에 넣을 재생 이름
```

- [ ] **Step 6: 통과 확인**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_config.py tests/test_run.py`
Expected: PASS.
Run: `.\.venv\Scripts\python.exe -m pytest`
Expected: 160 passed.

- [ ] **Step 7: 안내 문서**

`docs/research/analysis-guide.md` 5절 표에서:

찾을 글:

```markdown
| `skipped.csv` | 건너뛴 세션·재생·복원과 이유 |
```

바꿀 글:

```markdown
| `energy_runs.csv`·`energy_fit.csv`·`energy_lomo.csv`·`energy_estimates.csv`·`energy_policy.csv`·`energy_paired.csv`·`energy_summary.json` | 배터리 추정 모델(10절) — `experiments.yaml`에 `energy` 블록이 있을 때만 |
| `skipped.csv` | 건너뛴 세션·재생·복원과 이유 |
```

같은 파일 끝에 덧붙인다:

```markdown

## 10. 배터리 추정 모델 (2026-11-21)

설계는 `docs/superpowers/specs/2026-11-21-energy-model-design.md`다. `experiments.yaml`에 `energy` 블록이 있을 때만 돈다.

- 배터리 회차(`use: battery`) 중 `energy.regime`(기본 `sleep`) 체제이고 제외되지 않았고 `min_hours`(0.4시간) 이상인 회차로
  `시간당 mAh = base + c_req × 시간당 단발 측위 요청 + c_cont × 연속 측위 켜짐 비율 + k_os × [걸음 센서(os)] + k_act × [활동 인식]`을
  맞춘다(회차 시간 가중, 계수 0 이상). 특징값은 폰 회차의 `actions.csv`·`fixes.csv`(배터리를 잰 바로 그 구간)와 재생 결과의 같은
  파일(세션 전체)에서 같은 규칙으로 센다.
- 회차가 모자라 맞추지 못한 항은 비운다(`energy_fit.csv`의 `status`: `unsupported`·`collinear`). 그 항이 필요한 회차는 맞추기에서
  빠지고(`energy_runs.csv`의 `why_not = unfitted:<항>`), 그 항이 필요한 재생 설정은 추정하지 않는다(`energy_estimates.csv`의
  `reason = unidentified:<항>`). 가속도 감지기 설정은 수면 체제 모델로 추정하지 않는다(`awake_only`).
- 검증: `energy_runs.csv`의 `loo_predicted`(그 회차를 빼고 맞춘 모델의 예측)와 `energy_lomo.csv`(방식 하나를 통째로 빼고 맞힌 결과).
  발표에서 모델 오차로 말할 숫자는 LOMO다.
- `energy_policy.csv`의 `est_*`는 추정, `measured_*`는 같은 이름의 실측이다. 그림 6은 추정을 빈 점·점선, 실측을 찬 점으로 그린다.
- 수면 체제 회차가 없으면 `energy_summary.json`의 `status`가 `no_runs`이고 추정은 모두 `no_fit`이다. 그림 6은 그리지 않는다.
```

- [ ] **Step 8: 커밋**

```powershell
git add research/analysis/config.py
git add research/analysis/run.py
git add research/experiments.yaml
git add research/tests/test_config.py
git add research/tests/test_run.py
git add docs/research/analysis-guide.md
git commit -m "research: experiments.yaml의 energy 블록이 있을 때만 배터리 추정 모델을 돌린다 — 폰 회차·재생의 특징값을 다른 지표와 따로 모으고(실패해도 기존 행은 남는다), 결과표 여섯 개와 energy_summary.json, 콘솔 한 줄. stats.target은 목록도 받는다(문자열 하나면 예전과 같은 표)"
git log -1 --format=%B
```

---

### Task 5: research — 그림 6(배터리 추정–경로 오차)

**Files:**
- Modify: `research/analysis/plots.py`, `research/analysis/run.py`
- Test: `research/tests/test_plots.py`
- Docs: `docs/research/analysis-guide.md`, `docs/superpowers/specs/2026-11-07-footstep-research-implementation-design.md`

**Interfaces:**
- Consumes: Task 3의 `energy_policy` 열(`run, est_mah_per_h, est_lo, est_hi, measured_mah_per_h`), Task 4의 `energy_runs`(`used`)·`energy_summary`(`regime`)·`Experiment.energy["plot_extra_runs"]`.
- Produces:
  - `plots.REGIME_NAME`, `plots.energy_family(run: str, policy: str, detector: str) -> str`.
  - `plots.plot_energy_tradeoff(path, energy_policy, out, extra_runs=(), n_runs=None, regime="sleep") -> Path | None` — 추정이 하나도 없으면 None.
  - `plots.make_all(tables: dict, fig_dir, energy_extra_runs=()) -> list[Path]` — 7번째로 `6_tradeoff_energy.png`(값이 있을 때만).

그림 규칙(설계 5장): 추정은 빈 점·점선(가로 막대 = 95% 구간), 같은 이름의 실측은 찬 점, 둘을 회색 선으로 잇는다. 범례에 '빈 점·점선 = 추정(모델)', '찬 점 = 실측'. x축 이름에 '추정(수면 체제 모델, 회차 n개)'. 세로축·복원 방법·범위는 그림 1과 같다(`pick_method`, `main_runs` + `extra_runs`, 평가용 세션이 있으면 eval만, 로그 눈금).

- [ ] **Step 1: 실패하는 시험 작성**

`research/tests/test_plots.py`의 `def test_battery_plots_do_not_mix_regimes(tmp_path, monkeypatch):` 바로 위에 더한다:

찾을 글:

```python
def test_battery_plots_do_not_mix_regimes(tmp_path, monkeypatch):
```

바꿀 글:

```python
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


def test_energy_tradeoff_skips_without_estimates_and_make_all_adds_figure_6(tmp_path):
    from analysis import plots
    none = _energy_policy().assign(est_mah_per_h=None)
    assert plots.plot_energy_tradeoff(_path_rows(), none, tmp_path / "e.png") is None
    assert plots.plot_energy_tradeoff(_path_rows(), None, tmp_path / "e.png") is None
    files = make_all(_tables(energy_policy=_energy_policy()), tmp_path)
    assert files[-1].name == "6_tradeoff_energy.png"
    assert plots.energy_family("step_budget[os] e_m=50 stride_learn=true", "step_budget", "os") == \
        "step_budget[os] 보폭 학습"


def test_battery_plots_do_not_mix_regimes(tmp_path, monkeypatch):
```

- [ ] **Step 2: 실패 확인**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_plots.py`
Expected: FAIL — `AttributeError: module 'analysis.plots' has no attribute 'plot_energy_tradeoff'`.

- [ ] **Step 3: `plots.py` 고치기**

`research/analysis/plots.py`에서 세 군데를 고친다.

(a) import:

찾을 글:

```python
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib import font_manager  # noqa: E402
```

바꿀 글:

```python
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
```

(b) `make_all` 앞에 그림 6 함수를 더하고 `make_all` 머리를 바꾼다:

찾을 글:

```python
def make_all(tables: dict[str, pd.DataFrame], fig_dir: Path) -> list[Path]:
    fig_dir = Path(fig_dir)
    plans = [
```

바꿀 글:

```python
REGIME_NAME = {"sleep": "수면", "awake": "깨움"}


def energy_family(run: str, policy: str, detector: str) -> str:
    """그림 6의 계열. 보폭 학습판(stride_learn=true)은 같은 정책의 고정 보폭판과 다른 선으로 잇는다."""
    name = family(policy, detector)
    return f"{name} 보폭 학습" if "stride_learn=true" in str(run) else name


def plot_energy_tradeoff(path: pd.DataFrame, energy_policy: pd.DataFrame | None, out: Path,
                         extra_runs=(), n_runs: int | None = None, regime: str = "sleep"):
    """6. 배터리(추정)–오차: 재생 설정을 추정 시간당 mAh(빈 점·점선, 가로 막대 = 95% 구간)에 놓는다. 같은 이름의
    실측이 있는 설정은 실측 시간당 mAh(찬 점)를 같은 높이에 찍고 추정과 회색 선으로 이어, 모델이 얼마나 어긋나는지
    보이게 한다. 세로는 그림 1과 같은 경로 오차 P95(로그)다. 본 실험(main_runs)과 extra_runs(예: 보폭 학습판)만 그린다.
    추정이 하나도 없으면(배터리 회차가 아직 없음) 그리지 않는다."""
    if energy_policy is None or energy_policy.empty or energy_policy["est_mah_per_h"].isna().all():
        return None
    df, scope = _scope(path)
    if df.empty or df["p95_m"].isna().all():
        return None
    method = pick_method(df)
    df = df[df["method"] == method]
    shown = pd.concat([main_runs(df), df[df["run"].isin(list(extra_runs))]]).drop_duplicates()
    g = shown.groupby(["run", "policy", "detector"], sort=True).agg(y=("p95_m", "mean")).reset_index()
    g = g.merge(energy_policy[["run", "est_mah_per_h", "est_lo", "est_hi", "measured_mah_per_h"]], on="run")
    g = g.dropna(subset=["est_mah_per_h", "y"])
    if g.empty:
        return None
    g["family"] = [energy_family(r, p, d) for r, p, d in zip(g["run"], g["policy"], g["detector"])]
    names = [f for f in FAMILY_ORDER if f in set(g["family"])] + sorted(set(g["family"]) - set(FAMILY_ORDER))
    fig, ax = plt.subplots(figsize=(8, 5))
    for i, name in enumerate(names):
        f = g[g["family"] == name].sort_values("est_mah_per_h")
        color = _color(i)
        x = f["est_mah_per_h"].astype(float)
        lo = (x - f["est_lo"].astype(float)).clip(lower=0).fillna(0).to_numpy()
        hi = (f["est_hi"].astype(float) - x).clip(lower=0).fillna(0).to_numpy()
        ax.errorbar(x.to_numpy(), f["y"].to_numpy(dtype=float), xerr=np.vstack([lo, hi]), color=color, linewidth=1.5,
                    linestyle="none" if name == "현재 앱" else "--", marker="o", markersize=7,
                    markerfacecolor="white", markeredgecolor=color, markeredgewidth=1.5, elinewidth=0.8,
                    capsize=2, label=name if i < len(SERIES) else f"기타: {name}", zorder=3)
        m = f.dropna(subset=["measured_mah_per_h"])
        for x0, x1, y in zip(m["est_mah_per_h"], m["measured_mah_per_h"], m["y"]):
            ax.plot([x0, x1], [y, y], color=MUTED, linewidth=1, zorder=2)
        ax.scatter(m["measured_mah_per_h"], m["y"], color=color, s=49, edgecolors="white", linewidths=1.5, zorder=4)
    handles, _ = ax.get_legend_handles_labels()
    handles += [Line2D([], [], marker="o", linestyle="--", color=INK, markerfacecolor="white",
                       label="빈 점·점선 = 추정(모델)"),
                Line2D([], [], marker="o", linestyle="none", color=INK, label="찬 점 = 실측")]
    ax.legend(handles=handles, frameon=False, fontsize=8, loc="upper right")
    ax.set_yscale("log")
    runs_note = f", 회차 {n_runs}개" if n_runs else ""
    ax.set_xlabel(f"시간당 mAh — 추정({REGIME_NAME.get(regime, regime)} 체제 모델{runs_note}), 찬 점은 실측")
    ax.set_ylabel("경로 오차 P95 (m, 로그)")
    ax.set_title(f"배터리(추정)–경로 오차 ({method}, {scope} 세션 평균)", loc="left")
    return _save(fig, out)


def make_all(tables: dict, fig_dir: Path, energy_extra_runs=()) -> list[Path]:
    fig_dir = Path(fig_dir)
    energy_runs = tables.get("energy_runs")
    n_runs = int(energy_runs["used"].sum()) if energy_runs is not None and len(energy_runs) else None
    regime = (tables.get("energy_summary") or {}).get("regime", "sleep")
    plans = [
```

(c) `make_all`의 그림 목록 끝:

찾을 글:

```python
        ("5_reconstruct.png", lambda out: plot_reconstruct(tables["path_metrics"], out)),
    ]
```

바꿀 글:

```python
        ("5_reconstruct.png", lambda out: plot_reconstruct(tables["path_metrics"], out)),
        ("6_tradeoff_energy.png", lambda out: plot_energy_tradeoff(tables["path_metrics"], tables.get("energy_policy"),
                                                                   out, energy_extra_runs, n_runs, regime)),
    ]
```

- [ ] **Step 4: `run.py`의 `main`이 그림 6 추가 재생을 넘긴다**

`research/analysis/run.py`:

찾을 글:

```python
        for f in make_all(tables, exp.results_dir / "figures"):
```

바꿀 글:

```python
        extra = exp.energy["plot_extra_runs"] if exp.energy else []
        for f in make_all(tables, exp.results_dir / "figures", energy_extra_runs=extra):
```

- [ ] **Step 5: 통과 확인**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_plots.py`
Expected: PASS (`test_make_all_writes_six_pngs`도 그대로 통과 — energy 표가 없으면 그림 6은 없다).
Run: `.\.venv\Scripts\python.exe -m pytest`
Expected: 162 passed.

- [ ] **Step 6: 문서**

`docs/research/analysis-guide.md` 5절 표의 그림 줄:

찾을 글:

```markdown
| `figures/` | `1_tradeoff_fixes.png`·`1_tradeoff_mah.png`(배터리–오차 곡선), `2_battery.png`, `3_stay_f1.png`, `4_steps.png`, `5_reconstruct.png` — 값이 있는 것만 |
```

바꿀 글:

```markdown
| `figures/` | `1_tradeoff_fixes.png`·`1_tradeoff_mah.png`(배터리–오차 곡선), `2_battery.png`, `3_stay_f1.png`, `4_steps.png`, `5_reconstruct.png`, `6_tradeoff_energy.png`(배터리 추정–오차, 10절) — 값이 있는 것만 |
```

`docs/superpowers/specs/2026-11-07-footstep-research-implementation-design.md` 7-3 그래프 목록:

찾을 글:

```markdown
5. 복원 방법별 경로 오차 (같은 입력)
```

바꿀 글:

```markdown
5. 복원 방법별 경로 오차 (같은 입력)
6. 배터리(추정)–오차 곡선 — 실측 회차로 맞춘 배터리 추정 모델로 모든 재생 설정을 배터리 축에 놓는다(2026-11-21,
   `2026-11-21-energy-model-design.md`). 추정은 빈 점, 실측은 찬 점으로 나눠 그린다
```

- [ ] **Step 7: 커밋**

```powershell
git add research/analysis/plots.py
git add research/analysis/run.py
git add research/tests/test_plots.py
git add docs/research/analysis-guide.md
git add docs/superpowers/specs/2026-11-07-footstep-research-implementation-design.md
git commit -m "research: 그림 6 배터리(추정)–경로 오차 — 추정은 빈 점·점선과 95% 구간, 같은 이름의 실측은 찬 점으로 나눠 그리고 둘을 이어 모델 오차가 보이게 한다. 추정이 없으면 그리지 않는다"
git log -1 --format=%B
```

---

### Task 6: 컨트롤러 — 실제 자료로 돌려 보기(커밋 없음)

구현자가 아니라 컨트롤러가 한다. 결과 파일(`research/results/`)은 커밋하지 않고, 좌표는 출력하지 않는다(아래 명령은 집계만 낸다).

- [ ] **Step 1: 전체 시험**

```powershell
Push-Location research
.\.venv\Scripts\python.exe -m pytest
Pop-Location
```
Expected: 162 passed.

- [ ] **Step 2: 로컬 자료로 분석(복원 서버 없이)**

```powershell
Push-Location research
.\.venv\Scripts\python.exe -m analysis.run --config experiments.yaml --no-reconstruct
Get-Content results\energy_summary.json -Encoding UTF8
.\.venv\Scripts\python.exe -c "import pandas as pd; r = pd.read_csv('results/energy_runs.csv'); print(r[['session','method','regime','used','why_not','hours','requests_per_h','continuous_share','os_steps','wakes_per_h']].to_string(index=False)); print(pd.read_csv('results/energy_estimates.csv')['reason'].value_counts(dropna=False))"
Pop-Location
```
Expected(수면 체제 회차가 아직 없을 때): 콘솔에 `[energy] 추정하지 않음: sleep 체제에서 …`, `status`가 `no_runs`, 배터리 회차의 `why_not`이 모두 `regime:awake`, 추정 이유가 모두 `no_fit`, `figures/6_tradeoff_energy.png` 없음. 수면 체제 회차가 들어온 뒤면 `energy_fit.csv`의 항 상태와 `energy_lomo.csv`를 사용자에게 보고한다.

- [ ] **Step 3: 수집이 끝난 뒤(11/27 이후) 다시 돌려 보고**

수면 체제 회차를 `sessions.yaml`에 `use: battery`로 등록한 뒤 Step 2를 다시 돈다. 보고할 것: 맞춘 회차 수와 방식(`energy_summary.json`의 `methods`), 항마다 계수와 상태(`energy_fit.csv`), LOO 평균 절대 오차·상대 오차, LOMO(`energy_lomo.csv`, 특히 B와 E), `req_equiv_s`와 `req_duration_s`, 그림 6. 값이 이상하면(상수항이 무기록 바탕 소모보다 작다 등) 설계 7·8장대로 숨기지 않고 그대로 적는다.
