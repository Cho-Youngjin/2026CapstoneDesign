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
