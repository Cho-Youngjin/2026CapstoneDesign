import 'dart:async';
import 'dart:math' as math;

import 'package:device_probe/device_probe.dart' show StepEvent, WakeApi, WakeHoldTag, WakeSignal;
import 'package:footstep_core/footstep_core.dart' show OsStepReading;

import 'alarm_wake_scheduler.dart';
import 'step_status_synth.dart';

/// wakes.csv — 수면 체제 세션에만 있다(2026-11-20 수면 체제 설계 7장). 깰 때마다 한 줄이다.
/// - t_ms: 깬 시각(알람이면 네이티브 수신기가 받은 시각)
/// - reason: [WakeReason]. 걸음 센서 flush가 300ms 안에 끝나지 않았으면 끝에 '+flush_timeout'이 붙는다
/// - scheduled_ms·delay_ms: 걸어 둔 시각과 그보다 늦은 만큼
/// - steps: 이번에 실행기에 넘긴 걸음 센서 이벤트 수(누적값·감지 모두 — 알람이 꺼낸 것과 drainSteps로 꺼낸 것을 모아서),
///   oldest_step_lag_ms: 그중 가장 오래된 이벤트가 걸은 때부터 이 사이클이 실행기에 넘길 때까지 기다린 시간. 깬 시각(t_ms)이
///   아니라 넘긴 시각으로 잰다 — drainSteps가 깬 뒤 flush를 기다리는 사이 온 걸음이나, 앞 사이클이 도는 동안 모인 걸음은
///   깬 시각보다 늦을 수 있어 깬 시각으로 재면 실제보다 작거나 음수가 된다. 걸음 센서를 켠 시각보다 이른 이벤트(누적 센서가
///   등록 직후 주는 마지막 걸음의 오래된 시각)는 켠 시각으로 센다.
/// - held_ms: 깬 뒤(짧은 깨움은 footstep:short를 잡은 뒤) 이 줄을 쓰기까지 걸린 시간. 다음 알람을 걸고 응답하는 몇 ms는 빠진다
abstract final class WakeSchema {
  static const wakesFile = 'wakes.csv';
  static const wakesHeader = ['t_ms', 'reason', 'scheduled_ms', 'delay_ms', 'steps', 'oldest_step_lag_ms', 'held_ms'];
}

/// wakes.csv의 reason 값.
abstract final class WakeReason {
  /// 정확 알람.
  static const alarm = 'alarm';

  /// 5초보다 가까운 정책 예약(footstep:short + Dart 타이머).
  static const short = 'short';

  /// 걸어 둔 알람이 10초 넘게 오지 않아, 깨어 있을 때 오는 repeat가 대신 돌렸다.
  static const missed = 'missed';

  /// 알람을 걸지 못해 footstep:fallback을 잡고 Dart 타이머로 돈다(깨움 체제처럼 — 이 회차는 비교에서 뺀다).
  static const timer = 'timer';

  static const flushTimeoutSuffix = '+flush_timeout';
}

/// 타이머를 만드는 함수. 시험은 손으로 부르는 타이머로 바꾼다.
typedef StartTimer = Timer Function(Duration delay, void Function() callback);

/// 수면 체제의 한 번 깨는 일과 다음 알람 계산(2026-11-20 수면 체제 설계 4-3). 수면 체제 PolicyRecorder가 가진다.
///
/// 한 번 깰 때 차례로 한다: 걸음(이벤트 시각순) → 걸음 상태 합성 → 만기된 정책 예약 → 감지기 시계 → 배터리(30초) →
/// wakes.csv 한 줄과 쓰기 → 다음 알람. 다음 알람을 건 **뒤에** 끝난다 — 알람 사이클이면 그때 네이티브가 footstep:wake를
/// 놓으므로, 순서가 바뀌면 알람을 걸기 전에 잠든다.
class WakeCycle {
  WakeCycle({
    required this.wake,
    required this.scheduler,
    required this.clock,
    required this.addOsStep,
    required this.advanceDetectorClock,
    required this.readBattery,
    required this.writeRow,
    required this.flush,
    required this.onError,
    this.heartbeatMs,
    this.idleHeartbeatMs,
    this.idleAfterMs,
    this.batteryIntervalMs = 30000,
    StartTimer? startTimer,
  }) : _startTimer = startTimer ?? Timer.new {
    scheduler.onEarliestChanged = _onScheduleChanged;
  }

  /// AlarmManager는 이보다 가까운 알람을 이만큼 뒤로 민다.
  static const minLeadMs = 5000;

