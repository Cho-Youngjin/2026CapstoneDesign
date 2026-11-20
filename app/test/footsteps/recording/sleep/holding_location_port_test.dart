import 'dart:async';

import 'package:app/features/footsteps/recording/sleep/holding_location_port.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:footstep_core/footstep_core.dart';

import 'fake_wake_api.dart';

class _FakeLocation implements LocationPort {
  final requests = <Completer<Fix?>>[];
  final continuous = StreamController<Fix>();

  @override
  Future<Fix?> currentFix({required int timeoutMs}) {
    final completer = Completer<Fix?>();
    requests.add(completer);
    return completer.future;
  }

  @override
  Stream<Fix> continuousFixes({required int intervalMs, required double distanceFilterM}) => continuous.stream;
}

void main() {
  late FakeWakeApi wake;
  late _FakeLocation inner;
  late HoldingLocationPort port;

  setUp(() {
    wake = FakeWakeApi();
    inner = _FakeLocation();
    // settle(= WakeCycle.rearm)이 언제 불렸는지 같은 로그에 남긴다.
    port = HoldingLocationPort(inner: inner, wake: wake, settle: () async => wake.log.add('settle'));
  });

  test('측위를 기다리는 동안 footstep:fix(제한 시간 + 10초)를 잡고, 실행기가 결과를 처리하고 다시 건 뒤에 놓는다', () async {
    final result = port.currentFix(timeoutMs: 15000).then((fix) => wake.log.add('runner:${fix?.tMs}'));
    await pumpEventQueue();
    expect(wake.log, ['acquire:footstep:fix:25000']);
    expect(inner.requests, hasLength(1));

    inner.requests.single.complete(const Fix(tMs: 1000, lat: 37.5, lng: 127.0, accuracyM: 5));
    await result;
    await pumpEventQueue();

    expect(wake.log, ['acquire:footstep:fix:25000', 'runner:1000', 'settle', 'release:footstep:fix']);
  });

  test('제한 시간 안에 못 받아(null) 실패해도 다시 건 뒤 놓는다', () async {
    final result = port.currentFix(timeoutMs: 30000).then((fix) => wake.log.add('runner:$fix'));
    await pumpEventQueue();

    inner.requests.single.complete(null);
    await result;
    await pumpEventQueue();

    expect(wake.log, ['acquire:footstep:fix:40000', 'runner:null', 'settle', 'release:footstep:fix']);
  });

  test('측위 오류는 그대로 전하고, 그래도 다시 건 뒤 놓는다', () async {
    final result = port.currentFix(timeoutMs: 15000).then((_) => 'ok', onError: (Object e) {
      wake.log.add('runner:error');
      return 'error';
    });
    await pumpEventQueue();

    inner.requests.single.completeError(StateError('위치 서비스 꺼짐'));
    expect(await result, 'error');
    await pumpEventQueue();

    expect(wake.log, ['acquire:footstep:fix:25000', 'runner:error', 'settle', 'release:footstep:fix']);
  });

  test('settle이 실패해도 footstep:fix를 놓고 오류를 알린다', () async {
    final errors = <Object>[];
    final failing = HoldingLocationPort(
      inner: inner,
      wake: wake,
      settle: () async => throw StateError('알람을 걸지 못함'),
      onError: errors.add,
    );
    final result = failing.currentFix(timeoutMs: 15000);
    await pumpEventQueue();

    inner.requests.single.complete(null);
    expect(await result, isNull);
    await pumpEventQueue();

    expect(wake.log.last, 'release:footstep:fix');
    expect(errors.single, isA<StateError>());
  });

  test('연속 측위는 잡지 않고 그대로 넘긴다(위치 전달이 CPU를 깨운다)', () async {
    final fixes = <Fix>[];
    final subscription = port.continuousFixes(intervalMs: 1000, distanceFilterM: 10).listen(fixes.add);

    inner.continuous.add(const Fix(tMs: 2000, lat: 37.5, lng: 127.0, accuracyM: 5));
    await pumpEventQueue();

    expect(fixes.single.tMs, 2000);
    expect(wake.log, isEmpty);
    await subscription.cancel();
  });
}
