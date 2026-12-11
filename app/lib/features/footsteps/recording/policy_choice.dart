import 'dart:convert' show jsonEncode;

import 'package:flutter/foundation.dart' show mapEquals;
import 'package:footstep_core/footstep_core.dart' show QTable, qTables;

/// 정책 실행 모드에서 고른 정책·걸음 감지기와 파라미터. 파라미터는 문자열 k=v 그대로 두고, 해석은
/// footstep_core의 정책·감지기 목록(createPolicy·createDetector)이 맡는다 — 재생기와 같은 이름·검사를 쓴다.
class PolicyChoice {
  const PolicyChoice({
    required this.policyId,
    required this.detectorId,
    this.policyParams = const {},
    this.detectorParams = const {},
    this.qTables = const {},
    this.qTableVersion,
  });

  final String policyId;
  final String detectorId;
  final Map<String, String> policyParams;
  final Map<String, String> detectorParams;

  /// 서버에서 받아 실어 보내는 Q 표(별칭 server·server_low → 표, 2026-12-11). 기록 서비스 isolate는 화면의 메모리를
  /// 못 보므로 표 내용을 설정에 담아 넘긴다. meta.json에도 그대로 남아 어떤 표로 기록했는지 다시 볼 수 있다.
  final Map<String, QTable> qTables;

  /// [qTables]를 받은 서버 묶음의 version. 상수 표만 쓰면 null.
  final String? qTableVersion;

  /// 정책이 아니라 수면 체제 기록기가 읽는 파라미터(2026-12-04). 실험 화면에서는 정책 파라미터 칸에 함께 적지만
  /// footstep_core 정책에는 넘기지 않는다([corePolicyParams]). meta.json의 policyParams에는 그대로 남아 분석이 회차를 가른다.
  /// - hb_s: 걷는 동안 걸음 확인 간격(초, 기본 5 — cpu_mode.dart의 sleepHeartbeatMs). 재생의 os_grid_ms에 해당한다.
  static const recorderParamKeys = {'hb_s'};

  /// footstep_core createPolicy에 넘길 정책 파라미터([recorderParamKeys]를 뺀 것).
  Map<String, String> get corePolicyParams => {
        for (final e in policyParams.entries)
          if (!recorderParamKeys.contains(e.key)) e.key: e.value,
      };

  /// hb_s로 정한 걷는 동안 걸음 확인 간격(ms). 없으면 null(기본 간격). 5~30초 정수만 받는다 — 알람 예약(planWake)이
  /// 걸음 확인을 지금 + 5초 뒤로 미루므로 5초보다 짧으면 meta.json에 적힌 간격과 실제 간격이 달라지고, 새 걸음이 없을 때의
  /// 간격(30초)보다 길면 걷는 동안이 더 성기게 된다.
  int? get walkHeartbeatMs {
    final text = policyParams['hb_s'];
    if (text == null) return null;
    final seconds = int.tryParse(text);
    if (seconds == null || seconds < 5 || seconds > 30) {
      throw ArgumentError('hb_s는 5~30초 정수여야 합니다: $text');
    }
    return seconds * 1000;
  }

  Map<String, Object?> toJson() => {
        'policyId': policyId,
        'policyParams': policyParams,
        'detectorId': detectorId,
        'detectorParams': detectorParams,
        if (qTables.isNotEmpty) 'qTables': {for (final e in qTables.entries) e.key: e.value.toJson()},
        if (qTableVersion != null) 'qTableVersion': qTableVersion,
      };

  factory PolicyChoice.fromJson(Map<String, Object?> json) => PolicyChoice(
        policyId: json['policyId'] as String,
        detectorId: json['detectorId'] as String,
        policyParams: Map<String, String>.from(json['policyParams'] as Map? ?? const {}),
        detectorParams: Map<String, String>.from(json['detectorParams'] as Map? ?? const {}),
        qTables: {
          for (final e in ((json['qTables'] as Map?) ?? const {}).entries)
            e.key as String: QTable.fromJson((e.value as Map).cast<String, Object?>()),
        },
        qTableVersion: json['qTableVersion'] as String?,
      );

  @override
  bool operator ==(Object other) =>
      other is PolicyChoice &&
      other.policyId == policyId &&
      other.detectorId == detectorId &&
      mapEquals(other.policyParams, policyParams) &&
      mapEquals(other.detectorParams, detectorParams) &&
      other.qTableVersion == qTableVersion &&
      _tablesKey(other.qTables) == _tablesKey(qTables);

  static String _tablesKey(Map<String, QTable> tables) =>
      jsonEncode({for (final e in tables.entries) e.key: e.value.toJson()});

  @override
  int get hashCode => Object.hash(
        policyId,
        detectorId,
        Object.hashAllUnordered(policyParams.entries.map((e) => '${e.key}=${e.value}')),
        Object.hashAllUnordered(detectorParams.entries.map((e) => '${e.key}=${e.value}')),
        qTableVersion,
      );

  @override
  String toString() => 'PolicyChoice($policyId $policyParams, $detectorId $detectorParams)';
}

/// 정책 실행 모드에서 켤 센서. 쓰지 않는 센서를 켜면 그 전력이 배터리 측정에 섞인다(설계 5-5).
class PolicySensorNeeds {
  const PolicySensorNeeds({required this.accel, required this.osSteps, required this.activity});

  /// 걸음 정보(StepUpdate)를 쓰는 정책. 나머지 정책은 걸음 감지기를 돌려도 결과가 같아 센서를 켜지 않는다.
  static const stepPolicyIds = {'time_speed_still', 'still_suppress', 'step_trigger', 'step_budget'};

  final bool accel;
  final bool osSteps;
  final bool activity;

  /// 걸음 정보를 쓰는 정책만 걸음 감지기의 센서를 켠다 — OS 센서판이면 걸음 센서, 가속도판(brajdic·adaptive)이면
  /// 가속도. 활동 인식은 그것을 쓰는 activity_gated만 켠다.
  factory PolicySensorNeeds.of(PolicyChoice choice) {
    final usesSteps = stepPolicyIds.contains(choice.policyId) || _qTableUsesSteps(choice);
    return PolicySensorNeeds(
      accel: usesSteps && choice.detectorId != 'os',
      osSteps: usesSteps && choice.detectorId == 'os',
      activity: choice.policyId == 'activity_gated',
    );
  }

  /// Q 표 정책(q_table)은 표의 보폭 변형이 none이 아니면 걸음을 쓴다. 배터리 부족 표(table_low)는 기본 표와 변형이
  /// 같아야 하므로(QTablePolicy 생성자) 기본 표만 본다. 모르는 표 이름은 정책을 만들 때 거절된다.
  static bool _qTableUsesSteps(PolicyChoice choice) {
    if (choice.policyId != 'q_table') return false;
    final name = choice.policyParams['table'];
    final variant = (choice.qTables[name] ?? qTables[name])?.variant;
    return variant != null && variant != 'none';
  }
}
