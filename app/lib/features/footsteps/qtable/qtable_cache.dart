import 'dart:convert';
import 'dart:io';

import 'package:footstep_core/footstep_core.dart';

/// 내려받은 Q 표 묶음을 파일 하나로 둔다(2026-12-11). 서버에 닿지 않아도 마지막으로 받은 표로 기록할 수 있게 한다.
class QTableCache {
  QTableCache(this.dir);

  final Directory dir;

  File get _file => File('${dir.path}/qtables/latest.json');

  /// 저장된 묶음. 없거나 깨졌으면 null.
  Future<QTableBundle?> read() async {
    if (!await _file.exists()) return null;
    try {
      return QTableBundle.fromJson(jsonDecode(await _file.readAsString()) as Map<String, Object?>);
    } on FormatException {
      return null;
    }
  }

  Future<void> write(QTableBundle bundle) async {
    await _file.parent.create(recursive: true);
    await _file.writeAsString(jsonEncode(bundle.toJson()));
  }
}
