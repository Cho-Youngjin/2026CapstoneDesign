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

  /// 마지막으로 시작한 단발 측위의 번호. footstep:fix는 참조를 세지 않아 한 번 놓으면 풀린다. 실행기의 감시 타이머가 답
  /// 없는 요청을 실패로 보고 새 요청을 낸 뒤 앞 요청이 늦게 끝나면, 그 놓기가 새 요청이 잡은 것을 풀어 새 요청이 붙잡기
  /// 없이 기다린다(그사이 CPU가 자면 측위 제한 시간도 흐르지 않는다). 그래서 마지막 요청이 끝날 때만 놓는다.
  int _latest = 0;

  @override
  Future<Fix?> currentFix({required int timeoutMs}) async {
    final request = ++_latest;
    await _guard(() => wake.acquire(WakeHoldTag.fix, timeoutMs + extraHoldMs));
    try {
      return await inner.currentFix(timeoutMs: timeoutMs);
    } finally {
      // 이 Future의 결과는 실행기의 then 콜백(마이크로태스크)이 먼저 처리한다. 이벤트 큐로 미뤄 그 뒤에 다시 걸고 놓는다.
      unawaited(Future<void>(() => _settleThenRelease(request)));
    }
  }

  @override
  Stream<Fix> continuousFixes({required int intervalMs, required double distanceFilterM}) =>
      inner.continuousFixes(intervalMs: intervalMs, distanceFilterM: distanceFilterM);

  Future<void> _settleThenRelease(int request) async {
    try {
      await settle();
    } catch (error) {
      onError?.call(error);
    } finally {
      // 그사이 새 요청이 footstep:fix를 다시 잡았으면 그 요청이 끝날 때 놓는다.
      if (request == _latest) await _guard(() => wake.release(WakeHoldTag.fix));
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
