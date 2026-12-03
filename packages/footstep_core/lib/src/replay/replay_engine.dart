import 'dart:math' as math;

import '../detectors/os_step_detector.dart';
import '../detectors/step_detector.dart';
import '../detectors/step_timeline.dart';
import '../events/policy_action.dart';
import '../events/policy_event.dart';
import '../geo.dart';
import '../model/fix.dart';
import '../model/readings.dart';
import '../policies/collection_policy.dart';
import '../session/session_reader.dart';
import '../stays/stay_detector.dart';
import '../steps/step_run.dart';
import 'accel_batches.dart';
import 'replay_result.dart';

/// 재생 설정(설계 5-4).
class ReplayConfig {
  const ReplayConfig({
    this.ttffMs = 0,
    this.accelBatchMs = 1000,
    this.stays = const StayParams(),
    this.osGridMs,
    this.osGridIdleMs,
    this.osGridIdleAfterMs,
  });

  /// GPS를 켠 뒤 첫 위치가 나오기까지 걸린다고 가정하는 시간. 기록은 GPS가 계속 켜져 있던 값이라
  /// '켜자마자 위치가 나온다'고 가정하게 되는 약점을 0·5·10초로 바꿔 가며 줄인다.
  final int ttffMs;

  /// 가속도를 걸음 감지기에 넘기는 묶음 길이. 표본 간격은 기기마다 다르다(Galaxy S23은 약 10ms).
  final int accelBatchMs;

  /// 재생이 끝난 뒤 남은 점으로 머문 곳을 묶는 설정(설계 5-6).
  final StayParams stays;

  /// 폰 수면 체제 흉내(2026-11-20 수면 체제 설계 5장). 폰은 수면 체제에서 5초마다 깨어 걸음 센서 FIFO를 비우고 감지기
  /// 시계를 넘긴다. 이 값을 주면 OS 걸음 읽기를 세션 시작부터 이 간격으로 센 격자 중 읽기 시각 이후 첫 격자 시각에 넘기고
  /// (읽기의 이벤트 시각은 그대로), OS 센서판 감지기의 시계도 1초 가속도 묶음 대신 격자 시각에만 넘긴다.
  /// null(기본)이면 이전과 같은 결과다.
  final int? osGridMs;

  /// 적응 격자(2026-11-22 수면 체제 설계 11장 — 폰의 걸음 확인 적응 간격). 둘 다 주면 격자 시각 t의 다음 격자는, t까지 넘긴
  /// 새 걸음(누적값이 앞 값보다 는 OS 읽기)의 마지막 시각이 t보다 [osGridIdleAfterMs] 안쪽이거나(새 걸음 전에는 세션 시작
  /// 시각으로 센다) t에 새 걸음을 넘겼으면 [osGridMs] 뒤, 아니면 [osGridIdleMs] 뒤다. 첫 누적값은 기준일 뿐 걸음이 아니다.
  /// OS 읽기는 지금처럼 읽기 시각 이후(같으면 그 시각) 첫 격자 시각에 넘긴다. [osGridMs]와 함께 둘 다 줘야 하고, 없으면(기본)
  /// 고정 격자다.
  final int? osGridIdleMs;
  final int? osGridIdleAfterMs;
}

