import 'package:app/features/footsteps/recording/cpu_mode.dart';
import 'package:app/features/footsteps/recording/policy_choice.dart';
import 'package:app/features/footsteps/recording/recording_config.dart';
import 'package:app/features/footsteps/recording/recording_mode.dart';
import 'package:device_probe/device_probe.dart';
import 'package:flutter_test/flutter_test.dart';

RecordingConfig policy(String id, String detector) => RecordingConfig(
      mode: RecordingMode.policy,
      sessionDir: '/s',
      carryInitial: 'hand',
      policy: PolicyChoice(policyId: id, detectorId: detector),
    );

const _sensor = StepSensorInfo(name: 's', wakeUp: false, fifoMax: 100, fifoReserved: 0);

void main() {
  test('가속도를 켜지 않는 정책 실행 모드만 수면 체제이고, 정답 기록·가속도 감지기 정책·여행은 깨움이다', () {
    expect(cpuModeOf(const RecordingConfig(mode: RecordingMode.groundTruth, sessionDir: '/s', carryInitial: 'hand')),
        CpuMode.awake);
    expect(
        cpuModeOf(const RecordingConfig(
            mode: RecordingMode.trip, policy: PolicyChoice(policyId: 'step_budget', detectorId: 'os'))),
        CpuMode.awake);
    for (final id in ['continuous_10m', 'fixed_30s', 'activity_gated', 'hourly']) {
      expect(cpuModeOf(policy(id, 'os')), CpuMode.sleep, reason: id);
      // 걸음을 쓰지 않는 정책은 감지기를 골라도 가속도를 켜지 않는다(PolicySensorNeeds)
      expect(cpuModeOf(policy(id, 'adaptive')), CpuMode.sleep, reason: '$id[adaptive]');
    }
    expect(cpuModeOf(policy('step_budget', 'os')), CpuMode.sleep);
    expect(cpuModeOf(policy('step_budget', 'adaptive')), CpuMode.awake);
    expect(cpuModeOf(policy('still_suppress', 'brajdic')), CpuMode.awake);
    expect(cpuModeOf(const RecordingConfig(mode: RecordingMode.policy, sessionDir: '/s')), CpuMode.awake);
  });

  test('시작 전 점검은 정확 알람·배터리 최적화 제외와, 걸음을 쓰면 걸음 센서 둘을 본다', () {
    const ready = WakeCapabilities(
        canScheduleExactAlarms: true, ignoringBatteryOptimizations: true, stepCounter: _sensor, stepDetector: _sensor);
    expect(sleepStartProblems(ready, needsSteps: true), isEmpty);

    const bare = WakeCapabilities(canScheduleExactAlarms: false, ignoringBatteryOptimizations: false);
    expect(sleepStartProblems(bare, needsSteps: false), [contains('정확 알람'), contains('배터리 최적화')]);
    expect(sleepStartProblems(bare, needsSteps: true), hasLength(3));

    const counterOnly =
        WakeCapabilities(canScheduleExactAlarms: true, ignoringBatteryOptimizations: true, stepCounter: _sensor);
    expect(sleepStartProblems(counterOnly, needsSteps: true).single, contains('걸음 센서'));
    expect(sleepStartProblems(counterOnly, needsSteps: false), isEmpty);
  });
}
