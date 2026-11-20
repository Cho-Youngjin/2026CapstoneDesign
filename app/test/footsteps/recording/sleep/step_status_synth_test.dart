import 'package:app/features/footsteps/recording/sleep/step_status_synth.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:footstep_core/footstep_core.dart' show OsStepReading;

List<String> _rows(Iterable<OsStepReading> readings) => [for (final r in readings) '${r.value}@${r.tMs}'];

/// pedometer(Android)의 상태 규칙을 그대로 옮긴 기준. 걸음마다 2초 타이머를 다시 걸고, 앞선 걸음이 있었는데 상태가
/// walking이 아니면 walking을 낸다. 타이머가 끝나면 stopped. 마지막 걸음의 타이머까지 돈다.
List<String> _pedometer(List<int> steps) {
  final rows = <String>[];
  String? status;
  int? stopAt;
  var seen = false;
  for (final t in steps) {
    if (stopAt != null && t >= stopAt) {
      rows.add('stopped@$stopAt');
      status = 'stopped';
    }
    if (seen && status != 'walking') {
      rows.add('walking@$t');
      status = 'walking';
    }
    seen = true;
    stopAt = t + 2000;
  }
  if (stopAt != null) rows.add('stopped@$stopAt');
  return rows;
}

/// 0~10초 0.5초마다, 15~20초 0.5초마다 걷고, 30초에 한 걸음.
final _steps = [
  for (var t = 0; t <= 10000; t += 500) t,
  for (var t = 15000; t <= 20000; t += 500) t,
  30000,
];

void main() {
  test('pedometer와 같은 행을 낸다: 첫 walking은 두 번째 걸음, stopped는 마지막 걸음 + 2초', () {
    final synth = StepStatusSynth();
    final rows = [for (final t in _steps) ...synth.onStep(t), ...synth.advance(40000)];

    expect(_rows(rows), _pedometer(_steps));
    expect(_rows(rows),
        ['walking@500', 'stopped@12000', 'walking@15000', 'stopped@22000', 'walking@30000', 'stopped@32000']);
  });

  test('걸음이 5초마다 묶여 와도(폰 수면 체제) 한 번에 다 와도 같은 행이다', () {
    final batched = StepStatusSynth();
    final batchedRows = <OsStepReading>[];
    var next = 0;
    for (var now = 5000; now <= 40000; now += 5000) {
      while (next < _steps.length && _steps[next] <= now) {
        batchedRows.addAll(batched.onStep(_steps[next++]));
      }
      batchedRows.addAll(batched.advance(now));
    }

    final once = StepStatusSynth();
    final onceRows = [for (final t in _steps) ...once.onStep(t), ...once.advance(40000)];

    expect(_rows(batchedRows), _rows(onceRows));
  });

  test('마지막 걸음 뒤 4초가 지나기 전에는 stopped를 내지 않는다(늦게 올 걸음을 기다린다)', () {
    final synth = StepStatusSynth();
    expect(_rows([...synth.onStep(0), ...synth.onStep(500)]), ['walking@500']);
    expect(synth.advance(4499), isEmpty);
    expect(_rows(synth.advance(4500)), ['stopped@2500']);
    expect(synth.advance(9000), isEmpty); // 한 번만 낸다
  });

  test('걸음 하나만 있으면 walking 없이 stopped만 내고, 멈춘 뒤 첫 걸음은 바로 walking이다(pedometer와 같다)', () {
    final synth = StepStatusSynth();
    expect(synth.onStep(0), isEmpty);
    expect(_rows(synth.advance(4000)), ['stopped@2000']);
    expect(_rows(synth.onStep(10000)), ['walking@10000']);
  });
}
