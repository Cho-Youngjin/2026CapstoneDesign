import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:footstep_core/footstep_core.dart';
import 'package:path_provider/path_provider.dart';

import '../../../core/network/api_client.dart';
import '../recording/policy_choice.dart';
import '../recording/recording_providers.dart';
import '../recording/session_library.dart';
import 'qtable_api.dart';
import 'qtable_cache.dart';

/// 정책 파라미터가 서버 표 별칭(server·server_low)을 쓰면 [bundle]의 표를 실어 버전과 함께 돌려준다(2026-12-11).
/// 별칭을 안 쓰면 [choice]를 그대로 돌려준다. 별칭을 썼는데 묶음이나 그 표가 없으면 StateError(기록 시작 전에 화면에 알린다).
PolicyChoice withServerTables(PolicyChoice choice, QTableBundle? bundle) {
  if (choice.policyId != 'q_table') return choice;
  final used = [choice.policyParams['table'], choice.policyParams['table_low']]
      .whereType<String>()
      .where((n) => n == serverQTableName || n == serverLowQTableName)
      .toList();
  if (used.isEmpty) return choice;
  if (bundle == null) throw StateError('서버 점수표를 아직 받지 않았습니다. [서버에서 다시 받기]를 눌러 주세요.');
  final aliases = bundle.aliasTables;
  for (final n in used) {
    if (!aliases.containsKey(n)) throw StateError('서버 묶음 ${bundle.version}에 $n 표가 없습니다.');
  }
  return PolicyChoice(
    policyId: choice.policyId,
    detectorId: choice.detectorId,
    policyParams: choice.policyParams,
    detectorParams: choice.detectorParams,
    qTables: {for (final n in used) n: aliases[n]!},
    qTableVersion: bundle.version,
  );
}

/// 서버 Q 표 묶음 상태. 처음엔 캐시를 읽고, [refresh]가 서버에서 받아 캐시를 바꾼다.
class ServerQTableNotifier extends AsyncNotifier<QTableBundle?> {
  Future<QTableCache> _cache() async => QTableCache(await getApplicationSupportDirectory());

  @override
  Future<QTableBundle?> build() async => (await _cache()).read();

  /// 서버에서 받는다. 서버에 묶음이 없으면 캐시를 그대로 두고 false, 받으면 true. 네트워크 오류는 던져 화면이 알린다
  /// (상태는 이전 값 유지).
  Future<bool> refresh() async {
    final fetched = await fetchQTableBundle(ref.read(apiClientProvider));
    if (fetched == null) return false;
    await (await _cache()).write(fetched);
    state = AsyncData(fetched);
    return true;
  }
}

final serverQTableProvider =
    AsyncNotifierProvider<ServerQTableNotifier, QTableBundle?>(ServerQTableNotifier.new);

/// 세션 올리기·서버 학습 클라이언트(2026-12-11 2단계).
final qTableTrainingClientProvider =
    Provider<QTableTrainingClient>((ref) => QTableTrainingClient(ref.watch(apiClientProvider)));

/// 세션 하나를 zip으로 묶어 서버 학습용으로 올린다. zip은 올리기마다 새로 만든 임시 폴더에 두고 올린 뒤 폴더째
/// 지운다 — 공유 버튼(sessionSharerProvider)도 임시 폴더에 같은 이름(`<id>.zip`)으로 만들어, 같은 폴더를 쓰면 올리는
/// 중인 파일을 덮어쓴다.
final sessionUploaderProvider =
    Provider<Future<({String sessionId, bool created})> Function(SessionSummary session)>((ref) {
  final library = ref.watch(sessionLibraryProvider);
  return (session) async {
    final client = ref.read(qTableTrainingClientProvider);
    final dir = await (await getTemporaryDirectory()).createTemp('upload-');
    try {
      return await client.uploadSession(await library.zip(session, dir));
    } finally {
      await dir.delete(recursive: true);
    }
  };
});
