import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:footstep_core/footstep_core.dart' show serverLowQTableName, serverQTableName;

import '../qtable/server_qtables.dart';

/// 서버 점수표 상태와 [서버에서 다시 받기](2026-12-11). 정책 q_table에 table=server table_low=server_low를 주면
/// 이 표로 기록한다.
class LabQTablePanel extends ConsumerStatefulWidget {
  const LabQTablePanel({super.key, required this.enabled});

  final bool enabled;

  @override
  ConsumerState<LabQTablePanel> createState() => _LabQTablePanelState();
}

class _LabQTablePanelState extends ConsumerState<LabQTablePanel> {
  bool _busy = false;
  String? _message;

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

  @override
  Widget build(BuildContext context) {
    final bundle = ref.watch(serverQTableProvider).value;
    final message = _message;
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
        if (message != null) Text(message, style: TextStyle(color: Theme.of(context).colorScheme.error)),
      ],
    );
  }
}
