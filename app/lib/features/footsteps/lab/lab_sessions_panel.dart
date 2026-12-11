import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../qtable/server_qtables.dart';
import '../recording/recording_mode.dart';
import '../recording/recording_providers.dart';
import '../recording/session_library.dart';

/// 기기에 저장된 세션 목록과 zip 공유(설계 4-3), 정답 기록의 서버 올리기(2026-12-11, 서버 학습 2단계). [refreshToken]이 바뀌면 다시 읽는다 —
/// 기록을 끝낸 직후 새 세션이 목록에 바로 나타나게 하려고 실험 화면이 값을 올린다.
class LabSessionsPanel extends ConsumerStatefulWidget {
  const LabSessionsPanel({super.key, required this.refreshToken});

  final int refreshToken;

  @override
  ConsumerState<LabSessionsPanel> createState() => _LabSessionsPanelState();
}

class _LabSessionsPanelState extends ConsumerState<LabSessionsPanel> {
  late Future<List<SessionSummary>> _sessions;

  @override
  void initState() {
    super.initState();
    _sessions = ref.read(sessionLibraryProvider).list();
  }

  @override
  void didUpdateWidget(LabSessionsPanel oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.refreshToken != widget.refreshToken) {
      _sessions = ref.read(sessionLibraryProvider).list();
    }
  }

  String _subtitle(SessionSummary s) {
    final size = (s.sizeBytes / (1024 * 1024)).toStringAsFixed(1);
    final duration = s.duration;
    final time = duration == null ? '기록 중이거나 비정상 종료' : '${duration.inMinutes}분';
    return '${size}MB · $time · 오류 ${s.meta?.errors.length ?? 0}건';
  }

  Future<void> _share(SessionSummary session) async {
    final messenger = ScaffoldMessenger.of(context);
    try {
      await ref.read(sessionSharerProvider)(session);
    } catch (e) {
      messenger.showSnackBar(SnackBar(content: Text('공유하지 못했습니다: $e')));
    }
  }

  final Set<String> _uploading = {};

  /// 서버 학습에는 정상 종료한 정답 기록만 쓴다(서버도 같은 규칙으로 거른다, 2026-12-11).
  bool _uploadable(SessionSummary s) => s.meta?.mode == RecordingMode.groundTruth && s.duration != null;

  Future<void> _upload(SessionSummary session) async {
    final messenger = ScaffoldMessenger.of(context);
    setState(() => _uploading.add(session.id));
    try {
      final saved = await ref.read(sessionUploaderProvider)(session);
      // 여러 세션을 잇달아 올릴 때 알림이 줄 서 밀리지 않게 앞 알림을 닫는다.
      messenger.hideCurrentSnackBar();
      messenger.showSnackBar(SnackBar(
        content: Text(saved.created ? '서버에 올렸어요: ${saved.sessionId}' : '이미 서버에 있어요: ${saved.sessionId}'),
      ));
    } catch (e) {
      messenger.showSnackBar(SnackBar(content: Text('올리지 못했습니다: $e')));
    } finally {
      if (mounted) setState(() => _uploading.remove(session.id));
    }
  }

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text('세션', style: Theme.of(context).textTheme.titleMedium),
        const Text('PC: adb pull /sdcard/Android/data/com.travelfootsteps.app/files/sessions/'),
        FutureBuilder<List<SessionSummary>>(
          future: _sessions,
          builder: (context, snapshot) {
            if (snapshot.hasError) return Text('목록을 읽지 못했습니다: ${snapshot.error}');
            final sessions = snapshot.data;
            if (sessions == null) return const LinearProgressIndicator();
            if (sessions.isEmpty) return const Text('저장된 세션이 없습니다.');
            return Column(
              children: [
                for (final session in sessions)
                  ListTile(
                    contentPadding: EdgeInsets.zero,
                    title: Text(session.id),
                    subtitle: Text(_subtitle(session)),
                    trailing: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        if (_uploadable(session))
                          IconButton(
                            key: Key('upload-${session.id}'),
                            icon: Icon(_uploading.contains(session.id) ? Icons.hourglass_top : Icons.cloud_upload),
                            tooltip: '서버 학습용으로 올리기',
                            onPressed: _uploading.contains(session.id) ? null : () => _upload(session),
                          ),
                        IconButton(
                          key: Key('share-${session.id}'),
                          icon: const Icon(Icons.share),
                          tooltip: 'zip으로 공유',
                          onPressed: () => _share(session),
                        ),
                      ],
                    ),
                  ),
              ],
            );
          },
        ),
      ],
    );
  }
}
