# 개인 보폭 학습 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `step_budget`의 보행 예산 보폭을, 정책이 이미 잰 측위의 곧은 보행 사슬로 배우는 선택 옵션(`stride_learn=true`, `stride_q`)을 footstep_core에 더하고, 재생으로만 평가하는 분석(예산 맞춤 지표·pilot 규칙의 분위수 선택·짝 비교·추정 배터리)을 research에 더한다. 옵션을 주지 않으면 기존 동작·결과 파일은 그대로다.

**Architecture:** footstep_core에 순수 Dart 추정기 `StrideLearner`를 두고 `StepBudgetPolicy`가 보행 예산에서만 그 값을 쓴다(탈것 판정은 고정 보폭). 정책 안의 값을 재생 `summary.json`의 `policy_stats`로 남기는 인터페이스 `ReportsStats`를 더한다. research에는 `stride.py`(예산 맞춤·행 만들기·pilot 규칙)와 `stride` 설정 블록을 더해 `run.py`가 `stride_runs.csv`·`stride_choice.json`을 낸다. 배터리는 앞 계획의 배터리 추정 모델(`energy_*`)이 재생 설정마다 추정한다.

**Tech Stack:** Dart 3.13.2(footstep_core, `test` 1.33, `lints` 6.1), Python 3 + numpy·pandas·pytest(`research/.venv`). 새 pub·pip 의존성 없음.

**설계 문서(근거):** `docs/superpowers/specs/2026-11-21-stride-learning-design.md`. 앞 계획 `docs/superpowers/plans/2026-11-21-energy-model.md`를 먼저 끝낸다(이 계획의 Task 4가 그 계획의 `stats.target` 목록·`write_tables`의 JSON·`energy.plot_extra_runs`를 쓴다).

**실행 방식:** 태스크마다 새 서브에이전트(구현자 effort xhigh)가 하나씩 맡는다. 각 태스크는 이 머리말·Global Constraints와 자기 태스크 글만 보고 끝낼 수 있게 썼다. Task 5는 컨트롤러가 한다.

**설계 검증(계획을 쓰며 저장소 밖 임시 사본에서 돌려 봄, 커밋하지 않음):** 이 계획의 '새 파일'과 '찾을 글 → 바꿀 글'은 생성 스크립트가 앞 계획을 적용한 사본에 차례로 적용해 본 그대로다(찾을 글이 한 번씩만 있는 것까지 확인). `replay_engine.dart`·`replay_engine_test.dart`의 찾을 글은 `cpusleep`의 새 판(`90f14de`)에도 한 번씩 있다.
- footstep_core `dart test`: 기존 261 → Task 1 뒤 268 → Task 2 뒤 273 → Task 3 뒤 275 통과, `dart analyze` 0건.
- research `pytest`: 앞 계획 뒤 162 → Task 4 뒤 167 통과.
- 실제 로컬 세션 여섯 개(pilot 4, eval 2)를 프로토타입으로 재생(설계 6장): 배운 보폭 0.68~0.75m, 처음 보폭 0.6/0.9m에서 시작해도 긴 세션 셋에서는 약 0.7m로 모임(짧은 세션은 표본이 모자라 처음 값 근처), pilot 규칙은 분위수 0.75를 고름(pilot 초과율 고정 0.239 대 학습 0.236), `skipped.csv`의 stride·energy 행 0건.

## 설계에서 비어 있던 곳 — 이 계획이 정한 것

1. **추정기의 자리:** 순수 클래스 `StrideLearner`(정책 밖)로 두어 따로 시험한다. 정책은 측위마다 '앞 측위 뒤 걸음 수'와 '줄곧 보행이었는가'만 알려 준다.
2. **'줄곧 보행':** 정책의 `_segmentWalking` — 측위 때 정책 상태가 보행이면 켜고, 감지기가 보행 아닌 상태를 알리거나 정책이 보행 아닌 상태로 바뀌면 끈다. 다음 측위 때 켜져 있고 상태도 보행이면 그 구간을 사슬에 잇는다. 측위 실패는 끊지 않는다.
3. **사슬은 끝점·걸음 합·꺾은선 길이만 기억한다:** 점 목록을 두지 않아 오래 걸어도 메모리가 늘지 않는다. 표본을 냈든 버렸든 그 측위에서 다음 사슬을 시작한다.
4. **`params`·`summary.json`:** 학습을 켰을 때만 `params`에 `stride_learn`·`stride_q`를, `summary.json`에 `policy_stats`를 더한다. 그래서 기존 시험(`params` 비교)과 기존 결과 파일이 그대로다.
5. **`stride_q`만 주면 오류:** 학습을 끈 채 분위수만 주는 설정은 효과가 없어 오타로 보고 멈춘다.
6. **pilot 규칙의 자리:** `analysis.stride.choose_quantile`이 `use == pilot` 행만 본다. 고른 판은 `stride_choice.json`에 남고, 설정을 바꾸는 일은 컨트롤러가 한다(Task 5).
7. **예산 맞춤 쌍 조건:** 이웃한 두 단발 측위가 모두 `walking`, 뒤 측위의 `steps_since_prev` ≥ 20, 120초 안, 두 오차 ≤ 20m. 거리는 `analysis.geo.distance_m`(좌표는 계산에만 쓴다).

## Global Constraints

- 작업 브랜치는 `energy`(이미 체크아웃됨)다. 브랜치를 바꾸거나 새로 만들지 않는다. `energy`에는 이 계획과 상관없는 커밋 `f844fd5`(research/sessions.yaml 등록)가 있다 — 그대로 둔다.
- `cpusleep`에는 `energy`를 만든 뒤의 커밋이 있다(재생기 격자 수정 `90f14de` 등 — `replay_engine.dart`·`replay_engine_test.dart`를 고쳤다). 합칠지는 컨트롤러가 정한다. 이 계획의 찾을 글은 두 판 모두에 맞게 골랐다. 구현자는 브랜치를 합치지 않는다.
- 이 PC에서 Bash 도구는 쓰지 않는다(고장). 명령은 PowerShell로 한다. 저장소 루트는 `C:\Users\조영진\OneDrive\Desktop\travel-footsteps`다.
- 시험 명령:
  - footstep_core(`packages/footstep_core/`에서): `dart test`, `dart analyze`(`flutter analyze`는 이 PC에서 죽는다)
  - research(`research/`에서): `.\.venv\Scripts\python.exe -m pytest`(`pytest.ini`가 `-q`를 붙인다)
- 새 pub 의존성·Python 패키지를 더하지 않는다.
- 커밋 메시지는 한국어, 저장소 관례의 머리말(`feat(footstep_core): …`, `research: …`, `docs: …`). `Co-Authored-By`·`Claude-Session` 같은 AI 트레일러를 절대 넣지 않는다. 커밋한 뒤 `git log -1 --format=%B`로 확인한다.
- `git add`는 파일을 하나씩 지정한다(`git add -A`·`git add .` 금지). 커밋하지 않는 것: `docs/presentation/`, `research/data/`, `research/results/`, `research/.venv/`, 비밀 파일.
- 실제 좌표·위치 기록을 출력하거나 커밋하지 않는다. 시험은 합성 좌표만 쓴다.
- 새 옵션을 주지 않으면 기존 동작·결과 파일이 바뀌지 않아야 한다. 기존 시험은 이 계획이 명시한 것 말고는 고치지 않고 통과해야 한다.
- 앱(`app/`)·폰 실행기(`PolicyRunner`·`RunSummary`)는 고치지 않는다. 11/23~27 폰 D 회차는 고정 보폭이다.
- 코드 주석은 한국어로 '왜'를 적는다(기존 코드와 같은 문체). 식별자는 영어. 패키지 로직의 시각은 모두 `int` UTC epoch 밀리초다.
- 작업 폴더의 파일은 줄 끝이 CRLF다(git autocrlf). 줄 끝을 바꾸지 않는다 — 기존 파일은 Edit 도구로 '찾을 글 → 바꿀 글'을 그대로 고친다.
- 한 번에 한 구현자만 작업 폴더를 고친다.

---

## 파일 구조

```
packages/footstep_core/
  lib/src/policies/stride_learner.dart      새 파일: StrideLearner (Task 1)
  lib/footstep_core.dart                    export (Task 1)
  lib/src/policies/collection_policy.dart   ReportsStats (Task 2)
  lib/src/policies/step_budget_policy.dart  strideLearn·strideQuantile, _segmentWalking, 보행 예산의 _walkStrideM, stats (Task 2)
  lib/src/policies/policy_registry.dart     stride_learn·stride_q (Task 2)
  lib/src/replay/replay_result.dart         ReplaySummary.policyStats → summary.json policy_stats (Task 3)
  lib/src/replay/replay_engine.dart         _policyStats (Task 3)
  test/policies/stride_learner_test.dart (Task 1), test/policies/step_budget_policy_test.dart, test/registry_test.dart (Task 2)
  test/replay/replay_engine_test.dart, test/cli/replay_cli_test.dart (Task 3)
research/
  analysis/stride.py                        새 파일: budget_calibration, stride_row, choose_quantile (Task 4)
  analysis/config.py  analysis/run.py  experiments.yaml (Task 4)
  tests/test_stride.py  tests/test_config.py  tests/test_run.py (Task 4)
docs/
  research/replay-guide.md (Task 3), research/analysis-guide.md (Task 4)
  superpowers/specs/2026-11-07-footstep-research-implementation-design.md 5-3 (Task 3)
```

---

### Task 1: footstep_core — 보폭 추정기(`StrideLearner`)

**Files:**
- Create: `packages/footstep_core/lib/src/policies/stride_learner.dart`
- Modify: `packages/footstep_core/lib/footstep_core.dart`
- Test: `packages/footstep_core/test/policies/stride_learner_test.dart`

**Interfaces:**
- Consumes: `Fix`(`lib/src/model/fix.dart`), `haversineMeters`(`lib/src/geo.dart`).
- Produces:
  - `StrideLearner({double initialM = 0.75, double quantile = 0.75})` — `quantile`이 (0, 1] 밖이면 `ArgumentError`.
  - `double get strideM` — 표본이 `minSamples`(3)개 미만이면 `initialM`, 아니면 최근 `window`(15)개 표본의 `quantile` 분위수(선형 보간)를 [`minM` 0.5, `maxM` 1.2]로 묶은 값.
  - `int get samples` — 받은 표본 수(창 밖으로 밀려난 것 포함).
  - `void onFix(Fix fix, {required int steps, required bool walkingOnly})`, `void reset()`.
  - 상수: `maxAccuracyM` 20, `minSteps` 60, `minBaselineM` 50, `accuracyFactor` 3, `minStraightness` 0.95, `maxSpeedMps` 2.5, `sampleMinM` 0.4, `sampleMaxM` 1.4, `minM` 0.5, `maxM` 1.2, `window` 15, `minSamples` 3.