/// 세션 기록으로 정책을 재생한다. 정책은 요청한 시각 이후의 정보만 받으므로 미래 정보를 쓸 수 없고,
/// 같은 입력이면 항상 같은 결과가 나온다(설계 5-4).
ReplayResult replaySession(
  SessionData data,
  CollectionPolicy policy,
  StepDetector detector, {
  ReplayConfig config = const ReplayConfig(),
}) {
  // 음수 ttff는 응답이 과거로 예약돼 시계가 거꾸로 가고 GPS 켜짐 시간이 음수가 된다. 묶음 길이가 0 이하면
  // 가속도 묶음이 만들어지지 않거나 표본마다 쪼개진다. 조용히 틀린 결과를 내느니 바로 알린다.
  if (config.ttffMs < 0) throw ArgumentError('ttffMs는 0 이상이어야 합니다: ${config.ttffMs}');
  if (config.accelBatchMs <= 0) {
    throw ArgumentError('accelBatchMs는 양수여야 합니다: ${config.accelBatchMs}');
  }
  final grid = config.osGridMs;
  if (grid != null && grid <= 0) throw ArgumentError('osGridMs는 양수여야 합니다: $grid');
  final idle = config.osGridIdleMs;
  final idleAfter = config.osGridIdleAfterMs;
  if (idle != null || idleAfter != null) {
    if (grid == null || idle == null || idleAfter == null) {
      throw ArgumentError('osGridIdleMs와 osGridIdleAfterMs는 osGridMs와 함께 둘 다 줘야 합니다');
    }
    if (idle <= 0 || idleAfter <= 0) {
      throw ArgumentError('osGridIdleMs·osGridIdleAfterMs는 양수여야 합니다: $idle, $idleAfter');
    }
  }
  config.stays.check();
  return _Replay(data, policy, detector, config).run();
}

sealed class _External {
  const _External(this.tMs, this.order);

  final int tMs;

  /// 같은 시각일 때의 처리 순서(작을수록 먼저).
  final int order;
}

final class _GpsRow extends _External {
  _GpsRow(this.fix) : super(fix.tMs, 0);

  final Fix fix;
}

final class _AccelBatch extends _External {
  _AccelBatch(this.readings) : super(readings.last.tMs, 1);

  final List<AccelReading> readings;
}

final class _OsStep extends _External {
  /// [atMs]는 재생기가 이 읽기를 넘기는 시각이다. 보통 읽기 시각과 같고, 격자 옵션([ReplayConfig.osGridMs])이 있으면
  /// 그다음 격자 시각이다. 읽기의 이벤트 시각([reading]의 tMs)은 바꾸지 않는다.
  _OsStep(this.reading, int atMs) : super(atMs, sortOrder);

  static const sortOrder = 2;

  final OsStepReading reading;
}

/// 격자 옵션에서 OS 센서판 감지기의 시계를 넘기는 시각(폰 수면 체제의 5초 깨움). 같은 시각의 OS 읽기 뒤에 둔다.
final class _GridTick extends _External {
  _GridTick(int tMs) : super(tMs, 5);
}

final class _Activity extends _External {
  _Activity(this.reading) : super(reading.tMs, 3);

  final ActivityReading reading;
}

final class _Battery extends _External {
  _Battery(this.reading) : super(reading.tMs, 4);

  final BatteryLevelReading reading;
}

sealed class _Scheduled {
  _Scheduled(this.tMs);

  final int tMs;
}

final class _Wake extends _Scheduled {
  _Wake(super.tMs, this.tag);

  final String tag;
}

final class _FixResponse extends _Scheduled {
  _FixResponse(super.tMs, {required this.requestMs, this.fix});

  final int requestMs;
  final Fix? fix;
}

class _Replay {
  _Replay(this.data, this.policy, this.detector, this.config);

  final SessionData data;
  final CollectionPolicy policy;
  final StepDetector detector;
  final ReplayConfig config;

  final _fixes = <FixRecord>[];
  final _actions = <ActionRecord>[];

  /// 걸음 감지기 상태가 바뀐 순간들. 머문 곳 묶기가 정지 구간으로 쓴다(걸음 CLI의 step_states.csv와 같은 규칙).
  final _stepStates = <StateChange>[];

  /// 예약 사건. 시각순으로 유지하고, 같은 시각은 예약한 순서대로 둔다.
  final _scheduled = <_Scheduled>[];

  int _nowMs = 0;
  Fix? _lastFix;
  _FixResponse? _pendingFix;
  StartContinuous? _continuous;
  int _continuousSinceMs = 0;
  Fix? _lastContinuous;

  int _fixRequests = 0;
  int _fixSuccesses = 0;
  int _fixFailures = 0;
  int _continuousFixes = 0;
  int _gpsOnMs = 0;

