import 'dart:math' as math;

import '../events/policy_action.dart';
import '../events/policy_event.dart';
import '../geo.dart';
import '../model/fix.dart';
import 'collection_policy.dart';
import 'stride_learner.dart';

/// Q-학습으로 배운 표 하나(research/analysis/qlearn.py가 q_tables.dart로 만든다).
class QTable {
  const QTable({
    required this.variant,
    required this.lam,
    required this.waitsS,
    required this.budgetsM,
    required this.actions,
    this.extra = const [],
    this.retry = false,
  });

  /// 실패가 이어지는 동안에도 실패 응답 뒤 [QTablePolicy.retrySteps]걸음을 걸으면 다시 잰다(안전장치, 2026-12-01).
  /// 없으면 실패 중엔 대기만 써서, 두 번 실패 뒤 600초 대기를 고르면 지하철에서 내려 걷는 10분을 재지 않았다.
  final bool retry;

  /// 보폭 변형: none(걸음을 안 쓴다), fixed(0.75m), learned([StrideLearner]).
  final String variant;

  /// 학습 때 쓴 배터리 비중 λ(보상 = −경로 오차 − λ × 측위 소모).
  final double lam;

  /// 행동 = (최대 대기, 걸음 예산). 행동 번호 i는 대기 waitsS[i ~/ 예산 수], 예산 budgetsM[i % 예산 수]다.
  /// 예산이 무한대면 걸음으로 깨우지 않는다.
  final List<int> waitsS;
  final List<double> budgetsM;

  /// 상태마다 고른 행동 번호. 상태 수는 기본 144칸 × [extra] 특징 칸 수다.
  final List<int> actions;

  /// 기본 상태 뒤에 곱해 붙인 특징(학습 추가, 2026-12-01 밤). 지금은 since(마지막 성공 측위 뒤 경과 시간: 1분·5분·15분
  /// 경계로 4칸 — 실패가 이어지는 지하철·실내를 구분)만 쓴다.
  final List<String> extra;

  /// 특징마다 칸 수. 연구 시뮬레이터(EXTRA_SIZES)와 같다.
  static const extraSizes = {'since': 4};

  int get stateCount => extra.fold(QTablePolicy.stateCount, (n, e) => n * (extraSizes[e] ?? 0));

  /// 서버가 내려준 표(JSON)를 읽는다(2026-12-11, 서버 배포 1단계). 걸음 예산 무한대는 JSON에 숫자로 쓸 수 없어 null로 온다.
  /// 모양 검사(상태 수·행동 번호)는 QTableBundle이 한다.
  factory QTable.fromJson(Map<String, Object?> json) => QTable(
        variant: json['variant'] as String,
        lam: (json['lam'] as num).toDouble(),
        waitsS: [for (final w in json['waitsS'] as List) (w as num).toInt()],
        budgetsM: [for (final b in json['budgetsM'] as List) b == null ? double.infinity : (b as num).toDouble()],
        actions: [for (final a in json['actions'] as List) (a as num).toInt()],
        extra: [for (final e in (json['extra'] as List?) ?? const []) e as String],
        retry: json['retry'] as bool? ?? false,
      );

  Map<String, Object?> toJson() => {
        'variant': variant,
        'lam': lam,
        'waitsS': waitsS,
        'budgetsM': [for (final b in budgetsM) b.isInfinite ? null : b],
        'actions': actions,
        'extra': extra,
        'retry': retry,
      };
}

/// 배운 표를 따르는 수집 정책(2026-12-01, 교수님 피드백: 룰 기반 → 학습). 규칙은 연구 시뮬레이터
/// (research/analysis/qlearn.py)와 한 줄씩 같아야 한다 — 거기서 배운 표를 여기서 그대로 쓰기 때문이다.
///
/// - 측위 응답(성공·실패)마다 상태를 보고 표에서 행동을 꺼낸다.
/// - 상태: 최근 60초 걸음 수 구간 × 걸음으로 설명되지 않는 속도 구간(마지막 두 측위 사이 거리 − 그사이 걸음 × 보폭,
///   ÷ 시간) × 마지막 측위 오차 구간 × 연속 실패 수(0·1·2+).
/// - 행동: 응답 시각부터 대기 w 뒤에 잰다. 그 전에 '마지막 측위 오차 + 그 뒤 걸음 × 보폭 > 예산 b'가 되면 그때 잰다
///   (마지막 측위 뒤 5초 안에는 재지 않는다). 실패가 이어지는 동안은 대기만 쓴다.
class QTablePolicy implements CollectionPolicy, ReportsState, ReportsStats {
  QTablePolicy({required this.name, required this.table, this.lowName, this.lowTable})
      : _learner = table.variant == 'learned' ? StrideLearner() : null {
    for (final t in [table, ?lowTable]) {
      for (final e in t.extra) {
        if (!QTable.extraSizes.containsKey(e)) throw ArgumentError('모르는 Q 표 특징: $e');
      }
      if (t.actions.length != t.stateCount) {
        throw ArgumentError('Q 표의 상태 수가 ${t.stateCount}가 아닙니다: ${t.actions.length}');
      }
    }
    if (lowTable != null && (lowTable!.variant != table.variant || lowTable!.waitsS.length != table.waitsS.length ||
        lowTable!.budgetsM.length != table.budgetsM.length || lowTable!.extra.join(',') != table.extra.join(',') ||
        lowTable!.retry != table.retry)) {
      throw ArgumentError('배터리 부족 표는 기본 표와 변형·행동 모양이 같아야 합니다');
    }
  }

