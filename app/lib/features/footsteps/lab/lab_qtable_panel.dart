import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:footstep_core/footstep_core.dart' show serverLowQTableName, serverQTableName;

import '../qtable/qtable_api.dart';
import '../qtable/server_qtables.dart';

/// 서버 점수표 상태와 [서버에서 다시 받기](2026-12-11). 정책 q_table에 table=server table_low=server_low를 주면
/// 이 표로 기록한다. 2단계: [서버에서 다시 학습]은 올린 정답 기록 세션으로 서버가 표를 다시 배우게 하고,
/// 지금 표보다 나쁘지 않으면 서버의 최신 표가 바뀐다(받으려면 [서버에서 다시 받기]).
class LabQTablePanel extends ConsumerStatefulWidget {
  const LabQTablePanel({super.key, required this.enabled});

  final bool enabled;

  @override
  ConsumerState<LabQTablePanel> createState() => _LabQTablePanelState();
}

class _LabQTablePanelState extends ConsumerState<LabQTablePanel> {
  bool _busy = false;
  String? _message;
  bool _trainBusy = false;
  TrainingStatus? _training;
  String? _trainError;

  Future<void> _refresh() async {
    setState(() {
      _busy = true;
      _message = null;
    });
    try {
      final got = await ref.read(serverQTableProvider.notifier).refresh();
      if (!got) _message = '서버에 아직 점수표가 없어요.';
    } catch (e) {
      _message = '받지 못했어요: $e';
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _trainCall(Future<TrainingStatus> Function(QTableTrainingClient client) call) async {
    setState(() {
      _trainBusy = true;
      _trainError = null;
    });
    try {
      final status = await call(ref.read(qTableTrainingClientProvider));
      if (mounted) setState(() => _training = status);
    } catch (e) {
      if (mounted) setState(() => _trainError = '$e');
    } finally {
      if (mounted) setState(() => _trainBusy = false);
    }
  }

  static String _hm(DateTime? t) {
    if (t == null) return '';
    final l = t.toLocal();
    return '${l.hour.toString().padLeft(2, '0')}:${l.minute.toString().padLeft(2, '0')}';
  }

  /// 학습 상태 한 줄. 점수는 학습에 쓴 세션으로 재생해 잰 값이다(새 표 ← 지금 표).
  static String describeTraining(TrainingStatus s) {
    final cand = s.candidate, cur = s.current;
    final score = cand == null
        ? ''
        : ' · 걷기 P95 ${cand.walkP95Median}m, 측위 ${cand.fixesPerHour}회/h'
            '${cur == null ? '' : ' (지금 표 ${cur.walkP95Median}m, ${cur.fixesPerHour}회/h)'}';
    final sessions = s.sessionCount == null ? '' : ' · 세션 ${s.sessionCount}개';
    return switch (s.state) {
      'RUNNING' => '서버 학습: 학습 중 (${_hm(s.startedAt)} 시작, 약 4분)',
      'PUBLISHED' => '서버 학습: 새 표 ${s.version}로 바꿨어요$sessions$score',
      'REJECTED' => '서버 학습: 지금 표를 그대로 둬요 — ${s.message ?? ''}$sessions$score',
      'FAILED' => '서버 학습 실패: ${s.message ?? ''}',
      _ => '서버 학습: 서버를 켠 뒤 아직 안 했어요',
    };
  }

  @override
  Widget build(BuildContext context) {
    final bundle = ref.watch(serverQTableProvider).value;
    final message = _message;
    final training = _training;
    final trainError = _trainError;
    final errorStyle = TextStyle(color: Theme.of(context).colorScheme.error);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          bundle == null
              ? '서버 점수표: 아직 없음'
              : '서버 점수표: ${bundle.version} · 기본 ${bundle.defaultName}'
                  '${bundle.lowName == null ? '' : ' · 부족 ${bundle.lowName}'}',
          key: const Key('lab-qtable-status'),
        ),
        const Text('정책 q_table에 table=$serverQTableName table_low=$serverLowQTableName 를 적으면 이 표로 기록해요.'),
        TextButton(
          key: const Key('lab-qtable-refresh'),
          onPressed: widget.enabled && !_busy ? _refresh : null,
          child: Text(_busy ? '받는 중…' : '서버에서 다시 받기'),
        ),
        if (message != null) Text(message, style: errorStyle),
        const Text('세션 목록의 올리기 버튼으로 정답 기록을 서버에 보내면, 서버가 그 세션들로 다시 학습해요.'),
        Wrap(
          spacing: 8,
          children: [
            TextButton(
              key: const Key('lab-qtable-train'),
              onPressed: widget.enabled && !_trainBusy && !(training?.running ?? false)
                  ? () => _trainCall((c) => c.start())
                  : null,
              child: const Text('서버에서 다시 학습'),
            ),
            TextButton(
              key: const Key('lab-qtable-train-status-refresh'),
              onPressed: !_trainBusy ? () => _trainCall((c) => c.status()) : null,
              child: Text(_trainBusy ? '묻는 중…' : '학습 상태 보기'),
            ),
          ],
        ),
        if (training != null) Text(describeTraining(training), key: const Key('lab-qtable-train-status')),
        if (trainError != null) Text(trainError, style: errorStyle),
      ],
    );
  }
}