  ReplayResult run() {
    final start = data.startMs;
    final end = data.endMs;
    if (start == null || end == null) {
      throw ArgumentError('세션에 기록이 없습니다: ${data.sessionId}');
    }
    final timeline = _buildTimeline(start, end);

    _nowMs = start;
    _apply(policy.onStart(_ctx()));

    var next = 0;
    while (true) {
      final external = next < timeline.length ? timeline[next] : null;
      final scheduled = _scheduled.isEmpty ? null : _scheduled.first;
      if (external == null && scheduled == null) break;
      if (scheduled != null && (external == null || _scheduledFirst(scheduled, external))) {
        if (scheduled.tMs > end) break;
        _nowMs = scheduled.tMs;
        _scheduled.removeAt(0);
        _handleScheduled(scheduled);
      } else if (external != null) {
        if (external.tMs > end) break;
        _nowMs = external.tMs;
        next++;
        _handleExternal(external);
      }
    }

    // 끝 시각에 켜져 있거나 응답을 기다리는 중이면 끝 시각까지 GPS가 켜져 있던 것으로 센다.
    if (_continuous != null) _gpsOnMs += end - _continuousSinceMs;
    final pending = _pendingFix;
    if (pending != null) _gpsOnMs += end - pending.requestMs;

    final fixes = _recountSteps(_fixes);
    final stays = detectStays(
      [for (final record in fixes) record.fix],
      stillSpans: stillSpans(_stepStates, end),
      params: config.stays,
    );
    return ReplayResult(
      fixes: List.unmodifiable(fixes),
      actions: List.unmodifiable(_actions),
      stays: List.unmodifiable(stays),
      summary: ReplaySummary(
        sessionId: data.sessionId,
        policyId: policy.id,
        policyParams: policy.params,
        detectorId: detector.id,
        detectorParams: detector.params,
        ttffMs: config.ttffMs,
        osGridMs: config.osGridMs,
        osGridIdleMs: config.osGridIdleMs,
        osGridIdleAfterMs: config.osGridIdleAfterMs,
        startMs: start,
        endMs: end,
        fixRequests: _fixRequests,
        fixSuccesses: _fixSuccesses,
        fixFailures: _fixFailures,
        continuousFixes: _continuousFixes,
        gpsOnMs: _gpsOnMs,
        stayParams: config.stays.params,
        stayCount: stays.length,
        policyStats: _policyStats(),
      ),
    );
  }

  /// 정책이 알리는 안쪽 값(ReportsStats). 알리지 않는 정책은 빈 값이라 summary.json이 이전과 같다.
  Map<String, Object> _policyStats() {
    if (policy case ReportsStats(:final stats)) return stats;
    return const {};
  }

  PolicyContext _ctx() => PolicyContext(nowMs: _nowMs, lastFix: _lastFix);

  /// 격자 옵션으로 OS 센서판 감지기를 폰 수면 체제처럼 격자 시각에만 넘기는가.
  bool get _osGridClock => config.osGridMs != null && detector is OsStepDetector;

  /// [scheduled]를 [external]보다 먼저 처리하는가. 같은 시각이면 예약 사건(깨우기·측위 응답)이 먼저다 — 결정적인 순서를
  /// 위해서다. 격자 옵션에서는 폰 수면 체제의 한 번 깸(WakeCycle)을 따른다: 그 격자 시각의 GPS·OS 걸음 읽기(묶음) →
  /// 만기된 깨우기 → 활동·배터리·감지기 시계(_GridTick) → 측위 응답. 폰에서 측위 응답은 깸이 끝난 뒤 따로 온다 — ttff 0이면
  /// 묶음 앞쪽 걸음이 낸 요청의 응답이 같은 시각이라, 앞에 두면 묶음 나머지보다 먼저 감지기 걸음 수를 0으로 되돌린다.
  /// 깨우기가 감지기 시계보다 늦으면 시계가 바꾼 상태가 그 깨우기를 무효로 만든다.
  bool _scheduledFirst(_Scheduled scheduled, _External external) {
    if (scheduled.tMs != external.tMs) return scheduled.tMs < external.tMs;
    if (!_osGridClock) return true;
    return scheduled is _Wake && external.order > _OsStep.sortOrder;
  }

