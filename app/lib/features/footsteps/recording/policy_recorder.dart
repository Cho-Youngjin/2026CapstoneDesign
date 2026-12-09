import 'dart:async';
import 'dart:convert';

import 'package:device_probe/device_probe.dart' show WakeApi;
import 'package:footstep_core/footstep_core.dart';

import 'cpu_mode.dart' show sleepHeartbeatMs, sleepIdleAfterMs, sleepIdleHeartbeatMs;
import 'mark.dart';
import 'policy_choice.dart';
import 'policy_session_files.dart';
import 'recorder_status.dart';
import 'sensor_samples.dart';
import 'session_meta.dart';
import 'session_recorder.dart';
import 'sleep/alarm_wake_scheduler.dart';
import 'sleep/holding_location_port.dart';
import 'sleep/wake_cycle.dart';

/// 정책 실행 모드(설계 4-1·5-5, 배터리 실험). 고른 정책 하나를 걸음 감지기와 함께 폰에서 돌리고, 측위 결과·할 일·
/// 깨우기 지연·배터리·관찰 표시만 쓴다. 1초 GPS와 가속도 원본은 쓰지 않는다 — 정답 기록을 같이 돌리면 배터리
/// 측정이 오염된다. 센서도 정책이 쓰는 것만 켠다([PolicySensorNeeds]).
///
/// 두 체제로 돈다(2026-11-20 수면 체제 설계).
/// - 깨움(기본 생성자): 기록 서비스가 부분 wakelock을 잡고 5초마다 [tick]을 불러 배터리 읽기·감지기 시계·디스크 쓰기를
///   맡긴다. 깨우기는 Dart 타이머, OS 걸음은 pedometer 플러그인이다.
/// - 수면([PolicyRecorder.sleeping]): wakelock 없이 정확 알람으로 깬다. 한 번 깰 때의 일(걸음·예약·감지기 시계·배터리·
///   wakes.csv)은 [WakeCycle]이 맡고, [tick]은 깨어 있을 때만 와서 쓰기와 놓친 알람 확인만 한다.
class PolicyRecorder implements SessionRecorder {
  /// 깨움 체제.
  PolicyRecorder({
    required this.sources,
    required this.files,
    required this.clock,
    required this.onError,
    required CollectionPolicy policy,
    required StepDetector detector,
    required LocationPort location,
    required WakeScheduler scheduler,
    required this.needs,
    this.batteryInterval = const Duration(seconds: 30),
  }) {
    _runner = _newRunner(policy, detector, location, scheduler);
    _cycle = null;
  }

  /// 수면 체제. 정책의 깨우기와 위치 요청 감시는 [AlarmWakeScheduler]가 받고, 단발 측위를 기다리는 동안은
  /// [HoldingLocationPort]가 footstep:fix로 CPU를 붙잡는다([location]은 실제 측위 포트다). OS 걸음은 pedometer가 아니라
  /// 네이티브 걸음 센서 FIFO에서 깰 때마다 꺼낸다(os 감지기면 걷는 동안 [walkHeartbeatMs](기본 5초), 새 걸음이 60초
  /// 없으면 30초마다 깬다).
  /// [files]는 wakes.csv를 연 것이어야 한다
  /// (PolicySessionFiles.open(sleep: true)). [startTimer]는 시험이 바꾼다.
  PolicyRecorder.sleeping({
    required this.sources,
    required this.files,
    required this.clock,
    required this.onError,
    required CollectionPolicy policy,
    required StepDetector detector,
    required LocationPort location,
    required WakeApi wake,
    required this.needs,
    this.batteryInterval = const Duration(seconds: 30),
    int walkHeartbeatMs = sleepHeartbeatMs,
    StartTimer? startTimer,
  }) {
    final wakes = files.wakes;
    if (wakes == null) {
      throw ArgumentError('수면 체제는 wakes.csv를 연 세션 파일로 만든다(PolicySessionFiles.open(sleep: true)).');
    }
    final scheduler = AlarmWakeScheduler();
    final holding = HoldingLocationPort(
      inner: location,
      wake: wake,
      // 실행기가 측위 결과를 처리한 뒤 다음 알람을 다시 걸고 나서 footstep:fix를 놓는다(설계 4-3의 3).
      settle: () => _cycle!.rearm(),
      onError: (error) => _reportError('wake', error),
    );
    _runner = _newRunner(policy, detector, holding, scheduler);
    _cycle = WakeCycle(
      wake: wake,
      scheduler: scheduler,
      clock: () => clock().millisecondsSinceEpoch,
      addOsStep: _runner.addOsStep,
      advanceDetectorClock: _runner.advanceDetectorClock,
      readBattery: _readBattery,
      writeRow: wakes.add,
      flush: files.flushAll,
      onError: _reportError,
      heartbeatMs: needs.osSteps ? walkHeartbeatMs : null,
      idleHeartbeatMs: needs.osSteps ? sleepIdleHeartbeatMs : null,
      idleAfterMs: needs.osSteps ? sleepIdleAfterMs : null,
      batteryIntervalMs: batteryInterval.inMilliseconds,
      startTimer: startTimer,
    );
  }

