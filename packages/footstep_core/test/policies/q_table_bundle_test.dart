import 'dart:convert';

import 'package:footstep_core/footstep_core.dart';
import 'package:test/test.dart';

QTable table({double lam = 0.7, int action = 5}) => QTable(
      variant: 'fixed',
      lam: lam,
      waitsS: const [15, 30, 60, 120, 300, 600],
      budgetsM: const [35.0, 50.0, 75.0, double.infinity],
      actions: List.filled(576, action),
      extra: const ['since'],
      retry: true,
    );

Map<String, Object?> bundleJson() => {
      'version': 'v1',
      'default': 'a',
      'low': 'b',
      'tables': {'a': table().toJson(), 'b': table(lam: 1).toJson()},
    };

void main() {
  test('QTable은 JSON으로 갔다 와도 같고, 예산 무한대는 null로 쓴다', () {
    final json = table().toJson();
    expect(json['budgetsM'], [35.0, 50.0, 75.0, null]);
    final back = QTable.fromJson(jsonDecode(jsonEncode(json)) as Map<String, Object?>);
    expect(back.toJson(), json);
    expect(back.budgetsM.last, double.infinity);
  });

  test('앱에 든 상수 표는 모두 JSON 왕복이 같다', () {
    for (final entry in qTables.entries) {
      expect(QTable.fromJson(jsonDecode(jsonEncode(entry.value.toJson())) as Map<String, Object?>).toJson(),
          entry.value.toJson(),
          reason: entry.key);
    }
  });

  test('묶음을 읽고 별칭 표 server·server_low를 낸다', () {
    final bundle = QTableBundle.fromJson(jsonDecode(jsonEncode(bundleJson())) as Map<String, Object?>);
    expect(bundle.version, 'v1');
    expect(bundle.aliasTables.keys, [serverQTableName, serverLowQTableName]);
    expect(bundle.aliasTables[serverLowQTableName]!.lam, 1);
    expect(bundle.toJson(), bundleJson());
  });

  test('low가 없으면 별칭은 server 하나다', () {
    final json = bundleJson()..['low'] = null;
    expect(QTableBundle.fromJson(json).aliasTables.keys, [serverQTableName]);
  });

  test('모양이 틀린 묶음은 FormatException', () {
    expect(() => QTableBundle.fromJson({...bundleJson(), 'default': 'zz'}), throwsFormatException);
    expect(() => QTableBundle.fromJson({...bundleJson(), 'version': ''}), throwsFormatException);
    final short = table().toJson()..['actions'] = [1, 2, 3];
    expect(() => QTableBundle.fromJson({...bundleJson(), 'tables': {'a': short, 'b': table().toJson()}}),
        throwsFormatException);
    final badAction = table().toJson()..['actions'] = List.filled(576, 24);
    expect(() => QTableBundle.fromJson({...bundleJson(), 'tables': {'a': badAction, 'b': table().toJson()}}),
        throwsFormatException);
    expect(() => QTableBundle.fromJson({'version': 3}), throwsFormatException);
  });

  test('createPolicy는 실어 온 표를 상수 표보다 먼저 찾는다', () {
    final extra = {serverQTableName: table()};
    final policy = createPolicy('q_table', {'table': serverQTableName}, extra);
    expect(policy.id, 'q_table');
    expect(() => createPolicy('q_table', {'table': serverQTableName}), throwsArgumentError);
  });

  test('묶음 도구: 상수 표로 export하고 check는 같으면 0, 다르면 1', () {
    final name = qTables.keys.last;
    final out = StringBuffer();
    final json = exportBuiltInBundle(defaultName: name, version: 'frozen');
    expect(QTableBundle.fromJson(json).defaultTable.toJson(), qTables[name]!.toJson());
    expect(checkBundleAgainstBuiltIn(QTableBundle.fromJson(json), out), 0);
    final changed = QTableBundle(version: 'x', defaultName: name, tables: {name: table(action: 0)});
    expect(checkBundleAgainstBuiltIn(changed, out), 1);
    expect(runQTableBundleCli(['nope'], out), 64);
  });
}
