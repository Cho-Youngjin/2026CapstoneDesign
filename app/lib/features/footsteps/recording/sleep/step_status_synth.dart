import 'package:footstep_core/footstep_core.dart' show OsStepReading;

/// 걸음 감지 이벤트 시각으로 pedometer 플러그인과 같은 보행 상태 행(walking·stopped)을 만든다
/// (2026-11-20 수면 체제 설계 4-2).
///
/// pedometer(Android)의 규칙: 걸음마다 2초 타이머를 다시 걸고, 앞선 걸음이 있었는데 지금 상태가 walking이 아니면 walking을
/// 낸다(그래서 세션의 첫 walking은 두 번째 걸음에서 나온다). 타이머가 끝나면(마지막 걸음 + 2초) stopped를 낸다. 수면
/// 체제에서는 CPU가 자는 동안 Dart 타이머가 흐르지 않으므로, 타이머 대신 [advance]로 시간을 넘긴다.
///
/// 걸음은 FIFO에 묶여 늦게 온다. 그래서 stopped는 지금이 마지막 걸음 + 4초를 지났을 때만 확정하되, 행의 시각은 마지막
/// 걸음 + 2초다. 걸음을 시각순으로 넣으면 하나씩 오든 묶여 오든 같은 행이 나온다.
class StepStatusSynth {
  /// pedometer가 마지막 걸음 뒤 stopped를 내기까지의 시간.
  static const stopAfterMs = 2000;

  /// 늦게 도착하는 걸음을 기다리는 시간. 마지막 걸음 뒤 이만큼 지나야 stopped를 낸다.
  static const settleMs = 4000;

  bool _seenStep = false;
  bool _walking = false;
  bool _stopPending = false;
  int? _lastStepMs;

  /// 걸음 하나([tMs]는 이벤트 시각). 시각순으로 넣는다. 이 걸음으로 생기는 상태 행을 시각순으로 돌려준다.
  List<OsStepReading> onStep(int tMs) {
    final rows = <OsStepReading>[];
    final last = _lastStepMs;
    if (_stopPending && last != null && tMs - last >= stopAfterMs) {
      // pedometer라면 이 걸음 전에 타이머가 끝나 stopped를 냈다.
      rows.add(_status(last + stopAfterMs, 'stopped'));
      _walking = false;
    }
    if (_seenStep && !_walking) {
      rows.add(_status(tMs, 'walking'));
      _walking = true;
    }
    _seenStep = true;
    _lastStepMs = tMs;
    _stopPending = true;
    return rows;
  }

  /// [nowMs]까지 시간이 흘렀다. 마지막 걸음 + [settleMs]가 지났으면 stopped(시각은 마지막 걸음 + [stopAfterMs])를 낸다.
  List<OsStepReading> advance(int nowMs) {
    final last = _lastStepMs;
    if (!_stopPending || last == null || nowMs - last < settleMs) return const [];
    _stopPending = false;
    _walking = false;
    return [_status(last + stopAfterMs, 'stopped')];
  }

  OsStepReading _status(int tMs, String value) =>
      OsStepReading(tMs: tMs, kind: OsStepReading.status, value: value);
}