규칙(설계 3장): 사슬은 보행만 이어진 좋은 측위(오차 ≤ 20m)들이다. `walkingOnly`가 거짓이거나 사슬이 없으면 이 측위에서 다시 시작한다(오차가 크면 사슬 없음). 오차가 큰 측위는 끝점이 되지 못하고 걸음만 다음 좋은 측위로 이어 모은다. 걸음 ≥ 60이고 처음~끝 직선거리 ≥ max(50m, 3 × 두 끝 오차 합)이 되면, 직선거리 ÷ 꺾은선 ≥ 0.95·직선거리 ÷ 시간 ≤ 2.5m/s·표본 0.4~1.4m일 때 표본(직선거리 ÷ 걸음)을 받는다. 표본을 냈든 버렸든 그 측위에서 다음 사슬을 시작한다.

- [ ] **Step 1: 실패하는 시험 작성**

`packages/footstep_core/test/policies/stride_learner_test.dart`를 만든다:

```dart
import 'dart:math' as math;

import 'package:footstep_core/footstep_core.dart';
import 'package:test/test.dart';

/// 위도 1°의 길이(m). haversine은 같은 경도에서 남북 거리를 이 값 × 위도 차로 낸다.
const mPerDeg = 6371008.8 * math.pi / 180;

/// 기준점(북위 37.5°)에서 북쪽 [northM]m, 동쪽 [eastM]m(작은 거리라 경도 보정은 cos 37.5°로 충분하다).
Fix at(int tMs, double northM, {double eastM = 0, double accuracyM = 5}) => Fix(
      tMs: tMs,
      lat: 37.5 + northM / mPerDeg,
      lng: 127.0 + eastM / (mPerDeg * math.cos(37.5 * math.pi / 180)),
      accuracyM: accuracyM,
    );

/// 북쪽으로 곧게 걷는 사슬: [legs]개 구간마다 [legM]m·[steps]걸음·[seconds]초.
void walkStraight(StrideLearner l, {required int from, required double startM, int legs = 1, double legM = 60,
    int steps = 80, int seconds = 45}) {
  for (var k = 1; k <= legs; k++) {
    l.onFix(at(from + k * seconds * 1000, startM + k * legM), steps: steps, walkingOnly: true);
  }
}

void main() {
  test('표본이 셋 모이기 전에는 초기값을 쓰고, 곧은 사슬마다 직선거리 ÷ 걸음 수를 표본으로 받는다', () {
    final l = StrideLearner(initialM: 0.75);
    l.onFix(at(0, 0), steps: 0, walkingOnly: false); // 사슬 시작
    walkStraight(l, from: 0, startM: 0); // 60m ÷ 80걸음 = 0.75
    expect((l.samples, l.strideM), (1, 0.75));
    walkStraight(l, from: 45000, startM: 60, legM: 56); // 0.70
    walkStraight(l, from: 90000, startM: 116, legM: 64); // 0.80
    expect(l.samples, 3);
    // 0.70·0.75·0.80의 75% 분위수(선형 보간): 0.75 + 0.5 × 0.05
    expect(l.strideM, closeTo(0.775, 1e-9));
    final median = StrideLearner(quantile: 0.5);
    median.onFix(at(0, 0), steps: 0, walkingOnly: false);
    median.onFix(at(45000, 56), steps: 80, walkingOnly: true);
    median.onFix(at(90000, 116), steps: 80, walkingOnly: true);
    median.onFix(at(135000, 180), steps: 80, walkingOnly: true);
    expect(median.strideM, closeTo(0.75, 1e-9));
  });

  test('짧은 구간은 사슬로 이어 걸음 60개·직선 50m를 넘을 때 표본 하나를 낸다', () {
    final l = StrideLearner();
    l.onFix(at(0, 0), steps: 0, walkingOnly: false);
    for (var k = 1; k <= 3; k++) {
      l.onFix(at(k * 15000, k * 20.0), steps: 28, walkingOnly: true); // 20m·28걸음씩
    }
    expect(l.samples, 1); // 세 번째에 60m·84걸음이 되어 표본 하나(0.714)
    expect(l.strideM, 0.75); // 아직 초기값
  });

  test('사슬 안에서 꺾였으면(직선거리 ÷ 꺾은선 < 0.95) 표본을 버린다 — 직선거리는 걸은 길이보다 짧다', () {
    final l = StrideLearner();
    l.onFix(at(0, 0), steps: 0, walkingOnly: false);
    l.onFix(at(30000, 40), steps: 55, walkingOnly: true);
    l.onFix(at(60000, 40, eastM: 40), steps: 55, walkingOnly: true); // 직선 56.6m ÷ 꺾은선 80m = 0.71
    expect(l.samples, 0);
  });

  test('보행만 이어지지 않은 구간과 빠른 이동·그럴듯하지 않은 보폭은 표본이 되지 않는다', () {
    final l = StrideLearner();
    l.onFix(at(0, 0), steps: 0, walkingOnly: false);
    l.onFix(at(45000, 60), steps: 80, walkingOnly: false); // 사이에 멈춤·탈것: 이 측위에서 다시 시작
    expect(l.samples, 0);
    l.onFix(at(55000, 160), steps: 80, walkingOnly: true); // 100m를 10초(10m/s): 걷기가 아니다
    expect(l.samples, 0);
    l.onFix(at(155000, 260), steps: 60, walkingOnly: true); // 100m ÷ 60걸음 = 1.67m: 범위 밖
    expect(l.samples, 0);
  });

  test('오차가 큰 측위는 끝점이 되지 못하고 걸음은 다음 좋은 측위로 이어 모은다', () {
    final l = StrideLearner();
    l.onFix(at(0, 0), steps: 0, walkingOnly: false);
    l.onFix(at(30000, 30, accuracyM: 35), steps: 40, walkingOnly: true);
    l.onFix(at(60000, 60), steps: 40, walkingOnly: true); // 60m ÷ 80걸음
    expect(l.samples, 1);
    // 두 끝 오차가 크면 직선거리도 더 길어야 한다: 3 × (18 + 18) = 108m > 60m
    final noisy = StrideLearner()
      ..onFix(at(0, 0, accuracyM: 18), steps: 0, walkingOnly: false)
      ..onFix(at(45000, 60, accuracyM: 18), steps: 80, walkingOnly: true);
    expect(noisy.samples, 0);
  });

  test('추정은 0.5~1.2m로 묶고, 최근 15개 표본만 본다', () {
    final short = StrideLearner(quantile: 1);
    short.onFix(at(0, 0), steps: 0, walkingOnly: false);
    for (var k = 1; k <= 3; k++) {
      short.onFix(at(k * 60000, k * 60.0), steps: 140, walkingOnly: true); // 0.43m
    }
    expect(short.strideM, StrideLearner.minM);
    final l = StrideLearner(quantile: 1);
    l.onFix(at(0, 0), steps: 0, walkingOnly: false);
    var north = 0.0;
    for (var k = 1; k <= 20; k++) {
      final legM = k <= 5 ? 72.0 : 60.0; // 처음 5개는 0.9m, 뒤 15개는 0.75m
      north += legM;
      l.onFix(at(k * 50000, north), steps: 80, walkingOnly: true);
    }
    expect(l.samples, 20);
    expect(l.strideM, closeTo(0.75, 1e-9)); // 0.9m 표본은 창 밖으로 밀려났다
  });

  test('reset은 표본과 사슬을 지우고, 분위수는 (0, 1]만 받는다', () {
    final l = StrideLearner();
    l.onFix(at(0, 0), steps: 0, walkingOnly: false);
    walkStraight(l, from: 0, startM: 0);
    l.reset();
    expect((l.samples, l.strideM), (0, 0.75));
    l.onFix(at(100000, 200), steps: 80, walkingOnly: true); // 사슬이 없어 여기서 시작
    expect(l.samples, 0);
    expect(() => StrideLearner(quantile: 0), throwsArgumentError);
    expect(() => StrideLearner(quantile: 1.5), throwsArgumentError);
  });
}
```

- [ ] **Step 2: 실패 확인**

Run (`packages/footstep_core/`에서): `dart test test/policies/stride_learner_test.dart`
Expected: FAIL — 컴파일 오류 `Method not found: 'StrideLearner'`(또는 `The function 'StrideLearner' isn't defined`).

- [ ] **Step 3: 구현**

`packages/footstep_core/lib/src/policies/stride_learner.dart`:

