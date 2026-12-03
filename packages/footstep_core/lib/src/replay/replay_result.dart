import '../events/policy_action.dart';
import '../model/fix.dart';
import '../stays/stay_detector.dart';

/// 정책에 알린 위치 하나(fixes.csv의 행).
class FixRecord {
  const FixRecord({
    required this.fix,
    required this.stepsSincePrev,
    required this.state,
    required this.kind,
  });

  final Fix fix;

  /// 직전에 알린 위치 이후 걸음 수.
  final int stepsSincePrev;

  /// 정책 상태(ReportsState) 또는 걸음 감지기 상태 이름.
  final String state;

  /// `single`(RequestFix 응답) 또는 `continuous`(연속 측위).
  final String kind;

  int get tMs => fix.tMs;
}

/// 정책이 낸 할 일 하나(actions.csv의 행).
class ActionRecord {
  const ActionRecord({required this.tMs, required this.action});

  final int tMs;
  final PolicyAction action;
}

/// 재생 한 번의 요약(summary.json). 키는 R6 분석(Python)이 읽기 쉬운 snake_case다.
class ReplaySummary {
  const ReplaySummary({
    required this.sessionId,
    required this.policyId,
    required this.policyParams,
    required this.detectorId,
    this.detectorParams = const {},
    required this.ttffMs,
    required this.startMs,
    required this.endMs,
    required this.fixRequests,
    required this.fixSuccesses,
    required this.fixFailures,
    required this.continuousFixes,
    required this.gpsOnMs,
    this.stayParams = const {},
    this.stayCount = 0,
    this.osGridMs,
    this.policyStats = const {},
    this.osGridIdleMs,
    this.osGridIdleAfterMs,
  });

  final String sessionId;
  final String policyId;
  final Map<String, Object> policyParams;
  final String detectorId;

  /// 걸음 감지기 파라미터. 감지기 파라미터를 바꿔 가며 재생한 결과를 구분하려고 남긴다.
  final Map<String, Object> detectorParams;
  final int ttffMs;
  final int startMs;
  final int endMs;
  final int fixRequests;
  final int fixSuccesses;
  final int fixFailures;
  final int continuousFixes;

  /// 추정 GPS 켜짐 시간. 단발은 요청~응답, 연속은 켠 때~끈 때.
  final int gpsOnMs;

  /// 머문 곳 묶기 설정(StayParams.params)과 찾은 머문 곳 수.
  final Map<String, Object> stayParams;
  final int stayCount;

  /// 재생기 격자 옵션(ReplayConfig.osGridMs). 줄 때만 summary.json에 `os_grid_ms`로 남긴다 — 옵션 없이 돈 결과 파일은
  /// 이전과 같다.
  final int? osGridMs;

  /// 정책이 끝날 때 알린 안쪽 값(ReportsStats, 예: 배운 보폭). 비어 있지 않을 때만 summary.json에 `policy_stats`로
  /// 남긴다 — 이 값을 내지 않는 설정의 결과 파일은 이전과 같다.
  final Map<String, Object> policyStats;
  /// 적응 격자 옵션(ReplayConfig.osGridIdleMs·osGridIdleAfterMs). 줄 때만 `os_grid_idle_ms`·`os_grid_idle_after_ms`로 남긴다.
  final int? osGridIdleMs;
  final int? osGridIdleAfterMs;

  int get durationMs => endMs - startMs;

  int get totalFixes => fixSuccesses + continuousFixes;

  double get fixesPerHour => durationMs == 0 ? 0 : totalFixes / (durationMs / 3600000);

  Map<String, Object?> toJson() => {
        'session_id': sessionId,
        'policy_id': policyId,
        'policy_params': policyParams,
        'detector_id': detectorId,
        'detector_params': detectorParams,
        'ttff_ms': ttffMs,
        'os_grid_ms': ?osGridMs,
        'os_grid_idle_ms': ?osGridIdleMs,
        'os_grid_idle_after_ms': ?osGridIdleAfterMs,
        'start_ms': startMs,
        'end_ms': endMs,
        'duration_s': durationMs / 1000,
        'fix_requests': fixRequests,
        'fix_successes': fixSuccesses,
        'fix_failures': fixFailures,
        'continuous_fixes': continuousFixes,
        'total_fixes': totalFixes,
        'gps_on_s': gpsOnMs / 1000,
        'fixes_per_hour': fixesPerHour,
        'stay_params': stayParams,
        'stays': stayCount,
        if (policyStats.isNotEmpty) 'policy_stats': policyStats,
      };
}

class ReplayResult {
  const ReplayResult({
    required this.fixes,
    required this.actions,
    this.stays = const [],
    required this.summary,
  });

  final List<FixRecord> fixes;
  final List<ActionRecord> actions;

  /// 남은 점으로 묶은 머문 곳(stays.csv).
  final List<Stay> stays;
  final ReplaySummary summary;
}
