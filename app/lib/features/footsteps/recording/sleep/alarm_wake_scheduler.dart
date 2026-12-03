import 'dart:math' as math;

import 'package:footstep_core/footstep_core.dart' show WakeScheduler;

/// [WakeScheduler]의 수면 체제 구현(2026-11-20 수면 체제 설계 4-2). 정책의 깨우기와 실행기의 위치 요청 감시를 시각순
/// 큐에 두기만 하고 스스로 깨지 않는다. 다음 정확 알람을 거는 것과 만기된 예약을 부르는 것은 WakeCycle이 한다.
/// - 같은 시각이면 예약한 순서대로 꺼낸다(재생기와 같은 규칙).
/// - 가장 이른 시각이 바뀌면(예약·취소) [onEarliestChanged]로 알린다. 꺼내는 것([takeDue]·[takeNextDue])은 알리지
///   않는다 — 깨어 있는 사이클이 끝에서 다시 건다.
class AlarmWakeScheduler implements WakeScheduler {
  AlarmWakeScheduler({this.onEarliestChanged});

  void Function()? onEarliestChanged;

  final _queue = <_Entry>[];

  /// 가장 이른 예약 시각. 없으면 null이다.
  int? get nextAtMs => _queue.isEmpty ? null : _queue.first.atMs;

  int get length => _queue.length;

  @override
  Object schedule(int atMs, void Function() callback) {
    final before = nextAtMs;
    final entry = _Entry(atMs, callback);
    var i = _queue.length;
    while (i > 0 && _queue[i - 1].atMs > atMs) {
      i--;
    }
    _queue.insert(i, entry);
    _notifyIfChanged(before);
    return entry;
  }

  @override
  void cancel(Object handle) {
    final before = nextAtMs;
    if (_queue.remove(handle)) _notifyIfChanged(before);
  }

  /// [nowMs]까지 만기된 예약을 시각순(같으면 예약 순)으로 꺼낸다. 부르는 것은 호출자가 한다.
  List<void Function()> takeDue(int nowMs) {
    final due = <void Function()>[];
    while (_queue.isNotEmpty && _queue.first.atMs <= nowMs) {
      due.add(_queue.removeAt(0).callback);
    }
    return due;
  }

  /// [nowMs]까지 만기된 예약 하나(가장 이른 것, 같은 시각이면 먼저 예약한 것)를 꺼낸다. 없으면 null이다. 재생기처럼 하나씩
  /// 꺼내 부르면 앞 콜백이 취소한 예약은 꺼내지 않고, 앞 콜백이 새로 건 만기 예약도 시각순 자리에서 꺼낸다 — [takeDue]의
  /// 묶음은 꺼낸 뒤의 취소를 모른다.
  void Function()? takeNextDue(int nowMs) {
    if (_queue.isEmpty || _queue.first.atMs > nowMs) return null;
    return _queue.removeAt(0).callback;
  }

  void _notifyIfChanged(int? before) {
    if (nextAtMs != before) onEarliestChanged?.call();
  }
}

final class _Entry {
  _Entry(this.atMs, this.callback);

  final int atMs;
  final void Function() callback;
}

/// 다음에 깰 계획. [alarmAtMs]에 정확 알람을 건다. [shortAtMs]가 있으면 그 시각까지 footstep:short를 잡고 Dart 타이머로
/// 깬다(AlarmManager는 5초보다 가까운 알람을 5초 뒤로 민다).
class WakePlan {
  const WakePlan({required this.alarmAtMs, this.shortAtMs});

  final int alarmAtMs;
  final int? shortAtMs;

  @override
  bool operator ==(Object other) =>
      other is WakePlan && other.alarmAtMs == alarmAtMs && other.shortAtMs == shortAtMs;

  @override
  int get hashCode => Object.hash(alarmAtMs, shortAtMs);

  @override
  String toString() => 'WakePlan(alarm: $alarmAtMs, short: $shortAtMs)';
}

/// 설계 4-3의 7번: 다음 알람 = min(다음 정책 예약, 배터리 기한, 다음 걸음 확인(os 감지기일 때만)).
/// - 정책 예약([policyAtMs])은 제때 깨야 한다. [minLeadMs](5초)보다 가까우면 짧은 깨움([WakePlan.shortAtMs])으로 돌리고,
///   알람은 그다음 일에 건다(지난 예약이면 지금).
/// - 걸음 확인([heartbeatAtMs])과 배터리([batteryAtMs])는 조금 늦어도 되는 기한이라 지금 + [minLeadMs] 뒤로 민다.
/// - 배터리 기한이 다른 깨움보다 [minLeadMs] 안쪽으로 앞서면 그 깨움에 얹는다 — 30초 정책과 30초 배터리가 몇 ms 차이로
///   따로 깨지 않게 한다.
WakePlan planWake({
  required int nowMs,
  required int? policyAtMs,
  required int? heartbeatAtMs,
  required int batteryAtMs,
  int minLeadMs = 5000,
}) {
  final earliest = nowMs + minLeadMs;
  int? shortAt;
  int? firm;
  if (policyAtMs != null) {
    if (policyAtMs < earliest) {
      shortAt = math.max(policyAtMs, nowMs);
    } else {
      firm = policyAtMs;
    }
  }
  if (heartbeatAtMs != null) {
    final beat = math.max(heartbeatAtMs, earliest);
    firm = firm == null ? beat : math.min(firm, beat);
  }
  final battery = math.max(batteryAtMs, earliest);
  if (firm == null) return WakePlan(alarmAtMs: battery, shortAtMs: shortAt);
  final rideAlong = battery < firm && firm - battery < minLeadMs;
  return WakePlan(alarmAtMs: rideAlong ? firm : math.min(firm, battery), shortAtMs: shortAt);
}
