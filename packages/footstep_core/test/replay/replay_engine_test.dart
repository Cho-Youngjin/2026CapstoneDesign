import 'package:footstep_core/footstep_core.dart';
import 'package:test/test.dart';

import '../detectors/synthetic.dart';

/// 걸음 시각을 모르는 감지기 흉내: 가속도 묶음마다 3걸음씩 늘었다고 알린다.
class _NoTimeline implements StepDetector {
  int _total = 0;
  int _atFix = 0;

  @override
  String get id => 'no_timeline';

  @override
  Map<String, Object> get params => const {};

  @override
  StepState get state => StepState.walking;

  @override
  int get totalSteps => _total;

  @override
  int get stepsSinceLastFix => _total - _atFix;

  @override
  StepUpdate? onAccel(int tMs, List<AccelReading> batch) {
    _total += 3;
    return StepUpdate(
        tMs: tMs, state: StepState.walking, totalSteps: _total, stepsSinceLastFix: stepsSinceLastFix);
  }

  @override
  StepUpdate? onOsStep(OsStepReading reading) => null;

  @override
  void onFix() => _atFix = _total;
}

/// 정해 둔 할 일을 돌려주고 받은 사건을 모으는 시험용 정책.
class _Scripted implements CollectionPolicy {
  _Scripted({this.startActions = const [], this.onWake = const {}});

  final List<PolicyAction> startActions;
  final Map<String, List<PolicyAction>> onWake;
  final events = <PolicyEvent>[];

  @override
  String get id => 'scripted';

  @override
  Map<String, Object> get params => const {};

  @override
  List<PolicyAction> onStart(PolicyContext ctx) => startActions;

  @override
  List<PolicyAction> onEvent(PolicyEvent event, PolicyContext ctx) {
    events.add(event);
    if (event is Wakeup) return onWake[event.tag] ?? const [];
    return const [];
  }
}

/// 걸음 사건마다 (사건 시각, 처리 시각, 상태)를 모으는 시험용 정책. 처리 시각은 정책이 받은 ctx.nowMs다.
class _StepLog implements CollectionPolicy {
  final steps = <(int, int, StepState)>[];

  @override
  String get id => 'step_log';

  @override
  Map<String, Object> get params => const {};

  @override
  List<PolicyAction> onStart(PolicyContext ctx) => const [];

  @override
  List<PolicyAction> onEvent(PolicyEvent event, PolicyContext ctx) {
    if (event is StepUpdate) steps.add((event.tMs, ctx.nowMs, event.state));
    return const [];
  }
}

/// 끝날 때 안쪽 값(ReportsStats)을 알리는 시험용 정책.
class _WithStats extends _Scripted implements ReportsStats {
  @override
  Map<String, Object> get stats => const {'learned': 0.7};
}

Fix gps(int tMs, {double lat = 37.5, double lng = 127.0}) =>
    Fix(tMs: tMs, lat: lat, lng: lng, accuracyM: 5);

List<Fix> everySecond(int fromMs, int toMs) => [for (var t = fromMs; t <= toMs; t += 1000) gps(t)];

SessionData session({
  List<Fix> fixes = const [],
  List<AccelReading> accel = const [],
  List<OsStepReading> osSteps = const [],
}) =>
    SessionData(sessionId: 'test', fixes: fixes, accel: accel, osSteps: osSteps);

OsStepReading count(int tMs, int value) =>
    OsStepReading(tMs: tMs, kind: OsStepReading.count, value: '$value');