  final SensorSources sources;
  final PolicySessionFiles files;
  final DateTime Function() clock;
  final void Function(SessionError error) onError;
  final PolicySensorNeeds needs;
  final Duration batteryInterval;
  late final PolicyRunner _runner;

  /// 수면 체제에서만 있다.
  late final WakeCycle? _cycle;

  @override
  final FieldState field = FieldState();

  final _subscriptions = <StreamSubscription<Object?>>[];
  DateTime? _startedAt;
  DateTime? _lastBatteryAt;
  int _errorCount = 0;
  int? _lastChargeUah;
  int? _lastLevelPct;

  PolicyRunner _newRunner(
    CollectionPolicy policy,
    StepDetector detector,
    LocationPort location,
    WakeScheduler scheduler,
  ) =>
      PolicyRunner(
        policy: policy,
        detector: detector,
        location: location,
        scheduler: scheduler,
        clock: () => clock().millisecondsSinceEpoch,
        sink: _FileSink(files),
        onError: (error, _) => _reportError('runner', error),
      );

  @override
  Future<void> start() async {
    // 두 번 불러도 센서를 두 번 구독하지 않는다(실행기도 한 번만 시작한다).
    if (_startedAt != null) return;
    _startedAt = clock();
    final cycle = _cycle;
    // 수면 체제: 알람을 받을 곳을 먼저 등록하고 걸음 센서를 켠다 — 실행기가 시작하자마자 낸 예약·측위도 놓치지 않게.
    if (cycle != null) await cycle.attach();
    _runner.start();
    if (needs.accel) {
      _listen(sources.accel(), 'accel', (AccelSample s) {
        _runner.addAccel(AccelReading(tMs: s.at.millisecondsSinceEpoch, x: s.x, y: s.y, z: s.z));
      });
    }
    // 깨움 체제의 OS 걸음은 pedometer 플러그인으로 듣는다. 수면 체제는 WakeCycle이 네이티브 걸음 센서에서 꺼내 넣는다.
    if (needs.osSteps && cycle == null) {
      _listen(sources.osSteps(), 'os_steps', (OsStepSample s) {
        _runner.addOsStep(
            OsStepReading(tMs: s.at.millisecondsSinceEpoch, kind: s.kind, value: s.value));
      });
    }
    if (needs.activity) {
      _listen(sources.activity(), 'activity', (ActivitySample s) {
        _runner.addActivity(ActivityReading(
            tMs: s.at.millisecondsSinceEpoch, type: s.type, confidence: s.confidence));
      });
    }
    await _readBattery();
    if (cycle != null) {
      await cycle.begin(batteryReadAtMs: (_lastBatteryAt ?? clock()).millisecondsSinceEpoch);
    }
  }

  /// 센서 하나가 실패해도 나머지는 계속 돈다. 실패는 meta.json의 errors로 남긴다.
  void _listen<T>(Stream<T> stream, String source, void Function(T sample) onSample) {
    _subscriptions.add(stream.listen(onSample, onError: (Object e) => _reportError(source, e)));
  }

  @override
  Future<void> tick() async {
    final cycle = _cycle;
    if (cycle != null) {
      // 수면 체제: 이 repeat는 CPU가 깨어 있을 때만 온다. 놓친 알람 확인과 쓰기만 한다 — 배터리·감지기 시계는
      // WakeCycle이 깰 때 한다(설계 4-2).
      await cycle.checkMissed();
      await files.flushAll();
      return;
    }
    // OS 센서판 감지기는 가속도 없이 이 주기를 시계로 써야 멈춘 뒤 정지로 바뀐다(PolicyRunner.advanceDetectorClock).
    if (needs.osSteps) _runner.advanceDetectorClock();
    final last = _lastBatteryAt;
    if (last == null || clock().difference(last) >= batteryInterval) await _readBattery();
    await files.flushAll();
  }

