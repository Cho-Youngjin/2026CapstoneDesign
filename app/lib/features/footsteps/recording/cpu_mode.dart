import 'package:device_probe/device_probe.dart' show WakeApi, WakeCapabilities;

import 'policy_choice.dart';
import 'recording_config.dart';
import 'recording_mode.dart';

/// 기록 서비스의 반복 이벤트(repeat) 주기(ms). 깨움 체제는 이 주기로 쓰기·배터리·감지기 시계를 돌린다(설계 4-2).
const recordingRepeatMs = 5000;

/// 수면 체제에서 걸음(os 감지기)을 확인하려고 깨우는 간격(ms, 2026-11-20 수면 체제 설계 3장). 걷는 동안의 간격이다.
/// 정책 파라미터 hb_s로 바꿀 수 있다([walkHeartbeatMsOf]).
const sleepHeartbeatMs = 5000;

/// [choice]의 걷는 동안 걸음 확인 간격(ms): hb_s가 있으면 그 값, 없으면 [sleepHeartbeatMs]. hb_s가 잘못됐으면 던진다.
int walkHeartbeatMsOf(PolicyChoice choice) => choice.walkHeartbeatMs ?? sleepHeartbeatMs;

/// hb_s를 쓸 수 없는 설정이면 던진다 — OS 걸음을 쓰는 수면 체제 정책만 걸음 확인으로 깨운다. 다른 정책에 적으면 아무 일도
/// 하지 않아 회차 조건을 잘못 적게 된다. 값 검사([PolicyChoice.walkHeartbeatMs])도 여기서 한다.
void checkRecorderParams(PolicyChoice choice) {
  if (choice.walkHeartbeatMs == null) return;
  final needs = PolicySensorNeeds.of(choice);
  if (!needs.osSteps || needs.accel) {
    throw ArgumentError('hb_s는 OS 걸음(os 감지기)을 쓰는 정책에서만 씁니다: ${choice.policyId}/${choice.detectorId}');
  }
}

/// 새 걸음 없이 [sleepIdleAfterMs]가 지나면 걸음 확인을 이 간격(ms)으로 늦춘다(2026-11-22 수면 체제 설계 11장). 실기기에서
/// 5초 확인이 서 있는 동안에도 시간당 약 600번 깨워 E의 두 배 넘게(79 대 37 mAh/h) 썼다.
const sleepIdleHeartbeatMs = 30000;

/// 새 걸음(감지 걸음이나 늘어난 누적값)이 이만큼(ms) 없으면 [sleepIdleHeartbeatMs]로 바꾼다. 새 걸음 전에는 걸음 센서를 켠
/// 시각부터 센다.
const sleepIdleAfterMs = 60000;

/// 배터리를 읽는 간격(ms). 두 체제가 같다 — 더 성기게 하면 전하량 계단(3.7mAh) 정렬 오차가 커진다(수면 체제 설계 7장).
const recordingBatteryIntervalMs = 30000;

/// 기록 서비스가 CPU를 다루는 체제(2026-11-20 수면 체제 설계 2장).
/// - [awake]: 기록 내내 부분 wakelock을 잡는다(정답 기록, 가속도 감지기를 쓰는 정책, 여행 기록).
/// - [sleep]: wakelock 없이 정확 알람과 짧은 wakelock으로 필요할 때만 깬다(가속도를 쓰지 않는 정책 실행 모드).
enum CpuMode { awake, sleep }

/// 정답 기록·여행은 깨움, 정책 실행 모드는 가속도를 켜면 깨움이고 아니면 수면이다. 비깨움 가속도는 CPU가 자는 동안
/// FIFO가 넘쳐 버려지고 이벤트 시각이 무너진다.
CpuMode cpuModeOf(RecordingConfig config) {
  final choice = config.policy;
  if (config.mode != RecordingMode.policy || choice == null) return CpuMode.awake;
  return PolicySensorNeeds.of(choice).accel ? CpuMode.awake : CpuMode.sleep;
}

/// 수면 체제를 시작하기 전에 볼 것(설계 6장). 하나라도 걸리면 시작하지 않는다 — 부정확한 알람으로 조용히 바꾸면 회차마다
/// 재는 조건이 달라진다. [needsSteps]면 걸음 센서 둘(누적·감지)이 다 있어야 한다(깨움 체제의 pedometer와 같은 입력).
/// 문제가 없으면 빈 목록이다.
List<String> sleepStartProblems(WakeCapabilities caps, {required bool needsSteps}) => [
      if (!caps.canScheduleExactAlarms) '정확 알람을 걸 수 없음',
      if (!caps.ignoringBatteryOptimizations) '배터리 최적화 제외가 아님(설정 → 앱 → 배터리 → 제한 없음)',
      if (needsSteps && (caps.stepCounter == null || caps.stepDetector == null)) '걸음 센서(누적·감지)가 없음',
    ];