  /// 걸어 둔 알람이 이만큼 넘게 오지 않으면 놓친 것으로 본다.
  static const missedAfterMs = 10000;

  static const shortHoldMs = 6000;
  static const fallbackHoldMs = 3 * 60 * 60 * 1000;

  /// 알람이 이보다 늦으면 meta.json에도 경고로 남긴다(처음 [maxLateWarnings]번만 — wakes.csv에는 다 있다).
  static const lateWarnMs = 2000;
  static const maxLateWarnings = 20;

  /// 한 번 깰 때 만기된 예약을 하나씩 꺼내 부르는 횟수의 상한(정책이 지금 시각에 거듭 예약해도 사이클이 끝나게). 남은
  /// 만기 예약은 다음 알람 계산에서 짧은 깨움(지금)으로 이어진다.
  static const maxDueRounds = 100;

  final WakeApi wake;
  final AlarmWakeScheduler scheduler;

  /// 지금 시각(UTC epoch ms).
  final int Function() clock;
  final void Function(OsStepReading reading) addOsStep;
  final void Function() advanceDetectorClock;
  final Future<void> Function() readBattery;
  final void Function(List<Object?> row) writeRow;

  /// 세션 파일을 디스크에 쓴다. 수면 체제에서는 tick이 깨어 있을 때만 오므로 깰 때마다 쓴다.
  final Future<void> Function() flush;
  final void Function(String source, Object error) onError;

  /// 걸음 확인 간격(걷는 동안). os 감지기로 걸음을 쓰는 정책만 있다(그때만 걸음 센서를 켜고 깰 때마다 비운다). 없으면 null이다.
  final int? heartbeatMs;

  /// 걸음 확인 적응 간격(2026-11-22 수면 체제 설계 11장). 둘 다 있으면 새 걸음 없이 [idleAfterMs]가 지난 뒤에는
  /// [heartbeatMs] 대신 [idleHeartbeatMs]마다 걸음을 확인한다. 없으면 늘 [heartbeatMs]다.
  final int? idleHeartbeatMs;
  final int? idleAfterMs;
  final int batteryIntervalMs;
  final StartTimer _startTimer;

  final _synth = StepStatusSynth();

  /// 네이티브에서 꺼냈지만 아직 실행기에 넘기지 않은 걸음. 네이티브 걸음 버퍼는 하나라 알람 수신기의 flush와 Dart의
  /// drainSteps가 먼저 부른 쪽이 가져간다. 둘 다 Dart에 닿는 즉시(사이클 줄을 서기 전) 여기에 모으고, 다음에 도는
  /// 사이클이 모은 것 전부를 시각순으로 넘긴다 — 그래야 늦게 꺼낸 걸음이 앞서 꺼낸 걸음보다 먼저 넘어가지 않고, 멈추는
  /// 사이 도착한 걸음도 stop이 넘긴다.
  final _pendingSteps = <StepEvent>[];

  /// 걸음 센서를 켠 시각(UTC epoch ms). 켜지 않았으면(걸음을 쓰지 않는 정책) null이다.
  int? _stepsStartedAtMs;

  /// 걸음 확인 적응 간격이 쓰는 마지막 새 걸음의 시각(끌어올린 이벤트 시각). 새 걸음 전에는 걸음 센서를 켠 시각(켜지
  /// 않았으면 시작 시각)이다.
  int? _lastNewStepMs;

  /// 이 세션에서 마지막으로 본 누적 걸음 값. 첫 값은 기준일 뿐 걸음이 아니다.
  int? _lastCounter;

  /// 마지막 사이클이 새 걸음을 넘겼는가.
  bool _newStepsAtLastWake = false;
  Future<void> _tail = Future.value();
  bool _begun = false;
  bool _stopped = false;
  bool _inCycle = false;
  bool _fallback = false;
  bool _rearmQueued = false;
  int _lastWakeMs = 0;
  int _lastBatteryMs = 0;
  int? _armedAtMs;
  Timer? _shortTimer;
  int? _shortAtMs;
  int? _shortHeldSinceMs;
  Timer? _fallbackTimer;
  int _lateWarnings = 0;

  bool get usesSteps => heartbeatMs != null;

  /// 알람을 걸지 못해 깨움 체제처럼 도는 중인가.
  bool get isFallback => _fallback;

  /// 마지막으로 건 정확 알람 시각. 놓친 알람을 찾는 데 쓴다.
  int? get armedAtMs => _armedAtMs;

