import 'dart:convert';
import 'dart:io';

import '../policies/q_table_bundle.dart';
import '../policies/q_tables.dart';

/// 앱에 든 상수 표로 서버용 묶음 JSON을 만든다(지금 고정 표를 그대로 서버에 올려 보는 용도, 2026-12-11).
Map<String, Object?> exportBuiltInBundle({required String defaultName, String? lowName, required String version}) {
  final names = [defaultName, ?lowName];
  for (final n in names) {
    if (!qTables.containsKey(n)) throw ArgumentError('앱에 없는 표: $n (가능: ${qTables.keys.join(', ')})');
  }
  return QTableBundle(
    version: version,
    defaultName: defaultName,
    lowName: lowName,
    tables: {for (final n in names) n: qTables[n]!},
  ).toJson();
}

/// 묶음의 표가 앱에 든 같은 이름 표와 행동까지 같은지 본다. 같으면 0, 다르거나 앱에 없는 이름이면 1.
/// 연구 PC에서 다시 배운 표(qlearn --json-out)가 고정 표를 그대로 재현하는지 확인할 때 쓴다.
int checkBundleAgainstBuiltIn(QTableBundle bundle, StringSink out) {
  var failed = false;
  for (final MapEntry(key: name, value: table) in bundle.tables.entries) {
    final builtIn = qTables[name];
    if (builtIn == null) {
      out.writeln('$name: 앱에 같은 이름 표가 없습니다');
      failed = true;
    } else if (jsonEncode(builtIn.toJson()) != jsonEncode(table.toJson())) {
      out.writeln('$name: 앱의 표와 다릅니다');
      failed = true;
    } else {
      out.writeln('$name: 같음');
    }
  }
  return failed ? 1 : 0;
}

/// `export --default <이름> [--low <이름>] --version <문자열> --out <파일>` 또는 `check <파일>`. 사용법 오류는 64.
int runQTableBundleCli(List<String> args, StringSink out) {
  String? opt(String name) {
    final i = args.indexOf(name);
    return i >= 0 && i + 1 < args.length ? args[i + 1] : null;
  }

  if (args.isNotEmpty && args.first == 'export') {
    final def = opt('--default'), version = opt('--version'), path = opt('--out');
    if (def == null || version == null || path == null) {
      out.writeln('사용법: export --default <이름> [--low <이름>] --version <문자열> --out <파일>');
      return 64;
    }
    final json = exportBuiltInBundle(defaultName: def, lowName: opt('--low'), version: version);
    File(path)
      ..parent.createSync(recursive: true)
      ..writeAsStringSync(jsonEncode(json));
    out.writeln('$path 에 묶음을 썼다 (version $version)');
    return 0;
  }
  if (args.length == 2 && args.first == 'check') {
    final json = jsonDecode(File(args[1]).readAsStringSync()) as Map<String, Object?>;
    return checkBundleAgainstBuiltIn(QTableBundle.fromJson(json), out);
  }
  out.writeln('사용법: qtable_bundle export --default <이름> [--low <이름>] --version <문자열> --out <파일> | check <파일>');
  return 64;
}