  final String name;
  final QTable table;

  /// 배터리가 [lowBatteryPct] 미만일 때 쓰는 표(보통 λ를 크게 두고 배운 표 — 측위를 더 아낀다). 없으면 늘 [table].
  final String? lowName;
  final QTable? lowTable;

  static const lowBatteryPct = 20;
  bool _lowBattery = false;

  QTable get _active => _lowBattery && lowTable != null ? lowTable! : table;
  final StrideLearner? _learner;

  static const stateCount = 4 * 4 * 3 * 3;
  static const strideM = 0.75;
  static const minGapMs = 5000;
  static const cadenceWindowMs = 60000;
  static const cadenceEdges = [1.0, 21.0, 81.0];
  static const speedEdges = [0.5, 3.0, 8.0];
  static const accuracyEdges = [10.0, 25.0];
  static const sinceEdges = [60.0, 300.0, 900.0];

  /// [QTable.retry] 걸음 수: 가장 작은 걸음 예산 35m ÷ 0.75m의 올림(연구 시뮬레이터 RETRY_STEPS와 같다).
  static const retrySteps = 47;

  /// 마지막 응답(성공·실패) 시각. retry는 실패 응답 뒤 5초 안에는 다시 재지 않는다.
  int _lastResultMs = 0;

  bool get _useSteps => table.variant != 'none';

  /// (시각, 누적 걸음) 기록. 60초 전 누적값을 찾으려고 최근 것만 남긴다.
  final _history = <(int, int)>[];
  int _total = 0;

  Fix? _prevFix;
  Fix? _lastFix;
  int _totalAtPrevFix = 0;
  int _totalAtLastFix = 0;
  int _failures = 0;
  bool _awaiting = false;
  int _state = 0;

  /// 지금 유효한 깨우기 예약. 걸음 예산으로 먼저 재면 지워서 늦게 오는 대기 깨우기를 무시한다.
  String? _armedTag;
  int _seq = 0;

  /// 걸음 예산 목표(누적 걸음). null이면 걸음으로 깨우지 않는다.
  int? _stepTarget;

  @override
  String get id => 'q_table';

  @override
  Map<String, Object> get params => {'table': name, 'table_low': ?lowName};

  /// fixes.csv `state`에 남기는 이동 상태. 서버 복원은 `vehicle`인 측위만 탈것 구간으로 나눠 도로에 맞추므로(Waypoint)
  /// 표 칸 번호가 아니라 step_budget과 같은 이름을 쓴다(2026-12-01). 걸음으로 설명되지 않는 속도가 [vehicleSpeedMps]
  /// 이상이면 vehicle(실패가 이어지는 동안은 마지막 값 유지 — 지하철), 아니면 최근 60초 걸음이 [walkingCadence] 이상이면
  /// walking, 나머지는 still이다. 표 칸 번호는 [tableState]로 본다.
  @override
  String get stateLabel => _label;

  /// 마지막으로 표에서 찾은 상태(칸 번호).
  int get tableState => _state;

  static const vehicleSpeedMps = 3.0;
  static const walkingCadence = 21.0;
  String _label = 'unknown';

  @override
  Map<String, Object> get stats {
    final learner = _learner;
    if (learner == null) return const {};
    return {'stride_learned_m': learner.strideM, 'stride_samples': learner.samples};
  }

  double get _stride => _learner?.strideM ?? strideM;

  @override
  List<PolicyAction> onStart(PolicyContext ctx) {
    _history.clear();
    _total = 0;
    _prevFix = null;
    _lastFix = null;
    _totalAtPrevFix = 0;
    _totalAtLastFix = 0;
    _failures = 0;
    _state = 0;
    _label = 'unknown';
    _armedTag = null;
    _stepTarget = null;
    _learner?.reset();
    _lowBattery = false;
    _awaiting = true;
    return const [RequestFix()];
  }

  @override
  List<PolicyAction> onEvent(PolicyEvent event, PolicyContext ctx) {
    switch (event) {
      case StepUpdate(:final totalSteps):
        return _onSteps(totalSteps, event.tMs);
      case FixResult(:final fix):
        return _onResult(fix, event.tMs);
      case Wakeup(:final tag):
        if (tag != _armedTag) return const [];
        return _request();
      case BatteryLevel(:final pct):
        _lowBattery = pct < lowBatteryPct;
        return const [];
      default:
        return const [];
    }
  }

  /// 시각 [tMs]까지 알려진 누적 걸음(그 시각과 같은 기록 포함).
  int _totalAt(int tMs) {
    for (var i = _history.length - 1; i >= 0; i--) {
      if (_history[i].$1 <= tMs) return _history[i].$2;
    }
    return 0;
  }

