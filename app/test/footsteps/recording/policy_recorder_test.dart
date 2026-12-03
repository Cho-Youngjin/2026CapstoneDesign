import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:app/features/footsteps/recording/cpu_mode.dart' show walkHeartbeatMsOf;
import 'package:app/features/footsteps/recording/mark.dart';
import 'package:app/features/footsteps/recording/policy_choice.dart';
import 'package:app/features/footsteps/recording/policy_recorder.dart';
import 'package:app/features/footsteps/recording/policy_session_files.dart';
import 'package:app/features/footsteps/recording/sensor_samples.dart';
import 'package:app/features/footsteps/recording/session_meta.dart';
import 'package:device_probe/device_probe.dart' show StepDrain, StepEvent, WakeSignal;
import 'package:flutter_test/flutter_test.dart';
import 'package:footstep_core/footstep_core.dart';
import 'package:path/path.dart' as p;

import 'sleep/fake_wake_api.dart';

class _FakeSources implements SensorSources {
  _FakeSources(this.clock);

  final DateTime Function() clock;
  final gpsController = StreamController<GpsSample>();
  /// true면 가속도 구독을 끊을 때 오류가 난다(플랫폼 채널 오류 흉내).
  bool cancelThrows = false;
  bool batteryFails = false;
  late final accelController = StreamController<AccelSample>(onCancel: () {
    if (cancelThrows) throw StateError('플랫폼 오류');
  });
  final stepsController = StreamController<OsStepSample>();
  final activityController = StreamController<ActivitySample>();
  int batteryLevel = 87;
  int batteryReads = 0;

  /// 있으면 배터리 읽기가 이 Completer가 끝날 때까지 기다린다(깨움 사이클이 도는 중에 stop이 오는 시험).
  Completer<void>? batteryGate;

  @override
  Stream<GpsSample> gps() => gpsController.stream;

  @override
  Stream<AccelSample> accel() => accelController.stream;

  @override
  Stream<OsStepSample> osSteps() => stepsController.stream;

  @override
  Stream<ActivitySample> activity() => activityController.stream;

  @override
  Future<BatterySample> readBattery() async {
    batteryReads++;
    await batteryGate?.future;
    if (batteryFails) throw StateError('배터리 읽기 실패');
    return BatterySample(
      at: clock(),
      chargeUah: 3012000,
      currentUa: -180,
      levelPct: batteryLevel,
      tempC: 31.5,
      plugged: false,
    );
  }
}

class _FakeLocation implements LocationPort {
  final requests = <Completer<Fix?>>[];

  @override
  Future<Fix?> currentFix({required int timeoutMs}) {
    final completer = Completer<Fix?>();
    requests.add(completer);
    return completer.future;
  }

  @override
  Stream<Fix> continuousFixes({required int intervalMs, required double distanceFilterM}) =>
      const Stream.empty();
}

class _FakeScheduler implements WakeScheduler {
  final scheduled = <({int atMs, void Function() callback})>[];

  @override
  Object schedule(int atMs, void Function() callback) {
    final entry = (atMs: atMs, callback: callback);
    scheduled.add(entry);
    return entry;
  }

  @override
  void cancel(Object handle) => scheduled.remove(handle);
}

/// 시작하자마자 오류를 던지는 정책.
class _ThrowingPolicy implements CollectionPolicy {
  @override
  String get id => 'throwing';

  @override
  Map<String, Object> get params => const {};

  @override
  List<PolicyAction> onStart(PolicyContext ctx) => throw StateError('정책 오류');

  @override
  List<PolicyAction> onEvent(PolicyEvent event, PolicyContext ctx) => const [];
}

/// 시험에서 짧은 깨움·fallback 타이머가 실제로 울리지 않게 하는 대역.
class _IdleTimer implements Timer {
  @override
  bool get isActive => false;

  @override
  int get tick => 0;

  @override
  void cancel() {}
}

Future<void> _settle() => Future<void>.delayed(Duration.zero);

