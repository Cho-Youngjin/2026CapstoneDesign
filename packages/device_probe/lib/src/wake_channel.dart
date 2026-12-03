import 'package:flutter/services.dart';

/// 수면 체제가 잡는 부분 wakelock 이름(2026-11-20 수면 체제 설계 4-1 WakeHolds). batterystats에 이 이름으로 남는다.
abstract final class WakeHoldTag {
  /// 정확 알람이 울릴 때마다 네이티브가 잡는다(10초). Dart가 응답하면 놓는다. 네이티브 몫이라 Dart가 [WakeApi.acquire]·
  /// [WakeApi.release]로 잡거나 놓을 수 없다(채널이 거절한다) — batterystats에서 찾을 이름으로만 둔다.
  static const wake = 'footstep:wake';

  /// 단발 측위를 기다리는 동안(측위 제한 시간 + 10초).
  static const fix = 'footstep:fix';

  /// 5초보다 가까운 예약을 Dart 타이머로 기다리는 동안(6초).
  static const short = 'footstep:short';

  /// 정확 알람을 걸지 못해 깨움 체제처럼 돌 때(최대 3시간).
  static const fallback = 'footstep:fallback';
}

/// 걸음 센서 이벤트 하나. [kind]가 [counter]면 [value]는 부팅 후 누적 걸음 수, [detector]면 걸음 하나(1)다.
/// [tMs]는 센서가 알린 이벤트 시각(UTC epoch ms)이다 — CPU가 자는 동안 FIFO에 쌓였다가 늦게 와도 걸은 시각이 남는다.
class StepEvent {
  const StepEvent({required this.kind, required this.value, required this.tMs});

  factory StepEvent.fromMap(Map<Object?, Object?> map) => StepEvent(
        kind: map['kind'] as String,
        value: (map['value'] as num).toInt(),
        tMs: (map['tMs'] as num).toInt(),
      );

  static const counter = 'counter';
  static const detector = 'detector';

  final String kind;
  final int value;
  final int tMs;
}

List<StepEvent> _stepEvents(Object? raw) => [
      for (final e in (raw as List? ?? const [])) StepEvent.fromMap((e as Map).cast<Object?, Object?>()),
    ];

/// 정확 알람 한 번(네이티브 → Dart). [scheduledAtMs]는 그 알람을 걸 때 준 시각, [firedAtMs]는 수신기가 받은 시각이다.
/// [steps]는 받자마자 비운 걸음 센서 FIFO다. flush가 300ms 안에 끝나지 않았으면 [flushTimedOut]이다.
class WakeSignal {
  const WakeSignal({
    required this.firedAtMs,
    required this.scheduledAtMs,
    this.steps = const [],
    this.flushTimedOut = false,
  });

  factory WakeSignal.fromMap(Map<Object?, Object?> map) => WakeSignal(
        firedAtMs: (map['firedAtMs'] as num).toInt(),
        scheduledAtMs: (map['scheduledAtMs'] as num).toInt(),
        steps: _stepEvents(map['steps']),
        flushTimedOut: map['flushTimedOut'] as bool? ?? false,
      );

  final int firedAtMs;
  final int scheduledAtMs;
  final List<StepEvent> steps;
  final bool flushTimedOut;
}

/// 깨어 있을 때 Dart가 직접 걸음 센서 FIFO를 비운 결과(짧은 깨움·놓친 알람·fallback 사이클).
class StepDrain {
  const StepDrain({this.steps = const [], this.flushTimedOut = false});

  factory StepDrain.fromMap(Map<Object?, Object?> map) => StepDrain(
        steps: _stepEvents(map['steps']),
        flushTimedOut: map['flushTimedOut'] as bool? ?? false,
      );

  final List<StepEvent> steps;
  final bool flushTimedOut;
}

/// 걸음 센서 하나의 정보. 비깨움(wakeUp=false) 센서는 CPU가 자는 동안 이벤트를 하드웨어 FIFO(최대 [fifoMax]개, 이
/// 센서 몫 [fifoReserved]개)에 쌓는다.
class StepSensorInfo {
  const StepSensorInfo({required this.name, required this.wakeUp, required this.fifoMax, required this.fifoReserved});

  /// 기기에 그 센서가 없으면 네이티브가 null을 보낸다.
  static StepSensorInfo? maybeFrom(Object? raw) {
    if (raw is! Map) return null;
    final map = raw.cast<Object?, Object?>();
    return StepSensorInfo(
      name: map['name'] as String? ?? '',
      wakeUp: map['wakeUp'] as bool? ?? false,
      fifoMax: (map['fifoMax'] as num?)?.toInt() ?? 0,
      fifoReserved: (map['fifoReserved'] as num?)?.toInt() ?? 0,
    );
  }

  final String name;
  final bool wakeUp;
  final int fifoMax;
  final int fifoReserved;
}

/// 수면 체제를 시작해도 되는지 보는 값(설계 6장 시작 전 점검). 배터리 최적화에서 제외된 앱은 정확 알람 권한이 없어도
/// 정확 알람을 걸 수 있다(그때 [canScheduleExactAlarms]가 true).
class WakeCapabilities {
  const WakeCapabilities({
    required this.canScheduleExactAlarms,
    required this.ignoringBatteryOptimizations,
    this.stepCounter,
    this.stepDetector,
  });

