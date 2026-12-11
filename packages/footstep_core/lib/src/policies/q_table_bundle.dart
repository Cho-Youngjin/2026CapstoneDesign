import 'q_table_policy.dart';

/// 실험 화면에서 서버 표를 고르는 정책 파라미터 값(`table=server`, `table_low=server_low`).
const serverQTableName = 'server';
const serverLowQTableName = 'server_low';

/// 서버가 내려주는 Q 표 묶음(2026-12-11, 서버 배포 1단계). 연구 PC가 `python -m analysis.qlearn --json-out`으로 만들고
/// 서버는 받은 그대로 내려준다. 만들 때 모양을 검사해, 잘못된 표는 기록을 시작하기 전에 FormatException으로 거절한다.
class QTableBundle {
  QTableBundle({required this.version, required this.defaultName, this.lowName, required this.tables}) {
    _check();
  }

  /// 묶음을 구분하는 문자열(만든 시각 등). meta.json에 함께 남아 어떤 표로 기록했는지 가린다.
  final String version;
  final String defaultName;
  final String? lowName;
  final Map<String, QTable> tables;

  QTable get defaultTable => tables[defaultName]!;
  QTable? get lowTable => lowName == null ? null : tables[lowName];

  /// 정책 파라미터 별칭으로 쓸 표. createPolicy의 extraQTables로 넘긴다.
  Map<String, QTable> get aliasTables => {
        serverQTableName: defaultTable,
        serverLowQTableName: ?lowTable,
      };

  factory QTableBundle.fromJson(Map<String, Object?> json) {
    try {
      return QTableBundle(
        version: json['version'] as String,
        defaultName: json['default'] as String,
        lowName: json['low'] as String?,
        tables: {
          for (final e in (json['tables'] as Map).entries)
            e.key as String: QTable.fromJson((e.value as Map).cast<String, Object?>()),
        },
      );
    } on TypeError catch (e) {
      throw FormatException('Q 표 묶음 형식이 틀렸습니다: $e');
    }
  }

  Map<String, Object?> toJson() => {
        'version': version,
        'default': defaultName,
        'low': lowName,
        'tables': {for (final e in tables.entries) e.key: e.value.toJson()},
      };

  void _check() {
    if (version.trim().isEmpty) throw const FormatException('Q 표 묶음에 version이 없습니다');
    if (!tables.containsKey(defaultName)) throw FormatException('묶음에 기본 표 $defaultName이 없습니다');
    if (lowName != null && !tables.containsKey(lowName)) throw FormatException('묶음에 부족 표 $lowName이 없습니다');
    for (final MapEntry(key: name, value: t) in tables.entries) {
      if (t.waitsS.isEmpty || t.budgetsM.isEmpty || t.waitsS.any((w) => w <= 0) || t.budgetsM.any((b) => b <= 0)) {
        throw FormatException('표 $name의 행동 목록이 틀렸습니다');
      }
      for (final e in t.extra) {
        if (!QTable.extraSizes.containsKey(e)) throw FormatException('표 $name에 모르는 특징 $e');
      }
      if (t.actions.length != t.stateCount) {
        throw FormatException('표 $name의 상태 수가 ${t.stateCount}가 아닙니다: ${t.actions.length}');
      }
      final actionCount = t.waitsS.length * t.budgetsM.length;
      if (t.actions.any((a) => a < 0 || a >= actionCount)) throw FormatException('표 $name에 없는 행동 번호가 있습니다');
    }
  }
}
