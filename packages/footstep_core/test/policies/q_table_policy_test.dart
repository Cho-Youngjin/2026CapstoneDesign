import 'package:footstep_core/footstep_core.dart';
import 'package:test/test.dart';

Fix fixAt(int tMs, {double dLat = 0, double accuracyM = 5}) =>
    Fix(tMs: tMs, lat: 37.5 + dLat, lng: 127.0, accuracyM: accuracyM);

PolicyContext at(int nowMs, [Fix? lastFix]) => PolicyContext(nowMs: nowMs, lastFix: lastFix);

StepUpdate steps(int tMs, int total) =>
    StepUpdate(tMs: tMs, state: StepState.walking, totalSteps: total, stepsSinceLastFix: total);

/// 모든 상태에서 같은 행동(대기 [waitS], 예산 [budgetM])을 고르는 표.
QTablePolicy uniform(int waitS, double budgetM, {String variant = 'fixed'}) => QTablePolicy(
      name: 'test',
      table: QTable(
        variant: variant,
        lam: 1,
        waitsS: [waitS],
        budgetsM: [budgetM],
        actions: List.filled(QTablePolicy.stateCount, 0),
      ),
    );

void main() {
  test('시작하면 바로 재고, 응답 시각부터 대기 뒤에 다시 잰다', () {
    final p = uniform(30, double.infinity);
    expect(p.onStart(at(0)), [const RequestFix()]);
    final f = fixAt(1000);
    expect(p.onEvent(FixResult(tMs: 1000, fix: f), at(1000, f)), [const WakeAt(tMs: 31000, tag: 'q#1')]);
    expect(p.onEvent(const Wakeup(tMs: 31000, tag: 'q#1'), at(31000, f)), [const RequestFix()]);
  });

  test('오차 + 걸음 × 0.75m가 예산을 넘는 걸음에서 대기 전에 잰다', () {
    // 오차 5m, 예산 35m → 30m ÷ 0.75 = 40걸음으로는 같고, 41걸음째에 넘는다.
    final p = uniform(600, 35);
    p.onStart(at(0));
    final f = fixAt(1000);
    p.onEvent(FixResult(tMs: 1000, fix: f), at(1000, f));
    expect(p.onEvent(steps(30000, 40), at(30000, f)), isEmpty);
    expect(p.onEvent(steps(31000, 41), at(31000, f)), [const RequestFix()]);
    // 앞서 잡은 대기 깨우기(601초)는 이제 무효다.
    expect(p.onEvent(const Wakeup(tMs: 601000, tag: 'q#1'), at(601000, f)), isEmpty);
  });

  test('걸음 예산이 측위 뒤 5초 안에 넘으면 5초가 될 때 잰다', () {
    final p = uniform(600, 35);
    p.onStart(at(0));
    final f = fixAt(1000);
    p.onEvent(FixResult(tMs: 1000, fix: f), at(1000, f));
    expect(p.onEvent(steps(3000, 50), at(3000, f)), [const WakeAt(tMs: 6000, tag: 'q#2')]);
  });

  test('실패가 이어지는 동안은 걸음으로 깨우지 않고 상태에 실패 수를 넣는다', () {
    final p = uniform(60, 35);
    p.onStart(at(0));
    final f = fixAt(1000);
    p.onEvent(FixResult(tMs: 1000, fix: f), at(1000, f));
    p.onEvent(const Wakeup(tMs: 61000, tag: 'q#1'), at(61000, f));
    expect(p.onEvent(const FixResult(tMs: 76000), at(76000, f)), [const WakeAt(tMs: 136000, tag: 'q#2')]);
    expect(p.tableState, 1); // 걸음 0, 속도 0, 오차 5m(≤10), 실패 1
    expect(p.onEvent(steps(80000, 500), at(80000, f)), isEmpty);
  });

  test('none 변형은 걸음을 보지 않는다', () {
    final p = uniform(600, 35, variant: 'none');
    p.onStart(at(0));
    final f = fixAt(1000);
    p.onEvent(FixResult(tMs: 1000, fix: f), at(1000, f));
    expect(p.onEvent(steps(31000, 500), at(31000, f)), isEmpty);
  });

  test('배터리가 20% 미만이면 부족 표로 바꾸고, 다시 오르면 기본 표로 돌아온다', () {
    QTable uniformTable(int waitS) => QTable(
          variant: 'fixed',
          lam: 1,
          waitsS: [waitS],
          budgetsM: const [double.infinity],
          actions: List.filled(QTablePolicy.stateCount, 0),
        );
    final p = QTablePolicy(name: 'n', table: uniformTable(30), lowName: 'l', lowTable: uniformTable(300));
    p.onStart(at(0));
    final f = fixAt(1000);
    p.onEvent(const BatteryLevel(tMs: 500, pct: 15), at(500));
    expect(p.onEvent(FixResult(tMs: 1000, fix: f), at(1000, f)), [const WakeAt(tMs: 301000, tag: 'q#1')]);
    p.onEvent(const Wakeup(tMs: 301000, tag: 'q#1'), at(301000, f));
    p.onEvent(const BatteryLevel(tMs: 301500, pct: 80), at(301500, f));
    final g = fixAt(302000);
    expect(p.onEvent(FixResult(tMs: 302000, fix: g), at(302000, g)), [const WakeAt(tMs: 332000, tag: 'q#2')]);
    expect(p.params, {'table': 'n', 'table_low': 'l'});
  });

  test('since 특징은 마지막 성공 측위 뒤 경과 시간 칸을 상태 끝에 붙인다', () {
    final p = QTablePolicy(
      name: 's',
      table: QTable(
        variant: 'fixed',
        lam: 1,
        waitsS: const [60],
        budgetsM: const [double.infinity],
        actions: List.filled(QTablePolicy.stateCount * 4, 0),
        extra: const ['since'],
      ),
    );
    p.onStart(at(0));
    final f = fixAt(1000);
    p.onEvent(FixResult(tMs: 1000, fix: f), at(1000, f));
    expect(p.tableState, 0); // 걸음·속도 0, 오차 5m, 실패 0, 경과 0초 → 0
    p.onEvent(const Wakeup(tMs: 61000, tag: 'q#1'), at(61000, f));
    p.onEvent(const FixResult(tMs: 76000), at(76000, f));
    expect(p.tableState, 5); // 실패 1 → 기본 1, 경과 75초(1분 넘음) → 1 × 4 + 1
    expect(
      () => QTablePolicy(
        name: 'x',
        table: QTable(variant: 'fixed', lam: 1, waitsS: const [60], budgetsM: const [1], actions: const [0],
            extra: const ['turn']),
      ),
      throwsArgumentError,
    );
  });

  test('상태 이름: 걸음으로 설명 안 되는 속도 3m/s 이상은 vehicle(실패 중 유지), 60초 걸음 21 이상은 walking', () {
    final p = uniform(15, double.infinity);
    p.onStart(at(0));
    final f0 = fixAt(1000);
    p.onEvent(FixResult(tMs: 1000, fix: f0), at(1000, f0));
    expect(p.stateLabel, 'still'); // 측위 하나뿐: 속도 0, 걸음 0
    // 15초에 걸음 없이 약 111m(위도 0.001도) → 약 7.4m/s
    final f1 = fixAt(16000, dLat: 0.001);
    p.onEvent(FixResult(tMs: 16000, fix: f1), at(16000, f1));
    expect(p.stateLabel, 'vehicle');
    p.onEvent(const FixResult(tMs: 31000), at(31000, f1)); // 실패: 마지막 두 측위 그대로 → vehicle 유지
    expect(p.stateLabel, 'vehicle');
    // 걸음 30개로 약 22m를 설명하는 이동(15초에 약 22m) → 설명 안 되는 속도 0, 60초 걸음 30 → walking
    p.onEvent(steps(40000, 30), at(40000, f1));
    final f2 = fixAt(46000, dLat: 0.001 + 0.0002);
    p.onEvent(FixResult(tMs: 46000, fix: f2), at(46000, f2));
    expect(p.stateLabel, 'walking');
  });

  test('retry 표는 실패 중에도 실패 응답 뒤 47걸음을 걸으면 다시 잰다(응답 뒤 5초가 하한)', () {
    QTablePolicy make(bool retry) => QTablePolicy(
          name: 'r',
          table: QTable(
            variant: 'fixed',
            lam: 1,
            waitsS: const [600],
            budgetsM: const [double.infinity],
            actions: List.filled(QTablePolicy.stateCount, 0),
            retry: retry,
          ),
        );
    for (final retry in [false, true]) {
      final p = make(retry);
      p.onStart(at(0));
      p.onEvent(steps(14000, 14), at(14000));
      expect(p.onEvent(const FixResult(tMs: 15000), at(15000)), [const WakeAt(tMs: 615000, tag: 'q#1')]);
      expect(p.onEvent(steps(60000, 60), at(60000)), isEmpty);
      expect(p.onEvent(steps(61000, 61), at(61000)), retry ? [const RequestFix()] : isEmpty);
    }
    // 실패 응답 뒤 5초 안에 47걸음을 넘으면 5초가 될 때 잰다.
    final p = make(true);
    p.onStart(at(0));
    p.onEvent(const FixResult(tMs: 15000), at(15000));
    expect(p.onEvent(steps(17000, 60), at(17000)), [const WakeAt(tMs: 20000, tag: 'q#2')]);
  });

  test('등록부는 이름으로 표를 찾고, 모르는 이름은 거절한다', () {
    final name = qTables.keys.first;
    expect(createPolicy('q_table', {'table': name}).params, {'table': name});
    expect(() => createPolicy('q_table', {'table': 'nope'}), throwsArgumentError);
    expect(() => createPolicy('q_table'), throwsArgumentError);
  });
}