void main() {
  test('정책이 알린 안쪽 값(ReportsStats)은 summary.json의 policy_stats로 남고, 알리지 않으면 키가 없다', () {
    final data = session(fixes: everySecond(0, 5000));
    expect(replaySession(data, _WithStats(), OsStepDetector()).summary.toJson()['policy_stats'], {'learned': 0.7});
    expect(replaySession(data, _Scripted(), OsStepDetector()).summary.toJson().containsKey('policy_stats'), isFalse);
  });

  test('RequestFix는 요청 시각 이후의 첫 GPS 행을 그 행의 시각에 돌려준다', () {
    final policy = _Scripted(
      startActions: [const WakeAt(tMs: 2500, tag: 'a')],
      onWake: {'a': [const RequestFix()]},
    );

    final result = replaySession(session(fixes: everySecond(0, 10000)), policy, OsStepDetector());

    expect(result.fixes.single.tMs, 3000);
    expect(result.fixes.single.kind, 'single');
    final response = policy.events.whereType<FixResult>().single;
    expect(response.tMs, 3000);
    expect(response.fix!.tMs, greaterThanOrEqualTo(2500)); // 미래 정보 없음
    expect(result.summary.fixRequests, 1);
    expect(result.summary.fixSuccesses, 1);
    expect(result.summary.gpsOnMs, 500);
  });

  test('ttff만큼 늦은 첫 행을 받는다', () {
    final policy = _Scripted(
      startActions: [const WakeAt(tMs: 2500, tag: 'a')],
      onWake: {'a': [const RequestFix()]},
    );

    final result = replaySession(session(fixes: everySecond(0, 10000)), policy, OsStepDetector(),
        config: const ReplayConfig(ttffMs: 5000));

    expect(result.fixes.single.tMs, 8000);
    expect(result.summary.gpsOnMs, 5500);
  });

  test('GPS 공백이 제한 시간보다 길면 제한 시간에 실패를 알린다', () {
    final policy = _Scripted(
      startActions: [const WakeAt(tMs: 2500, tag: 'a')],
      onWake: {'a': [const RequestFix()]},
    );
    final fixes = [...everySecond(0, 2000), ...everySecond(30000, 40000)];

    final result = replaySession(session(fixes: fixes), policy, OsStepDetector());

    final response = policy.events.whereType<FixResult>().single;
    expect(response.tMs, 17500);
    expect(response.failed, isTrue);
    expect(result.fixes, isEmpty);
    expect(result.summary.fixFailures, 1);
    expect(result.summary.gpsOnMs, 15000);
  });

  test('연속 측위는 간격·거리 필터대로 행을 흘려보내고 켜진 시간을 센다', () {
    // 1초에 북쪽으로 3m씩 움직인다 → 10m 필터면 4초(12m)마다 알린다.
    const degPerMeter = 1 / 111195;
    final fixes = [
      for (var s = 0; s <= 30; s++) gps(s * 1000, lat: 37.5 + s * 3 * degPerMeter),
    ];
    final policy = _Scripted(
      startActions: [
        const StartContinuous(intervalMs: 1000, distanceFilterM: 10),
        const WakeAt(tMs: 20000, tag: 'stop'),
      ],
      onWake: {'stop': [const StopContinuous()]},
    );

    final result = replaySession(session(fixes: fixes), policy, OsStepDetector());

    expect(result.fixes.map((f) => f.tMs), [0, 4000, 8000, 12000, 16000]);
    expect(result.fixes.every((f) => f.kind == 'continuous'), isTrue);
    expect(result.summary.continuousFixes, 5);
    expect(result.summary.gpsOnMs, 20000);
  });

  test('가속도 묶음과 OS 걸음이 걸음 감지기를 거쳐 정책에 간다', () {
    final policy = _Scripted();
    final accel = [
      for (var t = 0; t <= 8000; t += 10) AccelReading(tMs: t, x: 0, y: 9.8, z: 0),
    ];

    replaySession(session(accel: accel, osSteps: [count(0, 100), count(1000, 103)]), policy,
        OsStepDetector());

    final updates = policy.events.whereType<StepUpdate>().toList();
    // 첫 OS 걸음 읽기(0ms)에서 정지로 시작했음을 알리고, 걸음이 늘면 보행, 4초 넘게 멈추면 다시 정지다.
    expect(updates.map((u) => (u.tMs, u.state)),
        [(0, StepState.still), (1000, StepState.walking), (5990, StepState.still)]);
  });

  test('측위 기록에 직전 측위 이후 걸음 수와 상태가 들어간다', () {
    final policy = _Scripted(
      startActions: [const WakeAt(tMs: 2000, tag: 'a'), const WakeAt(tMs: 4000, tag: 'b')],
      onWake: {'a': [const RequestFix()], 'b': [const RequestFix()]},
    );
    final data = session(
      fixes: everySecond(0, 5000),
      osSteps: [count(0, 0), count(1000, 10), count(3000, 15)],
    );

    final result = replaySession(data, policy, OsStepDetector());

    expect(result.fixes.map((f) => f.stepsSincePrev), [10, 5]);
    expect(result.fixes.map((f) => f.state), ['walking', 'walking']);
  });

  test('측위와 같은 시각의 걸음은 다음 측위 구간에 들어간다(직전 측위 이상, 이번 측위 미만)', () {
    final policy = _Scripted(
      startActions: [const WakeAt(tMs: 2000, tag: 'a'), const WakeAt(tMs: 4000, tag: 'b')],
      onWake: {'a': [const RequestFix()], 'b': [const RequestFix()]},
    );
    final data = session(
      fixes: everySecond(0, 5000),
      osSteps: [count(0, 0), count(2000, 10), count(3000, 15)],
    );

    final result = replaySession(data, policy, OsStepDetector());

    expect(result.fixes.map((f) => f.tMs), [2000, 4000]);
    expect(result.fixes.map((f) => f.stepsSincePrev), [0, 15]);
  });

  test('제안판 감지기가 연속 걸음을 확인하기 전에 측위해도 그 앞 걸음이 steps_since_prev에 남는다', () {
    // 걷기 시작 2초 만에 측위한다. 제안판은 박자 창(3초)이 차고 연속 5걸음을 확인한 뒤 앞 걸음을 소급해 센다.
    final policy = _Scripted(
      startActions: [const WakeAt(tMs: 2000, tag: 'a'), const WakeAt(tMs: 10000, tag: 'b')],
      onWake: {'a': [const RequestFix()], 'b': [const RequestFix()]},
    );
    final data = SessionData(sessionId: 'walk', fixes: everySecond(0, 20000), accel: walk(20));

    final result = replaySession(data, policy, AdaptiveStepDetector());

    // 같은 감지기를 정책 없이 돌려 얻은 걸음 시각으로 구간마다 센 값과 같아야 한다.
    final times = runDetector(data, AdaptiveStepDetector()).stepTimes;
    final beforeFirst = times.where((t) => t < 2000).length;
    expect(beforeFirst, greaterThan(0));
    expect(result.fixes.map((f) => f.tMs), [2000, 10000]);
    expect(result.fixes.map((f) => f.stepsSincePrev),
        [beforeFirst, times.where((t) => t >= 2000 && t < 10000).length]);
  });

  test('걸음 시각을 모르는 감지기는 측위 때 알린 걸음 수를 그대로 쓴다', () {
    final policy = _Scripted(
      startActions: [const WakeAt(tMs: 2500, tag: 'a')],
      onWake: {'a': [const RequestFix()]},
    );
    final data = session(
      fixes: everySecond(0, 5000),
      accel: [for (var t = 0; t <= 5000; t += 10) AccelReading(tMs: t, x: 0, y: 9.81, z: 0)],
    );

    final result = replaySession(data, policy, _NoTimeline());

    // 3초 응답 전에 끝난 묶음(0.99·1.99·2.99초) 세 개 × 3걸음.
    expect(result.fixes.single.stepsSincePrev, 9);
  });

  group('머문 곳', () {
    // 2분 동안 남쪽 168m에서 걸어와(1.4m/s) A에서 11분 머문 뒤(2~13분), 북쪽으로 2분 걸어간다(15분에 168m).
    // OS 걸음 읽기는 1초마다이고, 걷는 동안 초당 2걸음씩 는다.
    const degPerMeter = 1 / 111195.08;
    double northAt(int s) => s <= 120 ? (s - 120) * 1.4 : (s <= 780 ? 0 : (s - 780) * 1.4);
    final data = SessionData(
      sessionId: 'stay',
      fixes: [
        for (var s = 0; s <= 900; s++) gps(s * 1000, lat: 37.5 + northAt(s) * degPerMeter),
      ],
      osSteps: [
        for (var s = 0; s <= 900; s++)
          count(s * 1000, s <= 120 ? 2 * s : (s <= 780 ? 240 : 240 + 2 * (s - 780))),
      ],
    );
    FixedIntervalPolicy every5m() => FixedIntervalPolicy(id: 'fixed_5m', intervalMs: 300000);

    test('5분마다 잰 점 두 개뿐이어도 감지기 정지 구간으로 머문 곳과 도착·출발 시각을 잡는다', () {
      final result = replaySession(data, every5m(), OsStepDetector());

      expect(result.fixes.map((f) => f.tMs), [0, 300000, 600000, 900000]);
      final stay = result.stays.single;
      // 마지막 걸음(120초) 4초 뒤 다음 읽기(125초)에 정지, 781초에 걸음이 다시 늘어 보행이다.
      expect((stay.arriveMs, stay.leaveMs, stay.nPoints), (125000, 781000, 2));
      expect(haversineMeters(stay.lat, stay.lng, 37.5, 127.0), lessThan(0.5));
      expect(result.summary.toJson()['stays'], 1);
    });

    test('점만으로 묶으면(use_still=false) 두 점 사이 5분이라 머문 곳이 아니다', () {
      final result = replaySession(data, every5m(), OsStepDetector(),
          config: const ReplayConfig(stays: StayParams(useStillIntervals: false)));

      expect(result.stays, isEmpty);
      expect(result.summary.toJson()['stay_params'],
          {'radius_m': 100.0, 'min_stay_s': 600.0, 'use_still': false, 'still_gap_s': 60.0});
    });
  });

  test('1분 고정 주기로 10분을 재생하면 측위 11번(0분~10분)이다', () {
    final data = session(fixes: everySecond(0, 600000));

    final instant = replaySession(
        data, FixedIntervalPolicy(id: 'fixed_1m', intervalMs: 60000), OsStepDetector());
    expect(instant.summary.fixRequests, 11);
    expect(instant.summary.fixSuccesses, 11);
    expect(instant.summary.gpsOnMs, 0);

    final delayed = replaySession(
        data, FixedIntervalPolicy(id: 'fixed_1m', intervalMs: 60000), OsStepDetector(),
        config: const ReplayConfig(ttffMs: 5000));
    expect(delayed.summary.fixSuccesses, 10); // 마지막 요청의 응답은 세션이 끝난 뒤다
    expect(delayed.summary.gpsOnMs, 50000);
  });

  test('같은 입력이면 항상 같은 결과다', () {
    final data = session(fixes: everySecond(0, 300000));
    ReplayResult run() =>
        replaySession(data, FixedIntervalPolicy(id: 'fixed_30s', intervalMs: 30000), OsStepDetector());

    final a = run();
    final b = run();
    expect(a.summary.toJson(), b.summary.toJson());
    expect(a.fixes.map((f) => f.tMs), b.fixes.map((f) => f.tMs));
    expect(a.actions.map((r) => '${r.tMs} ${r.action}'), b.actions.map((r) => '${r.tMs} ${r.action}'));
  });

  test('summary는 R6 분석이 읽을 키로 내보낸다', () {
    final result = replaySession(session(fixes: everySecond(0, 3600000)),
        FixedIntervalPolicy(id: 'fixed_5m', intervalMs: 300000), OsStepDetector());

    final json = result.summary.toJson();
    expect(json['session_id'], 'test');
    expect(json['policy_id'], 'fixed_5m');
    expect(json['policy_params'], {'interval_s': 300});
    expect(json['detector_id'], 'os');
    expect(json['duration_s'], 3600.0);
    expect(json['total_fixes'], 13);
    expect(json['fixes_per_hour'], 13.0);
    expect(json['gps_on_s'], 0.0); // ttff 0이면 켜자마자 응답이 와 켜진 시간이 없다
    expect(json['fix_requests'], 13);
    expect(json['fix_successes'], 13);
    expect(json['fix_failures'], 0);
    // 한 시간 내내 같은 자리라 측위 13개가 머문 곳 하나로 묶인다.
    expect(json['stay_params'], {'radius_m': 100.0, 'min_stay_s': 600.0, 'use_still': true, 'still_gap_s': 60.0});
    expect(json['stays'], 1);
  });

  test('기록이 없는 세션은 ArgumentError다', () {
    expect(() => replaySession(session(), _Scripted(), OsStepDetector()), throwsArgumentError);
  });

  test('연속 측위가 세션 끝까지 켜져 있으면 켜진 시간이 끝 시각까지 센다', () {
    // continuous_10m 기준선의 GPS 켜짐 시간은 이 경로로만 잡힌다.
    final policy = _Scripted(startActions: [const StartContinuous(intervalMs: 1000)]);

    final result = replaySession(session(fixes: everySecond(0, 10000)), policy, OsStepDetector());

    expect(result.summary.gpsOnMs, 10000);
    expect(result.summary.continuousFixes, 11);
  });

  test('응답을 기다리는 중의 RequestFix는 무시한다', () {
    final policy = _Scripted(
      startActions: [const WakeAt(tMs: 2500, tag: 'a')],
      onWake: {'a': [const RequestFix(), const RequestFix()]},
    );

    final result = replaySession(session(fixes: everySecond(0, 10000)), policy, OsStepDetector(),
        config: const ReplayConfig(ttffMs: 2000));

    expect(result.summary.fixRequests, 1);
    expect(result.summary.fixSuccesses, 1);
    expect(result.fixes, hasLength(1));
    expect(policy.events.whereType<FixResult>(), hasLength(1));
    expect(result.summary.gpsOnMs, 2500); // 켜진 시간도 한 번만 센다
    // 무시된 요청도 actions에는 정책이 낸 그대로 남는다.
    expect(result.actions.where((a) => a.action is RequestFix), hasLength(2));
  });

  test('연속 측위 중 StartContinuous를 또 내면 스트림을 새로 시작하고 켜진 시간은 겹쳐 세지 않는다', () {
    final policy = _Scripted(
      startActions: [
        const StartContinuous(intervalMs: 1000, distanceFilterM: 1000),
        const WakeAt(tMs: 5000, tag: 'restart'),
        const WakeAt(tMs: 10000, tag: 'stop'),
      ],
      onWake: {
        'restart': [const StartContinuous(intervalMs: 1000, distanceFilterM: 1000)],
        'stop': [const StopContinuous()],
      },
    );

    // 같은 자리라 1000m 거리 필터에 걸려 첫 점 말고는 나오지 않는다 — 다시 시작하면 첫 점이 또 나온다.
    final result = replaySession(session(fixes: everySecond(0, 20000)), policy, OsStepDetector());

    expect(result.fixes.map((f) => f.tMs), [0, 5000]);
    expect(result.summary.continuousFixes, 2);
    expect(result.summary.gpsOnMs, 10000);
  });

  test('정지로 시작한 세션에서 still_suppress는 주기 측위를 건너뛴다', () {
    // 5분 동안 걸음 수가 그대로다. 첫 OS 걸음 읽기에서 정지가 알려지면, 시작 때와 첫 정지 확인(1분) 때만
    // 측위하고 두 번째 연속 정지 확인부터 건너뛴다(Zhuang 외 2010). 확인 측위(5분)는 세션 끝(5분) 뒤라 없다.
    final data = session(
      fixes: everySecond(0, 300000),
      osSteps: [count(0, 700), count(150000, 700), count(300000, 700)],
    );

    final result = replaySession(data, StillSuppressPolicy(), OsStepDetector());

    expect(result.summary.fixRequests, 2);
    expect(result.fixes.map((f) => f.tMs), [0, 60000]);
    expect(result.fixes.map((f) => f.state), ['still', 'still']);
    // 비교: 고정 주기는 같은 세션에서 6번(0~5분) 측위한다.
    final fixed = replaySession(
        data, FixedIntervalPolicy(id: 'fixed_1m', intervalMs: 60000), OsStepDetector());
    expect(fixed.summary.fixRequests, 6);
  });

  group('재생 설정 검증', () {
    final data = session(fixes: everySecond(0, 10000));

    test('음수 ttffMs는 ArgumentError다', () {
      expect(
          () => replaySession(data, _Scripted(), OsStepDetector(),
              config: const ReplayConfig(ttffMs: -1)),
          throwsArgumentError);
    });

    test('0 이하의 accelBatchMs는 ArgumentError다', () {
      for (final bad in [0, -1000]) {
        expect(
            () => replaySession(data, _Scripted(), OsStepDetector(),
                config: ReplayConfig(accelBatchMs: bad)),
            throwsArgumentError,
            reason: 'accelBatchMs=$bad');
      }
    });

    test('0 이하의 머문 곳 반경·시간은 재생 전에 ArgumentError다', () {
      for (final bad in [const StayParams(radiusM: 0), const StayParams(minDurationMs: -1)]) {
        expect(() => replaySession(data, _Scripted(), OsStepDetector(), config: ReplayConfig(stays: bad)),
            throwsArgumentError);
      }
    });
  });

  group('osGridMs(폰 수면 체제 흉내)', () {
    // 0~20초 가속도(정지 자세)와 OS 누적 걸음 읽기 셋. 격자는 5초다.
    final data = session(
      accel: [for (var t = 0; t <= 20000; t += 10) AccelReading(tMs: t, x: 0, y: 9.8, z: 0)],
      osSteps: [count(0, 100), count(1200, 103), count(6100, 110)],
    );

    test('OS 걸음은 다음 격자 시각에 넘기되 이벤트 시각은 그대로이고, OS 감지기의 시계는 격자 시각에만 간다', () {
      final policy = _StepLog();

      replaySession(data, policy, OsStepDetector(), config: const ReplayConfig(osGridMs: 5000));

      expect(policy.steps, [
        (0, 0, StepState.still), // 시작 시각의 읽기는 그 시각이 곧 첫 격자다
        (1200, 5000, StepState.walking), // 1.2초 걸음은 5초 격자에 넘긴다(정책은 걸음 시각을 본다)
        (6100, 10000, StepState.walking),
        (15000, 15000, StepState.still), // 마지막 걸음 4초 뒤의 첫 격자(1초 가속도 묶음이 아니라)
      ]);
    });

    test('옵션이 없으면 OS 걸음을 읽기 시각에 넘기고 1초 가속도 묶음이 시계다(이전과 같다)', () {
      final policy = _StepLog();

      replaySession(data, policy, OsStepDetector());

      expect(policy.steps, [
        (0, 0, StepState.still),
        (1200, 1200, StepState.walking),
        (5990, 5990, StepState.still),
        (6100, 6100, StepState.walking),
        (10990, 10990, StepState.still),
      ]);
    });

    test('가속도 감지기는 격자 옵션이 있어도 1초 묶음을 그대로 받는다(OS 읽기는 쓰지 않는다)', () {
      final walking = SessionData(sessionId: 'walk', accel: walk(20), osSteps: [count(0, 0), count(10000, 20)]);
      final plain = _StepLog();
      final gridded = _StepLog();

      replaySession(walking, plain, AdaptiveStepDetector());
      replaySession(walking, gridded, AdaptiveStepDetector(), config: const ReplayConfig(osGridMs: 5000));

      expect(plain.steps, isNotEmpty);
      expect(gridded.steps, plain.steps);
    });

    test('한 격자 시각의 걸음 묶음은 다 넘긴 뒤에 그 묶음이 낸 측위의 응답을 넘긴다(폰은 깰 때 묶음을 한꺼번에 넘긴다)', () {
      // 1초에 한 걸음씩 200초. 예산 측위는 마지막 측위 뒤 61걸음(5m + 61 × 0.75m > 50m)에서 난다. ttff 0이라 65초
      // 격자의 묶음(61~65걸음) 중 61걸음이 낸 요청의 응답도 65초다.
      final walking = session(
        fixes: everySecond(0, 200000),
        osSteps: [for (var t = 0; t <= 200000; t += 1000) count(t, t ~/ 1000)],
      );

      final result = replaySession(walking, StepBudgetPolicy(), OsStepDetector(),
          config: const ReplayConfig(osGridMs: 5000));

      // 묶음을 다 넘긴 뒤 측위하므로 다음 예산은 66걸음부터 센다: 126걸음 → 130초 격자, 191걸음 → 195초 격자.
      // 응답이 묶음 사이에 끼면 62걸음부터 세어 125·185초가 된다.
      expect([for (final f in result.fixes) f.tMs], [0, 65000, 130000, 195000]);
    });

    test('한 격자 시각에서는 걸음 묶음 → 만기된 깨우기 → 감지기 시계 순이다(폰 WakeCycle처럼 깨우기가 시계보다 먼저)', () {
      // 걸음 수를 쓰지 않는 step_budget: 30초 정지 측위 뒤 60.1초에 걸음 하나. 65초 격자에 넘기면 보행으로 바뀌며
      // 마지막 측위(30초) 기준 걷기 타이머(62.1초 → 지금으로 당겨 65초)가 걸린다. 같은 65초의 감지기 시계는 마지막
      // 걸음 4.9초 뒤라 정지로 되돌린다 — 시계를 먼저 넘기면 타이머가 무효가 되어 65초 측위가 사라진다.
      final data = session(
        fixes: everySecond(0, 70000),
        osSteps: [count(0, 100), count(60100, 101)],
      );

      final result = replaySession(data, StepBudgetPolicy(useSteps: false), OsStepDetector(),
          config: const ReplayConfig(osGridMs: 5000));

      expect([for (final f in result.fixes) f.tMs], [0, 30000, 65000]);
    });

    test('0 이하의 osGridMs는 ArgumentError다', () {
      for (final bad in [0, -5000]) {
        expect(() => replaySession(data, _StepLog(), OsStepDetector(), config: ReplayConfig(osGridMs: bad)),
            throwsArgumentError,
            reason: 'osGridMs=$bad');
      }
    });

    test('summary.json에는 옵션을 줄 때만 os_grid_ms가 있다(기존 결과 파일은 그대로)', () {
      expect(replaySession(data, _StepLog(), OsStepDetector()).summary.toJson().containsKey('os_grid_ms'), isFalse);
      expect(
          replaySession(data, _StepLog(), OsStepDetector(), config: const ReplayConfig(osGridMs: 5000))
              .summary
              .toJson()['os_grid_ms'],
          5000);
    });
  });

  group('적응 격자(osGridIdleMs·osGridIdleAfterMs, 폰 수면 체제의 걸음 확인 적응 간격)', () {
    // 걷는 동안 5초, 새 걸음(누적값이 는 OS 읽기)이 60초 없으면 30초 격자. 0초 GPS·200초 GPS가 세션 범위를 정한다.
    const adaptive = ReplayConfig(osGridMs: 5000, osGridIdleMs: 30000, osGridIdleAfterMs: 60000);
    final data = session(
      fixes: [gps(0), gps(200000)],
      osSteps: [
        count(10000, 100), // 첫 누적값은 기준일 뿐 걸음이 아니다
        count(30000, 100), // 값이 늘지 않은 읽기도 걸음이 아니다
        count(62000, 101),
        count(64000, 102),
        count(130000, 103),
      ],
    );

    test('새 걸음 전에는 세션 시작부터 60초 뒤에, 그 뒤에는 마지막 새 걸음 60초 뒤에 30초 격자로 바뀌고, 새 걸음을 넘긴 격자 다음은 5초다', () {
      final policy = _StepLog();

      replaySession(data, policy, OsStepDetector(), config: adaptive);

      // 격자: 0·5·…·55초(시작부터 60초 안), 60초에 쉰다 → 90초(62·64초 걸음을 넘긴다) → 95·…·120초(마지막 새 걸음 64초
      // 뒤 60초 안), 125초에 쉰다 → 155초(130초 걸음) → 160초 ….
      expect(policy.steps, [
        (10000, 10000, StepState.still),
        (62000, 90000, StepState.walking),
        (64000, 90000, StepState.walking),
        (90000, 90000, StepState.still), // 같은 격자의 감지기 시계(마지막 걸음 26초 뒤)
        (130000, 155000, StepState.walking),
        (155000, 155000, StepState.still),
      ]);
    });

    test('쉬는 간격이 걸음 확인 간격과 같으면 고정 격자와 같은 결과다', () {
      final fixed = _StepLog();
      final same = _StepLog();

      replaySession(data, fixed, OsStepDetector(), config: const ReplayConfig(osGridMs: 5000));
      replaySession(data, same, OsStepDetector(),
          config: const ReplayConfig(osGridMs: 5000, osGridIdleMs: 5000, osGridIdleAfterMs: 60000));

      expect(fixed.steps, isNotEmpty);
      expect(same.steps, fixed.steps);
    });

    test('넘긴 새 걸음이 60초보다 오래됐어도(쉬는 간격이 더 길 때) 그 격자 다음은 5초다', () {
      final late = session(
        fixes: [gps(0), gps(300000)],
        osSteps: [count(0, 100), count(70000, 101), count(152000, 102)],
      );
      final policy = _StepLog();

      replaySession(late, policy, OsStepDetector(),
          config: const ReplayConfig(osGridMs: 5000, osGridIdleMs: 90000, osGridIdleAfterMs: 60000));

      // 60초에 쉰다 → 150초에 70초 걸음(80초 전)을 넘긴다 → 155초(152초 걸음) → 마지막 새 걸음 3초 뒤라 5초 → 160초 ….
      expect([for (final s in policy.steps) if (s.$3 == StepState.walking) (s.$1, s.$2)],
          [(70000, 150000), (152000, 155000)]);
    });

    test('쉬는 간격·쉬기까지의 시간은 둘 다 양수로, osGridMs와 함께만 준다', () {
      for (final bad in const [
        ReplayConfig(osGridMs: 5000, osGridIdleMs: 30000),
        ReplayConfig(osGridMs: 5000, osGridIdleAfterMs: 60000),
        ReplayConfig(osGridIdleMs: 30000, osGridIdleAfterMs: 60000),
        ReplayConfig(osGridMs: 5000, osGridIdleMs: 0, osGridIdleAfterMs: 60000),
        ReplayConfig(osGridMs: 5000, osGridIdleMs: 30000, osGridIdleAfterMs: -1),
      ]) {
        expect(() => replaySession(data, _StepLog(), OsStepDetector(), config: bad), throwsArgumentError,
            reason: 'grid=${bad.osGridMs} idle=${bad.osGridIdleMs} after=${bad.osGridIdleAfterMs}');
      }
    });

    test('summary.json에는 옵션을 줄 때만 os_grid_idle_ms·os_grid_idle_after_ms가 있다', () {
      final fixed = replaySession(data, _StepLog(), OsStepDetector(), config: const ReplayConfig(osGridMs: 5000))
          .summary
          .toJson();
      expect(fixed.containsKey('os_grid_idle_ms'), isFalse);
      expect(fixed.containsKey('os_grid_idle_after_ms'), isFalse);

      final json = replaySession(data, _StepLog(), OsStepDetector(), config: adaptive).summary.toJson();
      expect(json['os_grid_ms'], 5000);
      expect(json['os_grid_idle_ms'], 30000);
      expect(json['os_grid_idle_after_ms'], 60000);
    });
  });
}