  /// 알람을 받을 곳으로 이 isolate를 등록하고, 걸음을 쓰면 걸음 센서를 켠다. 실행기를 시작하기 전에 부른다.
  Future<void> attach() async {
    await wake.register(onAlarm);
    if (usesSteps) {
      // 켜기 전의 시각이다 — 켠 뒤에 센 걸음은 이보다 이를 수 없으므로 [_takePendingSteps]가 이 시각 미만만 끌어올린다.
      final startedAtMs = clock();
      if (!await wake.startSteps(counter: true, detector: true)) {
        throw StateError('걸음 센서를 켜지 못했습니다');
      }
      _stepsStartedAtMs = startedAtMs;
    }
  }

  /// 기록을 시작한 뒤 한 번 부른다. 시작할 때 배터리를 읽은 시각을 받아 첫 알람을 건다.
  Future<void> begin({required int batteryReadAtMs}) async {
    _lastBatteryMs = batteryReadAtMs;
    _lastWakeMs = clock();
    _lastNewStepMs ??= _stepsStartedAtMs ?? _lastWakeMs;
    _begun = true;
    await rearm();
  }

  /// 정확 알람 한 번(네이티브 → Dart). 네이티브는 이 Future가 끝나야 footstep:wake를 놓으므로, 다음 알람을 건 뒤에 끝난다.
  Future<void> onAlarm(WakeSignal signal) {
    // 앞 사이클이 drainSteps 응답을 기다리는 중이어도, 네이티브가 이 알람의 걸음을 먼저 꺼냈으므로 먼저 모은다.
    _pendingSteps.addAll(signal.steps);
    return _serial(() => _cycle(
          reason: signal.flushTimedOut ? '${WakeReason.alarm}${WakeReason.flushTimeoutSuffix}' : WakeReason.alarm,
          firedAtMs: signal.firedAtMs,
          scheduledAtMs: signal.scheduledAtMs,
          holdStartMs: signal.firedAtMs,
        ));
  }

  /// 다음 깨움을 다시 건다(설계 4-3의 7). 사이클 끝, 측위 결과를 처리한 뒤(HoldingLocationPort의 settle), 사이클 밖에서
  /// 예약이 바뀔 때 부른다. 시작 전·멈춘 뒤에는 아무것도 하지 않는다.
  Future<void> rearm() async {
    if (!_begun || _stopped) return;
    final now = clock();
    final plan = planWake(
      nowMs: now,
      policyAtMs: scheduler.nextAtMs,
      heartbeatAtMs: _nextHeartbeatMs(),
      batteryAtMs: _lastBatteryMs + batteryIntervalMs,
      minLeadMs: minLeadMs,
    );
    // 짧은 깨움(footstep:short)을 먼저 잡는다 — 알람 사이클이면 응답보다 먼저 네이티브에 닿는다.
    _planShort(plan.shortAtMs, now);
    if (!_fallback) {
      try {
        await wake.arm(plan.alarmAtMs);
        _armedAtMs = plan.alarmAtMs;
        return;
      } catch (error) {
        // 거는 사이 멈췄다(stop이 이미 releaseAll했다) — 3시간짜리 footstep:fallback을 새로 잡지 않는다.
        if (_stopped) return;
        await _enterFallback(error);
      }
    }
    if (_stopped) return;
    _planFallbackTimer(plan.alarmAtMs, now);
  }

  /// 깨어 있을 때 오는 5초 repeat에서 부른다. 걸어 둔 알람이 10초 넘게 오지 않았으면 오류로 남기고 바로 한 번 돈다.
  Future<void> checkMissed() async {
    final armed = _armedAtMs;
    if (!_begun || _stopped || _fallback || _inCycle || armed == null) return;
    final now = clock();
    if (now <= armed + missedAfterMs) return;
    _armedAtMs = null;
    onError('wake', 'missed alarm: 예약 $armed보다 ${now - armed}ms 늦었다');
    await _serial(() => _drainedCycle(WakeReason.missed, scheduledAtMs: armed, holdStartMs: now));
  }