  factory WakeCapabilities.fromMap(Map<Object?, Object?> map) => WakeCapabilities(
        canScheduleExactAlarms: map['canScheduleExactAlarms'] as bool? ?? false,
        ignoringBatteryOptimizations: map['ignoringBatteryOptimizations'] as bool? ?? false,
        stepCounter: StepSensorInfo.maybeFrom(map['stepCounter']),
        stepDetector: StepSensorInfo.maybeFrom(map['stepDetector']),
      );

  final bool canScheduleExactAlarms;
  final bool ignoringBatteryOptimizations;
  final StepSensorInfo? stepCounter;
  final StepSensorInfo? stepDetector;
}

/// 수면 체제의 네이티브 기능(정확 알람 하나·이름 붙은 wakelock·걸음 센서). 기록 서비스 isolate에서만 쓴다. 앱 시험은
/// 가짜로 바꾼다.
abstract interface class WakeApi {
  Future<WakeCapabilities> capabilities();

  /// 이 isolate를 알람을 받을 곳으로 등록한다. 알람마다 [onWake]를 부르고, 그 Future가 끝나야(성공·실패 모두)
  /// 네이티브가 footstep:wake를 놓는다. 다른 isolate(새 기록)가 뒤에 등록하면 이 isolate의 [arm]·[disarm]·[acquire]·
  /// [release]·[releaseAll]·[startSteps]·[stopSteps]·[drainSteps]는 네이티브가 거절한다(오류) — 멈추는 앞 기록의 정리가
  /// 새 기록의 알람·걸음 센서·wakelock을 거두지 않게. 그 대신 새 등록이 앞 isolate가 남긴 알람·걸음 센서·wakelock
  /// (footstep:wake 제외)을 거둔다.
  Future<void> register(Future<void> Function(WakeSignal signal) onWake);

  Future<void> unregister();

  /// [atEpochMs](UTC epoch ms)에 정확 알람을 건다. 알람은 늘 하나다 — 다시 걸면 앞 알람을 바꾼다. 걸 수 없으면 실패한다.
  Future<void> arm(int atEpochMs);

  Future<void> disarm();

  /// [tag] wakelock을 [timeoutMs] 동안 잡는다. 이미 잡았으면 타임아웃만 새로 건다.
  Future<void> acquire(String tag, int timeoutMs);

  Future<void> release(String tag);

  Future<void> releaseAll();

  /// 기본 걸음 센서를 듣기 시작한다. 요청한 센서를 모두 등록했을 때만 true다. 하나라도 없거나 등록하지 못하면 등록한
  /// 것까지 풀고 false다.
  Future<bool> startSteps({required bool counter, required bool detector});

  Future<void> stopSteps();

  /// 걸음 센서 FIFO를 비우고(flush, 최대 300ms) 쌓인 이벤트를 꺼낸다.
  Future<StepDrain> drainSteps();
}

/// [WakeApi]의 실제 구현. 채널 `device_probe/wake`는 엔진(화면 isolate·서비스 isolate)마다 따로 붙는다 — 그래서 알람을
/// 받을 엔진을 [register]로 네이티브에 알린다.
class WakeChannel implements WakeApi {
  const WakeChannel([this._channel = const MethodChannel('device_probe/wake')]);

  final MethodChannel _channel;

  @override
  Future<WakeCapabilities> capabilities() async {
    final map = await _channel.invokeMapMethod<Object?, Object?>('capabilities');
    return WakeCapabilities.fromMap(map!);
  }

  @override
  Future<void> register(Future<void> Function(WakeSignal signal) onWake) async {
    _channel.setMethodCallHandler((call) async {
      if (call.method != 'onWake') {
        throw MissingPluginException('device_probe/wake: 모르는 호출 ${call.method}');
      }
      await onWake(WakeSignal.fromMap((call.arguments as Map).cast<Object?, Object?>()));
      return null;
    });
    await _channel.invokeMethod<void>('register');
  }

  @override
  Future<void> unregister() async {
    try {
      await _channel.invokeMethod<void>('unregister');
    } finally {
      // 네이티브 호출이 실패해도 처리기는 거둔다 — 남으면 멈춘 기록의 사이클이 늦게 온 알람에 불린다.
      _channel.setMethodCallHandler(null);
    }
  }

  @override
  Future<void> arm(int atEpochMs) => _channel.invokeMethod<void>('arm', {'atEpochMs': atEpochMs});

  @override
  Future<void> disarm() => _channel.invokeMethod<void>('disarm');

  @override
  Future<void> acquire(String tag, int timeoutMs) =>
      _channel.invokeMethod<void>('acquire', {'tag': tag, 'timeoutMs': timeoutMs});

  @override
  Future<void> release(String tag) => _channel.invokeMethod<void>('release', {'tag': tag});

  @override
  Future<void> releaseAll() => _channel.invokeMethod<void>('releaseAll');

  @override
  Future<bool> startSteps({required bool counter, required bool detector}) async =>
      await _channel.invokeMethod<bool>('startSteps', {'counter': counter, 'detector': detector}) ?? false;

  @override
  Future<void> stopSteps() => _channel.invokeMethod<void>('stopSteps');

  @override
  Future<StepDrain> drainSteps() async {
    final map = await _channel.invokeMapMethod<Object?, Object?>('drainSteps');
    return map == null ? const StepDrain() : StepDrain.fromMap(map);
  }
}