  List<_External> _buildTimeline(int start, int end) {
    final grid = config.osGridMs;
    final idle = config.osGridIdleMs;
    final idleAfter = config.osGridIdleAfterMs;
    // 적응 격자는 OS 읽기만으로 정해진다(정책과 상관없다) — 격자 시각과 읽기마다 넘길 시각을 미리 셈한다.
    final adaptive = grid != null && idle != null && idleAfter != null
        ? _adaptiveGrid(data.osSteps, start, end, activeMs: grid, idleMs: idle, idleAfterMs: idleAfter)
        : null;
    final ticks = <_External>[];
    var accelAsClock = true;
    if (grid != null && _osGridClock) {
      // 격자 옵션에서 OS 센서판 감지기는 폰 수면 체제처럼 깰 때(격자 시각)만 시계가 간다. 1초 가속도 묶음을 시계로 쓰지
      // 않는다 — 폰은 수면 체제에서 가속도를 켜지 않는다.
      accelAsClock = false;
      if (adaptive != null) {
        ticks.addAll(adaptive.ticks.map(_GridTick.new));
      } else {
        for (var t = start + grid; t <= end; t += grid) {
          ticks.add(_GridTick(t));
        }
      }
    }
    final items = <_External>[
      for (final fix in data.fixes) _GpsRow(fix),
      if (accelAsClock)
        for (final batch in accelBatches(data.accel, config.accelBatchMs)) _AccelBatch(batch),
      for (var i = 0; i < data.osSteps.length; i++)
        _OsStep(
            data.osSteps[i],
            grid == null
                ? data.osSteps[i].tMs
                : adaptive?.deliverAt[i] ?? _nextGridMs(data.osSteps[i].tMs, start, grid)),
      for (final reading in data.activities) _Activity(reading),
      ..._batteryChanges(),
      ...ticks,
    ];
    final order = List<int>.generate(items.length, (i) => i);
    order.sort((a, b) {
      final x = items[a];
      final y = items[b];
      final byTime = x.tMs.compareTo(y.tMs);
      if (byTime != 0) return byTime;
      final byKind = x.order.compareTo(y.order);
      return byKind != 0 ? byKind : a.compareTo(b);
    });
    return [for (final i in order) items[i]];
  }

  Iterable<_Battery> _batteryChanges() sync* {
    int? last;
    for (final reading in data.battery) {
      if (reading.levelPct != last) {
        last = reading.levelPct;
        yield _Battery(reading);
      }
    }
  }

  void _handleExternal(_External event) {
    switch (event) {
      case _GpsRow(:final fix):
        _maybeDeliverContinuous(fix);
      case _AccelBatch(:final readings):
        _deliverStep(detector.onAccel(event.tMs, readings));
      case _OsStep(:final reading):
        _deliverStep(detector.onOsStep(reading));
      case _Activity(:final reading):
        _deliver(ActivityUpdate(tMs: event.tMs, type: reading.type, confidence: reading.confidence));
      case _Battery(:final reading):
        _deliver(BatteryLevel(tMs: event.tMs, pct: reading.levelPct));
      case _GridTick():
        _deliverStep(detector.onAccel(event.tMs, const []));
    }
  }

  void _handleScheduled(_Scheduled event) {
    switch (event) {
      case _Wake(:final tag):
        _deliver(Wakeup(tMs: event.tMs, tag: tag));
      case _FixResponse(:final requestMs, :final fix):
        _pendingFix = null;
        _gpsOnMs += event.tMs - requestMs;
        if (fix == null) {
          _fixFailures++;
        } else {
          _fixSuccesses++;
          _recordFix(fix, 'single');
        }
        _deliver(FixResult(tMs: event.tMs, fix: fix));
    }
  }