  /// 알람·걸음 센서·wakelock을 거두고 등록을 푼다. 실행기를 멈추기 전에 부른다 — 실행기가 멈추며 예약을 취소할 때 알람을
  /// 다시 걸지 않게 하고, 마지막 걸음을 아직 도는 실행기에 넘긴다.
  Future<void> stop() async {
    if (_stopped) return;
    _stopped = true;
    _shortTimer?.cancel();
    _fallbackTimer?.cancel();
    // 도는 중인 사이클(배터리 읽기·디스크 쓰기를 기다리는 중)이 끝나기를 기다린다. 기다리지 않으면 그 사이클이 stop 뒤에
    // 이어 돌아 wakes.csv·battery.csv 줄을 쓰는데, 그때는 PolicyRecorder가 실행기를 멈추고 파일을 닫은 뒤라 마지막 줄을
    // 잃는다. 그 뒤에 줄을 선 사이클은 _stopped를 보고 네이티브를 부르지 않고 바로 끝나므로 서로 기다리다 막히지 않는다.
    await _tail;
    await _guard(wake.disarm);
    if (usesSteps) {
      // 네이티브 stopSteps는 걸음 버퍼를 비운다. 그 전에 꺼내야 세션 마지막 걸음을 잃지 않는다. 앞서 보낸 drainSteps의
      // 응답이 이보다 먼저 닿으므로, 멈추는 사이 도착한 걸음까지 모두 모인 뒤 넘긴다.
      await _guard(() async => _pendingSteps.addAll((await wake.drainSteps()).steps));
      try {
        _deliverSteps(_takePendingSteps());
      } catch (error) {
        onError('wake', error);
      }
      await _guard(wake.stopSteps);
    }
    await _guard(wake.releaseAll);
    await _guard(wake.unregister);
  }

  /// 다음 걸음 확인 시각(설계 11장). 걸음을 쓰지 않으면 null이다. 적응 간격이면 마지막 깸에 새 걸음을 넘겼거나 마지막 새
  /// 걸음이 그 깸보다 [idleAfterMs] 안쪽일 때 [heartbeatMs] 뒤, 아니면 [idleHeartbeatMs] 뒤다. 늦은 알람이 60초보다 오래된
  /// 걸음을 넘겨도 다음은 [heartbeatMs]다. 마지막 깸 기준이라 사이클 밖에서 다시 걸어도(측위 결과 등) 같은 시각이다.
  int? _nextHeartbeatMs() {
    final beat = heartbeatMs;
    if (beat == null) return null;
    final idle = idleHeartbeatMs;
    final after = idleAfterMs;
    if (idle == null || after == null) return _lastWakeMs + beat;
    final walking = _newStepsAtLastWake || _lastWakeMs - (_lastNewStepMs ?? _lastWakeMs) < after;
    return _lastWakeMs + (walking ? beat : idle);
  }

  void _onScheduleChanged() {
    // 사이클 안의 변화는 사이클 끝에 한 번 건다. 사이클 밖의 변화(측위 결과 처리 등)는 한 마이크로태스크로 모아 한 번 건다.
    if (_inCycle || _rearmQueued) return;
    _rearmQueued = true;
    scheduleMicrotask(() {
      _rearmQueued = false;
      unawaited(rearm());
    });
  }

  /// 짧은 깨움·놓친 알람·fallback 사이클. 걸음을 쓰면 FIFO를 직접 비운 뒤 알람 사이클과 같은 순서로 돈다.
  Future<void> _drainedCycle(String reason,
      {required int scheduledAtMs, required int holdStartMs, bool releaseShort = false}) async {
    // 앞 사이클 뒤에 줄을 섰다가 멈춘 뒤에 차례가 왔다. stop이 이미 걸음 센서를 멈추고(stopSteps) 등록을 풀었을 수 있으니
    // 네이티브를 부르지 않는다. 잡아 둔 footstep:short는 stop의 releaseAll이 놓는다.
    if (!_begun || _stopped) return;
    final firedAtMs = clock();
    var timedOut = false;
    if (usesSteps) {
      try {
        final drained = await wake.drainSteps();
        _pendingSteps.addAll(drained.steps);
        timedOut = drained.flushTimedOut;
      } catch (error) {
        onError('wake', error);
      }
    }
    await _cycle(
      reason: timedOut ? '$reason${WakeReason.flushTimeoutSuffix}' : reason,
      firedAtMs: firedAtMs,
      scheduledAtMs: scheduledAtMs,
      holdStartMs: holdStartMs,
      releaseShort: releaseShort,
    );
  }

