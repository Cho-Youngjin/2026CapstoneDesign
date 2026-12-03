import 'package:app/features/footsteps/recording/policy_choice.dart';
import 'package:app/features/footsteps/recording/recorder_status.dart';
import 'package:app/features/footsteps/recording/recording_messages.dart';
import 'package:flutter_test/flutter_test.dart';

const _choice = PolicyChoice(
  policyId: 'step_budget',
  policyParams: {'e_m': '25'},
  detectorId: 'adaptive',
  detectorParams: {'n_confirm': '6'},
);

void main() {
  test('고른 정책은 json으로 오가고 값으로 비교한다', () {
    final back = PolicyChoice.fromJson(_choice.toJson());
    expect(back, _choice);
    expect(back.hashCode, _choice.hashCode);
    expect(back == const PolicyChoice(policyId: 'step_budget', detectorId: 'adaptive'), isFalse);
    // 파라미터 하나만 달라도 다른 선택이다(정책 파라미터·감지기 파라미터 각각).
    const otherPolicyParams = PolicyChoice(
      policyId: 'step_budget',
      policyParams: {'e_m': '50'},
      detectorId: 'adaptive',
      detectorParams: {'n_confirm': '6'},
    );
    const otherDetectorParams = PolicyChoice(
      policyId: 'step_budget',
      policyParams: {'e_m': '25'},
      detectorId: 'adaptive',
      detectorParams: {'n_confirm': '5'},
    );
    expect(_choice == otherPolicyParams, isFalse);
    expect(_choice == otherDetectorParams, isFalse);
  });

  test('걸음 정보를 쓰는 정책만 걸음 감지기의 센서를 켜고, 활동 인식은 activity_gated만 켠다', () {
    PolicySensorNeeds needs(String policy, String detector) =>
        PolicySensorNeeds.of(PolicyChoice(policyId: policy, detectorId: detector));

    final adaptive = needs('step_budget', 'adaptive');
    expect((adaptive.accel, adaptive.osSteps, adaptive.activity), (true, false, false));
    final os = needs('still_suppress', 'os');
    expect((os.accel, os.osSteps, os.activity), (false, true, false));
    final gatedTimeSpeed = needs('time_speed_still', 'adaptive'); // EnTracked처럼 멈춤을 걸음 감지기로 본다
    expect((gatedTimeSpeed.accel, gatedTimeSpeed.osSteps, gatedTimeSpeed.activity), (true, false, false));
    final plainTimeSpeed = needs('time_speed', 'adaptive');
    expect((plainTimeSpeed.accel, plainTimeSpeed.osSteps, plainTimeSpeed.activity), (false, false, false));
    final fixed = needs('fixed_1m', 'adaptive');
    expect((fixed.accel, fixed.osSteps, fixed.activity), (false, false, false));
    final gated = needs('activity_gated', 'os');
    expect((gated.accel, gated.osSteps, gated.activity), (false, false, true));
  });

  test('Q 표 정책은 표가 걸음을 쓰는 변형일 때만 걸음 센서를 켠다', () {
    PolicySensorNeeds needs(String table) => PolicySensorNeeds.of(
          PolicyChoice(policyId: 'q_table', detectorId: 'os', policyParams: {'table': table}),
        );

    final steps = needs('fixed_since_sq_l0.7');
    expect((steps.accel, steps.osSteps, steps.activity), (false, true, false));
    final learned = needs('learned_since_l0.7');
    expect((learned.accel, learned.osSteps, learned.activity), (false, true, false));
    final none = needs('none_l1'); // 걸음을 보지 않는 변형
    expect((none.accel, none.osSteps, none.activity), (false, false, false));
    final unknown = needs('nope');
    expect((unknown.accel, unknown.osSteps, unknown.activity), (false, false, false));
  });

  test('hb_s는 기록기 파라미터라 정책 파라미터에서 빼고, 5~30초 정수만 받는다', () {
    const choice = PolicyChoice(
        policyId: 'q_table', detectorId: 'os', policyParams: {'table': 'fixed_since_sq_retry_l0.7_e5', 'hb_s': '10'});
    expect(choice.corePolicyParams, {'table': 'fixed_since_sq_retry_l0.7_e5'});
    expect(choice.policyParams['hb_s'], '10'); // meta.json에는 그대로 남는다
    expect(choice.walkHeartbeatMs, 10000);
    expect(const PolicyChoice(policyId: 'q_table', detectorId: 'os').walkHeartbeatMs, isNull);
    for (final bad in ['0', '4', '31', '7.5', 'abc']) {
      expect(() => PolicyChoice(policyId: 'step_budget', detectorId: 'os', policyParams: {'hb_s': bad}).walkHeartbeatMs,
          throwsArgumentError,
          reason: bad);
    }
  });

  test('상태 메시지는 정책 상태와 측위 뒤 걸음 수를 함께 오가고, 키가 없으면 null이다', () {
    final status = RecorderStatus(
      startedAt: DateTime.utc(2026, 11, 11),
      rowCounts: const {'fixes.csv': 3},
      errorCount: 0,
      atPlace: false,
      onVehicle: false,
      policyState: 'walking',
      stepsSinceFix: 42,
    );
    final back = decodeStatusMessage(encodeStatusMessage(status))!;
    expect(back.policyState, 'walking');
    expect(back.stepsSinceFix, 42);

    final old = RecorderStatus(
      startedAt: DateTime.utc(2026, 11, 11),
      rowCounts: const {},
      errorCount: 0,
      atPlace: false,
      onVehicle: false,
    );
    expect(decodeStatusMessage(encodeStatusMessage(old))!.policyState, isNull);
  });
}
