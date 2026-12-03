import 'dart:async';

import 'package:app/features/footsteps/recording/sleep/alarm_wake_scheduler.dart';
import 'package:app/features/footsteps/recording/sleep/wake_cycle.dart';
import 'package:device_probe/device_probe.dart';
import 'package:flutter_test/flutter_test.dart';

import 'fake_wake_api.dart';

const t0 = 1794227600000;

/// 손으로 부르는 타이머. 사이클의 짧은 깨움·fallback 타이머를 실제 시간 없이 시험한다.
class _FakeTimer implements Timer {
  _FakeTimer(this.delay, this._callback);

  final Duration delay;
  final void Function() _callback;
  bool _active = true;

  @override
  bool get isActive => _active;

  @override
  int get tick => 0;

  @override
  void cancel() => _active = false;

  void fire() {
    if (!_active) return;
    _active = false;
    _callback();
  }
}

/// drainSteps의 응답을 붙잡아 둘 수 있는 대역. 네이티브 걸음 버퍼 하나를 알람과 drainSteps가 나눠 꺼내는 경합을 흉내 낸다.
class _GatedDrainWakeApi extends FakeWakeApi {
  /// 있으면 drainSteps가 꺼낸 값을 이 Completer가 끝날 때까지 들고 있다.
  Completer<void>? drainGate;

  @override
  Future<StepDrain> drainSteps() async {
    final drained = await super.drainSteps();
    await drainGate?.future;
    return drained;
  }
}

/// WakeCycle과 그 주변(네이티브·실행기·파일)을 기록하는 대역 묶음.
class _Harness {
  _Harness({int? heartbeatMs, int? idleHeartbeatMs, int? idleAfterMs, this.flushThrows = false, FakeWakeApi? wake})
      : wake = wake ?? FakeWakeApi() {
    cycle = WakeCycle(
      wake: this.wake,
      scheduler: scheduler,
      clock: () => now,
      addOsStep: (r) => events.add('os:${r.kind}=${r.value}@${r.tMs}'),
      advanceDetectorClock: () => events.add('clock@$now'),
      readBattery: () async {
        events.add('battery@$now');
        await batteryGate?.future;
      },
      writeRow: rows.add,
      flush: () async {
        events.add('flush');
        if (flushThrows) throw StateError('디스크 가득');
      },
      onError: (source, error) => errors.add('$source: $error'),
      heartbeatMs: heartbeatMs,
      idleHeartbeatMs: idleHeartbeatMs,
      idleAfterMs: idleAfterMs,
      startTimer: (delay, callback) {
        final timer = _FakeTimer(delay, callback);
        timers.add(timer);
        return timer;
      },
    );
  }

  final bool flushThrows;

  /// 있으면 배터리 읽기가 이 Completer가 끝날 때까지 기다린다(사이클이 도는 중에 stop이 오는 시험).
  Completer<void>? batteryGate;
  int now = t0;
  final FakeWakeApi wake;
  final scheduler = AlarmWakeScheduler();
  final events = <String>[];
  final rows = <List<Object?>>[];
  final errors = <String>[];
  final timers = <_FakeTimer>[];
  late final WakeCycle cycle;

  Future<void> alarm({int? scheduledAtMs, List<StepEvent> steps = const [], bool flushTimedOut = false}) =>
      cycle.onAlarm(WakeSignal(
        firedAtMs: now,
        scheduledAtMs: scheduledAtMs ?? now,
        steps: steps,
        flushTimedOut: flushTimedOut,
      ));

  List<String> get arms => [for (final line in wake.log) if (line.startsWith('arm:')) line];
}