  Future<void> _cycle({
    required String reason,
    required int firedAtMs,
    required int scheduledAtMs,
    required int holdStartMs,
    bool releaseShort = false,
  }) async {
    if (!_begun || _stopped) return;
    _inCycle = true;
    try {
      final now = clock();
      _lastWakeMs = now;
      // 1. 걸음(이벤트 시각순) → 실행기. 정책은 이벤트 시각으로 판단한다. 모아 둔 것 전부다(알람·drainSteps 모두).
      final steps = _takePendingSteps();
      _newStepsAtLastWake = _deliverSteps(steps);
      // 2. 걸음 상태 합성의 시계
      for (final reading in _synth.advance(now)) {
        addOsStep(reading);
      }
      // 3. 만기된 정책 예약. wakeups.csv의 지연은 실제로 깬 시각 기준이다.
      _runDue();
      // 4. OS 센서판 감지기의 시계
      advanceDetectorClock();
      // 5. 배터리(마지막 기록 뒤 30초)
      if (now - _lastBatteryMs >= batteryIntervalMs) {
        _lastBatteryMs = now;
        await readBattery();
      }
      // 6. wakes.csv 한 줄과 쓰기
      final delayMs = firedAtMs - scheduledAtMs;
      if (reason.startsWith(WakeReason.alarm) && delayMs > lateWarnMs && _lateWarnings < maxLateWarnings) {
        _lateWarnings++;
        onError('wake', 'late alarm: ${delayMs}ms 늦게 깼다(예약 $scheduledAtMs)');
      }
      int? oldest;
      for (final event in steps) {
        oldest = oldest == null ? event.tMs : math.min(oldest, event.tMs);
      }
      writeRow([
        firedAtMs,
        reason,
        scheduledAtMs,
        delayMs,
        steps.length,
        // 걸음을 실행기에 넘긴 시각(1단계의 now) 기준이다. 넘긴 걸음은 모두 그 전에 네이티브에서 꺼낸 것이라 음수가 되지 않는다.
        oldest == null ? null : now - oldest,
        clock() - holdStartMs,
      ]);
      await flush();
    } catch (error) {
      onError('wake', error);
    } finally {
      _inCycle = false;
      // 7. 다음 알람을 건 뒤에 끝난다(설계 4-3) — 알람 사이클이면 그때 네이티브가 footstep:wake를 놓는다.
      await rearm();
      // 도는 중에 멈췄으면 stop의 releaseAll이 놓는다 — 여기서 따로 놓지 않는다.
      if (releaseShort && !_stopped && _shortAtMs == null && _shortHeldSinceMs != null) {
        _shortHeldSinceMs = null;
        await _guard(() => wake.release(WakeHoldTag.short));
      }
    }
  }

  /// 모아 둔 걸음을 비워 돌려준다. 걸음 센서를 켠 시각보다 이른 이벤트는 켠 시각으로 끌어올린다.
  ///
  /// 왜: 누적 걸음 센서(TYPE_STEP_COUNTER)는 등록하자마자 현재 값을 한 번 주는데, 그 이벤트의 시각은 폰이 마지막으로 센
  /// 걸음의 시각이라 기록을 시작하기 몇 시간 전일 수 있다(실기기에서 약 2.5시간 전). 그대로 넘기면 정책이 그 시각을 '지금'으로
  /// 알고 정지 타이머를 이미 지난 시각에 걸어 첫 깸에서 정지 확인 측위를 곧바로 내고, oldest_step_lag_ms도 시간 단위로
  /// 나온다. 깨움 체제(pedometer 플러그인, 받은 시각으로 찍는다)와 재생기에서는 첫 걸음 값이 시작 즈음에 오므로 그쪽과 맞추는
  /// 것이기도 하다. 걸음 수 자체는 그대로 쓰고 시각만 올린다. 끌어올린 뒤의 순서는 [_deliverSteps]가 시각순·받은 순서로 정한다.
  List<StepEvent> _takePendingSteps() {
    final floor = _stepsStartedAtMs;
    final steps = [
      for (final event in _pendingSteps)
        if (floor != null && event.tMs < floor)
          StepEvent(kind: event.kind, value: event.value, tMs: floor)
        else
          event,
    ];
    _pendingSteps.clear();
    return steps;
  }