```dart
import 'dart:math' as math;

import '../geo.dart';
import '../model/fix.dart';

/// 걸음 하나당 거리(보폭)를 정책이 스스로 잰 측위로 배운다(2026-11-21 개인 보폭 학습 설계).
///
/// 보행만 이어진 좋은 측위들의 사슬에서 '처음~끝 직선거리 ÷ 그사이 걸음 수'를 표본으로 삼는다. 직선거리는 실제로 걸은
/// 길이보다 짧아(굽은 길) 그대로 쓰면 보폭이 작게 나오고, 작은 보폭은 예산 E를 늦게 넘겨 측위가 줄고 오차가 커진다.
/// 그래서 (1) 사슬이 거의 곧을 때(처음~끝 직선거리 ÷ 측위 사이 꺾은선 길이 ≥ [minStraightness])만, (2) 측위 오차가
/// 거리의 1/3을 넘지 않게 충분히 멀 때(≥ [minBaselineM], ≥ [accuracyFactor] × 두 끝 오차 합)만 표본을 받고, (3) 최근
/// 표본들의 위쪽 분위수([quantile], 기본 0.75)를 쓴다. 표본이 [minSamples]개 모이기 전에는 초기값(고정 보폭)을 쓰고,
/// 추정은 [minM]~[maxM]으로 묶는다.
///
/// 배우는 것은 '감지기가 센 걸음 하나당 거리'다. 감지기가 걸음을 덜 세면(휴대 위치에 따라) 그만큼 큰 값을 배워, 예산에
/// 필요한 환산(센 걸음 → 움직인 거리)을 함께 바로잡는다.
class StrideLearner {
  StrideLearner({this.initialM = 0.75, this.quantile = 0.75}) {
    if (!(quantile > 0 && quantile <= 1)) {
      throw ArgumentError('quantile은 0보다 크고 1 이하여야 합니다: $quantile');
    }
  }

  /// 표본이 모이기 전에 쓰는 보폭(정책의 고정 보폭).
  final double initialM;

  /// 최근 표본에서 고르는 분위수. 1이면 가장 큰 표본이다.
  final double quantile;

  /// 이보다 오차가 큰 측위는 사슬의 끝점이 되지 못한다(정답 경로·경로 오차가 쓰는 기준과 같다).
  static const maxAccuracyM = 20.0;

  /// 표본 하나에 필요한 걸음 수(약 45m).
  static const minSteps = 60;

  /// 사슬 처음~끝 직선거리의 하한.
  static const minBaselineM = 50.0;

  /// 직선거리 ≥ 이 배수 × 두 끝 오차 합. 측위 오차가 거리의 1/3을 넘지 않게 한다.
  static const accuracyFactor = 3.0;

  /// 처음~끝 직선거리 ÷ 측위 사이 꺾은선 길이의 하한. 사슬 안에서 꺾였으면(교차로에서 돌기) 표본을 버린다.
  static const minStraightness = 0.95;

  /// 처음~끝 직선거리 ÷ 시간이 이보다 빠르면(시속 9km) 걷기가 아니다(감지기가 탈것에서 걸음을 센 경우 등).
  static const maxSpeedMps = 2.5;

  /// 표본 하나가 이 범위 밖이면 버린다(측위 튐·걸음 누락이 크게 섞인 경우).
  static const sampleMinM = 0.4;
  static const sampleMaxM = 1.4;

  /// 추정값의 범위.
  static const minM = 0.5;
  static const maxM = 1.2;

  /// 분위수를 고르는 최근 표본 수. 휴대 위치가 바뀌면(손 → 주머니) 그만큼 뒤에 따라간다.
  static const window = 15;

  /// 이만큼 모이기 전에는 [initialM]을 쓴다.
  static const minSamples = 3;

  final _samples = <double>[];
  int _accepted = 0;

  /// 지금 사슬의 처음·마지막 좋은 측위, 그사이 걸음 수와 측위 사이 꺾은선 길이. 처음이 null이면 사슬이 없다.
  Fix? _start;
  Fix? _last;
  int _steps = 0;
  double _pathM = 0;

  /// 마지막 좋은 측위 뒤 걸음. 오차가 큰 측위는 끝점이 되지 못해 그 걸음을 다음 좋은 측위까지 이어 모은다.
  int _pending = 0;

  /// 받은 표본 수(창 밖으로 밀려난 것 포함).
  int get samples => _accepted;

  /// 지금 쓸 보폭(m).
  double get strideM {
    if (_samples.length < minSamples) return initialM;
    final sorted = [..._samples]..sort();
    final pos = quantile * (sorted.length - 1);
    final lo = pos.floor();
    final hi = pos.ceil();
    final value = sorted[lo] + (sorted[hi] - sorted[lo]) * (pos - lo);
    return value.clamp(minM, maxM).toDouble();
  }

  void reset() {
    _samples.clear();
    _accepted = 0;
    _start = null;
    _last = null;
    _steps = 0;
    _pathM = 0;
    _pending = 0;
  }

  /// 측위 하나를 받는다. [steps]는 앞 측위(실패는 빼고) 뒤 걸음 수, [walkingOnly]는 그사이 줄곧 보행이었는지다.
  void onFix(Fix fix, {required int steps, required bool walkingOnly}) {
    final start = _start;
    final last = _last;
    if (!walkingOnly || start == null || last == null) {
      _restart(fix);
      return;
    }
    _pending += steps;
    if (fix.accuracyM > maxAccuracyM) return;
    _pathM += haversineMeters(last.lat, last.lng, fix.lat, fix.lng);
    _steps += _pending;
    _pending = 0;
    _last = fix;
    final baselineM = haversineMeters(start.lat, start.lng, fix.lat, fix.lng);
    if (_steps < minSteps ||
        baselineM < math.max(minBaselineM, accuracyFactor * (start.accuracyM + fix.accuracyM))) {
      return; // 아직 짧다: 사슬을 늘린다
    }
    final seconds = (fix.tMs - start.tMs) / 1000;
    final sample = baselineM / _steps;
    if (_pathM > 0 &&
        baselineM / _pathM >= minStraightness &&
        seconds > 0 &&
        baselineM / seconds <= maxSpeedMps &&
        sample >= sampleMinM &&
        sample <= sampleMaxM) {
      _samples.add(sample);
      if (_samples.length > window) _samples.removeAt(0);
      _accepted++;
    }
    _restart(fix); // 표본을 냈든 버렸든 다음 사슬은 이 측위에서 시작한다(표본끼리 겹치지 않게)
  }

  void _restart(Fix fix) {
    final good = fix.accuracyM <= maxAccuracyM;
    _start = good ? fix : null;
    _last = good ? fix : null;
    _steps = 0;
    _pathM = 0;
    _pending = 0;
  }
}
```

`packages/footstep_core/lib/footstep_core.dart`:

찾을 글:

```dart
export 'src/policies/step_trigger_policy.dart';
```

바꿀 글:

```dart
export 'src/policies/step_trigger_policy.dart';
export 'src/policies/stride_learner.dart';
```

- [ ] **Step 4: 통과 확인**

Run: `dart test test/policies/stride_learner_test.dart`
Expected: PASS (7 tests).
Run: `dart test` 그리고 `dart analyze`
Expected: 268 tests passed, `No issues found!`

- [ ] **Step 5: 커밋**

```powershell
git add packages/footstep_core/lib/src/policies/stride_learner.dart
git add packages/footstep_core/lib/footstep_core.dart
git add packages/footstep_core/test/policies/stride_learner_test.dart
git commit -m "feat(footstep_core): 보폭 추정기 StrideLearner — 보행만 이어진 곧은 측위 사슬(오차 20m 이하, 60걸음·50m 이상, 직선/꺾은선 0.95 이상, 2.5m/s 이하)의 직선거리 ÷ 걸음을 표본으로, 최근 15개의 위쪽 분위수(기본 0.75)를 쓴다. 표본 3개 전에는 처음 값"
git log -1 --format=%B
```

---

### Task 2: footstep_core — `step_budget`에 보폭 학습 옵션

**Files:**
- Modify: `packages/footstep_core/lib/src/policies/collection_policy.dart`, `packages/footstep_core/lib/src/policies/step_budget_policy.dart`, `packages/footstep_core/lib/src/policies/policy_registry.dart`
- Test: `packages/footstep_core/test/policies/step_budget_policy_test.dart`, `packages/footstep_core/test/registry_test.dart`

**Interfaces:**
- Consumes: Task 1의 `StrideLearner`.
- Produces:
  - `abstract interface class ReportsStats { Map<String, Object> get stats; }`(`collection_policy.dart`).
  - `StepBudgetPolicy({..., bool strideLearn = false, double strideQuantile = 0.75})` — `implements CollectionPolicy, ReportsState, ReportsStats`. `stats`는 학습을 끄면 `const {}`, 켜면 `{'stride_learned_m': double, 'stride_samples': int}`. `params`는 학습을 켰을 때만 `'stride_learn': true, 'stride_q': strideQuantile`를 더한다.
  - `createPolicy('step_budget', {'stride_learn': 'true', 'stride_q': '0.9'})` — `stride_q`만 주거나 (0, 1] 밖이면 `ArgumentError`.

바뀌는 것은 보행 예산 `오차 + 걸음 수 × 보폭 > E`의 보폭 하나다(학습을 켜면 `StrideLearner.strideM`). 걸음으로 설명되지 않는 이동(탈것) 판정은 `strideM` 그대로다. 측위마다 상태가 바뀌기 전에 학습기에 (그 측위, 앞 측위 뒤 걸음 수, 줄곧 보행이었는가)를 알린다.

- [ ] **Step 1: 실패하는 시험 작성**

(a) `packages/footstep_core/test/policies/step_budget_policy_test.dart` 맨 위 import:

찾을 글:

```dart
import 'package:footstep_core/footstep_core.dart';
import 'package:test/test.dart';
```

바꿀 글:

```dart
import 'dart:math' as math;

import 'package:footstep_core/footstep_core.dart';
import 'package:test/test.dart';
```

(b) 같은 파일 끝(`main()`을 닫는 `}` 앞)에 묶음을 더한다:

찾을 글:

```dart
      expect(p.onEvent(ok(s1), at(111000, s1)), [const WakeAt(tMs: 141000, tag: 'check#5')]);
    });
  });
}
```

바꿀 글:

```dart
      expect(p.onEvent(ok(s1), at(111000, s1)), [const WakeAt(tMs: 141000, tag: 'check#5')]);
    });
  });

  group('보폭 학습(stride_learn)', () {
    /// 위도 1°의 길이(m). 같은 경도에서 haversine 거리는 이 값 × 위도 차다.
    const mPerDeg = 6371008.8 * math.pi / 180;

    /// 북쪽으로 [legM]m씩 [steps]걸음마다 예산 측위를 받는 보행 구간 [legs]개(구간마다 61초). [stillInside]면 구간
    /// 중간에 감지기 정지가 한 번 끼어 그 구간은 '줄곧 보행'이 아니다. 마지막 측위를 돌려준다.
    Fix walkLegs(StepBudgetPolicy p, Fix from, int legs, {double legM = 48, int steps = 80, bool stillInside = false}) {
      var last = from;
      for (var k = 0; k < legs; k++) {
        final t = last.tMs + 60000;
        if (stillInside) {
          p.onEvent(step(t - 30000, StepState.still), at(t - 30000, last));
          p.onEvent(step(t - 20000, StepState.walking), at(t - 20000, last));
        }
        expect(p.onEvent(step(t, StepState.walking, steps), at(t, last)), [const RequestFix()]);
        final f = fixAt(t + 1000, dLat: (last.lat - 37.5) + legM / mPerDeg);
        p.onEvent(ok(f), at(t + 1000, f));
        last = f;
      }
      return last;
    }

    test('끄면 파라미터·통계가 이전과 같고, 켜면 stride_learn·stride_q를 남긴다', () {
      expect(StepBudgetPolicy().stats, isEmpty);
      final p = StepBudgetPolicy(strideLearn: true, strideQuantile: 0.9);
      expect(p.params['stride_learn'], true);
      expect(p.params['stride_q'], 0.9);
      expect(p.stats, {'stride_learned_m': 0.75, 'stride_samples': 0});
    });

    test('줄곧 걸은 곧은 구간에서 보폭을 배워 보행 예산에 쓴다(0.6m면 76걸음째에 잰다)', () {
      final (p, f0) = started(StepBudgetPolicy(firstCheckMs: fiveMin, strideLearn: true));
      p.onEvent(step(2000, StepState.walking), at(2000, f0));
      // 첫 구간은 시작 측위(상태 모름)부터라 표본이 아니고, 그 뒤 두 구간(96m·160걸음)마다 0.6m 표본 하나
      final last = walkLegs(p, f0, 7);
      expect(p.stats['stride_samples'], 3);
      expect(p.stats['stride_learned_m'] as double, closeTo(0.6, 1e-9));
      final t = last.tMs + 60000;
      // 5 + 74 × 0.6 = 49.4 ≤ 50 — 고정 0.75m였다면 61걸음에 쟀다
      expect(p.onEvent(step(t, StepState.walking, 74), at(t, last)), isEmpty);
      expect(p.onEvent(step(t + 1000, StepState.walking, 76), at(t + 1000, last)), [const RequestFix()]);
    });

    test('구간 중간에 멈췄으면 표본으로 쓰지 않아 고정 보폭 그대로다', () {
      final (p, f0) = started(StepBudgetPolicy(firstCheckMs: fiveMin, strideLearn: true));
      p.onEvent(step(2000, StepState.walking), at(2000, f0));
      final last = walkLegs(p, f0, 7, stillInside: true);
      expect(p.stats['stride_samples'], 0);
      final t = last.tMs + 60000;
      expect(p.onEvent(step(t, StepState.walking, 61), at(t, last)), [const RequestFix()]); // 5 + 61 × 0.75 > 50
    });

    test('다시 시작하면 배운 보폭을 지운다', () {
      final (p, f0) = started(StepBudgetPolicy(firstCheckMs: fiveMin, strideLearn: true));
      p.onEvent(step(2000, StepState.walking), at(2000, f0));
      walkLegs(p, f0, 7);
      p.onStart(at(900000));
      expect(p.stats, {'stride_learned_m': 0.75, 'stride_samples': 0});
    });
  });
}
```