  @override
  void mark(Mark mark) {
    field.observe(mark);
    files.marks.add(mark.toCsvRow());
  }

  @override
  RecorderStatus get status {
    return RecorderStatus(
      startedAt: _startedAt ?? clock(),
      rowCounts: {
        ReplaySchema.fixesFile: files.fixes.totalRows,
        ReplaySchema.actionsFile: files.actions.totalRows,
        RunnerSchema.wakeupsFile: files.wakeups.totalRows,
        SessionSchema.batteryFile: files.battery.totalRows,
        SessionSchema.marksFile: files.marks.totalRows,
        if (files.wakes case final wakes?) WakeSchema.wakesFile: wakes.totalRows,
      },
      errorCount: _errorCount,
      atPlace: field.atPlace,
      onVehicle: field.onVehicle,
      carry: field.carry,
      lastGpsAccuracyM: _runner.lastFix?.accuracyM,
      lastChargeUah: _lastChargeUah,
      lastLevelPct: _lastLevelPct,
      policyState: _runner.stateLabel,
      stepsSinceFix: _runner.stepsSinceLastFix,
    );
  }

  @override
  Future<void> stop() async {
    try {
      // 센서 구독을 먼저 끊는다. 수면 체제에서 WakeCycle.stop(releaseAll) 뒤에 활동 인식 이벤트가 오면 activity_gated가
      // 측위를 시작해 footstep:fix를 다시 잡는다 — 기록을 멈춘 뒤에도 측위가 끝나거나 타임아웃까지 CPU를 붙잡는다.
      for (final subscription in _subscriptions) {
        try {
          await subscription.cancel();
        } catch (e) {
          // 센서 하나를 끊다 실패해도(플랫폼 채널) 요약을 쓰고 파일을 닫는다 — R6가 읽는 summary.json을 잃지 않게.
          _reportError('stop', e);
        }
      }
      _subscriptions.clear();
      // 수면 체제: 실행기를 멈추기 전에 알람·걸음 센서·wakelock을 거둔다. 실행기가 멈추며 예약을 취소할 때 알람을 다시 걸지
      // 않게 하고, 마지막 걸음을 아직 도는 실행기에 넘긴다.
      await _cycle?.stop();
      final summary = await _runner.stop();
      try {
        await files.summaryFile.writeAsString(
          const JsonEncoder.withIndent('  ').convert(summary.toJson()),
          flush: true,
        );
      } catch (e) {
        _reportError('summary', e);
      }
    } finally {
      await files.closeAll();
    }
  }

  Future<void> _readBattery() async {
    _lastBatteryAt = clock();
    try {
      final battery = await sources.readBattery();
      files.battery.add(battery.toCsvRow());
      _lastChargeUah = battery.chargeUah;
      final level = battery.levelPct;
      _lastLevelPct = level;
      // 정책이 배터리 20% 미만 대응을 할 수 있게 잔량을 알린다(바뀔 때만 — 실행기가 거른다).
      if (level != null) _runner.addBatteryLevel(battery.at.millisecondsSinceEpoch, level);
    } catch (e) {
      _reportError('battery', e);
    }
  }

  void _reportError(String source, Object error) {
    _errorCount++;
    onError(SessionError(at: clock(), source: source, message: '$error'));
  }
}

/// 실행기의 기록을 세션 CSV에 쓴다. 열 순서는 재생기 결과와 같다.
class _FileSink implements RunnerSink {
  _FileSink(this.files);

  final PolicySessionFiles files;

  @override
  void fix(FixRecord record) => files.fixes.add([
        record.tMs,
        record.fix.lat,
        record.fix.lng,
        record.fix.accuracyM,
        record.stepsSincePrev,
        record.state,
        record.kind,
      ]);

  @override
  void action(ActionRecord record) =>
      files.actions.add([record.tMs, record.action.logName, record.action.logArgs]);

  @override
  void wakeup(WakeupRecord record) =>
      files.wakeups.add([record.tMs, record.tag, record.scheduledMs, record.delayMs]);
}
