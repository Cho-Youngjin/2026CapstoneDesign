import 'dart:io';

import 'package:footstep_core/footstep_core.dart' show runQTableBundleCli;

/// Q 표 묶음 도구(2026-12-11). `dart run footstep_core:qtable_bundle export|check ...` — docs/research/qtable-server-guide.md.
void main(List<String> args) => exitCode = runQTableBundleCli(args, stdout);
