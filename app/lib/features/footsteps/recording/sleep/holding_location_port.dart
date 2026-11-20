import 'dart:async';

import 'package:device_probe/device_probe.dart' show WakeApi, WakeHoldTag;
import 'package:footstep_core/footstep_core.dart' show Fix, LocationPort;

/// 수면 체제에서 단발 측위를 기다리는 동안 CPU를 붙잡는 [LocationPort] 데코레이터(2026-11-20 수면 체제 설계 4-2·4-3).
///
/// geolocator의 측위 제한 시간은 Dart 타이머라, CPU가 자면 제한 시간이 흐르지 않는다. 그래서 currentFix 동안
/// footstep:fix(제한 시간 + [extraHoldMs])를 잡는다. 놓는 것은 결과를 돌려준 **뒤**, 실행기가 결과를 처리하고(then 콜백 =
/// 마이크로태스크) [settle](WakeCycle.rearm — 다음 알람을 다시 건다)이 끝난 다음이다. 먼저 놓으면 알람을 걸기 전에 잠들 수
/// 있다. 성공·제한 시간(null)·오류 모두 같다. 연속 측위는 위치 전달이 CPU를 깨우므로 잡지 않는다.
class HoldingLocationPort implements LocationPort {
  HoldingLocationPort({required this.inner, required this.wake, required this.settle, this.onError});

  /// 측위 제한 시간 위에 더 잡는 시간(설계 4-1: footstep:fix = 측위 제한 + 10초).
  static const extraHoldMs = 10000;

  final LocationPort inner;
  final WakeApi wake;
  final Future<void> Function() settle;
  final void Function(Object error)? onError;

  @override
  Future<Fix?> currentFix({required int timeoutMs}) async {
    await _guard(() => wake.acquire(WakeHoldTag.fix, timeoutMs + extraHoldMs));
    try {
      return await inner.currentFix(timeoutMs: timeoutMs);
    } finally {
      // 이 Future의 결과는 실행기의 then 콜백(마이크로태스크)이 먼저 처리한다. 이벤트 큐로 미뤄 그 뒤에 다시 걸고 놓는다.
      unawaited(Future<void>(_settleThenRelease));
    }
  }

  @override
  Stream<Fix> continuousFixes({required int intervalMs, required double distanceFilterM}) =>
      inner.continuousFixes(intervalMs: intervalMs, distanceFilterM: distanceFilterM);

  Future<void> _settleThenRelease() async {
    try {
      await settle();
    } catch (error) {
      onError?.call(error);
    } finally {
      await _guard(() => wake.release(WakeHoldTag.fix));
    }
  }

  Future<void> _guard(Future<void> Function() body) async {
    try {
      await body();
    } catch (error) {
      onError?.call(error);
    }
  }
}