  void _maybeDeliverContinuous(Fix row) {
    final settings = _continuous;
    if (settings == null) return;
    // 연속 측위를 켜도 첫 위치는 ttff 뒤에 나온다.
    if (row.tMs < _continuousSinceMs + config.ttffMs) return;
    final last = _lastContinuous;
    if (last != null) {
      // 간격은 10% 여유를 둔다 — 1초를 요청해도 실제 기록 간격은 990~1010ms로 흔들린다.
      if (row.tMs - last.tMs < settings.intervalMs * 0.9) return;
      if (settings.distanceFilterM > 0 &&
          haversineMeters(last.lat, last.lng, row.lat, row.lng) < settings.distanceFilterM) {
        return;
      }
    }
    _lastContinuous = row;
    _continuousFixes++;
    _recordFix(row, 'continuous');
    _deliver(ContinuousFix(tMs: row.tMs, fix: row));
  }

  void _recordFix(Fix fix, String kind) {
    _fixes.add(FixRecord(
      fix: fix,
      stepsSincePrev: detector.stepsSinceLastFix,
      state: _stateLabel(),
      kind: kind,
    ));
    detector.onFix();
    _lastFix = fix;
  }

  String _stateLabel() {
    if (policy case ReportsState(:final stateLabel)) return stateLabel;
    return detector.state.name;
  }

  /// fixes.csv의 steps_since_prev를 걸음 시각으로 다시 센다: 직전 측위 시각 이상 ~ 이 측위 시각 미만의 걸음 수.
  ///
  /// 정책에 알린 stepsSinceLastFix는 그 순간까지 센 걸음뿐이다. 제안판 감지기는 연속 5걸음을 확인한 뒤 앞선 걸음을
  /// 소급해 세므로, 걷기 시작하고 몇 초 안에 측위하면 그 앞 걸음은 측위 이전 몫으로 늦게 셈해져 어느 행에도
  /// 남지 않았다. 정책은 미래를 보면 안 되므로 그대로 두고, 결과 파일만 재생이 끝난 뒤 바로잡는다. 걸음 시각을
  /// 모르는 감지기는 알린 값을 그대로 쓴다.
  List<FixRecord> _recountSteps(List<FixRecord> fixes) {
    if (detector case final StepTimeline timeline) {
      final times = timeline.takeStepTimes()..sort();
      final recounted = <FixRecord>[];
      var next = 0;
      for (final record in fixes) {
        final from = next;
        while (next < times.length && times[next] < record.tMs) {
          next++;
        }
        recounted.add(FixRecord(
          fix: record.fix,
          stepsSincePrev: next - from,
          state: record.state,
          kind: record.kind,
        ));
      }
      return recounted;
    }
    return fixes;
  }

  void _deliverStep(StepUpdate? update) {
    if (update == null) return;
    if (_stepStates.isEmpty || _stepStates.last.state != update.state) {
      _stepStates.add(StateChange(tMs: update.tMs, state: update.state, cadenceHz: update.cadenceHz));
    }
    _deliver(update);
  }

  void _deliver(PolicyEvent event) => _apply(policy.onEvent(event, _ctx()));

  void _apply(List<PolicyAction> actions) {
    for (final action in actions) {
      _actions.add(ActionRecord(tMs: _nowMs, action: action));
      switch (action) {
        case RequestFix(:final timeoutMs):
          _requestFix(timeoutMs);
        case final StartContinuous start:
          if (_continuous != null) _gpsOnMs += _nowMs - _continuousSinceMs;
          _continuous = start;
          _continuousSinceMs = _nowMs;
          _lastContinuous = null;
        case StopContinuous():
          if (_continuous != null) {
            _gpsOnMs += _nowMs - _continuousSinceMs;
            _continuous = null;
          }
        case WakeAt(:final tMs, :final tag):
          _schedule(_Wake(math.max(tMs, _nowMs), tag));
      }
    }
  }

  void _requestFix(int timeoutMs) {
    // 이미 응답을 기다리는 중이면 새로 켜지 않는다 — 실제 기기도 진행 중인 요청에 합쳐진다.
    if (_pendingFix != null) return;
    _fixRequests++;
    final deadline = _nowMs + timeoutMs;
    final index = _firstFixAtOrAfter(_nowMs + config.ttffMs);
    final row = index < data.fixes.length ? data.fixes[index] : null;
    final response = row != null && row.tMs <= deadline
        ? _FixResponse(row.tMs, requestMs: _nowMs, fix: row)
        : _FixResponse(deadline, requestMs: _nowMs);
    _pendingFix = response;
    _schedule(response);
  }