  List<PolicyAction> _onSteps(int totalSteps, int nowMs) {
    _total = totalSteps;
    _history.add((nowMs, totalSteps));
    // 60초 창의 바깥 기록은 창 시작 직전 하나만 남긴다.
    while (_history.length > 1 && _history[1].$1 <= nowMs - 2 * cadenceWindowMs) {
      _history.removeAt(0);
    }
    final target = _stepTarget;
    if (target == null || _awaiting || totalSteps < target) return const [];
    _stepTarget = null;
    // 실패 중 retry는 실패 응답 뒤 5초, 그 밖은 마지막 성공 측위 뒤 5초가 하한이다.
    final floor = _failures > 0 ? _lastResultMs : _lastFix!.tMs;
    return _requestAt(math.max(nowMs, floor + minGapMs), nowMs);
  }

  List<PolicyAction> _onResult(Fix? fix, int nowMs) {
    _awaiting = false;
    _lastResultMs = nowMs;
    if (fix != null) {
      final last = _lastFix;
      final totalNow = _totalAt(nowMs);
      if (last != null && _learner != null) {
        final steps = totalNow - _totalAtLastFix;
        final secs = math.max((nowMs - last.tMs) / 1000, 1.0);
        _learner.onFix(fix, steps: steps, walkingOnly: _failures == 0 && steps / secs >= 1.2);
      }
      _prevFix = last;
      _totalAtPrevFix = _totalAtLastFix;
      _lastFix = fix;
      _totalAtLastFix = totalNow;
      _failures = 0;
    } else {
      _failures++;
    }
    _state = _features(nowMs);
    final active = _active;
    final action = active.actions[_state];
    final nb = active.budgetsM.length;
    final waitMs = active.waitsS[action ~/ nb] * 1000;
    final budget = active.budgetsM[action % nb];
    _stepTarget = null;
    final actions = <PolicyAction>[..._arm(nowMs + waitMs)];
    final last = _lastFix;
    if (active.retry && _useSteps && _failures > 0) {
      // 안전장치: 실패 응답 때 알던 누적 걸음에서 retrySteps를 더 걸으면 대기보다 먼저 다시 잰다.
      _stepTarget = _total + retrySteps;
      return actions;
    }
    if (budget.isFinite && _useSteps && _failures == 0 && last != null) {
      final need = budget - last.accuracyM;
      final stepsNeeded = need > 0 ? math.max((need / _stride).floor() + 1, 1) : 1;
      final target = _totalAtLastFix + stepsNeeded;
      if (_total >= target) {
        // 응답을 기다리는 동안 이미 예산을 넘었다: 지금(마지막 측위 뒤 5초 전이면 그때) 잰다.
        return _requestAt(math.max(nowMs, last.tMs + minGapMs), nowMs);
      }
      _stepTarget = target;
    }
    return actions;
  }

  int _features(int nowMs) {
    final cadence = _useSteps ? (_totalAt(nowMs) - _totalAt(nowMs - cadenceWindowMs)).toDouble() : 0.0;
    var speed = 0.0;
    final a = _prevFix;
    final b = _lastFix;
    if (a != null && b != null) {
      final dt = math.max((b.tMs - a.tMs) / 1000, 1.0);
      final dist = haversineMeters(a.lat, a.lng, b.lat, b.lng);
      final walked = _useSteps ? (_totalAtLastFix - _totalAtPrevFix) * _stride : 0.0;
      speed = math.max(dist - walked, 0.0) / dt;
    }
    final accuracy = b?.accuracyM ?? 99.0;
    _label = speed >= vehicleSpeedMps
        ? 'vehicle'
        : cadence >= walkingCadence
            ? 'walking'
            : 'still';
    int s = ((_bucket(cadence, cadenceEdges) * 4 + _bucket(speed, speedEdges)) * 3 + _bucket(accuracy, accuracyEdges)) *
            3 +
        math.min(_failures, 2);
    for (final e in table.extra) {
      // 지금은 since뿐이다(생성자가 모르는 특징을 거절한다).
      final sinceS = b == null ? 1e9 : (nowMs - b.tMs) / 1000;
      s = s * QTable.extraSizes[e]! + _bucket(sinceS, sinceEdges);
    }
    return s;
  }

  /// 경계값 이하인 경계 수(파이썬 numpy.searchsorted(side='right')와 같다).
  static int _bucket(double value, List<double> edges) => edges.where((e) => e <= value).length;

  List<PolicyAction> _requestAt(int atMs, int nowMs) {
    if (atMs <= nowMs) return _request();
    return _arm(atMs);
  }

  List<PolicyAction> _request() {
    _armedTag = null;
    _stepTarget = null;
    if (_awaiting) return const [];
    _awaiting = true;
    return const [RequestFix()];
  }

  List<PolicyAction> _arm(int atMs) {
    _seq++;
    final tag = 'q#$_seq';
    _armedTag = tag;
    return [WakeAt(tMs: atMs, tag: tag)];
  }
}
