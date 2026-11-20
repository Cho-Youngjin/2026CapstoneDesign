import 'package:app/features/footsteps/recording/sleep/alarm_wake_scheduler.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  group('AlarmWakeScheduler', () {
    test('가장 이른 예약 시각을 알려 주고, 그 시각이 바뀔 때만 알린다', () {
      var changes = 0;
      final s = AlarmWakeScheduler(onEarliestChanged: () => changes++);
      expect(s.nextAtMs, isNull);

      final a = s.schedule(30000, () {});
      expect((s.nextAtMs, changes), (30000, 1));
      s.schedule(60000, () {}); // 더 늦은 예약: 가장 이른 시각은 그대로
      expect((s.nextAtMs, changes), (30000, 1));
      final c = s.schedule(10000, () {});
      expect((s.nextAtMs, changes), (10000, 2));
      s.cancel(a); // 가장 이른 것이 아니다
      expect((s.nextAtMs, changes, s.length), (10000, 2, 2));
      s.cancel(c);
      expect((s.nextAtMs, changes), (60000, 3));
      s.cancel(c); // 이미 취소한 것은 무시한다
      expect(changes, 3);
    });

    test('만기된 예약은 시각순, 같은 시각은 예약한 순서로 꺼내고, 꺼낼 때는 알리지 않는다', () {
      var changes = 0;
      final s = AlarmWakeScheduler(onEarliestChanged: () => changes++);
      final calls = <String>[];
      s.schedule(2000, () => calls.add('b'));
      s.schedule(1000, () => calls.add('a'));
      s.schedule(2000, () => calls.add('c'));
      s.schedule(9000, () => calls.add('later'));
      changes = 0;

      for (final callback in s.takeDue(2000)) {
        callback();
      }

      expect(calls, ['a', 'b', 'c']);
      expect(s.nextAtMs, 9000);
      expect(changes, 0);
      expect(s.takeDue(8999), isEmpty);
    });

    test('만기된 예약을 하나씩 꺼낼 수 있다 — 앞 콜백이 취소한 예약은 나오지 않고, 새로 건 만기 예약은 시각순으로 나온다', () {
      var changes = 0;
      final s = AlarmWakeScheduler();
      final calls = <String>[];
      late final Object b;
      s.schedule(1000, () {
        calls.add('a');
        s.cancel(b);
        s.schedule(1500, () => calls.add('c'));
      });
      b = s.schedule(2000, () => calls.add('b'));
      s.schedule(2000, () => calls.add('d'));
      s.schedule(9000, () => calls.add('later'));
      s.onEarliestChanged = () => changes++;

      expect(s.takeNextDue(999), isNull);
      for (var callback = s.takeNextDue(2000); callback != null; callback = s.takeNextDue(2000)) {
        callback();
      }

      expect(calls, ['a', 'c', 'd']);
      expect(s.nextAtMs, 9000);
      expect(changes, 1); // 콜백 안의 새 예약(1500)만 알린다. 꺼내는 것은 알리지 않는다
    });
  });

  group('planWake(다음 알람 계산)', () {
    const now = 1794227600000;

    test('정책 예약도 걸음 확인도 없으면 배터리 기한에 건다', () {
      expect(planWake(nowMs: now, policyAtMs: null, heartbeatAtMs: null, batteryAtMs: now + 30000),
          const WakePlan(alarmAtMs: now + 30000));
    });

    test('E: 1시간 정책 예약보다 배터리 30초가 먼저다', () {
      expect(planWake(nowMs: now, policyAtMs: now + 3600000, heartbeatAtMs: null, batteryAtMs: now + 30000),
          const WakePlan(alarmAtMs: now + 30000));
    });

    test('B: 배터리 기한이 정책 예약보다 5초 안쪽으로 앞서면 정책 시각에 얹고, 5초 넘게 앞서면 따로 깬다', () {
      expect(planWake(nowMs: now, policyAtMs: now + 30003, heartbeatAtMs: null, batteryAtMs: now + 30000),
          const WakePlan(alarmAtMs: now + 30003));
      expect(planWake(nowMs: now, policyAtMs: now + 40000, heartbeatAtMs: null, batteryAtMs: now + 30000),
          const WakePlan(alarmAtMs: now + 30000));
    });

    test('D: 걸음 확인·배터리는 늦어도 되는 기한이라 지금 + 5초보다 앞당기지 않는다(AlarmManager 최소 간격)', () {
      expect(planWake(nowMs: now, policyAtMs: null, heartbeatAtMs: now + 4880, batteryAtMs: now + 30000),
          const WakePlan(alarmAtMs: now + 5000));
      // 지난 배터리 기한도 지금 + 5초이고, 같은 시각의 걸음 확인과 함께 깬다
      expect(planWake(nowMs: now, policyAtMs: now + 60000, heartbeatAtMs: now + 5000, batteryAtMs: now + 2000),
          const WakePlan(alarmAtMs: now + 5000));
    });

    test('5초보다 가까운 정책 예약은 짧은 깨움으로 돌리고, 알람은 그다음 일에 건다', () {
      expect(planWake(nowMs: now, policyAtMs: now + 2000, heartbeatAtMs: null, batteryAtMs: now + 30000),
          const WakePlan(alarmAtMs: now + 30000, shortAtMs: now + 2000));
      // 지난 예약은 지금
      expect(planWake(nowMs: now, policyAtMs: now - 500, heartbeatAtMs: now + 5000, batteryAtMs: now + 30000),
          const WakePlan(alarmAtMs: now + 5000, shortAtMs: now));
      // 딱 5초면 알람으로 된다
      expect(planWake(nowMs: now, policyAtMs: now + 5000, heartbeatAtMs: null, batteryAtMs: now + 30000),
          const WakePlan(alarmAtMs: now + 5000));
    });
  });
}