/// meta.json의 cpu 블록(2026-11-20 수면 체제 설계 7장). 분석이 깨움·수면 회차를 섞지 않게 남긴다. 키는 설계대로
/// snake_case다. 이 블록이 없는 예전 세션은 깨움 체제로 읽는다(SessionMeta.cpuMode).
class SessionCpu {
  const SessionCpu({
    required this.mode,
    this.heartbeatMs,
    this.idleHeartbeatMs,
    this.idleAfterMs,
    this.batteryIntervalMs,
    this.exactAlarm,
    this.batteryOptExempt,
    this.stepSource,
  });

  factory SessionCpu.fromJson(Map<String, Object?> json) => SessionCpu(
        mode: CpuMode.values.byName(json['mode'] as String? ?? CpuMode.awake.name),
        heartbeatMs: (json['heartbeat_ms'] as num?)?.toInt(),
        idleHeartbeatMs: (json['idle_heartbeat_ms'] as num?)?.toInt(),
        idleAfterMs: (json['idle_after_ms'] as num?)?.toInt(),
        batteryIntervalMs: (json['battery_interval_ms'] as num?)?.toInt(),
        exactAlarm: json['exact_alarm'] as bool?,
        batteryOptExempt: json['battery_opt_exempt'] as bool?,
        stepSource: json['step_source'] as String?,
      );

  final CpuMode mode;

  /// 깨움: 서비스 repeat 주기. 수면: 걷는 동안의 걸음 확인 간격(걸음을 쓰지 않으면 null).
  final int? heartbeatMs;

  /// 수면 체제에서 걸음을 쓸 때만: 새 걸음 없이 [idleAfterMs]가 지난 뒤의 걸음 확인 간격(2026-11-22 적응 간격). 깨움 체제와
  /// 걸음을 쓰지 않는 정책, 그 전 세션(키 없음)은 null이다.
  final int? idleHeartbeatMs;
  final int? idleAfterMs;
  final int? batteryIntervalMs;

  /// 수면 체제를 시작할 때 읽은 정확 알람 가능 여부와 배터리 최적화 제외 여부. 깨움 체제와 읽지 못한 때는 null이다.
  final bool? exactAlarm;
  final bool? batteryOptExempt;

  /// OS 걸음을 어디서 받는가: 'pedometer'(깨움), 'sensor'(수면, 네이티브 걸음 센서 FIFO), 걸음을 쓰지 않으면 null.
  final String? stepSource;

  Map<String, Object?> toJson() => {
        'mode': mode.name,
        'heartbeat_ms': heartbeatMs,
        'idle_heartbeat_ms': idleHeartbeatMs,
        'idle_after_ms': idleAfterMs,
        'battery_interval_ms': batteryIntervalMs,
        'exact_alarm': exactAlarm,
        'battery_opt_exempt': batteryOptExempt,
        'step_source': stepSource,
      };
}

/// [config]의 cpu 블록을 만든다. 수면 체제면 네이티브에서 정확 알람·배터리 최적화 제외 상태를 읽는다(읽지 못하면 비워
/// 둔다 — 기록 시작을 막는 것은 openSessionRecorder의 시작 전 점검이다).
Future<SessionCpu> sessionCpuFor(RecordingConfig config, WakeApi wake) async {
  final choice = config.policy;
  final osSteps = config.mode == RecordingMode.policy && choice != null && PolicySensorNeeds.of(choice).osSteps;
  if (cpuModeOf(config) == CpuMode.awake) {
    return SessionCpu(
      mode: CpuMode.awake,
      heartbeatMs: recordingRepeatMs,
      batteryIntervalMs: recordingBatteryIntervalMs,
      stepSource: config.mode == RecordingMode.groundTruth || osSteps ? 'pedometer' : null,
    );
  }
  WakeCapabilities? caps;
  try {
    caps = await wake.capabilities();
  } catch (_) {
    // 부가 정보다. 읽지 못해도 기록은 시작 전 점검이 판단한다.
  }
  return SessionCpu(
    mode: CpuMode.sleep,
    heartbeatMs: osSteps ? walkHeartbeatMsOf(choice) : null,
    idleHeartbeatMs: osSteps ? sleepIdleHeartbeatMs : null,
    idleAfterMs: osSteps ? sleepIdleAfterMs : null,
    batteryIntervalMs: recordingBatteryIntervalMs,
    exactAlarm: caps?.canScheduleExactAlarms,
    batteryOptExempt: caps?.ignoringBatteryOptimizations,
    stepSource: osSteps ? 'sensor' : null,
  );
}
