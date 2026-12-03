import 'dart:io';

import 'package:app/features/footsteps/recording/policy_choice.dart';
import 'package:app/features/footsteps/recording/recording_config.dart';
import 'package:app/features/footsteps/recording/recording_mode.dart';
import 'package:app/features/footsteps/recording/session_meta.dart';
import 'package:app/features/footsteps/recording/session_recorder_factory.dart';
import 'package:device_probe/device_probe.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:path/path.dart' as p;

import 'sleep/fake_wake_api.dart';

void main() {
  late Directory dir;

  setUp(() async => dir = await Directory.systemTemp.createTemp('session_recorder_factory_test'));
  tearDown(() => dir.delete(recursive: true));

  Future<void> open(PolicyChoice? policy) => openSessionRecorder(
        RecordingConfig(
          mode: RecordingMode.policy,
          sessionDir: dir.path,
          carryInitial: 'hand',
          policy: policy,
        ),
        dir,
        clock: DateTime.now,
        onError: (SessionError _) {},
      );

  // 잘못된 설정은 세션 파일을 만들기 전에 멈춰야 한다 — 빈 CSV만 남은 세션이 분석에 섞이지 않게.
  test('정책 실행 모드인데 고른 정책이 없으면 파일을 만들기 전에 멈춘다', () async {
    await expectLater(open(null), throwsStateError);
    expect(dir.listSync(), isEmpty);
  });

  test('여행 기록 모드는 실험 세션 기록기로 열지 않고 파일도 만들지 않는다', () async {
    await expectLater(
      openSessionRecorder(
        const RecordingConfig(mode: RecordingMode.trip),
        dir,
        clock: DateTime.now,
        onError: (SessionError _) {},
      ),
      throwsStateError,
    );
    expect(dir.listSync(), isEmpty);
  });

  test('모르는 정책·감지기나 잘못된 파라미터면 파일을 만들기 전에 멈춘다', () async {
    await expectLater(open(const PolicyChoice(policyId: 'nope', detectorId: 'os')), throwsArgumentError);
    await expectLater(open(const PolicyChoice(policyId: 'step_budget', detectorId: 'nope')), throwsArgumentError);
    await expectLater(
      open(const PolicyChoice(policyId: 'step_budget', detectorId: 'os', policyParams: {'e_m': 'abc'})),
      throwsArgumentError,
    );
    // hb_s: 범위 밖이거나 걸음을 쓰지 않는 정책에 적으면 멈춘다
    await expectLater(
      open(const PolicyChoice(policyId: 'step_budget', detectorId: 'os', policyParams: {'hb_s': '0'})),
      throwsArgumentError,
    );
    await expectLater(
      open(const PolicyChoice(policyId: 'fixed_30s', detectorId: 'os', policyParams: {'hb_s': '10'})),
      throwsArgumentError,
    );
    expect(dir.listSync(), isEmpty);
  });

  RecordingConfig policyConfig(Directory at, PolicyChoice choice) =>
      RecordingConfig(mode: RecordingMode.policy, sessionDir: at.path, carryInitial: 'hand', policy: choice);

  test('수면 체제는 시작 전 점검에 걸리면 파일을 만들기 전에 이유를 모아 멈춘다', () async {
    final wake = FakeWakeApi()
      ..caps = const WakeCapabilities(canScheduleExactAlarms: false, ignoringBatteryOptimizations: false);

    await expectLater(
      openSessionRecorder(policyConfig(dir, const PolicyChoice(policyId: 'step_budget', detectorId: 'os')), dir,
          clock: DateTime.now, onError: (SessionError _) {}, wake: wake),
      throwsA(isA<StateError>().having(
          (e) => e.message, 'message', allOf(contains('정확 알람'), contains('배터리 최적화'), contains('걸음 센서')))),
    );
    expect(dir.listSync(), isEmpty);
  });

  test('수면 체제가 점검을 통과하면 wakes.csv까지 열고, 가속도 감지기 정책은 점검 없이 깨움 체제로 연다', () async {
    final wake = FakeWakeApi();
    final sleeping = await openSessionRecorder(
        policyConfig(dir, const PolicyChoice(policyId: 'fixed_30s', detectorId: 'os')), dir,
        clock: DateTime.now, onError: (SessionError _) {}, wake: wake);
    expect(wake.log, ['capabilities']);
    expect(File(p.join(dir.path, 'wakes.csv')).existsSync(), isTrue);
    await sleeping.stop();

    final awakeDir = await Directory.systemTemp.createTemp('session_recorder_factory_awake');
    addTearDown(() => awakeDir.delete(recursive: true));
    final awakeWake = FakeWakeApi();
    final awake = await openSessionRecorder(
        policyConfig(awakeDir, const PolicyChoice(policyId: 'step_budget', detectorId: 'adaptive')), awakeDir,
        clock: DateTime.now, onError: (SessionError _) {}, wake: awakeWake);
    expect(awakeWake.log, isEmpty);
    expect(File(p.join(awakeDir.path, 'wakes.csv')).existsSync(), isFalse);
    await awake.stop();
  });
}
