import 'package:app/features/footsteps/recording/cpu_mode.dart';
import 'package:app/features/footsteps/recording/policy_choice.dart';
import 'package:app/features/footsteps/recording/recording_config.dart';
import 'package:app/features/footsteps/recording/recording_mode.dart';
import 'package:device_probe/device_probe.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

import 'sleep/fake_wake_api.dart';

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

  test('hb_s는 OS 걸음을 쓰는 정책에만 적을 수 있다', () {
    PolicyChoice choice(String id, String detector, [Map<String, String> extra = const {}]) =>
        PolicyChoice(policyId: id, detectorId: detector, policyParams: {...extra, 'hb_s': '10'});

    expect(() => checkRecorderParams(choice('step_budget', 'os')), returnsNormally);
    expect(() => checkRecorderParams(choice('q_table', 'os', {'table': 'fixed_since_sq_retry_l0.7_e5'})),
        returnsNormally);
    expect(() => checkRecorderParams(choice('fixed_30s', 'os')), throwsArgumentError); // 걸음을 쓰지 않는다
    expect(() => checkRecorderParams(choice('step_budget', 'adaptive')), throwsArgumentError); // 깨움 체제
    expect(() => checkRecorderParams(choice('q_table', 'os', {'table': 'none_l1'})), throwsArgumentError);
    expect(() => checkRecorderParams(const PolicyChoice(policyId: 'fixed_30s', detectorId: 'os')), returnsNormally);
    expect(walkHeartbeatMsOf(const PolicyChoice(policyId: 'step_budget', detectorId: 'os')), sleepHeartbeatMs);
  });

  group('sessionCpuFor(meta.json의 cpu 블록)', () {
    test('깨움 체제: repeat 5초·배터리 30초, 정확 알람·배터리 최적화는 비우고, OS 걸음을 쓰면 pedometer다', () async {
      final wake = FakeWakeApi();
      final truth = await sessionCpuFor(
          const RecordingConfig(mode: RecordingMode.groundTruth, sessionDir: '/s', carryInitial: 'hand'), wake);
      expect(truth.toJson(), {
        'mode': 'awake',
        'heartbeat_ms': 5000,
        'idle_heartbeat_ms': null,
        'idle_after_ms': null,
        'battery_interval_ms': 30000,
        'exact_alarm': null,
        'battery_opt_exempt': null,
        'step_source': 'pedometer',
      });
      expect((await sessionCpuFor(policy('step_budget', 'adaptive'), wake)).toJson()['step_source'], isNull);
      expect(wake.log, isEmpty); // 깨움 체제는 네이티브를 묻지 않는다
    });

    test('수면 체제: 시작할 때의 정확 알람·배터리 최적화 상태를 남기고, 걸음을 쓰면 걸음 확인 5초(새 걸음 없이 60초 뒤 30초)·sensor다',
        () async {
      final wake = FakeWakeApi();
      expect((await sessionCpuFor(policy('step_budget', 'os'), wake)).toJson(), {
        'mode': 'sleep',
        'heartbeat_ms': 5000,
        'idle_heartbeat_ms': 30000,
        'idle_after_ms': 60000,
        'battery_interval_ms': 30000,
        'exact_alarm': true,
        'battery_opt_exempt': true,
        'step_source': 'sensor',
      });
      expect((await sessionCpuFor(policy('hourly', 'os'), wake)).toJson(), {
        'mode': 'sleep',
        'heartbeat_ms': null,
        'idle_heartbeat_ms': null,
        'idle_after_ms': null,
        'battery_interval_ms': 30000,
        'exact_alarm': true,
        'battery_opt_exempt': true,
        'step_source': null,
      });
    });

    test('hb_s를 주면 cpu 블록의 걷는 동안 간격도 그 값이다', () async {
      const config = RecordingConfig(
        mode: RecordingMode.policy,
        sessionDir: '/s',
        carryInitial: 'hand',
        policy: PolicyChoice(
            policyId: 'q_table',
            detectorId: 'os',
            policyParams: {'table': 'fixed_since_sq_retry_l0.7_e5', 'hb_s': '10'}),
      );
      final cpu = await sessionCpuFor(config, FakeWakeApi());
      expect((cpu.heartbeatMs, cpu.idleHeartbeatMs, cpu.idleAfterMs), (10000, 30000, 60000));
    });

    test('네이티브를 읽지 못해도 cpu 블록은 만든다(정확 알람·배터리 최적화만 비운다)', () async {
      final cpu = await sessionCpuFor(policy('hourly', 'os'), _ThrowingWake());
      expect(cpu.mode, CpuMode.sleep);
      expect(cpu.exactAlarm, isNull);
      expect(cpu.batteryOptExempt, isNull);
    });
  });
}

/// capabilities()가 실패하는 네이티브 대역.
class _ThrowingWake extends FakeWakeApi {
  @override
  Future<WakeCapabilities> capabilities() async => throw PlatformException(code: 'unavailable');
}
