import 'dart:async';

import 'package:device_probe/device_probe.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  const channel = MethodChannel('device_probe/wake');
  const codec = StandardMethodCodec();
  final messenger = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
  late List<MethodCall> calls;

  setUp(() {
    calls = [];
    messenger.setMockMethodCallHandler(channel, (call) async {
      calls.add(call);
      switch (call.method) {
        case 'capabilities':
          return <String, Object?>{
            'canScheduleExactAlarms': true,
            'ignoringBatteryOptimizations': false,
            'stepCounter': <String, Object?>{
              'name': 'step counter',
              'wakeUp': false,
              'fifoMax': 10000,
              'fifoReserved': 300,
            },
            'stepDetector': null,
          };
        case 'startSteps':
          return true;
        case 'drainSteps':
          return <String, Object?>{
            'flushTimedOut': true,
            'steps': [
              <String, Object?>{'kind': 'counter', 'value': 1520, 'tMs': 1794227600000},
            ],
          };
      }
      return null;
    });
  });

  tearDown(() {
    messenger.setMockMethodCallHandler(channel, null);
    channel.setMethodCallHandler(null);
  });

  /// 네이티브가 알람을 받아 Dart의 onWake를 부르는 것을 흉내 낸다. 돌려받는 값은 Dart의 응답이다.
  Future<ByteData?> sendWake(Map<String, Object?> args) =>
      messenger.handlePlatformMessage(channel.name, codec.encodeMethodCall(MethodCall('onWake', args)), null);

  test('capabilities는 정확 알람·배터리 최적화 제외·걸음 센서 정보를 옮기고, 없는 센서는 null이다', () async {
    final caps = await const WakeChannel().capabilities();
    expect(caps.canScheduleExactAlarms, isTrue);
    expect(caps.ignoringBatteryOptimizations, isFalse);
    expect(caps.stepCounter?.name, 'step counter');
    expect(caps.stepCounter?.wakeUp, isFalse);
    expect(caps.stepCounter?.fifoMax, 10000);
    expect(caps.stepCounter?.fifoReserved, 300);
    expect(caps.stepDetector, isNull);
  });

  test('알람·wakelock·걸음 센서 호출은 정한 메서드 이름과 인자로 간다', () async {
    const wake = WakeChannel();
    await wake.arm(1794227605000);
    await wake.disarm();
    await wake.acquire(WakeHoldTag.fix, 25000);
    await wake.release(WakeHoldTag.fix);
    await wake.releaseAll();
    expect(await wake.startSteps(counter: true, detector: true), isTrue);
    await wake.stopSteps();

    expect([for (final c in calls) '${c.method} ${c.arguments}'], [
      'arm {atEpochMs: 1794227605000}',
      'disarm null',
      'acquire {tag: footstep:fix, timeoutMs: 25000}',
      'release {tag: footstep:fix}',
      'releaseAll null',
      'startSteps {counter: true, detector: true}',
      'stopSteps null',
    ]);
  });

  test('wakelock 이름은 batterystats에서 찾을 이름 그대로다', () {
    expect([WakeHoldTag.wake, WakeHoldTag.fix, WakeHoldTag.short, WakeHoldTag.fallback],
        ['footstep:wake', 'footstep:fix', 'footstep:short', 'footstep:fallback']);
  });

  test('drainSteps는 걸음 이벤트와 flush 시간 초과를 옮긴다', () async {
    final drain = await const WakeChannel().drainSteps();
    expect(drain.flushTimedOut, isTrue);
    expect(drain.steps.single.kind, StepEvent.counter);
    expect(drain.steps.single.value, 1520);
    expect(drain.steps.single.tMs, 1794227600000);
  });

  test('register는 이 isolate를 알람 받을 곳으로 등록하고, onWake가 끝나야 응답한다', () async {
    final signals = <WakeSignal>[];
    final gate = Completer<void>();
    await const WakeChannel().register((signal) async {
      signals.add(signal);
      await gate.future;
    });
    expect(calls.single.method, 'register');

    var replied = false;
    final reply = sendWake({
      'firedAtMs': 1794227605012,
      'scheduledAtMs': 1794227605000,
      'flushTimedOut': false,
      'steps': [
        {'kind': 'detector', 'value': 1, 'tMs': 1794227603500},
        {'kind': 'counter', 'value': 1521, 'tMs': 1794227603510},
      ],
    }).then((data) {
      replied = true;
      return data;
    });
    await pumpEventQueue();

    // onWake가 아직 끝나지 않았다 → 네이티브는 footstep:wake를 계속 잡고 있다
    expect(replied, isFalse);
    final signal = signals.single;
    expect((signal.firedAtMs, signal.scheduledAtMs, signal.flushTimedOut), (1794227605012, 1794227605000, false));
    expect([for (final s in signal.steps) '${s.kind}:${s.value}@${s.tMs}'],
        ['detector:1@1794227603500', 'counter:1521@1794227603510']);

    gate.complete();
    expect(codec.decodeEnvelope((await reply)!), isNull);
    expect(replied, isTrue);
  });

  test('onWake가 실패해도 오류로 응답한다(네이티브는 그래도 footstep:wake를 놓는다)', () async {
    await const WakeChannel().register((_) async => throw StateError('사이클 오류'));

    final reply = await sendWake({'firedAtMs': 1, 'scheduledAtMs': 1, 'flushTimedOut': false, 'steps': const []});

    expect(() => codec.decodeEnvelope(reply!), throwsA(isA<PlatformException>()));
  });

  test('unregister는 네이티브에 알리고 알람 처리기를 거둔다', () async {
    const wake = WakeChannel();
    await wake.register((_) async {});
    await wake.unregister();

    expect([for (final c in calls) c.method], ['register', 'unregister']);
    // 처리기가 없으면 응답도 없다(null)
    expect(await sendWake({'firedAtMs': 1, 'scheduledAtMs': 1, 'flushTimedOut': false, 'steps': const []}), isNull);
  });

  test('네이티브 unregister가 실패해도 알람 처리기는 거둔다(오류는 그대로 알린다)', () async {
    const wake = WakeChannel();
    var woke = 0;
    await wake.register((_) async => woke++);
    messenger.setMockMethodCallHandler(channel, (call) async {
      if (call.method == 'unregister') throw PlatformException(code: 'IllegalStateException', message: '엔진 없음');
      return null;
    });

    await expectLater(wake.unregister(), throwsA(isA<PlatformException>()));
    expect(await sendWake({'firedAtMs': 1, 'scheduledAtMs': 1, 'flushTimedOut': false, 'steps': const []}), isNull);
    expect(woke, 0);
  });
}