void main() {
  late Directory dir;
  late DateTime now;
  late _FakeSources sources;
  late _FakeLocation location;
  late _FakeScheduler scheduler;
  late PolicySessionFiles files;
  late List<SessionError> errors;

  List<String> lines(String name) => File(p.join(dir.path, name)).readAsLinesSync();

  Future<PolicyRecorder> recorder(PolicyChoice choice, {CollectionPolicy? policy}) async {
    files = await PolicySessionFiles.open(dir);
    return PolicyRecorder(
      sources: sources,
      files: files,
      clock: () => now,
      onError: errors.add,
      policy: policy ?? createPolicy(choice.policyId, choice.policyParams),
      detector: createDetector(choice.detectorId, choice.detectorParams),
      location: location,
      scheduler: scheduler,
      needs: PolicySensorNeeds.of(choice),
    );
  }

  setUp(() async {
    dir = await Directory.systemTemp.createTemp('policy_recorder_test');
    now = DateTime.utc(2026, 11, 11, 1);
    sources = _FakeSources(() => now);
    location = _FakeLocation();
    scheduler = _FakeScheduler();
    errors = [];
  });

  tearDown(() async {
    await files.closeAll();
    await dir.delete(recursive: true);
  });

  test('정책 실행 모드는 정책이 쓰는 센서만 켜고, 측위 결과·할 일·배터리를 재생기와 같은 형식으로 쓴다', () async {
    final r = await recorder(const PolicyChoice(policyId: 'step_budget', detectorId: 'adaptive'));
    await r.start();

    expect(sources.accelController.hasListener, isTrue);
    expect(sources.stepsController.hasListener, isFalse);
    expect(sources.activityController.hasListener, isFalse);
    expect(sources.gpsController.hasListener, isFalse); // 1초 GPS는 쓰지 않는다
    expect(location.requests, hasLength(1)); // step_budget은 시작하자마자 한 번 잰다

    final t0 = now.millisecondsSinceEpoch;
    now = now.add(const Duration(seconds: 3));
    location.requests.single.complete(
        Fix(tMs: now.millisecondsSinceEpoch, lat: 37.5665, lng: 126.978, accuracyM: 6.5));
    await _settle();
    await r.tick();

    final t1 = now.millisecondsSinceEpoch;
    expect(lines('fixes.csv'), [
      't_ms,lat,lng,accuracy_m,steps_since_prev,state,kind',
      '$t1,37.5665,126.978,6.5,0,unknown,single',
    ]);
    expect(lines('actions.csv'), ['t_ms,action,args', '$t0,request_fix,timeout_ms=15000']);
    expect(lines('battery.csv')[1], '$t0,3012000,-180,87,31.5,0');
    expect(lines('wakeups.csv'), ['t_ms,tag,scheduled_ms,delay_ms']);

    final status = r.status;
    expect(status.policyState, 'unknown');
    expect(status.lastGpsAccuracyM, 6.5);
    expect(status.rowCounts['fixes.csv'], 1);
  });

  test('걸음을 쓰지 않는 정책은 걸음 센서를 켜지 않고, activity_gated는 활동 인식만 켠다', () async {
    final fixed = await recorder(const PolicyChoice(policyId: 'fixed_1m', detectorId: 'adaptive'));
    await fixed.start();
    expect(sources.accelController.hasListener, isFalse);
    expect(sources.stepsController.hasListener, isFalse);
    expect(sources.activityController.hasListener, isFalse);
    await fixed.stop();

    sources = _FakeSources(() => now);
    final gated = await recorder(const PolicyChoice(policyId: 'activity_gated', detectorId: 'os'));
    await gated.start();
    expect(sources.activityController.hasListener, isTrue);
    expect(sources.stepsController.hasListener, isFalse);
  });

  test('관찰 표시는 marks.csv에 쓰고 알림 버튼 상태에 반영한다', () async {
    final r = await recorder(const PolicyChoice(policyId: 'fixed_1m', detectorId: 'os'));
    await r.start();
    r.mark(Mark(at: now, kind: MarkKind.board, value: 'bus'));
    await r.tick();

    expect(lines('marks.csv')[1], '${now.millisecondsSinceEpoch},board,bus');
    expect(r.field.onVehicle, isTrue);
  });

  test('stop하면 summary.json을 쓰고, 예약한 깨우기를 거둔다', () async {
    final r = await recorder(const PolicyChoice(policyId: 'fixed_1m', detectorId: 'os'));
    await r.start();
    expect(scheduler.scheduled, hasLength(2)); // 1분 뒤 다음 측위와 위치 요청 감시 타이머

    now = now.add(const Duration(minutes: 2));
    await r.stop();

    expect(scheduler.scheduled, isEmpty);
    final summary =
        jsonDecode(File(p.join(dir.path, 'summary.json')).readAsStringSync()) as Map<String, Object?>;
    expect(summary['policy_id'], 'fixed_1m');
    expect(summary['detector_id'], 'os');
    expect(summary['fix_requests'], 1);
    expect(summary['duration_s'], 120.0);
  });

  group('센서 값은 실행기로 간다', () {
    test('OS 걸음 센서 값은 걸음 감지기로 가서 측위 뒤 걸음 수가 된다', () async {
      final r = await recorder(const PolicyChoice(policyId: 'still_suppress', detectorId: 'os'));
      await r.start();
      expect(sources.stepsController.hasListener, isTrue);

      sources.stepsController
        ..add(OsStepSample(at: now, kind: OsStepKind.count, value: '100'))
        ..add(OsStepSample(at: now.add(const Duration(seconds: 1)), kind: OsStepKind.count, value: '112'));
      await _settle();
      expect(r.status.stepsSinceFix, 12);
    });

    test('OS 센서판은 가속도 없이 기록 서비스의 주기를 시계로 써서, 멈춘 뒤 정지로 바뀐다', () async {
      final r = await recorder(const PolicyChoice(policyId: 'step_budget', detectorId: 'os'));
      await r.start();
      expect(sources.accelController.hasListener, isFalse);

      sources.stepsController
        ..add(OsStepSample(at: now, kind: OsStepKind.count, value: '100'))
        ..add(OsStepSample(at: now.add(const Duration(seconds: 1)), kind: OsStepKind.count, value: '112'))
        ..add(OsStepSample(at: now.add(const Duration(seconds: 3)), kind: OsStepKind.status, value: 'stopped'));
      await _settle();
      expect(r.status.policyState, 'walking');

      now = now.add(const Duration(seconds: 6)); // 마지막 걸음 뒤 5초
      await r.tick();
      expect(r.status.policyState, 'still');
    });

    test('가속도는 1초 묶음으로 걸음 감지기에 가서 정책 상태를 바꾼다', () async {
      final r = await recorder(const PolicyChoice(policyId: 'step_budget', detectorId: 'adaptive'));
      await r.start();
      expect(r.status.policyState, 'unknown');

      for (var ms = 0; ms <= 2000; ms += 10) {
        sources.accelController.add(AccelSample(at: now.add(Duration(milliseconds: ms)), x: 0, y: 9.81, z: 0));
      }
      await _settle();
      expect(r.status.policyState, 'still'); // 제안판 감지기가 첫 1초 묶음에서 정지를 알렸다
    });

    test('활동 인식 값은 activity_gated로 가서, 확실한 정지면 연속 측위를 끈다', () async {
      final r = await recorder(const PolicyChoice(policyId: 'activity_gated', detectorId: 'os'));
      await r.start();

      sources.activityController.add(ActivitySample(at: now, type: 'STILL', confidence: 'HIGH'));
      await _settle();
      await r.tick();
      expect(lines('actions.csv').skip(1).map((l) => l.split(',')[1]), ['start_continuous', 'stop_continuous']);
    });
  });

  test('배터리는 시작할 때와 그 뒤 30초마다 읽는다', () async {
    final r = await recorder(const PolicyChoice(policyId: 'fixed_1m', detectorId: 'os'));
    await r.start();
    expect(sources.batteryReads, 1);

    now = now.add(const Duration(seconds: 29));
    await r.tick();
    expect(sources.batteryReads, 1);
    now = now.add(const Duration(seconds: 1));
    await r.tick();
    expect(sources.batteryReads, 2);
    expect(lines('battery.csv'), hasLength(3)); // 머리줄 + 두 번
  });

  group('오류가 나도 기록을 이어간다', () {
    test('센서 하나가 오류를 내면 오류를 남기고 계속 듣는다', () async {
      final r = await recorder(const PolicyChoice(policyId: 'step_budget', detectorId: 'adaptive'));
      await r.start();

      sources.accelController.addError(StateError('센서 끊김'));
      await _settle();
      expect(errors.single.source, 'accel');
      expect(r.status.errorCount, 1);
      expect(sources.accelController.hasListener, isTrue);
    });

    test('배터리 읽기가 실패해도 오류를 남기고 정책은 그대로 돈다', () async {
      sources.batteryFails = true;
      final r = await recorder(const PolicyChoice(policyId: 'fixed_1m', detectorId: 'os'));
      await r.start();

      expect(errors.single.source, 'battery');
      expect(location.requests, hasLength(1));
    });

    test('실행기가 알린 오류(정책 오류)도 오류로 남긴다', () async {
      final r = await recorder(const PolicyChoice(policyId: 'fixed_1m', detectorId: 'os'), policy: _ThrowingPolicy());
      await r.start();

      expect(errors.single.source, 'runner');
    });

    test('센서를 끊다 오류가 나도 summary.json을 쓰고 마친다', () async {
      sources.cancelThrows = true;
      final r = await recorder(const PolicyChoice(policyId: 'step_budget', detectorId: 'adaptive'));
      await r.start();

      await r.stop();
      expect(errors.map((e) => e.source), contains('stop'));
      expect(File(p.join(dir.path, 'summary.json')).existsSync(), isTrue);
    });
  });

  test('stop하면 센서 구독을 끊고, start·stop을 두 번 불러도 괜찮다', () async {
    final r = await recorder(const PolicyChoice(policyId: 'step_budget', detectorId: 'adaptive'));
    await r.start();
    await r.start(); // 단일 구독 스트림을 두 번 들으면 StateError가 난다
    expect(sources.batteryReads, 1);

    await r.stop();
    expect(sources.accelController.hasListener, isFalse);
    await r.stop();
  });

  group('수면 체제', () {
    late FakeWakeApi wake;

    Future<PolicyRecorder> sleeping(PolicyChoice choice) async {
      files = await PolicySessionFiles.open(dir, sleep: true);
      return PolicyRecorder.sleeping(
        sources: sources,
        files: files,
        clock: () => now,
        onError: errors.add,
        policy: createPolicy(choice.policyId, choice.corePolicyParams),
        detector: createDetector(choice.detectorId, choice.detectorParams),
        location: location,
        wake: wake,
        needs: PolicySensorNeeds.of(choice),
        walkHeartbeatMs: walkHeartbeatMsOf(choice),
        startTimer: (_, _) => _IdleTimer(),
      );
    }

    setUp(() => wake = FakeWakeApi());

    test('알람 등록 → 걸음 센서 → 실행기 → 배터리 → 첫 알람 순으로 시작하고, pedometer는 듣지 않는다', () async {
      final r = await sleeping(const PolicyChoice(policyId: 'step_budget', detectorId: 'os'));
      await r.start();
      final t0 = now.millisecondsSinceEpoch;

      expect(wake.log.where((line) => !line.startsWith('arm:')), [
        'register',
        'startSteps:true:true',
        'acquire:footstep:fix:25000', // step_budget은 시작하자마자 잰다: 제한 15초 + 10초
      ]);
      expect(wake.log.last, 'arm:${t0 + 5000}'); // 걸음 확인 5초(위치 요청 감시 20초·배터리 30초보다 먼저)
      expect(sources.stepsController.hasListener, isFalse);
      expect(sources.batteryReads, 1);
      expect(lines('wakes.csv'), ['t_ms,reason,scheduled_ms,delay_ms,steps,oldest_step_lag_ms,held_ms']);
    });

    test('hb_s를 주면 걷는 동안 걸음 확인을 그 간격으로 건다', () async {
      final r = await sleeping(
          const PolicyChoice(policyId: 'step_budget', detectorId: 'os', policyParams: {'e_m': '50', 'hb_s': '10'}));
      await r.start();
      expect(wake.log.last, 'arm:${now.millisecondsSinceEpoch + 10000}'); // 5초가 아니라 10초(위치 요청 감시 25초보다 먼저)
    });
    test('알람의 걸음 센서 값은 이벤트 시각으로 실행기에 가고, 깰 때마다 wakes.csv에 한 줄 쓴다', () async {
      final r = await sleeping(const PolicyChoice(policyId: 'step_budget', detectorId: 'os'));
      await r.start();
      final t0 = now.millisecondsSinceEpoch;

      now = now.add(const Duration(seconds: 5));
      await wake.onWake!(WakeSignal(firedAtMs: t0 + 5000, scheduledAtMs: t0 + 5000, steps: [
        StepEvent(kind: StepEvent.counter, value: 100, tMs: t0 + 1000),
        StepEvent(kind: StepEvent.counter, value: 112, tMs: t0 + 4000),
      ]));

      expect(r.status.stepsSinceFix, 12);
      expect(lines('wakes.csv').skip(1), ['${t0 + 5000},alarm,${t0 + 5000},0,2,4000,0']);
      expect(r.status.rowCounts['wakes.csv'], 1);
    });

    test('걸음 센서를 켠 직후 오는 몇 시간 전 시각의 누적 걸음 값은 정지 확인 측위를 곧바로 내지 않는다 — 정지 타이머는 시작 시각 기준 30초다', () async {
      final r = await sleeping(const PolicyChoice(policyId: 'step_budget', detectorId: 'os'));
      await r.start();
      final t0 = now.millisecondsSinceEpoch;
      DateTime at(int ms) => DateTime.fromMillisecondsSinceEpoch(ms, isUtc: true);
      // 시작하자마자 낸 측위를 끝내 둔다 — 정지 확인 측위만 따로 볼 수 있게.
      now = at(t0 + 3000);
      location.requests.single
          .complete(Fix(tMs: now.millisecondsSinceEpoch, lat: 37.5665, lng: 126.978, accuracyM: 6.5));
      await _settle();
      await pumpEventQueue();
      expect(location.requests, hasLength(1));

      // 누적 걸음 센서를 등록하면 OS가 현재 값을 마지막 걸음을 센 때(여기서는 시작 약 2.5시간 전)의 시각으로 한 번 준다.
      now = at(t0 + 5000);
      await wake.onWake!(WakeSignal(firedAtMs: t0 + 5000, scheduledAtMs: t0 + 5000, steps: [
        StepEvent(kind: StepEvent.counter, value: 4000, tMs: t0 - 9001501),
      ]));

      expect(location.requests, hasLength(1)); // 이미 지난 정지 타이머가 곧바로 측위를 내지 않는다
      expect(lines('actions.csv').last, '${t0 + 5000},wake_at,t_ms=${t0 + 30000} tag=stay#1');
      // t_ms, reason, scheduled_ms, delay_ms, steps, oldest_step_lag_ms, held_ms: 가장 오래된 걸음의 대기가 시간 단위가 아니다.
      expect(lines('wakes.csv').last, '${t0 + 5000},alarm,${t0 + 5000},0,1,5000,0');

      // 깨움 체제·재생기와 같이 첫 걸음 시각(시작)에서 30초 뒤에 정지 확인 측위를 낸다.
      now = at(t0 + 30000);
      await wake.onWake!(WakeSignal(firedAtMs: t0 + 30000, scheduledAtMs: t0 + 30000));
      expect(location.requests, hasLength(2));
    });

    test('측위 결과를 처리하고 다음 알람을 다시 건 뒤에 footstep:fix를 놓는다', () async {
      final r = await sleeping(const PolicyChoice(policyId: 'fixed_30s', detectorId: 'os'));
      await r.start();
      final t0 = now.millisecondsSinceEpoch;
      // 걸음을 쓰지 않아 걸음 센서를 켜지 않는다. 위치 요청 감시(20초)가 가장 이르다.
      expect(wake.log.where((line) => !line.startsWith('arm:')), ['register', 'acquire:footstep:fix:25000']);
      expect(wake.log.last, 'arm:${t0 + 20000}');
      wake.log.clear();

      now = now.add(const Duration(seconds: 3));
      location.requests.single
          .complete(Fix(tMs: now.millisecondsSinceEpoch, lat: 37.5665, lng: 126.978, accuracyM: 6.5));
      await _settle();
      await pumpEventQueue();

      final release = wake.log.indexOf('release:footstep:fix');
      expect(release, greaterThan(0));
      expect(wake.log.sublist(0, release), everyElement(startsWith('arm:')));
      expect(wake.log.last, 'release:footstep:fix');
      expect(wake.log[release - 1], 'arm:${t0 + 30000}'); // 감시가 풀려 다음 예약(30초 측위·배터리)에 다시 건다
      expect(r.status.rowCounts['fixes.csv'], 1);
    });

    test('tick(깨어 있을 때만 오는 repeat)은 배터리를 읽지 않고 감지기 시계도 넘기지 않으며 쓰기만 하고, 10초 넘게 밀린 알람은 대신 돌린다',
        () async {
      final r = await sleeping(const PolicyChoice(policyId: 'step_budget', detectorId: 'os'));
      await r.start();
      final t0 = now.millisecondsSinceEpoch;
      DateTime at(int ms) => DateTime.fromMillisecondsSinceEpoch(ms, isUtc: true);
      // 시작하자마자 낸 측위를 끝내 둔다 — 위치 요청 감시가 뒤의 사이클에 끼지 않게.
      now = at(t0 + 3000);
      location.requests.single
          .complete(Fix(tMs: now.millisecondsSinceEpoch, lat: 37.5665, lng: 126.978, accuracyM: 6.5));
      await _settle();
      await pumpEventQueue();

      // 25초에 깬 알람이 걸음을 넘겨 보행이 된다. 배터리는 아직(30초 전) 읽지 않고, 다음 알람은 30초(걸음 확인·배터리)다.
      now = at(t0 + 25000);
      await wake.onWake!(WakeSignal(firedAtMs: t0 + 25000, scheduledAtMs: t0 + 25000, steps: [
        StepEvent(kind: StepEvent.counter, value: 100, tMs: t0 + 23000),
        StepEvent(kind: StepEvent.counter, value: 112, tMs: t0 + 24000),
      ]));
      expect(r.status.policyState, 'walking');
      expect(wake.log.last, 'arm:${t0 + 30000}');
      expect(sources.batteryReads, 1);
      r.mark(Mark(at: now, kind: MarkKind.board, value: 'bus')); // 사이클이 쓴 뒤의 표시 — tick이 쓴다

      // 31초: 깨움 체제의 tick이면 배터리를 읽고(30초 지남) 감지기 시계를 넘겨 정지로 바꿨을 때다(마지막 걸음 뒤 7초).
      // 걸어 둔 30초 알람은 1초 늦었을 뿐이라 놓친 것이 아니다.
      now = at(t0 + 31000);
      await r.tick();
      expect(sources.batteryReads, 1);
      expect(r.status.policyState, 'walking');
      expect(errors.map((e) => e.message), isNot(contains(startsWith('missed alarm'))));
      expect(lines('marks.csv'), hasLength(2)); // 쓰기는 한다
      expect(lines('wakes.csv'), hasLength(2)); // 머리줄 + 25초 알람

      now = at(t0 + 40001); // 30초 알람이 10초 넘게 오지 않았다
      await r.tick();
      expect(errors.map((e) => e.message), contains(startsWith('missed alarm')));
      expect(lines('wakes.csv').skip(1).last.split(',')[1], 'missed');
    });

    test('걸음을 쓰는 정책은 새 걸음 없이 걸음 센서를 켠 지 60초가 지나면 걸음 확인을 30초로 늦추고, 새 걸음이 오면 다시 5초다',
        () async {
      final r = await sleeping(const PolicyChoice(policyId: 'step_trigger', detectorId: 'os'));
      await r.start();
      final t0 = now.millisecondsSinceEpoch;
      DateTime at(int ms) => DateTime.fromMillisecondsSinceEpoch(ms, isUtc: true);
      // 시작하자마자 낸 측위를 끝내 둔다 — 위치 요청 감시가 뒤의 알람에 끼지 않게.
      now = at(t0 + 3000);
      for (final request in location.requests) {
        request.complete(Fix(tMs: now.millisecondsSinceEpoch, lat: 37.5665, lng: 126.978, accuracyM: 6.5));
      }
      await _settle();
      await pumpEventQueue();

      now = at(t0 + 60000);
      await wake.onWake!(WakeSignal(firedAtMs: t0 + 60000, scheduledAtMs: t0 + 60000));
      expect(wake.log.last, 'arm:${t0 + 90000}'); // 걸음 확인 30초(배터리 30초와 같은 때)

      now = at(t0 + 90000);
      await wake.onWake!(WakeSignal(firedAtMs: t0 + 90000, scheduledAtMs: t0 + 90000, steps: [
        StepEvent(kind: StepEvent.counter, value: 100, tMs: t0 + 80000), // 첫 누적값은 기준
        StepEvent(kind: StepEvent.counter, value: 104, tMs: t0 + 88000),
      ]));
      expect(wake.log.last, 'arm:${t0 + 95000}');
    });

    test('stop은 알람·걸음 센서·wakelock을 먼저 거두고(그 뒤 다시 걸지 않는다) summary.json을 쓴다', () async {
      final r = await sleeping(const PolicyChoice(policyId: 'step_budget', detectorId: 'os'));
      await r.start();
      final t0 = now.millisecondsSinceEpoch;
      wake.log.clear();
      wake.drains.add(StepDrain(steps: [
        StepEvent(kind: StepEvent.counter, value: 100, tMs: t0 + 1000),
        StepEvent(kind: StepEvent.counter, value: 112, tMs: t0 + 50000),
      ]));

      now = now.add(const Duration(minutes: 1));
      await r.stop();
      await pumpEventQueue();

      // stopSteps가 네이티브 걸음 버퍼를 비우므로 그 전에 마지막 걸음을 꺼낸다(WakeCycle.stop).
      expect(wake.log, ['disarm', 'drainSteps', 'stopSteps', 'releaseAll', 'unregister']);
      // 마지막으로 꺼낸 걸음은 실행기가 멈추기 전에 닿는다(멈춘 실행기는 걸음을 버린다).
      expect(r.status.stepsSinceFix, 12);
      expect(File(p.join(dir.path, 'summary.json')).existsSync(), isTrue);
    });

    test('시작할 때 걸음 센서를 켜지 못해(attach 실패) start가 실패해도, stop은 알람·wakelock을 거두고 등록을 풀며 summary.json을 쓴다',
        () async {
      wake.startStepsResult = false;
      final r = await sleeping(const PolicyChoice(policyId: 'step_budget', detectorId: 'os'));
      await expectLater(r.start(), throwsStateError);
      expect(wake.log, ['register', 'startSteps:true:true']); // 등록은 했다
      wake.log.clear();

      await r.stop();
      expect(wake.log, ['disarm', 'drainSteps', 'stopSteps', 'releaseAll', 'unregister']);
      expect(File(p.join(dir.path, 'summary.json')).existsSync(), isTrue);
    });

    test('stop은 도는 중인 깨움(배터리 읽기)이 끝나기를 기다려 그 줄(battery.csv·wakes.csv)을 잃지 않는다', () async {
      final r = await sleeping(const PolicyChoice(policyId: 'hourly', detectorId: 'os'));
      await r.start();
      final t0 = now.millisecondsSinceEpoch;
      sources.batteryGate = Completer<void>();
      now = now.add(const Duration(seconds: 30));
      final woke = wake.onWake!(WakeSignal(firedAtMs: t0 + 30000, scheduledAtMs: t0 + 30000));
      await pumpEventQueue();
      expect(sources.batteryReads, 2); // 깨움 사이클이 배터리 읽기에서 멈춰 있다

      var stopDone = false;
      final stopped = r.stop().then((_) => stopDone = true);
      // stop이 파일을 닫는 데는 실제 디스크 쓰기가 들어가 마이크로태스크만 돌려서는 끝나지 않는다. 기다리지 않는 stop이라면
      // 끝났을 만큼 실제 시간을 준다.
      await Future.any<void>([stopped, Future<void>.delayed(const Duration(milliseconds: 300))]);
      expect(stopDone, isFalse);
      sources.batteryGate!.complete();
      await woke;
      await stopped;

      expect(lines('battery.csv'), hasLength(3)); // 머리줄 + 시작 + 30초 깨움
      expect(lines('wakes.csv').skip(1).single.split(',').take(2), ['${t0 + 30000}', 'alarm']);
      expect(File(p.join(dir.path, 'summary.json')).existsSync(), isTrue);
    });

    test('stop은 센서 구독(활동 인식)을 먼저 끊고 알람·wakelock을 거둔다 — 그 사이 온 활동이 측위를 시작해 footstep:fix를 다시 잡지 않게',
        () async {
      final r = await sleeping(const PolicyChoice(policyId: 'activity_gated', detectorId: 'os'));
      await r.start();
      expect(sources.activityController.hasListener, isTrue);
      sources.activityController.onCancel = () => wake.log.add('cancel:activity');
      wake.log.clear();

      await r.stop();
      expect(wake.log, ['cancel:activity', 'disarm', 'releaseAll', 'unregister']);
      expect(File(p.join(dir.path, 'summary.json')).existsSync(), isTrue);
    });

    test('수면 체제는 wakes.csv를 연 세션 파일로만 만든다', () async {
      files = await PolicySessionFiles.open(dir);
      expect(
        () => PolicyRecorder.sleeping(
          sources: sources,
          files: files,
          clock: () => now,
          onError: errors.add,
          policy: createPolicy('hourly'),
          detector: createDetector('os'),
          location: location,
          wake: wake,
          needs: PolicySensorNeeds.of(const PolicyChoice(policyId: 'hourly', detectorId: 'os')),
        ),
        throwsArgumentError,
      );
    });
  });
}