(c) `packages/footstep_core/test/registry_test.dart` 끝에 시험을 더한다:

찾을 글:

```dart
    expect(() => createDetector('brajdic', {'std_th': 'NaN'}), throwsArgumentError);
  });
}
```

바꿀 글:

```dart
    expect(() => createDetector('brajdic', {'std_th': 'NaN'}), throwsArgumentError);
  });

  test('step_budget 보폭 학습: stride_learn과 함께만 stride_q(0 초과 1 이하)를 받는다(2026-11-21)', () {
    final learn = createPolicy('step_budget', {'stride_learn': 'true'}) as StepBudgetPolicy;
    expect((learn.strideLearn, learn.strideQuantile), (true, 0.75));
    expect(learn.params['stride_q'], 0.75);
    final q9 = createPolicy('step_budget', {'stride_learn': 'true', 'stride_q': '0.9'}) as StepBudgetPolicy;
    expect(q9.strideQuantile, 0.9);
    expect(createPolicy('step_budget').params.containsKey('stride_learn'), isFalse);
    expect(() => createPolicy('step_budget', {'stride_q': '0.9'}), throwsArgumentError);
    expect(() => createPolicy('step_budget', {'stride_learn': 'true', 'stride_q': '1.5'}), throwsArgumentError);
    expect(() => createPolicy('step_budget', {'stride_learn': 'true', 'stride_q': '0'}), throwsArgumentError);
  });
}
```

- [ ] **Step 2: 실패 확인**

Run: `dart test test/policies/step_budget_policy_test.dart test/registry_test.dart`
Expected: FAIL — 컴파일 오류 `No named parameter with the name 'strideLearn'`.

- [ ] **Step 3: `ReportsStats` 인터페이스**

`packages/footstep_core/lib/src/policies/collection_policy.dart`:

찾을 글:

```dart
abstract interface class ReportsState {
  String get stateLabel;
}
```

바꿀 글:

```dart
abstract interface class ReportsState {
  String get stateLabel;
}

/// 재생이 끝난 뒤 summary.json의 policy_stats로 남길 정책 안의 값(예: 배운 보폭, 2026-11-21 보폭 학습 설계).
/// 비어 있으면 남기지 않아, 이 값을 내지 않는 설정의 결과 파일은 이전과 같다.
abstract interface class ReportsStats {
  Map<String, Object> get stats;
}
```

- [ ] **Step 4: `StepBudgetPolicy` 고치기**

`packages/footstep_core/lib/src/policies/step_budget_policy.dart`에서 아홉 군데를 고친다.

(a) import:

찾을 글:

```dart
import '../model/fix.dart';
import 'collection_policy.dart';
```

바꿀 글:

```dart
import '../model/fix.dart';
import 'collection_policy.dart';
import 'stride_learner.dart';
```

(b) 클래스 머리·생성자·필드:

찾을 글:

```dart
/// - 배터리가 20% 미만이면 E를 2배로 키운다.
class StepBudgetPolicy implements CollectionPolicy, ReportsState {
  StepBudgetPolicy({
    this.errorBudgetM = 50,
    this.strideM = 0.75,
    this.useSteps = true,
    this.suppressStill = true,
    this.vehicleProbe = true,
    this.firstCheckMs = 60000,
  });

  /// 오차 예산 E(m).
  final double errorBudgetM;

  /// 보폭(m). 걸음 수를 움직인 거리로 바꾼다.
  final double strideM;
```

바꿀 글:

```dart
/// - 배터리가 20% 미만이면 E를 2배로 키운다.
/// - 보폭 학습([strideLearn], 2026-11-21 설계): 켜면 보행 예산의 보폭을 [StrideLearner]가 측위로 배운 값으로 쓴다.
class StepBudgetPolicy implements CollectionPolicy, ReportsState, ReportsStats {
  StepBudgetPolicy({
    this.errorBudgetM = 50,
    this.strideM = 0.75,
    this.useSteps = true,
    this.suppressStill = true,
    this.vehicleProbe = true,
    this.firstCheckMs = 60000,
    this.strideLearn = false,
    this.strideQuantile = 0.75,
  }) : _learner = strideLearn ? StrideLearner(initialM: strideM, quantile: strideQuantile) : null;

  /// 오차 예산 E(m).
  final double errorBudgetM;

  /// 보폭(m). 걸음 수를 움직인 거리로 바꾼다. 보폭 학습을 켜면 학습 전 초기값이고, 걸음으로 설명되지 않는 이동(탈것)
  /// 판정은 학습과 상관없이 이 값을 쓴다.
  final double strideM;

  /// 보폭 학습 스위치(2026-11-21 설계). 켜면 보행 예산('오차 + 걸음 수 × 보폭 > E')의 보폭만 배운 값으로 바꾼다.
  /// 탈것 판정은 고정 보폭 그대로다 — 바뀌는 것을 예산 규칙 하나로 묶어 효과를 가려 보려는 것이다.
  final bool strideLearn;

  /// 보폭 학습이 최근 표본에서 고르는 분위수([StrideLearner.quantile]).
  final double strideQuantile;

  final StrideLearner? _learner;
```

(c) '줄곧 보행' 표시:

찾을 글:

```dart
  /// 걸음 감지기가 마지막으로 알린 '마지막 측위 이후 걸음 수'. 측위마다 [_stepsSinceRef]에 더하고 0으로 되돌린다.
  int _stepsSinceFix = 0;
```

바꿀 글:

```dart
  /// 걸음 감지기가 마지막으로 알린 '마지막 측위 이후 걸음 수'. 측위마다 [_stepsSinceRef]에 더하고 0으로 되돌린다.
  int _stepsSinceFix = 0;

  /// 마지막 측위 뒤로 줄곧 보행이었는가(보폭 학습 표본의 조건). 측위 때 보행이면 켜고, 보행이 아닌 상태가 한 번이라도
  /// 오면 끈다.
  bool _segmentWalking = false;
```

(d) `params`·`stats`·보행 예산 보폭:

찾을 글:

```dart
    'first_check_s': firstCheckMs ~/ 1000,
  };

  @override
  String get stateLabel => _mode.name;

  double get _budget => errorBudgetM * (_lowBattery ? 2 : 1);
```

바꿀 글:

```dart
    'first_check_s': firstCheckMs ~/ 1000,
    // 보폭 학습을 켰을 때만 남긴다 — 끈 결과 파일(summary.json)은 이전과 같다.
    if (strideLearn) ...{'stride_learn': true, 'stride_q': strideQuantile},
  };

  @override
  String get stateLabel => _mode.name;

  /// 보폭 학습을 켰을 때 재생 summary.json의 policy_stats: 끝날 때의 학습 보폭과 받은 표본 수.
  @override
  Map<String, Object> get stats {
    final learner = _learner;
    if (learner == null) return const {};
    return {'stride_learned_m': learner.strideM, 'stride_samples': learner.samples};
  }

  double get _budget => errorBudgetM * (_lowBattery ? 2 : 1);

  /// 보행 예산에 쓰는 보폭: 학습을 켜면 배운 값, 아니면 고정 보폭.
  double get _walkStrideM => _learner?.strideM ?? strideM;
```

(e) `onStart`에서 지운다:

찾을 글:

```dart
    _stepsSinceFix = 0;
    _armedTag = null;
    return _request(_Purpose.start, ctx.nowMs);
```

바꿀 글:

```dart
    _stepsSinceFix = 0;
    _segmentWalking = false;
    _learner?.reset();
    _armedTag = null;
    return _request(_Purpose.start, ctx.nowMs);
```

(f) `_onStep`에서 보행이 아닌 상태가 오면 끈다:

찾을 글:

```dart
      _stillSinceMs = state == StepState.still ? nowMs : null;
    }
    final next = switch (state) {
```

바꿀 글:

```dart
      _stillSinceMs = state == StepState.still ? nowMs : null;
    }
    if (state != StepState.walking) _segmentWalking = false;
    final next = switch (state) {
```

(g) 보행 예산은 학습 보폭을 쓴다:

찾을 글:

```dart
      if (!tooSoon && accuracy + stepsSinceLastFix * strideM > _budget) {
```

바꿀 글:

```dart
      if (!tooSoon && accuracy + stepsSinceLastFix * _walkStrideM > _budget) {
```

(h) 보행이 아닌 상태로 바뀌면 끈다:

찾을 글:

```dart
  void _setMode(_Mode mode) {
    _mode = mode;
    _armedTag = null;
    _purpose = _Purpose.budget;
  }
```

바꿀 글:

```dart
  void _setMode(_Mode mode) {
    _mode = mode;
    _armedTag = null;
    _purpose = _Purpose.budget;
    if (mode != _Mode.walking) _segmentWalking = false;
  }
```

(i) 측위마다 학습기에 알린다(상태가 바뀌기 전에):

찾을 글:

```dart
  List<PolicyAction> _onFix(Fix fix, PolicyContext ctx) {
    _awaiting = false;
    _failures = 0;
    _retryUntilMs = null;
    _retryTag = null;
```

바꿀 글:

```dart
  List<PolicyAction> _onFix(Fix fix, PolicyContext ctx) {
    _awaiting = false;
    _failures = 0;
    _retryUntilMs = null;
    _retryTag = null;
    // 보폭 학습: 앞 측위부터 이 측위까지 줄곧 보행이었는지와 그사이 걸음 수를, 아래에서 상태가 바뀌기 전에 알린다.
    _learner?.onFix(fix, steps: _stepsSinceFix, walkingOnly: _segmentWalking && _mode == _Mode.walking);
    _segmentWalking = _mode == _Mode.walking;
```

