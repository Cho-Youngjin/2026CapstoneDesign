import 'dart:io';

import 'package:device_probe/device_probe.dart' show WakeApi, WakeChannel;
import 'package:footstep_core/footstep_core.dart' show createDetector, createPolicy;

import 'cpu_mode.dart';
import 'ground_truth_recorder.dart';
import 'plugin_location_port.dart';
import 'plugin_sensor_sources.dart';
import 'policy_choice.dart';
import 'policy_recorder.dart';
import 'policy_session_files.dart';
import 'recording_config.dart';
import 'recording_mode.dart';
import 'session_files.dart';
import 'session_meta.dart';
import 'session_recorder.dart';

/// 기록 서비스가 모드에 맞는 기록기를 만든다. 플러그인을 직접 부르므로 기록 서비스 isolate 안에서만 쓴다.
/// 정책·감지기 설정이 잘못됐거나 수면 체제의 시작 전 점검(2026-11-20 수면 체제 설계 6장)에 걸리면 파일을 만들기 전에
/// 멈춘다(서비스가 시작 실패로 meta.json에 남긴다). [wake]는 시험이 가짜로 바꾼다.
Future<SessionRecorder> openSessionRecorder(
  RecordingConfig config,
  Directory sessionDir, {
  required DateTime Function() clock,
  required void Function(SessionError error) onError,
  WakeApi wake = const WakeChannel(),
}) async {
  switch (config.mode) {
    case RecordingMode.groundTruth:
      return GroundTruthRecorder(
        sources: PluginSensorSources(),
        files: await SessionFiles.open(sessionDir),
        clock: clock,
        onError: onError,
      );
    case RecordingMode.policy:
      final choice = config.policy;
      if (choice == null) throw StateError('정책 실행 모드인데 고른 정책이 없습니다.');
      final policy = createPolicy(choice.policyId, choice.corePolicyParams, choice.qTables);
      final detector = createDetector(choice.detectorId, choice.detectorParams);
      checkRecorderParams(choice);
      final needs = PolicySensorNeeds.of(choice);
      if (cpuModeOf(config) == CpuMode.sleep) {
        final problems = sleepStartProblems(await wake.capabilities(), needsSteps: needs.osSteps);
        if (problems.isNotEmpty) throw StateError('수면 체제 시작 전 점검 실패: ${problems.join(', ')}');
        return PolicyRecorder.sleeping(
          sources: PluginSensorSources(),
          files: await PolicySessionFiles.open(sessionDir, sleep: true),
          clock: clock,
          onError: onError,
          policy: policy,
          detector: detector,
          location: GeolocatorLocationPort(clock: clock),
          wake: wake,
          needs: needs,
          walkHeartbeatMs: walkHeartbeatMsOf(choice),
        );
      }
      return PolicyRecorder(
        sources: PluginSensorSources(),
        files: await PolicySessionFiles.open(sessionDir),
        clock: clock,
        onError: onError,
        policy: policy,
        detector: detector,
        location: GeolocatorLocationPort(clock: clock),
        scheduler: TimerWakeScheduler(clock: clock),
        needs: needs,
      );
    case RecordingMode.trip:
      // 여행 기록은 세션 파일 없이 앱 DB에 쓴다 — TripRecordingTaskHandler가 TripRecorder를 직접 연다.
      throw StateError('여행 기록 모드는 실험 세션 기록기로 열지 않습니다.');
  }
}
