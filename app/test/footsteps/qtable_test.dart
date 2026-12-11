import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:app/features/footsteps/qtable/qtable_api.dart';
import 'package:app/features/footsteps/qtable/qtable_cache.dart';
import 'package:app/features/footsteps/qtable/server_qtables.dart';
import 'package:app/features/footsteps/recording/policy_choice.dart';
import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:footstep_core/footstep_core.dart';

QTable table(double lam) => QTable(
      variant: 'fixed',
      lam: lam,
      waitsS: const [15, 30, 60, 120, 300, 600],
      budgetsM: const [35.0, 50.0, 75.0, double.infinity],
      actions: List.filled(576, 5),
      extra: const ['since'],
      retry: true,
    );

QTableBundle bundle() =>
    QTableBundle(version: 'v1', defaultName: 'a', lowName: 'b', tables: {'a': table(0.7), 'b': table(1)});

class _Adapter implements HttpClientAdapter {
  _Adapter(this.status, this.body);
  final int status;
  final String body;
  String? path;

  @override
  Future<ResponseBody> fetch(
      RequestOptions options, Stream<Uint8List>? requestStream, Future<void>? cancelFuture) async {
    path = options.path;
    return ResponseBody.fromString(body, status, headers: {
      Headers.contentTypeHeader: [Headers.jsonContentType],
    });
  }

  @override
  void close({bool force = false}) {}
}

void main() {
  test('GET /api/qtables/latest를 묶음으로 읽는다', () async {
    final adapter = _Adapter(200, jsonEncode(bundle().toJson()));
    final dio = Dio(BaseOptions(baseUrl: 'http://test'))..httpClientAdapter = adapter;
    final got = await fetchQTableBundle(dio);
    expect(adapter.path, '/api/qtables/latest');
    expect(got!.version, 'v1');
    expect(got.defaultTable.toJson(), table(0.7).toJson());
  });

  test('서버에 묶음이 없으면(404) null', () async {
    final dio = Dio(BaseOptions(baseUrl: 'http://test'))..httpClientAdapter = _Adapter(404, '');
    expect(await fetchQTableBundle(dio), isNull);
  });

  test('캐시는 쓰고 다시 읽으면 같고, 깨진 파일은 null', () async {
    final dir = await Directory.systemTemp.createTemp('qtable');
    addTearDown(() => dir.delete(recursive: true));
    final cache = QTableCache(dir);
    expect(await cache.read(), isNull);
    await cache.write(bundle());
    expect((await cache.read())!.toJson(), bundle().toJson());
    await File('${dir.path}/qtables/latest.json').writeAsString('{broken');
    expect(await cache.read(), isNull);
  });

  test('table=server·server_low를 묶음 표로 바꿔 싣고 버전을 남긴다', () {
    const choice = PolicyChoice(
      policyId: 'q_table',
      detectorId: 'os',
      policyParams: {'table': serverQTableName, 'table_low': serverLowQTableName},
    );
    final resolved = withServerTables(choice, bundle());
    expect(resolved.qTables.keys, [serverQTableName, serverLowQTableName]);
    expect(resolved.qTableVersion, 'v1');
    expect(createPolicy('q_table', resolved.corePolicyParams, resolved.qTables).id, 'q_table');
  });

  test('서버 표를 골랐는데 묶음이 없으면 StateError, 상수 표만 쓰면 그대로', () {
    const server = PolicyChoice(policyId: 'q_table', detectorId: 'os', policyParams: {'table': serverQTableName});
    expect(() => withServerTables(server, null), throwsStateError);
    final noLow = QTableBundle(version: 'v2', defaultName: 'a', tables: {'a': table(0.7)});
    const lowToo = PolicyChoice(
      policyId: 'q_table',
      detectorId: 'os',
      policyParams: {'table': serverQTableName, 'table_low': serverLowQTableName},
    );
    expect(() => withServerTables(lowToo, noLow), throwsStateError);
    final builtIn = PolicyChoice(policyId: 'q_table', detectorId: 'os', policyParams: {'table': qTables.keys.first});
    expect(withServerTables(builtIn, bundle()), same(builtIn));
  });

  test('PolicyChoice는 실은 표까지 JSON 왕복이 같고, 표가 없으면 예전 모양 그대로다', () {
    final resolved = withServerTables(
      const PolicyChoice(policyId: 'q_table', detectorId: 'os', policyParams: {'table': serverQTableName}),
      bundle(),
    );
    final back = PolicyChoice.fromJson(jsonDecode(jsonEncode(resolved.toJson())) as Map<String, Object?>);
    expect(back, resolved);
    expect(back.qTables[serverQTableName]!.toJson(), table(0.7).toJson());
    const plain = PolicyChoice(policyId: 'fixed_5m', detectorId: 'os');
    expect(plain.toJson().containsKey('qTables'), isFalse);
    expect(plain.toJson().containsKey('qTableVersion'), isFalse);
    expect(PolicySensorNeeds.of(resolved).osSteps, isTrue);
  });
}
