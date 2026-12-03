import 'package:footstep_core/footstep_core.dart';
import 'package:test/test.dart';

void main() {
  test('설계 문서 5-3의 정책 id로 정책을 만든다', () {
    expect(policyIds, [
      'hourly', 'fixed_30s', 'fixed_1m', 'fixed_5m', 'continuous_10m',
      'speed_adaptive', 'time_speed', 'time_speed_still', 'still_suppress', 'activity_gated', 'step_trigger',
      'step_budget', 'q_table',
    ]);
    for (final id in policyIds) {
      // q_table은 배운 표 이름이 있어야 만든다(기본 표를 두지 않는다 — 어느 표인지 결과에 늘 남기려고).
      final params = id == 'q_table' ? {'table': qTables.keys.first} : const <String, String>{};
      expect(createPolicy(id, params).id, id);
    }
    expect(createPolicy('hourly').params, {'interval_s': 3600});
    expect(createPolicy('fixed_5m').params, {'interval_s': 300});
  });

  test('파라미터를 받는 정책은 값을 바꿀 수 있다', () {
    expect(createPolicy('time_speed', {'e_m': '25'}).params, {'e_m': 25.0});
    final gated = createPolicy('time_speed_still', {'e_m': '25'}) as TimeSpeedPolicy;
    expect((gated.id, gated.stillGate), ('time_speed_still', true));
    expect(gated.params, {'e_m': 25.0});
    expect((createPolicy('time_speed') as TimeSpeedPolicy).stillGate, isFalse);
    expect(createPolicy('still_suppress', {'interval_s': '120'}).params,
        {'interval_s': 120, 'verify_s': 300});
    expect(createPolicy('still_suppress', {'verify_s': '600'}).params, {'interval_s': 60, 'verify_s': 600});
  });

  test('step_trigger는 E·보폭으로 측위 사이 걸음 수를 정한다', () {
    final p = createPolicy('step_trigger') as StepTriggerPolicy;
    expect(p.params, {'e_m': 50.0, 'stride_m': 0.75});
    expect(p.stepsPerFix, 67);
    expect((createPolicy('step_trigger', {'e_m': '25'}) as StepTriggerPolicy).stepsPerFix, 34);
    expect(() => createPolicy('step_trigger', {'use_steps': 'false'}), throwsArgumentError);
  });

  test('제안 정책 step_budget은 E·보폭과 절제 실험 스위치를 받는다', () {
    expect(createPolicy('step_budget', {'e_m': '25', 'use_steps': 'false', 'vehicle_probe': '0'}).params, {
      'e_m': 25.0,
      'stride_m': 0.75,
      'use_steps': false,
      'suppress_still': true,
      'vehicle_probe': false,
      'first_check_s': 60,
    });
    expect(createPolicy('step_budget', {'use_steps': 'true', 'suppress_still': '1', 'vehicle_probe': 'false'}).params, {
      'e_m': 50.0,
      'stride_m': 0.75,
      'use_steps': true,
      'suppress_still': true,
      'vehicle_probe': false,
      'first_check_s': 60,
    });
    expect((createPolicy('step_budget', {'first_check_s': '300'}) as StepBudgetPolicy).firstCheckMs, 300000);
    // 탈것 최소 간격: 주면 켜지고 params에 남는다. 안 주면 꺼져 있고 params(summary.json)는 이전과 같다.
    final gap = createPolicy('step_budget', {'vehicle_gap_s': '30'}) as StepBudgetPolicy;
    expect(gap.vehicleGapMs, 30000);
    expect(gap.params['vehicle_gap_s'], 30);
    expect((createPolicy('step_budget') as StepBudgetPolicy).vehicleGapMs, 0);
    expect(createPolicy('step_budget').params.containsKey('vehicle_gap_s'), isFalse);
    expect(() => createPolicy('step_budget', {'vehicle_gap_s': '0'}), throwsArgumentError);
    expect(() => createPolicy('step_budget', {'use_steps': 'no'}), throwsArgumentError);
    expect(() => createPolicy('step_budget', {'e_m': '0'}), throwsArgumentError);
  });

  test('모르는 정책·파라미터·잘못된 숫자는 ArgumentError다', () {
    expect(() => createPolicy('nope'), throwsArgumentError);
    expect(() => createPolicy('fixed_1m', {'e_m': '25'}), throwsArgumentError);
    expect(() => createPolicy('time_speed', {'e_m': 'abc'}), throwsArgumentError);
    expect(() => createPolicy('time_speed', {'e_m': '-5'}), throwsArgumentError);
  });

  test('NaN·Infinity 파라미터는 ArgumentError다', () {
    expect(() => createPolicy('time_speed', {'e_m': 'NaN'}), throwsArgumentError);
    expect(() => createPolicy('time_speed', {'e_m': 'Infinity'}), throwsArgumentError);
    expect(() => createPolicy('still_suppress', {'interval_s': 'Infinity'}), throwsArgumentError);
    expect(() => createPolicy('still_suppress', {'interval_s': 'NaN'}), throwsArgumentError);
  });

  test('설계 문서 5-4의 걸음 감지기 id로 감지기를 만든다', () {
    expect(detectorIds, ['os', 'brajdic', 'adaptive']);
    for (final id in detectorIds) {
      expect(createDetector(id).id, id);
    }
    expect(createDetector('brajdic', {'std_th': '0.8', 'smooth_s': '0.1'}).params,
        {'std_th': 0.8, 'smooth_s': 0.1, 'peak_win_s': 0.59});
    expect(createDetector('adaptive', {'n_confirm': '6', 'ac_th': '0.5'}).params, {
      'std_th': 0.6,
      'band_std_th': 0.3,
      'ac_th': 0.5,
      'n_confirm': 6,
      'max_gap_s': 1.5,
      'swing': false,
      'swing_tilt_th': 4.5,
    });
    expect(createDetector('adaptive', {'swing': 'true', 'swing_tilt_th': '6'}).params,
        containsPair('swing', true));
    expect(createDetector('adaptive', {'swing': 'true', 'swing_tilt_th': '6'}).params,
        containsPair('swing_tilt_th', 6.0));
  });

  test('모르는 감지기·파라미터·잘못된 숫자는 ArgumentError다', () {
    expect(() => createDetector('nope'), throwsArgumentError);
    expect(() => createDetector('os', {'std_th': '0.6'}), throwsArgumentError);
    expect(() => createDetector('adaptive', {'n_confirm': '2.5'}), throwsArgumentError);
    expect(() => createDetector('adaptive', {'n_confirm': '0'}), throwsArgumentError);
    expect(() => createDetector('brajdic', {'std_th': 'NaN'}), throwsArgumentError);
    expect(() => createDetector('adaptive', {'swing': 'yes'}), throwsArgumentError);
    expect(() => createDetector('adaptive', {'swing_tilt_th': '0'}), throwsArgumentError);
  });

  test('step_budget 보폭 학습: stride_learn과 함께만 stride_q(0 초과 1 이하)를 받는다(2026-11-21)', () {
    final learn = createPolicy('step_budget', {'stride_learn': 'true'}) as StepBudgetPolicy;
    expect((learn.strideLearn, learn.strideQuantile), (true, 0.75));
    expect(learn.params['stride_q'], 0.75);
    final q9 = createPolicy('step_budget', {'stride_learn': 'true', 'stride_q': '0.9'}) as StepBudgetPolicy;
    expect(q9.strideQuantile, 0.9);
    // 위쪽 끝(1)은 받는다: 가장 큰 표본을 쓰는 분위수
    final q1 = createPolicy('step_budget', {'stride_learn': 'true', 'stride_q': '1'}) as StepBudgetPolicy;
    expect(q1.strideQuantile, 1.0);
    expect(createPolicy('step_budget').params.containsKey('stride_learn'), isFalse);
    // 학습을 끈 채(false)로 분위수만 주면, 효과 없는 값이 조용히 무시되지 않게 막는다
    expect(() => createPolicy('step_budget', {'stride_learn': 'false', 'stride_q': '0.9'}), throwsArgumentError);
    expect(() => createPolicy('step_budget', {'stride_q': '0.9'}), throwsArgumentError);
    expect(() => createPolicy('step_budget', {'stride_learn': 'true', 'stride_q': '1.5'}), throwsArgumentError);
    expect(() => createPolicy('step_budget', {'stride_learn': 'true', 'stride_q': '0'}), throwsArgumentError);
  });
}