- [ ] **Step 5: 정책 목록(재생 파라미터)**

`packages/footstep_core/lib/src/policies/policy_registry.dart`:

찾을 글:

```dart
    case 'step_budget':
      reader.allowOnly(const {'e_m', 'stride_m', 'use_steps', 'suppress_still', 'vehicle_probe', 'first_check_s'});
      return StepBudgetPolicy(
        errorBudgetM: reader.positive('e_m', 50),
        strideM: reader.positive('stride_m', 0.75),
        useSteps: reader.flag('use_steps', true),
        suppressStill: reader.flag('suppress_still', true),
        vehicleProbe: reader.flag('vehicle_probe', true),
        firstCheckMs: (reader.positive('first_check_s', 60) * 1000).round(),
      );
```

바꿀 글:

```dart
    case 'step_budget':
      reader.allowOnly(const {
        'e_m', 'stride_m', 'use_steps', 'suppress_still', 'vehicle_probe', 'first_check_s', 'stride_learn', 'stride_q',
      });
      final strideLearn = reader.flag('stride_learn', false);
      // 학습을 끈 채 분위수만 주면 아무 효과가 없다 — 실험 설정 오타로 보고 멈춘다.
      if (!strideLearn && params.containsKey('stride_q')) {
        throw ArgumentError('stride_q는 stride_learn=true와 함께만 줄 수 있습니다');
      }
      final strideQ = reader.positive('stride_q', 0.75);
      if (strideQ > 1) throw ArgumentError('stride_q는 0보다 크고 1 이하여야 합니다: $strideQ');
      return StepBudgetPolicy(
        errorBudgetM: reader.positive('e_m', 50),
        strideM: reader.positive('stride_m', 0.75),
        useSteps: reader.flag('use_steps', true),
        suppressStill: reader.flag('suppress_still', true),
        vehicleProbe: reader.flag('vehicle_probe', true),
        firstCheckMs: (reader.positive('first_check_s', 60) * 1000).round(),
        strideLearn: strideLearn,
        strideQuantile: strideQ,
      );
```

- [ ] **Step 6: 통과 확인**

Run: `dart test test/policies/step_budget_policy_test.dart test/registry_test.dart`
Expected: PASS(기존 시험 그대로 + 새 시험 5개).
Run: `dart test` 그리고 `dart analyze`
Expected: 273 tests passed, `No issues found!`

- [ ] **Step 7: 커밋**

```powershell
git add packages/footstep_core/lib/src/policies/collection_policy.dart
git add packages/footstep_core/lib/src/policies/step_budget_policy.dart
git add packages/footstep_core/lib/src/policies/policy_registry.dart
git add packages/footstep_core/test/policies/step_budget_policy_test.dart
git add packages/footstep_core/test/registry_test.dart
git commit -m "feat(footstep_core): step_budget 보폭 학습 옵션(stride_learn·stride_q) — 켜면 보행 예산의 보폭만 측위로 배운 값으로 쓴다(탈것 판정은 고정 보폭). 측위마다 앞 측위 뒤 걸음 수와 줄곧 보행이었는지를 학습기에 알린다. 끄면 동작·params가 이전과 같다. 정책 안의 값을 알리는 ReportsStats"
git log -1 --format=%B
```

---

### Task 3: footstep_core — 재생 `summary.json`의 `policy_stats`

**Files:**
- Modify: `packages/footstep_core/lib/src/replay/replay_result.dart`, `packages/footstep_core/lib/src/replay/replay_engine.dart`
- Test: `packages/footstep_core/test/replay/replay_engine_test.dart`, `packages/footstep_core/test/cli/replay_cli_test.dart`
- Docs: `docs/research/replay-guide.md`, `docs/superpowers/specs/2026-11-07-footstep-research-implementation-design.md`

**Interfaces:**
- Consumes: Task 2의 `ReportsStats`, `StepBudgetPolicy.stats`.
- Produces:
  - `ReplaySummary({..., Map<String, Object> policyStats = const {}})` — `toJson()`은 `policyStats`가 비어 있지 않을 때만 `'policy_stats'` 키를 마지막에 낸다.
  - 재생 CLI `--param stride_learn=true`의 `summary.json`에 `policy_stats: {stride_learned_m, stride_samples}`. Task 4의 Python이 이 키를 읽는다.

- [ ] **Step 1: 실패하는 시험 작성**

(a) `packages/footstep_core/test/replay/replay_engine_test.dart`에서 `Fix gps(...)` 바로 위에 시험용 정책을 더한다:

찾을 글:

```dart
Fix gps(int tMs, {double lat = 37.5, double lng = 127.0}) =>
```

바꿀 글:

```dart
/// 끝날 때 안쪽 값(ReportsStats)을 알리는 시험용 정책.
class _WithStats extends _Scripted implements ReportsStats {
  @override
  Map<String, Object> get stats => const {'learned': 0.7};
}

Fix gps(int tMs, {double lat = 37.5, double lng = 127.0}) =>
```

(b) 같은 파일 `main()`의 첫 시험 앞에 더한다:

찾을 글:

```dart
void main() {
  test('RequestFix는 요청 시각 이후의 첫 GPS 행을 그 행의 시각에 돌려준다', () {
```

바꿀 글:

```dart
void main() {
  test('정책이 알린 안쪽 값(ReportsStats)은 summary.json의 policy_stats로 남고, 알리지 않으면 키가 없다', () {
    final data = session(fixes: everySecond(0, 5000));
    expect(replaySession(data, _WithStats(), OsStepDetector()).summary.toJson()['policy_stats'], {'learned': 0.7});
    expect(replaySession(data, _Scripted(), OsStepDetector()).summary.toJson().containsKey('policy_stats'), isFalse);
  });

  test('RequestFix는 요청 시각 이후의 첫 GPS 행을 그 행의 시각에 돌려준다', () {
```

(c) `packages/footstep_core/test/cli/replay_cli_test.dart` 끝에 더한다:

찾을 글:

```dart
    expect(err.toString(), contains('--os-grid-ms'));
  });
}
```

바꿀 글:

```dart
    expect(err.toString(), contains('--os-grid-ms'));
  });

  test('step_budget --param stride_learn=true면 summary.json에 policy_stats(배운 보폭·표본 수)가 있다', () async {
    final outDir = p.join(root.path, 'learn');
    final code = await runReplayCli([
      '--session', session.path, '--policy', 'step_budget', '--param', 'stride_learn=true', '--out', outDir,
    ], out: out, err: err);

    expect(code, 0, reason: err.toString());
    final summary =
        jsonDecode(File(p.join(outDir, 'summary.json')).readAsStringSync()) as Map<String, Object?>;
    expect((summary['policy_params'] as Map)['stride_learn'], true);
    expect(summary['policy_stats'], {'stride_learned_m': 0.75, 'stride_samples': 0}); // 걸음이 없는 세션
  });
}
```

- [ ] **Step 2: 실패 확인**

Run: `dart test test/replay/replay_engine_test.dart test/cli/replay_cli_test.dart`
Expected: FAIL — `policy_stats`가 없다(`Expected: {'learned': 0.7} Actual: <null>`).

- [ ] **Step 3: 구현**

`packages/footstep_core/lib/src/replay/replay_result.dart`에서 세 군데:

찾을 글:

```dart
    this.stayCount = 0,
    this.osGridMs,
  });
```

바꿀 글:

```dart
    this.stayCount = 0,
    this.osGridMs,
    this.policyStats = const {},
  });
```

찾을 글:

```dart
  final int? osGridMs;

  int get durationMs => endMs - startMs;
```

바꿀 글:

```dart
  final int? osGridMs;

  /// 정책이 끝날 때 알린 안쪽 값(ReportsStats, 예: 배운 보폭). 비어 있지 않을 때만 summary.json에 `policy_stats`로
  /// 남긴다 — 이 값을 내지 않는 설정의 결과 파일은 이전과 같다.
  final Map<String, Object> policyStats;

  int get durationMs => endMs - startMs;
```

찾을 글:

```dart
        'stays': stayCount,
      };
```

바꿀 글:

```dart
        'stays': stayCount,
        if (policyStats.isNotEmpty) 'policy_stats': policyStats,
      };
```

`packages/footstep_core/lib/src/replay/replay_engine.dart`:

찾을 글:

```dart
        stayParams: config.stays.params,
        stayCount: stays.length,
      ),
    );
  }
```

바꿀 글:

```dart
        stayParams: config.stays.params,
        stayCount: stays.length,
        policyStats: _policyStats(),
      ),
    );
  }

  /// 정책이 알리는 안쪽 값(ReportsStats). 알리지 않는 정책은 빈 값이라 summary.json이 이전과 같다.
  Map<String, Object> _policyStats() {
    if (policy case ReportsStats(:final stats)) return stats;
    return const {};
  }
```

- [ ] **Step 4: 통과 확인**

Run: `dart test test/replay/replay_engine_test.dart test/cli/replay_cli_test.dart`
Expected: PASS.
Run: `dart test` 그리고 `dart analyze`
Expected: 275 tests passed(cpusleep을 먼저 합쳤다면 276), `No issues found!`

- [ ] **Step 5: 문서**

`docs/research/replay-guide.md`의 정책 표 `step_budget` 줄 끝:

찾을 글:

```markdown
`first_check_s`(60) |
```

바꿀 글:

```markdown
`first_check_s`(60), `stride_learn`(false — 켜면 보행 예산의 보폭을 정책이 잰 측위로 배운다, 2026-11-21 설계)·`stride_q`(0.75, 학습할 때만) |
```

같은 파일 결과 파일 표의 `summary.json` 줄 끝:

찾을 글:

```markdown
머문 곳 설정(`stay_params`)과 개수(`stays`) |
```

바꿀 글:

```markdown
머문 곳 설정(`stay_params`)과 개수(`stays`). 보폭 학습판(`stride_learn=true`)은 `policy_stats`(`stride_learned_m`: 끝날 때의 학습 보폭, `stride_samples`: 받은 표본 수)도 남긴다 |
```

`docs/superpowers/specs/2026-11-07-footstep-research-implementation-design.md` 5-3 절제 실험 스위치 목록 끝:

찾을 글:

```markdown
- `vehicleProbe=false`: 탈것 확인 측위와 걸음으로 설명되지 않는 이동 판정 끄기(정지의 5분 확인은 그대로)
```

바꿀 글:

```markdown
- `vehicleProbe=false`: 탈것 확인 측위와 걸음으로 설명되지 않는 이동 판정 끄기(정지의 5분 확인은 그대로)

보폭 학습(2026-11-21, 재생 평가 전용 선택 옵션 `stride_learn=true`·`stride_q`): 보행 예산의 보폭을 정책이 이미 잰 측위의 곧은
보행 사슬로 배운다(`2026-11-21-stride-learning-design.md`). 끄면(기본) 위 규칙 그대로다.
```

- [ ] **Step 6: 커밋**

```powershell
git add packages/footstep_core/lib/src/replay/replay_result.dart
git add packages/footstep_core/lib/src/replay/replay_engine.dart
git add packages/footstep_core/test/replay/replay_engine_test.dart
git add packages/footstep_core/test/cli/replay_cli_test.dart
git add docs/research/replay-guide.md
git add docs/superpowers/specs/2026-11-07-footstep-research-implementation-design.md
git commit -m "feat(footstep_core): 재생 summary.json에 정책 안의 값(policy_stats, 예: 배운 보폭·표본 수)을 남긴다 — ReportsStats를 구현해 값이 있을 때만 키를 더해 다른 결과 파일은 그대로다"
git log -1 --format=%B
```

---

### Task 4: research — 보폭 학습 평가(`stride.py`, `stride` 블록)

**Files:**
- Create: `research/analysis/stride.py`
- Modify: `research/analysis/config.py`, `research/analysis/run.py`, `research/experiments.yaml`
- Test: `research/tests/test_stride.py`, `research/tests/test_config.py`, `research/tests/test_run.py`
- Docs: `docs/research/analysis-guide.md`

**Interfaces:**
- Consumes: Task 3의 `summary.json` `policy_stats`, 앞 계획의 `Experiment.stats["targets"]`·`energy.plot_extra_runs`·`write_tables`(dict → JSON)·`run_experiment`의 표 묶음(`skipped`가 마지막).
- Produces:
  - `stride.CAL_MIN_STEPS = 20`, `CAL_MAX_GAP_S = 120`, `CAL_MAX_ACCURACY_M = 20.0`, `STRIDE_COLS`.
  - `stride.budget_calibration(fixes: pd.DataFrame, e_m: float) -> dict` — `pairs, ratio_median, ratio_p90, exceed_rate`(쌍이 없으면 0·None).
  - `stride.stride_row(fixes, summary: dict, params: dict) -> dict` — `e_m, stride_m, stride_learn, stride_q, learned_m, samples, fixes` + 예산 맞춤.
  - `stride.choose_quantile(rows, fixed_run, learn_run, fallback_run, max_extra_exceed=0.05) -> dict` — `chosen_run, reason, …, pilot_sessions`. pilot 행만 본다.
  - `Experiment.stride: dict | None` — `{"fixed_run", "learn_run", "fallback_run", "max_extra_exceed"}`, 세 이름 중 하나라도 없으면 `ValueError`.
  - `run_experiment`가 `stride` 블록이 있으면 `stride_runs`(DataFrame)와 `stride_choice`(dict → `stride_choice.json`)를 낸다.

- [ ] **Step 1: 실패하는 시험 작성**

(a) `research/tests/test_stride.py`를 만든다:

```python
"""개인 보폭 학습 평가(2026-11-21 설계 5장): 예산 맞춤 지표와 pilot 규칙."""
import pandas as pd
import pytest

from analysis.geo import offset
from analysis.stride import budget_calibration, choose_quantile, stride_row
from conftest import LAT0, LNG0, T0


def _fixes(rows):
    """rows: (초, 북쪽 m, 오차, 직전 뒤 걸음, 상태, 종류)."""
    out = []
    for sec, north, acc, steps, state, kind in rows:
        lat, lng = offset(LAT0, LNG0, 0.0, north)
        out.append({"t_ms": T0 + sec * 1000, "lat": lat, "lng": lng, "accuracy_m": acc,
                    "steps_since_prev": steps, "state": state, "kind": kind})
    return pd.DataFrame(out)


def test_budget_calibration_uses_walking_budget_pairs_only():
    f = _fixes([
        (0, 0, 5, 0, "walking", "single"),
        (40, 45, 5, 60, "walking", "single"),      # (5 + 45) / 50 = 1.0 — 넘지 않는다
        (80, 95, 5, 60, "walking", "single"),      # (5 + 50) / 50 = 1.1 — 넘는다
        (85, 96, 5, 2, "walking", "single"),       # 2걸음: 예산 측위가 아니다
        (125, 140, 30, 60, "walking", "single"),   # 오차 30m: 빼고
        (165, 180, 5, 60, "walking", "single"),    # 앞 측위 오차가 30m라 빼고
        (205, 220, 5, 60, "still", "single"),      # 멈춤 상태
        (400, 260, 5, 60, "walking", "single"),    # 195초 뒤: 빼고
        (440, 300, 5, 60, "walking", "continuous"),
    ])
    c = budget_calibration(f, 50.0)
    assert c["pairs"] == 2
    assert c["ratio_median"] == pytest.approx(1.05, abs=1e-3)
    assert c["exceed_rate"] == pytest.approx(0.5)
    assert budget_calibration(f.iloc[:1], 50.0) == {"pairs": 0, "ratio_median": None, "ratio_p90": None,
                                                    "exceed_rate": None}


def test_stride_row_reads_learned_stride_from_policy_stats():
    f = _fixes([(0, 0, 5, 0, "walking", "single"), (40, 40, 5, 60, "walking", "single")])
    learn = stride_row(f, {"total_fixes": 2, "policy_stats": {"stride_learned_m": 0.68, "stride_samples": 9}},
                       {"e_m": "50", "stride_learn": "true"})
    assert (learn["stride_learn"], learn["stride_q"], learn["learned_m"], learn["samples"]) == (True, 0.75, 0.68, 9)
    assert learn["stride_m"] == 0.75 and learn["pairs"] == 1 and learn["fixes"] == 2
    fixed = stride_row(f, {"total_fixes": 2}, {"e_m": "25", "stride_m": "0.9"})
    assert (fixed["stride_learn"], fixed["stride_q"], fixed["learned_m"], fixed["e_m"]) == (False, None, None, 25.0)


def _rows(pilot_fixed, pilot_learn, eval_learn=0.9):
    rows = []
    for session, use, run, exceed in [("p1", "pilot", "fixed", pilot_fixed), ("p2", "pilot", "fixed", pilot_fixed),
                                      ("p1", "pilot", "learn", pilot_learn), ("p2", "pilot", "learn", pilot_learn),
                                      ("e1", "eval", "learn", eval_learn), ("e1", "eval", "fixed", 0.0)]:
        rows.append({"session": session, "use": use, "run": run, "pairs": 10, "exceed_rate": exceed})
    return pd.DataFrame(rows)


def test_choose_quantile_follows_the_pilot_rule_only():
    keep = choose_quantile(_rows(0.20, 0.24), "fixed", "learn", "learn q9")
    assert keep["chosen_run"] == "learn" and keep["pilot_sessions"] == ["p1", "p2"]
    assert keep["pilot_exceed_fixed"] == pytest.approx(0.20) and keep["pilot_pairs_learn"] == 20
    up = choose_quantile(_rows(0.20, 0.30), "fixed", "learn", "learn q9")
    assert up["chosen_run"] == "learn q9"
    # 평가(eval) 세션은 아무리 나빠도 고르는 데 쓰지 않는다
    assert choose_quantile(_rows(0.20, 0.24, eval_learn=1.0), "fixed", "learn", "learn q9")["chosen_run"] == "learn"
    none = choose_quantile(pd.DataFrame(columns=["session", "use", "run", "pairs", "exceed_rate"]),
                           "fixed", "learn", "learn q9")
    assert none["chosen_run"] == "learn" and "견주지 못했다" in none["reason"]
```

(b) `research/tests/test_config.py`의 `def test_expand_runs_os_grid():` 바로 위에 더한다:

찾을 글:

```python
def test_expand_runs_os_grid():
```

바꿀 글:

```python
def test_stride_block_is_optional_and_needs_three_runs(tmp_path):
    cfg = tmp_path / "e.yaml"
    cfg.write_text("plots: false\n", encoding="utf-8")
    assert load_experiment(cfg).stride is None          # 블록이 없으면 보폭 학습 표를 내지 않는다
    cfg.write_text("stride: {fixed_run: a, learn_run: b, fallback_run: c}\n", encoding="utf-8")
    assert load_experiment(cfg).stride == {"fixed_run": "a", "learn_run": "b", "fallback_run": "c",
                                           "max_extra_exceed": 0.05}
    cfg.write_text("stride: {fixed_run: a, learn_run: b}\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_experiment(cfg)


def test_expand_runs_os_grid():
```

(c) 같은 파일 `test_repo_config_files_load`의 확인을 바꾼다(앞 계획이 더한 줄):

찾을 글:

```python
    assert exp.stats["targets"] == ["step_budget[os] e_m=50"]
```

바꿀 글:

```python
    assert exp.stats["targets"] == ["step_budget[os] e_m=50", "step_budget[os] e_m=50 stride_learn=true"]
    labels = {r.label for r in exp.runs}                                            # 보폭 학습(2026-11-21)
    assert {exp.stride["fixed_run"], exp.stride["learn_run"], exp.stride["fallback_run"]} <= labels
    assert set(exp.energy["plot_extra_runs"]) <= labels
```

(d) `research/tests/test_run.py`의 `def test_force_deletes_old_cache_even_when_new_response_is_all_fallback(experiment):` 바로 위에 더한다:

찾을 글:

```python
def test_force_deletes_old_cache_even_when_new_response_is_all_fallback(experiment):
```

바꿀 글:

```python
def test_stride_tables_for_step_budget_runs(experiment):
    cfg = experiment.base / "experiments.yaml"
    text = cfg.read_text(encoding="utf-8").replace(
        "runs:\n  - policy: fixed_1m\n",
        "runs:\n  - policy: fixed_1m\n  - policy: step_budget\n    params: {e_m: 50, stride_learn: [false, true]}\n")
    cfg.write_text(text + "stride: {fixed_run: 'step_budget[os] e_m=50 stride_learn=false', "
                          "learn_run: 'step_budget[os] e_m=50 stride_learn=true', fallback_run: x}\n",
                   encoding="utf-8")
    exp = load_experiment(cfg)
    t = run_experiment(exp, FakeCli(), client=None)
    s = t["stride_runs"]
    assert s["run"].tolist() == ["step_budget[os] e_m=50 stride_learn=false", "step_budget[os] e_m=50 stride_learn=true"]
    assert s["stride_learn"].tolist() == [False, True] and s["pairs"].tolist() == [0, 0]   # 가짜 측위는 10걸음씩
    assert t["stride_choice"]["chosen_run"] == "step_budget[os] e_m=50 stride_learn=true"
    write_tables(t, exp.results_dir)
    choice = json.loads((exp.results_dir / "stride_choice.json").read_text(encoding="utf-8"))
    assert choice["pilot_sessions"] == ["p1"] and choice["pilot_pairs_learn"] == 0


def test_force_deletes_old_cache_even_when_new_response_is_all_fallback(experiment):
```