  int _firstFixAtOrAfter(int tMs) {
    var low = 0;
    var high = data.fixes.length;
    while (low < high) {
      final mid = (low + high) >> 1;
      if (data.fixes[mid].tMs < tMs) {
        low = mid + 1;
      } else {
        high = mid;
      }
    }
    return low;
  }

  void _schedule(_Scheduled event) {
    // 같은 시각인 사건 뒤에 넣어 예약한 순서를 지킨다. 격자 옵션에서는 깨우기를 같은 시각의 측위 응답 앞에 넣는다 — 폰은
    // 만기된 깨우기를 깸 안에서 부르고 측위 응답은 깸이 끝난 뒤 받는다([_scheduledFirst]).
    var i = _scheduled.length;
    while (i > 0 && _queuedAfter(_scheduled[i - 1], event)) {
      i--;
    }
    _scheduled.insert(i, event);
  }

  bool _queuedAfter(_Scheduled queued, _Scheduled event) =>
      queued.tMs > event.tMs ||
      (_osGridClock && queued.tMs == event.tMs && event is _Wake && queued is _FixResponse);
}

/// [tMs] 이후(같으면 그 시각) 첫 격자 시각. 격자는 [startMs]부터 [gridMs] 간격이다.
int _nextGridMs(int tMs, int startMs, int gridMs) {
  final k = (tMs - startMs + gridMs - 1) ~/ gridMs;
  return startMs + k * gridMs;
}

/// 적응 격자([ReplayConfig.osGridIdleMs]). [readings]는 시각순이다. 시작 시각부터 격자 시각을 차례로 정하면서 읽기마다
/// 그 시각 이후(같으면 그 시각) 첫 격자 시각을 [deliverAt]에 둔다. [ticks]는 감지기 시계를 넘길 격자 시각(시작 뒤 ~ 끝
/// 시각)이다 — 고정 격자처럼 시작 시각 자체는 읽기만 넘긴다.
///
/// 격자 시각 t의 다음 간격은 폰 WakeCycle의 걸음 확인 간격과 같은 규칙이다: t에 새 걸음을 넘겼거나, t까지 넘긴 마지막 새
/// 걸음의 시각(새 걸음 전에는 시작 시각)이 t보다 [idleAfterMs] 안쪽이면 [activeMs], 아니면 [idleMs]. 새 걸음은 누적값이
/// 앞 누적값보다 는 읽기다 — 첫 누적값은 기준일 뿐이고, 상태 읽기·값을 못 읽는 행은 보지 않는다.
({List<int> ticks, List<int> deliverAt}) _adaptiveGrid(
  List<OsStepReading> readings,
  int startMs,
  int endMs, {
  required int activeMs,
  required int idleMs,
  required int idleAfterMs,
}) {
  final ticks = <int>[];
  final deliverAt = List<int>.filled(readings.length, startMs);
  var lastStepMs = startMs;
  int? lastCount;
  var next = 0;
  var t = startMs;
  while (true) {
    var stepped = false;
    while (next < readings.length && readings[next].tMs <= t) {
      final reading = readings[next];
      deliverAt[next++] = t;
      if (reading.kind != OsStepReading.count) continue;
      final value = int.tryParse(reading.value);
      if (value == null) continue;
      if (lastCount != null && value > lastCount) {
        stepped = true;
        lastStepMs = math.max(lastStepMs, reading.tMs);
      }
      lastCount = value;
    }
    if (t > startMs && t <= endMs) ticks.add(t);
    // 끝 시각에 이르면 멈춘다. 마지막 격자보다 늦은 읽기는 끝 시각 뒤 격자에 두므로, 고정 격자처럼 재생이 넘기지 않는다.
    if (t >= endMs && next >= readings.length) break;
    t += stepped || t - lastStepMs < idleAfterMs ? activeMs : idleMs;
  }
  return (ticks: ticks, deliverAt: deliverAt);
}
