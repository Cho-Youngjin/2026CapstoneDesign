import 'dart:math' as math;

import '../geo.dart';
import '../model/fix.dart';

/// 걸음 하나당 거리(보폭)를 정책이 스스로 잰 측위로 배운다(2026-11-21 개인 보폭 학습 설계).
///
/// 보행만 이어진 좋은 측위들의 사슬에서 '처음~끝 직선거리 ÷ 그사이 걸음 수'를 표본으로 삼는다. 직선거리는 실제로 걸은
/// 길이보다 짧아(굽은 길) 그대로 쓰면 보폭이 작게 나오고, 작은 보폭은 예산 E를 늦게 넘겨 측위가 줄고 오차가 커진다.
/// 그래서 (1) 사슬이 거의 곧을 때(처음~끝 직선거리 ÷ 측위 사이 꺾은선 길이 ≥ [minStraightness])만 — 이 비는 구간이 둘
/// 이상([minLegs])이어야 잴 수 있고, 안 보이는 구간이 [maxGapSteps]걸음을 넘으면 사슬을 끊는다 —, (2) 측위 오차가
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

  /// 표본 하나에 필요한 사슬 구간 수(좋은 측위 사이의 구간). 구간이 하나(좋은 측위 둘)뿐이면 꺾은선과 직선거리가 같아
  /// 곧음 비가 언제나 1이라 아무것도 걸러내지 못한다. 구간이 둘 이상이어야(좋은 측위 셋) 중간 측위로 꺾임을 잴 수 있다.
  static const minLegs = 2;

  /// 마지막 좋은 측위 뒤 걸음이 이보다 많으면 사슬을 끊고 이 측위에서 다시 시작한다. 측위를 건너뛴 긴 구간(오차가 큰 측위를
  /// 이어 모은 경우 포함)은 그 안에서 꺾여도 보이지 않아 곧음 검사가 힘을 잃기 때문이다. 3 × [minSteps](180걸음, 약 135m)로
  /// 잡았다: E 100m의 보행 측위 간격(약 127걸음·95m)은 그대로 쓰고, 그 두 배 가까이 안 보이는 구간은 믿지 않는다.
  static const maxGapSteps = 3 * minSteps;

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

  /// 지금 사슬의 처음·마지막 좋은 측위, 그사이 걸음 수·구간 수와 측위 사이 꺾은선 길이. 처음이 null이면 사슬이 없다.
  Fix? _start;
  Fix? _last;
  int _steps = 0;
  int _legs = 0;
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
    _legs = 0;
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
    if (_pending > maxGapSteps) {
      _restart(fix); // 안 보이는 구간이 너무 길다: 그 안의 꺾임을 알 수 없으니 이 측위에서 다시 시작한다
      return;
    }
    if (!_isGood(fix)) return;
    _pathM += haversineMeters(last.lat, last.lng, fix.lat, fix.lng);
    _steps += _pending;
    _legs++;
    _pending = 0;
    _last = fix;
    final baselineM = haversineMeters(start.lat, start.lng, fix.lat, fix.lng);
    if (_legs < minLegs ||
        _steps < minSteps ||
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

  /// 사슬의 끝점이 될 수 있는 측위인가. 오차가 NaN이면 비교가 거짓이라 나쁜 측위로 본다(어디서나 같은 판정을 쓴다).
  static bool _isGood(Fix fix) => fix.accuracyM <= maxAccuracyM;

  void _restart(Fix fix) {
    final good = _isGood(fix);
    _start = good ? fix : null;
    _last = good ? fix : null;
    _steps = 0;
    _legs = 0;
    _pathM = 0;
    _pending = 0;
  }
}
