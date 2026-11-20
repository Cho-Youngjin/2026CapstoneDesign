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

/// 곧게 걸어 표본 하나를 만든다. 곧음을 재려면 구간이 둘(좋은 측위 셋)이어야 하므로 [totalM]m·[steps]걸음·[seconds]초를
/// 두 구간으로 나눈다. 앞 표본의 끝(= 이 사슬의 시작)이 [fromMs]·[startM]이고, 이 표본의 끝 시각을 돌려준다.
int walkSample(StrideLearner l, {required int fromMs, required double startM, required double totalM,
    int steps = 80, int seconds = 46}) {
  walkStraight(l, from: fromMs, startM: startM, legs: 2, legM: totalM / 2, steps: steps ~/ 2, seconds: seconds ~/ 2);
  return fromMs + seconds * 1000;
}

void main() {
  test('표본이 셋 모이기 전에는 초기값을 쓰고, 곧은 사슬마다 직선거리 ÷ 걸음 수를 표본으로 받는다', () {
    final l = StrideLearner(initialM: 0.75);
    l.onFix(at(0, 0), steps: 0, walkingOnly: false); // 사슬 시작
    var t = walkSample(l, fromMs: 0, startM: 0, totalM: 60); // 60m ÷ 80걸음 = 0.75
    expect((l.samples, l.strideM), (1, 0.75));
    t = walkSample(l, fromMs: t, startM: 60, totalM: 56); // 0.70
    expect((l.samples, l.strideM), (2, 0.75)); // 둘이면 분위수(0.7375)가 아니라 아직 초기값이다
    walkSample(l, fromMs: t, startM: 116, totalM: 64); // 0.80
    expect(l.samples, 3);
    // 0.70·0.75·0.80의 75% 분위수(선형 보간): 0.75 + 0.5 × 0.05
    expect(l.strideM, closeTo(0.775, 1e-9));
    final median = StrideLearner(quantile: 0.5);
    median.onFix(at(0, 0), steps: 0, walkingOnly: false);
    t = walkSample(median, fromMs: 0, startM: 0, totalM: 56);
    t = walkSample(median, fromMs: t, startM: 56, totalM: 60);
    walkSample(median, fromMs: t, startM: 116, totalM: 64);
    expect(median.strideM, closeTo(0.75, 1e-9));
  });

  test('초기값은 생성자에 준 값이다 — 평가에서 쓰는 0.6·0.9도 표본이 둘이면 그대로, 셋이 모이면 표본으로 바뀐다', () {
    for (final initialM in [0.6, 0.9]) {
      final l = StrideLearner(initialM: initialM);
      expect(l.strideM, initialM);
      l.onFix(at(0, 0), steps: 0, walkingOnly: false);
      var t = walkSample(l, fromMs: 0, startM: 0, totalM: 60); // 0.75
      t = walkSample(l, fromMs: t, startM: 60, totalM: 60);
      expect((l.samples, l.strideM), (2, initialM)); // minSamples가 3이라 둘로는 아직 못 배운다
      walkSample(l, fromMs: t, startM: 120, totalM: 60);
      expect(l.strideM, closeTo(0.75, 1e-9));
      l.reset();
      expect((l.samples, l.strideM), (0, initialM));
    }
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

  test('구간이 하나(좋은 측위 둘)뿐이면 곧음을 잴 수 없어 표본을 내지 않는다 — 꺾임은 다음 측위에서 드러난다', () {
    final l = StrideLearner();
    l.onFix(at(0, 0), steps: 0, walkingOnly: false);
    // 북쪽 60m 뒤 동쪽 60m를 한 구간으로 본 측위: 직선 85m ÷ 160걸음 = 0.53. 구간이 하나면 꺾은선 = 직선이라 곧음 비가
    // 언제나 1이어서 이 표본을 거를 수 없다
    l.onFix(at(120000, 60, eastM: 60), steps: 160, walkingOnly: true);
    expect(l.samples, 0);
    // 같은 방향으로 한 구간 더: 이제 꺾은선(145m)이 직선(134m)보다 길어 0.93 < 0.95로 버려진다
    l.onFix(at(180000, 60, eastM: 120), steps: 80, walkingOnly: true);
    expect(l.samples, 0);
  });

  test('사슬 안에서 꺾였으면(직선거리 ÷ 꺾은선 < 0.95) 표본을 버린다 — 직선거리는 걸은 길이보다 짧다', () {
    final l = StrideLearner();
    l.onFix(at(0, 0), steps: 0, walkingOnly: false);
    l.onFix(at(30000, 40), steps: 55, walkingOnly: true);
    l.onFix(at(60000, 40, eastM: 40), steps: 55, walkingOnly: true); // 직선 56.6m ÷ 꺾은선 80m = 0.71
    expect(l.samples, 0);
  });

  test('마지막 좋은 측위 뒤 걸음이 180(3 × 60)을 넘으면 사슬을 끊는다 — 안 보이는 긴 구간은 꺾임을 숨긴다', () {
    // 첫 구간(30m·40걸음) 뒤 오차 큰 측위를 건너뛰고 다음 좋은 측위까지 [gapSteps]걸음: 총 165m.
    StrideLearner skipBad(int gapSteps) {
      final l = StrideLearner();
      l.onFix(at(0, 0), steps: 0, walkingOnly: false);
      l.onFix(at(30000, 30), steps: 40, walkingOnly: true);
      l.onFix(at(80000, 100, accuracyM: 35), steps: gapSteps ~/ 2, walkingOnly: true); // 걸음만 이어 모은다
      l.onFix(at(135000, 165), steps: gapSteps - gapSteps ~/ 2, walkingOnly: true);
      return l;
    }

    expect(skipBad(180).samples, 1); // 총 220걸음 → 165 ÷ 220 = 0.75. 180걸음까지는 잇는다
    expect(skipBad(181).samples, 0); // 181걸음이면 끊고 이 측위에서 다시 시작한다(끊지 않았다면 표본 0.747이 나온다)
    // 오차 큰 측위가 없어도 같다: 좋은 측위 사이 한 구간이 181걸음이면 끊는다
    final single = StrideLearner();
    single.onFix(at(0, 0), steps: 0, walkingOnly: false);
    single.onFix(at(30000, 30), steps: 40, walkingOnly: true);
    single.onFix(at(135000, 165), steps: 181, walkingOnly: true);
    expect(single.samples, 0);
  });

  test('180걸음 상한으로 끊은 자리가 좋은 측위이면 새 사슬이 거기서 시작한다 — 이어 걸은 두 구간이 바로 표본이 된다', () {
    final l = StrideLearner();
    l.onFix(at(0, 0), steps: 0, walkingOnly: false);
    l.onFix(at(30000, 30), steps: 40, walkingOnly: true);
    l.onFix(at(135000, 165), steps: 181, walkingOnly: true); // 끊는다: 표본은 없고 새 사슬의 시작은 이 측위(165m)
    expect(l.samples, 0);
    l.onFix(at(165000, 195), steps: 40, walkingOnly: true);
    // 60m·80걸음(0.75). 끊은 측위를 시작으로 삼지 않았다면(사슬 없음) 다음 측위가 시작이 되어 구간이 하나뿐이다
    l.onFix(at(195000, 225), steps: 40, walkingOnly: true);
    expect(l.samples, 1);
  });

  test('보행만 이어지지 않은 구간은 사슬을 잇지 못한다 — 그 측위에서 다시 시작한다', () {
    final l = StrideLearner();
    l.onFix(at(0, 0), steps: 0, walkingOnly: false);
    l.onFix(at(30000, 30), steps: 40, walkingOnly: true);
    l.onFix(at(60000, 60), steps: 40, walkingOnly: false); // 사이에 멈춤·탈것: 60m·80걸음이지만 표본이 아니다
    expect(l.samples, 0);
    l.onFix(at(90000, 90), steps: 40, walkingOnly: true); // 새 사슬의 첫 구간일 뿐
    expect(l.samples, 0);
  });

  test('빠른 이동은 표본이 아니다 — 직선거리 ÷ 시간이 2.5m/s를 넘는다', () {
    final l = StrideLearner();
    l.onFix(at(0, 0), steps: 0, walkingOnly: false);
    l.onFix(at(5000, 50), steps: 65, walkingOnly: true);
    l.onFix(at(10000, 100), steps: 65, walkingOnly: true); // 100m를 10초(10m/s)에 130걸음(0.77m): 걷기가 아니다
    expect(l.samples, 0);
  });

  test('그럴듯하지 않은 보폭(0.4m 미만·1.4m 초과)은 표본이 되지 않는다', () {
    final far = StrideLearner();
    far.onFix(at(0, 0), steps: 0, walkingOnly: false);
    walkStraight(far, from: 0, startM: 0, legs: 2, legM: 50, steps: 30, seconds: 50); // 100m ÷ 60걸음 = 1.67m
    expect(far.samples, 0);
    final near = StrideLearner();
    near.onFix(at(0, 0), steps: 0, walkingOnly: false);
    walkStraight(near, from: 0, startM: 0, legs: 2, legM: 30, steps: 80, seconds: 30); // 60m ÷ 160걸음 = 0.375m
    expect(near.samples, 0);
  });

  test('오차가 큰 측위는 끝점이 되지 못하고 걸음은 다음 좋은 측위로 이어 모은다', () {
    final l = StrideLearner();
    l.onFix(at(0, 0), steps: 0, walkingOnly: false);
    l.onFix(at(25000, 20), steps: 27, walkingOnly: true);
    l.onFix(at(50000, 40, accuracyM: 35), steps: 27, walkingOnly: true); // 끝점이 못 되고 걸음만 쌓인다
    expect(l.samples, 0);
    l.onFix(at(75000, 60), steps: 26, walkingOnly: true); // 60m ÷ 80걸음(걸음을 버렸다면 53걸음이라 표본이 안 난다)
    expect(l.samples, 1);
    // 두 끝 오차가 크면 직선거리도 더 길어야 한다: 3 × (18 + 18) = 108m > 60m
    final noisy = StrideLearner()
      ..onFix(at(0, 0, accuracyM: 18), steps: 0, walkingOnly: false)
      ..onFix(at(45000, 30), steps: 40, walkingOnly: true)
      ..onFix(at(90000, 60, accuracyM: 18), steps: 40, walkingOnly: true);
    expect(noisy.samples, 0);
    noisy.onFix(at(135000, 120), steps: 80, walkingOnly: true); // 시작 18 + 끝 5 → 69m ≤ 120m: 이제 표본
    expect(noisy.samples, 1);
  });

  for (final accuracyM in [25.0, double.nan]) {
    test('오차가 20m를 넘거나 NaN인 측위는 사슬의 끝점이 되지 못한다 (오차 $accuracyM)', () {
      final l = StrideLearner();
      l.onFix(at(0, 0), steps: 0, walkingOnly: false);
      l.onFix(at(45000, 65), steps: 87, walkingOnly: true);
      // 이 측위가 끝점이었다면 130m ÷ 175걸음 = 0.743 표본이 났을 것이다
      l.onFix(at(90000, 130, accuracyM: accuracyM), steps: 88, walkingOnly: true);
      expect(l.samples, 0);
      l.onFix(at(100000, 135), steps: 0, walkingOnly: true); // 건너뛴 측위의 걸음 88개를 이어 받아 135m ÷ 175걸음
      expect(l.samples, 1);
    });
  }

  test('보행이 끊긴 자리의 측위 오차가 21m이면 새 사슬의 시작이 되지 못한다 — 처음 좋은 측위에서 시작한다', () {
    final l = StrideLearner();
    l.onFix(at(0, 0), steps: 0, walkingOnly: false);
    l.onFix(at(60000, 0, accuracyM: 21), steps: 5, walkingOnly: false); // 멈춤 뒤 측위: 오차 21m
    l.onFix(at(100000, 40), steps: 53, walkingOnly: true);
    // 80m·107걸음(0.748): 21m 오차 측위가 시작이었다면 80 ≥ 3 × (21 + 5) = 78m라 여기서 표본이 났을 것이다
    l.onFix(at(160000, 80), steps: 54, walkingOnly: true);
    expect(l.samples, 0);
    l.onFix(at(220000, 120), steps: 53, walkingOnly: true); // 시작은 40m 측위: 80m·107걸음
    expect(l.samples, 1);
  });

  test('추정은 0.5~1.2m로 묶는다', () {
    final short = StrideLearner(quantile: 1);
    short.onFix(at(0, 0), steps: 0, walkingOnly: false);
    var t = 0;
    for (var k = 0; k < 3; k++) {
      t = walkSample(short, fromMs: t, startM: k * 60.0, totalM: 60, steps: 140, seconds: 60); // 0.43m
    }
    expect(short.strideM, StrideLearner.minM);
    final long = StrideLearner(quantile: 1);
    long.onFix(at(0, 0), steps: 0, walkingOnly: false);
    t = 0;
    for (var k = 0; k < 3; k++) {
      t = walkSample(long, fromMs: t, startM: k * 78.0, totalM: 78, steps: 60, seconds: 60); // 1.3m
    }
    expect(long.strideM, StrideLearner.maxM);
  });

  test('최근 15개 표본만 본다', () {
    final l = StrideLearner(quantile: 1);
    l.onFix(at(0, 0), steps: 0, walkingOnly: false);
    var north = 0.0;
    var t = 0;
    for (var k = 1; k <= 20; k++) {
      final totalM = k <= 5 ? 72.0 : 60.0; // 처음 5개는 0.9m, 뒤 15개는 0.75m
      t = walkSample(l, fromMs: t, startM: north, totalM: totalM);
      north += totalM;
    }
    expect(l.samples, 20);
    expect(l.strideM, closeTo(0.75, 1e-9)); // 0.9m 표본은 창 밖으로 밀려났다
  });

  test('창은 정확히 15개다 — 열다섯째까지는 맨 처음 표본이 남고 열여섯째에 밀려난다', () {
    final l = StrideLearner(quantile: 1);
    l.onFix(at(0, 0), steps: 0, walkingOnly: false);
    var north = 0.0;
    var t = 0;
    for (var k = 1; k <= 16; k++) {
      final totalM = k == 1 ? 72.0 : 60.0; // 맨 처음 하나만 0.9m, 나머지는 0.75m
      t = walkSample(l, fromMs: t, startM: north, totalM: totalM);
      north += totalM;
      if (k == 15) {
        expect(l.samples, 15);
        expect(l.strideM, closeTo(0.9, 1e-9)); // 창이 15보다 작으면 여기서 이미 밀려났다
      }
    }
    expect(l.samples, 16);
    expect(l.strideM, closeTo(0.75, 1e-9)); // 창이 15보다 크면 아직 0.9m가 남는다
  });

  test('reset은 표본과 사슬을 지우고, 분위수는 (0, 1]만 받는다', () {
    final l = StrideLearner();
    l.onFix(at(0, 0), steps: 0, walkingOnly: false);
    walkSample(l, fromMs: 0, startM: 0, totalM: 60);
    l.reset(); // 표본 하나를 낸 뒤라 60m 측위에서 이어지던 사슬이 있었다
    expect((l.samples, l.strideM), (0, 0.75));
    l.onFix(at(76000, 90), steps: 40, walkingOnly: true); // 사슬이 없어 여기서 시작
    l.onFix(at(106000, 120), steps: 40, walkingOnly: true); // 새 사슬의 첫 구간일 뿐(지워지지 않았다면 60m·80걸음 표본이 난다)
    expect(l.samples, 0);
    expect(() => StrideLearner(quantile: 0), throwsArgumentError);
    expect(() => StrideLearner(quantile: 1.5), throwsArgumentError);
  });
}