void main() {
  test('알람 한 번: 걸음(시각순) → 상태 합성 → 만기 예약 → 감지기 시계 → 배터리 → wakes.csv, 그리고 다시 건다', () async {
    final h = _Harness(heartbeatMs: 5000);
    await h.cycle.begin(batteryReadAtMs: t0);
    h.scheduler.schedule(t0 + 29000, () => h.events.add('due:a'));
    await pumpEventQueue();
    h.now = t0 + 30000;
    h.wake.log.clear();

    await h.alarm(scheduledAtMs: t0 + 29990, steps: const [
      StepEvent(kind: StepEvent.detector, value: 1, tMs: t0 + 27500),
      StepEvent(kind: StepEvent.counter, value: 101, tMs: t0 + 27000),
      StepEvent(kind: StepEvent.detector, value: 1, tMs: t0 + 27000),
    ]);

    expect(h.events, [
      'os:count=101@${t0 + 27000}', // 같은 시각이면 받은 순서
      'os:status=walking@${t0 + 27500}', // 두 번째 걸음에서 walking(pedometer 규칙)
      'due:a',
      'clock@${t0 + 30000}',
      'battery@${t0 + 30000}', // 마지막 배터리 뒤 30초
      'flush',
    ]);
    // t_ms, reason, scheduled_ms, delay_ms, steps, oldest_step_lag_ms, held_ms
    expect(h.rows.single, [t0 + 30000, 'alarm', t0 + 29990, 10, 3, 3000, 0]);
    expect(h.wake.log, ['arm:${t0 + 35000}']); // 걸음 확인: 깬 시각 + 5초
  });

  test('응답(onAlarm의 Future)은 다음 알람을 건 뒤에야 끝난다', () async {
    final h = _Harness();
    await h.cycle.begin(batteryReadAtMs: t0);
    h.wake.armGate = Completer<void>();
    h.now = t0 + 30000;
    var acknowledged = false;

    final done = h.alarm().then((_) => acknowledged = true);
    await pumpEventQueue();
    expect(h.wake.log.last, 'arm:${t0 + 60000}');
    expect(acknowledged, isFalse);

    h.wake.armGate!.complete();
    await done;
    expect(acknowledged, isTrue);
  });

  test('사이클 안에서 예외가 나도 오류로 남기고, 다시 건 뒤 응답한다', () async {
    final h = _Harness(flushThrows: true);
    await h.cycle.begin(batteryReadAtMs: t0);
    h.scheduler.schedule(t0 + 10000, () => throw StateError('정책 오류'));
    await pumpEventQueue();
    h.now = t0 + 10000;
    h.wake.log.clear();

    await h.alarm();

    expect(h.errors, [contains('정책 오류'), contains('디스크 가득')]);
    expect(h.rows, hasLength(1));
    expect(h.arms, ['arm:${t0 + 30000}']);
  });

  test('배터리는 마지막으로 읽은 뒤 30초가 지난 깸에서만 읽는다', () async {
    final h = _Harness(heartbeatMs: 5000);
    await h.cycle.begin(batteryReadAtMs: t0);
    for (var k = 1; k <= 7; k++) {
      h.now = t0 + k * 5000;
      await h.alarm();
    }
    expect([for (final e in h.events) if (e.startsWith('battery')) e], ['battery@${t0 + 30000}']);
  });

  test('다음 알람: 걸음 확인은 깬 시각 + 5초이고, 걸음을 쓰지 않으면 1시간 예약보다 배터리 30초가 먼저다', () async {
    final h = _Harness(heartbeatMs: 5000);
    await h.cycle.begin(batteryReadAtMs: t0);
    expect(h.arms, ['arm:${t0 + 5000}']);

    h.now = t0 + 7000; // 2초 늦게 깼다
    await h.alarm(scheduledAtMs: t0 + 5000);
    expect(h.arms.last, 'arm:${t0 + 12000}');

    final e = _Harness();
    await e.cycle.begin(batteryReadAtMs: t0);
    e.scheduler.schedule(t0 + 3600000, () {});
    await pumpEventQueue();
    expect(e.arms.last, 'arm:${t0 + 30000}');
  });

  test('5초보다 가까운 예약은 footstep:short를 잡고 타이머로 깨며, 그 사이클이 걸음을 꺼내고 다시 건 뒤 놓는다', () async {
    final h = _Harness(heartbeatMs: 5000);
    await h.cycle.begin(batteryReadAtMs: t0);
    h.wake.log.clear();

    h.scheduler.schedule(t0 + 2000, () => h.events.add('due:soon'));
    await pumpEventQueue();
    expect(h.wake.log, ['acquire:footstep:short:6000', 'arm:${t0 + 5000}']);
    expect(h.timers.single.delay, const Duration(milliseconds: 2000));

    h.wake.drains.add(const StepDrain(steps: [StepEvent(kind: StepEvent.counter, value: 7, tMs: t0 + 1500)]));
    h.now = t0 + 2000;
    h.wake.log.clear();
    h.timers.single.fire();
    await pumpEventQueue();

    expect(h.events, containsAllInOrder(['os:count=7@${t0 + 1500}', 'due:soon']));
    expect(h.rows.single, [t0 + 2000, 'short', t0 + 2000, 0, 1, 500, 2000]);
    expect(h.wake.log, ['drainSteps', 'arm:${t0 + 7000}', 'release:footstep:short']);
  });

  test('예약이 취소돼 짧은 깨움이 필요 없어지면 타이머를 거두고 footstep:short를 놓는다', () async {
    final h = _Harness();
    await h.cycle.begin(batteryReadAtMs: t0);
    final handle = h.scheduler.schedule(t0 + 2000, () {});
    await pumpEventQueue();
    h.wake.log.clear();

    h.scheduler.cancel(handle);
    await pumpEventQueue();

    expect(h.timers.single.isActive, isFalse);
    expect(h.wake.log, ['release:footstep:short', 'arm:${t0 + 30000}']);
  });

  test('걸어 둔 알람이 10초 넘게 오지 않으면 repeat에서 오류로 남기고 바로 한 번 돈다', () async {
    final h = _Harness();
    await h.cycle.begin(batteryReadAtMs: t0); // t0 + 30초에 걸었다

    h.now = t0 + 40000;
    await h.cycle.checkMissed();
    expect(h.rows, isEmpty); // 10초까지는 기다린다

    h.now = t0 + 40001;
    await h.cycle.checkMissed();
    expect(h.errors.single, contains('missed alarm'));
    expect(h.rows.single[1], 'missed');
    expect(h.events, contains('battery@${t0 + 40001}'));
    expect(h.arms.last, 'arm:${t0 + 70001}');
  });

  test('알람을 걸지 못하면 footstep:fallback을 잡고 fallback awake를 남긴 뒤 Dart 타이머로 돈다', () async {
    final h = _Harness();
    h.wake.armThrows = true;
    await h.cycle.begin(batteryReadAtMs: t0);

    expect(h.cycle.isFallback, isTrue);
    expect(h.errors.single, contains('fallback awake'));
    expect(h.wake.log, contains('acquire:footstep:fallback:10800000'));
    final timer = h.timers.single;
    expect(timer.delay, const Duration(seconds: 30));

    h.now = t0 + 30000;
    h.wake.log.clear();
    timer.fire();
    await pumpEventQueue();

    expect(h.rows.single[1], 'timer');
    expect(h.arms, isEmpty); // 다시 알람을 걸려 하지 않는다
    expect(h.timers.last.delay, const Duration(seconds: 30));
    expect(h.timers.last.isActive, isTrue);
  });

  test('2초 넘게 늦은 알람은 meta 경고로도 남기되 20번까지만, flush 시간 초과는 reason에 붙는다', () async {
    final h = _Harness();
    await h.cycle.begin(batteryReadAtMs: t0);
    for (var k = 1; k <= 25; k++) {
      h.now = t0 + k * 30000 + 2500;
      await h.alarm(scheduledAtMs: t0 + k * 30000, flushTimedOut: k == 1);
    }

    expect(h.errors.where((e) => e.contains('late alarm')), hasLength(WakeCycle.maxLateWarnings));
    expect(h.rows.first[1], 'alarm+flush_timeout');
    expect(h.rows.first[3], 2500);
    expect(h.rows[1][1], 'alarm');
  });

  test('시작 전(begin 전)이나 멈춘 뒤에 온 알람은 아무 일도 하지 않고 바로 응답한다', () async {
    final h = _Harness();
    await h.alarm();
    expect(h.rows, isEmpty);
    expect(h.arms, isEmpty);

    await h.cycle.begin(batteryReadAtMs: t0);
    await h.cycle.stop();
    h.wake.log.clear();
    h.now = t0 + 30000;
    await h.alarm();
    expect(h.rows, isEmpty);
    expect(h.wake.log, isEmpty);
  });

  test('attach는 알람 받을 곳으로 등록하고, 걸음을 쓰면 걸음 센서(누적·감지)를 켠다', () async {
    final steps = _Harness(heartbeatMs: 5000);
    await steps.cycle.attach();
    expect(steps.wake.log, ['register', 'startSteps:true:true']);
    expect(steps.wake.onWake, isNotNull);

    final plain = _Harness();
    await plain.cycle.attach();
    expect(plain.wake.log, ['register']);

    final broken = _Harness(heartbeatMs: 5000);
    broken.wake.startStepsResult = false;
    await expectLater(broken.cycle.attach(), throwsStateError);
  });

  test('stop은 마지막 걸음을 꺼내 넘긴 뒤 알람·걸음 센서·wakelock을 거두고 등록을 풀며, 그 뒤 예약이 바뀌어도 다시 걸지 않는다',
      () async {
    final h = _Harness(heartbeatMs: 5000);
    await h.cycle.attach();
    await h.cycle.begin(batteryReadAtMs: t0);
    h.wake.log.clear();
    // 네이티브 stopSteps는 걸음 버퍼를 비운다 — 그 전에 꺼내야 세션 마지막 걸음을 잃지 않는다.
    h.wake.drains.add(const StepDrain(steps: [StepEvent(kind: StepEvent.counter, value: 55, tMs: t0 + 900)]));

    await h.cycle.stop();
    expect(h.wake.log, ['disarm', 'drainSteps', 'stopSteps', 'releaseAll', 'unregister']);
    expect(h.events, ['os:count=55@${t0 + 900}']);

    h.scheduler.schedule(t0 + 60000, () {});
    await pumpEventQueue();
    expect(h.arms, isEmpty);
  });

  test('멈추는 사이 응답을 기다리던 drainSteps의 걸음도 stop이 시각순으로 넘긴다', () async {
    final wake = _GatedDrainWakeApi();
    final h = _Harness(heartbeatMs: 5000, wake: wake);
    await h.cycle.begin(batteryReadAtMs: t0);
    h.scheduler.schedule(t0 + 2000, () {});
    await pumpEventQueue();
    wake.drainGate = Completer<void>();
    wake.drains
      ..add(const StepDrain(steps: [StepEvent(kind: StepEvent.counter, value: 20, tMs: t0 + 1500)]))
      ..add(const StepDrain(steps: [StepEvent(kind: StepEvent.counter, value: 21, tMs: t0 + 1800)]));
    h.now = t0 + 2000;
    h.timers.single.fire(); // 짧은 깨움 사이클이 drainSteps 응답을 기다린다
    await pumpEventQueue();

    final stopped = h.cycle.stop();
    await pumpEventQueue();
    wake.drainGate!.complete();
    await stopped;
    await pumpEventQueue();

    expect([for (final e in h.events) if (e.startsWith('os:')) e],
        ['os:count=20@${t0 + 1500}', 'os:count=21@${t0 + 1800}']);
    expect(h.rows, isEmpty); // 멈춘 뒤라 사이클은 돌지 않는다
  });

  test('네이티브 걸음 버퍼는 알람과 drainSteps가 나눠 꺼낸다 — 꺼낸 순서대로 모아 시각순으로 한 번씩만 넘긴다', () async {
    final wake = _GatedDrainWakeApi();
    final h = _Harness(heartbeatMs: 5000, wake: wake);
    await h.cycle.begin(batteryReadAtMs: t0);
    h.scheduler.schedule(t0 + 4900, () => h.events.add('due:soon'));
    await pumpEventQueue();

    // 짧은 깨움이 drainSteps를 부르고 응답을 기다리는 사이에 알람이 왔다. 네이티브에서는 알람 수신기가 앞 걸음을 먼저
    // 꺼냈고, drainSteps가 그 뒤 걸음을 꺼냈다 — 그러니 drainSteps의 응답이 알람보다 늦게 Dart에 닿는다.
    wake.drainGate = Completer<void>();
    wake.drains.add(const StepDrain(steps: [StepEvent(kind: StepEvent.counter, value: 12, tMs: t0 + 4800)]));
    h.now = t0 + 4900;
    h.timers.single.fire();
    await pumpEventQueue();
    h.now = t0 + 5000;
    final alarmDone = h.alarm(steps: const [StepEvent(kind: StepEvent.counter, value: 10, tMs: t0 + 4000)]);
    await pumpEventQueue();
    wake.drainGate!.complete();
    await alarmDone;

    expect([for (final e in h.events) if (e.startsWith('os:')) e],
        ['os:count=10@${t0 + 4000}', 'os:count=12@${t0 + 4800}']);
    // 먼저 돈 짧은 깨움이 둘 다 넘겼고, 뒤의 알람 사이클에는 넘길 걸음이 없다.
    expect([for (final r in h.rows) (r[1], r[4])], [('short', 2), ('alarm', 0)]);
  });

  test('만기된 예약은 재생기처럼 하나씩 꺼내 부른다 — 앞 콜백이 취소한 예약은 부르지 않고, 지금 시각에 새로 건 예약은 같은 깸에서 부른다',
      () async {
    final h = _Harness();
    await h.cycle.begin(batteryReadAtMs: t0);
    late final Object b;
    h.scheduler.schedule(t0 + 10000, () {
      h.events.add('due:a');
      h.scheduler.cancel(b);
      h.scheduler.schedule(h.now, () => h.events.add('due:c'));
    });
    b = h.scheduler.schedule(t0 + 10000, () => h.events.add('due:b'));
    await pumpEventQueue();
    h.now = t0 + 10000;

    await h.alarm();

    expect([for (final e in h.events) if (e.startsWith('due:')) e], ['due:a', 'due:c']);
  });

  test('멈추는 사이 알람 걸기가 실패해도 footstep:fallback을 새로 잡거나 타이머를 걸지 않는다', () async {
    final h = _Harness();
    h.wake.armGate = Completer<void>();
    h.wake.armThrows = true;
    final begun = h.cycle.begin(batteryReadAtMs: t0);
    await pumpEventQueue();

    await h.cycle.stop();
    h.wake.armGate!.complete();
    await begun;

    expect(h.wake.log, everyElement(isNot(startsWith('acquire:footstep:fallback'))));
    expect(h.timers, isEmpty);
    expect(h.cycle.isFallback, isFalse);
  });

  test('stop은 도는 중인 사이클이 wakes.csv 줄을 쓰고 디스크에 쓴 뒤에야 거두기 시작한다 — 마지막 줄을 잃지 않게', () async {
    final h = _Harness();
    await h.cycle.begin(batteryReadAtMs: t0);
    h.batteryGate = Completer<void>();
    h.now = t0 + 30000;
    final alarmDone = h.alarm(); // 배터리 읽기에서 멈춰 있다
    await pumpEventQueue();
    expect(h.events, contains('battery@${t0 + 30000}'));
    h.wake.log.clear();

    var stopped = false;
    final stopDone = h.cycle.stop().then((_) => stopped = true);
    await pumpEventQueue();
    expect(stopped, isFalse);
    expect(h.wake.log, isEmpty); // 사이클이 끝나기 전에는 거두지 않는다

    h.batteryGate!.complete();
    await alarmDone;
    await stopDone;
    expect(h.rows.single[1], 'alarm');
    expect(h.events.last, 'flush');
    expect(h.wake.log, ['disarm', 'releaseAll', 'unregister']); // 멈춘 뒤라 다시 걸지 않는다
  });

  test('멈춘 뒤 차례가 온 짧은 깨움 사이클은 drainSteps를 부르지 않는다(stopSteps·unregister 뒤에 네이티브를 부르지 않게)',
      () async {
    final h = _Harness(heartbeatMs: 5000);
    await h.cycle.begin(batteryReadAtMs: t0);
    h.scheduler.schedule(t0 + 2000, () {});
    await pumpEventQueue();
    final shortTimer = h.timers.single;
    h.batteryGate = Completer<void>();
    h.now = t0 + 30000;
    final alarmDone = h.alarm(); // 알람 사이클이 배터리 읽기에서 멈춰 있다
    await pumpEventQueue();
    shortTimer.fire(); // 짧은 깨움 사이클이 그 뒤에 줄을 선다
    await pumpEventQueue();
    h.wake.log.clear();

    final stopDone = h.cycle.stop();
    await pumpEventQueue();
    h.batteryGate!.complete();
    await alarmDone;
    await stopDone;
    await pumpEventQueue();

    expect(h.wake.log, ['disarm', 'drainSteps', 'stopSteps', 'releaseAll', 'unregister']);
    expect(h.rows.single[1], 'alarm');
  });

  test('도는 중에 멈춘 짧은 깨움 사이클은 footstep:short를 따로 놓지 않는다 — stop의 releaseAll이 놓는다', () async {
    final h = _Harness(heartbeatMs: 5000);
    await h.cycle.begin(batteryReadAtMs: t0);
    h.scheduler.schedule(t0 + 2000, () {});
    await pumpEventQueue();
    h.batteryGate = Completer<void>();
    h.now = t0 + 30000;
    h.timers.single.fire(); // 짧은 깨움 사이클이 배터리 읽기에서 멈춰 있다
    await pumpEventQueue();
    expect(h.events, contains('battery@${t0 + 30000}'));
    h.wake.log.clear();

    final stopDone = h.cycle.stop();
    await pumpEventQueue();
    h.batteryGate!.complete();
    await stopDone;
    await pumpEventQueue();

    expect(h.rows.single[1], 'short');
    expect(h.wake.log, ['disarm', 'drainSteps', 'stopSteps', 'releaseAll', 'unregister']);
  });

  test('oldest_step_lag_ms는 깬 시각이 아니라 이번 사이클이 걸음을 실행기에 넘긴 시각으로 잰다 — 깬 뒤에 꺼낸 걸음도 음수가 되지 않는다',
      () async {
    final wake = _GatedDrainWakeApi();
    final h = _Harness(heartbeatMs: 5000, wake: wake);
    await h.cycle.begin(batteryReadAtMs: t0);
    h.scheduler.schedule(t0 + 2000, () {});
    await pumpEventQueue();
    wake.drainGate = Completer<void>();
    // flush를 기다리는 사이 걸음 하나가 더 왔다: 깬 시각(t0 + 2000)보다 늦다.
    wake.drains.add(const StepDrain(steps: [StepEvent(kind: StepEvent.counter, value: 7, tMs: t0 + 2200)]));
    h.now = t0 + 2000;
    h.timers.single.fire();
    await pumpEventQueue();
    h.now = t0 + 2300; // drainSteps 응답이 닿아 실행기에 넘기는 시각
    wake.drainGate!.complete();
    await pumpEventQueue();

    // t_ms, reason, scheduled_ms, delay_ms, steps, oldest_step_lag_ms, held_ms
    expect(h.rows.single, [t0 + 2000, 'short', t0 + 2000, 0, 1, 100, 2300]);
  });

  group('걸음 센서를 켠 시각보다 이른 이벤트', () {
    // 누적 걸음 센서는 등록하자마자 현재 값을 마지막 걸음을 센 때의 시각(몇 시간 전일 수 있다)으로 한 번 준다.
    const staleMs = 9001501;

    test('걸음 센서를 켠 시각으로 끌어올려 넘긴다 — 누적·감지 모두, 켠 뒤의 이벤트는 그대로, oldest_step_lag은 시간 단위가 되지 않는다', () async {
      final h = _Harness(heartbeatMs: 5000);
      await h.cycle.attach(); // 걸음 센서를 켠 시각 t0
      h.now = t0 + 500; // 실행기를 시작한 시각은 그 뒤다 — 켠 시각과 시작 사이의 걸음은 끌어올리지 않는다
      await h.cycle.begin(batteryReadAtMs: t0 + 500);
      h.now = t0 + 5000;

      await h.alarm(scheduledAtMs: t0 + 5000, steps: const [
        StepEvent(kind: StepEvent.counter, value: 4000, tMs: t0 - staleMs),
        StepEvent(kind: StepEvent.detector, value: 1, tMs: t0 - 9000000),
        StepEvent(kind: StepEvent.detector, value: 1, tMs: t0 + 1000),
        StepEvent(kind: StepEvent.counter, value: 4003, tMs: t0 + 2500),
      ]);

      expect([for (final e in h.events) if (e.startsWith('os:')) e], [
        'os:count=4000@$t0',
        // 둘째 감지 걸음(t0 + 1000)에서 walking. 첫 감지 걸음이 오래된 시각 그대로였다면 그 앞에 stopped가 끼었다.
        'os:status=walking@${t0 + 1000}',
        'os:count=4003@${t0 + 2500}',
        'os:status=stopped@${t0 + 3000}', // 마지막 감지 걸음(t0 + 1000) + 2초 — 깬 시각(t0 + 5000)이 4초를 지나 확정한다
      ]);
      // t_ms, reason, scheduled_ms, delay_ms, steps, oldest_step_lag_ms, held_ms
      expect(h.rows.single, [t0 + 5000, 'alarm', t0 + 5000, 0, 4, 5000, 0]);
    });

    test('끌어올린 이벤트끼리는 받은 순서를 지킨다(끌어올리기 전 시각순이 아니라 끌어올린 뒤 시각순, 같은 시각은 받은 순서)', () async {
      final h = _Harness(heartbeatMs: 5000);
      await h.cycle.attach();
      await h.cycle.begin(batteryReadAtMs: t0);
      h.now = t0 + 5000;

      await h.alarm(scheduledAtMs: t0 + 5000, steps: const [
        StepEvent(kind: StepEvent.counter, value: 51, tMs: t0 - 100),
        StepEvent(kind: StepEvent.counter, value: 50, tMs: t0 - staleMs),
        StepEvent(kind: StepEvent.counter, value: 52, tMs: t0 + 1000),
      ]);

      expect([for (final e in h.events) if (e.startsWith('os:')) e],
          ['os:count=51@$t0', 'os:count=50@$t0', 'os:count=52@${t0 + 1000}']);
    });

    test('drainSteps로 꺼낸 걸음(짧은 깨움)과 stop이 꺼낸 마지막 걸음도 끌어올린다', () async {
      final h = _Harness(heartbeatMs: 5000);
      await h.cycle.attach();
      await h.cycle.begin(batteryReadAtMs: t0);
      h.scheduler.schedule(t0 + 2000, () {});
      await pumpEventQueue();
      h.wake.drains.add(const StepDrain(steps: [StepEvent(kind: StepEvent.counter, value: 7, tMs: t0 - staleMs)]));
      h.now = t0 + 2000;
      h.timers.single.fire();
      await pumpEventQueue();

      // t_ms, reason, scheduled_ms, delay_ms, steps, oldest_step_lag_ms, held_ms
      expect(h.rows.single, [t0 + 2000, 'short', t0 + 2000, 0, 1, 2000, 2000]);

      h.wake.drains.add(const StepDrain(steps: [StepEvent(kind: StepEvent.counter, value: 8, tMs: t0 - staleMs)]));
      await h.cycle.stop();
      expect([for (final e in h.events) if (e.startsWith('os:')) e], ['os:count=7@$t0', 'os:count=8@$t0']);
    });

    test('걸음 센서를 켜지 않은(attach 전) 사이클은 이벤트 시각을 건드리지 않는다', () async {
      final h = _Harness(heartbeatMs: 5000);
      await h.cycle.begin(batteryReadAtMs: t0);
      h.now = t0 + 5000;

      await h.alarm(scheduledAtMs: t0 + 5000, steps: const [
        StepEvent(kind: StepEvent.counter, value: 4000, tMs: t0 - staleMs),
      ]);

      expect([for (final e in h.events) if (e.startsWith('os:')) e], ['os:count=4000@${t0 - staleMs}']);
    });
  });

  group('걸음 확인 적응 간격(2026-11-22): 걷는 동안 5초, 새 걸음이 60초 없으면 30초', () {
    _Harness adaptive() => _Harness(heartbeatMs: 5000, idleHeartbeatMs: 30000, idleAfterMs: 60000);

    test('시작부터 5초로 깨다가 새 걸음 없이 걸음 센서를 켠 지 60초가 지나면 30초로 깬다 — 누적 걸음의 첫 값(기준)과 늘지 않은 값은 걸음이 아니다',
        () async {
      final h = adaptive();
      await h.cycle.attach(); // 걸음 센서를 켠 시각 t0
      await h.cycle.begin(batteryReadAtMs: t0);
      expect(h.arms.last, 'arm:${t0 + 5000}');

      for (var k = 1; k <= 11; k++) {
        h.now = t0 + k * 5000;
        await h.alarm(steps: [
          // 누적 센서가 등록하자마자 주는 첫 값(몇 시간 전 시각 → 켠 시각으로 끌어올린다)은 기준이다.
          if (k == 1) const StepEvent(kind: StepEvent.counter, value: 4000, tMs: t0 - 9001501),
          if (k == 6) StepEvent(kind: StepEvent.counter, value: 4000, tMs: t0 + 29000), // 늘지 않았다
        ]);
        expect(h.arms.last, 'arm:${t0 + (k + 1) * 5000}', reason: '${k * 5}초 깸');
      }

      h.now = t0 + 60000;
      await h.alarm();
      expect(h.arms.last, 'arm:${t0 + 90000}'); // 새 걸음 없이 60초 — 30초 뒤(배터리 30초와 같은 때)

      h.now = t0 + 90000;
      await h.alarm();
      expect(h.arms.last, 'arm:${t0 + 120000}');

      // 적응 간격을 주지 않으면(걸음을 쓰는 예전 사이클) 60초가 지나도 5초다.
      final fixed = _Harness(heartbeatMs: 5000);
      await fixed.cycle.attach();
      await fixed.cycle.begin(batteryReadAtMs: t0);
      fixed.now = t0 + 60000;
      await fixed.alarm();
      expect(fixed.arms.last, 'arm:${t0 + 65000}');
    });

    test('쉬는 중에 새 걸음(누적값이 늘었다)이 오면 바로 다음 깸은 5초 뒤이고, 마지막 새 걸음의 이벤트 시각에서 60초가 지나면 다시 30초다',
        () async {
      final h = adaptive();
      await h.cycle.attach();
      await h.cycle.begin(batteryReadAtMs: t0);
      h.now = t0 + 5000;
      await h.alarm(steps: [StepEvent(kind: StepEvent.counter, value: 4000, tMs: t0 + 1000)]);
      h.now = t0 + 60000;
      await h.alarm();
      expect(h.arms.last, 'arm:${t0 + 90000}');

      h.now = t0 + 90000;
      await h.alarm(steps: [StepEvent(kind: StepEvent.counter, value: 4003, tMs: t0 + 88000)]);
      expect(h.arms.last, 'arm:${t0 + 95000}');

      for (var t = 95000; t <= 145000; t += 5000) {
        h.now = t0 + t;
        await h.alarm();
      }
      expect(h.arms.last, 'arm:${t0 + 150000}'); // 145초: 마지막 새 걸음(88초) 뒤 57초라 아직 5초

      h.now = t0 + 150000;
      await h.alarm();
      expect(h.arms.last, 'arm:${t0 + 180000}'); // 150초: 62초 — 다시 30초
    });

    test('감지 걸음도 새 걸음이고, 알람이 늦어 60초보다 오래된 새 걸음을 받아도 바로 다음 깸은 5초 뒤다(사이클 밖에서 다시 걸어도 같다)',
        () async {
      final h = adaptive();
      await h.cycle.attach();
      await h.cycle.begin(batteryReadAtMs: t0);
      h.now = t0 + 60000;
      await h.alarm();
      expect(h.arms.last, 'arm:${t0 + 90000}');

      h.now = t0 + 200000; // 90초 알람이 110초 늦게 왔다
      await h.alarm(
          scheduledAtMs: t0 + 90000, steps: [StepEvent(kind: StepEvent.detector, value: 1, tMs: t0 + 120000)]);
      expect(h.arms.last, 'arm:${t0 + 205000}');

      h.scheduler.schedule(t0 + 3600000, () {}); // 사이클 밖에서 예약이 바뀌어 다시 건다
      await pumpEventQueue();
      expect(h.arms.last, 'arm:${t0 + 205000}');

      // 새 걸음 없는 다음 깸은 마지막 새 걸음(120초) 뒤 85초라 쉰다: 30초 걸음 확인(235초)보다 배터리 기한(230초)이 이르다.
      h.now = t0 + 205000;
      await h.alarm();
      expect(h.arms.last, 'arm:${t0 + 230000}');
    });
  });
}
