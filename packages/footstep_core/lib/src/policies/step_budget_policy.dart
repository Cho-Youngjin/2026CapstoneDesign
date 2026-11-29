import 'dart:math' as math;

import '../events/policy_action.dart';
import '../events/policy_event.dart';
import '../geo.dart';
import '../model/fix.dart';
import 'collection_policy.dart';
import 'stride_learner.dart';

/// 지금 정책이 보는 이동 상태. 이름이 fixes.csv의 state 열이 된다.
enum _Mode { unknown, walking, still, otherMotion, vehicle }

/// 측위를 요청한 까닭. 응답이 오면 이 까닭에 따라 다음 할 일을 정한다.
enum _Purpose { start, budget, stay, check, probe1, probe2, vehicle }

/// 제안 수집 정책(설계 5-3). 오차 예산 E 안에서 GPS를 가장 적게 켜도록, 실제로 움직인 만큼만 잰다.
/// - 보행: '마지막 측위 오차 + 그 뒤 걸음 수 × 보폭'이 E를 넘으면 잰다(time_speed는 시간 × 속도로 짐작한다).
///   마지막 측위 뒤 5초 안에는 다시 재지 않는다.
/// - 정지: 정지가 30초 이어지면 한 번 재어 머문 곳을 남기고, 그 뒤로는 확인만 한다. 확인 간격은 [firstCheckMs]에서
///   시작해 두 배씩 늘려 5분까지 간다. 확인한 위치가 머문 곳에서 벗어났으면 걸음 없이 움직이는 것(버스·지하철)으로
///   보고 탈것 상태로 바꾼다. 버스는 정류장에서 멈춘 직후에 타므로, 처음부터 5분 간격이면 탈 뒤 최대 5분을 모른 채
///   달린다(2026-11-17 팀원 세션: 탑승 뒤 5분 만에 탈것을 잡아 그 구간 P95 132m).
/// - 기타 움직임: 30초 이어지면 30초 간격 확인 측위 두 번으로 속도를 보고, 두 위치가 오차보다 멀고 시속 12km
///   이상이면 탈것이다. 아니면 정지처럼 다룬다.
/// - 걸음으로 설명되지 않는 이동: 탈것이 아니면 측위마다(까닭과 상관없이) 마지막 좋은 측위(오차가 E 이하)와 견준다.
///   그곳에서 벗어났고(E와 두 오차의 합 중 큰 것보다 멀다) 그사이 걸은 거리(걸음 수 × 보폭)보다도 E 넘게 멀면 걸음
///   없이 자리를 옮긴 것(버스·지하철)으로 보고 탈것 상태로 바꾼다. 매끄러운 버스에서는 감지기가 정지·보행(0걸음)을
///   오가며 머문 곳을 거듭 새로 잡아 5분 확인이 돌지 않았다(2026-11-15 실기기). 오차가 E보다 큰 측위(GPS 튐)는
///   견주지도 기준이 되지도 않지만, 걸음은 그 너머로 이어 모은다.
/// - 탈것: time_speed 규칙('오차 + 속도 × 경과 시간 > E'가 되는 시각에 잰다)으로 잰다. 걸음이 다시 나오면 보행이다.
///   감지기 정지와 측위상 한 자리가 둘 다 2분 넘게 이어질 때만 정지로 본다(빨간불·정류장 정차는 탈것 그대로).
///   GPS가 크게 흔들려 한 자리로 보이지 않아도, E 안에 5분 넘게 머물면 정지로 본다(잘못 본 탈것이 오래 남지 않게).
/// - 측위가 거듭 실패하면(지하철·실내) 다시 시도하는 간격을 30초 → 1분 → 2분 → 5분으로 늘린다.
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
    this.vehicleGapMs = 0,
  }) : _learner = strideLearn ? StrideLearner(initialM: strideM, quantile: strideQuantile) : null;

  /// 탈것에서 측위 사이 최소 간격(2026-11-29). 0이면 끈다(이전과 같다). 켜면 time_speed 규칙이 더 일찍 깨우려 해도
  /// 이 간격보다 빨리 재지 않는다. 평가용 14세션에서 탈것 구간의 D는 B(30초)의 2~2.5배를 쟀지만, 도로 맞춤 복원으로
  /// 그리면 탈것 P95가 B와 비슷했다(12m 대 13m) — 6~15초 간격이 정확도를 거의 더하지 않고 배터리만 썼다.
  /// 걷기·정지 규칙은 건드리지 않는다.
  final int vehicleGapMs;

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

  /// 절제 실험 스위치. false면 걸음 수 대신 '경과 시간 × 1.4m/s'로 움직인 거리를 짐작한다(보행 측위와 걸음으로
  /// 설명되지 않는 이동 모두).
  final bool useSteps;

  /// 절제 실험 스위치. false면 정지해도, 정지처럼 다루는 기타 움직임에서도 측위를 줄이지 않는다(걷기 속도로
  /// 움직인다고 보고 계속 잰다).
  final bool suppressStill;

  /// 절제 실험 스위치. false면 기타 움직임에서 탈것 확인 측위를 하지 않고 정지처럼 다루고, 걸음으로 설명되지 않는
  /// 이동으로 탈것을 찾지도 않는다. 정지의 5분 확인으로 탈것을 찾는 것은 그대로다.
  final bool vehicleProbe;

  /// 머문 곳을 잰 뒤 첫 확인까지 기다리는 시간. 그 뒤로 두 배씩 늘려 [stillCheckMs](5분)까지 간다.
  /// 기본 60초는 pilot 세션 셋(버스·지하철 포함)에서 30·60·120·300초를 견줘 골랐다(2026-11-17): 300초 대비 측위는
  /// 14% 늘고 버스 세션 P95가 58m에서 11m로 줄었다. 30초는 측위가 더 늘고 한 세션에서 오히려 나빠졌다.
  final int firstCheckMs;

  /// 걸음 수를 쓰지 않을 때 가정하는 걷기 속도(m/s, time_speed와 같은 값).
  static const walkingSpeedMps = 1.4;

  /// 이 속도(시속 12km) 이상으로 움직이면 탈것이다.
  static const vehicleSpeedMps = 12 / 3.6;

  /// 정지·기타 움직임이 이만큼 이어져야 그 상태로 측위한다. 폰을 만지거나 신호에 잠깐 멈출 때마다 상태가 몇 초
  /// 단위로 바뀌는데, 바뀔 때마다 재면 실제 세션의 첫 1분에만 15번을 쟀다.
  static const settleMs = 30000;

  /// 탈것에서 정지로 바꾸려면 감지기 정지와 측위상 한 자리가 둘 다 이만큼 이어져야 한다. 빨간불·정류장 정차(보통
  /// 40초~2분)마다 탈것을 놓으면, 다시 찾는 동안(제안판 감지기 약 1분, OS판 최대 5분) 버스가 수백 m~수 km를 간다.
  static const vehicleStopMs = 120000;

  /// 정지 중 확인 측위 간격(최대). 머문 곳을 잰 직후에는 [firstCheckMs]부터 두 배씩 늘려 여기까지 간다.
  static const stillCheckMs = 300000;

  /// 기타 움직임에서 확인 측위 두 번 사이 간격.
  static const probeGapMs = 30000;

  /// 걸음으로 설명되지 않는 이동(탈것) 판정에 쓰는 측위 오차 상한. E와 이 값 중 작은 쪽 이하만 견주고 기준이 된다.
  /// 서버 경로 복원·날짜별 보기가 버리는 측위(오차 50m 초과)와 같다 — 유심 없는 폰에서 오차 49~68m 측위가 1km 넘게
  /// 튀었다(실기기 2026-11-15). E=100(배터리 절약)에서도 그런 측위로 탈것을 잘못 잡지 않게 한다.
  static const vehicleRefMaxAccuracyM = 50.0;

  /// 측위와 측위 사이 최소·최대 간격(time_speed와 같은 값).
  static const minWaitMs = 5000;
  static const maxWaitMs = 600000;

  /// 측위가 거듭 실패할 때 다시 시도하기까지 기다리는 시간. 마지막 값을 계속 쓴다.
  static const retryDelaysMs = [30000, 60000, 120000, 300000];

  /// 배터리가 이 값(%) 미만이면 E를 2배로 키운다.
  static const lowBatteryPct = 20;

  _Mode _mode = _Mode.unknown;
  _Purpose _purpose = _Purpose.start;
  bool _awaiting = false;
  int _failures = 0;
  int? _retryUntilMs;
  String? _retryTag;
  bool _lowBattery = false;

  /// 정지·느린 기타 움직임에서 기준으로 삼는 위치(머문 곳, 첫 확인 측위).
  Fix? _anchor;

  /// 지금 머묾에서 다음 확인까지 기다릴 시간. 머문 곳을 잴 때 [firstCheckMs]로 되돌린다.
  int _checkGapMs = stillCheckMs;
  Fix? _previousVehicleFix;
  double _vehicleSpeedMps = 0;

  /// 탈것에서 마지막으로 움직인 것이 확인된 측위. 뒤따르는 측위가 이 위치의 두 오차 안에 머물면 멈춰 있는 것이다.
  Fix? _stopFix;

  /// 탈것에서 E 넘게 움직인 것이 마지막으로 확인된 측위. [_stopFix]보다 느슨한 멈춤 기준이다.
  Fix? _longStopFix;

  /// 걸음 감지기가 마지막으로 알린 상태와, 정지가 시작된 시각(정지가 아니면 null). 탈것에서 벗어날지 판단할 때 쓴다.
  StepState? _detectorState;
  int? _stillSinceMs;

  /// 걸음으로 설명되지 않는 이동을 견주는 기준: 마지막 좋은 측위(오차가 E 이하)와 그 뒤 걸음 수.
  Fix? _refFix;
  int _stepsSinceRef = 0;

  /// 걸음 감지기가 마지막으로 알린 '마지막 측위 이후 걸음 수'. 측위마다 [_stepsSinceRef]에 더하고 0으로 되돌린다.
  int _stepsSinceFix = 0;

  /// 마지막 측위 뒤로 줄곧 보행이었는가(보폭 학습 표본의 조건). 측위 때 보행이면 켜고, 보행이 아닌 상태가 한 번이라도
  /// 오면 끈다.
  bool _segmentWalking = false;

  /// 지금 유효한 깨우기 예약. 상태가 바뀌면 지워서 앞 상태의 예약이 와도 무시한다(WakeAt은 취소할 수 없다).
  String? _armedTag;
  _Purpose _armedPurpose = _Purpose.budget;
  int _timerSeq = 0;

  @override
  String get id => 'step_budget';

  @override
  Map<String, Object> get params => {
    'e_m': errorBudgetM,
    'stride_m': strideM,
    'use_steps': useSteps,
    'suppress_still': suppressStill,
    'vehicle_probe': vehicleProbe,
    'first_check_s': firstCheckMs ~/ 1000,
    // 보폭 학습을 켰을 때만 남긴다 — 끈 결과 파일(summary.json)은 이전과 같다.
    if (strideLearn) ...{'stride_learn': true, 'stride_q': strideQuantile},
    // 탈것 최소 간격도 켰을 때만 남긴다(같은 까닭).
    if (vehicleGapMs > 0) 'vehicle_gap_s': vehicleGapMs ~/ 1000,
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

  @override
  List<PolicyAction> onStart(PolicyContext ctx) {
    // 같은 인스턴스를 다시 써도 이전 실행의 상태가 남지 않게 한다.
    _mode = _Mode.unknown;
    _awaiting = false;
    _failures = 0;
    _retryUntilMs = null;
    _retryTag = null;
    _lowBattery = false;
    _anchor = null;
    _checkGapMs = firstCheckMs;
    _previousVehicleFix = null;
    _vehicleSpeedMps = 0;
    _stopFix = null;
    _longStopFix = null;
    _detectorState = null;
    _stillSinceMs = null;
    _refFix = null;
    _stepsSinceRef = 0;
    _stepsSinceFix = 0;
    _segmentWalking = false;
    _learner?.reset();
    _armedTag = null;
    return _request(_Purpose.start, ctx.nowMs);
  }

  @override
  List<PolicyAction> onEvent(PolicyEvent event, PolicyContext ctx) {
    switch (event) {
      case StepUpdate(:final state, :final stepsSinceLastFix):
        return _onStep(state, stepsSinceLastFix, event.tMs, ctx);
      case FixResult(:final fix):
        return fix == null ? _onFailure(event.tMs) : _onFix(fix, ctx);
      case Wakeup(:final tag):
        return _onWakeup(tag, event.tMs);
      case BatteryLevel(:final pct):
        _lowBattery = pct < lowBatteryPct;
        return const [];
      default:
        return const [];
    }
  }

  List<PolicyAction> _onStep(StepState state, int stepsSinceLastFix, int nowMs, PolicyContext ctx) {
    _stepsSinceFix = stepsSinceLastFix;
    if (state != _detectorState) {
      _detectorState = state;
      _stillSinceMs = state == StepState.still ? nowMs : null;
    }
    if (state != StepState.walking) _segmentWalking = false;
    final next = switch (state) {
      StepState.walking => _Mode.walking,
      // 탈것 안의 정지(신호 대기)와 흔들림(진동)은 탈것 그대로다. 탈것에서 벗어나는 것은 걸음이 나오거나, 감지기
      // 정지와 측위상 한 자리가 둘 다 2분 넘게 이어졌을 때다(_onFix의 탈것 처리).
      StepState.still => _mode == _Mode.vehicle ? _Mode.vehicle : _Mode.still,
      StepState.otherMotion => _mode == _Mode.vehicle ? _Mode.vehicle : _Mode.otherMotion,
    };
    final actions = <PolicyAction>[];
    if (next != _mode) actions.addAll(_enter(next, nowMs, ctx));
    if (_mode == _Mode.walking && useSteps) {
      final last = ctx.lastFix;
      final accuracy = last?.accuracyM ?? 0;
      // 마지막 측위 뒤 최소 간격(5초)은 지킨다. 측위 오차만으로 예산을 넘는 곳(빌딩 숲·실내)에서 걸음 사건마다
      // 다시 재면 연속 측위와 다르지 않다(time_speed도 같은 최소 간격을 둔다).
      final tooSoon = last != null && nowMs - last.tMs < minWaitMs;
      if (!tooSoon && accuracy + stepsSinceLastFix * _walkStrideM > _budget) {
        actions.addAll(_request(_Purpose.budget, nowMs));
      }
    }
    return actions;
  }

  List<PolicyAction> _enter(_Mode mode, int nowMs, PolicyContext ctx) {
    _setMode(mode);
    switch (mode) {
      case _Mode.walking:
        return useSteps ? const [] : _armWalkingTimer(nowMs, ctx);
      case _Mode.still:
        return _settleAsStill(nowMs, ctx);
      case _Mode.otherMotion:
        return vehicleProbe ? _arm(_Purpose.probe1, nowMs + settleMs) : _settleAsStill(nowMs, ctx);
      case _Mode.vehicle:
      case _Mode.unknown:
        return const [];
    }
  }

  /// 앞 상태에서 낸 요청·예약은 이제 뜻이 없다. 기다리던 응답은 그냥 위치 하나로 받는다.
  void _setMode(_Mode mode) {
    _mode = mode;
    _armedTag = null;
    _purpose = _Purpose.budget;
    if (mode != _Mode.walking) _segmentWalking = false;
  }

  /// 정지(또는 정지처럼 다루는 기타 움직임)로 들어간다: 30초 이어지면 머문 곳을 잰다. 정지 억제를 끈 절제
  /// 실험에서는 걷기 속도로 움직인다고 보고 계속 잰다.
  List<PolicyAction> _settleAsStill(int nowMs, PolicyContext ctx) =>
      suppressStill ? _arm(_Purpose.stay, nowMs + settleMs) : _armWalkingTimer(nowMs, ctx);

  /// [fix]를 머문 곳으로 삼아 정지처럼 지낸다: 5분마다 확인만 한다. 정지 억제를 끈 절제 실험에서는 계속 잰다 —
  /// 정지와 '정지처럼 다루는' 경로 모두에 같은 스위치가 걸려야 억제의 효과를 온전히 잴 수 있다.
  List<PolicyAction> _holdAt(Fix fix) {
    if (!suppressStill) {
      return _arm(_Purpose.budget, fix.tMs + _waitMs(fix.accuracyM, walkingSpeedMps));
    }
    _anchor = fix;
    _checkGapMs = firstCheckMs;
    return _armCheck(fix);
  }

  /// 다음 확인을 예약하고 그다음 간격을 두 배로 늘린다(최대 5분).
  List<PolicyAction> _armCheck(Fix fix) {
    final gap = _checkGapMs;
    _checkGapMs = math.min(gap * 2, stillCheckMs);
    return _arm(_Purpose.check, fix.tMs + gap);
  }

  List<PolicyAction> _onFix(Fix fix, PolicyContext ctx) {
    _awaiting = false;
    _failures = 0;
    _retryUntilMs = null;
    _retryTag = null;
    // 걸음 감지기는 위치를 알릴 때마다(실패는 빼고) 걸음 수를 0부터 다시 센다 — 실행기와 재생기 모두 FixResult를
    // 넘기기 직전에 onFix를 부른다. 그래서 기준 측위 뒤 걸음 수는 측위마다 여기서 이어 모은다.
    _stepsSinceRef += _stepsSinceFix;
    // 오차가 E(최대 50m)보다 큰 측위(GPS 튐)는 견주지도 기준이 되지도 않는다. 보행 중에도 1km 넘게 튀었다 돌아온다(실기기).
    final isRef = fix.accuracyM <= math.min(_budget, vehicleRefMaxAccuracyM);
    final ref = _refFix;
    final steps = _stepsSinceRef;
    final movedWithoutSteps =
        isRef && ref != null && vehicleProbe && _mode != _Mode.vehicle && _movedWithoutSteps(ref, fix, steps);
    // 보폭 학습: 앞 측위부터 이 측위까지 줄곧 보행이었는지와 그사이 걸음 수를, 아래에서 상태가 바뀌기 전에 알린다.
    // 걸음으로 설명되지 않는 이동(탈것)으로 판정될 구간은 보행이 아니다 — 먼저 넘기면 탈것으로 옮긴 거리가 걷는 보폭
    // 표본에 섞였다(곧은 60m 뒤 112m, 각 80걸음이면 1.075m 표본).
    _learner?.onFix(
      fix,
      steps: _stepsSinceFix,
      walkingOnly: _segmentWalking && _mode == _Mode.walking && !movedWithoutSteps,
    );
    _segmentWalking = _mode == _Mode.walking;
    _stepsSinceFix = 0;
    if (isRef) {
      _refFix = fix;
      _stepsSinceRef = 0;
      if (movedWithoutSteps) {
        // 걸음 없이 자리를 옮겼다 — 걸음이 나오지 않는 탈것(버스·지하철)이다. 감지기가 정지·보행(0걸음)을 오가 머문
        // 곳을 거듭 새로 잡아도 놓치지 않게, 5분 확인을 기다리지 않고 측위마다 본다.
        return _becomeVehicle(_speedBetween(ref, fix), fix);
      }
    }
    switch (_purpose) {
      case _Purpose.start:
      case _Purpose.budget:
        // 걸음 수를 쓰지 않는 보행, 정지 억제를 끈 정지·기타 움직임(절제 실험)은 다음 측위 시각을 이 위치 기준으로
        // 다시 잡는다. 기타 움직임의 확인 측위 예약이 걸려 있으면 덮어쓰지 않는다.
        final probing = _armedTag != null && _armedPurpose != _Purpose.budget;
        return _usesWalkingTimer && !probing
            ? _arm(_Purpose.budget, fix.tMs + _waitMs(fix.accuracyM, walkingSpeedMps))
            : const [];
      case _Purpose.stay:
        return _holdAt(fix);
      case _Purpose.check:
        final anchor = _anchor;
        if (anchor != null && _moved(anchor, fix)) {
          // 걸음 없이 자리를 옮겼다 — 걸음이 나오지 않는 탈것(버스·지하철)이다.
          return _becomeVehicle(_speedBetween(anchor, fix), fix);
        }
        _anchor ??= fix;
        return _armCheck(fix);
      case _Purpose.probe1:
        _anchor = fix;
        return _arm(_Purpose.probe2, fix.tMs + probeGapMs);
      case _Purpose.probe2:
        final anchor = _anchor;
        // 두 위치가 서로의 오차보다 멀어야 움직인 것이다. 오차가 큰 두 위치(예: 각 60m)는 가만히 있어도 30초 만에
        // 100m 넘게 떨어져 보여, 속도만 보면 탈것으로 잘못 본다. 탈것 기준은 속도(시속 12km)라 E와 묶지 않는다.
        if (anchor != null && !_within(anchor, fix)) {
          final speed = _speedBetween(anchor, fix);
          if (speed >= vehicleSpeedMps) return _becomeVehicle(speed, fix);
        }
        // 느린 흔들림(폰 만지기 등)은 정지처럼 다룬다.
        return _holdAt(fix);
      case _Purpose.vehicle:
        final previous = _previousVehicleFix;
        final stillSince = _stillSinceMs;
        // 멈춤은 예산(E)이 아니라 오차로 본다: 시속 10km로 기어가는 버스도 13.5초면 E 안이지만 서 있는 것은 아니다.
        final stop = _stopFix;
        final inPlace = stop != null && _within(stop, fix);
        if (!inPlace) _stopFix = fix; // 움직였다: 여기서부터 멈춘 시간을 다시 잰다.
        // GPS가 알린 오차보다 크게 흔들리면 위 기준이 계속 다시 시작된다. 그래서 E 안에 5분 넘게 머무는 것도 멈춘
        // 것으로 본다 — 잘못 본 탈것(실내 GPS 튐)이 13.5초마다 재며 오래 남지 않게 한다.
        final longStop = _longStopFix;
        final nearby = longStop != null && !_moved(longStop, fix);
        if (!nearby) _longStopFix = fix;
        // 감지기 시계만 보면 안 된다: OS 걸음 센서판은 달리는 버스 안에서도 늘 정지라 첫 정류장에서 놓친다.
        final stopped =
            stillSince != null &&
            ((stop != null && inPlace && fix.tMs - math.max(stillSince, stop.tMs) >= vehicleStopMs) ||
                (longStop != null && nearby && fix.tMs - math.max(stillSince, longStop.tMs) >= stillCheckMs));
        if (stopped) {
          // 감지기 정지와 측위상 머묾이 이어졌다 — 탈것에서 내려 멈췄거나 잘못 본 탈것이다.
          _setMode(_Mode.still);
          return _holdAt(fix);
        }
        if (previous != null && fix.tMs > previous.tMs) {
          _vehicleSpeedMps = _speedBetween(previous, fix);
        }
        _previousVehicleFix = fix;
        return _armVehicle(fix);
    }
  }

  List<PolicyAction> _becomeVehicle(double speedMps, Fix fix) {
    _setMode(_Mode.vehicle);
    _vehicleSpeedMps = speedMps;
    _previousVehicleFix = fix;
    _stopFix = fix;
    _longStopFix = fix;
    return _armVehicle(fix);
  }

  /// time_speed 규칙: 지금 오차 + 속도 × 경과 시간이 예산을 넘는 시각에 다시 잰다. 탈것이라 판단한 속도
  /// 하한(시속 12km)을 둬, 신호 대기로 잠깐 멈춘 속도 때문에 너무 오래 쉬지 않게 한다. [vehicleGapMs]를 켜면
  /// 그보다 빨리 깨우지 않는다.
  List<PolicyAction> _armVehicle(Fix fix) => _arm(
    _Purpose.vehicle,
    fix.tMs + math.max(_waitMs(fix.accuracyM, math.max(_vehicleSpeedMps, vehicleSpeedMps)), vehicleGapMs),
  );

  List<PolicyAction> _onFailure(int nowMs) {
    _awaiting = false;
    final delay = retryDelaysMs[math.min(_failures, retryDelaysMs.length - 1)];
    _failures++;
    _retryUntilMs = nowMs + delay;
    _timerSeq++;
    final tag = 'retry#$_timerSeq';
    _retryTag = tag;
    return [WakeAt(tMs: nowMs + delay, tag: tag)];
  }

  List<PolicyAction> _onWakeup(String tag, int nowMs) {
    if (tag == _retryTag) {
      _retryTag = null;
      _retryUntilMs = null;
      return _request(_purpose, nowMs);
    }
    if (tag != _armedTag) return const []; // 상태가 바뀌어 무효가 된 예약
    _armedTag = null;
    return _request(_armedPurpose, nowMs);
  }

  /// 측위를 요청한다. 응답을 기다리는 중이거나 실패 뒤 다시 시도할 시각 전이면 까닭만 바꾸고 기다린다 —
  /// 걸음이 계속 들어와도 지하철 안에서 GPS를 쉬지 않고 켜지 않게 한다.
  List<PolicyAction> _request(_Purpose purpose, int nowMs) {
    _purpose = purpose;
    if (_awaiting) return const [];
    final retryUntil = _retryUntilMs;
    if (retryUntil != null && nowMs < retryUntil) return const [];
    _awaiting = true;
    return const [RequestFix()];
  }

  List<PolicyAction> _arm(_Purpose purpose, int atMs) {
    _timerSeq++;
    final tag = '${purpose.name}#$_timerSeq';
    _armedTag = tag;
    _armedPurpose = purpose;
    return [WakeAt(tMs: atMs, tag: tag)];
  }

  bool get _usesWalkingTimer =>
      (_mode == _Mode.walking && !useSteps) || (!suppressStill && (_mode == _Mode.still || _mode == _Mode.otherMotion));

  /// 걸음 수를 쓰지 않을 때: 걷기 속도로 움직인다고 보고 오차가 예산을 넘는 시각에 깨운다.
  List<PolicyAction> _armWalkingTimer(int nowMs, PolicyContext ctx) {
    final last = ctx.lastFix;
    if (last == null) return _request(_Purpose.budget, nowMs);
    return _arm(_Purpose.budget, last.tMs + _waitMs(last.accuracyM, walkingSpeedMps));
  }

  int _waitMs(double accuracyM, double speedMps) {
    final remainingM = _budget - accuracyM;
    if (remainingM <= 0) return minWaitMs;
    return (remainingM / speedMps * 1000).round().clamp(minWaitMs, maxWaitMs);
  }

  /// 두 위치가 서로의 오차 안에 있다 — 움직였다고 말할 수 없다.
  bool _within(Fix a, Fix b) => haversineMeters(a.lat, a.lng, b.lat, b.lng) <= a.accuracyM + b.accuracyM;

  /// 머문 곳에서 벗어났다: 예산(E)과 두 오차의 합 중 큰 것보다 멀다.
  bool _moved(Fix from, Fix to) =>
      haversineMeters(from.lat, from.lng, to.lat, to.lng) > math.max(_budget, from.accuracyM + to.accuracyM);

  /// 걸음으로 설명되지 않게 자리를 옮겼다: 머문 곳에서 벗어난 것처럼([_moved]) 멀고, 그사이 걸은 거리([steps] ×
  /// 보폭)보다도 E 넘게 멀다. 걸음 수를 쓰지 않는 절제 실험에서는 걸은 거리를 경과 시간 × 걷기 속도로 짐작한다.
  bool _movedWithoutSteps(Fix from, Fix to, int steps) {
    if (!_moved(from, to)) return false;
    final walkedM = useSteps ? steps * strideM : math.max(0, to.tMs - from.tMs) / 1000 * walkingSpeedMps;
    return haversineMeters(from.lat, from.lng, to.lat, to.lng) - walkedM > _budget;
  }

  double _speedBetween(Fix from, Fix to) {
    final seconds = (to.tMs - from.tMs) / 1000;
    if (seconds <= 0) return 0;
    return haversineMeters(from.lat, from.lng, to.lat, to.lng) / seconds;
  }
}