  /// 걸음을 실행기에 넘기고, 그중 새 걸음이 있었는지 돌려준다(걸음 확인 적응 간격). 새 걸음은 감지 걸음, 또는 이 세션에서
  /// 앞서 본 누적값보다 큰 누적값이다 — 걸음 센서를 켜자마자 오는 첫 누적값은 기준일 뿐이다. 시각은 끌어올린 이벤트 시각이다.
  bool _deliverSteps(List<StepEvent> steps) {
    // 이벤트 시각순, 같은 시각은 받은 순서(List.sort는 안정 정렬이 아니라 번호로 정렬한다).
    final order = List<int>.generate(steps.length, (i) => i)
      ..sort((a, b) {
        final byTime = steps[a].tMs.compareTo(steps[b].tMs);
        return byTime != 0 ? byTime : a.compareTo(b);
      });
    var stepped = false;
    void newStep(int tMs) {
      stepped = true;
      final last = _lastNewStepMs;
      _lastNewStepMs = last == null ? tMs : math.max(last, tMs);
    }

    for (final i in order) {
      final event = steps[i];
      if (event.kind == StepEvent.counter) {
        final last = _lastCounter;
        if (last != null && event.value > last) newStep(event.tMs);
        _lastCounter = event.value;
        addOsStep(OsStepReading(tMs: event.tMs, kind: OsStepReading.count, value: '${event.value}'));
      } else if (event.kind == StepEvent.detector) {
        newStep(event.tMs);
        for (final reading in _synth.onStep(event.tMs)) {
          addOsStep(reading);
        }
      }
    }
    return stepped;
  }

  void _runDue() {
    // 재생기처럼 하나씩 꺼내 부른다: 앞 콜백이 같은 묶음의 다른 예약을 취소하면(측위 감시 등) 그 예약은 부르지 않고,
    // 지금 시각에 새로 건 예약(지난 시각은 실행기가 지금으로 당긴다)은 이번 깸에서 부른다. 꺼낼 때마다 시계를 다시 보고,
    // 상한까지만 돈다.
    for (var round = 0; round < maxDueRounds; round++) {
      final callback = scheduler.takeNextDue(clock());
      if (callback == null) return;
      try {
        callback();
      } catch (error) {
        onError('wake', error);
      }
    }
  }

  void _planShort(int? atMs, int nowMs) {
    if (atMs == _shortAtMs) return;
    _shortTimer?.cancel();
    _shortTimer = null;
    _shortAtMs = atMs;
    if (atMs == null) {
      // 짧은 깨움이 필요 없어졌다(예약이 취소되거나 알람 사이클이 먼저 처리함). 잡아 둔 것을 놓는다. 짧은 깨움 사이클
      // 자신의 마지막 놓기는 _cycle의 releaseShort가 맡는다 — 그때는 _shortAtMs가 이미 null이라 위 첫 줄에서 돌아간다.
      if (_shortHeldSinceMs != null) {
        _shortHeldSinceMs = null;
        unawaited(_guard(() => wake.release(WakeHoldTag.short)));
      }
      return;
    }
    _shortHeldSinceMs ??= nowMs;
    unawaited(_guard(() => wake.acquire(WakeHoldTag.short, shortHoldMs)));
    _shortTimer = _startTimer(Duration(milliseconds: math.max(0, atMs - nowMs)), () {
      _shortTimer = null;
      _shortAtMs = null;
      final heldSince = _shortHeldSinceMs ?? atMs;
      unawaited(_serial(() =>
          _drainedCycle(WakeReason.short, scheduledAtMs: atMs, holdStartMs: heldSince, releaseShort: true)));
    });
  }

  void _planFallbackTimer(int atMs, int nowMs) {
    _fallbackTimer?.cancel();
    _fallbackTimer = _startTimer(Duration(milliseconds: math.max(0, atMs - nowMs)), () {
      _fallbackTimer = null;
      unawaited(_serial(() => _drainedCycle(WakeReason.timer, scheduledAtMs: atMs, holdStartMs: clock())));
    });
  }

  Future<void> _enterFallback(Object error) async {
    if (_fallback) return;
    _fallback = true;
    _armedAtMs = null;
    onError('wake',
        'fallback awake: 알람을 걸지 못해 footstep:fallback을 잡고 깨움 체제처럼 돈다 — 이 회차는 비교에서 뺀다($error)');
    await _guard(() => wake.acquire(WakeHoldTag.fallback, fallbackHoldMs));
  }

  /// 사이클을 한 줄로 세운다(알람·짧은 깨움·놓친 알람이 겹쳐도 차례로 돈다). 앞 사이클이 실패해도 다음은 돈다.
  Future<void> _serial(Future<void> Function() body) {
    final run = _tail.then((_) => body());
    _tail = run.catchError((Object _) {});
    return run;
  }

  Future<void> _guard(Future<void> Function() body) async {
    try {
      await body();
    } catch (error) {
      onError('wake', error);
    }
  }
}