- [ ] **Step 2: 실패 확인**

Run (`research/`에서): `.\.venv\Scripts\python.exe -m pytest tests/test_stride.py tests/test_config.py tests/test_run.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'analysis.stride'`(수집 단계 오류).

- [ ] **Step 3: `stride.py` 만들기**

`research/analysis/stride.py`:

```python
"""개인 보폭 학습 평가(2026-11-21 개인 보폭 학습 설계 5장).

stride_runs     step_budget 재생(세션 × 설정)마다 E·초기 보폭·학습 여부·분위수, 배운 보폭과 표본 수(summary.json의
                policy_stats), 보행 예산 측위의 '앞 측위 오차 + 그 뒤 이동 거리'를 E로 나눈 값의 분포(예산 맞춤)
stride_choice   pilot 세션만 보고 고른 학습판(설계에 미리 적은 규칙)

예산 맞춤: step_budget은 '앞 측위 오차 + 걸음 수 × 보폭 > E'일 때 잰다. 재생의 측위는 1초 정답 행이라, 다음 측위까지
실제로 옮긴 거리(직선)를 알 수 있다. (앞 측위 오차 + 실제 이동) ÷ E가 1을 넘으면 그 사이 실제 불확실성이 예산을 넘었다는
뜻이다 — 보폭을 실제보다 작게 잡을수록 자주 넘는다. 좌표는 거리 계산에만 쓰고 결과에는 남기지 않는다.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .geo import distance_m

CAL_MIN_STEPS = 20          # 이보다 적게 걸은 쌍은 걸음 예산으로 잰 측위가 아니다(멈춤 확인 등)
CAL_MAX_GAP_S = 120         # 두 측위 사이가 이보다 길면 걷기만 이어졌다고 보기 어렵다
CAL_MAX_ACCURACY_M = 20.0   # 두 측위 모두 이 오차 이하(보폭 학습의 사슬 점·정답 경로와 같은 기준)
STRIDE_COLS = ["session", "use", "run", "detector", "ttff", "e_m", "stride_m", "stride_learn", "stride_q",
               "learned_m", "samples", "fixes", "pairs", "ratio_median", "ratio_p90", "exceed_rate"]


def budget_calibration(fixes: pd.DataFrame, e_m: float) -> dict:
    """보행 예산 측위 쌍마다 (앞 측위 오차 + 두 측위 사이 직선거리) ÷ E. 쌍은 이웃한 두 단발 측위가 모두 walking
    상태이고, 뒤 측위까지 CAL_MIN_STEPS걸음 이상 걸었고, CAL_MAX_GAP_S초 안이고, 두 오차가 CAL_MAX_ACCURACY_M 이하인
    것이다. pairs·ratio_median·ratio_p90·exceed_rate(1을 넘은 비율)를 돌려준다. 쌍이 없으면 값은 None."""
    f = fixes.sort_values("t_ms", kind="stable").reset_index(drop=True)
    ratios = []
    for k in range(1, len(f)):
        a, b = f.iloc[k - 1], f.iloc[k]
        if a["kind"] != "single" or b["kind"] != "single" or a["state"] != "walking" or b["state"] != "walking":
            continue
        if pd.isna(b["steps_since_prev"]) or float(b["steps_since_prev"]) < CAL_MIN_STEPS:
            continue
        if (b["t_ms"] - a["t_ms"]) / 1000 > CAL_MAX_GAP_S:
            continue
        if a["accuracy_m"] > CAL_MAX_ACCURACY_M or b["accuracy_m"] > CAL_MAX_ACCURACY_M:
            continue
        moved = distance_m(float(a["lat"]), float(a["lng"]), float(b["lat"]), float(b["lng"]))
        ratios.append((float(a["accuracy_m"]) + moved) / e_m)
    r = np.array(ratios)
    if len(r) == 0:
        return {"pairs": 0, "ratio_median": None, "ratio_p90": None, "exceed_rate": None}
    return {"pairs": int(len(r)), "ratio_median": float(np.median(r)), "ratio_p90": float(np.percentile(r, 90)),
            "exceed_rate": float((r > 1).mean())}


def stride_row(fixes: pd.DataFrame, summary: dict, params: dict) -> dict:
    """재생 하나의 행. params는 실험 설정의 정책 파라미터(문자열 k=v, RunSpec.params). 학습판의 분위수는 주지 않으면
    정책 기본값 0.75다."""
    learn = str(params.get("stride_learn", "false")).lower() in ("true", "1")
    stats = summary.get("policy_stats") or {}
    e_m = float(params.get("e_m", 50))
    return {"e_m": e_m, "stride_m": float(params.get("stride_m", 0.75)), "stride_learn": learn,
            "stride_q": float(params.get("stride_q", 0.75)) if learn else None,
            "learned_m": stats.get("stride_learned_m"), "samples": stats.get("stride_samples"),
            "fixes": summary.get("total_fixes"), **budget_calibration(fixes, e_m)}


def _pooled_exceed(rows: pd.DataFrame, run: str) -> tuple[float | None, int]:
    g = rows[(rows["run"] == run) & (rows["pairs"] > 0)]
    pairs = int(g["pairs"].sum())
    if pairs == 0:
        return None, 0
    return float((g["exceed_rate"].astype(float) * g["pairs"]).sum() / pairs), pairs


def choose_quantile(rows: pd.DataFrame, fixed_run: str, learn_run: str, fallback_run: str,
                    max_extra_exceed: float = 0.05) -> dict:
    """설계 5장의 미리 정한 규칙(pilot 세션만 본다): 학습판(learn_run, 분위수 0.75)의 보행 예산 초과율(pilot 세션의
    쌍을 모두 모은 비율)이 고정 보폭판(fixed_run)보다 max_extra_exceed 넘게 높으면 더 큰 분위수판(fallback_run)을
    고른다. 아니면 learn_run이다. 쌍이 없어 견줄 수 없으면 learn_run을 그대로 쓰고 그렇게 적는다."""
    pilot = rows[rows["use"] == "pilot"] if len(rows) else rows
    fixed, n_fixed = _pooled_exceed(pilot, fixed_run) if len(pilot) else (None, 0)
    learn, n_learn = _pooled_exceed(pilot, learn_run) if len(pilot) else (None, 0)
    if fixed is None or learn is None:
        chosen, why = learn_run, "pilot 보행 예산 측위 쌍이 없어 견주지 못했다 — 기본 학습판"
    elif learn - fixed > max_extra_exceed:
        chosen, why = fallback_run, f"학습판 초과율이 고정판보다 {learn - fixed:.3f} 높다(> {max_extra_exceed})"
    else:
        chosen, why = learn_run, f"학습판 초과율이 고정판보다 {learn - fixed:.3f} 높다(≤ {max_extra_exceed})"
    return {"chosen_run": chosen, "reason": why, "fixed_run": fixed_run, "learn_run": learn_run,
            "fallback_run": fallback_run, "max_extra_exceed": max_extra_exceed,
            "pilot_exceed_fixed": fixed, "pilot_exceed_learn": learn, "pilot_pairs_fixed": n_fixed,
            "pilot_pairs_learn": n_learn,
            "pilot_sessions": sorted(str(s) for s in pilot["session"].unique()) if len(pilot) else []}
```

- [ ] **Step 4: `config.py` 고치기**

`research/analysis/config.py`:

찾을 글:

```python
    energy: dict | None = None      # 배터리 추정 모델 설정. None이면 모델을 돌리지 않는다(2026-11-21 설계 6장)
```

바꿀 글:

```python
    energy: dict | None = None      # 배터리 추정 모델 설정. None이면 모델을 돌리지 않는다(2026-11-21 설계 6장)
    stride: dict | None = None      # 개인 보폭 학습 평가 설정. None이면 stride 표를 내지 않는다(2026-11-21 설계 5장)
```

찾을 글:

```python
        energy=_energy(c.get("energy")),
    )
```

바꿀 글:

```python
        energy=_energy(c.get("energy")),
        stride=_stride(c.get("stride")),
    )


def _stride(s: dict | None) -> dict | None:
    """개인 보폭 학습 평가 설정(2026-11-21 설계 5장). 블록이 없으면 None이라 stride_runs·stride_choice를 내지 않는다.
    세 재생 이름(고정판·학습판·큰 분위수판)은 꼭 적는다 — 빠지면 무엇을 견줄지 몰라 멈춘다."""
    if s is None:
        return None
    missing = [k for k in ("fixed_run", "learn_run", "fallback_run") if not s.get(k)]
    if missing:
        raise ValueError(f"stride 블록에 {', '.join(missing)}가 없습니다")
    return {"fixed_run": str(s["fixed_run"]), "learn_run": str(s["learn_run"]),
            "fallback_run": str(s["fallback_run"]), "max_extra_exceed": float(s.get("max_extra_exceed", 0.05))}
```

- [ ] **Step 5: `run.py` 고치기**

`research/analysis/run.py`에서 다섯 군데:

찾을 글:

```python
from .energy_report import energy_tables
```

바꿀 글:

```python
from .energy_report import energy_tables
from .stride import STRIDE_COLS, choose_quantile, stride_row
```

찾을 글:

```python
    energy_battery, energy_replay = [], []     # 배터리 추정 모델 입력(exp.energy가 있을 때만 모은다)
```

바꿀 글:

```python
    energy_battery, energy_replay = [], []     # 배터리 추정 모델 입력(exp.energy가 있을 때만 모은다)
    stride_rows = []                           # 보폭 학습 평가(exp.stride가 있을 때만 모은다)
```

찾을 글:

```python
                    skipped.append({"session": s["id"], "what": f"{spec.label} / energy",
                                    "reason": f"{type(e).__name__}: {e}"})
            for m in methods:
```

바꿀 글:

```python
                    skipped.append({"session": s["id"], "what": f"{spec.label} / energy",
                                    "reason": f"{type(e).__name__}: {e}"})
            if exp.stride is not None and spec.policy == "step_budget":
                # 경로 지표와 따로 잡는다(이 행 하나가 실패해도 경로 지표는 낸다).
                try:
                    stride_rows.append({**{k: run_info[k] for k in ("session", "use", "run", "detector", "ttff")},
                                        **stride_row(fixes, summary, dict(spec.params))})
                except SESSION_ERRORS as e:
                    skipped.append({"session": s["id"], "what": f"{spec.label} / stride",
                                    "reason": f"{type(e).__name__}: {e}"})
            for m in methods:
```

찾을 글:

```python
        tables["energy_summary"] = energy_summary
    tables["skipped"] = pd.DataFrame(skipped, columns=SKIPPED_COLS)
```

바꿀 글:

```python
        tables["energy_summary"] = energy_summary
    if exp.stride is not None:
        stride = _frame(stride_rows, STRIDE_COLS)
        tables["stride_runs"] = stride
        tables["stride_choice"] = choose_quantile(stride, **exp.stride)
    tables["skipped"] = pd.DataFrame(skipped, columns=SKIPPED_COLS)
```

찾을 글:

```python
        print("\n" + energy_line(tables["energy_summary"]))
```

바꿀 글:

```python
        print("\n" + energy_line(tables["energy_summary"]))
    if "stride_choice" in tables:
        choice = tables["stride_choice"]
        print(f"\n[stride] pilot 규칙으로 고른 학습판: {choice['chosen_run']} — {choice['reason']}")
```

- [ ] **Step 6: `experiments.yaml`**

(a) 재생 목록(`runs`)의 측위 지연 민감도 앞에 보폭 학습 재생을 더한다:

찾을 글:

```yaml
  # 측위 지연 민감도(설계 10장 위험 4)
```

바꿀 글:

```yaml
  # 개인 보폭 학습(2026-11-21 설계): 보행 예산의 보폭을 세션 안에서 배운다(재생에서만 평가, 폰 D는 고정 보폭)
  - policy: step_budget
    detector: os
    params: {e_m: [25, 50, 100], stride_learn: true}
  # 분위수 0.9판(stride 블록의 pilot 규칙이 고를 수 있는 판)과 처음 보폭을 틀리게 둔 경우(0.6·0.9)
  - policy: step_budget
    detector: os
    params: {e_m: 50, stride_learn: true, stride_q: 0.9}
  - policy: step_budget
    detector: os
    params: {e_m: 50, stride_learn: true, stride_m: [0.6, 0.9]}
  # 수면 체제 D와 같은 조건(OS 걸음 5초 격자)
  - policy: step_budget
    detector: os
    params: {e_m: 50, stride_learn: true}
    os_grid_ms: 5000
  # 측위 지연 민감도(설계 10장 위험 4)
```

(b) `stats.target`을 목록으로(학습판을 더한다 — YAML 흐름 목록 `[…]` 안에서는 `[os]`를 쓸 수 없어 블록 목록으로 쓴다):

찾을 글:

```yaml
  target: step_budget[os] e_m=50
```

바꿀 글:

```yaml
  target:                   # 제안 방식(여럿이면 방식마다 짝 비교를 낸다). 보폭 학습판은 pilot 규칙(stride 블록)으로 고른 판
    - step_budget[os] e_m=50
    - step_budget[os] e_m=50 stride_learn=true
```

(c) 그림 6에 보폭 학습판을 넣는다:

찾을 글:

```yaml
  plot_extra_runs: []       # 본 실험이 아니어도 그림 6에 넣을 재생 이름
```

바꿀 글:

```yaml
  plot_extra_runs:          # 본 실험이 아니어도 그림 6에 넣을 재생 이름(보폭 학습판)
    - step_budget[os] e_m=25 stride_learn=true
    - step_budget[os] e_m=50 stride_learn=true
    - step_budget[os] e_m=100 stride_learn=true
```

(d) 파일 끝에 `stride` 블록을 덧붙인다:

```yaml

stride:                     # 개인 보폭 학습 평가(2026-11-21 설계 5장). 없으면 stride_runs·stride_choice를 내지 않는다
  fixed_run: step_budget[os] e_m=50                                 # 고정 보폭판
  learn_run: step_budget[os] e_m=50 stride_learn=true               # 학습판(분위수 0.75)
  fallback_run: step_budget[os] e_m=50 stride_learn=true stride_q=0.9
  max_extra_exceed: 0.05    # pilot 보행 예산 초과율이 고정판보다 이만큼 넘게 높으면 fallback_run을 고른다
```

- [ ] **Step 7: 통과 확인**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_stride.py tests/test_config.py tests/test_run.py`
Expected: PASS.
Run: `.\.venv\Scripts\python.exe -m pytest`
Expected: 167 passed.

- [ ] **Step 8: 안내 문서**

`docs/research/analysis-guide.md` 5절 표에서:

찾을 글:

```markdown
| `skipped.csv` | 건너뛴 세션·재생·복원과 이유 |
```

바꿀 글:

```markdown
| `stride_runs.csv`·`stride_choice.json` | 보폭 학습 평가(11절) — `stride` 블록이 있을 때만 |
| `skipped.csv` | 건너뛴 세션·재생·복원과 이유 |
```

같은 파일 끝에 덧붙인다:

```markdown

## 11. 보폭 학습 평가 (2026-11-21)

설계는 `docs/superpowers/specs/2026-11-21-stride-learning-design.md`다. `step_budget`에 `stride_learn=true`를 주면 보행 예산의
보폭을 정책이 잰 측위로 배운다(재생 전용, 폰 수집은 고정 보폭). `experiments.yaml`에 `stride` 블록이 있을 때 아래가 나온다.

- `stride_runs.csv`: step_budget 재생마다 E·처음 보폭·학습 여부·분위수, 배운 보폭(`learned_m`)·표본 수(`samples`), 측위 수, 예산 맞춤
  — 이웃한 두 단발 측위가 모두 보행 상태이고 뒤 측위까지 20걸음 이상·120초 안·두 오차 20m 이하인 쌍(`pairs`)에서 (앞 측위 오차 +
  두 측위 사이 직선거리) ÷ E의 중앙값(`ratio_median`)·90백분위(`ratio_p90`)·1을 넘은 비율(`exceed_rate`). 초과율이 높을수록 보폭을
  실제보다 작게 잡았다는 뜻이다.
- `stride_choice.json`: **pilot 세션만** 보고 고른 학습판. 학습판(분위수 0.75)의 pilot 초과율이 고정판보다 `max_extra_exceed`(0.05)
  넘게 높으면 `fallback_run`(분위수 0.9)을 고른다. 고른 판이 `learn_run`이 아니면 `stats.target`·`energy.plot_extra_runs`와 본 비교
  재생(E 25·50·100)의 분위수를 그 판으로 바꿔 다시 돈다.
- 학습판 대 고정판의 세션 짝 비교는 `paired_stats.csv`(`stats.target`에 학습판이 있다)와 `energy_paired.csv`(추정 배터리)에 있다.
- 처음 보폭을 틀리게 둔 재생(`stride_m=0.6·0.9`)으로 고정판과 학습판의 흔들림을 견준다(설계 5장).
```

- [ ] **Step 9: 커밋**

```powershell
git add research/analysis/stride.py
git add research/analysis/config.py
git add research/analysis/run.py
git add research/experiments.yaml
git add research/tests/test_stride.py
git add research/tests/test_config.py
git add research/tests/test_run.py
git add docs/research/analysis-guide.md
git commit -m "research: 보폭 학습 평가 — step_budget 재생마다 배운 보폭·표본 수와 예산 맞춤(앞 측위 오차 + 실제 이동 ÷ E의 분포·초과율), pilot 세션만 보는 분위수 규칙(stride_choice.json), 보폭 학습 재생(E 25·50·100, 분위수 0.9, 처음 보폭 0.6·0.9, 5초 격자)과 짝 비교 대상"
git log -1 --format=%B
```

---

### Task 5: 컨트롤러 — 재생·분위수 규칙·보고(결과는 커밋하지 않음)

구현자가 아니라 컨트롤러가 한다. 결과 파일(`research/results/`)은 커밋하지 않고, 좌표는 출력하지 않는다(아래 명령은 집계만 낸다).

- [ ] **Step 1: 전체 시험**

```powershell
Push-Location packages/footstep_core
dart test
dart analyze
Pop-Location
Push-Location research
.\.venv\Scripts\python.exe -m pytest
Pop-Location
```
Expected: 275 tests passed(cpusleep을 먼저 합쳤다면 276), `No issues found!`, 167 passed.

- [ ] **Step 2: 새 재생 설정까지 분석(복원 서버 없이, 처음은 세션마다 수 분)**

```powershell
Push-Location research
.\.venv\Scripts\python.exe -m analysis.run --config experiments.yaml --no-reconstruct
Get-Content results\stride_choice.json -Encoding UTF8
.\.venv\Scripts\python.exe -c "import pandas as pd; s = pd.read_csv('results/stride_runs.csv'); s = s[s['detector'] == 'os']; print(s[['session','use','run','fixes','learned_m','samples','pairs','ratio_median','ratio_p90','exceed_rate']].to_string(index=False))"
Pop-Location
```
Expected: `[stride] pilot 규칙으로 고른 학습판: …` 한 줄. 계획을 쓰며 돌린 프로토타입에서는 `step_budget[os] e_m=50 stride_learn=true`(분위수 0.75)였다.

- [ ] **Step 3: 고른 판이 분위수 0.9면 설정을 바꾼다**

`stride_choice.json`의 `chosen_run`이 `fallback_run`이면 `research/experiments.yaml`에서 본 비교 재생 `params: {e_m: [25, 50, 100], stride_learn: true}`에 `stride_q: 0.9`를 더하고, `stats.target`·`energy.plot_extra_runs`의 학습판 이름에 ` stride_q=0.9`를 붙인 뒤 Step 2를 다시 돈다. 바꿨으면 커밋한다(`git add research/experiments.yaml`, 메시지 예: `research: pilot 규칙(stride_choice.json)대로 보폭 학습의 분위수를 0.9로 — 학습판 초과율이 고정판보다 X 높았다`). 0.75면 아무것도 바꾸지 않는다.

- [ ] **Step 4: 사용자에게 보고할 것**

- 세션마다 배운 보폭과 표본 수(휴대 위치와 함께), 표본이 3개 미만인 세션.
- 처음 값 민감도: 고정판 `stride_m` 0.6·0.75·0.9와 학습판(같은 세 값에서 시작)의 측위 수·초과율 차이(설계 5장).
- eval 세션 짝 비교(`paired_stats.csv`의 `target = step_budget[os] e_m=50 stride_learn=true`, `baseline = step_budget[os] e_m=50`): P95·보행 P95·탈것 P95·측위 수·GPS 켜짐의 세션 수·이긴/진 수·부호 검정 p·비율 구간. 차이가 없으면 없다고 적는다.
- 배터리 추정 모델이 맞춰졌으면 `energy_paired.csv`의 같은 짝(추정 시간당 mAh, '추정'으로 표시)과 그림 6의 보폭 학습 계열.
- 설계 6장의 '밝혀 둘 것'(예산 맞춤 쌍 조건은 계획 중 전체 세션 출력을 본 뒤 정했다)을 보고서에 그대로 옮긴다.
