import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:app/features/footsteps/lab/lab_qtable_panel.dart';
import 'package:app/features/footsteps/qtable/qtable_api.dart';
import 'package:app/features/footsteps/qtable/qtable_cache.dart';
import 'package:app/features/footsteps/qtable/server_qtables.dart';
import 'package:app/features/footsteps/recording/policy_choice.dart';
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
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

/// 'METHOD 경로'마다 정해 둔 (상태, 본문)으로 답하고, 받은 요청을 남긴다.
class _Routes implements HttpClientAdapter {
  _Routes(this.routes);
  final Map<String, (int, String)> routes;
  final requests = <RequestOptions>[];

  @override
  Future<ResponseBody> fetch(
      RequestOptions options, Stream<Uint8List>? requestStream, Future<void>? cancelFuture) async {
    requests.add(options);
    if (requestStream != null) await requestStream.drain<void>();
    final (status, body) = routes['${options.method} ${options.path}'] ?? (404, '');
    return ResponseBody.fromString(body, status, headers: {
      Headers.contentTypeHeader: [Headers.jsonContentType],
    });
  }

  @override
  void close({bool force = false}) {}
}

const _published = '{"state":"PUBLISHED","startedAt":"2026-12-11T10:00:00Z","finishedAt":"2026-12-11T10:04:30Z",'
    '"version":"v2","message":"ok","report":{"sessions":["a","b","c","d","e"],"skipped":[{"session":"x"}],'
    '"candidate":{"walkP95Median":4.4,"fixesPerHour":92.0},"current":{"walkP95Median":4.5,"fixesPerHour":95.1}}}';

class _NoBundle extends ServerQTableNotifier {
  @override
  Future<QTableBundle?> build() async => null;
}

void main() {
  test('학습 상태는 보고서의 세션 수와 점수까지 읽는다', () {
    final s = TrainingStatus.fromJson(jsonDecode(_published) as Map<String, dynamic>);
    expect(s.state, 'PUBLISHED');
    expect(s.version, 'v2');
    expect(s.sessionCount, 5);
    expect(s.skippedCount, 1);
    expect(s.candidate!.walkP95Median, 4.4);
    expect(s.current!.fixesPerHour, 95.1);
    expect(s.finishedAt, DateTime.utc(2026, 12, 11, 10, 4, 30));
    final idle = TrainingStatus.fromJson({'state': 'IDLE'});
    expect(idle.running, isFalse);
    expect(idle.candidate, isNull);
    expect(idle.sessionCount, isNull);
  });

  test('학습 클라이언트: 시작·상태 경로, 거절은 서버 이유를 담은 예외', () async {
    final routes = _Routes({
      'POST /api/qtables/train': (409, '{"message":"이미 학습 중입니다"}'),
      'GET /api/qtables/train': (200, _published),
    });
    final client = QTableTrainingClient(Dio(BaseOptions(baseUrl: 'http://test'))..httpClientAdapter = routes);
    expect((await client.status()).version, 'v2');
    await expectLater(
      client.start(),
      throwsA(isA<QTableServerException>()
          .having((e) => e.statusCode, 'status', 409)
          .having((e) => e.message, 'message', '이미 학습 중입니다')),
    );
  });

  test('세션 올리기는 multipart file로 보내고 저장 여부를 읽는다', () async {
    final dir = await Directory.systemTemp.createTemp('upload');
    addTearDown(() => dir.delete(recursive: true));
    final zip = File('${dir.path}/s.zip')..writeAsBytesSync([1, 2, 3]);
    final routes = _Routes({
      'POST /api/qtables/sessions': (201, '{"sessionId":"20261120-090823-groundTruth","created":true}'),
    });
    final client = QTableTrainingClient(Dio(BaseOptions(baseUrl: 'http://test'))..httpClientAdapter = routes);
    final saved = await client.uploadSession(zip);
    expect(saved.sessionId, '20261120-090823-groundTruth');
    expect(saved.created, isTrue);
    expect(routes.requests.single.data, isA<FormData>());
    expect((routes.requests.single.data as FormData).files.single.key, 'file');
  });

  testWidgets('실험 화면 점수표 패널: 학습을 시작하면 상태를 보여 주고, 끝난 결과는 점수까지 보인다', (tester) async {
    final routes = _Routes({
      'POST /api/qtables/train': (202, '{"state":"RUNNING","startedAt":"2026-12-11T10:00:00Z"}'),
      'GET /api/qtables/train': (200, _published),
    });
    final client = QTableTrainingClient(Dio(BaseOptions(baseUrl: 'http://test'))..httpClientAdapter = routes);
    await tester.pumpWidget(ProviderScope(
      overrides: [
        qTableTrainingClientProvider.overrideWithValue(client),
        serverQTableProvider.overrideWith(_NoBundle.new),
      ],
      child: const MaterialApp(home: Scaffold(body: SingleChildScrollView(child: LabQTablePanel(enabled: true)))),
    ));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('lab-qtable-train-status')), findsNothing);

    await tester.tap(find.byKey(const Key('lab-qtable-train')));
    await tester.pumpAndSettle();
    expect(find.textContaining('학습 중'), findsOneWidget);
    expect(tester.widget<TextButton>(find.byKey(const Key('lab-qtable-train'))).onPressed, isNull);

    await tester.tap(find.byKey(const Key('lab-qtable-train-status-refresh')));
    await tester.pumpAndSettle();
    expect(find.textContaining('새 표 v2로 바꿨어요 · 세션 5개 · 걷기 P95 4.4m'), findsOneWidget);
    expect(tester.widget<TextButton>(find.byKey(const Key('lab-qtable-train'))).onPressed, isNotNull);
  });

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
